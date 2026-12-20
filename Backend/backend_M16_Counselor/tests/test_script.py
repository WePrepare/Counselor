"""The rules every spoken line is held to (script.py)."""

from __future__ import annotations

from backend_M16_Counselor import counselors, plan, script
from backend_M16_Counselor.llm import LLMResult, NullLLM

from .conftest import NOW
from .test_casefile_plan import build


class FakeLLM:
    def __init__(self, data: dict | None) -> None:
        self.data = data

    @property
    def available(self) -> bool:
        return True

    def structured(self, *, job, system, user, schema):  # noqa: ANN001, ANN201
        return LLMResult(
            ok=self.data is not None, data=self.data, reason=None if self.data else "down"
        )


def parts():  # noqa: ANN201
    case = build()
    steps = plan.actions(case)
    return case, steps, plan.ask(case, NOW), counselors.get("counsel_kabir")


def test_the_template_has_every_chapter_and_every_line_cites_what_exists():
    case, steps, ask, kabir = parts()
    talk = script.template_script(case, kabir, steps, ask)
    assert [c["key"] for c in talk["chapters"]] == list(script.KEYS)
    known = {f.id for f in case.facts} | {s["id"] for s in steps} | {"ask"}
    for chapter in talk["chapters"]:
        assert chapter["lines"], chapter["key"]
        for line in chapter["lines"]:
            assert line["cites"] and set(line["cites"]) <= known
    assert "Riya" in talk["chapters"][0]["lines"][0]["text"]  # Kabir's own greeting


def test_a_line_with_an_invented_number_praise_or_no_citation_is_cut():
    case, steps, ask, kabir = parts()
    gap = case.fact("gap").id
    raw = {
        "chapters": [
            {
                "key": "hello",
                "lines": [{"text": "Riya, you did 5 interviews this week!", "cites": ["F1"]}],
            },
            {"key": "well", "lines": [{"text": "Great job on everything.", "cites": ["F1"]}]},
            {
                "key": "didnt",
                "lines": [
                    {
                        "text": "Hashing is the one. You said you weren't sure about the assumptions.",
                        "cites": [gap],
                    },
                    {"text": "And your aptitude is weak too.", "cites": []},
                    {"text": "Load factor matters.", "cites": ["F99"]},
                ],
            },
            {
                "key": "ask",
                "lines": [{"text": "Will you do 2 more interviews by Sunday?", "cites": ["ask"]}],
            },
        ]
    }
    template = script.template_script(case, kabir, steps, ask)
    talk, kept, dropped = script.held_to(raw, case, steps, ask, template)
    assert (kept, dropped) == (2, 4)
    by_key = {c["key"]: c for c in talk["chapters"]}
    assert [line["text"] for line in by_key["didnt"]["lines"]] == [
        "Hashing is the one. You said you weren't sure about the assumptions."
    ]
    # Chapters whose lines were all cut are the template's.
    assert (
        by_key["hello"]["lines"]
        == next(c for c in template["chapters"] if c["key"] == "hello")["lines"]
    )
    assert by_key["ask"]["lines"][0]["text"] == "Will you do 2 more interviews by Sunday?"


def test_a_line_may_say_you_said_only_on_a_fact_that_holds_their_words():
    case, steps, ask, kabir = parts()
    gap, fix = case.fact("gap"), case.fact("fix")
    assert "They said:" in gap.text and "said" not in fix.text
    raw = {
        "chapters": [
            {
                "key": "didnt",
                "lines": [
                    # J4: their words attributed on a fact that holds none.
                    {"text": "You said the gap was hashing.", "cites": [fix.id]},
                    {"text": "You told me the gap was hashing.", "cites": [fix.id]},
                    {"text": "Hashing is the one, in your own words.", "cites": [fix.id]},
                    # The same wording on the fact that quotes them is fine.
                    {"text": "You said you weren't sure about the assumptions.", "cites": [gap.id]},
                    # No attribution: the fact stands on its own.
                    {"text": "Hashing is the one to work on.", "cites": [fix.id]},
                ],
            }
        ]
    }
    template = script.template_script(case, kabir, steps, ask)
    talk, kept, dropped = script.held_to(raw, case, steps, ask, template)
    assert (kept, dropped) == (2, 3)
    didnt = next(c for c in talk["chapters"] if c["key"] == "didnt")
    assert [line["text"] for line in didnt["lines"]] == [
        "You said you weren't sure about the assumptions.",
        "Hashing is the one to work on.",
    ]


def test_a_line_may_say_you_said_on_the_promise_they_made():
    case, steps, ask, _ = parts()
    sources = {f.id: f.text for f in case.facts}
    promise = next((f for f in case.facts if f.kind == "promise"), None)
    if promise:  # present only when the case has a previous talk
        assert not script.misattributes("Last time you said you'd practise.", [promise.id], sources)
    name = case.fact("name").id
    assert script.misattributes("Last time you said you'd practise.", [name], sources)


