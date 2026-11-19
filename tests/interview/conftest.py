"""What the interview tests run on: the kernel's runtime engine on its own port (9771) and a ``Runtime`` that teaches
the one phrase the tests read ``{X} is too slow``. Modelled on ``tests/probe/conftest.py`` (its in-memory writer and
empty-graph reader are imported from there). Engine tests are marked ``needs_fcg``."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from construction_games import guards
from tests.probe.conftest import OFFLINE_ENV, REPO_ROOT, MemoryWriter, NoGraph

INTERVIEW_PORT = 9771
TEACHER = "interviewer"
CHAT = "c-interview"
CATALOGUE: dict[str, Any] = {
    "schema_version": "kernel-catalogue/v1",
    "tools": [
        {
            "name": name,
            "description": f"{name} a statement about a theme",
            "input_schema": {
                "type": "object",
                "properties": {"about": {"type": "string"}, "text": {"type": "string"}},
                "required": ["about", "text"],
            },
            "x-args": {"about": {"role": "theme"}, "text": {"role": "attribute"}},
            "x-side-effect": True,
            "x-consent": "speaker_turn",
            "x-forms": [],
        }
        for name in ("hold", "ground")
    ],
}


def term_filler(term: str) -> Any:
    """A one-word concept filler for a noun phrase slot."""
    from memory_kernel.runtime.constructions import CxnSpec

    return CxnSpec(
        id=f"concept.{term}",
        kind="mined",
        unit="filler",
        fills="np",
        status="live",
        form=[term],
        meaning=[["name-span", "?x", "?l", "?r"]],
    )


@pytest.fixture(scope="package", autouse=True)
def offline() -> Iterator[list[str]]:
    """The blocked env and the chat guard, for this package only."""
    with pytest.MonkeyPatch.context() as mp:
        for name, value in OFFLINE_ENV.items():
            mp.setenv(name, value)
        mp.setenv(
            "MK_TURN_SPACY_MODEL",
            os.environ.get("MK_TURN_SPACY_MODEL") or "en_core_web_sm",
        )
        with guards.no_chat_calls() as requested:
            yield requested


@pytest.fixture(scope="package")
def data_dir(offline: list[str]) -> Path:
    """The data dir that holds the pinned engine."""
    from memory_kernel import setup_runtime
    from memory_kernel.runtime.engine import runtime_binary

    local = REPO_ROOT / ".tools" / "mk-data"
    if os.environ.get("MK_DATA_DIR") or not (local / "setup.json").is_file():
        found = setup_runtime.resolve_data_dir(None, os.environ)
    else:
        found = local
    if runtime_binary(found) is None:
        pytest.skip(
            f"no pinned FCG Go under {found} (`mk setup --data-dir .tools/mk-data --component fcg-go`)"
        )
    return found


@pytest.fixture(scope="package")
def interview_engine(
    data_dir: Path, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[Any]:
    """The runtime grammar's FCG Go engine for the interview tests, started once and stopped at teardown."""
    from memory_kernel.runtime.engine import RuntimeEngine

    engine = RuntimeEngine(
        INTERVIEW_PORT, data_dir, out=tmp_path_factory.mktemp("interview-fcg")
    )
    engine.start()
    try:
        yield engine
    finally:
        engine.stop()


@pytest.fixture
def make_runtime(interview_engine: Any) -> Callable[..., Any]:
    """``make(catalogue, *rows)``: a started ``Runtime`` on the shared engine over a fresh in-memory store holding
    ``rows``, with ``{X} is too slow`` taught and confirmed (a call of ``hold`` about ``{X}``). It claims the engine
    (``kernel_shims.claim_engine``): the runtime made last is the one that reads; one made before it is stale."""
    from memory_kernel.runtime.api import Runtime, default_registry
    from memory_kernel.runtime.catalogue import parse_catalogue
    from memory_kernel.runtime.lexicon import Lexicon, QuestionMap
    from memory_kernel.runtime.store import ConstructionStore
    from memory_kernel.runtime.teach import TeachRequest, confirm, teach

    from construction_games.interview.kernel_shims import claim_engine

    def make(catalogue: dict[str, Any], *rows: Any) -> Any:
        import json

        parsed = parse_catalogue(json.dumps(catalogue).encode(), "interview-catalogue")
        store = ConstructionStore(MemoryWriter())
        for row in rows:
            store.put(row)
        runtime = Runtime(
            "construction-games-interview",
            interview_engine,
            NoGraph(),
            default_registry(parsed.tools),
            store=store,
            lexicon=Lexicon([], QuestionMap.load()),
            cards=parsed.cards,
        )
        with claim_engine(runtime):
            body: list[str | dict[str, Any]] = [
                {"call": "hold", "args": {"about": "{X}", "text": "too slow"}}
            ]
            request = TeachRequest(["{X} is too slow"], body, {}, TEACHER, CHAT)
            draft = teach(store, interview_engine, request, registry=runtime.registry)
            assert not draft.problems, draft.problems
            confirm(store, interview_engine, draft.draft_id, by=TEACHER)
        return runtime

    return make
