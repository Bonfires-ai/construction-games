"""Every model request is bounded and counted (``construction_games.usage``): each role's request body and the
interviewer's carry a low reasoning effort, an output limit and the ask for usage; the figures of each response are
added up per role (a response with no usage, or no cost, counts zero); a reply cut off by the limit is a failed
request; and a tally holds figures only. Scripted through ``httpx.MockTransport``; every sentence is invented."""

from __future__ import annotations

import json
import threading
from typing import Any

import httpx
import pytest

from construction_games import roles
from construction_games.agent.harness import Brief, Offer, menu_of
from construction_games.interview.agent import ModelAgent, ModelError
from construction_games.usage import (
    INTERVIEW_TOKENS,
    WRITE_TOKENS,
    CostLimit,
    Tally,
    Used,
    figures,
    send,
)
from tests.agent.test_harness import FOUND

MODEL = "vendor/model-for-tests"
KEY = "sk-or-test-0123456789abcdef"
BOUNDS: dict[str, Any] = {"reasoning": {"effort": "low"}, "usage": {"include": True}}


def reply(
    text: str,
    usage: dict[str, Any] | None = None,
    finish: str = "stop",
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "choices": [
            {
                "message": {"role": "assistant", "content": text},
                "finish_reason": finish,
            }
        ]
    }
    if usage is not None:
        body["usage"] = usage
    return body


class Scripted:
    def __init__(self, *replies: dict[str, Any]) -> None:
        self.replies: list[dict[str, Any]] = list(replies)
        self.bodies: list[dict[str, Any]] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.bodies.append(json.loads(request.content))
        return httpx.Response(200, json=self.replies.pop(0))

    def client(self, tally: Tally | None = None) -> roles.Billed:
        return roles.client(
            KEY, transport=httpx.MockTransport(self.handle), tally=tally
        )


def bounded(body: dict[str, Any], limit: int) -> None:
    assert body["reasoning"] == BOUNDS["reasoning"]
    assert body["usage"] == BOUNDS["usage"]
    assert body["max_tokens"] == limit


def test_the_limits_are_named_constants():
    assert (INTERVIEW_TOKENS, WRITE_TOKENS) == (1200, 3000)


def test_every_roles_request_carries_the_three_fields_with_its_limit():
    note = reply('{"quote": null}')
    model = Scripted(
        reply('{"form": null}'),
        reply('{"categories": []}'),
        note,
        reply("[1]"),
        reply('{"paragraphs": []}'),
    )
    on = model.client()
    _ = roles.ModelFormProposer(MODEL, on).propose("a sentence", None, ["meaning"])
    _ = roles.ModelCategoryProposer(MODEL, on).propose(["a text"], "reason", "topic")
    _ = roles.ModelNoter(MODEL, on).note("topic", "reason", "it", "old", "new words")
    answerer = roles.ModelAnswerer(MODEL, on)
    _ = answerer.choose("what is it", list(menu_of(FOUND)))
    _ = answerer.write(Brief("q", (Offer("r1", "k", "s"),), (), (), "c"))
    limits = [INTERVIEW_TOKENS] * 4 + [WRITE_TOKENS]
    assert len(model.bodies) == 5
    for body, limit in zip(model.bodies, limits, strict=True):
        bounded(body, limit)


def test_the_interviewers_requests_carry_the_three_fields_with_the_limit():
    model = Scripted(
        reply("", {"prompt_tokens": 5, "completion_tokens": 1}),
        reply("1\nWhat does it mean to you?"),
    )
    agent = ModelAgent(MODEL, model.client())
    messages: list[dict[str, Any]] = [{"role": "user", "content": "hello"}]
    _ = agent._complete(messages, tools=True)  # pyright: ignore[reportPrivateUsage]
    _ = agent._complete(messages, tools=False)  # pyright: ignore[reportPrivateUsage]
    with_tools, without = model.bodies
    bounded(with_tools, 1200)
    bounded(without, 1200)
    assert "tools" in with_tools and "tools" not in without


def test_totals_add_up_over_responses_with_and_without_usage_or_cost():
    tally = Tally()
    model = Scripted(
        reply(
            '{"form": null}',
            {"prompt_tokens": 100, "completion_tokens": 20, "cost": 0.01},
        ),
        reply(
            '{"form": null}', {"prompt_tokens": 50, "completion_tokens": 5}
        ),  # no cost
        reply('{"form": null}'),  # no usage at all
        reply('{"form": null}', {"cost": 0.002}),  # no tokens
    )
    on = model.client(tally)
    forms = roles.ModelFormProposer(MODEL, on)
    for n in range(4):
        _ = forms.propose(f"sentence {n}", None, ["meaning"])
    assert tally.total() == Used(4, 150, 25, pytest.approx(0.012))  # pyright: ignore[reportArgumentType]
    assert set(tally.by_role()) == {"forms"}


