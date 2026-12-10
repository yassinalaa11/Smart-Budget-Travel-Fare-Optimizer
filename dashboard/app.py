import os
import sys
import tempfile
from datetime import date, timedelta
from html import escape
from pathlib import Path
from urllib.parse import urlencode
from uuid import uuid4

import httpx
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

try:
    from dashboard.databricks_source import DEFAULT_SCHEMA, DatabricksSource, make_runner
    from dashboard.demo_data import EGP_PER_USD, ROUTES, demo_get
    from dashboard.scene import CITY_SCENE, apply_theme, set_scene
except ImportError:
    from databricks_source import DEFAULT_SCHEMA, DatabricksSource, make_runner
    from demo_data import EGP_PER_USD, ROUTES, demo_get
    from scene import CITY_SCENE, apply_theme, set_scene

def _demo_mode_enabled() -> bool:
    try:
        value = st.secrets.get("SMARTFARE_DEMO", os.getenv("SMARTFARE_DEMO", ""))
    except Exception:
        value = os.getenv("SMARTFARE_DEMO", "")
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


DEMO_MODE = _demo_mode_enabled()


def _setting(name: str) -> str:
    """Read a setting from Streamlit secrets, falling back to an environment variable."""
    try:
        value = st.secrets.get(name, os.getenv(name, ""))
    except Exception:
        value = os.getenv(name, "")
    return str(value or "").strip()


# The hosted app reads the API address from Streamlit secrets; Docker Compose sets it as an environment variable.
API_URL = (_setting("SMARTFARE_API_URL") or "http://localhost:8000").rstrip("/")
# A separately hosted API may sleep when idle, so give requests room to wait for it.
API_TIMEOUT = 45.0
# With only DATABASE_URL in the secrets, the app runs the FastAPI service inside this process
# and reads the cloud warehouse directly, so no separate API host is needed.
IN_PROCESS_API = not DEMO_MODE and not _setting("SMARTFARE_API_URL") and bool(_setting("DATABASE_URL"))


@st.cache_resource(show_spinner="Connecting to the live price warehouse…")
def _in_process_client():
    """Start the SmartFare API inside Streamlit, with models downloaded from the warehouse."""
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)
    for name in ("DATABASE_URL", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "SLACK_WEBHOOK_URL"):
        if _setting(name):
            os.environ[name] = _setting(name)
    # Hold no idle connections, so the free database can sleep between visits.
    os.environ.setdefault("SMARTFARE_DB_POOL_MIN_SIZE", "0")
    os.environ.setdefault("SMARTFARE_DB_POOL_MAX_SIZE", "3")
    os.environ.setdefault("SMARTFARE_DB_IDLE_SECONDS", "60")

    import asyncio

    from ingestion.db_url import asyncpg_dsn
    from ml.artifact_store import download

    artifacts = tempfile.mkdtemp(prefix="smartfare-models-")
    try:
        asyncio.run(download(Path(artifacts), asyncpg_dsn(os.environ["DATABASE_URL"])))
    except Exception:  # without models the API falls back to its statistical baseline
        pass
    os.environ["SMARTFARE_ARTIFACTS_DIR"] = artifacts

    from fastapi.testclient import TestClient

    from api.main import app

    client = TestClient(app, raise_server_exceptions=False)
    client.__enter__()  # runs the app's startup (database pool, model registry) and keeps it running
    return client


def _http(method: str, path: str, **kwargs):
    if IN_PROCESS_API:
        kwargs.pop("timeout", None)
        return _in_process_client().request(method, path, **kwargs)
    kwargs["timeout"] = max(float(kwargs.get("timeout") or 0), API_TIMEOUT)
    return httpx.request(method, f"{API_URL}{path}", **kwargs)


def send_preview_alert(text: str, channel: str) -> list[str]:
    """In preview mode, post an alert message to the Telegram chat or Slack webhook set in secrets.

    Returns the names of the services that accepted the message (empty when none are set up).
    """
    sent = []
    tg_token, tg_chat = _setting("TELEGRAM_BOT_TOKEN"), _setting("TELEGRAM_CHAT_ID")
    slack_url = _setting("SLACK_WEBHOOK_URL")
    if channel in {"telegram", "all"} and tg_token and tg_chat:
        try:
            resp = httpx.post(f"https://api.telegram.org/bot{tg_token}/sendMessage",
                              json={"chat_id": tg_chat, "text": text}, timeout=10.0)
            if resp.is_success:
                sent.append("Telegram")
        except httpx.HTTPError:
            pass
    if channel in {"slack", "all"} and slack_url:
        try:
            if httpx.post(slack_url, json={"text": text}, timeout=10.0).is_success:
                sent.append("Slack")
        except httpx.HTTPError:
            pass
    return sent


