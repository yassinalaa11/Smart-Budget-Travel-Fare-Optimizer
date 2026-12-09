"""Load SmartFare's CSV data into Delta tables on Databricks (Free Edition works).

Usage (from the repository root):

    pip install databricks-sql-connector
    export DATABRICKS_SERVER_HOSTNAME=dbc-xxxx.cloud.databricks.com
    export DATABRICKS_HTTP_PATH=/sql/1.0/warehouses/xxxx
    export DATABRICKS_TOKEN=dapi...            # personal access token, never commit it
    python scripts/load_to_databricks.py       # optional: --schema workspace.smartfare

The script creates the schema and a volume, uploads each CSV to the volume, and
(re)creates one Delta table per file with CREATE OR REPLACE TABLE ... read_files(...).
It is safe to run again: every table is replaced with the current CSV contents.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = REPO_ROOT / "data"

# Delta table name -> CSV file in data/
TABLES = {
    "cai_international_flights": "cai_international_flights.csv",
    "destination_hotels": "destination_hotels.csv",
    "historical_flights": "historical_flights_3yrs.csv",
    "historical_hotels": "historical_hotels_3yrs.csv",
}
_NAME_RE = re.compile(r"^[A-Za-z0-9_]+$")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--schema", default=os.getenv("SMARTFARE_DATABRICKS_SCHEMA", "workspace.smartfare"),
                        help="catalog.schema to load into (default: workspace.smartfare)")
    parser.add_argument("--volume", default="raw", help="volume name for the uploaded CSVs (default: raw)")
    args = parser.parse_args()

    settings = {name: os.getenv(name, "").strip() for name in
                ("DATABRICKS_SERVER_HOSTNAME", "DATABRICKS_HTTP_PATH", "DATABRICKS_TOKEN")}
    missing = [name for name, value in settings.items() if not value]
    if missing:
        print(f"Missing settings: {', '.join(missing)}", file=sys.stderr)
        return 1
    catalog, _, schema = args.schema.partition(".")
    if not (schema and _NAME_RE.match(catalog) and _NAME_RE.match(schema) and _NAME_RE.match(args.volume)):
        print("--schema must look like catalog.schema and --volume a plain name", file=sys.stderr)
        return 1

    from databricks import sql

    volume_path = f"/Volumes/{catalog}/{schema}/{args.volume}"
    with sql.connect(
        server_hostname=settings["DATABRICKS_SERVER_HOSTNAME"],
        http_path=settings["DATABRICKS_HTTP_PATH"],
        access_token=settings["DATABRICKS_TOKEN"],
        staging_allowed_local_path=str(DATA_DIR.resolve()),
    ) as conn, conn.cursor() as cursor:
        cursor.execute(f"CREATE SCHEMA IF NOT EXISTS {catalog}.{schema}")
        cursor.execute(f"CREATE VOLUME IF NOT EXISTS {catalog}.{schema}.{args.volume}")
        for table, filename in TABLES.items():
            local = DATA_DIR / filename
            if not local.exists():
                print(f"skip {table}: {local} not found")
                continue
            remote = f"{volume_path}/{filename}"
            print(f"upload {filename} -> {remote}")
            # Forward slashes: Databricks SQL treats backslashes in string literals as escapes,
            # which mangles Windows paths such as C:\Users\... before they come back to the client.
            local_sql = local.resolve().as_posix().replace("'", "\\'")
            cursor.execute(f"PUT '{local_sql}' INTO '{remote}' OVERWRITE")
            cursor.execute(f"""
                CREATE OR REPLACE TABLE {catalog}.{schema}.{table} AS
                SELECT * FROM read_files('{remote}', format => 'csv', header => true,
                                         inferSchema => true, escape => '"', multiLine => true)""")
            cursor.execute(f"SELECT count(*) FROM {catalog}.{schema}.{table}")
            print(f"  {catalog}.{schema}.{table}: {cursor.fetchone()[0]} rows")
    print("Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
