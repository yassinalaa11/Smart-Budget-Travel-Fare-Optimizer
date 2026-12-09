"""Live round-trip fares from Google Flights through SerpApi."""

from __future__ import annotations

import os
from datetime import date, datetime, timezone
from typing import Any

import httpx

from ingestion.clients.amadeus import ProviderResponse
from ingestion.http_retry import request_with_retry


def _offer(option: dict[str, Any], *, departure_date: date, return_date: date, currency: str) -> dict[str, Any] | None:
    price = option.get("price")
    if price is None:
        return None
    legs = option.get("flights") or []
    first = legs[0] if legs else {}
    last = legs[-1] if legs else {}
    airlines = list(dict.fromkeys(leg.get("airline") for leg in legs if leg.get("airline")))
    flight_numbers = [leg.get("flight_number") for leg in legs if leg.get("flight_number")]
    emissions = (option.get("carbon_emissions") or {}).get("this_flight")
    return {
        "id": "-".join(flight_numbers) or None,
        "departure_date": departure_date.isoformat(),
        "return_date": return_date.isoformat(),
        "price": {"total": f"{float(price):.2f}", "currency": currency.upper()},
        "airline": ", ".join(airlines) or None,
        "flight_number": ", ".join(flight_numbers) or None,
        "departure_time": (first.get("departure_airport") or {}).get("time"),
        "arrival_time": (last.get("arrival_airport") or {}).get("time"),
        "duration_min": option.get("total_duration"),
        "stops": max(len(legs) - 1, 0) if legs else None,
        "airplane": first.get("airplane"),
        "travel_class": first.get("travel_class"),
        "co2_g": emissions,
        "trip_type": option.get("type"),
    }


class SerpApiFlightClient:
    """One Google Flights search per call; each search costs one SerpApi credit."""

    endpoint = "/google_flights/live"

    def __init__(
        self,
        client: httpx.AsyncClient | None = None,
        *,
        api_key: str | None = None,
        base_url: str = "https://serpapi.com",
    ) -> None:
        self.api_key = api_key or os.getenv("SERPAPI_API_KEY", "")
        self.base_url = base_url.rstrip("/")
        self._client = client or httpx.AsyncClient(timeout=60.0)
        self._owns_client = client is None

    async def search_flights(
        self,
        *,
        origin: str,
        destination: str,
        departure_date: date,
        return_date: date,
        adults: int = 1,
        currency: str = "USD",
        travel_class: str = "ECONOMY",
        **_: Any,
    ) -> ProviderResponse:
        if not self.api_key:
            raise RuntimeError("Set SERPAPI_API_KEY for SMARTFARE_PROVIDER=serpapi")
        observed_at = datetime.now(timezone.utc)
        response = await request_with_retry(
            self._client,
            "GET",
            f"{self.base_url}/search.json",
            params={
                "engine": "google_flights",
                "departure_id": origin.upper(),
                "arrival_id": destination.upper(),
                "outbound_date": departure_date.isoformat(),
                "return_date": return_date.isoformat(),
                "type": "1",  # round trip
                "travel_class": "1",  # economy
                "adults": adults,
                "currency": currency.upper(),
                "hl": "en",
                "gl": "eg",
                "api_key": self.api_key,
            },
        )
        try:
            raw = response.json()
        except ValueError:
            raw = {}
        if not isinstance(raw, dict):
            raw = {}
        if raw.get("error"):
            return ProviderResponse(
                status_code=response.status_code,
                payload={"observed_at": observed_at.isoformat(), "_provider_error": True,
                         "error": raw.get("error"), "data": []},
                record_count=0,
            )

        offers = [
            offer
            for option in (raw.get("best_flights") or []) + (raw.get("other_flights") or [])
            if (offer := _offer(option, departure_date=departure_date, return_date=return_date, currency=currency))
        ]
        payload: dict[str, Any] = {"observed_at": observed_at.isoformat(), "data": offers}
        insights = raw.get("price_insights")
        if isinstance(insights, dict):
            payload["price_insights"] = {
                key: insights.get(key) for key in ("lowest_price", "price_level", "typical_price_range")
            }
        return ProviderResponse(status_code=response.status_code, payload=payload, record_count=len(offers))

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()
