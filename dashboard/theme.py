"""Page look for the dashboard: animated sky, takeoff animation, and destination photo backgrounds.

Destination photos are optional. Put one image per destination in dashboard/static/destinations/
named with the lowercase airport code (dxb.jpg, jed.jpg, ...). Without a photo the sky is shown.
"""

from pathlib import Path

import streamlit as st

STATIC_DIR = Path(__file__).parent / "static" / "destinations"
IMAGE_SUFFIXES = (".jpg", ".jpeg", ".webp", ".png")

CITY_NAMES = {
    "DXB": "Dubai",
    "AUH": "Abu Dhabi",
    "JED": "Jeddah",
    "RUH": "Riyadh",
    "DOH": "Doha",
    "KWI": "Kuwait City",
    "AMM": "Amman",
    "IST": "Istanbul",
    "ATH": "Athens",
    "FCO": "Rome",
    "CDG": "Paris",
    "FRA": "Frankfurt",
    "LHR": "London",
    "JFK": "New York",
    "YYZ": "Toronto",
    "BOM": "Mumbai",
}

# Material Design "flight" icon (Apache 2.0), pointing up; the stylesheet rotates it to face right.
PLANE_SVG = (
    "data:image/svg+xml;utf8,"
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'>"
    "<path fill='white' d='M21 16v-2l-8-5V3.5c0-.83-.67-1.5-1.5-1.5S10 2.67 10 3.5V9l-8 5v2l8-2.5V19l-2 "
    "1.5V22l3.5-1 3.5 1v-1.5L13 19v-5.5l8 2.5z'/></svg>"
)

BASE_CSS = """
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
html, body, [class*="css"] { font-family: 'Inter', sans-serif; }
#MainMenu, footer, [data-testid="stAppDeployButton"] { visibility: hidden; }

.stApp {
    background: linear-gradient(180deg, #4aa8f0 0%, #8fd0fa 38%, #d9f0ff 78%, #f4fbff 100%);
    background-attachment: fixed;
}
[data-testid="stHeader"], [data-testid="stAppViewContainer"], [data-testid="stMain"] {
    background: transparent;
}
[data-testid="stAppViewContainer"] { position: relative; z-index: 2; }
.block-container { padding-top: 3.5rem; max-width: 1180px; }

.sf-photo, .sf-clouds, .sf-shade {
    position: fixed; inset: 0; pointer-events: none;
}
.sf-photo { z-index: -3; background-size: cover; background-position: center; }
.sf-shade { z-index: -2; background: linear-gradient(180deg, rgba(8, 32, 80, 0.55) 0%, rgba(8, 32, 80, 0.10) 38%, rgba(255, 255, 255, 0) 100%); }
.sf-clouds {
    z-index: -1;
    background-image:
        radial-gradient(ellipse 220px 54px at 12% 14%, rgba(255, 255, 255, 0.95), transparent 70%),
        radial-gradient(ellipse 300px 70px at 38% 28%, rgba(255, 255, 255, 0.85), transparent 70%),
        radial-gradient(ellipse 240px 60px at 64% 12%, rgba(255, 255, 255, 0.9), transparent 70%),
        radial-gradient(ellipse 340px 80px at 86% 34%, rgba(255, 255, 255, 0.8), transparent 70%),
        radial-gradient(ellipse 260px 64px at 25% 62%, rgba(255, 255, 255, 0.7), transparent 70%),
        radial-gradient(ellipse 300px 70px at 72% 70%, rgba(255, 255, 255, 0.65), transparent 70%);
    background-repeat: repeat-x;
    background-size: 1400px 100%;
    filter: blur(3px);
    animation: sfDrift 120s linear infinite;
}
@keyframes sfDrift { from { background-position-x: 0; } to { background-position-x: 1400px; } }
@keyframes sfFadeA { from { opacity: 0; } to { opacity: 1; } }
@keyframes sfFadeB { from { opacity: 0; } to { opacity: 1; } }
.sf-photo.fade-a { animation: sfFadeA 0.9s ease-out; }
.sf-photo.fade-b { animation: sfFadeB 0.9s ease-out; }

.sf-plane { position: fixed; left: 0; bottom: 8vh; width: 96px; height: 96px; z-index: 5; pointer-events: none; opacity: 0; }
.sf-plane::before {
    content: ""; position: absolute; inset: 0; transform: rotate(90deg);
    background: url("__PLANE__") center / contain no-repeat;
    filter: drop-shadow(0 4px 6px rgba(15, 40, 90, 0.35));
}
.sf-plane::after {
    content: ""; position: absolute; right: 78%; top: 47%; width: 260px; height: 7px; border-radius: 8px;
    background: linear-gradient(to left, rgba(255, 255, 255, 0.9), rgba(255, 255, 255, 0));
    filter: blur(2px);
}
@keyframes sfTakeoffA {
    0% { transform: translate(-14vw, 0) rotate(-3deg); opacity: 0; }
    10% { opacity: 1; }
    55% { transform: translate(45vw, -36vh) rotate(-20deg); opacity: 1; }
    100% { transform: translate(118vw, -86vh) rotate(-28deg); opacity: 0; }
}
@keyframes sfTakeoffB {
    0% { transform: translate(-14vw, 0) rotate(-3deg); opacity: 0; }
    10% { opacity: 1; }
    55% { transform: translate(45vw, -36vh) rotate(-20deg); opacity: 1; }
    100% { transform: translate(118vw, -86vh) rotate(-28deg); opacity: 0; }
}
.sf-plane.take-a { animation: sfTakeoffA 2.6s ease-in forwards; }
.sf-plane.take-b { animation: sfTakeoffB 2.6s ease-in forwards; }

.sf-hero { padding: 6px 4px 18px 4px; color: #ffffff; text-shadow: 0 2px 14px rgba(8, 32, 80, 0.45); }
.sf-hero .brand { font-size: 1.05rem; font-weight: 700; letter-spacing: 0.04em; opacity: 0.95; }
.sf-hero h1 { margin: 4px 0 0 0; padding: 0; font-size: 3.1rem; font-weight: 800; line-height: 1.08; color: #ffffff; }
.sf-hero p { margin: 8px 0 0 0; font-size: 1.1rem; opacity: 0.95; }

[data-testid="stTabs"] {
    background: rgba(255, 255, 255, 0.78); backdrop-filter: blur(7px); -webkit-backdrop-filter: blur(7px);
    border-radius: 22px; padding: 10px 24px 26px 24px; box-shadow: 0 12px 40px rgba(15, 40, 90, 0.18);
}
button[data-baseweb="tab"] { font-weight: 600; padding: 12px 14px; }
div[data-testid="stMetric"] {
    background: #ffffff; border: 1px solid #e2e8f0; border-radius: 14px;
    padding: 14px 16px; box-shadow: 0 1px 3px rgba(15, 23, 42, 0.06);
}
div[data-testid="stMetricLabel"] { color: #64748b; }
div[data-testid="stDataFrame"] { border-radius: 12px; overflow: hidden; }

[data-testid="stSelectbox"] label p { font-weight: 600; }
.sf-search-label { color: #ffffff; font-weight: 700; font-size: 1.0rem; margin: 0 0 2px 2px; text-shadow: 0 1px 8px rgba(8, 32, 80, 0.5); }

@media (prefers-reduced-motion: reduce) {
    .sf-clouds, .sf-plane, .sf-photo { animation: none !important; }
    .sf-plane { display: none; }
}
@media (max-width: 700px) {
    .sf-hero h1 { font-size: 2.2rem; }
    [data-testid="stTabs"] { padding: 8px 10px 18px 10px; }
}
"""


