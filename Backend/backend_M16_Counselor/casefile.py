"""The case file: everything a talk may say, decided by code. Pure.

Spec §6.2: *the diagnosis is computed, not generated.* A counselor that is
handed a report and asked to "give feedback" writes the paragraph every
student has already read from every chatbot. So the model is never shown a
report. It is shown facts — each one plain sentence, numbered, with the
student's own words where there are some — and every line it writes must cite
the facts it says (script.py cuts a line that does not).

What is a fact here, and where it comes from:

    name      what to call the student                    M04 profile
    session   each interview the talk covers               M06 history + report
    best      the answer that held up best, quoted        M06 report
    held      topics that held                            M06 report summary
    gap       the one thing to work on, quoted            M06 report (its own focus)
    fix       the idea behind it                          M06 write-up / strong answer
    again     a question asked before, then against now   M06 report `last_time`
    rhythm    interviews this week against the goal       M06 history + M04 goal
    away      a long gap before this interview            M06 history
    drive     the next drive and how far it is            M04 profile
    job       the job they practise for, and what's left  M06 rounds
    moved     topics whose estimate rose since last time  M04 trajectory
    promise   what they said yes to last talk, and did    the last episode + history
    first     this is the first talk                      M16 itself

Nothing here judges an answer: M06 and M13 already did. This file only picks
what is worth saying out of what they decided.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from ai_core.timeutil import as_utc

#: Statuses M06's report gives a question that held, and that need work —
#: worst first, so the one to work on is the clearest gap.
HELD = ("correct",)
NEEDS_WORK = ("incorrect", "partial", "vague", "unsupported", "unanswered")
#: How long a quote may be, in words, before it is cut at a word.
QUOTE_WORDS = 22
#: A gap before an interview worth naming, in days.
AWAY_DAYS = 5
#: How far ahead a drive is worth bringing up.
DRIVE_HORIZON_DAYS = 60

MODE_WORDS = {
    "practice": "practice",
    "mock": "mock",
    "real_drive": "real-drive",
    "final_boss": "Final Boss",
}


@dataclass
class Fact:
    id: str
    kind: str
    #: The fact as one sentence, in words a person could say.
    text: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class CaseFile:
    name: str
    facts: list[Fact]
    #: The one topic to work on: {"concept_id", "topic"}, or None.
    focus: dict[str, str] | None = None
    #: Interviews in the last seven days, and the weekly goal (0 = none set).
    this_week: int = 0
    weekly_goal: int = 0
    #: The next drive within the horizon: {"label", "date", "days"}, or None.
    drive: dict[str, Any] | None = None
    #: The job their latest round was for: {"jd_id", "name", "done", "untried"}, or None.
    job: dict[str, Any] | None = None
    #: Topics that held, for a "go further" step when nothing needs work.
    held: list[dict[str, str]] = field(default_factory=list)

    def fact(self, kind: str) -> Fact | None:
        return next((f for f in self.facts if f.kind == kind), None)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)

    @staticmethod
    def from_dict(data: dict[str, Any]) -> CaseFile:
        facts = [Fact(**f) for f in data.get("facts", [])]
        return CaseFile(**{**data, "facts": facts})


# ── words ─────────────────────────────────────────────────────────────────────


def quote(text: str, words: int = QUOTE_WORDS) -> str:
    """The student's words, cut at a word if long. Never rephrased."""
    said = re.sub(r"\s+", " ", (text or "").strip()).strip('"“”')
    parts = said.split(" ")
    if len(parts) <= words:
        return said
    return " ".join(parts[:words]).rstrip(",;:") + "…"


def short_question(text: str, words: int = 14) -> str:
    """A question, cut down to what it is about — the panel's lead-in dropped."""
    q = re.sub(r"\s+", " ", (text or "").strip())
    # "Thanks, Meera. … Next up: DSA. Why is …?" -> "Why is …?"
    sentences = re.split(r"(?<=[.!?])\s+", q)
    asked = next(
        (s for s in reversed(sentences) if s.endswith("?")), sentences[-1] if sentences else q
    )
    return quote(asked, words)


