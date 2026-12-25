"""M16 routes — the talk after the report card.

Every route sits behind `enforce_access` on the ROUTER (access.py), so none can
be written without it. The noun is `counsel`: Platform_Shell routes one origin
by the first segment after /v1, and `candidates` is M04's.

    GET  /v1/counsel/counselors                        the four people
    GET  /v1/counsel/candidates/{cid}/settings         who, how often, how
    PUT  /v1/counsel/candidates/{cid}/settings
    POST /v1/counsel/candidates/{cid}/check            a talk to watch, or how
                                                       many interviews to the next
    GET  /v1/counsel/candidates/{cid}/episodes         every talk, newest first
    GET  /v1/counsel/episodes/{id}                     one talk
    POST /v1/counsel/episodes/{id}/progress            how far it was heard
    POST /v1/counsel/episodes/{id}/answer              the answer to the ask
    POST /v1/counsel/candidates/{cid}/walkthroughs     go through one interview's
                                                       notes with me (opens the one
                                                       made, or writes one)
    GET  /v1/counsel/walkthroughs/{id}                 one walk
    POST /v1/counsel/walkthroughs/{id}/progress        how far it was heard
"""

from __future__ import annotations

import threading
import uuid
from datetime import timedelta
from typing import Annotated, Literal

from ai_core import student_keys
from ai_core.guard import require_candidate
from ai_core.identity import Principal
from ai_core.timeutil import as_utc, utcnow
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from . import config, counselors, db, episodes, walks
from . import erase as erase_module
from .access import enforce_access
from .llm import get_llm
from .models import Episode, Walkthrough
from .script import KEYS
from .upstreams import Reader, Upstreams

router = APIRouter(prefix="/v1/counsel", tags=["counsel"], dependencies=[Depends(enforce_access)])
SessionDep = Annotated[Session, Depends(db.get_session)]

#: A talk still "writing" after this long lost its writer (a restart): write it again.
STALE_WRITING = timedelta(seconds=90)

_reader: Reader | None = None


def get_reader() -> Reader:
    global _reader
    if _reader is None:
        _reader = Upstreams()
    return _reader


def set_reader(reader: Reader | None) -> None:
    """Replace what talks read from. For tests, and for nothing else."""
    global _reader
    _reader = reader


#: The talks being written now. A page asks every 2 seconds while a talk says
#: "writing"; past STALE_WRITING each of those asks used to start another writer,
#: every one of them a model call on the student's own key.
_writing: set[uuid.UUID] = set()
_writing_lock = threading.Lock()


def _write_later(episode_id: uuid.UUID) -> None:
    with _writing_lock:
        if episode_id in _writing:
            return
        _writing.add(episode_id)
    try:
        with Session(db.engine) as session:
            found = session.get(Episode, episode_id)
            with student_keys.acting_for(found.candidate_id if found else None):
                while found is not None:
                    said_by = found.counselor_id
                    episodes.write(session, get_reader(), get_llm(), episode_id)
                    session.refresh(found)
                    if found.status != "ready" or found.counselor_id == said_by:
                        break
                    # Another mentor was picked while this was being written: it is theirs now.
                    found.status = "writing"
                    session.add(found)
                    session.commit()
    finally:
        with _writing_lock:
            _writing.discard(episode_id)


def _resume_if_lost(episode: Episode, tasks: BackgroundTasks) -> None:
    if episode.status == "writing" and utcnow() - as_utc(episode.created_at) > STALE_WRITING:
        tasks.add_task(_write_later, episode.id)


def _episode(session: Session, episode_id: uuid.UUID) -> Episode:
    found = session.get(Episode, episode_id)
    if found is None:
        raise HTTPException(status_code=404, detail="No such talk.")
    return found


# ── who, and how ─────────────────────────────────────────────────────────────


@router.get("/counselors")
def list_counselors() -> list[dict]:
    """The mentors a student can talk to — every face AI-generated, labelled so."""
    default = counselors.default_id()
    return [
        {
            "id": c.id,
            "name": c.name,
            "relation": c.relation,
            "role": c.role,
            "blurb": c.blurb,
            "voice_id": c.voice_id,
            "default": c.id == default,
        }
        for c in counselors.all_counselors()
    ]


