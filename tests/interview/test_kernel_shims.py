"""The kernel's defects the interview works around, and the proof each workaround is still needed (see
``docs/findings/07-kernel-ledger.md``)."""

from __future__ import annotations

import json

import pytest
from memory_kernel.runtime.constructions import compile_spec
from memory_kernel.runtime.normalise import normalise
from memory_kernel.runtime.store import compiled

from construction_games.interview.kernel_shims import SHIMS, unmark_term_filler
from tests.interview.conftest import CATALOGUE, term_filler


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


def test_every_shim_names_a_ledger_row():
    assert set(SHIMS.values()) <= {"K1", "K2"}