def _databricks_source() -> DatabricksSource | None:
    """Return the Databricks reader when SMARTFARE_DATA_SOURCE=databricks and its settings are present."""
    if _setting("SMARTFARE_DATA_SOURCE").lower() != "databricks":
        return None
    host, http_path, token = (_setting(n) for n in ("DATABRICKS_SERVER_HOSTNAME", "DATABRICKS_HTTP_PATH", "DATABRICKS_TOKEN"))
    if not (host and http_path and token):
        return None
    runner = make_runner(host.removeprefix("https://").rstrip("/"), http_path, token)
    return DatabricksSource(runner, _setting("SMARTFARE_DATABRICKS_SCHEMA") or DEFAULT_SCHEMA)


# Databricks mode serves real tracked data for the read-only views and runs the rest like preview mode.
DATABRICKS = _databricks_source()
DEMO_MODE = DEMO_MODE or DATABRICKS is not None
IN_PROCESS_API = IN_PROCESS_API and DATABRICKS is None


def preview_get(path: str):
    """Answer a path from Databricks when it serves that view, otherwise from the sample data."""
    if DATABRICKS is not None:
        result = DATABRICKS.get(path)
        if result is not None:
            if path.split("?")[0] == "/api/v1/routes":
                # Other views still come from sample data, which only knows its own routes.
                result = [r for r in result if r["route_id"] in ROUTES]
            return result
    return demo_get(path)


CITY_NAMES = {
    "LHR": "London", "KWI": "Kuwait City", "CDG": "Paris", "FRA": "Frankfurt", "FCO": "Rome", "IST": "Istanbul", "ATH": "Athens",
    "DXB": "Dubai", "DOH": "Doha", "AUH": "Abu Dhabi", "JED": "Jeddah", "RUH": "Riyadh", "AMM": "Amman",
    "JFK": "New York", "YYZ": "Toronto", "BOM": "Mumbai",
}
CHANNELS = {"Telegram": "telegram", "Slack": "slack", "Both": "all"}

st.set_page_config(page_title="SmartFare", page_icon="✈️", layout="wide")
apply_theme()


# ---------------------------------------------------------------------------------------
# Data access (unchanged behaviour: real API, or sample data in demo mode)
# ---------------------------------------------------------------------------------------
@st.cache_data(ttl=60)
def get_json(path: str) -> list[dict] | dict:
    """Fetch a JSON answer from the API (cached for a minute), or sample data in demo mode."""
    if DEMO_MODE:
        return preview_get(path)
    response = _http("GET", path)
    response.raise_for_status()
    return response.json()


def _preview_alerts() -> list[dict]:
    """Alerts created in preview mode, kept for this browser session only."""
    return st.session_state.setdefault("preview_alerts", [])


def get_json_live(path: str) -> list[dict] | dict:
    """Fetch a JSON answer from the API without caching, or sample data in demo mode."""
    if DEMO_MODE:
        if path.startswith("/api/v1/alerts"):
            return list(_preview_alerts())
        return preview_get(path)
    response = _http("GET", path)
    response.raise_for_status()
    return response.json()


class DemoResponse:
    """Stand-in for an HTTP response so write actions do nothing in demo mode."""

    def __init__(self, body: dict):
        self._body = body

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._body


def api_send(method: str, path: str, **kwargs):
    """Send a write request (POST or DELETE) to the API; in demo mode return an empty success."""
    if DEMO_MODE:
        # Preview mode has no database: keep alerts in the browser session so the flow can be shown.
        if method == "POST" and path == "/api/v1/alerts":
            alert = {**kwargs.get("json", {}), "alert_id": uuid4().hex, "is_active": True}
            _preview_alerts().append(alert)
            return DemoResponse(alert)
        if method == "DELETE" and path.startswith("/api/v1/alerts/"):
            alert_id = path.rsplit("/", 1)[-1]
            st.session_state["preview_alerts"] = [a for a in _preview_alerts() if a["alert_id"] != alert_id]
        return DemoResponse({"checked": 0, "triggered": 0})
    return _http(method, path, **kwargs)


def wake_api() -> None:
    """Wait once per visit for the API to answer, so a sleeping free-tier host has time to start."""
    if DEMO_MODE or IN_PROCESS_API or st.session_state.get("api_awake"):
        return
    with st.spinner("Waking up the live price service. The first visit after a quiet spell takes up to a minute…"):
        for _ in range(6):
            try:
                if httpx.get(f"{API_URL}/health", timeout=20.0).is_success:
                    st.session_state["api_awake"] = True
                    return
            except httpx.HTTPError:
                pass


