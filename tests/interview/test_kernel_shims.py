"""The kernel's defects the interview works around, and the proof each workaround is still needed (see
``docs/findings/07-kernel-ledger.md``)."""

from __future__ import annotations

import asyncio
import re
from typing import Any

import pytest
from memory_kernel.runtime.executor import Turn
from memory_kernel.runtime.teach import TeachRequest, confirm, teach

from construction_games.interview.kernel_shims import SHIMS
from tests.interview.conftest import CATALOGUE, CHAT, TEACHER
from tests.probe.conftest import REPO_ROOT

LEDGER = REPO_ROOT / "docs" / "findings" / "07-kernel-ledger.md"


def _plan(runtime: Any, text: str) -> Any:
    turn = Turn(text, "person", None, ("person",), "interview", None)
    return asyncio.run(runtime.plan(turn, window=0))


def _with_because(runtime: Any) -> Any:
    body: list[str | dict[str, Any]] = [
        {"call": "hold", "args": {"about": "{X}", "text": "too slow"}},
        {"call": "ground", "args": {"about": "{X}", "text": "{Y}"}},
    ]
    request = TeachRequest(["{X} is too slow because of {Y}"], body, {}, TEACHER, CHAT)
    draft = teach(runtime.store, runtime.engine, request, registry=runtime.registry)
    assert not draft.problems, draft.problems
    _ = confirm(runtime.store, runtime.engine, draft.draft_id, by=TEACHER)
    return runtime


@pytest.mark.needs_fcg
def test_final_mark_strip_still_needed(make_runtime: Any):
    runtime = make_runtime(CATALOGUE)
    # the control: the same sentence without its mark reads
    assert _plan(runtime, "onboarding is too slow").status == "needs_tools"
    assert _plan(runtime, "onboarding is too slow.").status == "unread", (
        "the kernel now reads a taught root before a final mark: delete the strip (K3)"
    )


@pytest.mark.needs_fcg
def test_reply_final_marks_still_needed(make_runtime: Any):
    runtime = make_runtime(CATALOGUE)

    def replies(text: str) -> list[str]:
        return [f["name"] for f in _plan(runtime, text).frames if f["kind"] == "reply"]

    # the control: no final mark or one is a base reply row, so the fallback never needs to cover it
    for text, word in (
        ("yes", "yes"),
        ("Yes.", "yes"),
        ("no!", "no"),
        ("YES !", "yes"),
        ("yes .", "yes"),
        ("No .", "no"),
    ):
        assert replies(text) == [word], text
    # a run of two or more final marks is not
    for text in ("yes!!", "Yes...", "no!.", "no .!"):
        assert replies(text) == [], (
            f"the kernel now reads {text!r} as a reply: delete the reader's reply fallback (K3)"
        )


@pytest.mark.needs_fcg
def test_mark_only_effect_still_needed(make_runtime: Any):
    runtime = make_runtime(CATALOGUE)
    body: list[str | dict[str, Any]] = [
        {"call": "ground", "args": {"about": "{X}", "text": "{Y}"}}
    ]
    request = TeachRequest(["{X} is too slow because {Y}"], body, {}, TEACHER, CHAT)
    draft = teach(runtime.store, runtime.engine, request, registry=runtime.registry)
    assert not draft.problems, draft.problems
    _ = confirm(runtime.store, runtime.engine, draft.draft_id, by=TEACHER)
    plan = _plan(runtime, "onboarding is too slow because")
    assert [step["args"] for step in plan.tool_steps] == [
        {"about": "onboarding", "text": "?"}
    ], (
        "the kernel's ' ?' retry no longer lands in a slot: delete the refusal of an effect of marks alone (K3b)"
    )


@pytest.mark.needs_fcg
def test_engine_holder_still_needed(make_runtime: Any):
    first = _with_because(make_runtime(CATALOGUE))
    make_runtime(CATALOGUE)  # a second runtime on the same engine loads its own grammar
    plan = _plan(first, "onboarding is too slow because of the docs")
    assert plan.status == "unread", (
        "a started runtime now notices that its engine holds another grammar (it reloads or raises): delete the "
        "engine holder (K5)"
    )


def test_every_shim_names_a_ledger_row():
    rows = set(
        re.findall(
            r"^\| (K\d+[a-z]?) \|", LEDGER.read_text(encoding="utf-8"), re.MULTILINE
        )
    )
    assert set(SHIMS.values()) <= rows


def test_no_term_filler_shim_is_left():
    # K1 has no shim: the demo cites terms by lookup (``seed.build.terms_in``) and builds no term fillers
    assert SHIMS == {
        "strip_final_mark": "K3",
        "reply_final_marks": "K3",
        "mark_only_effect": "K3b",
        "engine_holder": "K5",
    }
    from construction_games.interview import kernel_shims

    for gone in (
        "decide_term_filler",
        "sentence_run",
        "token_run",
        "register_extras",
        "unmark_term_filler",
    ):
        assert not hasattr(kernel_shims, gone), gone
