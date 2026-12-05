"""Regression for what the deployment clearance found (WePrepare/Deployment_Analysis FINDINGS H7).

Today and the counsel page ask for a student's settings at the same moment.
Two requests both found no row, both inserted one, and the second lost on the
primary key: GET .../settings answered 500 five times in eight on concurrent
first visits. The losing request must read the winner's row.

Deterministic: the winner's row already exists, and the loser's first look is
made to miss it, which is exactly the losing side of the race.
"""

from sqlmodel import Session, select

from backend_M16_Counselor import db, episodes
from backend_M16_Counselor.models import CounselSettings

CANDIDATE = "c1ea0a00-0000-4000-8000-0000000000a2"


def test_a_first_visit_that_loses_the_race_reads_the_winners_row(monkeypatch):
    with Session(db.engine) as winner:
        winner.add(CounselSettings(candidate_id=CANDIDATE))
        winner.commit()

    with Session(db.engine) as loser:
        real_get = loser.get
        looks: list[object] = []

        def first_look_misses(model, key, *args, **kwargs):
            looks.append(key)
            return None if len(looks) == 1 else real_get(model, key, *args, **kwargs)

        monkeypatch.setattr(loser, "get", first_look_misses)
        found = episodes.settings_for(loser, CANDIDATE)

    assert found.candidate_id == CANDIDATE
    with Session(db.engine) as check:
        rows = check.exec(
            select(CounselSettings).where(CounselSettings.candidate_id == CANDIDATE)
        ).all()
        assert len(rows) == 1


def test_a_first_visit_with_no_race_still_makes_the_defaults():
    with Session(db.engine) as session:
        found = episodes.settings_for(session, CANDIDATE)
    assert found.candidate_id == CANDIDATE