def topic_name(concept_id: str | None, names: dict[str, str]) -> str:
    if not concept_id:
        return ""
    if concept_id in names:
        return names[concept_id]
    return concept_id.split(":", 1)[-1].replace("_", " ")


def drive_name(label: str) -> str:
    """ "Learnly campus" of "Learnly campus drive": every line here adds the word itself."""
    return re.sub(r"\s+drive$", "", label.strip(), flags=re.I) or label


def first_name(name: str) -> str:
    """What to call them aloud: "Hi Rohit", not "Hi Rohit Menon". A name that starts with an
    initial is said whole."""
    first = name.split(" ")[0]
    return first if len(first.strip(".")) > 2 else name


def written(q: dict[str, Any]) -> bool:
    """A question written for one job (M06 `rounds.py`). It is on no topic of the skill graph and
    has no score, and it is what the student is practising for."""
    return q.get("source") == "written"


def matters(q: dict[str, Any]) -> bool:
    """Judged surely enough, or about the job itself: before any other question."""
    return bool(q.get("scored")) or written(q)


def resume_line(q: dict[str, Any]) -> str:
    """The resume line a question asked about (M06 gives a claim's line as its
    `topic`), or "" for a question about a topic."""
    if str(q.get("concept_id") or "").startswith("claim:"):
        return re.sub(r"\s+", " ", str(q.get("topic") or "")).strip().rstrip(".")
    return ""


def about(q: dict[str, Any], names: dict[str, str]) -> str:
    """What a question was about, as it is said. A resume question's "concept"
    is the id of a claim, which is not something to say to anybody."""
    if str(q.get("concept_id") or "").startswith("claim:"):
        line = resume_line(q)
        return f"your resume line on {quote(line, 10)}" if line else "a line on your resume"
    if written(q) and not q.get("concept_id"):
        words = str(q.get("topic") or "").split()
        return " ".join(w if w.isupper() else w.lower() for w in words)
    return topic_name(q.get("concept_id"), names)


def heard(text: str, unsure: list) -> str:
    """`text` with every range the recogniser was unsure of (start, end) as an
    ellipsis: a mishearing is not the student's words, and is never quoted."""
    out, at = [], 0
    for start, end in sorted((int(a), int(b)) for a, b in unsure):
        if start < at or end <= start:
            continue
        out.append(text[at:start])
        out.append("\u2026")
        at = end
    out.append(text[at:])
    return "".join(out)


def when(at: datetime | None, today: date) -> str:
    if at is None:
        return "recently"
    day = as_utc(at).date()
    if day == today:
        return "today"
    if day == today - timedelta(days=1):
        return "yesterday"
    return f"on {day.day} {day.strftime('%B')}"


def parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return as_utc(datetime.fromisoformat(str(value).replace("Z", "+00:00")))
    except ValueError:
        return None


def plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


# ── the case ──────────────────────────────────────────────────────────────────


class _Facts:
    def __init__(self) -> None:
        self.items: list[Fact] = []

    def add(self, kind: str, text: str, **data: Any) -> Fact:
        fact = Fact(id=f"F{len(self.items) + 1}", kind=kind, text=text, data=data)
        self.items.append(fact)
        return fact


