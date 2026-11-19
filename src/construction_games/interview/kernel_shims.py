"""Demo-side workarounds for defects in the memory-kernel runtime (pinned at 2.0.1).

Every shim answers one row of ``docs/findings/07-kernel-ledger.md`` and has a ``*_still_needed`` test in
``tests/interview/test_kernel_shims.py`` that fails once the kernel no longer has the defect; a shim is deleted in the
commit that moves the pin past its fix. ``SHIMS`` names each one: most live here, and two live in ``reader.py``, the
one place that needs them (``strip_final_mark``: ``reader._strip_final_mark``; ``later_step_arguments``:
``Reader._calls`` and ``Reader._tool_order``). ``seed.build.build_grammar`` is the one caller of ``decide_term_filler``
and ``register_extras``.
"""

from __future__ import annotations

import json
import threading
import weakref
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

import pyfcg
from memory_kernel.runtime.constructions import CompileError, CxnSpec, compile_spec
from memory_kernel.runtime.normalise import (
    SENTINEL_END,
    SENTINEL_START,
    Normalised,
    normalise,
)
from memory_kernel.runtime.store import load_store

if TYPE_CHECKING:
    from memory_kernel.runtime.api import Runtime

#: shim name -> the ledger row it works around
SHIMS: dict[str, str] = {
    "decide_term_filler": "K1",
    "unmark_term_filler": "K1",
    # a shimmed K1 filler is no store row, so it is added again after every load (K5 loads on every read)
    "register_extras": "K1",
    "strip_final_mark": "K3",
    "later_step_arguments": "K4",
    "reading_with": "K5",
}

#: K1: the characters the kernel's compiler writes as a one-character class in a sequence pattern (``.`` as ``[.]``)
_ESCAPED = frozenset(".?|*[]{}$")
#: K1: characters no sequence pattern may hold (the compiler refuses them in a literal)
_UNSUPPORTED = frozenset('+()\\^"') | {SENTINEL_START, SENTINEL_END}

#: one lock per engine object, for every project use of ``reading_with`` in this process
_ENGINE_LOCKS: weakref.WeakKeyDictionary[object, threading.RLock] = (
    weakref.WeakKeyDictionary()
)
_ENGINE_LOCKS_GUARD = threading.Lock()
#: per thread, the engines ``reading_with`` holds and the runtime it holds each for (``_held``)
_HELD = threading.local()
#: per runtime, the constructions ``reading_with`` adds after every load (``register_extras``)
_EXTRAS: weakref.WeakKeyDictionary[object, tuple[pyfcg.Construction, ...]] = (
    weakref.WeakKeyDictionary()
)


@dataclass(frozen=True)
class TermFiller:
    """How a term's filler goes into a grammar (``decide_term_filler``): as the store row it is (``row``), as the
    registered extra ``cxn`` with its pattern rewritten (``extra``), or not at all (``refused``, with ``reason``).
    ``pattern`` is the sequence pattern the filler matches (None when refused)."""

    kind: Literal["row", "extra", "refused"]
    pattern: str | None = None
    cxn: pyfcg.Construction | None = None
    reason: str | None = None


def sequence_pattern(run: str) -> str:
    """K1: ``run`` written as the kernel's compiler writes a sequence pattern: each of ``.?|*[]{}$`` as a one-character
    class, the whole quoted, non-ASCII kept (``constructions._escape`` and ``_pattern``, which are private)."""
    escaped = "".join(f"[{ch}]" if ch in _ESCAPED else ch for ch in run)
    return json.dumps(escaped, ensure_ascii=False)


def token_run(found: Normalised, start: int, end: int) -> str | None:
    """K1: the normalised text of the tokens that cover the original characters ``[start, end)`` of ``found``, from the
    first one's start to the last one's end; None when no token covers them or a token crosses either edge. It reads
    the token alignment only, never the text around the run."""
    covering = [t for t in found.spans.tokens if t[2] < end and t[3] > start]
    if not covering or covering[0][2] < start or covering[-1][3] > end:
        return None
    return found.text[covering[0][0] : covering[-1][1]]


def sentence_run(term: str) -> str | None:
    """K1: the token run ``term`` occupies, normalised by the kernel's ``normalise``, as the subject of the sentence
    "<term> is too slow"; None when it cannot be read (``token_run``)."""
    return token_run(normalise(f"{term} is too slow"), 0, len(term))


def filler_pattern(cxn: pyfcg.Construction) -> str | None:
    """The sequence pattern of a compiled filler's one ``#form`` sequence, as written; None unless it has one."""
    found: list[str] = []
    for unit in cxn.conditional_pole:
        for element in unit:
            sequences = element.get("#form") if isinstance(element, dict) else None
            for sequence in sequences or []:
                if (
                    sequence
                    and sequence[0] == "sequence"
                    and isinstance(sequence[1], str)
                ):
                    found.append(sequence[1])
    return found[0] if len(found) == 1 else None


