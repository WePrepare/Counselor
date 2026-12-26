"""When a talk is due, and writing one.

**Due.** A talk comes after every N finished interviews — 1, 2 or 3, the
student's choice, 1 unless they say. The interviews counted are the ones no
talk covers yet (every talk records the interviews it is about; a failed one
covers none), so a student back after a week with three interviews gets ONE
talk about the three, not three talks. (Until 2026-12-10 they were the ones
that ended after the last talk was MADE: an interview ending in the same clock
tick, or between reading the history and saving the talk, was in no talk.)
A talk that is ready and not yet heard is the one shown; no
second is made on top of it — until N more interviews have ended that no talk
covers. Then it is stale, and ONE new talk covers its interviews and the new
ones; the old one stays in the list as far as it was heard. (Before
2026-11-15 an unfinished talk was shown for good, so every interview after it
went without one.)

**Writing.** Made in the background the moment it is due — while the student
reads their notes — so by the time they press play it is there: the facts
(casefile), the steps and the ask (plan), then the words (script). Every
upstream is optional: without M04 the talk has no goal, drive or trend in it;
without M06 there is nothing to talk about, and no talk is made.
"""

from __future__ import annotations

import logging
import threading
import uuid
from datetime import datetime
from typing import Any

from ai_core.timeutil import utcnow
from sqlalchemy import literal_column
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, desc, select

from . import casefile, config, counselors, plan, script
from .llm import LLM
from .models import CounselSettings, Episode
from .upstreams import Reader

log = logging.getLogger("uvicorn.error")

_making = threading.Lock()


def settings_for(db: Session, candidate_id: str) -> CounselSettings:
    """A student's settings, made with the defaults on their first visit.

    Today and the counsel page ask at the same moment, so two requests can both
    find no row and both insert one; the second lost on the primary key and
    answered 500 (Deployment_Analysis clearance, FINDINGS H7). The loser now
    reads the row the winner wrote.
    """
    found = db.get(CounselSettings, candidate_id)
    if found is not None:
        return found
    db.add(CounselSettings(candidate_id=candidate_id))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()  # a concurrent first visit made it first
    found = db.get(CounselSettings, candidate_id)
    if found is None:  # pragma: no cover - the insert failed for another reason
        raise RuntimeError(f"could not create counsel settings for {candidate_id}")
    return found


def newest_first(db: Session) -> list:
    """Talks by when they were made, newest first.

    Two talks can share a `created_at`: Windows' clock moves in 15.6 ms steps, and a
    stale talk and the one that replaces it are made one request apart. Their UUIDs say
    nothing about order, so on SQLite the rowid (insertion order) breaks the tie
    (2026-12-20: `test_a_talk_left_unheard_gives_way_once_more_interviews_end` failed
    whenever both landed in one tick, and the old talk was shown as the latest).
    """
    order = [desc(Episode.created_at)]
    if db.get_bind().dialect.name == "sqlite":
        order.append(literal_column("rowid").desc())
    return order


def latest(db: Session, candidate_id: str) -> Episode | None:
    return db.exec(
        select(Episode).where(Episode.candidate_id == candidate_id).order_by(*newest_first(db))
    ).first()


def waiting(db: Session, candidate_id: str) -> Episode | None:
    """A talk made and not yet heard to the end — the one to show."""
    last = latest(db, candidate_id)
    if last is not None and last.status in ("writing", "ready") and last.watched_at is None:
        return last
    return None


def covered(db: Session, candidate_id: str) -> set[str]:
    """The interviews a talk already covers. A failed talk gave nothing, so it covers none."""
    talks = db.exec(
        select(Episode).where(Episode.candidate_id == candidate_id, Episode.status != "failed")
    ).all()
    return {str(s) for talk in talks for s in talk.sessions}


def new_interviews(history: list[dict[str, Any]], done: set[str]) -> list[dict[str, Any]]:
    """Ended interviews no talk covers yet, newest first."""
    ended = [h for h in history if h.get("status") == "ended" and h.get("ended_at")]
    fresh = [h for h in ended if str(h["id"]) not in done]
    return sorted(fresh, key=lambda h: str(h["ended_at"]), reverse=True)


def check(db: Session, reader: Reader, candidate_id: str) -> dict[str, Any]:
    """What the student should see now: a talk to watch, or how many
    interviews until the next one. Makes the talk when it is due."""
    settings = settings_for(db, candidate_id)
    shown = waiting(db, candidate_id)
    keep = {"due": True, "episode": shown, "until_next": 0, "reason": None}
    if shown is not None and (settings.paused or shown.status == "writing"):
        return keep
    if shown is None and settings.paused:
        return {"due": False, "episode": None, "until_next": None, "reason": "paused"}
    history = reader.interviews(candidate_id)
    if history is None:
        if shown is not None:
            return keep
        return {"due": False, "episode": None, "until_next": None, "reason": "M06 is not answering"}
    if shown is not None:
        # The talk left unheard is shown until `every` more interviews have
        # ended that no talk covers; then one new talk covers both lots.
        newer = new_interviews(history, covered(db, candidate_id))
        if len(newer) < settings.every:
            return keep
        ids = [str(h["id"]) for h in newer]
        return _made(db, candidate_id, settings, ids + [s for s in shown.sessions if s not in ids])
    # A failed talk gave nothing, so its interviews are still owed one.
    fresh = new_interviews(history, covered(db, candidate_id))
    if len(fresh) < settings.every:
        # Another page may have had the talk made since `waiting` was read above.
        made = waiting(db, candidate_id)
        if made is not None:
            return {**keep, "episode": made}
        return {
            "due": False,
            "episode": None,
            "until_next": settings.every - len(fresh),
            "reason": None,
        }
    return _made(db, candidate_id, settings, [str(h["id"]) for h in fresh])