def build(
    *,
    now: datetime,
    covered: list[dict[str, Any]],
    reports: dict[str, dict[str, Any]],
    history: list[dict[str, Any]],
    profile: dict[str, Any] | None,
    mastery: dict[str, Any] | None,
    trajectory: dict[str, Any] | None,
    previous: dict[str, Any] | None,
    counselor_name: str,
    job: dict[str, Any] | None = None,
) -> CaseFile:
    """The facts for one talk.

    `covered` are the interviews this talk is about (M06 summaries, newest
    first) and `reports` their reports by id; `history` is every interview
    the student has had; `previous` is the last talk (models.Episode as a
    dict) or None; `job` is M06's rounds for the job practised last, or None.
    """
    today = as_utc(now).date()
    facts = _Facts()
    profile = profile or {}
    names = {
        m["concept_id"]: m["name"]
        for m in (mastery or {}).get("measured", [])
        if m.get("concept_id") and m.get("name")
    }

    # No made-up name: "there" ended a live talk "You've got this, there."
    name = (profile.get("display_name") or "").strip()
    facts.add(
        "name",
        f"The student is called {name}." if name else "The student's name is not known.",
        name=name,
    )

    if previous is None:
        facts.add("first", f"This is the first talk the student has had with {counselor_name}.")

    # Each interview the talk covers.
    questions: list[tuple[str, dict[str, Any]]] = []
    for item in covered:
        sid = str(item.get("id"))
        report = reports.get(sid) or {}
        qs = [
            q for q in report.get("questions", []) if q.get("status") not in (None, "not_reached")
        ]
        questions += [(sid, q) for q in qs]
        ended = parse_time(item.get("ended_at"))
        used = report.get("minutes_used")
        planned = report.get("minutes_planned") or item.get("requested_minutes")
        mode = MODE_WORDS.get(str(item.get("mode") or report.get("mode") or ""), "practice")
        kind = f"a {mode} interview"
        if item.get("round_title"):
            kind = f'a "{item["round_title"]}" round for a job they want'
        minutes = f" in {round(used)} minutes" if isinstance(used, int | float) else ""
        plan_note = f" ({planned} planned)" if planned and isinstance(used, int | float) else ""
        facts.add(
            "session",
            f"{when(ended, today).capitalize()}, {kind}: "
            f"{plural(len(qs), 'question')}{minutes}{plan_note}.",
            session_id=sid,
            questions=len(qs),
            mode=mode,
        )

    # The best answer: it held, it went deepest, and it was scored if any was.
    held = [(sid, q) for sid, q in questions if q.get("status") in HELD]
    held.sort(
        key=lambda p: (matters(p[1]), p[1].get("depth_reached") or 0), reverse=True
    )
    if held:
        _, q = held[0]
        said = _their_words(q)
        deeper = " through the follow-up" if (q.get("depth_reached") or 0) >= 1 else ""
        topic = about(q, names)
        text = f'On "{short_question(q.get("question", ""))}", the answer held up{deeper}.'
        if said:
            text += f' They said: "{quote(said)}"'
        facts.add("best", text, topic=topic, quote=quote(said) if said else "")

    held_topics = _unique(about(q, names) for _, q in held)
    # Each topic's concept, for a focused mock on it; a resume line has none.
    held_ids = {
        about(q, names): cid
        for _, q in held
        if (cid := str(q.get("concept_id") or "")) and not cid.startswith("claim:")
    }
    if held_topics:
        facts.add("held", f"What held up: {', '.join(held_topics)}.", topics=held_topics)

    # The one to work on: M06's own focus first, then the worst status.
    gap_sid, gap_q = _gap(questions)
    focus = None
    if gap_q is not None:
        topic = about(gap_q, names) or "this topic"
        concept = str(gap_q.get("concept_id") or "")
        # A resume line is not a topic a focused mock can be planned on.
        focus = {"concept_id": "" if concept.startswith("claim:") else concept, "topic": topic}
        asked_for = next((c.get("jd_id") for c in covered if str(c.get("id")) == gap_sid), None)
        if written(gap_q) and asked_for:
            focus["jd_id"] = str(asked_for)
        wrong = (gap_q.get("went_wrong") or [{}])[0]
        said = wrong.get("said") or ""
        why = (wrong.get("why") or gap_q.get("status_detail") or "").rstrip(".")
        asked = short_question(gap_q.get("question", ""))
        text = f'The one to work on is {topic}. On "{asked}", the feedback was: {why}.'
        if said:
            text += f' They said: "{quote(said)}"'
        facts.add(
            "gap", text, topic=topic, quote=quote(said) if said else "", status=gap_q.get("status")
        )
        idea = _the_idea(gap_q)
        if idea:
            facts.add("fix", f"The idea to learn: {idea}", topic=topic)

    for _, q in questions:
        if q.get("last_time"):
            asked_on = about(q, names) or "this"
            facts.add("again", f"Asked before about {asked_on}: {q['last_time'].rstrip('.')}.")
            break

    # Rhythm: interviews in the last seven days against the goal.
    ended_all = sorted(
        (
            t
            for t in (parse_time(h.get("ended_at")) for h in history if h.get("status") == "ended")
            if t
        ),
        reverse=True,
    )
    week_ago = as_utc(now) - timedelta(days=7)
    this_week = sum(1 for t in ended_all if t >= week_ago)
    goal = int(profile.get("weekly_goal") or 0)
    if goal:
        facts.add(
            "rhythm",
            f"{plural(this_week, 'interview')} in the last seven days; "
            f"their own goal is {goal} a week.",
            this_week=this_week,
            goal=goal,
        )
    else:
        facts.add(
            "rhythm",
            f"{plural(this_week, 'interview')} in the last seven days.",
            this_week=this_week,
        )
    facts.add(
        "total", f"{plural(len(ended_all), 'interview')} so far, in all.", total=len(ended_all)
    )

    # A long gap before the interviews this talk covers.
    covered_ids = {str(c.get("id")) for c in covered}
    before = [
        parse_time(h.get("ended_at"))
        for h in history
        if h.get("status") == "ended" and str(h.get("id")) not in covered_ids
    ]
    before = sorted((t for t in before if t), reverse=True)
    newest = max((t for t in (parse_time(c.get("ended_at")) for c in covered) if t), default=None)
    if before and newest:
        gap_days = (newest - before[0]).days
        if gap_days >= AWAY_DAYS:
            facts.add(
                "away",
                f"Before this, their last interview was {gap_days} days earlier.",
                days=gap_days,
            )

    # The next drive.
    drive = None
    for d in sorted(profile.get("drives") or [], key=lambda d: str(d.get("date") or "")):
        try:
            day = date.fromisoformat(str(d.get("date")))
        except ValueError:
            continue
        days = (day - today).days
        if 0 <= days <= DRIVE_HORIZON_DAYS:
            label = str(d.get("label") or "the drive")
            drive = {
                "label": label,
                "date": day.isoformat(),
                "days": days,
                "company_id": d.get("company_id"),
                "drive_id": d.get("drive_id"),
            }
            facts.add(
                "drive",
                f"The {drive_name(label)} drive is {days_away(days)}, "
                f"on {day.day} {day.strftime('%B')}.",
                **drive,
            )
            break

    # The job they are practising for, and what they have not tried for it.
    preparing = None
    if job and job.get("jd_id") and job.get("practised"):
        rounds = [r for r in job.get("rounds") or [] if r.get("title")]
        name_of = str(job.get("company") or job.get("role") or "this job")
        # The full interview last: the short rounds are what builds up to it.
        rounds.sort(key=lambda r: r.get("id") == "full")
        preparing = {
            "jd_id": str(job["jd_id"]),
            "name": name_of,
            "done": int(job["practised"]),
            "untried": [str(r["title"]) for r in rounds if not r.get("practised")],
        }
        role = f" ({job['role']})" if job.get("company") and job.get("role") else ""
        left = ", ".join(preparing["untried"])
        facts.add(
            "job",
            f"They are practising for {name_of}{role}: {plural(preparing['done'], 'round')} so far."
            + (f" Not tried yet: {left}." if left else " They have tried every kind of round."),
            **preparing,
        )

    # What moved: topics whose estimate rose between their last two points.
    moved = []
    for series in (trajectory or {}).get("series", []):
        points = series.get("points") or []
        if len(points) >= 2 and points[-1].get("theta", 0) > points[-2].get("theta", 0) + 0.2:
            moved.append(series.get("name") or topic_name(series.get("concept_id"), names))
    moved = _unique(moved)
    if moved:
        facts.add(
            "moved", f"Moved up since the time before: {', '.join(moved[:3])}.", topics=moved[:3]
        )

    # What they said yes to last time, and whether they did it.
    if previous and previous.get("answer") in ("yes", "one") and previous.get("ask"):
        ask = previous["ask"]
        promised = 1 if previous["answer"] == "one" else int(ask.get("count") or 1)
        since = parse_time(previous.get("answered_at") or previous.get("created_at"))
        by = _date(ask.get("by"))
        done = sum(1 for t in ended_all if since and t > since)
        kept = done >= promised
        # The next talk comes after the next interview, usually before the day they
        # chose: a promise with days left is on the way, not broken.
        still_open = not kept and by is not None and today <= by
        if kept:
            how = "and they did"
        elif still_open:
            how = f"and that day has not come yet: {done} done so far"
        else:
            how = f"and they did {done}"
        facts.add(
            "promise",
            f"Last talk they said yes to {plural(promised, 'interview')} before "
            f"{_day(ask.get('by'))}, {how}.",
            promised=promised,
            done=done,
            kept=kept,
            open=still_open,
            by=_day(ask.get("by")),
        )

    return CaseFile(
        name=first_name(name),
        facts=facts.items,
        focus=focus,
        this_week=this_week,
        weekly_goal=goal,
        drive=drive,
        job=preparing,
        # Two questions can share a topic: the one to fix is not also one to go deeper on.
        held=[
            {"topic": t, "concept_id": held_ids.get(t, "")}
            for t in held_topics
            if not focus or t != focus["topic"]
        ],
    )