def build_flight_search_url(
    *,
    route_id: str,
    departure_date: str,
    return_date: str | None,
    partner: str,
) -> str:
    """Build a provider search URL that works without the SmartFare API server."""
    origin, separator, destination = route_id.upper().partition("-")
    if not separator or not origin or not destination:
        raise ValueError(f"Invalid route_id: {route_id!r}")

    departure = date.fromisoformat(departure_date)
    returning = date.fromisoformat(return_date) if return_date else None

    if partner == "aviasales":
        return_code = returning.strftime("%d%m") if returning else ""
        return f"https://www.aviasales.com/search/{origin}{departure:%d%m}{destination}{return_code}1"

    if partner == "skyscanner":
        return_segment = f"/{returning:%y%m%d}" if returning else ""
        return (
            f"https://www.skyscanner.com/transport/flights/{origin.lower()}/"
            f"{destination.lower()}/{departure:%y%m%d}{return_segment}/"
        )

    if partner == "google_flights":
        trip = f"Flights from {origin} to {destination} on {departure.isoformat()}"
        if returning:
            trip += f" returning {returning.isoformat()}"
        return f"https://www.google.com/travel/flights?{urlencode({'q': trip})}"

    raise ValueError(f"Unsupported flight-search partner: {partner!r}")


@st.cache_data(ttl=60)
def load_flight_snapshot() -> pd.DataFrame:
    frame = pd.DataFrame(get_json("/api/v1/serpapi/flights?limit=2000"))
    for column in ["min_total_price", "median_total_price", "price_egp", "offer_count", "response_count"]:
        if column in frame:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
    # The real API sends min_total_price plus a currency code; the tab reads an EGP price column.
    if "price_egp" not in frame and "min_total_price" in frame:
        is_egp = frame.get("currency_code", pd.Series("EGP", index=frame.index)).fillna("EGP").eq("EGP")
        frame["price_egp"] = frame["min_total_price"].where(is_egp)
    return frame


@st.cache_data(ttl=60)
def load_hotel_snapshot() -> pd.DataFrame:
    frame = pd.DataFrame(get_json("/api/v1/serpapi/hotels?limit=2000"))
    for column in [
        "nightly_price", "price_per_night_egp", "total_price_egp", "median_total_price",
        "observation_count", "hotel_class", "rating", "reviews", "review_count",
    ]:
        if column in frame:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
    # The real API uses warehouse column names; rename them to the ones the hotel tab reads.
    frame = frame.rename(columns={
        "hotel_name": "name", "checkin_date": "check_in", "checkout_date": "check_out",
    })
    if "price_per_night_egp" not in frame and not frame.empty:
        is_egp = frame.get("currency_code", pd.Series("EGP", index=frame.index)).fillna("EGP").eq("EGP")
        nightly = frame["nightly_price"] if "nightly_price" in frame else pd.Series(float("nan"), index=frame.index)
        if {"total_price_egp", "check_in", "check_out"} <= set(frame.columns):
            nights = (pd.to_datetime(frame["check_out"]) - pd.to_datetime(frame["check_in"])).dt.days
            nightly = nightly.fillna(frame["total_price_egp"] / nights.where(nights > 0))
        frame["price_per_night_egp"] = nightly.where(is_egp)
    return frame


# ---------------------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------------------
def html(markup: str) -> None:
    """Render HTML; lines are joined because blank or indented lines would turn it into code."""
    st.markdown(" ".join(line.strip() for line in markup.splitlines() if line.strip()), unsafe_allow_html=True)


def money(currency: str, value: float | str | None) -> str:
    # The API sends prices as decimal strings, so convert before formatting.
    if value is None or (isinstance(value, float) and value != value):
        return "n/a"
    return f"{currency} {float(value):,.0f}"


def nice_date(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d:%a} {d.day} {d:%b}"


def trip_label(item: dict) -> str:
    start = nice_date(item["departure_date"])
    if item.get("return_date"):
        return f"{start}  →  back {nice_date(item['return_date'])}"
    return f"{start}  ·  one way"


def tile(label: str, value: str, note: str = "") -> str:
    extra = f"<span>{escape(note)}</span>" if note else ""
    return f"<div class='sf-stat'><small>{escape(label)}</small><b>{escape(value)}</b>{extra}</div>"


def tiles(*items: str) -> None:
    html(f"<div class='sf-stats'>{''.join(items)}</div>")


def heading(text: str, sub: str = "") -> None:
    html(f"<div class='sf-h'>{escape(text)}</div>" + (f"<div class='sf-sub'>{escape(sub)}</div>" if sub else ""))


def load_error(exc: Exception) -> None:
    st.error("We couldn't load this just now. Please try again in a moment.")
    st.caption(f"Details: {exc}")


