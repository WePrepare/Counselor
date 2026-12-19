"""Erase one student: M16's part of Settings' "Delete everything" (2026-12-10).

Settings promised "delete all of it" and called only M04, so every talk (each one quoting their
answers), walkthrough and setting stayed here. This removes every row M16 holds about the
student.

The tables are found from the schema, not listed: a row whose `candidate_id` names the student.
A table added later is covered without touching this file. The mentors themselves name nobody
and stay.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, inspect, or_
from sqlalchemy import select as sa_select
from sqlmodel import Session, SQLModel

#: Columns that name the student.
STUDENT = ("candidate_id",)

#: Rows keyed by one of the student's rows elsewhere: column -> the table that row is in.
PARENTS: dict[str, str] = {}


def erase(db: Session, who: Any) -> dict[str, int]:
    """Delete everything this module holds on the student `who`. Rows removed per table."""
    present = set(inspect(db.get_bind()).get_table_names())
    tables = [t for t in SQLModel.metadata.sorted_tables if t.name in present]
    owned: dict[str, list] = {}
    for name in set(PARENTS.values()):
        table = SQLModel.metadata.tables.get(name)
        if table is None or name not in present:
            continue
        mine = [table.c[c] == who for c in STUDENT if c in table.c]
        if mine:
            owned[name] = list(db.execute(sa_select(table.c.id).where(or_(*mine))).scalars())
    removed: dict[str, int] = {}
    for table in reversed(tables):
        found = [table.c[c] == who for c in STUDENT if c in table.c]
        for column, parent in PARENTS.items():
            if column in table.c and owned.get(parent):
                found.append(table.c[column].in_(owned[parent]))
        if not found:
            continue
        count = db.execute(delete(table).where(or_(*found))).rowcount or 0
        if count:
            removed[table.name] = count
    db.commit()
    return removed
