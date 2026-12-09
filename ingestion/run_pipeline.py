"""Run the SmartFare daily pipeline once, without a Prefect server.

Same steps as the Prefect flow in ingestion/flows/daily_ingest.py: partitions, FX rates,
flight and hotel collection, dbt run + test, and the price-drop alert check. Used by the
scheduled GitHub Actions workflow, where a long-running Prefect server is not available.

    DATABASE_URL=postgresql://... python -m ingestion.run_pipeline
"""

from __future__ import annotations

import argparse
import asyncio
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from ingestion.alert_checker import run_price_alert_check
from ingestion.alerts import send_alert
from ingestion.collector import run_collection
from ingestion.db_url import dbt_env_from_database_url
from ingestion.fx_rates import run_fx_collection
from ingestion.hotel_collector import run_hotel_collection
from ingestion.partitions import ensure_monthly_partitions

TRANSFORM_DIR = Path(
    os.getenv("SMARTFARE_TRANSFORM_DIR", Path(__file__).resolve().parent.parent / "transform")
)


def run_dbt(subcommand: str) -> None:
    env = {**os.environ, **dbt_env_from_database_url(os.environ["DATABASE_URL"])}
    command = ["dbt", subcommand, "--project-dir", str(TRANSFORM_DIR), "--profiles-dir", str(TRANSFORM_DIR)]
    print(f"$ {' '.join(command)}", flush=True)
    result = subprocess.run(command, env=env, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"dbt {subcommand} failed with exit code {result.returncode}")


async def run_pipeline(*, skip_collection: bool = False) -> dict[str, object]:
    if not os.getenv("DATABASE_URL"):
        raise RuntimeError("Set DATABASE_URL before running the pipeline")
    run_id = f"gha-{os.getenv('GITHUB_RUN_ID', datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S'))}"
    summary: dict[str, object] = {"run_id": run_id}

    created = await ensure_monthly_partitions(months_ahead=3)
    print(f"Partitions created: {', '.join(created) or 'none needed'}", flush=True)

    flight_fail = hotel_fail = 0
    if not skip_collection:
        try:
            summary["fx_rates"] = await run_fx_collection(dag_run_id=run_id)
        except Exception as exc:  # FX outages should not block fares; dbt falls back to the last stored rate.
            print(f"FX collection failed, continuing with stored rates: {exc}", flush=True)
            summary["fx_rates"] = f"failed: {exc}"
        flight_ok, flight_fail = await run_collection(dag_run_id=run_id)
        hotel_ok, hotel_fail = await run_hotel_collection(dag_run_id=run_id)
        summary.update(flights_succeeded=flight_ok, flights_failed=flight_fail,
                       hotels_succeeded=hotel_ok, hotels_failed=hotel_fail)
        print(f"Flights: {flight_ok} ok, {flight_fail} failed | Hotels: {hotel_ok} ok, {hotel_fail} failed", flush=True)

    run_dbt("run")
    run_dbt("test")
    summary["warehouse"] = "built_and_tested"

    alerts = await run_price_alert_check()
    summary["alerts_checked"] = alerts["checked"]
    summary["alerts_triggered"] = alerts["triggered"]
    print(f"Price alerts: checked={alerts['checked']} triggered={alerts['triggered']}", flush=True)

    if flight_fail or hotel_fail:
        raise RuntimeError(f"Partial provider failures: flights_failed={flight_fail}, hotels_failed={hotel_fail}")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-collection", action="store_true", help="Only rebuild the warehouse and check alerts")
    args = parser.parse_args()
    try:
        summary = asyncio.run(run_pipeline(skip_collection=args.skip_collection))
    except Exception as exc:
        asyncio.run(send_alert("smartfare-daily-pipeline failed", f"Error: {exc}"))
        print(f"Pipeline failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    print(f"Pipeline finished: {summary}")


if __name__ == "__main__":
    main()
