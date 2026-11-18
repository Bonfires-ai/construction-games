"""The kernel's defects the interview works around, and the proof each workaround is still needed (see
``docs/findings/07-kernel-ledger.md``)."""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any

import pytest
from memory_kernel.runtime.constructions import compile_spec
from memory_kernel.runtime.executor import Turn
from memory_kernel.runtime.normalise import normalise
from memory_kernel.runtime.store import compiled
from memory_kernel.runtime.teach import TeachRequest, confirm, teach

from construction_games.interview.kernel_shims import SHIMS, unmark_term_filler
from tests.interview.conftest import CATALOGUE, CHAT, TEACHER, term_filler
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
def test_term_filler_applies_with_shim(make_runtime, interview_engine):
    make_runtime(CATALOGUE)  # teaches "{X} is too slow" -> hold
    cxn = unmark_term_filler(compile_spec(term_filler("stigmergy")).cxn, "stigmergy")
    interview_engine.add(cxn)
    reading = interview_engine.comprehend(normalise("stigmergy is too slow").text)
    assert "concept.stigmergy" in reading.applied and reading.complete


def test_filler_shim_still_needed():
    patterns = {
        json.dumps(c.conditional_pole, ensure_ascii=False)
        for c in compiled(term_filler("stigmergy"))
    }
    assert not any('\\"stigmergy\\"' in p for p in patterns), (
        "kernel now compiles the unmarked word: delete the shim"
    )


@pytest.mark.needs_fcg
def test_final_mark_strip_still_needed(make_runtime: Any):
    runtime = make_runtime(CATALOGUE)
    # the control: the same sentence without its mark reads
    assert _plan(runtime, "onboarding is too slow").status == "needs_tools"
    assert _plan(runtime, "onboarding is too slow.").status == "unread", (
        "the kernel now reads a taught root before a final mark: delete the strip (K3)"
    )


@pytest.mark.needs_fcg
def test_later_step_arguments_still_needed(make_runtime: Any):
    plan = _plan(
        _with_because(make_runtime(CATALOGUE)),
        "onboarding is too slow because of the docs",
    )
    tools = [p[0] for p in plan.program if p[0] in ("hold", "ground")]
    assert tools == ["hold", "ground"]
    assert len(plan.tool_steps) == 1, (
        "the plan now lists every tool step: read the later steps' arguments from it (K4)"
    )


@pytest.mark.needs_fcg
def test_reading_with_still_needed(make_runtime: Any):
    first = _with_because(make_runtime(CATALOGUE))
    make_runtime(CATALOGUE)  # a second runtime on the same engine loads its own grammar
    plan = _plan(first, "onboarding is too slow because of the docs")
    assert plan.status == "unread", (
        "a started runtime now re-asserts its grammar: delete reading_with (K5)"
    )


def test_every_shim_names_a_ledger_row():
    rows = set(
        re.findall(r"^\| (K\d+) \|", LEDGER.read_text(encoding="utf-8"), re.MULTILINE)
    )
    assert set(SHIMS.values()) <= rows