def _made(
    db: Session, candidate_id: str, settings: CounselSettings, sessions: list[str]
) -> dict[str, Any]:
    """A new talk about these interviews (newest first), to be written next.

    One talk, also when two pages ask in the same moment: both find it due, and the
    second is given the talk the first one made.
    """
    who = counselors.get(settings.counselor_id).id
    with _making:
        db.commit()  # what this request read before the lock may be out of date
        made = waiting(db, candidate_id)
        if made is not None and set(sessions) <= {str(s) for s in made.sessions}:
            return {"due": True, "episode": made, "until_next": 0, "reason": None}
        episode = Episode(candidate_id=candidate_id, counselor_id=who, sessions=sessions)
        db.add(episode)
        db.commit()
        db.refresh(episode)
    return {"due": True, "episode": episode, "until_next": 0, "reason": None}


def write(
    db: Session, reader: Reader, llm: LLM, episode_id: uuid.UUID, now: datetime | None = None
) -> Episode | None:
    """Write a talk that is due. Never raises: a failure is a status and a reason."""
    episode = db.get(Episode, episode_id)
    if episode is None or episode.status != "writing":
        return episode
    now = now or utcnow()
    try:
        _write(db, reader, llm, episode, now)
    except Exception as exc:  # noqa: BLE001 - a broken talk must say so, not hang
        log.exception("M16: writing talk %s failed", episode.id)
        episode.status, episode.reason = "failed", f"{type(exc).__name__}: {exc}"[:300]
    db.add(episode)
    db.commit()
    db.refresh(episode)
    return episode


def _write(db: Session, reader: Reader, llm: LLM, episode: Episode, now: datetime) -> None:
    cid = episode.candidate_id
    history = reader.interviews(cid) or []
    by_id = {str(h["id"]): h for h in history}
    covered = [by_id[s] for s in episode.sessions if s in by_id]
    reports = {s: r for s in episode.sessions if (r := reader.report(cid, s)) is not None}
    if not reports:
        episode.status, episode.reason = "failed", "no report could be read for these interviews"
        return
    previous = db.exec(
        select(Episode)
        .where(Episode.candidate_id == cid, Episode.id != episode.id, Episode.status == "ready")
        .order_by(desc(Episode.created_at))
    ).first()
    counselor = counselors.get(episode.counselor_id)
    # Covered interviews are newest first: the job practised last is the one to talk about.
    jd_id = next((str(c["jd_id"]) for c in covered if c.get("jd_id") and c.get("round")), None)
    case = casefile.build(
        now=now,
        covered=covered,
        reports=reports,
        history=history,
        profile=reader.profile(cid),
        mastery=reader.mastery(cid),
        trajectory=reader.trajectory(cid),
        previous=previous.model_dump(mode="json") if previous else None,
        counselor_name=counselor.name,
        job=reader.rounds(cid, jd_id) if jd_id else None,
    )
    steps = plan.actions(case)
    ask = plan.ask(case, now)
    words, source, reason = script.write(llm, case, counselor, steps, ask)
    episode.case = case.as_dict()
    episode.plan = steps
    episode.ask = ask
    episode.script = words
    episode.source, episode.reason = source, reason
    episode.status, episode.ready_at = "ready", utcnow()


def view(episode: Episode) -> dict[str, Any]:
    """What a student's browser is given: the talk, never the case file's
    internals beyond the facts the lines cite."""
    counselor = counselors.get(episode.counselor_id)
    chapters = episode.script.get("chapters", []) if episode.script else []
    words = sum(len(line["text"].split()) for c in chapters for line in c["lines"])
    return {
        "id": str(episode.id),
        "candidate_id": episode.candidate_id,
        "status": episode.status,
        "counselor": {
            "id": counselor.id,
            "name": counselor.name,
            "relation": counselor.relation,
            "role": counselor.role,
            "voice_id": counselor.voice_id,
        },
        "sessions": episode.sessions,
        "created_at": episode.created_at,
        "ready_at": episode.ready_at,
        "chapters": chapters,
        "plan": [
            {k: s[k] for k in ("id", "title", "why", "minutes", "href")} for s in episode.plan
        ],
        "ask": episode.ask,
        "answer": episode.answer,
        "reached": episode.reached,
        "watched_at": episode.watched_at,
        # About 150 words a minute, spoken.
        "seconds": round(words / 2.5),
        "source": episode.source,
        "reason": episode.reason if episode.status == "failed" else None,
    }


def settings_view(settings: CounselSettings) -> dict[str, Any]:
    return {
        "candidate_id": settings.candidate_id,
        "every": settings.every,
        "counselor_id": settings.counselor_id,
        "chosen": settings.counselor_id is not None,
        "mode": settings.mode,
        "paused": settings.paused,
        "every_choices": list(config.EVERY_CHOICES),
    }