def fare_history_figure(frame: pd.DataFrame, currency: str) -> go.Figure:
    """Fare history chart that stays readable with only one or two checks."""
    frame = frame.sort_values("observed_date").copy()
    for col in ("median_total_price", "min_total_price"):
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    days_tracked = frame["observed_date"].dt.normalize().nunique()
    mode = "lines+markers" if days_tracked > 1 else "markers"
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=frame["observed_date"], y=frame["median_total_price"], mode=mode, name="Typical fare",
                             line={"color": "#8fd0ff", "width": 2.5, "shape": "linear"},
                             marker={"color": "#8fd0ff", "size": 9},
                             fill="tonexty" if days_tracked > 1 else None, fillcolor="rgba(143,208,255,.12)",
                             hovertemplate="%{x|%a %d %b %Y}<br>Typical %{y:,.0f}<extra></extra>"))
    fig.add_trace(go.Scatter(x=frame["observed_date"], y=frame["min_total_price"], mode=mode, name="Lowest fare",
                             line={"color": "#ffc27a", "width": 3, "shape": "linear"},
                             marker={"color": "#ffc27a", "size": 9},
                             hovertemplate="%{x|%a %d %b %Y}<br>Lowest %{y:,.0f}<extra></extra>"))
    fig.data = fig.data[::-1]  # lowest first so the soft fill sits between the two lines
    # Sensible ranges even with one or two checks: whole days on x, at least ±10% around the fares on y.
    first, last = frame["observed_date"].min().normalize(), frame["observed_date"].max().normalize()
    span_days = (last - first).days
    if span_days < 6:
        pad = pd.Timedelta(hours=12 * (6 - span_days))
        first, last = first - pad, last + pad
    fig.update_xaxes(range=[first - pd.Timedelta(hours=12), last + pd.Timedelta(hours=12)],
                     tickformat="%d %b", dtick=86400000 if (last - first).days <= 14 else None)
    prices = pd.concat([frame["median_total_price"], frame["min_total_price"]]).dropna()
    if not prices.empty:
        low, high = float(prices.min()), float(prices.max())
        margin = max((high - low) * 0.15, high * 0.10)
        fig.update_yaxes(range=[max(0.0, low - margin), high + margin])
    fig.update_yaxes(title=f"Fare ({currency})", tickformat=",.0f")
    return fig


def style_figure(fig: go.Figure, height: int = 380) -> go.Figure:
    fig.update_layout(
        height=height,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={"family": "DM Sans, sans-serif", "color": "#eef2ff", "size": 13},
        margin={"l": 16, "r": 16, "t": 28, "b": 16},
        hoverlabel={"bgcolor": "#101a3d", "font": {"color": "#fff"}},
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "xanchor": "left", "x": 0, "bgcolor": "rgba(0,0,0,0)"},
    )
    fig.update_xaxes(gridcolor="rgba(255,255,255,.08)", zerolinecolor="rgba(255,255,255,.12)", automargin=True, tickfont={"color": "#dfe6ff"})
    fig.update_yaxes(gridcolor="rgba(255,255,255,.08)", zerolinecolor="rgba(255,255,255,.12)", automargin=True, tickfont={"color": "#dfe6ff"})
    return fig


def fare_curve_figure(curve: dict, today_lead: int | None, today_usd: float | None) -> go.Figure:
    df = pd.DataFrame(curve["points"]).sort_values("days_to_departure")
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=df["days_to_departure"], y=df["p75_price_usd"], mode="lines", line={"width": 0},
                             showlegend=False, hoverinfo="skip"))
    fig.add_trace(go.Scatter(x=df["days_to_departure"], y=df["p25_price_usd"], mode="lines", line={"width": 0},
                             fill="tonexty", fillcolor="rgba(143,208,255,.20)", name="Usual range",
                             hoverinfo="skip"))
    fig.add_trace(go.Scatter(x=df["days_to_departure"], y=df["median_price_usd"], mode="lines",
                             line={"color": "#ffc27a", "width": 3, "shape": "spline"}, name="Typical fare",
                             hovertemplate="%{x} days before<br>Typical: $%{y:,.0f}<extra></extra>"))
    fig.add_trace(go.Scatter(x=df["days_to_departure"], y=df["min_price_usd"], mode="lines",
                             line={"color": "#6ee7c8", "width": 2, "dash": "dot", "shape": "spline"}, name="Lowest seen",
                             hovertemplate="%{x} days before<br>Lowest: $%{y:,.0f}<extra></extra>"))
    if today_lead is not None and today_usd is not None:
        fig.add_trace(go.Scatter(x=[today_lead], y=[today_usd], mode="markers", name="Your dates",
                                 marker={"color": "#ffffff", "size": 13, "line": {"color": "#ff8a5b", "width": 3}},
                                 hovertemplate="Your dates<br>$%{y:,.0f}<extra></extra>"))
    fig.update_layout(hovermode="x unified")
    fig.update_xaxes(autorange="reversed", title="Days before departure")
    fig.update_yaxes(title="Fare (USD)", tickprefix="$")
    return style_figure(fig, 400)


