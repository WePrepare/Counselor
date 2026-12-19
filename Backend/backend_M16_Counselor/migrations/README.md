# M16 migrations

The schema comes from these revisions. `db.init()` brings a database to the
newest one on every start (Platform_Core `ai_core.migrate.upgrade`, version
table `alembic_version_m16`). A database made before 2026-12-20 by
`create_all` is stamped at `0001` and kept as it is.

**Changing a table:** edit the model, then write the next revision from the
difference. `tests/test_migrations.py` fails until you do.

```python
import tempfile

from ai_core.migrate import upgrade, version_table
from alembic import command
from alembic.config import Config
from sqlmodel import create_engine

import backend_M16_Counselor.app  # noqa: F401 - registers the tables
from backend_M16_Counselor.db import MIGRATIONS

engine = create_engine(f"sqlite:///{tempfile.mkdtemp()}/scratch.db")
upgrade("m16", engine, str(MIGRATIONS))
with engine.begin() as connection:
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    cfg.set_main_option("version_table", version_table("m16"))
    cfg.attributes["connection"] = connection
    command.revision(cfg, message="add colour to m16_thing", autogenerate=True, rev_id="0002")
```

Read the file it writes before committing: autogenerate does not see renames,
and SQLite needs batch mode for most `ALTER`s (`ai_core.alembic_env` turns it on).
