"""What the argument tests run on: the kernel's runtime engine on this package's own port (9773), the interview tests'
``offline`` and ``data_dir`` fixtures (imported from ``tests/interview/conftest.py``, not copied), and the helpers that
read a sentence on the engine the kernel's own way: planned, then every pending step resumed as committed with the
value None until the plan ends, as ``install`` reads a grammar file's examples. They read the plan's steps whatever
their tool (``walk``), so they test the grammar, not the reader. Engine tests are marked ``needs_fcg``. Every sentence
in this package is made up."""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from tests.interview.conftest import data_dir, offline

__all__ = ["data_dir", "engine", "offline"]

ARGUMENT_PORT = 9773
FIXTURES = Path(__file__).with_name("fixtures")
#: the fixed turn a sentence is read on (the reader's: no person id reaches the kernel)
SPEAKER = "person"
CHAT = "interview"
#: the most resumes a walk gets (``install`` reads its examples with 100)
MAX_RESUMES = 100


@pytest.fixture(scope="package")
def engine(data_dir: Path, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Any]:
    """The runtime grammar's FCG Go engine for the argument tests, started once and stopped at teardown."""
    from memory_kernel.runtime.engine import RuntimeEngine

    started = RuntimeEngine(
        ARGUMENT_PORT, data_dir, out=tmp_path_factory.mktemp("argument-fcg")
    )
    started.start()
    try:
        yield started
    finally:
        started.stop()


def fixture(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def alone(engine: Any, grammar: Any = None) -> tuple[Any, Any]:
    """A runtime on ``engine`` over the demo's catalogue and a fresh in-memory store, with ``grammar`` (the shipped
    argument file by default) installed into it through the kernel's door and nothing else: ``(runtime, installed)``.
    The engine holds the runtime's store afterwards (``claim_engine``); the runtime records no standing."""
    from memory_kernel.runtime.grammar import install

    from construction_games import argument
    from construction_games.interview.kernel_shims import claim_engine
    from construction_games.seed.build import _runtime

    runtime = _runtime(engine)
    runtime.record_standing = False
    with claim_engine(runtime):
        done = install(
            runtime.store,
            runtime.engine,
            argument.load() if grammar is None else grammar,
            registry=runtime.registry,
            cards=runtime.cards,
        )
    return runtime, done


@dataclass(frozen=True)
class Walked:
    """A sentence's first reading walked to its end: the root it went through, every step the kernel pended (tool and
    arguments, in order) and the status the walk ended in."""

    root: str | None
    steps: tuple[tuple[str, dict[str, str]], ...]
    status: str

    def of(self, *tools: str) -> list[tuple[str, dict[str, str]]]:
        return [(tool, args) for tool, args in self.steps if tool in tools]


async def _walk(runtime: Any, text: str) -> Walked:
    from memory_kernel.runtime.constructions import spec_id
    from memory_kernel.runtime.executor import Turn

    turn = Turn(
        text=text,
        speaker=SPEAKER,
        addressee=None,
        participants=(SPEAKER,),
        chat_id=CHAT,
        message_id=None,
    )
    plan = await runtime.plan(turn, window=0)
    root = (plan.reading or {}).get("root")
    steps: list[tuple[str, dict[str, str]]] = []
    for _ in range(MAX_RESUMES):
        if plan.status != "needs_tools":
            break
        steps += [(s["tool"], dict(s["args"])) for s in plan.tool_steps]
        results = [
            {
                "step_id": s["step_id"],
                "tool": s["tool"],
                "args": s["args"],
                "verdict": "committed",
                "value": None,
            }
            for s in plan.tool_steps
        ]
        plan = await runtime.resume(plan.plan_id, results)
    return Walked(spec_id(root) if root else None, tuple(steps), plan.status)


def walk(runtime: Any, text: str) -> Walked:
    """``text``'s first reading on ``runtime`` (the engine must hold its store: it is checked, never loaded). As the
    reader does, it turns the runtime's standing writes off: a read never moves what the next read finds."""
    from construction_games.interview.kernel_shims import engine_held

    runtime.record_standing = False
    with engine_held(runtime):
        return asyncio.run(_walk(runtime, text))


def words(text: object) -> str:
    """A text compared as the spike compared it: lowercased, a curly apostrophe straight, marks dropped."""
    return " ".join(
        re.sub(r"[^\w' ]+", " ", str(text).lower().replace("’", "'")).split()
    )


def features(steps: Sequence[tuple[str, Mapping[str, str]]]) -> dict[str, list[str]]:
    """What a reading's argument steps name: each mark's word by its kind, each relation's dependent clause by its
    kind, and each statement's text."""
    found: dict[str, list[str]] = {
        k: []
        for k in (
            "negation",
            "modal",
            "hedge",
            "reason",
            "condition",
            "objection",
            "example",
            "statement",
        )
    }
    for tool, args in steps:
        if tool == "mark":
            found[args["kind"]].append(args["word"])
        elif tool == "relation":
            found[args["kind"]].append(args["text"])
        elif tool == "statement":
            found["statement"].append(args["text"])
    return found


def misread(control: Mapping[str, Any], found: Mapping[str, list[str]]) -> list[str]:
    """How a reading's ``found`` features miss ``control``'s annotation (the spike's measure: a negation or not, the
    modal's and the hedge's word, compared without case, every annotated relation's dependent clause by kind, and no
    kind the annotation does not hold); empty when it reads as annotated."""
    misses: list[str] = []
    if bool(found["negation"]) != control["negated"]:
        misses.append(f"negation {found['negation']}")
    for kind in ("modal", "hedge"):
        want = control.get(kind)
        got = [word.lower() for word in found[kind]]
        if (want and want.lower() not in got) or (not want and got):
            misses.append(f"{kind} {found[kind]}")
    for kind in ("reason", "condition", "objection", "example"):
        want = [words(t) for k, t in control["relations"] if k == kind]
        got = [words(t) for t in found[kind]]
        if bool(want) != bool(got) or any(w not in got for w in want):
            misses.append(f"{kind} {found[kind]}")
    return misses