def trip_cost_figure(heatmap: dict) -> go.Figure:
    df = pd.DataFrame(heatmap["cells"])
    total = df.pivot(index="stay_nights", columns="departure_date", values="total_trip_usd").sort_index()
    flight = df.pivot(index="stay_nights", columns="departure_date", values="flight_price_usd").sort_index()
    hotel = df.pivot(index="stay_nights", columns="departure_date", values="hotel_total_usd").sort_index()
    detail = [
        [
            f"Flight ${flight.iloc[i, j]:,.0f}<br>Hotel "
            + (f"${hotel.iloc[i, j]:,.0f}" if pd.notna(hotel.iloc[i, j]) else "n/a")
            for j in range(total.shape[1])
        ]
        for i in range(total.shape[0])
    ]
    fig = go.Figure(go.Heatmap(
        z=total.values, x=[nice_date(c) for c in total.columns], y=[f"{n} nights" for n in total.index],
        colorscale=[[0, "#6ee7c8"], [0.5, "#8fd0ff"], [1, "#ffc27a"]], xgap=4, ygap=4,
        text=total.values, texttemplate="$%{text:,.0f}", textfont={"color": "#0b1530", "size": 13},
        customdata=detail, showscale=False,
        hovertemplate="Leave %{x}<br>%{y}<br>Trip total $%{z:,.0f}<br>%{customdata}<extra></extra>",
    ))
    fig.update_xaxes(side="top", showgrid=False)
    fig.update_yaxes(showgrid=False, autorange="reversed")
    return style_figure(fig, 330)


# ---------------------------------------------------------------------------------------
# Header, destination picker and scene
# ---------------------------------------------------------------------------------------
wake_api()
try:
    routes = get_json("/api/v1/routes")
except (httpx.HTTPError, KeyError, ValueError) as exc:
    set_scene("cairo")
    load_error(exc)
    st.stop()

if not routes:
    set_scene("cairo")
    st.info("No destinations are available yet. Please check back soon.")
    st.stop()

route_for = {r["destination_iata"]: r["route_id"] for r in routes}
codes = list(route_for)

hero = st.container()
picked = st.pills(
    "Where do you want to go?", codes, selection_mode="single", default=codes[0], key="destination",
    format_func=lambda c: CITY_NAMES.get(c, c), label_visibility="collapsed",
)
code = picked or st.session_state.get("_last_destination", codes[0])  # pills can be un-clicked; keep the last pick
st.session_state["_last_destination"] = code
city = CITY_NAMES.get(code, code)
route_id = route_for[code]

set_scene(CITY_SCENE.get(code, "cairo"))

plane_icon = (
    "<svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='1.8' stroke-linecap='round' "
    "stroke-linejoin='round'><path d='M2.5 19.5 21 11 3 4l3.2 6.2L14 12l-7.8 1.8z'/></svg>"
)
with hero:
    html(
        f"""
        <div class='sf-hero'>
        <div class='sf-brand'>{plane_icon}SmartFare</div>
        <h1>Cairo to {escape(city)}</h1>
        <p>See what a trip to {escape(city)} costs, which dates are cheapest, and the best moment to book.</p>
        </div>
        """
    )

(plan_tab, flights_tab, hotels_tab, history_tab, alerts_tab) = st.tabs(
    ["Plan your trip", "Flight deals", "Hotel deals", "Price history", "Price alerts"]
)