class SettingsIn(BaseModel):
    every: int | None = Field(
        default=None, description="A talk after every N interviews: 1, 2 or 3."
    )
    counselor_id: str | None = None
    mode: Literal["video", "audio", "text"] | None = None
    paused: bool | None = None


@router.delete("/candidates/{candidate_id}", tags=["rights"])
def erase_candidate(
    candidate_id: str,
    session: SessionDep,
    principal: Principal | None = Depends(enforce_access),
) -> dict:
    """Settings' "Delete everything", M16's part (2026-12-10): every talk (each quoting the
    student's answers), walkthrough and setting held on them. The student or an admin only."""
    require_candidate(principal, candidate_id)
    removed = erase_module.erase(session, candidate_id)
    return {"module": "M16", "candidate_id": candidate_id, "deleted": removed}


@router.get("/candidates/{candidate_id}/settings")
def get_settings(candidate_id: str, session: SessionDep) -> dict:
    return episodes.settings_view(episodes.settings_for(session, candidate_id))


@router.put("/candidates/{candidate_id}/settings")
def put_settings(
    candidate_id: str, body: SettingsIn, session: SessionDep, tasks: BackgroundTasks
) -> dict:
    settings = episodes.settings_for(session, candidate_id)
    rewrite: uuid.UUID | None = None
    if body.every is not None:
        if body.every not in config.EVERY_CHOICES:
            raise HTTPException(
                status_code=422, detail="A talk comes after every 1, 2 or 3 interviews."
            )
        settings.every = body.every
    if body.counselor_id is not None:
        if body.counselor_id not in {c.id for c in counselors.all_counselors()}:
            raise HTTPException(status_code=422, detail="No such counselor.")
        settings.counselor_id = body.counselor_id
        # A talk not yet heard is said by whoever the student just picked.
        shown = episodes.waiting(session, candidate_id)
        if shown is not None and shown.reached is None and shown.counselor_id != body.counselor_id:
            shown.counselor_id = body.counselor_id
            if shown.status == "ready":
                shown.status = "writing"  # their words, in the new person's manner
            rewrite = shown.id
            session.add(shown)
    if body.mode is not None:
        settings.mode = body.mode
    if body.paused is not None:
        settings.paused = body.paused
    settings.updated_at = utcnow()
    session.add(settings)
    session.commit()
    session.refresh(settings)
    if rewrite is not None:
        tasks.add_task(_write_later, rewrite)
    return episodes.settings_view(settings)


# ── the talk ─────────────────────────────────────────────────────────────────


@router.post("/candidates/{candidate_id}/check")
def check(candidate_id: str, session: SessionDep, tasks: BackgroundTasks) -> dict:
    """Called when a student finishes an interview and when Today opens."""
    got = episodes.check(session, get_reader(), candidate_id)
    episode = got["episode"]
    if episode is not None and episode.status == "writing":
        if episode.created_at and utcnow() - as_utc(episode.created_at) < timedelta(seconds=2):
            tasks.add_task(_write_later, episode.id)  # just made: write it now
        else:
            _resume_if_lost(episode, tasks)
    return {
        "due": got["due"],
        "until_next": got["until_next"],
        "reason": got["reason"],
        "episode": episodes.view(episode) if episode is not None else None,
    }


@router.get("/candidates/{candidate_id}/episodes")
def list_episodes(candidate_id: str, session: SessionDep) -> list[dict]:
    rows = session.exec(
        select(Episode)
        .where(Episode.candidate_id == candidate_id, Episode.status != "failed")
        .order_by(*episodes.newest_first(session))
        .limit(30)
    ).all()
    return [episodes.view(e) for e in rows]


@router.get("/episodes/{episode_id}")
def get_episode(episode_id: uuid.UUID, session: SessionDep, tasks: BackgroundTasks) -> dict:
    episode = _episode(session, episode_id)
    _resume_if_lost(episode, tasks)
    return episodes.view(episode)


