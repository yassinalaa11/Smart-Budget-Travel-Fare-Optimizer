"""Prepare an empty (or existing) cloud PostgreSQL database for SmartFare.

Safe to run again and again: migrations use IF NOT EXISTS, dimensions are upserted and the
SerpApi snapshot import skips rows it has already stored.

    DATABASE_URL=postgresql://... python -m ingestion.bootstrap_db
"""

from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path

import asyncpg

from ingestion import import_serpapi_snapshots
from ingestion.db_url import require_database_url
from ingestion.partitions import ensure_monthly_partitions

REPO_ROOT = Path(__file__).resolve().parent.parent
MIGRATIONS_DIR = REPO_ROOT / "db" / "migrations"
SEED_LOADER = REPO_ROOT / "db" / "seed" / "load_dimensions.py"
DATA_DIR = REPO_ROOT / "data"


async def apply_migrations(database_url: str) -> list[str]:
    applied: list[str] = []
    conn = await asyncpg.connect(database_url)
    try:
        for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
            await conn.execute(path.read_text(encoding="utf-8"))
            applied.append(path.name)
    finally:
        await conn.close()
    return applied


async def load_dimensions() -> None:
    spec = importlib.util.spec_from_file_location("smartfare_load_dimensions", SEED_LOADER)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    await module.load()


async def bootstrap() -> None:
    database_url = require_database_url("database bootstrap")

    applied = await apply_migrations(database_url)
    print(f"Migrations applied: {', '.join(applied)}")

    await load_dimensions()

    created = await ensure_monthly_partitions(months_ahead=3)
    print(f"Partitions created: {', '.join(created) or 'none needed'}")

    # Real SerpApi snapshots collected for the project. Rows are only ever added: a row already
    # stored (same payload hash) is skipped, so reruns and overlapping files are safe.
    for flights, hotels in snapshot_pairs():
        print(f"Importing {flights.name} + {hotels.name}", flush=True)
        await import_serpapi_snapshots.run(flights, hotels)


def snapshot_pairs() -> list[tuple[Path, Path]]:
    """The original snapshot pair, then every later data/snapshots/cai_flights_<tag>.csv + dest_hotels_<tag>.csv."""
    pairs = [(DATA_DIR / "cai_international_flights.csv", DATA_DIR / "destination_hotels.csv")]
    for flights in sorted((DATA_DIR / "snapshots").glob("cai_flights_*.csv")):
        hotels = flights.with_name(flights.name.replace("cai_flights_", "dest_hotels_", 1))
        if hotels.exists():
            pairs.append((flights, hotels))
    return pairs


if __name__ == "__main__":
    asyncio.run(bootstrap())