# ---------------------------------------------------------------------------------------
# Plan your trip
# ---------------------------------------------------------------------------------------
with plan_tab:
    try:
        # Only plan trips that have not left yet; past dates stay visible in Price history.
        today_iso = date.today().isoformat()
        departures = [d for d in get_json(f"/api/v1/routes/{route_id}/departures") if d["departure_date"] >= today_iso]
        if not departures:
            st.info(f"We don't have upcoming travel dates for {city} yet.")
        else:
            labels = {trip_label(d): d for d in departures}
            choice = st.selectbox("When do you want to travel?", list(labels), key=f"dates_{route_id}")
            chosen = labels[choice]
            rec_path = f"/api/v1/routes/{route_id}/recommendation?departure_date={chosen['departure_date']}"
            if chosen.get("return_date"):
                rec_path += f"&return_date={chosen['return_date']}"
            rec = get_json(rec_path)
            cur = rec["currency_code"]

            verdicts = {
                "BOOK_NOW": ("Book now", "#6ee7c8"),
                "WAIT": ("Wait a little", "#ffb86b"),
            }
            title, colour = verdicts.get(rec["signal"], ("Fair price", "#8fd0ff"))
            html(
                f"""
                <div class='sf-verdict' style='--c:{colour}'><div class='dot'></div>
                <div><h3>{title}</h3><p>{escape(rec['reason'])}</p></div></div>
                """
            )

            usual = float(rec["route_median_price"])
            now_price = float(rec["current_price"])
            diff = (now_price / usual - 1) * 100 if usual else 0
            vs_usual = "About the usual price" if abs(diff) < 3 else f"{abs(diff):.0f}% {'below' if diff < 0 else 'above'} usual"
            items = [tile("Cheapest fare today", money(cur, now_price)),
                     tile("Usual fare", money(cur, usual), vs_usual)]
            # In preview mode these numbers are random sample values, not model output, so they stay hidden.
            if rec.get("drop_probability") is not None and not DEMO_MODE:
                items.append(tile("Chance the fare drops", f"{rec['drop_probability'] * 100:.0f}%", "an estimate, not a promise"))
                items.append(tile("Possible low", f"${rec['expected_min_price_p10']:,.0f}–{rec['expected_min_price_p50']:,.0f}", "USD, an estimate"))
            tiles(*items)

            heading("Where to search", "Compare current offers on a flight-search site.")
            b1, b2, b3 = st.columns(3)
            for column, label, partner in (
                (b1, "Aviasales", "aviasales"), (b2, "Google Flights", "google_flights"), (b3, "Skyscanner", "skyscanner"),
            ):
                column.link_button(
                    f"Open {label}",
                    build_flight_search_url(
                        route_id=route_id, departure_date=chosen["departure_date"], return_date=chosen.get("return_date"),
                        partner=partner,
                    ),
                    width="stretch",
                )

            windows = get_json(f"/api/v1/routes/{route_id}/cheapest-windows?limit=20").get("windows", [])
            if windows:
                heading("Cheapest dates to go", "Flight plus hotel, lowest total first.")
                for i, w in enumerate(windows[:5]):
                    hotel = w.get("hotel_total_price")
                    sub = f"Flight {money(cur, w['flight_price'])}" + (f"  ·  Hotel {money(cur, hotel)}" if hotel else "")
                    tag = "<span class='sf-tag'>Cheapest</span>" if i == 0 else ""
                    html(
                        f"""
                        <div class='sf-row{' best' if i == 0 else ''}'><div class='t'>Leave {nice_date(w['departure_date'])}{tag}</div>
                        <div class='s'>{escape(sub)}</div><div class='p'>{escape(money(cur, w['combined_total_price']))}</div></div>
                        """
                    )

            curve = get_json(f"/api/v1/routes/{route_id}/booking-curve?source=auto")
            if curve.get("points"):
                today_usd = next(
                    (float(w["flight_price_usd"]) for w in windows
                     if w["departure_date"] == chosen["departure_date"] and w.get("flight_price_usd") is not None),
                    None,
                )
                best = min(curve["points"], key=lambda p: p["median_price_usd"])
                note = "Based on sample prices while we collect real daily fares." if curve.get("is_synthetic") else "Based on fares we have tracked."
                heading("When fares are lowest", f"On this route, fares have usually been lowest around {best['days_to_departure']} days before departure. {note}")
                with st.container(border=True):
                    st.plotly_chart(
                        fare_curve_figure(curve, int(rec["days_to_departure"]), today_usd), width="stretch", theme=None,
                        config={"displayModeBar": False},
                    )

            grid = get_json(f"/api/v1/routes/{route_id}/trip-heatmap?stay_nights=3,5,7,10")
            if grid.get("cells"):
                heading("What a whole trip costs", "Flight plus hotel in USD, by leaving date and number of nights.")
                with st.container(border=True):
                    st.plotly_chart(trip_cost_figure(grid), width="stretch", theme=None, config={"displayModeBar": False})
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        load_error(exc)

# ---------------------------------------------------------------------------------------
# Flight deals
# ---------------------------------------------------------------------------------------
with flights_tab:
    try:
        offers = load_flight_snapshot()
        mine = offers[offers["route_id"] == route_id] if not offers.empty else offers
        priced = mine.dropna(subset=["price_egp"]) if not mine.empty else mine
        if priced.empty:
            st.info(f"No flight prices for {city} yet.")
        else:
            by_day = priced.groupby("departure_date", as_index=False).agg(price=("price_egp", "min"), offers=("offer_count", "sum"))
            by_day = by_day.sort_values("price").reset_index(drop=True)
            tiles(
                tile("Lowest fare", money("EGP", by_day["price"].min()), nice_date(by_day.loc[0, "departure_date"])),
                tile("Typical fare", money("EGP", priced["price_egp"].median())),
                tile("Dates compared", str(len(by_day))),
            )
            heading("Cheapest days to fly")
            for i, row in by_day.head(8).iterrows():
                tag = "<span class='sf-tag g'>Lowest</span>" if i == 0 else ""
                html(
                    f"""
                    <div class='sf-row{' best' if i == 0 else ''}'><div class='t'>{nice_date(row['departure_date'])}{tag}</div>
                    <div class='s'>{int(row['offers'])} offers found</div><div class='p'>{money('EGP', row['price'])}</div></div>
                    """
                )
            heading("Fares by day", "Lowest fare found for each travel date.")
            ordered = by_day.sort_values("departure_date")
            fig = go.Figure(go.Bar(
                x=[nice_date(d) for d in ordered["departure_date"]], y=ordered["price"],
                marker={"color": ["#ffc27a" if p == ordered["price"].min() else "rgba(143,208,255,.65)" for p in ordered["price"]],
                        "cornerradius": 6},
                hovertemplate="%{x}<br>EGP %{y:,.0f}<extra></extra>",
            ))
            fig.update_yaxes(title="Fare (EGP)", rangemode="tozero")
            with st.container(border=True):
                st.plotly_chart(style_figure(fig, 340), width="stretch", theme=None, config={"displayModeBar": False})
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        load_error(exc)

