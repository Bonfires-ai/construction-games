"""The model roles of a study (``construction_games.roles``), each scripted through ``httpx.MockTransport``: no test
makes a network call. Each role's reply is read from three shapes (clean JSON, JSON in a fenced block, prose around
JSON); an unusable one raises, and its caller falls back as it does on any raise. The key never reaches a log line or
an exception. Every sentence is invented."""

from __future__ import annotations

import json
import logging
import re
import traceback
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from construction_games import roles
from construction_games.agent.answer import AccountFailed, answer
from construction_games.agent.harness import (
    Brief,
    Claim,
    Draft,
    Numbered,
    Offer,
    Quotation,
    menu_of,
    render,
)
from construction_games.interview.agent import ModelError
from construction_games.roles import (
    CHOOSE_PROMPT,
    ModelAnswerer,
    ModelCategoryProposer,
    ModelFormProposer,
    ModelNoter,
    reply_json,
)
from construction_games.seed.model import Form, Step
from tests.agent.test_harness import FOUND, GROUND, grammar

MODEL = "vendor/model-for-tests"
KEY = "sk-or-test-0123456789abcdef"


def says(text: str) -> dict[str, Any]:
    return {
        "choices": [
            {"message": {"role": "assistant", "content": text}, "finish_reason": "stop"}
        ]
    }


class Scripted:
    """A scripted OpenRouter: each request gets the next reply (a body, an ``httpx.Response`` or an exception); every
    request's body and headers are kept."""

    def __init__(self, *replies: Any) -> None:
        self.replies: list[Any] = list(replies)
        self.bodies: list[dict[str, Any]] = []
        self.headers: list[httpx.Headers] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/chat/completions")
        self.bodies.append(json.loads(request.content))
        self.headers.append(request.headers)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, httpx.Response):
            return reply
        return httpx.Response(200, json=reply)

    def client(self) -> httpx.Client:
        return roles.client(KEY, transport=httpx.MockTransport(self.handle))


def shapes(payload: object) -> list[str]:
    """The three shapes a model writes JSON in."""
    text = json.dumps(payload)
    return [
        text,
        f"Here it is:\n```json\n{text}\n```\n",
        f"Sure. {text} I hope that helps.",
    ]


@pytest.mark.parametrize("given", shapes({"a": [1, "two"]}))
def test_a_reply_is_read_as_json_from_three_shapes(given: str):
    assert reply_json(given) == {"a": [1, "two"]}


@pytest.mark.parametrize("given", ["", "   ", "no json here", "{not: json}", None, 3])
def test_a_reply_with_no_json_is_unusable(given: object):
    with pytest.raises(ModelError):
        _ = reply_json(given)


# -- the answerer ------------------------------------------------------------------------------------------------------

BRIEF = Brief(
    "where does the group split on decentralization",
    (Offer("r1", "divides", "On decentralization, the group splits."),),
    (Claim("Shared control", "Control is held by many."),),
    (
        Numbered(
            0, Quotation("w-one", "Chapter 1", "Many hands hold it.", "Shared control")
        ),
    ),
    "Every number counts what people said.",
)
WRITTEN = {
    "paragraphs": [
        {"text": "The group pulls two ways.", "references": ["r1"], "quotations": [0]}
    ]
}


@pytest.mark.parametrize("reply", shapes(WRITTEN))
def test_the_answerer_turns_a_brief_into_drafts(reply: str):
    model = Scripted(says(reply))
    drafts = ModelAnswerer(MODEL, model.client()).write(BRIEF)
    assert drafts == [Draft("The group pulls two ways.", ("r1",), (0,))]
    [body] = model.bodies
    assert body["model"] == MODEL
    system, user = body["messages"]
    assert system["role"] == "system" and "Reply with JSON only" in system["content"]
    sent = json.loads(user["content"])
    assert sent["question"] == BRIEF.question
    assert sent["records"] == [{"reference": "r1", "kind": "divides", "sentence": "On decentralization, the group splits."}]  # fmt: skip
    assert sent["claims"] == [{"label": "Shared control", "claim": "Control is held by many."}]  # fmt: skip
    assert sent["quotations"][0]["text"] == "Many hands hold it."
    SIZES.append(("write", len(system["content"]) + len(user["content"])))


