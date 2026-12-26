"""What to do next, and the one thing a talk asks for. Pure.

Spec §2.3: *exactly one primary action*, and at most two more. Each is a
thing the student can start from the talk itself — a link into a focused
mock (`/mock?focus=<concept>&label=<topic>`, the link M06's notes already use
for "Practise X again") — with how long it takes, so "tonight, fifteen
minutes" is a plan and "work on hashing" is not.

The ask is the commitment the next talk holds them to (spec §2.5: the nudge
"references a commitment *they* made"). It is sized to their own weekly goal,
never to ours: the interviews still to do this week to meet it, at least one.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import quote, urlencode

from ai_core.timeutil import as_utc

from .casefile import CaseFile, days_away, drive_name, plural

#: How long one practice step takes, as said to the student.
FOCUSED_MINUTES = 15
INTERVIEW_MINUTES = 15
#: A drive this close changes the second step to practising for it.
DRIVE_SOON_DAYS = 30


def actions(case: CaseFile) -> list[dict[str, Any]]:
    """At most three steps, the first the one that matters most."""
    steps: list[dict[str, Any]] = []
    gap = case.fact("gap")
    # "The next one asks harder" is true of a topic. A job's round is practised as a round.
    deeper = next((h for h in case.held if h.get("concept_id")), None) or (
        case.held[0] if case.held and not case.job else None
    )
    if case.focus and gap:
        topic = case.focus["topic"]
        steps.append(
            {
                "id": "P1",
                "title": f"Practise {topic} again",
                "why": f"It's the one that didn't hold ({gap.id}).",
                "minutes": FOCUSED_MINUTES,
                "href": _focused(case.focus["concept_id"], topic, case.focus.get("jd_id", "")),
                "facts": [gap.id],
            }
        )
    elif deeper:
        # Nothing needs work: go further where it held (a harder follow-up).
        topic = deeper["topic"]
        held = case.fact("held")
        steps.append(
            {
                "id": "P1",
                "title": f"Go deeper on {topic}",
                "why": "It held - the next one asks harder.",
                "minutes": FOCUSED_MINUTES,
                "href": _focused(deeper.get("concept_id", ""), topic),
                "facts": [held.id] if held else [],
            }
        )
    drive = case.fact("drive")
    soon = bool(case.drive and drive and case.drive["days"] <= DRIVE_SOON_DAYS)
    job = case.fact("job")
    if case.job and job and (not soon or _same_company(case.job["name"], case.drive["label"])):
        # The job itself: a round of it they have not tried, before another ordinary mock.
        untried = case.job["untried"]
        steps.append(
            {
                "id": f"P{len(steps) + 1}",
                "title": f'Try the "{untried[0]}" round for {case.job["name"]}'
                if untried
                else f"Another round for {case.job['name']}",
                "why": f"The drive is {days_away(case.drive['days'])}."
                if soon
                else "You haven't tried that one yet."
                if untried
                else "New questions every time.",
                "minutes": INTERVIEW_MINUTES,
                "href": f"/mock/for/{quote(case.job['jd_id'])}",
                "facts": [job.id, *([drive.id] if soon else [])],
            }
        )
    elif soon:
        steps.append(
            {
                "id": f"P{len(steps) + 1}",
                # Its format only for a drive we know: a company typed with no drive picked
                # opened the ordinary setup under this title (25 Dec live run).
                "title": f"An interview in {case.drive['label']}'s format"
                if _drive_mock(case.drive) != "/practice"
                else f"A mock interview before the {drive_name(case.drive['label'])} drive",
                "why": f"It's {days_away(case.drive['days'])}.",
                "minutes": INTERVIEW_MINUTES,
                "href": _drive_mock(case.drive),
                "facts": [drive.id],
            }
        )
    held = case.fact("held")
    if case.focus and deeper and held and len(steps) < 3:
        # The gap comes first; where it held, the next one asks harder.
        topic = deeper["topic"]
        steps.append(
            {
                "id": f"P{len(steps) + 1}",
                "title": f"Go deeper on {topic}",
                "why": "It held - the next one asks harder.",
                "minutes": FOCUSED_MINUTES,
                "href": _focused(deeper.get("concept_id", ""), topic),
                "facts": [held.id],
            }
        )
    # How many interviews this week is the ask's to say (ask()), not a step's:
    # the same number twice reads as nagging. Only a talk with nothing else
    # to suggest makes it a step.
    rhythm = case.fact("rhythm")
    if rhythm and not steps:
        steps.append(
            {
                "id": "P1",
                "title": "One more interview this week",
                "why": "To keep your own weekly goal."
                if case.weekly_goal
                else "To keep the rhythm.",
                "minutes": INTERVIEW_MINUTES,
                "href": "/practice",
                "facts": [rhythm.id],
            }
        )
    return steps[:3]


def ask(case: CaseFile, now: datetime) -> dict[str, Any]:
    """The one commitment, and the answers on offer."""
    count = max(case.weekly_goal - case.this_week, 1) if case.weekly_goal else 1
    today = as_utc(now).date()
    by = _next_sunday(today)
    # At most one a day: "3 more interviews by Sunday" was asked on a Saturday (26 Dec).
    count = min(count, 3, (by - today).days)
    by_text = f"{by.strftime('%A')} {by.day} {by.strftime('%B')}"
    # What the counselor says back, so the answer is heard (written by rule:
    # an acknowledgement has no facts in it to get wrong).
    day = by.strftime("%A")
    options = [
        {
            "id": "yes",
            "label": f"Yes, {plural(count, 'interview')} by {day}",
            "reply": f"Deal. I'll ask you how it went after {day}.",
        }
    ]
    if count > 1:
        options.append(
            {"id": "one", "label": "Make it one", "reply": "One it is. Make that one count."}
        )
    options.append(
        {
            "id": "not_now",
            "label": "Not this week",
            "reply": "Fair enough. Rest well, and we'll pick it up next week.",
        }
    )
    return {
        "count": count,
        "by": by.isoformat(),
        "text": f"{plural(count, 'more interview')} by {by_text}",
        "options": options,
    }


def _same_company(job: str, drive: str) -> bool:
    """Whether a job and a drive, each named by the student, are the same company's."""
    a, b = job.casefold().strip(), drive.casefold().strip()
    return bool(a and b) and (a in b or b in a)


def _focused(concept_id: str, topic: str, jd_id: str = "") -> str:
    if not concept_id:
        return f"/mock/for/{quote(jd_id)}" if jd_id else "/practice"
    return f"/mock?focus={quote(concept_id)}&label={quote(topic)}"


def _drive_mock(drive: dict[str, Any]) -> str:
    """A mock planned from this drive (Today's own link), when it is one M15 knows."""
    if drive.get("company_id") and drive.get("drive_id"):
        params = {"company": drive["company_id"], "drive": drive["drive_id"]}
        return f"/mock?{urlencode({**params, 'label': drive['label']})}"
    return "/practice"


def _next_sunday(today: date) -> date:
    """This week's Sunday, or next week's if today is Sunday already."""
    days = (6 - today.weekday()) % 7 or 7
    return today + timedelta(days=days)