def test_an_ask_line_that_does_not_ask_is_replaced_by_the_one_that_does():
    case, steps, ask, kabir = parts()
    raw = {
        "chapters": [
            {"key": "ask", "lines": [{"text": "Practise when you can.", "cites": ["ask"]}]}
        ]
    }
    talk, _, _ = script.held_to(
        raw, case, steps, ask, script.template_script(case, kabir, steps, ask)
    )
    ask_line = next(c for c in talk["chapters"] if c["key"] == "ask")["lines"][0]["text"]
    assert ask_line.endswith("?") and "2 more interviews" in ask_line


def test_without_a_model_the_talk_is_the_template_and_says_why():
    case, steps, ask, kabir = parts()
    talk, source, reason = script.write(NullLLM("no key"), case, kabir, steps, ask)
    assert source == "template" and reason == "no language model is configured"
    assert len(talk["chapters"]) == len(script.KEYS)


def test_a_model_that_breaks_every_rule_falls_back_whole():
    case, steps, ask, kabir = parts()
    bad = {"chapters": [{"key": "hello", "lines": [{"text": "Amazing!", "cites": ["F1"]}]}]}
    _, source, reason = script.write(FakeLLM(bad), case, kabir, steps, ask)
    assert source == "template" and "broke a rule" in reason


def test_a_good_model_talk_is_kept_in_the_canonical_order():
    case, steps, ask, kabir = parts()
    best, gap = case.fact("best").id, case.fact("gap").id
    good = {
        "chapters": [
            {"key": "bye", "lines": [{"text": "Go get it done, Riya.", "cites": ["F1"]}]},
            {
                "key": "hello",
                "lines": [
                    {"text": "Riya, that sorting answer was the real thing.", "cites": [best]}
                ],
            },
            {"key": "didnt", "lines": [{"text": "Hashing is the one to fix.", "cites": [gap]}]},
            {
                "key": "ask",
                "lines": [{"text": "So, 2 more interviews by Sunday?", "cites": ["ask"]}],
            },
        ]
    }
    talk, source, _ = script.write(FakeLLM(good), case, kabir, steps, ask)
    assert source == "model"
    assert [c["key"] for c in talk["chapters"]] == list(script.KEYS)
    assert (
        talk["chapters"][0]["lines"][0]["text"] == "Riya, that sorting answer was the real thing."
    )
    quote = case.fact("best").data["quote"]
    assert quote
    assert any(
        quote in line["text"] and best in line["cites"]
        for line in talk["chapters"][0]["lines"]
    )


def test_a_promise_about_how_it_will_turn_out_is_cut():
    case, steps, ask, kabir = parts()
    gap = case.fact("gap").id
    raw = {
        "chapters": [
            {
                "key": "bye",
                "lines": [
                    {"text": "Keep going and you'll be ready for Amazon.", "cites": ["F1"]},
                    {"text": "Hashing first, then the rest.", "cites": [gap]},
                ],
            }
        ]
    }
    talk, kept, dropped = script.held_to(
        raw, case, steps, ask, script.template_script(case, kabir, steps, ask)
    )
    assert (kept, dropped) == (1, 1)


def test_typography_a_voice_reads_badly_is_said_plainly():
    case, steps, ask, kabir = parts()
    gap = case.fact("gap").id
    raw = {
        "chapters": [
            {
                "key": "didnt",
                "lines": [
                    {"text": "Your walk‑through on hashing — that’s the one.", "cites": [gap]},
                ],
            }
        ]
    }
    talk, _, _ = script.held_to(
        raw, case, steps, ask, script.template_script(case, kabir, steps, ask)
    )
    line = next(c for c in talk["chapters"] if c["key"] == "didnt")["lines"][0]["text"]
    assert line == "Your walk-through on hashing, that's the one."


def test_a_went_well_line_cannot_say_a_topic_held_you_back():
    """Row 20: "You said OpenCV and Image Processing, NLP Fundamentals held you back" under "What went well",
    about topics the notes marked as held up."""
    case, steps, ask, kabir = parts()
    held = case.fact("held")
    raw = {
        "chapters": [
            {
                "key": "well",
                "lines": [
                    {"text": "Hashing and Graphs held you back.", "cites": [held.id]},
                    {"text": "Your weak spot was graphs.", "cites": [held.id]},
                    {"text": "What held up: hashing, in the end.", "cites": [held.id]},
                ],
            },
            {
                # The same words are honest under "What didn't".
                "key": "didnt",
                "lines": [{"text": "Hashing held you back a little.", "cites": [held.id]}],
            },
        ]
    }
    template = script.template_script(case, kabir, steps, ask)
    talk, kept, dropped = script.held_to(raw, case, steps, ask, template)
    assert (kept, dropped) == (2, 2)
    by_key = {c["key"]: c for c in talk["chapters"]}
    assert [line["text"] for line in by_key["well"]["lines"]] == ["What held up: hashing, in the end."]
    assert [line["text"] for line in by_key["didnt"]["lines"]] == ["Hashing held you back a little."]


def test_only_the_well_chapter_is_held_to_its_heading():
    assert script.contradicts_chapter("well", "That one held you back.")
    assert not script.contradicts_chapter("well", "Your answer on hashing held up when they pushed.")
    assert not script.contradicts_chapter("didnt", "That one held you back.")