# ---------------------------------------------------------------------------------------
# Hotel deals
# ---------------------------------------------------------------------------------------
with hotels_tab:
    try:
        hotels = load_hotel_snapshot()
        stays = hotels[hotels["city_iata"] == code].dropna(subset=["price_per_night_egp"]) if not hotels.empty else hotels
        if stays.empty:
            st.info(f"No hotel prices for {city} yet.")
        else:
            lo, hi = int(stays["price_per_night_egp"].min()), int(stays["price_per_night_egp"].max())
            c1, c2, c3 = st.columns([2, 2, 1.4])
            order = c1.selectbox("Sort by", ["Lowest price", "Best rated"], key=f"sort_{code}")
            budget = c2.slider("Budget per night (EGP)", lo, hi, hi, step=50, key=f"budget_{code}") if hi > lo else hi
            free_only = c3.checkbox("Free cancellation", key=f"free_{code}")
            shown = stays[stays["price_per_night_egp"] <= budget]
            if free_only and "free_cancellation" in shown:
                shown = shown[shown["free_cancellation"].fillna(False).astype(bool)]
            shown = shown.sort_values("rating", ascending=False) if order == "Best rated" else shown.sort_values("price_per_night_egp")

            if shown.empty:
                st.info("Nothing matches those filters. Try raising your budget.")
            else:
                first = shown.iloc[0]
                stay = f"{nice_date(first['check_in'])} to {nice_date(first['check_out'])}" if pd.notna(first.get("check_in")) else ""
                tiles(
                    tile("Lowest per night", money("EGP", stays["price_per_night_egp"].min())),
                    tile("Typical per night", money("EGP", stays["price_per_night_egp"].median())),
                    tile("Stays shown", str(len(shown)), stay),
                )
                for i, h in enumerate(shown.head(12).to_dict("records")):
                    bits = []
                    if pd.notna(h.get("rating")):
                        reviews = h.get("reviews") if pd.notna(h.get("reviews")) else h.get("review_count")
                        bits.append(f"★ {h['rating']:.1f}" + (f" ({int(reviews):,} reviews)" if pd.notna(reviews) else ""))
                    if isinstance(h.get("type"), str):
                        bits.append(h["type"].capitalize())
                    if pd.notna(h.get("hotel_class")):
                        bits.append(f"{int(h['hotel_class'])}-star")
                    if h.get("free_cancellation") is True:
                        bits.append("Free cancellation")
                    total = f"  ·  {money('EGP', h['total_price_egp'])} total" if pd.notna(h.get("total_price_egp")) else ""
                    amen = h.get("amenities") if isinstance(h.get("amenities"), str) else ""
                    html(
                        f"""
                        <div class='sf-row'><div class='t'>{escape(str(h['name']))}</div>
                        <div class='s'>{escape('  ·  '.join(bits))}{('<br>' + escape(amen)) if amen else ''}</div>
                        <div class='p'>{money('EGP', h['price_per_night_egp'])}<div class='s' style='text-align:right'>per night{escape(total)}</div></div></div>
                        """
                    )
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        load_error(exc)

# ---------------------------------------------------------------------------------------
# Price history
# ---------------------------------------------------------------------------------------
with history_tab:
    try:
        departures = get_json(f"/api/v1/routes/{route_id}/departures")
        if not departures:
            st.info(f"We don't have price history for {city} yet.")
        else:
            labels = {trip_label(d): d for d in departures}
            choice = st.selectbox("Travel dates", list(labels), key=f"hist_dates_{route_id}")
            dates = labels[choice]
            path = f"/api/v1/routes/{route_id}/price-history?departure_date={dates['departure_date']}"
            if dates.get("return_date"):
                path += f"&return_date={dates['return_date']}"
            points = get_json(path)["points"]
            if points:
                providers = sorted({p["provider"] for p in points})
                points = [p for p in points if p["provider"] == providers[0]]
                currencies = sorted({p["currency_code"] for p in points})
                cabins = sorted({p["cabin_class"] for p in points if p.get("cabin_class")})
                f1, f2 = st.columns(2)
                currency = f1.selectbox("Currency", currencies, key=f"hist_cur_{route_id}") if len(currencies) > 1 else currencies[0]
                points = [p for p in points if p["currency_code"] == currency]
                if cabins:
                    cabin = f2.selectbox("Cabin", [c.replace("_", " ").title() for c in cabins], key=f"hist_cab_{route_id}") if len(cabins) > 1 else cabins[0].replace("_", " ").title()
                    points = [p for p in points if (p.get("cabin_class") or "").replace("_", " ").title() == cabin]
            if not points:
                st.info("No price history for these dates yet.")
            else:
                frame = pd.DataFrame(points)
                frame["observed_date"] = pd.to_datetime(frame["observed_date"])
                latest = max(points, key=lambda p: p["observed_date"])  # the API lists newest first
                tiles(
                    tile("Lowest fare lately", money(currency, latest["min_total_price"])),
                    tile("Typical fare lately", money(currency, latest["median_total_price"])),
                    tile("Days tracked", str(frame["observed_date"].nunique())),
                )
                frame = frame.sort_values("observed_date")
                days_tracked = frame["observed_date"].dt.normalize().nunique()
                fig = fare_history_figure(frame, currency)
                heading("How the fare has moved", "Each point is one day we checked.")
                if days_tracked < 2:
                    st.info("We've only checked this trip once so far, so there's no trend yet. "
                            "A new point is added each time the daily price check covers these dates.")
                with st.container(border=True):
                    st.plotly_chart(style_figure(fig, 380), width="stretch", theme=None, config={"displayModeBar": False})
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        load_error(exc)

