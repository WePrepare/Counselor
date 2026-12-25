"""The database: SQLite locally (WAL, so a talk being written never blocks a
read), Postgres through `M16_DATABASE_URL` like every module."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from ai_core import capacity
from sqlalchemy import event
from sqlalchemy.engine import make_url
from sqlmodel import Session, create_engine

from . import config


def make_engine(url: str | None = None):
    url = url or config.DATABASE_URL
    sqlite = url.startswith("sqlite")
    # A SQLite file: nobody waits for a connection (`ai_core.capacity` says why).
    options = {"connect_args": {"check_same_thread": False}} if sqlite else {}
    if sqlite and make_url(url).database not in (None, "", ":memory:"):
        options |= capacity.sqlite_pool()
    engine = create_engine(url, **options)
    if sqlite:

        @event.listens_for(engine, "connect")
        def _pragmas(dbapi, _record):  # noqa: ANN001
            cursor = dbapi.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA busy_timeout=30000")
            cursor.close()

    return engine


engine = make_engine()


MIGRATIONS = Path(__file__).with_name("migrations")


def init(target=None) -> None:
    """Bring the schema to the newest revision in migrations/. Idempotent.

    Until 2026-12-20 this was create_all, which never changes a table that exists,
    so a column added to a model never reached a running database. A database made
    that way is stamped at the baseline on its next start and kept as it is
    (Platform_Core `ai_core.migrate`)."""
    from ai_core.migrate import upgrade

    from . import models  # noqa: F401 - registers the tables

    upgrade("m16", target or engine, str(MIGRATIONS), baseline="0001")


def get_session() -> Iterator[Session]:
    with Session(engine) as session:
        yield session