@pytest.mark.parametrize("reply", shapes([2, 1]))
def test_the_choice_reads_a_list_of_numbers_in_the_three_shapes(reply: str):
    model = Scripted(says(reply))
    menu = list(menu_of(FOUND))
    chosen = ModelAnswerer(MODEL, model.client()).choose("what does it all mean", menu)
    assert chosen == [2, 1]
    [body] = model.bodies
    system, user = body["messages"]
    assert system["content"] == CHOOSE_PROMPT
    sent = json.loads(user["content"])
    assert (
        set(sent) == {"question", "menu"}
        and sent["question"] == "what does it all mean"
    )
    assert all(
        set(e) == {"number", "description", "topic", "records"} for e in sent["menu"]
    )
    assert [e["number"] for e in sent["menu"]] == [e.number for e in menu]
    # nothing but the question and the menu: no finding id, record sentence or person id
    assert not any(f.id in user["content"] for f in FOUND)
    assert not any(render(f) in user["content"] for f in FOUND)
    assert not re.search(r"\bp-[0-9a-f]|\bs-[0-9a-f]", user["content"])
    SIZES.append(("choice", len(system["content"]) + len(user["content"])))


@pytest.mark.parametrize("reply", ["no idea", json.dumps({"x": 1}), json.dumps(["a"])])
def test_an_unusable_choice_reply_raises_or_names_nothing(reply: str):
    model = Scripted(says(reply))
    try:
        got = ModelAnswerer(MODEL, model.client()).choose("q", list(menu_of(FOUND)))
    except ModelError:
        return
    assert got == []


#: the sizes (characters of system plus user message) of the two requests, as the tests built them
SIZES: list[tuple[str, int]] = []


@pytest.mark.parametrize(
    "reply",
    [
        "I would rather not.",
        json.dumps({"paragraphs": "none"}),
        json.dumps({"account": []}),
    ],
)
def test_an_unusable_answer_is_no_account_and_shows_no_records(reply: str):
    model = Scripted(says(reply))
    answerer = ModelAnswerer(MODEL, model.client())
    with pytest.raises(ModelError):
        _ = answerer.write(BRIEF)
    again = ModelAnswerer(MODEL, Scripted(says(reply)).client())
    question = "where does the group split on ethereum"
    with pytest.raises(AccountFailed):
        _ = answer(question, FOUND, grammar(), again, GROUND)


def test_a_malformed_paragraph_is_left_out_and_the_rest_kept(
    caplog: pytest.LogCaptureFixture,
):
    """One paragraph the answerer got wrong costs that paragraph, not the account: a text that is no string, or
    references that are no list of strings, leave the paragraph out (counted in the log, no text); missing references
    are none (``check`` then drops the paragraph with its fixed reason); a quotation number that is no number is left
    out and the paragraph stays."""
    written = {
        "paragraphs": [
            {"text": 3, "references": ["r1"]},
            {"text": "kept", "references": ["r1"], "quotations": ["0", 0]},
            {"text": "x", "references": "r1"},
            {"text": "no references"},
            "not a paragraph",
        ]
    }
    model = Scripted(says(json.dumps(written)))
    with caplog.at_level(logging.WARNING):
        drafts = ModelAnswerer(MODEL, model.client()).write(BRIEF)
    assert drafts == [Draft("kept", ("r1",), (0,)), Draft("no references", ())]
    assert "3 malformed paragraph(s) left out" in caplog.text
    assert "kept" not in caplog.text


# -- the batch's two proposers -----------------------------------------------------------------------------------------

FORM = {
    "form": {
        "text": "{X} drags on because of {Y}",
        "steps": [{"tool": "ground", "args": {"about": "{X}", "text": "{Y}"}}],
        "answers": None,
    }
}


@pytest.mark.parametrize("reply", shapes(FORM))
def test_the_form_proposer_gives_a_form(reply: str):
    model = Scripted(says(reply))
    proposer = ModelFormProposer(MODEL, model.client())
    found = proposer.propose(
        "onboarding drags on because of the handoffs.",
        "reason",
        ("reason", "objection"),
        ("reason", "onboarding", "the handoffs"),
    )
    assert found == Form(
        "{X} drags on because of {Y}",
        (Step("ground", {"about": "{X}", "text": "{Y}"}),),
    )
    sent = json.loads(model.bodies[0]["messages"][1]["content"])
    assert sent == {
        "sentence": "onboarding drags on because of the handoffs.",
        "asked": "reason",
        "open": ["reason", "objection"],
        "example": {"state": "reason", "about": "onboarding", "words": "the handoffs"},
    }


def test_the_form_proposer_may_propose_nothing():
    model = Scripted(says(json.dumps({"form": None})))
    assert ModelFormProposer(MODEL, model.client()).propose("x.", None, ()) is None


