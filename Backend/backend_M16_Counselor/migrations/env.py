"""Alembic's entry point for M16's migrations.

They run through `db.init()` (Platform_Core's `ai_core.migrate.upgrade`), which
hands Alembic the module's own engine; the bare alembic CLI is refused.
"""

from ai_core.alembic_env import run_online
from alembic import context
from sqlmodel import SQLModel

from backend_M16_Counselor import app  # noqa: F401 - registers every table on the metadata

run_online(context, target_metadata=SQLModel.metadata)