def test_the_tally_is_kept_per_role():
    tally = Tally()
    model = Scripted(
        reply(
            '{"form": null}', {"prompt_tokens": 1, "completion_tokens": 2, "cost": 0.5}
        ),
        reply(
            '{"quote": null}',
            {"prompt_tokens": 10, "completion_tokens": 20, "cost": 0.25},
        ),
    )
    on = model.client(tally)
    _ = roles.ModelFormProposer(MODEL, on).propose("a sentence", None, ["meaning"])
    _ = roles.ModelNoter(MODEL, on).note("t", "reason", "it", "old", "new")
    by = tally.by_role()
    assert by["forms"] == Used(1, 1, 2, 0.5) and by["notes"] == Used(1, 10, 20, 0.25)


def test_a_reply_cut_off_by_the_limit_is_a_failed_request_and_is_still_counted():
    tally = Tally()
    model = Scripted(
        reply(
            '{"form": null}',
            {"prompt_tokens": 7, "completion_tokens": 1200, "cost": 0.1},
            "length",
        )
    )
    forms = roles.ModelFormProposer(MODEL, model.client(tally))
    with pytest.raises(ModelError):
        _ = forms.propose("a sentence", None, ["meaning"])
    assert tally.total() == Used(1, 7, 1200, 0.1)


def test_a_cut_off_choice_leaves_the_interviewer_with_the_template_question():
    """The interviewer's raise path: ``_choose`` catches the failure and gives no choice, no wording."""
    model = Scripted(reply("1\nA question", None, "length"))
    agent = ModelAgent(MODEL, model.client())
    with pytest.raises(ModelError):
        _ = agent._complete([{"role": "user", "content": "x"}], tools=False)  # pyright: ignore[reportPrivateUsage]


def test_the_cost_limit_is_checked_before_each_request():
    tally = Tally(1.0)
    model = Scripted(
        reply("a", {"cost": 0.6}), reply("b", {"cost": 0.6}), reply("c", {"cost": 0.6})
    )
    on = model.client(tally)
    for _ in range(2):
        _ = send(on, "forms", {"model": MODEL, "messages": []})
    with pytest.raises(CostLimit) as hit:
        _ = send(on, "forms", {"model": MODEL, "messages": []})
    assert len(model.bodies) == 2 and hit.value.spent.requests == 2


def test_a_cost_limit_is_no_exception_a_caller_swallows():
    assert not issubclass(CostLimit, Exception)


def test_a_client_with_no_tally_counts_nothing_and_still_sends():
    model = Scripted(reply("hello", {"prompt_tokens": 3}))
    plain = httpx.Client(
        transport=httpx.MockTransport(model.handle), base_url="https://openrouter.test"
    )
    _ = send(plain, "interviewer", {"model": MODEL, "messages": []})
    assert len(model.bodies) == 1


def test_counting_gathers_one_threads_requests_and_figures_say_no_text(
    caplog: pytest.LogCaptureFixture,
):
    tally = Tally()
    model = Scripted(
        reply(
            "a secret sentence",
            {"prompt_tokens": 3, "completion_tokens": 4, "cost": 0.25},
        ),
        reply("another", {"prompt_tokens": 1}),
    )
    on = model.client(tally)
    elsewhere = threading.Thread(
        target=lambda: send(on, "interviewer", {"model": MODEL, "messages": []})
    )
    with tally.counting() as mine:
        _ = send(on, "interviewer", {"model": MODEL, "messages": []})
        elsewhere.start()
        elsewhere.join()
    assert mine == Used(1, 3, 4, 0.25)  # not the other thread's request
    assert tally.total().requests == 2
    said = figures(tally.total())
    assert said == "2 requests, 4 tokens in, 4 tokens out, $0.2500"
    assert "secret" not in said and KEY not in said and "secret" not in caplog.text


def test_the_key_is_in_no_failure_message():
    model = Scripted(reply("x", None, "length"))
    on = model.client()
    with pytest.raises(ModelError) as failed:
        _ = roles.ModelNoter(MODEL, on).note("t", "reason", "it", "old", "new")
    assert KEY not in str(failed.value)
