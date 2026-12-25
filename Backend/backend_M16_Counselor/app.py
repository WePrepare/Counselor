"""M16 — Counselor, on its reserved port 8116 (PORTS.txt).

.venv\\Scripts\\python -m uvicorn backend_M16_Counselor.app:app --port 8116
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from ai_core import capacity
from ai_core.dependencies import DependencyRegistry
from ai_core.signed_identity import install_from_env
from ai_core.student_keys import ActingStudentMiddleware
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func
from sqlmodel import Session, select

from . import config, counselors, db
from .llm import get_llm
from .models import Episode
from .router import router

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # With IDENTITY_SECRET set (the shell's), only the shell's signed X-Identity names
    # a caller; X-Role and X-Candidate-Id no longer do (FINDINGS B2). A deployment sets
    # AI_REQUIRE_SIGNED_IDENTITY=1 so a missing secret stops the boot, here, loudly.
    install_from_env()
    # Requests here wait for a model. They wait in threads, so there must be enough of them.
    capacity.install()
    db.init()
    get_llm()  # says once, at start, whether the words come from a model
    yield


app = FastAPI(title="M16 — Counselor", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5216", "http://127.0.0.1:5216", "http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)
#: A student's request is their work: its model calls use their own Groq key when they
#: saved one (`ai_core.student_keys`).
app.add_middleware(ActingStudentMiddleware)

app.include_router(router)


@app.get("/health", tags=["ops"])
def health() -> dict:
    with Session(db.engine) as session:
        return {
            "status": "ok",
            "module": "M16",
            "counselors": len(counselors.all_counselors()),
            "talks": session.exec(select(func.count()).select_from(Episode)).one(),
            "words_by": "model" if get_llm().available else "template",
        }


@app.get("/v1/deps", tags=["ops"])
def deps() -> list:
    """What M16 degrades without (the platform's shape)."""
    if not config.MODULE_JSON.exists():
        return []
    return DependencyRegistry.from_manifest(config.MODULE_JSON).statuses()
