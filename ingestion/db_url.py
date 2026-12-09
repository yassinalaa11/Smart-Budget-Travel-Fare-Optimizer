"""Turn DATABASE_URL into what asyncpg and dbt expect, for local Docker and cloud Postgres alike."""

from __future__ import annotations

import os
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit

# Query parameters that libpq understands but asyncpg would send to the server as settings.
_LIBPQ_ONLY_PARAMS = {"channel_binding", "options", "application_name", "target_session_attrs", "gssencmode"}


def asyncpg_dsn(database_url: str) -> str:
    """Return a DSN asyncpg accepts.

    Drops the SQLAlchemy ``+asyncpg`` driver suffix and libpq-only query parameters such as
    ``channel_binding=require``, which hosted providers like Neon add to their connection strings.
    ``sslmode`` is kept: asyncpg honours it.
    """
    url = database_url.strip().replace("postgresql+asyncpg://", "postgresql://", 1)
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k not in _LIBPQ_ONLY_PARAMS]
    return urlunsplit(parts._replace(query=urlencode(query)))


def dbt_env_from_database_url(database_url: str) -> dict[str, str]:
    """Map DATABASE_URL to the POSTGRES_* variables that transform/profiles.yml reads."""
    parts = urlsplit(asyncpg_dsn(database_url))
    query = dict(parse_qsl(parts.query))
    env = {
        "POSTGRES_HOST": parts.hostname or "localhost",
        "POSTGRES_PORT": str(parts.port or 5432),
        "POSTGRES_USER": unquote(parts.username or ""),
        "POSTGRES_PASSWORD": unquote(parts.password or ""),
        "POSTGRES_DB": parts.path.lstrip("/") or "postgres",
    }
    if "sslmode" in query:
        env["POSTGRES_SSLMODE"] = query["sslmode"]
    return env


def require_database_url(purpose: str) -> str:
    database_url = os.getenv("DATABASE_URL", "")
    if not database_url:
        raise RuntimeError(f"Set DATABASE_URL before running {purpose}")
    return asyncpg_dsn(database_url)