def _their_words(q: dict[str, Any]) -> str:
    """The student's best sentence about a question: what M06 quoted, else
    their first answer."""
    for point in (q.get("writeup") or {}).get("strengths") or []:
        if point.get("evidence"):
            return str(point["evidence"])
    for exchange in q.get("exchanges") or []:
        if (
            exchange.get("role") == "candidate"
            and not exchange.get("retry")
            and exchange.get("text")
        ):
            return heard(str(exchange["text"]), exchange.get("unsure") or [])
    return ""


def _gap(questions: list[tuple[str, dict[str, Any]]]) -> tuple[str, dict[str, Any] | None]:
    """The question to work on, and the interview it was in: the worst status, then what
    matters most, then the newest."""
    for status in NEEDS_WORK:
        found = [pair for pair in questions if pair[1].get("status") == status]
        found.sort(key=lambda pair: matters(pair[1]), reverse=True)
        if found:
            return found[0]
    return "", None


def _the_idea(q: dict[str, Any]) -> str:
    """The right idea in a sentence or two: the write-up's correction, else
    the start of the strong answer."""
    writeup = q.get("writeup") or {}
    idea = writeup.get("correction") or q.get("one_strong_answer") or ""
    sentences = re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", idea).strip())
    out = ""
    for s in sentences:
        if len(out) + len(s) > 260:
            break
        out = f"{out} {s}".strip()
    return out


def _unique(items) -> list[str]:  # noqa: ANN001
    seen: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.append(item)
    return seen


def days_away(days: int) -> str:
    """`today`, `tomorrow`, or `5 days away`."""
    return {0: "today", 1: "tomorrow"}.get(days) or f"{plural(days, 'day')} away"


def _date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def _day(value: Any) -> str:
    day = _date(value)
    if day is None:
        return "the day they chose"
    return f"{day.strftime('%A')} {day.day} {day.strftime('%B')}"