def decide_term_filler(spec: CxnSpec) -> TermFiller:
    """K1: how the one-word filler ``spec`` (a filler whose form is the term) goes into a grammar. The kernel compiles a
    filler from the term alone, which the tagger may read otherwise than in a sentence ("stigmergy" alone is the verb
    "⟪stigmergy⟫"; "cross-pollinate" alone ends in "⟪pollinate⟫"), and such a pattern never matches. So the compiled
    pattern is checked against the term's token run in a sentence (``sentence_run``): equal, the spec is stored as it
    is (``row``); different, a fresh compilation (never the store's cached one) gets the run as its pattern
    (``unmark_term_filler``) and is registered (``extra``). Refused when the spec does not compile (the kernel's
    reason), or when the run cannot be read or cannot be a pattern (a reason naming K1): such a filler would never
    apply. The check reads the term as a subject, so a term the tagger reads otherwise in another position may still
    not fire there."""
    term = spec.form[0] if len(spec.form) == 1 else None
    if not isinstance(term, str):
        return TermFiller("refused", reason="K1: a term filler's form is one literal")
    try:
        cxns = compile_spec(spec).cxns
    except CompileError as exc:
        return TermFiller("refused", reason=str(exc))
    compiled = filler_pattern(cxns[0]) if len(cxns) == 1 else None
    run = sentence_run(term)
    if not run:
        return TermFiller(
            "refused",
            reason=f"K1: the token run of {term!r} in a sentence could not be read, so its filler would never apply",
        )
    pattern = sequence_pattern(run)
    if compiled == pattern:
        return TermFiller("row", pattern)
    if compiled is None or set(run) & _UNSUPPORTED:
        return TermFiller(
            "refused",
            reason=f"K1: the filler of {term!r} cannot be given its token run in a sentence ({run!r}) as its pattern",
        )
    return TermFiller("extra", pattern, unmark_term_filler(cxns[0], run))


def unmark_term_filler(cxn: pyfcg.Construction, run: str) -> pyfcg.Construction:
    """K1: rewrite a compiled filler's one ``#form`` sequence pattern to ``run`` (a normalised token run, as
    ``sentence_run`` reads it; for a one-word term the word, lowercased), written as the compiler writes a pattern
    (``sequence_pattern``), and return the construction (changed in place; its name is kept)."""
    pattern = sequence_pattern(run)
    rewritten = 0
    for unit in cxn.conditional_pole:
        for element in unit:
            sequences = element.get("#form") if isinstance(element, dict) else None
            for sequence in sequences or []:
                if sequence and sequence[0] == "sequence":
                    sequence[1] = pattern
                    rewritten += 1
    if rewritten != 1:
        raise ValueError(
            f"expected one #form sequence in the filler for {run!r}, found {rewritten}"
        )
    return cxn


def register_extras(runtime: Runtime, cxns: Iterable[pyfcg.Construction]) -> None:
    """K1: keep ``cxns`` (compiled constructions that are no store row, such as a shimmed term filler) for ``runtime``,
    replacing any kept before; ``reading_with(runtime)`` adds them to the engine, in this order, after every load.
    Taken under the engine's lock, so a block in progress keeps the extras it began with."""
    with _engine_lock(runtime.engine):
        _EXTRAS[runtime] = tuple(cxns)


def _engine_lock(engine: object) -> threading.RLock:
    with _ENGINE_LOCKS_GUARD:
        lock = _ENGINE_LOCKS.get(engine)
        if lock is None:
            lock = _ENGINE_LOCKS[engine] = threading.RLock()
        return lock


def _held() -> dict[int, object]:
    """This thread's held engines: ``id(engine)`` -> the runtime ``reading_with`` holds it for."""
    held: dict[int, object] | None = getattr(_HELD, "engines", None)
    if held is None:
        held = _HELD.engines = {}
    return held


@contextmanager
def reading_with(runtime: Runtime) -> Iterator[None]:
    """K5: one engine holds one grammar, and a started runtime never loads its grammar again, so a runtime whose engine
    another runtime loaded since reads with that other grammar. Inside this block the engine holds ``runtime``'s
    grammar: it takes the process-wide lock of ``runtime``'s engine for the whole block (so no other use of this helper,
    in any thread, loads that engine meanwhile), starts ``runtime`` when it has not started (``Runtime.start``, a no-op
    otherwise), and then loads ``runtime``'s store into the engine with the kernel's ``load_store``, on every entry,
    followed by the constructions registered for ``runtime`` (``register_extras``; none by default).

    Re-entering the block in the same thread for the same runtime is allowed and does not load again. Entering it for
    another runtime while this thread holds the same engine for a different one raises ``RuntimeError``: the inner load
    would replace the outer block's grammar. A load replaces the whole grammar: anything added to the engine after a load
    and not registered is gone at the next entry, and a load inside the block (the kernel's ``teach`` and ``confirm``
    end in one) drops the registered extras until the next entry. An engine failure raises the kernel's
    ``RuntimeEngineError``."""
    engine, held = runtime.engine, _held()
    holder = held.get(id(engine))
    if holder is runtime:
        yield  # already inside a block for this runtime: its grammar is loaded
        return
    if holder is not None:
        raise RuntimeError(
            "reading_with: this thread holds the engine for another runtime; nesting would replace its grammar"
        )
    with _engine_lock(engine):
        runtime.start()
        _ = load_store(runtime.store, runtime.engine)
        for cxn in _EXTRAS.get(runtime, ()):
            runtime.engine.add(cxn)
        held[id(engine)] = runtime
        try:
            yield
        finally:
            del held[id(engine)]
