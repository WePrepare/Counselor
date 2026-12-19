"""Two talks made in one clock tick are still told apart (2026-12-20).

Windows' clock moves in 15.6 ms steps. A stale talk and the talk that replaces it
are made one request apart, so they could share a `created_at`, and "newest first"
then returned either: the old talk was shown as the latest, and the list's order
flipped. The rowid (insertion order) breaks the tie.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from backend_M16_Counselor import db
from backend_M16_Counselor import router as router_module
from backend_M16_Counselor.app import app
from backend_M16_Counselor.llm import NullLLM, set_llm
from backend_M16_Counselor.models import Episode

from .conftest import NOW, SESSION, FakeReader, interview, student

SAM = "5a3e0000-0000-4000-8000-000000000018"


@pytest.fixture
def client():
    router_module.set_reader(FakeReader())
    set_llm(NullLLM("tests run without a model"))
    with TestClient(app) as c:
        yield c
    router_module.set_reader(None)
    set_llm(None)


def test_a_replacement_made_in_the_same_tick_is_the_latest(client):
    old = client.post(f"/v1/counsel/candidates/{SAM}/check", headers=student(SAM)).json()["episode"]
    router_module.set_reader(
        FakeReader(
            [interview(SESSION, NOW - timedelta(minutes=30)), interview("later", datetime.now(UTC))]
        )
    )
    new = client.post(f"/v1/counsel/candidates/{SAM}/check", headers=student(SAM)).json()["episode"]
    assert new["id"] != old["id"]
    with Session(db.engine) as session:  # both made in one tick
        first = session.get(Episode, uuid.UUID(old["id"]))
        session.get(Episode, uuid.UUID(new["id"])).created_at = first.created_at
        session.commit()

    talks = client.get(f"/v1/counsel/candidates/{SAM}/episodes", headers=student(SAM)).json()
    assert [t["id"] for t in talks] == [new["id"], old["id"]]
    again = client.post(f"/v1/counsel/candidates/{SAM}/check", headers=student(SAM)).json()
    assert again["episode"]["id"] == new["id"]
