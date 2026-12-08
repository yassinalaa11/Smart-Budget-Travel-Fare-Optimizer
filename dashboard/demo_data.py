"""Offline sample data that mimics the API responses the dashboard reads.

Set SMARTFARE_DEMO=1 to make the dashboard use these answers instead of calling the API,
so the pages can be previewed and restyled without the backend or a database.
"""

import math
import random
from datetime import date, timedelta
from urllib.parse import parse_qs, urlparse

ROUTES = {
    "CAI-LHR": ("LHR", "London", 24000),
    "CAI-CDG": ("CDG", "Paris", 22500),
    "CAI-FRA": ("FRA", "Frankfurt", 21500),
    "CAI-FCO": ("FCO", "Rome", 19500),
    "CAI-IST": ("IST", "Istanbul", 11000),
    "CAI-ATH": ("ATH", "Athens", 16000),
    "CAI-DXB": ("DXB", "Dubai", 13500),
    "CAI-DOH": ("DOH", "Doha", 13400),
    "CAI-AUH": ("AUH", "Abu Dhabi", 14000),
    "CAI-JED": ("JED", "Jeddah", 10100),
    "CAI-RUH": ("RUH", "Riyadh", 9300),
    "CAI-AMM": ("AMM", "Amman", 11800),
    "CAI-JFK": ("JFK", "New York", 38000),
    "CAI-YYZ": ("YYZ", "Toronto", 41000),
    "CAI-BOM": ("BOM", "Mumbai", 21000),
}
EGP_PER_USD = 49.0
TODAY = date.today()
# Sample trips start a few weeks after today, so the preview never offers dates that have passed.
FIRST_DEPARTURE = TODAY + timedelta(days=22)


def _rng(*parts) -> random.Random:
    """Return a random generator seeded from the given parts so results stay stable between reruns."""
    return random.Random("|".join(str(p) for p in parts))


def _route_id(path: str) -> str:
    """Extract the route id from a path such as /api/v1/routes/CAI-DXB/departures."""
    segments = path.split("/")
    return segments[segments.index("routes") + 1]


def _routes() -> list[dict]:
    return [
        {"route_id": rid, "origin_iata": "CAI", "destination_iata": info[0]}
        for rid, info in ROUTES.items()
    ]


def _departures(route_id: str) -> list[dict]:
    first = FIRST_DEPARTURE
    items = []
    for offset in (0, 7, 14, 21):
        dep = first + timedelta(days=offset)
        items.append({"departure_date": dep.isoformat(), "return_date": None})
        items.append({"departure_date": dep.isoformat(), "return_date": (dep + timedelta(days=7)).isoformat()})
    return items


def _recommendation(route_id: str, query: dict) -> dict:
    base = ROUTES[route_id][2]
    rng = _rng(route_id, query.get("departure_date"))
    current = round(base * rng.uniform(0.82, 1.12))
    median = base
    rank = min(max((current - base * 0.7) / (base * 0.6), 0.02), 0.98)
    signal = "BOOK_NOW" if rank < 0.4 else "WAIT" if rank > 0.65 else "NEUTRAL"
    dep = date.fromisoformat(query.get("departure_date", FIRST_DEPARTURE.isoformat()))
    reasons = {
        "BOOK_NOW": "The current fare is in the lower part of what this route usually costs.",
        "WAIT": "The current fare is above the typical price and a drop is likely.",
        "NEUTRAL": "The current fare is close to the typical price for this route.",
    }
    return {
        "days_to_departure": (dep - TODAY).days,
        "contains_demo_data": True,
        "signal": signal,
        "model_stage": "demo",
        "reason": reasons[signal],
        "currency_code": "EGP",
        "current_price": current,
        "route_median_price": median,
        "percentile_rank": round(rank, 2),
        "confidence": "medium",
        "drop_probability": round(rng.uniform(0.1, 0.6), 3),
        "expected_min_price_p10": round(current / EGP_PER_USD * 0.88),
        "expected_min_price_p50": round(current / EGP_PER_USD * 0.97),
        "expected_min_price_p90": round(current / EGP_PER_USD * 1.12),
    }


def _windows(route_id: str) -> dict:
    base = ROUTES[route_id][2]
    rows = []
    for i, dep in enumerate(_departures(route_id)[::2]):
        rng = _rng(route_id, i)
        flight = round(base * rng.uniform(0.85, 1.1))
        hotel = round(rng.uniform(4500, 9500))
        rows.append({
            "departure_date": dep["departure_date"],
            "flight_price": flight,
            "flight_price_usd": round(flight / EGP_PER_USD, 2),
            "hotel_total_price": hotel,
            "hotel_total_price_usd": round(hotel / EGP_PER_USD, 2),
            "combined_total_price": flight + hotel,
            "combined_total_price_usd": round((flight + hotel) / EGP_PER_USD, 2),
        })
    return {"route_id": route_id, "windows": sorted(rows, key=lambda r: r["combined_total_price"])}


