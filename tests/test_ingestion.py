from __future__ import annotations

from datetime import date

import httpx
import pytest

from ingestion.hotel_collector import build_hotel_queries
from ingestion.http_retry import _retry_delay, request_with_retry
from ingestion.partitions import _add_months


def test_add_months_handles_year_rollover() -> None:
    assert _add_months(date(2026, 11, 26), 0) == date(2026, 11, 1)
    assert _add_months(date(2026, 11, 26), 1) == date(2026, 12, 1)
    assert _add_months(date(2026, 11, 26), 2) == date(2027, 1, 1)
    assert _add_months(date(2026, 12, 31), 3) == date(2027, 3, 1)


def test_build_hotel_queries_respects_budget_and_stay_nights() -> None:
    queries = build_hotel_queries(
        date(2026, 11, 26),
        max_requests=6,
        markets=("DXB", "IST", "LHR"),
        stay_nights=(3, 7),
    )
    assert len(queries) == 6
    for q in queries:
        assert (q.checkout_date - q.checkin_date).days in (3, 7)
        assert q.checkin_date > date(2026, 11, 26)
        assert q.currency == "USD"

    assert build_hotel_queries(date(2026, 11, 26), max_requests=0) == ()


def test_retry_delay_honors_retry_after_and_caps_at_max() -> None:
    delay = _retry_delay(0, base_delay=1.0, max_delay=10.0, retry_after="4")
    assert 4.0 <= delay <= 4.5

    capped = _retry_delay(5, base_delay=1.0, max_delay=8.0, retry_after="99")
    assert 8.0 <= capped <= 8.5


async def test_request_with_retry_recovers_from_429_and_503() -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(429, headers={"Retry-After": "0"}, request=request)
        if attempts == 2:
            return httpx.Response(503, request=request)
        return httpx.Response(200, json={"ok": True}, request=request)

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        resp = await request_with_retry(
            client,
            "GET",
            "https://example.test/fares",
            max_retries=3,
            base_delay=0.001,
            max_delay=0.01,
        )

    assert resp.status_code == 200
    assert resp.json() == {"ok": True}
    assert attempts == 3


async def test_request_with_retry_returns_last_500_after_exhausting_retries() -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(500, text="server error", request=request)

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        resp = await request_with_retry(
            client,
            "GET",
            "https://example.test/fail",
            max_retries=2,
            base_delay=0.001,
            max_delay=0.005,
        )

    assert resp.status_code == 500
    assert attempts == 3


async def test_request_with_retry_raises_on_persistent_timeout() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        with pytest.raises(httpx.ReadTimeout):
            await request_with_retry(
                client,
                "GET",
                "https://example.test/timeout",
                max_retries=1,
                base_delay=0.001,
                max_delay=0.005,
            )


def test_serpapi_flight_queries_rotate_routes_and_cover_all_with_big_budget() -> None:
    from datetime import date

    from ingestion.collector import build_serpapi_queries
    from ingestion.config import ROUTES

    day = date(2026, 12, 9)
    small = build_serpapi_queries(day, max_requests=2)
    assert len(small) == 2
    assert all((q.return_date - q.departure_date).days == 7 for q in small)
    next_day = build_serpapi_queries(date(2026, 12, 10), max_requests=2)
    assert {q.destination for q in small}.isdisjoint({q.destination for q in next_day})
    full = build_serpapi_queries(day, max_requests=15)
    assert {q.destination for q in full} == {r["destination"] for r in ROUTES}


async def test_serpapi_flight_client_normalizes_google_flights_results() -> None:
    from datetime import date

    import httpx

    from ingestion.clients.serpapi_flights import SerpApiFlightClient

    body = {
        "best_flights": [{
            "flights": [
                {"airline": "EgyptAir", "flight_number": "MS 910", "departure_airport": {"time": "2027-01-05 09:00"},
                 "arrival_airport": {"time": "2027-01-05 13:00"}, "airplane": "A320", "travel_class": "Economy"},
            ],
            "total_duration": 240, "price": 312, "type": "Round trip",
            "carbon_emissions": {"this_flight": 180000},
        }],
        "other_flights": [{"flights": [], "price": None}],
        "price_insights": {"lowest_price": 312, "price_level": "low", "typical_price_range": [300, 450]},
    }
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(request.url.params)
        return httpx.Response(200, json=body)

    client = SerpApiFlightClient(httpx.AsyncClient(transport=httpx.MockTransport(handler)), api_key="k")
    resp = await client.search_flights(origin="cai", destination="dxb",
                                       departure_date=date(2027, 1, 5), return_date=date(2027, 1, 12))
    assert seen["engine"] == "google_flights" and seen["departure_id"] == "CAI" and seen["type"] == "1"
    assert resp.record_count == 1
    offer = resp.payload["data"][0]
    assert offer["price"] == {"total": "312.00", "currency": "USD"}
    assert offer["return_date"] == "2027-01-12" and offer["stops"] == 0 and offer["airline"] == "EgyptAir"


def test_serpapi_backfill_gives_each_route_several_dates() -> None:
    from datetime import date

    from ingestion.collector import build_serpapi_queries

    queries = build_serpapi_queries(date(2026, 12, 9), max_requests=45, lead_days=(10, 30, 60))
    assert len(queries) == 45
    per_route: dict[str, set] = {}
    for q in queries:
        per_route.setdefault(q.destination, set()).add(q.departure_date)
    assert len(per_route) == 15 and all(len(d) == 3 for d in per_route.values())
