"""Demo-side workarounds for defects in the memory-kernel runtime (pinned at 2.0.1).

Every shim answers one row of ``docs/findings/07-kernel-ledger.md`` and has a ``*_still_needed`` test in
``tests/interview/test_kernel_shims.py`` that fails once the kernel no longer has the defect; a shim is deleted in the
commit that moves the pin past its fix. ``SHIMS`` names each one: most live here, and two live in ``reader.py``, the
one place that needs them (``strip_final_mark``: ``reader._strip_final_mark``; ``later_step_arguments``:
``Reader._calls`` and ``Reader._tool_order``).
"""

from __future__ import annotations

import json
import threading
import weakref
from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING

import pyfcg
from memory_kernel.runtime.store import load_store

if TYPE_CHECKING:
    from memory_kernel.runtime.api import Runtime

#: shim name -> the ledger row it works around
SHIMS: dict[str, str] = {
    "unmark_term_filler": "K1",
    "strip_final_mark": "K3",
    "later_step_arguments": "K4",
    "reading_with": "K5",
}

#: one lock per engine object, for every project use of ``reading_with`` in this process
_ENGINE_LOCKS: weakref.WeakKeyDictionary[object, threading.RLock] = (
    weakref.WeakKeyDictionary()
)
_ENGINE_LOCKS_GUARD = threading.Lock()
#: per thread, the engines ``reading_with`` holds and the runtime it holds each for (``_held``)
_HELD = threading.local()


def unmark_term_filler(cxn: pyfcg.Construction, term: str) -> pyfcg.Construction:
    """K1: the kernel compiles a one-word filler as the verb-marked form ``⟪term⟫``, which never matches a word in a
    sentence. Rewrite the filler's one ``#form`` sequence pattern to the lowercased term, quoted, and return the
    construction (changed in place; its name is kept)."""
    pattern = json.dumps(term.lower(), ensure_ascii=False)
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
            f"expected one #form sequence in the filler for {term!r}, found {rewritten}"
        )
    return cxn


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
    otherwise), and then loads ``runtime``'s store into the engine with the kernel's ``load_store``, on every entry.

    Re-entering the block in the same thread for the same runtime is allowed and does not load again. Entering it for
    another runtime while this thread holds the same engine for a different one raises ``RuntimeError``: the inner load
    would replace the outer block's grammar. A load replaces the whole grammar: anything added to the engine after a load
    (a K1 term filler) is gone and must be added again inside the block. An engine failure raises the kernel's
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
        held[id(engine)] = runtime
        try:
            yield
        finally:
            del held[id(engine)]