def _booking_curve(route_id: str) -> dict:
    base_usd = ROUTES[route_id][2] / EGP_PER_USD
    points = []
    for days in range(1, 91, 3):
        shape = 1.25 - 0.25 * (1 - math.exp(-days / 25)) + 0.12 * math.exp(-((days - 40) ** 2) / 500)
        median = base_usd * (1.05 - 0.2 * min(days, 60) / 60 + 0.25 * math.exp(-days / 6))
        points.append({
            "days_to_departure": days,
            "min_price_usd": round(median * 0.82, 2),
            "p25_price_usd": round(median * 0.92, 2),
            "median_price_usd": round(median, 2),
            "p75_price_usd": round(median * shape * 0.95 + median * 0.1, 2),
        })
    return {"route_id": route_id, "points": points, "is_synthetic": True, "source": "synthetic_demo"}


def _heatmap(route_id: str) -> dict:
    base_usd = ROUTES[route_id][2] / EGP_PER_USD
    cells = []
    for dep in _departures(route_id)[::2]:
        for nights in (3, 5, 7, 10):
            rng = _rng(route_id, dep["departure_date"], nights)
            flight = round(base_usd * rng.uniform(0.85, 1.1), 2)
            hotel = round(nights * rng.uniform(45, 85), 2)
            cells.append({
                "stay_nights": nights,
                "departure_date": dep["departure_date"],
                "flight_price_usd": flight,
                "hotel_total_usd": hotel,
                "total_trip_usd": round(flight + hotel, 2),
            })
    return {"route_id": route_id, "cells": cells}


def _price_history(route_id: str, query: dict) -> dict:
    base = ROUTES[route_id][2]
    points = []
    for i in range(30):
        rng = _rng(route_id, i)
        day = TODAY - timedelta(days=29 - i)
        low = round(base * (0.95 + 0.004 * i + rng.uniform(-0.05, 0.05)))
        points.append({
            "provider": "serpapi",
            "currency_code": "EGP",
            "cabin_class": "ECONOMY",
            "contains_demo_data": True,
            "min_total_price": low,
            "median_total_price": round(low * 1.22),
            "observed_date": day.isoformat(),
        })
    return {"route_id": route_id, "points": points}


def _serpapi_flights() -> list[dict]:
    rows = []
    for rid, (iata, city, base) in ROUTES.items():
        for i in range(12):
            rng = _rng(rid, i)
            dep = FIRST_DEPARTURE + timedelta(days=i)
            price = round(base * rng.uniform(0.85, 1.3))
            rows.append({
                "observed_date": TODAY.isoformat(),
                "route_id": rid,
                "flight_date": dep.isoformat(),
                "departure_date": dep.isoformat(),
                "return_date": None,
                "price_egp": price,
                "min_total_price": price,
                "median_total_price": round(price * 1.2),
                "currency_code": "EGP",
                "offer_count": rng.randint(3, 12),
                "response_count": 1,
            })
    return rows


def _serpapi_hotels() -> list[dict]:
    names = ["Skyline Suites", "Palm Court Hotel", "City Hub Hostel", "Grand Marina", "Old Town Inn", "Garden View Apartments"]
    rows = []
    for rid, (iata, city, base) in ROUTES.items():
        for i, name in enumerate(names):
            rng = _rng(rid, name)
            nightly = round(rng.uniform(900, 4200))
            rows.append({
                "observed_date": TODAY.isoformat(),
                "city_iata": iata,
                "name": f"{name} {city}",
                "type": rng.choice(["hotel", "apartment", "hostel"]),
                "hotel_class": rng.choice([2.0, 3.0, 4.0, 5.0]),
                "rating": round(rng.uniform(3.6, 4.9), 1),
                "reviews": rng.randint(80, 4200),
                "check_in": FIRST_DEPARTURE.isoformat(),
                "check_out": (FIRST_DEPARTURE + timedelta(days=3)).isoformat(),
                "nightly_price": nightly,
                "price_per_night_egp": nightly,
                "total_price_egp": nightly * 3,
                "median_total_price": nightly * 3,
                "observation_count": 1,
                "free_cancellation": rng.choice([True, False]),
                "amenities": "Free Wi-Fi, Air conditioning, Breakfast",
            })
    return rows


