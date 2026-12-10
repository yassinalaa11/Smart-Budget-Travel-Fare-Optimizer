"""Read dashboard data from Delta tables in Databricks (optional data source).

Turn it on with SMARTFARE_DATA_SOURCE=databricks and these settings (Streamlit secrets or
environment variables):

    DATABRICKS_SERVER_HOSTNAME   e.g. dbc-1234abcd-5678.cloud.databricks.com
    DATABRICKS_HTTP_PATH         e.g. /sql/1.0/warehouses/abcdef1234567890
    DATABRICKS_TOKEN             a personal access token (keep it in secrets, never in Git)
    SMARTFARE_DATABRICKS_SCHEMA  optional, defaults to workspace.smartfare

The tables are created by scripts/load_to_databricks.py from the CSVs in data/.
Only read-only views are served from Databricks; any API path not handled here returns
None so the dashboard falls back to its sample data for that view.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from urllib.parse import parse_qs, urlparse

DEFAULT_SCHEMA = "workspace.smartfare"
_ROUTE_RE = re.compile(r"^[A-Z]{3}-[A-Z]{3}$")
_SCHEMA_RE = re.compile(r"^[A-Za-z0-9_]+(\.[A-Za-z0-9_]+)?$")

# Fetches rows for a SQL statement with named parameters, as a list of dicts.
Runner = Callable[[str, dict], list[dict]]


def make_runner(server_hostname: str, http_path: str, access_token: str) -> Runner:
    """Return a function that runs a query on a Databricks SQL warehouse."""
    from databricks import sql  # imported here so the dashboard runs without the package

    def run(statement: str, params: dict) -> list[dict]:
        with sql.connect(server_hostname=server_hostname, http_path=http_path,
                         access_token=access_token) as conn:
            with conn.cursor() as cursor:
                cursor.execute(statement, params)
                columns = [c[0] for c in cursor.description]
                return [dict(zip(columns, row)) for row in cursor.fetchall()]

    return run


def _iso(value) -> str | None:
    return value.isoformat() if hasattr(value, "isoformat") else (str(value) if value is not None else None)


def _num(value) -> float | None:
    return float(value) if value is not None else None


def _route_parts(path: str) -> tuple[str, str, str] | None:
    segments = path.split("/")
    route_id = segments[segments.index("routes") + 1]
    if not _ROUTE_RE.match(route_id):
        return None
    origin, destination = route_id.split("-")
    return route_id, origin, destination


class DatabricksSource:
    """Answers dashboard API paths with queries on the SmartFare Delta tables."""

    def __init__(self, run: Runner, schema: str = DEFAULT_SCHEMA):
        if not _SCHEMA_RE.match(schema):
            raise ValueError(f"Invalid schema name: {schema!r}")
        self.run = run
        self.schema = schema

    def table(self, name: str) -> str:
        return f"{self.schema}.{name}"

    # ---- views ------------------------------------------------------------------------
    def routes(self) -> list[dict]:
        rows = self.run(
            f"SELECT DISTINCT origin, destination FROM {self.table('cai_international_flights')} "
            "ORDER BY destination", {})
        return [{"route_id": f"{r['origin']}-{r['destination']}", "origin_iata": r["origin"],
                 "destination_iata": r["destination"]} for r in rows]

    def flight_snapshot(self, limit: int) -> list[dict]:
        rows = self.run(f"""
            SELECT to_date(collected_at) AS observed_date,
                   concat(origin, '-', destination) AS route_id,
                   to_date(flight_date) AS flight_date,
                   min(price_egp) AS min_price,
                   percentile_approx(price_egp, 0.5) AS median_price,
                   count(*) AS offer_count
            FROM {self.table('cai_international_flights')}
            WHERE price_egp IS NOT NULL
            GROUP BY 1, 2, 3
            ORDER BY observed_date DESC, route_id, flight_date
            LIMIT :limit""", {"limit": limit})
        return [{
            "observed_date": _iso(r["observed_date"]),
            "route_id": r["route_id"],
            "flight_date": _iso(r["flight_date"]),
            "departure_date": _iso(r["flight_date"]),
            "return_date": None,
            "price_egp": _num(r["min_price"]),
            "min_total_price": _num(r["min_price"]),
            "median_total_price": _num(r["median_price"]),
            "currency_code": "EGP",
            "offer_count": int(r["offer_count"]),
            "response_count": 1,
        } for r in rows]

    def hotel_snapshot(self, limit: int) -> list[dict]:
        rows = self.run(f"""
            SELECT to_date(collected_at) AS observed_date, destination, name, type, hotel_class,
                   rating, reviews, to_date(check_in) AS check_in, to_date(check_out) AS check_out,
                   price_per_night_egp, total_price_egp, free_cancellation, amenities
            FROM {self.table('destination_hotels')}
            ORDER BY observed_date DESC, destination, price_per_night_egp
            LIMIT :limit""", {"limit": limit})
        return [{
            "observed_date": _iso(r["observed_date"]),
            "city_iata": r["destination"],
            "name": r["name"],
            "type": r["type"],
            "hotel_class": _num(r["hotel_class"]),
            "rating": _num(r["rating"]),
            "reviews": _num(r["reviews"]),
            "check_in": _iso(r["check_in"]),
            "check_out": _iso(r["check_out"]),
            "nightly_price": _num(r["price_per_night_egp"]),
            "price_per_night_egp": _num(r["price_per_night_egp"]),
            "total_price_egp": _num(r["total_price_egp"]),
            "median_total_price": _num(r["total_price_egp"]),
            "observation_count": 1,
            "free_cancellation": bool(r["free_cancellation"]) if r["free_cancellation"] is not None else None,
            "amenities": r["amenities"],
        } for r in rows]

    def price_history(self, origin: str, destination: str, route_id: str) -> dict:
        """Daily lowest and median fares over the last 60 days of tracked history for a route."""
        rows = self.run(f"""
            WITH daily AS (
                SELECT to_date(collected_at) AS observed_date,
                       min(price_egp) AS min_price,
                       percentile_approx(price_egp, 0.5) AS median_price,
                       max(CASE WHEN lower(CAST(is_synthetic AS STRING)) = 'true' THEN 1 ELSE 0 END) AS any_synthetic
                FROM {self.table('historical_flights')}
                WHERE origin = :origin AND destination = :destination AND price_egp IS NOT NULL
                GROUP BY 1
            )
            SELECT * FROM daily
            WHERE observed_date > (SELECT max(observed_date) FROM daily) - INTERVAL 60 DAYS
            ORDER BY observed_date""", {"origin": origin, "destination": destination})
        points = [{
            "provider": "databricks",
            "currency_code": "EGP",
            "cabin_class": "ECONOMY",
            "contains_demo_data": bool(r["any_synthetic"]),
            "min_total_price": _num(r["min_price"]),
            "median_total_price": _num(r["median_price"]),
            "observed_date": _iso(r["observed_date"]),
        } for r in rows]
        return {"route_id": route_id, "points": points}

    def booking_curve(self, origin: str, destination: str, route_id: str) -> dict:
        """Fare percentiles by days before departure (1 to 90) across the route's history."""
        rows = self.run(f"""
            SELECT datediff(to_date(flight_date), to_date(collected_at)) AS days_to_departure,
                   min(price_usd) AS min_price,
                   percentile_approx(price_usd, 0.25) AS p25,
                   percentile_approx(price_usd, 0.5) AS p50,
                   percentile_approx(price_usd, 0.75) AS p75,
                   max(CASE WHEN lower(CAST(is_synthetic AS STRING)) = 'true' THEN 1 ELSE 0 END) AS any_synthetic
            FROM {self.table('historical_flights')}
            WHERE origin = :origin AND destination = :destination AND price_usd IS NOT NULL
            GROUP BY 1
            HAVING days_to_departure BETWEEN 1 AND 90
            ORDER BY 1""", {"origin": origin, "destination": destination})
        points = [{
            "days_to_departure": int(r["days_to_departure"]),
            "min_price_usd": round(_num(r["min_price"]), 2),
            "p25_price_usd": round(_num(r["p25"]), 2),
            "median_price_usd": round(_num(r["p50"]), 2),
            "p75_price_usd": round(_num(r["p75"]), 2),
        } for r in rows]
        synthetic = any(r["any_synthetic"] for r in rows)
        return {"route_id": route_id, "points": points, "is_synthetic": synthetic,
                "source": "databricks_historical_flights"}

    # ---- dispatch ---------------------------------------------------------------------
    def get(self, path: str):
        """Return data for an API path, or None when Databricks does not serve that view."""
        parsed = urlparse(path)
        route = parsed.path
        query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        limit = max(1, min(int(query.get("limit", 2000) or 2000), 5000))

        if route == "/api/v1/routes":
            return self.routes()
        if route == "/api/v1/serpapi/flights":
            return self.flight_snapshot(limit)
        if route == "/api/v1/serpapi/hotels":
            return self.hotel_snapshot(limit)
        if route.startswith("/api/v1/routes/") and route.endswith(("/price-history", "/booking-curve")):
            parts = _route_parts(route)
            if parts is None:
                return None
            route_id, origin, destination = parts
            if route.endswith("/price-history"):
                return self.price_history(origin, destination, route_id)
            return self.booking_curve(origin, destination, route_id)
        return None
