"""The schema comes from migrations/, and a model change needs a migration (2026-12-20).

Until 2026-12-20 the tables were made by create_all, which never changes a table
that already exists: a column added to a model never reached a database that was
running (readiness scan, high). db.init() now runs the module's Alembic revisions
through Platform_Core's ai_core.migrate.
"""

from __future__ import annotations

from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text
from sqlmodel import SQLModel, create_engine

from backend_M16_Counselor import app as _app  # noqa: F401 - registers every table
from backend_M16_Counselor import db

VERSION_TABLE = "alembic_version_m16"


def _engine(tmp_path, name):
    return create_engine(f"sqlite:///{(tmp_path / name).as_posix()}")


def _head() -> str:
    cfg = Config()
    cfg.set_main_option("script_location", str(db.MIGRATIONS))
    return ScriptDirectory.from_config(cfg).get_current_head()


def test_a_fresh_database_matches_the_models(tmp_path):
    engine = _engine(tmp_path, "fresh.db")
    db.init(engine)
    with engine.connect() as connection:
        context = MigrationContext.configure(
            connection, opts={"compare_type": True, "version_table": VERSION_TABLE}
        )
        diff = compare_metadata(context, SQLModel.metadata)
    assert diff == [], (
        "a model changed without a migration: add the next revision in "
        "migrations/versions (see migrations/README.md)"
    )


def test_a_database_made_before_migrations_is_adopted_not_rebuilt(tmp_path):
    engine = _engine(tmp_path, "old.db")
    SQLModel.metadata.create_all(engine)  # how every database was made until 2026-12-20
    before = set(inspect(engine).get_table_names())
    db.init(engine)  # a rebuild would fail here: the baseline's tables already exist
    with engine.connect() as connection:
        stamped = connection.execute(text(f"select version_num from {VERSION_TABLE}")).all()
    assert [row[0] for row in stamped] == [_head()]
    assert set(inspect(engine).get_table_names()) == before | {VERSION_TABLE}


def test_starting_twice_changes_nothing(tmp_path):
    engine = _engine(tmp_path, "twice.db")
    db.init(engine)
    first = set(inspect(engine).get_table_names())
    db.init(engine)
    assert set(inspect(engine).get_table_names()) == first