class ProgressIn(BaseModel):
    reached: str
    finished: bool = False


@router.post("/episodes/{episode_id}/progress")
def progress(episode_id: uuid.UUID, body: ProgressIn, session: SessionDep) -> dict:
    episode = _episode(session, episode_id)
    if body.reached not in KEYS:
        raise HTTPException(status_code=422, detail="No such chapter.")
    if episode.reached is None or KEYS.index(body.reached) > KEYS.index(episode.reached):
        episode.reached = body.reached
    if body.finished and episode.watched_at is None:
        episode.watched_at = utcnow()
    session.add(episode)
    session.commit()
    session.refresh(episode)
    return episodes.view(episode)


class AnswerIn(BaseModel):
    option: str


@router.post("/episodes/{episode_id}/answer")
def answer(episode_id: uuid.UUID, body: AnswerIn, session: SessionDep) -> dict:
    episode = _episode(session, episode_id)
    offered = {o["id"] for o in (episode.ask or {}).get("options", [])}
    if body.option not in offered:
        raise HTTPException(status_code=422, detail="That isn't one of the answers on offer.")
    episode.answer, episode.answered_at = body.option, utcnow()
    session.add(episode)
    session.commit()
    session.refresh(episode)
    return episodes.view(episode)


# ── a walk through the notes ─────────────────────────────────────────────────

#: One writer per walk: two "go through my notes" arriving together (a double
#: click, React's development double-effect) must not start two.
_starting = threading.Lock()


def _walk_later(walk_id: uuid.UUID) -> None:
    with Session(db.engine) as session:
        found = session.get(Walkthrough, walk_id)
        with student_keys.acting_for(found.candidate_id if found else None):
            walks.write(session, get_reader(), get_llm(), walk_id)


def _write_walk(session: Session, walk: Walkthrough, tasks: BackgroundTasks) -> None:
    """Hand a walk to a writer when it has none: new, or its writer went quiet."""
    if walk.status != "writing" or (walk.stage is not None and not walks.lost(walk)):
        return
    walk.stage, walk.beat_at = "Starting", utcnow()
    session.add(walk)
    session.commit()
    tasks.add_task(_walk_later, walk.id)


def _walkthrough(session: Session, walkthrough_id: uuid.UUID) -> Walkthrough:
    found = session.get(Walkthrough, walkthrough_id)
    if found is None:
        raise HTTPException(status_code=404, detail="No such walk through your notes.")
    return found


class WalkIn(BaseModel):
    session_id: str = Field(description="The interview whose notes to go through.")


@router.post("/candidates/{candidate_id}/walkthroughs")
def start_walkthrough(
    candidate_id: str, body: WalkIn, session: SessionDep, tasks: BackgroundTasks
) -> dict:
    """ "Go through my notes with me." Opens the walk already made for this
    interview and mentor, or starts writing one — which takes minutes."""
    with _starting:
        walk = walks.start(session, candidate_id, body.session_id)
        _write_walk(session, walk, tasks)
        session.refresh(walk)
    return walks.view(walk)


@router.get("/walkthroughs/{walkthrough_id}")
def get_walkthrough(walkthrough_id: uuid.UUID, session: SessionDep, tasks: BackgroundTasks) -> dict:
    walk = _walkthrough(session, walkthrough_id)
    with _starting:
        _write_walk(session, walk, tasks)
    return walks.view(walk)


@router.post("/walkthroughs/{walkthrough_id}/progress")
def walkthrough_progress(walkthrough_id: uuid.UUID, body: ProgressIn, session: SessionDep) -> dict:
    walk = _walkthrough(session, walkthrough_id)
    keys = [c["key"] for c in (walk.script or {}).get("chapters", [])]
    if body.reached not in keys:
        raise HTTPException(status_code=422, detail="No such chapter.")
    if walk.reached not in keys or keys.index(body.reached) > keys.index(walk.reached):
        walk.reached = body.reached
    if body.finished and walk.watched_at is None:
        walk.watched_at = utcnow()
    session.add(walk)
    session.commit()
    session.refresh(walk)
    return walks.view(walk)
