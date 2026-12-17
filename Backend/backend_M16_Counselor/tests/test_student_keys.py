"""A student's calls use their own Groq key, and one client never mixes two students."""

from __future__ import annotations

import io
import json
import urllib.error

import pytest
from ai_core import student_keys

from backend_M16_Counselor import llm as llm_module
from backend_M16_Counselor.llm import JOBS, OpenAICompatLLM

JOB = next(name for name, spec in JOBS.items() if spec.tier == "generation")
SAVED = {"asha": "gsk_asha", "ben": "gsk_ben"}


class _Answer(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


@pytest.fixture
def sent(monkeypatch):
    keys: list[str] = []

    def urlopen(request, timeout):
        keys.append(request.get_header("Authorization").removeprefix("Bearer "))
        return _Answer(json.dumps({"choices": [{"message": {"content": "{}"}}]}).encode())

    monkeypatch.setenv("GROQ_API_KEYS", "gsk_platform")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("STUDENT_KEYS", raising=False)
    monkeypatch.setattr(llm_module.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(student_keys, "_fetch", lambda who: student_keys.Lookup(key=SAVED.get(who)))
    student_keys.forget()
    yield keys
    student_keys.forget()


def _ask(client: OpenAICompatLLM):
    return client.structured(job=JOB, system="s", user="u", schema={"type": "object"})


def test_each_student_on_their_own_key(sent):
    client = OpenAICompatLLM()
    for who in ("asha", "ben", "asha"):
        with student_keys.acting_for(who):
            _ask(client)
    _ask(client)
    assert sent == ["gsk_asha", "gsk_ben", "gsk_asha", "gsk_platform"]


def test_required_and_no_key_sends_nothing(sent, monkeypatch):
    monkeypatch.setenv("STUDENT_KEYS", "required")
    with student_keys.acting_for("nobody"):
        result = _ask(OpenAICompatLLM())
    assert sent == [] and not result.ok and "Settings" in result.reason


def test_a_used_up_day_is_not_asked_twice(sent, monkeypatch):
    tries: list[int] = []

    def refuse(request, timeout):
        tries.append(1)
        detail = b"Rate limit reached on requests per day (RPD): Limit 100"
        raise urllib.error.HTTPError(request.full_url, 429, "x", {}, io.BytesIO(detail))

    monkeypatch.setattr(llm_module.urllib.request, "urlopen", refuse)
    monkeypatch.setattr(student_keys, "_post_note", lambda who, kind: None)
    with student_keys.acting_for("asha"):
        assert not _ask(OpenAICompatLLM()).ok
    assert len(tries) == 1
