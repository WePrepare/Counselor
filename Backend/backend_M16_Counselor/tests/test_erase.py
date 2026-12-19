"""Erasing a student (2026-12-10): Settings' "Delete everything" reaches M16.

It called only M04, and every talk stayed here, each one quoting the student's answers. These pin
what the erase removes, what it leaves (another student's talks), and who may ask.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from backend_M16_Counselor import db
from backend_M16_Counselor import router as router_module
from backend_M16_Counselor.app import app
from backend_M16_Counselor.llm import NullLLM, set_llm
from backend_M16_Counselor.models import CounselSettings, Episode

from .conftest import FakeReader, student

RIYA = "e4e03be0-a233-8ea5-8342-16e914e53d92"
ARJUN = "0b6c2a51-7f1e-4c55-9d1e-2f3a4b5c6d7e"


@pytest.fixture
def client():
    router_module.set_reader(FakeReader())
    set_llm(NullLLM("tests run without a model"))
    with TestClient(app) as c:
        yield c
    router_module.set_reader(None)
    set_llm(None)


def _held(who: str) -> tuple[int, int]:
    with Session(db.engine) as session:
        talks = session.exec(select(Episode).where(Episode.candidate_id == who)).all()
        settings = session.exec(
            select(CounselSettings).where(CounselSettings.candidate_id == who)
        ).all()
    return len(talks), len(settings)


def _talk(client, who: str) -> None:
    client.put(f"/v1/counsel/candidates/{who}/settings", json={"every": 1}, headers=student(who))
    client.post(f"/v1/counsel/candidates/{who}/check", headers=student(who))


def test_a_student_erases_every_talk_and_setting(client):
    _talk(client, RIYA)
    _talk(client, ARJUN)
    assert _held(RIYA)[0] >= 1 and _held(RIYA)[1] == 1

    response = client.delete(f"/v1/counsel/candidates/{RIYA}", headers=student(RIYA))

    assert response.status_code == 200, response.text
    assert response.json()["module"] == "M16"
    assert _held(RIYA) == (0, 0)
    assert _held(ARJUN)[1] == 1, "another student's settings went too"


def test_nobody_else_may_erase_a_student(client):
    _talk(client, RIYA)
    stranger = client.delete(f"/v1/counsel/candidates/{RIYA}", headers=student(ARJUN))
    officer = client.delete(
        f"/v1/counsel/candidates/{RIYA}",
        headers={"X-Role": "placement_officer", "X-Candidate-Id": "po-1"},
    )
    assert stranger.status_code == 403
    assert officer.status_code == 403
    assert _held(RIYA)[1] == 1