@pytest.mark.parametrize(
    "reply",
    [
        "a form: {X} drags on",
        json.dumps({"form": {"text": "{X} drags on", "steps": "hold"}}),
        json.dumps(
            {
                "form": {
                    "text": "{X} drags on",
                    "steps": [{"tool": "hold", "args": {"about": 1}}],
                }
            }
        ),  # fmt: skip
        json.dumps({"forms": []}),
    ],
)
def test_an_unusable_form_reply_raises_so_the_batch_counts_it(reply: str):
    model = Scripted(says(reply))
    with pytest.raises(ModelError):
        _ = ModelFormProposer(MODEL, model.client()).propose("x.", None, ())


GROUPED = {
    "categories": [{"label": "Slow steps", "texts": ["takes forever", "is too slow"]}]
}


@pytest.mark.parametrize("reply", shapes(GROUPED))
def test_the_category_proposer_gives_labels_and_phrasings(reply: str):
    model = Scripted(says(reply))
    found = ModelCategoryProposer(MODEL, model.client()).propose(
        ("takes forever", "is too slow", "the fee"), "position", "decentralization"
    )
    assert found == [("Slow steps", ["takes forever", "is too slow"])]
    sent = json.loads(model.bodies[0]["messages"][1]["content"])
    assert sent == {
        "topic": "decentralization",
        "state": "position",
        "texts": ["takes forever", "is too slow", "the fee"],
    }


@pytest.mark.parametrize(
    "reply",
    [
        "slow ones",
        json.dumps({"categories": [{"label": "Slow", "texts": "takes forever"}]}),
        json.dumps({"categories": [{"name": "Slow", "texts": []}]}),
    ],
)
def test_an_unusable_category_reply_raises_so_the_batch_counts_it(reply: str):
    model = Scripted(says(reply))
    with pytest.raises(ModelError):
        _ = ModelCategoryProposer(MODEL, model.client()).propose(
            ("a", "b"), "position", "ethereum"
        )


# -- the analyst's note of a correction --------------------------------------------------------------------------------

NOTE = {"quote": "fine for us", "to": None}


@pytest.mark.parametrize("reply", shapes(NOTE))
def test_the_noter_gives_the_words_of_the_correction(reply: str):
    model = Scripted(says(reply))
    found = ModelNoter(MODEL, model.client()).note(
        "decentralization",
        "position",
        "decentralization",
        "too slow",
        "It is fine for us.",
    )
    assert found == ("fine for us", None)
    sent = json.loads(model.bodies[0]["messages"][1]["content"])
    assert sent == {
        "topic": "decentralization",
        "state": "position",
        "about": "decentralization",
        "replaced": "too slow",
        "correction": "It is fine for us.",
    }


def test_the_noter_may_note_nothing():
    model = Scripted(says(json.dumps({"quote": None})))
    assert (
        ModelNoter(MODEL, model.client()).note("t", "position", "t", "a", "b") is None
    )


@pytest.mark.parametrize(
    "reply", ["fine for us", json.dumps({"quote": 3}), json.dumps(["fine"])]
)
def test_an_unusable_note_raises(reply: str):
    model = Scripted(says(reply))
    with pytest.raises(ModelError):
        _ = ModelNoter(MODEL, model.client()).note("t", "position", "t", "a", "b")


# -- the key -----------------------------------------------------------------------------------------------------------

CALLS: list[Callable[[httpx.Client], object]] = [
    lambda c: ModelAnswerer(MODEL, c).write(BRIEF),
    lambda c: ModelFormProposer(MODEL, c).propose("x.", None, ()),
    lambda c: ModelCategoryProposer(MODEL, c).propose(
        ("a", "b"), "position", "ethereum"
    ),
    lambda c: ModelNoter(MODEL, c).note("t", "position", "t", "a", "b"),
]


@pytest.mark.parametrize("call", CALLS)
@pytest.mark.parametrize(
    "reply",
    [
        httpx.Response(401, json={"error": {"message": f"bad key {KEY}"}}),
        httpx.ConnectError("the network is down"),
        says(f"no json, and the key {KEY}"),
    ],
)
def test_the_key_is_sent_as_the_header_and_is_never_in_a_log_line_or_an_exception(
    call: Callable[[httpx.Client], object],
    reply: object,
    caplog: pytest.LogCaptureFixture,
):
    model = Scripted(reply)
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(Exception) as raised:
            _ = call(model.client())
    assert model.headers[0]["authorization"] == f"Bearer {KEY}"
    assert KEY not in caplog.text
    assert KEY not in "".join(traceback.format_exception(raised.value))
    assert KEY not in repr(raised.value)
