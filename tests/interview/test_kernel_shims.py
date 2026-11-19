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
from memory_kernel.runtime.normalise import Normalised, TokenSpans, normalise
from memory_kernel.runtime.store import ConstructionStore, compiled
from memory_kernel.runtime.teach import TeachRequest, confirm, teach

from construction_games.interview.kernel_shims import (
    SHIMS,
    decide_term_filler,
    filler_pattern,
    reading_with,
    register_extras,
    sentence_run,
    token_run,
    unmark_term_filler,
)
from tests.interview.conftest import CATALOGUE, CHAT, TEACHER, term_filler
from tests.probe.conftest import REPO_ROOT, MemoryWriter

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


#: term -> (how its filler is built, the token run the term occupies in "<term> is too slow"), on en_core_web_sm
TERM_RUNS: dict[str, tuple[str, str]] = {
    "stigmergy": ("extra", "stigmergy"),  # compiled "⟪stigmergy⟫": shimmed
    "ethereum": ("row", "ethereum"),
    "co-create": ("row", "⟪co⟫ ⟪-⟫ ⟪create⟫"),  # compiled as it occurs: no shim
    "cross-pollinate": ("extra", "cross - pollinate"),  # compiled "cross - ⟪pollinate⟫"
    "re-use": ("extra", "⟪re⟫ - use"),  # compiled "⟪re⟫ ⟪-⟫ use"
}


@pytest.mark.parametrize("term", sorted(TERM_RUNS))
def test_a_terms_pattern_is_its_run_in_a_sentence(term: str):
    kind, run = TERM_RUNS[term]
    assert sentence_run(term) == run
    spec = term_filler(term)
    decided = decide_term_filler(spec)
    assert (decided.kind, decided.pattern) == (
        kind,
        json.dumps(run, ensure_ascii=False),
    )
    if kind == "row":
        assert filler_pattern(compile_spec(spec).cxn) == decided.pattern
        assert decided.cxn is None
    else:
        assert (
            decided.cxn is not None and filler_pattern(decided.cxn) == decided.pattern
        )
    # the store's cached compilation is never the one the shim rewrites
    assert {filler_pattern(c) for c in compiled(spec)} == {
        filler_pattern(compile_spec(spec).cxn)
    }


def _normalised(original: str, written: list[tuple[str, int, int]]) -> Normalised:
    """A hand-made normalisation of ``original``: each token's written form and its original ``[start, end)``."""
    pieces, tokens, at = ["⟦"], [], 1
    for text, start, end in written:
        at += 1
        pieces.append(text)
        tokens.append((at, at + len(text), start, end))
        at += len(text)
    joined = " ".join([*pieces, "⟧"])
    return Normalised(joined, TokenSpans(original, joined, tuple(tokens)))


def test_the_token_run_is_read_from_the_offsets_not_the_tail():
    # an invented tail the normaliser would never write: only the tokens over [0, 9) count
    found = _normalised(
        "co-create ##",
        [
            ("⟪co⟫", 0, 2),
            ("⟪-⟫", 2, 3),
            ("⟪create⟫", 3, 9),
            ("odd", 10, 11),
            ("tail", 11, 12),
        ],
    )
    assert token_run(found, 0, 9) == "⟪co⟫ ⟪-⟫ ⟪create⟫"
    assert token_run(found, 0, 5) is None  # a token straddles the end
    assert token_run(found, 0, 0) is None  # nothing covers it
    assert token_run(normalise("re-use is too slow"), 0, len("re-use")) == "⟪re⟫ - use"


def test_a_term_whose_run_cannot_be_read_is_refused_naming_k1(
    monkeypatch: pytest.MonkeyPatch,
):
    from construction_games.interview import kernel_shims

    straddling = _normalised("stigmergyx is too slow", [("stigmergyx", 0, 10)])
    monkeypatch.setattr(kernel_shims, "normalise", lambda _text: straddling)
    decided = decide_term_filler(term_filler("stigmergy"))
    assert decided.kind == "refused" and decided.cxn is None
    assert decided.reason is not None and "K1" in decided.reason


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


class RecordingEngine:
    """An engine that records each load and each construction added after it."""

    def __init__(self) -> None:
        self.calls: list[object] = []

    def load(self, cxns: object, *, tiers: object = None) -> None:
        self.calls.append("load")

    def add(self, cxn: object) -> None:
        self.calls.append(("add", cxn))


class RecordingRuntime:
    """A runtime with a real, empty store over a ``RecordingEngine``."""

    def __init__(self) -> None:
        self.engine: RecordingEngine = RecordingEngine()
        self.store: ConstructionStore = ConstructionStore(MemoryWriter())

    def start(self) -> None:
        pass


def test_extras_are_added_after_every_load():
    runtime, other = RecordingRuntime(), RecordingRuntime()
    register_extras(runtime, ["first", "second"])  # pyright: ignore[reportArgumentType]
    for _ in range(2):
        with reading_with(runtime):  # pyright: ignore[reportArgumentType]
            with reading_with(runtime):  # pyright: ignore[reportArgumentType]
                pass  # re-entering loads nothing, so adds nothing
    assert runtime.engine.calls == ["load", ("add", "first"), ("add", "second")] * 2
    with reading_with(other):  # pyright: ignore[reportArgumentType]
        pass
    assert other.engine.calls == [
        "load"
    ]  # extras belong to the runtime they were registered for
    register_extras(runtime, ["third"])  # pyright: ignore[reportArgumentType]
    runtime.engine.calls.clear()
    with reading_with(runtime):  # pyright: ignore[reportArgumentType]
        pass
    assert runtime.engine.calls == ["load", ("add", "third")]  # registering replaces


def test_every_shim_names_a_ledger_row():
    rows = set(
        re.findall(r"^\| (K\d+) \|", LEDGER.read_text(encoding="utf-8"), re.MULTILINE)
    )
    assert set(SHIMS.values()) <= rows