# ---------------------------------------------------------------------------------------
# Price alerts
# ---------------------------------------------------------------------------------------
with alerts_tab:
    try:
        heading(f"Tell me when a flight to {city} gets cheaper", "We'll post a message when the fare reaches your target.")
        with st.form("create_alert_form"):
            a_dep = st.date_input("Travel date", value=date.today() + timedelta(days=30), min_value=date.today())
            a_target = st.number_input("Alert me at or below (USD)", min_value=10.0, max_value=5000.0, value=200.0, step=5.0)
            # Slack is offered only when a Slack webhook is configured for this installation.
            channel_options = list(CHANNELS)
            if not _setting("SLACK_WEBHOOK_URL"):
                channel_options = ["Telegram"]
            a_channel = st.selectbox("Send it to", channel_options)
            where = "Slack or Telegram channel" if len(channel_options) > 1 else "Telegram chat"
            st.caption(f"Alerts go to the {where} set up for this SmartFare installation.")
            if st.form_submit_button("Create alert", width="stretch"):
                resp = api_send(
                    "POST", "/api/v1/alerts",
                    json={"route_id": route_id, "departure_date": a_dep.isoformat(), "target_price_usd": a_target,
                          "channel": CHANNELS[a_channel], "contact": None},
                    timeout=15.0,
                )
                resp.raise_for_status()
                when = f"Cairo to {city} on {nice_date(a_dep.isoformat())} drops to ${a_target:,.0f} or less"
                if DEMO_MODE:
                    # Sample fare for that date, converted to USD, so the message can say where it stands.
                    sample = demo_get(f"/api/v1/routes/{route_id}/recommendation?departure_date={a_dep.isoformat()}")
                    fare_usd = float(sample["current_price"]) / EGP_PER_USD
                    status = (
                        f"Good news: the sample fare is already ${fare_usd:,.0f}, at or below your target."
                        if fare_usd <= a_target else
                        f"The sample fare is ${fare_usd:,.0f} now, above your target."
                    )
                    sent = send_preview_alert(
                        f"✈️ SmartFare price alert\nCairo to {city}, {nice_date(a_dep.isoformat())}\n"
                        f"Target: ${a_target:,.0f} or less\n{status}",
                        CHANNELS[a_channel],
                    )
                    if sent:
                        st.success(f"Alert added and a message was sent to {' and '.join(sent)}. {status}")
                    else:
                        st.success(f"Alert added. In the full app we'd message you when {when}.")
                else:
                    created = resp.json()
                    sent = [name.capitalize() for name in created.get("notified", [])]
                    fare = created.get("current_price_usd")
                    status = ""
                    if fare is not None:
                        fare = float(fare)
                        status = (
                            f" The latest fare is already ${fare:,.0f}, at or below your target."
                            if fare <= a_target else
                            f" The latest fare is ${fare:,.0f}, above your target."
                        )
                    if sent:
                        st.success(f"Alert added and a message was sent to {' and '.join(sent)}.{status}")
                    else:
                        st.success(f"Done. We'll tell you if {when}.{status}")

        active = get_json_live("/api/v1/alerts?active_only=true")
        heading("Your alerts")
        if not active:
            st.info("You don't have any alerts yet.")
        for a in active:
            dest = CITY_NAMES.get(a["route_id"].split("-")[-1], a["route_id"])
            left, right = st.columns([5, 1.2], vertical_alignment="center")
            with left:
                html(
                    f"""
                    <div class='sf-row'><div class='t'>Cairo to {escape(dest)}</div>
                    <div class='s'>Travelling {nice_date(a['departure_date'])}</div>
                    <div class='p'>${float(a['target_price_usd']):,.0f}</div></div>
                    """
                )
            if right.button("Remove", key=f"remove_{a['alert_id']}", width="stretch"):
                api_send("DELETE", f"/api/v1/alerts/{a['alert_id']}", timeout=15.0).raise_for_status()
                st.rerun()
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        load_error(exc)
