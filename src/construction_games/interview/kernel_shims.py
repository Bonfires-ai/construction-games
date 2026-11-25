"""Demo-side workarounds for the memory-kernel runtime: the 2.1 build (``mk-oss-2-1``, ``feat/2.1-grammar-install``).

Every shim answers one row of ``docs/findings/07-kernel-ledger.md`` and has a ``*_still_needed`` test in
``tests/interview/test_kernel_shims.py`` that fails once the kernel no longer needs it; a shim is deleted in the commit
that moves the pin past its fix. ``SHIMS`` names each one: the engine holder lives here, and ``mark_only_effect`` in
``reader.py``, the one place that needs it (``reader._marks_only``: K3b's residual, a slot away from the sentence's
final marks holding marks alone). K1 has no shim: the demo cites terms by lookup (``seed.build.terms_in``) and builds
no term fillers. K3 has none since 2.0.2: the reader plans a sentence as written and reads a bare reply from the
kernel's reply rows. K4 has none either: the reader walks a plan the kernel's own way, one tool step at a time
(``reader._walk``).

The engine holder (K5). One engine holds one grammar, and a started runtime never loads its grammar again, so a
runtime whose engine was loaded with another grammar since reads with that other grammar, and nothing in the kernel
says so (the kernel never shares an engine between live runtimes: the demo keeps one grammar per engine at a time).
The holder is what remains of the old ``reading_with``: a process-wide record, per engine, of the store whose grammar
the engine holds, kept only through ``claim_engine``. ``claim_engine(runtime)`` loads ``runtime``'s store into its
engine and records it (a build, a test fixture that makes a runtime, ``reader.teach_answer_forms``);
``engine_held(runtime)`` raises ``StaleGrammar`` unless the engine holds ``runtime``'s store, and never loads. Both
hold the engine's lock (one per engine object, process-wide) for their whole block, so no claim of that engine, in any
thread, comes between a check and the read it guards. The record is keyed on the store, which is what a load puts in
the engine: two runtimes over one store read alike.

The contract: the holder knows only the loads made through ``claim_engine`` and ``reload_engine``. Any other load on
the engine (a kernel ``teach``, ``confirm``, ``load_store`` or ``Runtime.start`` of another store outside a claim) is
invisible to it, and a grammar it holds would then read against that other grammar. So every load in this project goes
through ``claim_engine`` (the build, ``teach_answer_forms``, the test fixture that makes a runtime) or ``reload_engine``
(a change to a built grammar's store: ``seed.build.Grammar.entrench``), and every read through ``engine_held``.

The engine's timeout (no shim, no ledger row: a setting). ``ENGINE_TIMEOUT_S`` is the ``request_timeout`` every engine
product code starts is given (``study``, ``web.server``, ``interview.chat``; not ``seed.propose``, which never reads a
turn), in place of the kernel's 5 s: with the argument grammar a long statement took 8 to 19 s in the spike, and one
request past the timeout tears the engine down and costs the whole turn (``reader.EngineUnavailable``).
"""

from __future__ import annotations

import threading
import weakref
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING

from memory_kernel.runtime.store import load_store

if TYPE_CHECKING:
    from memory_kernel.runtime.api import Runtime
    from memory_kernel.runtime.store import ConstructionStore

#: shim name -> the ledger row it works around
SHIMS: dict[str, str] = {
    "mark_only_effect": "K3b",
    "engine_holder": "K5",
}

#: the request timeout (seconds) of every engine product code starts (see the module docstring)
ENGINE_TIMEOUT_S = 15.0

#: one lock per engine object, for every claim and every held block in this process
_ENGINE_LOCKS: weakref.WeakKeyDictionary[object, threading.RLock] = (
    weakref.WeakKeyDictionary()
)
#: per engine object, the store whose grammar it holds (the last ``claim_engine`` that completed its load)
_HOLDERS: weakref.WeakKeyDictionary[object, weakref.ref[ConstructionStore]] = (
    weakref.WeakKeyDictionary()
)
_GUARD = threading.Lock()
#: per thread, the engines this thread is inside a block for and the store of each (``_held``)
_HELD = threading.local()


class StaleGrammar(RuntimeError):
    """A runtime whose engine holds another grammar now: reading with it would misread. A grammar is valid until
    another one is built on its engine; build it again to read with it."""


def _engine_lock(engine: object) -> threading.RLock:
    with _GUARD:
        lock = _ENGINE_LOCKS.get(engine)
        if lock is None:
            lock = _ENGINE_LOCKS[engine] = threading.RLock()
        return lock


