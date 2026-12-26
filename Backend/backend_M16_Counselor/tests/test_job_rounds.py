"""A talk after rounds for one job: it is about that job (26 Dec 2026).

A student did five rounds for a sales drive and their mentor talked only about
the morning's seating puzzle: a question written for a job is on no topic of
the skill graph and has no score, so it had no name and always came last.
"""

from __future__ import annotations

from datetime import timedelta

from backend_M16_Counselor import casefile, counselors, plan, script

from .conftest import NOW, REPORT, SESSION, FakeReader, interview

JD = "7b7bf23e-0000-4000-8000-000000000001"


def asked(topic: str, status: str, said: str, **extra) -> dict:
    return {
        "question": f"What would you do about {topic}?",
        "source": "written",
        "scored": False,
        "concept_id": "",
        "topic": topic,
        "status": status,
        "status_detail": "Part of a strong answer was there; part was missing.",
        "depth_reached": 1,
        "exchanges": [{"role": "candidate", "text": said}],
        "went_wrong": [{"said": said, "why": "nobody can promise that"}]
        if status == "incorrect"
        else [],
        **extra,
    }


ROUND = {
    "session_id": "work",
    "mode": "practice",
    "minutes_used": 6.0,
    "minutes_planned": 15,
    "questions": [
        asked("Fee Objection Handling", "correct", "I would ask my manager before I promise."),
        asked("Student Counseling", "incorrect", "Take technology, it has guaranteed placement."),
    ],
}


def rounds(company: str = "Learnly", **done: int) -> dict:
    titles = {"full": "Full interview", "work": "On the job", "case": "Short case"}
    return {
        "jd_id": JD,
        "company": company,
        "role": "Inside Sales Associate",
        "practised": sum(done.values()),
        "rounds": [
            {"id": key, "title": title, "practised": done.get(key, 0)}
            for key, title in titles.items()
        ],
    }


def build(job=None, drive="Learnly campus drive"):  # noqa: ANN001, ANN201
    reader = FakeReader(
        [
            {
                **interview("work", NOW - timedelta(minutes=5)),
                "jd_id": JD,
                "round": "work",
                "round_title": "On the job",
            },
            interview(SESSION, NOW - timedelta(hours=5)),
        ]
    )
    profile = {
        "display_name": "Asha Menon",
        "weekly_goal": 3,
        "drives": [{"label": drive, "date": "2026-11-04"}],
    }
    return casefile.build(
        now=NOW,
        covered=reader.history,
        reports={"work": ROUND, SESSION: REPORT},
        history=reader.history,
        profile=profile,
        mastery=reader.mastery("c"),
        trajectory=None,
        previous=None,
        counselor_name="Tara",
        job=job,
    )


def test_the_talk_is_about_the_job_they_practised_for():
    case = build(rounds(work=1))
    gap, best = case.fact("gap"), case.fact("best")
    assert gap.data["topic"] == "student counseling"
    assert gap.data["quote"] == "Take technology, it has guaranteed placement."
    assert best.data["topic"] == "fee objection handling"
    assert 'a "On the job" round for a job they want' in case.fact("session").text
    assert case.fact("job").text == (
        "They are practising for Learnly (Inside Sales Associate): 1 round so far. "
        "Not tried yet: Short case, Full interview."
    )


def test_the_steps_open_that_job_and_name_a_round_not_tried():
    steps = plan.actions(build(rounds(work=1)))
    assert [(s["title"], s["href"]) for s in steps[:2]] == [
        ("Practise student counseling again", f"/mock/for/{JD}"),
        ('Try the "Short case" round for Learnly', f"/mock/for/{JD}"),
    ]
    assert steps[1]["why"] == "The drive is 6 days away."
    everything = plan.actions(build(rounds(work=1, case=2, full=1)))
    assert everything[1]["title"] == "Another round for Learnly"


def test_a_drive_at_another_company_keeps_its_own_step():
    steps = plan.actions(build(rounds(work=1), drive="Amazon"))
    assert steps[1]["title"] == "A mock interview before the Amazon drive"


def test_without_the_rounds_a_talk_still_has_its_steps():
    case = build(None)
    assert case.job is None and case.fact("job") is None
    assert (
        plan.actions(case)[1]["title"] == "A mock interview before the Learnly campus drive"
    )


def test_the_plain_talk_says_their_first_name_and_the_job():
    case = build(rounds(work=1))
    steps, ask = plan.actions(case), plan.ask(case, NOW)
    said = script.template_script(case, counselors.get("tara"), steps, ask)
    text = " ".join(line["text"] for ch in said["chapters"] for line in ch["lines"])
    assert "You've done 1 round for Learnly." in text
    assert "Asha" in text and "Asha Menon" not in text
    assert "guaranteed placement." in text and "Honest." not in text
    assert casefile.first_name("S. Kumar") == "S. Kumar"
