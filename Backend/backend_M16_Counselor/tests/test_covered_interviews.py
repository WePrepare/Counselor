"""An interview is owed a talk until a talk covers it (2026-12-10).

The rule was "ended after the last talk was made". An interview that ended in the same clock tick
as the talk (Windows' clock moves in 15.6 ms steps, which is why
`test_a_talk_left_unheard_gives_way_once_more_interviews_end` failed now and then), or between
reading the history and saving the talk, was in no talk, ever. Every talk records the interviews it
is about, so the rule is now: an ended interview no talk covers.
"""

from __future__ import annotations

import uuid
from datetime import UTC, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from backend_M16_Counselor import db
from backend_M16_Counselor import router as router_module
from backend_M16_Counselor.app import app
from backend_M16_Counselor.llm import NullLLM, set_llm
from backend_M16_Counselor.models import Episode

from .conftest import NOW, SESSION, FakeReader, interview, student

SAM = "5a3e0000-0000-4000-8000-000000000017"


@pytest.fixture
def client():
    router_module.set_reader(FakeReader())
    set_llm(NullLLM("tests run without a model"))
    with TestClient(app) as c:
        yield c
    router_module.set_reader(None)
    set_llm(None)


def _made_at(episode_id: str):
    with Session(db.engine) as session:
        talk = session.exec(select(Episode).where(Episode.id == uuid.UUID(episode_id))).one()
        made = talk.created_at
    return made if made.tzinfo else made.replace(tzinfo=UTC)


def test_an_interview_ending_in_the_same_tick_as_a_talk_still_gets_one(client):
    first = client.post(f"/v1/counsel/candidates/{SAM}/check", headers=student(SAM)).json()
    made = _made_at(first["episode"]["id"])
    # The next interview ends at the very instant the talk was made: not "after" it.
    router_module.set_reader(
        FakeReader([interview(SESSION, NOW - timedelta(minutes=30)), interview("same-tick", made)])
    )

    got = client.post(f"/v1/counsel/candidates/{SAM}/check", headers=student(SAM)).json()

    assert got["due"] is True
    assert got["episode"]["id"] != first["episode"]["id"], "the new interview was in no talk"
    assert got["episode"]["sessions"][0] == "same-tick"


def test_an_interview_a_talk_covers_is_not_counted_again(client):
    first = client.post(f"/v1/counsel/candidates/{SAM}/check", headers=student(SAM)).json()
    again = client.post(f"/v1/counsel/candidates/{SAM}/check", headers=student(SAM)).json()
    assert again["episode"]["id"] == first["episode"]["id"]
    assert again["episode"]["sessions"] == [SESSION]