def _model_status() -> dict:
    return {
        "model_version": "demo-0.1",
        "live_model_status": "not_promoted",
        "live_promoted_routes": [],
        "synthetic_decision_status": "prototype",
        "artifacts_loaded": True,
        "scorecard": {
            "synthetic_decision_prototype": {
                "global_metrics": {
                    "model_brier": 0.19,
                    "baseline_brier": 0.25,
                    "roc_auc": 0.71,
                    "quantile_p50_mae": 14.2,
                    "baseline_mae": 21.7,
                    "model_traveler_regret": 6.1,
                    "baseline_traveler_regret": 9.4,
                }
            }
        },
    }


def _predict_flight(query: dict) -> dict:
    route_id = query.get("route_id", "CAI-DXB")
    base_usd = ROUTES.get(route_id, ROUTES["CAI-DXB"])[2] / EGP_PER_USD
    curve = [
        {"days_to_departure": d, "predicted_price": round(base_usd * (1.0 - 0.18 * min(d, 60) / 60 + 0.3 * math.exp(-d / 7)), 2)}
        for d in range(1, 121, 2)
    ]
    best = min(curve, key=lambda p: p["predicted_price"])
    return {
        "curve": curve,
        "currency": "USD",
        "metrics": {"mae": 14.2, "baseline_mae": 21.7, "train_rows": 62400, "test_rows": 15600},
        "lowest_predicted_price": best["predicted_price"],
        "best_days_to_departure": best["days_to_departure"],
    }


def _predict_hotel(query: dict) -> dict:
    nights = int(query.get("nights", 3))
    curve = [
        {"days_to_checkin": d, "predicted_nightly": round(62 * (1.0 - 0.15 * min(d, 45) / 45 + 0.2 * math.exp(-d / 6)), 2)}
        for d in range(1, 91, 2)
    ]
    best = min(curve, key=lambda p: p["predicted_nightly"])
    return {
        "curve": curve,
        "hotel_name": "Skyline Suites Dubai",
        "metrics": {"mae": 6.8, "baseline_mae": 9.9, "train_rows": 55000, "test_rows": 14000},
        "lowest_predicted_nightly": best["predicted_nightly"],
        "best_days_to_checkin": best["days_to_checkin"],
        "lowest_predicted_stay_total": round(best["predicted_nightly"] * nights, 2),
    }


def _affiliate_stats() -> dict:
    clicks = [
        {"sub_id": f"demo-{i:03d}", "route_id": "CAI-DXB", "partner": p, "conversion_status": s}
        for i, (p, s) in enumerate([("aviasales", "confirmed"), ("skyscanner", "pending"), ("google_flights", "pending")])
    ]
    return {
        "total_clicks": 3,
        "confirmed_conversions": 1,
        "conversion_rate_pct": 33.3,
        "rpm_usd": 2400.0,
        "total_commission_usd": 7.2,
        "recent_clicks": clicks,
    }


def demo_get(path: str):
    """Return sample data for an API path, matching the structure the real API sends."""
    parsed = urlparse(path)
    route = parsed.path
    query = {k: v[0] for k, v in parse_qs(parsed.query).items()}

    if route == "/api/v1/routes":
        return _routes()
    if route.endswith("/departures"):
        return _departures(_route_id(route))
    if route.endswith("/recommendation"):
        return _recommendation(_route_id(route), query)
    if route.endswith("/cheapest-windows"):
        return _windows(_route_id(route))
    if route.endswith("/booking-curve"):
        return _booking_curve(_route_id(route))
    if route.endswith("/trip-heatmap"):
        return _heatmap(_route_id(route))
    if route.endswith("/price-history"):
        return _price_history(_route_id(route), query)
    if route == "/api/v1/serpapi/flights":
        return _serpapi_flights()
    if route == "/api/v1/serpapi/hotels":
        return _serpapi_hotels()
    if route == "/api/v1/models/status":
        return _model_status()
    if route == "/api/v1/predict/flight/options":
        return {"routes": list(ROUTES)}
    if route == "/api/v1/predict/flight":
        return _predict_flight(query)
    if route == "/api/v1/predict/hotel/options":
        return [{"hotel_id": 1, "name": "Skyline Suites", "city": "Dubai"}, {"hotel_id": 2, "name": "Palm Court Hotel", "city": "Jeddah"}]
    if route == "/api/v1/predict/hotel":
        return _predict_hotel(query)
    if route == "/api/v1/alerts":
        return []
    if route == "/api/v1/affiliate/stats":
        return _affiliate_stats()
    raise ValueError(f"No demo data for {route}")