def _held() -> dict[int, object]:
    """This thread's held engines: ``id(engine)`` -> the store its block is for."""
    held: dict[int, object] | None = getattr(_HELD, "engines", None)
    if held is None:
        held = _HELD.engines = {}
    return held


def _holds(engine: object, store: object) -> bool:
    with _GUARD:
        holder = _HOLDERS.get(engine)
    return holder is not None and holder() is store


_STALE = "the engine holds another grammar now: a grammar is valid until another one is built on its engine"


def _another(engine: object, store: object) -> None:
    """``RuntimeError`` when this thread is inside a block for ``engine`` that is for another store than ``store``."""
    inside = _held().get(id(engine))
    if inside is not None and inside is not store:
        raise RuntimeError(
            "this thread holds the engine for another grammar; a block for this one inside it would replace or misread it"
        )


def _load(runtime: Runtime) -> None:
    """Load ``runtime``'s store into its engine and record it as the engine's (the engine's lock held by the caller):
    the engine is nobody's from the start of the load until it completes, so a load that fails leaves it nobody's."""
    engine, store = runtime.engine, runtime.store
    with _GUARD:
        _ = _HOLDERS.pop(engine, None)
    runtime.start()
    _ = load_store(store, engine)
    with _GUARD:
        _HOLDERS[engine] = weakref.ref(store)


@contextmanager
def _block(runtime: Runtime, claim: bool) -> Iterator[None]:
    engine, store, held = runtime.engine, runtime.store, _held()
    _another(engine, store)
    if held.get(id(engine)) is store:
        # already inside a block for this store: the engine holds it, unless a reload inside it failed
        # (``reload_engine``): then a claim loads it again and a held block is stale
        if not _holds(engine, store):
            if not claim:
                raise StaleGrammar(_STALE)
            _load(runtime)
        yield
        return
    with _engine_lock(engine):
        if claim:
            _load(runtime)
        elif not _holds(engine, store):
            raise StaleGrammar(_STALE)
        held[id(engine)] = store
        try:
            yield
        finally:
            del held[id(engine)]


@contextmanager
def claim_engine(runtime: Runtime) -> Iterator[None]:
    """K5: inside this block the engine holds ``runtime``'s grammar. It takes the engine's lock for the whole block,
    starts ``runtime`` (``Runtime.start``: the engine is started when it is not running) and loads ``runtime``'s store
    with the kernel's ``load_store``, then records the store as the engine's: from then on, until the next claim of the
    engine, ``engine_held`` lets ``runtime`` (and any runtime over that store) read. A claim whose load fails leaves the
    engine nobody's and raises the kernel's ``RuntimeEngineError``.

    Re-entering a block for the same store in the same thread is allowed and loads nothing (unless a ``reload_engine``
    inside the outer block failed: then it loads again). A claim for another store inside a block this thread holds for
    the same engine raises ``RuntimeError``: it would replace the outer block's grammar."""
    with _block(runtime, claim=True):
        yield


@contextmanager
def engine_held(runtime: Runtime) -> Iterator[None]:
    """K5: the engine holds ``runtime``'s grammar for the whole block: it takes the engine's lock, and raises
    ``StaleGrammar`` unless the engine's recorded store (``claim_engine``) is ``runtime``'s. It never loads. Nesting
    follows ``claim_engine``'s rules."""
    with _block(runtime, claim=False):
        yield


def check_engine(runtime: Runtime) -> None:
    """``StaleGrammar`` unless the engine holds ``runtime``'s grammar now (``engine_held`` for an empty block)."""
    with engine_held(runtime):
        pass


def reload_engine(runtime: Runtime, change: Callable[[], object]) -> None:
    """K5: ``change`` (a write to ``runtime``'s store), then that store loaded into the engine once and recorded as
    the engine's, all under the engine's lock: a claim whose one load comes after the change, so no read of any thread
    comes between the write and the load. Inside a block this thread holds for the same store it is allowed (the lock
    is re-entrant); inside one for another store on the engine it raises ``RuntimeError`` and changes nothing.

    A ``change`` that raises loads nothing and leaves the record as it was (the engine still holds what it held). From
    the moment ``change`` returns the engine is nobody's until the load completes, as in a claim: a load that fails (the
    kernel's ``RuntimeEngineError``) leaves it nobody's, also inside a block this thread holds for the store, so the
    next read of any runtime on the engine raises ``StaleGrammar`` and the next claim loads. ``runtime`` is started
    first when it is not (``Runtime.start``, which loads the store itself: a built grammar's runtime always is, its
    build's claim started it, so it loads once)."""
    engine, store = runtime.engine, runtime.store
    _another(engine, store)
    with _engine_lock(engine):
        runtime.start()
        _ = change()
        _load(runtime)
