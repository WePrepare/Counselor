"""What a talk may say about a promise, a drive and a resume question — and that
one talk is written once."""

from __future__ import annotations

import copy
import threading
import uuid
from datetime import timedelta

import pytest
from sqlmodel import Session, select

from backend_M16_Counselor import casefile, counselors, db, episodes, plan, router, script
from backend_M16_Counselor.models import Episode

from .conftest import NOW, REPORT, SESSION, FakeReader

TARA = counselors.get("counsel_tara")


def build(report=REPORT, profile=None, previous=None):  # noqa: ANN001, ANN201
    reader = FakeReader()
    return casefile.build(
        now=NOW,
        covered=reader.history,
        reports={SESSION: report},
        history=reader.history,
        profile={**reader.profile("c"), **(profile or {})},
        mastery=reader.mastery("c"),
        trajectory=None,
        previous=previous,
        counselor_name="Tara",
    )


def words(case) -> str:  # noqa: ANN001
    said = script.template_script(case, TARA, plan.actions(case), plan.ask(case, NOW))
    return " ".join(line["text"] for c in said["chapters"] for line in c["lines"])


def only(status: str, **over) -> dict:  # noqa: ANN003
    """The live report with its hashing question as the only one that needs work."""
    report = copy.deepcopy(REPORT)
    for q in report["questions"]:
        if q["concept_id"] == "concept:hashing":
            q.update({"status": status, **over})
    return report


@pytest.mark.parametrize("status", ["vague", "unsupported"])
def test_an_answer_without_substance_is_something_to_work_on(status: str):
    case = build(only(status))
    assert case.fact("gap") is not None
    assert "Nothing broke this time" not in words(case)


def test_a_promise_with_days_left_is_not_called_broken():
    previous = {
        "answer": "yes",
        "ask": {"count": 3, "by": "2026-11-01", "text": "3 more interviews by Sunday 1 November"},
        "answered_at": (NOW - timedelta(days=1)).isoformat(),
    }
    case = build(previous=previous)
    assert case.fact("promise").data["open"]
    assert "there's still time" in words(case)
    assert "let's reset" not in words(case)


@pytest.mark.parametrize(
    ("date", "said"),
    [("2026-10-29", "Amazon is today."), ("2026-10-30", "Amazon is tomorrow.")],
)
def test_a_drive_that_close_is_said_as_people_say_it(date: str, said: str):
    case = build(profile={"drives": [{"label": "Amazon", "date": date}]})
    assert said in words(case)


def test_the_drives_step_opens_that_drives_own_mock():
    known = {"label": "Amazon", "date": "2026-11-19", "company_id": "c1", "drive_id": "d1"}
    steps = plan.actions(build(profile={"drives": [known]}))
    assert "/mock?company=c1&drive=d1&label=Amazon" in [s["href"] for s in steps]
    steps = plan.actions(build(profile={"drives": [{**known, "drive_id": None}]}))
    assert not any("company=" in s["href"] for s in steps)
    # No drive picked: its format isn't promised.
    assert "A mock interview before the Amazon drive" in [s["title"] for s in steps]


def test_going_deeper_opens_an_interview_on_that_topic():
    held = [s for s in plan.actions(build()) if s["title"].startswith("Go deeper on")]
    assert held
    assert all(s["href"].startswith("/mock?focus=concept%3A") for s in held)


def test_a_resume_question_is_named_by_its_line_never_by_an_id():
    claim = f"claim:{uuid.uuid4()}"
    case = build(only("incorrect", concept_id=claim, topic="Built a rate limiter in Redis."))
    assert "Built a rate limiter in Redis" in case.focus["topic"]
    assert claim.split(":")[1] not in words(case)
    assert plan.actions(case)[0]["href"] == "/practice"


def test_the_topic_to_fix_is_not_also_the_one_to_go_deeper_on():
    report = copy.deepcopy(REPORT)
    for q in report["questions"]:
        q["concept_id"] = "concept:hashing"
    titles = [s["title"] for s in plan.actions(build(report))]
    assert "Practise Hashing again" in titles
    assert "Go deeper on Hashing" not in titles


def test_a_word_the_recogniser_was_unsure_of_is_not_quoted():
    q = {"exchanges": [{"role": "candidate", "text": "Uho of one lookups", "unsure": [[0, 10]]}]}
    assert casefile._their_words(q) == "\u2026 lookups"


def test_two_pages_asking_together_get_one_talk():
    seen: list[uuid.UUID] = []

    def ask() -> None:
        with Session(db.engine) as session:
            seen.append(episodes.check(session, FakeReader(), "c")["episode"].id)

    with Session(db.engine) as session:
        episodes.settings_for(session, "c")
    pages = [threading.Thread(target=ask) for _ in range(4)]
    [p.start() for p in pages]
    [p.join() for p in pages]
    with Session(db.engine) as session:
        assert len(session.exec(select(Episode)).all()) == 1
    assert len(seen) == 4 and len(set(seen)) == 1


def test_a_talk_has_one_writer_and_a_new_mentor_gets_their_own_words(monkeypatch):
    with Session(db.engine) as session:
        talk = Episode(candidate_id="c", counselor_id="counsel_tara", sessions=[SESSION])
        session.add(talk)
        session.commit()
        talk_id = talk.id
    wrote: list[str] = []

    def write(session, _reader, _llm, episode_id):  # noqa: ANN001, ANN202
        episode = session.get(Episode, episode_id)
        wrote.append(episode.counselor_id)
        if len(wrote) == 1:
            router._write_later(episode_id)  # the page asks again meanwhile
            with Session(db.engine) as other:  # and the student picks another mentor
                theirs = other.get(Episode, episode_id)
                theirs.counselor_id = "counsel_kabir"
                other.add(theirs)
                other.commit()
        episode.status = "ready"
        session.add(episode)
        session.commit()

    monkeypatch.setattr(router.episodes, "write", write)
    router._write_later(talk_id)
    assert wrote == ["counsel_tara", "counsel_kabir"]
    assert not router._writing