def city_label(iata: str) -> str:
    """Return a traveler-friendly city name for an airport code, falling back to the code itself."""
    return CITY_NAMES.get(iata.upper(), iata.upper())


def destination_photo_url(iata: str | None) -> str | None:
    """Return the served URL of the photo for an airport code, or None when no photo file exists."""
    if not iata:
        return None
    for suffix in IMAGE_SUFFIXES:
        if (STATIC_DIR / f"{iata.lower()}{suffix}").exists():
            return f"app/static/destinations/{iata.lower()}{suffix}"
    return None


def _flip(key: str) -> str:
    """Return 'a' or 'b', alternating each call, so a CSS animation restarts when its class name changes."""
    state = st.session_state
    state[key] = 1 - state.get(key, 0)
    return "ab"[state[key]]


def apply_theme(iata: str | None) -> None:
    """Draw the sky, the destination photo (if any), and replay the takeoff animation on every rerun."""
    state = st.session_state
    if state.get("_photo_dest") != iata:
        state["_photo_dest"] = iata
        state["_photo_fade"] = _flip("_photo_toggle")
    fade = state.get("_photo_fade", "a")
    takeoff = _flip("_plane_toggle")

    photo_url = destination_photo_url(iata)
    photo_layer = f'<div class="sf-photo fade-{fade}" style="background-image:url(\'{photo_url}\')"></div>' if photo_url else ""
    shade_layer = '<div class="sf-shade"></div>'
    cloud_opacity = "0.22" if photo_url else "0.9"

    css = BASE_CSS.replace("__PLANE__", PLANE_SVG) + f".sf-clouds {{ opacity: {cloud_opacity}; }}"
    html = (
        f"<style>{css}</style>"
        f"{photo_layer}{shade_layer}"
        '<div class="sf-clouds"></div>'
        f'<div class="sf-plane take-{takeoff}"></div>'
    )
    st.markdown(html, unsafe_allow_html=True)


def hero(iata: str | None) -> None:
    """Draw the page title, mentioning the chosen destination when there is one."""
    title = f"Cairo to {city_label(iata)}" if iata else "Where to next?"
    html = (
        '<div class="sf-hero">'
        '<div class="brand">✈️ SMARTFARE</div>'
        f"<h1>{title}</h1>"
        "<p>Compare flights and hotels from Cairo, and see when it is best to book.</p>"
        "</div>"
    )
    st.markdown(html, unsafe_allow_html=True)
