from __future__ import annotations

from uuid import UUID

from datetime import date
from decimal import Decimal

import asyncpg
from fastapi import APIRouter, HTTPException, Query

from api.dependencies import DatabasePool
from api.schemas import AlertCheckSummary, PriceAlertCreate, PriceAlertCreated, PriceAlertItem
from ingestion.alert_checker import check_price_alerts_with_pool
from ingestion.alerts import send_message

router = APIRouter(tags=["price alerts"])

ENSURE_ALERTS_SQL = """
    create table if not exists public.price_alerts (
        alert_id                uuid primary key default gen_random_uuid(),
        route_id                text not null,
        departure_date          date not null,
        return_date             date,
        target_price_usd        numeric(12, 2) not null,
        channel                 text not null default 'all',
        contact                 text,
        is_active               boolean not null default true,
        created_at              timestamptz not null default now(),
        last_checked_at         timestamptz,
        last_triggered_at       timestamptz,
        last_observed_price_usd numeric(12, 2),
        trigger_count           integer not null default 0
    )
"""


async def _current_fare(
    conn: asyncpg.Connection, route_id: str, departure_date: date
) -> tuple[Decimal | None, date | None]:
    """Latest warehouse fare for the date, or for the nearest departure within a week of it."""
    try:
        row = await conn.fetchrow(
            """select departure_date,
                      coalesce(min_total_price_usd, min_total_price)::numeric(12, 2) as price_usd
               from analytics_marts.fct_flight_price_observations
               where route_id = $1
                 and departure_date between $2::date - 7 and $2::date + 7
                 and coalesce(min_total_price_usd, min_total_price) is not null
               order by abs(departure_date - $2::date), observed_date desc,
                        coalesce(min_total_price_usd, min_total_price) asc
               limit 1""",
            route_id,
            departure_date,
        )
    except (asyncpg.UndefinedTableError, asyncpg.InvalidSchemaNameError):
        return None, None
    if not row:
        return None, None
    return row["price_usd"], row["departure_date"]


async def _city_name(conn: asyncpg.Connection, route_id: str) -> str:
    try:
        name = await conn.fetchval("select destination_city from public.dim_routes where route_id = $1", route_id)
    except (asyncpg.UndefinedTableError, asyncpg.InvalidSchemaNameError):
        name = None
    return name or route_id.split("-")[-1]


def _nice_date(value: date) -> str:
    return f"{value.strftime('%a')} {value.day} {value.strftime('%b %Y')}"


def _confirmation_text(
    city: str, departure: date, target: Decimal, fare: Decimal | None, fare_date: date | None
) -> str:
    if fare is None:
        status = "We have no recorded fare for that date yet; we'll check after the next daily price update."
    else:
        when = "" if fare_date == departure else f" (nearest date we track: {_nice_date(fare_date)})"
        status = (
            f"Good news: the latest fare is already ${fare:,.0f}{when}, at or below your target."
            if fare <= target
            else f"The latest fare is ${fare:,.0f}{when}, above your target. We check prices every day."
        )
    return (
        f"\u2708\ufe0f SmartFare price alert\nCairo to {city}, {_nice_date(departure)}\n"
        f"Target: ${target:,.0f} or less\n{status}"
    )


@router.post(
    "/alerts",
    response_model=PriceAlertCreated,
    status_code=201,
    summary="Create a price-drop alert for a route and departure date",
)
async def create_price_alert(payload: PriceAlertCreate, db: DatabasePool) -> PriceAlertCreated:
    normalized = payload.route_id.upper()
    parts = normalized.split("-")
    if len(parts) != 2 or len(parts[0]) != 3 or len(parts[1]) != 3:
        raise HTTPException(status_code=400, detail="route_id must use IATA format like CAI-DXB.")

    async with db.acquire() as conn:
        await conn.execute(ENSURE_ALERTS_SQL)
        row = await conn.fetchrow(
            """insert into public.price_alerts
               (route_id, departure_date, return_date, target_price_usd, channel, contact)
               values ($1, $2, $3, $4, $5, $6)
               returning alert_id, route_id, departure_date, return_date, target_price_usd,
                         channel, contact, is_active, created_at, last_checked_at,
                         last_triggered_at, last_observed_price_usd, trigger_count""",
            normalized,
            payload.departure_date,
            payload.return_date,
            payload.target_price_usd,
            payload.channel,
            payload.contact,
        )
        fare, fare_date = await _current_fare(conn, normalized, payload.departure_date)
        city = await _city_name(conn, normalized)
        if fare is not None:
            await conn.execute(
                """update public.price_alerts set last_observed_price_usd = $2, last_checked_at = now()
                   where alert_id = $1""",
                row["alert_id"],
                fare,
            )

    # Confirm on Telegram/Slack right away, as the hosted preview does; daily checks send the drop alerts.
    sent = await send_message(
        _confirmation_text(city, payload.departure_date, payload.target_price_usd, fare, fare_date),
        payload.channel,
    )
    created = dict(row)
    if fare is not None:
        created["last_observed_price_usd"] = fare
    return PriceAlertCreated.model_validate({
        **created,
        "current_price_usd": fare,
        "current_price_departure_date": fare_date,
        "notified": [name for name, ok in sent.items() if ok],
    })


@router.get(
    "/alerts",
    response_model=list[PriceAlertItem],
    summary="List configured price-drop alerts",
)
async def list_price_alerts(
    db: DatabasePool,
    active_only: bool = Query(default=True),
    route_id: str | None = None,
) -> list[PriceAlertItem]:
    normalized = route_id.upper() if route_id else None
    async with db.acquire() as conn:
        await conn.execute(ENSURE_ALERTS_SQL)
        rows = await conn.fetch(
            """select alert_id, route_id, departure_date, return_date, target_price_usd,
                      channel, contact, is_active, created_at, last_checked_at,
                      last_triggered_at, last_observed_price_usd, trigger_count
               from public.price_alerts
               where ($1::boolean = false or is_active = true)
                 and ($2::text is null or route_id = $2)
               order by created_at desc""",
            active_only,
            normalized,
        )
    return [PriceAlertItem.model_validate(dict(r)) for r in rows]


@router.delete(
    "/alerts/{alert_id}",
    summary="Deactivate a price-drop alert",
)
async def deactivate_price_alert(alert_id: UUID, db: DatabasePool) -> dict[str, str]:
    async with db.acquire() as conn:
        await conn.execute(ENSURE_ALERTS_SQL)
        updated = await conn.fetchval(
            """update public.price_alerts
               set is_active = false
               where alert_id = $1
               returning alert_id""",
            alert_id,
        )
    if not updated:
        raise HTTPException(status_code=404, detail="Alert not found.")
    return {"status": "deactivated", "alert_id": str(alert_id)}


@router.post(
    "/alerts/check",
    response_model=AlertCheckSummary,
    summary="Evaluate all active price-drop alerts against latest warehouse fares",
)
async def run_alert_check_now(db: DatabasePool) -> AlertCheckSummary:
    summary = await check_price_alerts_with_pool(db)
    return AlertCheckSummary.model_validate(summary)
