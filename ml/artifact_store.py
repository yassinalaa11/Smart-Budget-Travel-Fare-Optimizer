"""Keep trained model files in PostgreSQL so a host without a disk (Streamlit Cloud) can load them.

    python -m ml.artifact_store upload     # after `python -m ml.train`, e.g. in GitHub Actions
    python -m ml.artifact_store download   # into SMARTFARE_ARTIFACTS_DIR
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import asyncpg

from ingestion.db_url import require_database_url

ARTIFACT_FILES = (
    "scorecard.json",
    "flight_decision_live.joblib",
    "flight_decision_synthetic.joblib",
    "synthetic_flight_curve.joblib",
    "synthetic_hotel_curve.joblib",
)

CREATE_SQL = """
    create table if not exists public.ml_artifacts (
        name        text primary key,
        content     bytea not null,
        size_bytes  integer not null,
        uploaded_at timestamptz not null default now()
    )
"""


def _artifacts_dir() -> Path:
    return Path(os.getenv("SMARTFARE_ARTIFACTS_DIR", Path(__file__).resolve().parent.parent / "artifacts"))


async def upload(directory: Path) -> list[str]:
    conn = await asyncpg.connect(require_database_url("artifact upload"))
    stored: list[str] = []
    try:
        await conn.execute(CREATE_SQL)
        async with conn.transaction():
            for name in ARTIFACT_FILES:
                path = directory / name
                if not path.exists():
                    await conn.execute("delete from public.ml_artifacts where name = $1", name)
                    continue
                content = path.read_bytes()
                await conn.execute(
                    """insert into public.ml_artifacts (name, content, size_bytes, uploaded_at)
                       values ($1, $2, $3, now())
                       on conflict (name) do update set content = excluded.content,
                           size_bytes = excluded.size_bytes, uploaded_at = now()""",
                    name, content, len(content),
                )
                stored.append(name)
    finally:
        await conn.close()
    return stored


async def download(directory: Path, database_url: str | None = None) -> list[str]:
    directory.mkdir(parents=True, exist_ok=True)
    conn = await asyncpg.connect(database_url or require_database_url("artifact download"))
    try:
        try:
            rows = await conn.fetch("select name, content from public.ml_artifacts")
        except asyncpg.UndefinedTableError:
            return []
    finally:
        await conn.close()
    for row in rows:
        if row["name"] in ARTIFACT_FILES:
            (directory / row["name"]).write_bytes(row["content"])
    return [row["name"] for row in rows]


def main() -> None:
    action = sys.argv[1] if len(sys.argv) > 1 else ""
    directory = _artifacts_dir()
    if action == "upload":
        print(f"Uploaded: {', '.join(asyncio.run(upload(directory))) or 'nothing'}")
    elif action == "download":
        print(f"Downloaded: {', '.join(asyncio.run(download(directory))) or 'nothing'}")
    else:
        raise SystemExit("Usage: python -m ml.artifact_store upload|download")


if __name__ == "__main__":
    main()
