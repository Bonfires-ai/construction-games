"""The kernel's defects the interview works around, the proof each workaround is still needed, and pins on the faults
kernel 2.0.2 closed, whose workarounds are gone (see ``docs/findings/07-kernel-ledger.md``)."""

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


def _with_ground(runtime: Any, form: str) -> Any:
    """``runtime`` taught ``form`` with the one-step body ``ground(about={X}, text={Y})``."""
    body: list[str | dict[str, Any]] = [
        {"call": "ground", "args": {"about": "{X}", "text": "{Y}"}}
    ]
    request = TeachRequest([form], body, {}, TEACHER, CHAT)
    draft = teach(runtime.store, runtime.engine, request, registry=runtime.registry)
    assert not draft.problems, draft.problems
    _ = confirm(runtime.store, runtime.engine, draft.draft_id, by=TEACHER)
    return runtime


def _args(runtime: Any, text: str) -> list[dict[str, Any]]:
    """The arguments of the step the kernel pends for ``text`` ([] when it pends none)."""
    return [dict(step["args"]) for step in _plan(runtime, text).tool_steps]


@pytest.mark.needs_fcg
def test_the_kernel_reads_a_root_before_a_final_mark(make_runtime: Any):
    """K3, closed by kernel 2.0.2 (the reader's strip is gone): a taught root reads a sentence that ends in a run of
    final marks as it reads the sentence unmarked, and a trailing slot never takes the mark. A final mark is any
    trailing punctuation but a question mark, so a statement ending in "—", "," or ":(" reads too (on 2.0.1 a mark
    before the right sentinel kept every root from reading)."""
    runtime = _with_ground(make_runtime(CATALOGUE), "{X} is late because of {Y}")
    for mark in ("", ".", "!", "!!", "...", " .", " —", ",", " :("):
        assert _args(runtime, "onboarding is too slow" + mark) == [
            {"about": "onboarding", "text": "too slow"}
        ], mark
        assert _args(runtime, "onboarding is late because of the docs" + mark) == [
            {"about": "onboarding", "text": "docs"}
        ], mark


@pytest.mark.needs_fcg
def test_the_kernel_reads_a_reply_under_any_run_of_final_marks(make_runtime: Any):
    """K3, closed by kernel 2.0.2 (the reader's reply fallback is gone): a bare reply with no final mark, one, or a run
    of them is read by the kernel's base reply rows, with a reply frame."""
    runtime = make_runtime(CATALOGUE)

    def replies(text: str) -> list[str]:
        return [f["name"] for f in _plan(runtime, text).frames if f["kind"] == "reply"]

    for text, word in (
        ("yes", "yes"),
        ("Yes.", "yes"),
        ("no!", "no"),
        ("YES !", "yes"),
        ("yes .", "yes"),
        ("No .", "no"),
        ("yes!!", "yes"),
        ("Yes...", "yes"),
        ("no!.", "no"),
        ("no .!", "no"),
    ):
        assert replies(text) == [word], text


@pytest.mark.needs_fcg
def test_the_retry_mark_never_fills_a_slot(make_runtime: Any):
    """K3b, closed by kernel 2.0.2 for the sentence's final run of marks: a sentence that stops before its trailing
    slot draws no root, its retry with " ?" appended is refused when the mark would only fill the slot, and a written
    final mark never fills it either: the plan is unread, with no step and no root."""
    runtime = _with_ground(make_runtime(CATALOGUE), "{X} is too slow because {Y}")
    for text in (
        "onboarding is too slow because",
        "onboarding is too slow because.",
        "onboarding is too slow because!",
    ):
        plan = _plan(runtime, text)
        assert (plan.status, list(plan.tool_steps), plan.reading.get("root")) == (
            "unread",
            [],
            None,
        ), text


@pytest.mark.needs_fcg
def test_mark_only_effect_still_needed(make_runtime: Any):
    """K3b's residual: kernel 2.0.2 keeps the sentence's final marks out of every slot, but a slot away from them can
    still hold marks alone, and the kernel pends the step. The reader refuses such an effect (``reader._marks_only``)."""
    runtime = _with_ground(make_runtime(CATALOGUE), "{X} is too slow because {Y}")
    found = [
        _args(runtime, "— is too slow"),
        _args(runtime, "onboarding is too slow because ( )"),
    ]
    assert found == [
        [{"about": "—", "text": "too slow"}],
        [{"about": "onboarding", "text": "( )"}],
    ], (
        "the kernel no longer fills a slot with marks alone: delete the refusal of an effect of marks alone (K3b)"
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


def test_no_final_mark_shim_is_left():
    # K3 has no shim since kernel 2.0.2: the reader plans a sentence as written and reads a bare reply from the kernel
    from construction_games.analysis import category_grammar
    from construction_games.interview import reader

    for gone in (
        "strip_final_mark",
        "_strip_final_mark",
        "_reply_final_marks",
        "_FINAL_MARKS",
        "_REPLY_MARKS",
    ):
        assert not hasattr(reader, gone), gone
    assert not hasattr(category_grammar, "as_planned")
