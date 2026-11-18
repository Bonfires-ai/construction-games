"""A terminal chat with the interviewer, to try the harness by hand:

    python -m construction_games.interview.chat --topic decentralization [--model M] [--script FILE]

It starts the runtime engine on port 9771 (data dir ``.tools/mk-data``) and builds the reader's two runtimes over the
project catalogue (``schema.load_catalogue``), with a small demonstration grammar until the seed replaces it
(``demonstration_reader``): ``{X} is too slow`` (a position), ``{X} is too slow because of {Y}`` (a position and its
reason), ``{X} means {Y}`` (a meaning), and the answer form ``because of {Y}`` (a reason, read only when one was
asked). The grammar lives in this process only.

The person gets a fresh id (``p-`` and 8 hex characters) that is never printed; the session's input log goes to
``data/interview/logs/<session>.jsonl`` and the standing ledger to ``data/interview/standing.json``, both git-ignored.
The person's lines come from stdin, or from ``--script`` (one line per turn, blank lines skipped, each echoed); the
interviewer's lines are printed. The chat ends at the closing line or when the lines run out. Without ``--model`` the
interviewer is the ``TemplateAgent``; with it, the ``ModelAgent`` on OpenRouter, which needs ``OPENROUTER_API_KEY`` in
the environment (checked before the engine starts; the key is never printed). The reader is closed and then the engine
stopped in nested ``finally`` blocks, so the engine is stopped even when closing the reader fails.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import secrets
import sys
import uuid
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any, cast

import httpx
from memory_kernel.runtime.api import Runtime, default_registry
from memory_kernel.runtime.engine import RuntimeEngine, RuntimeEngineError
from memory_kernel.runtime.lexicon import Lexicon, QuestionMap
from memory_kernel.runtime.store import ConstructionStore
from memory_kernel.runtime.teach import TeachRequest, confirm, teach

from construction_games.interview.agent import Agent, ModelAgent, TemplateAgent
from construction_games.interview.grade import Standing
from construction_games.interview.harness import Harness
from construction_games.interview.kernel_shims import reading_with
from construction_games.interview.log import InputLog
from construction_games.interview.policy import CLOSING_LINE
from construction_games.interview.reader import AnswerForm, Reader, teach_answer_forms
from construction_games.interview.schema import TOPICS, load_catalogue

PORT = 9771
REPO_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = REPO_ROOT / ".tools" / "mk-data"
INTERVIEW_DIR = REPO_ROOT / "data" / "interview"
OPENROUTER_URL = "https://openrouter.ai/api/v1"
#: the runtime's bonfire name, and who teaches the demonstration grammar in which chat
BONFIRE = "construction-games-interview"
TEACHER = "interviewer"
CHAT_ID = "interview"

_HOLD: dict[str, Any] = {"call": "hold", "args": {"about": "{X}", "text": "too slow"}}
#: the demonstration grammar's forms and bodies (structured steps of the catalogue's tools)
DEMO_FORMS: tuple[tuple[str, tuple[dict[str, Any], ...]], ...] = (
    ("{X} is too slow", (_HOLD,)),
    (
        "{X} is too slow because of {Y}",
        (_HOLD, {"call": "ground", "args": {"about": "{X}", "text": "{Y}"}}),
    ),
    ("{X} means {Y}", ({"call": "mean", "args": {"about": "{X}", "text": "{Y}"}},)),
)
DEMO_ANSWERS: tuple[AnswerForm, ...] = (
    AnswerForm("because of {Y}", "ground", "reason"),
)


class _InProcess:
    """A store writer that keeps nothing: the demonstration grammar lives in this process's store only."""

    def phrases(self) -> list[Any]:
        return []

    def update(self, *, puts: Any = (), removes: Any = (), confirmed: Any = ()) -> None:
        pass

    def add_uses(self, deltas: Mapping[str, tuple[int, int, int]]) -> dict[str, Any]:
        return {}


class _NoGraph:
    """The memory reader of an empty graph: every query answers no rows."""

    async def rows(
        self, cypher: str, params: Mapping[str, Any]
    ) -> list[dict[str, Any]]:
        return []


def _runtime(engine: RuntimeEngine) -> Runtime:
    catalogue = load_catalogue()
    return Runtime(
        BONFIRE,
        engine,
        _NoGraph(),
        default_registry(list(catalogue.tools)),
        store=ConstructionStore(_InProcess()),
        lexicon=Lexicon([], QuestionMap.load()),
        cards=catalogue.cards,
    )


def _grammar_hash(*runtimes: Runtime) -> str:
    ids = sorted(spec.id for runtime in runtimes for spec in runtime.store.live())
    return "demo-" + hashlib.sha256("\n".join(ids).encode()).hexdigest()[:16]


def demonstration_reader(engine: RuntimeEngine) -> Reader:
    """A ``Reader`` over two runtimes on ``engine`` (started if it is not): the main one taught ``DEMO_FORMS`` with
    the kernel's ``teach`` and ``confirm``, and the answers taught ``DEMO_ANSWERS``. ``ValueError`` with the kernel's
    problems when it refuses a form."""
    main = _runtime(engine)
    with reading_with(main):
        for form, body in DEMO_FORMS:
            steps: list[str | dict[str, Any]] = [dict(step) for step in body]
            request = TeachRequest([form], steps, {}, TEACHER, CHAT_ID)
            draft = teach(main.store, engine, request, registry=main.registry)
            if draft.problems:
                raise ValueError(
                    f"the demonstration form {form!r} was not taught: {'; '.join(draft.problems)}"
                )
            _ = confirm(main.store, engine, draft.draft_id, by=TEACHER)
    answers = _runtime(engine)
    teach_answer_forms(answers, DEMO_ANSWERS)
    return Reader(main, _grammar_hash(main, answers), answers)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m construction_games.interview.chat",
        description="Talk to the interviewer in the terminal.",
    )
    _ = parser.add_argument("--topic", required=True, choices=TOPICS)
    _ = parser.add_argument(
        "--model",
        help="an OpenRouter model id (needs OPENROUTER_API_KEY); without it, the template agent",
    )
    _ = parser.add_argument(
        "--script", type=Path, help="a file of the person's lines, one per turn"
    )
    return parser


def _lines(script: Path | None) -> Iterator[str]:
    """The person's lines, blank ones skipped: from ``script``, or typed until end of input."""
    if script is not None:
        for line in script.read_text(encoding="utf-8").splitlines():
            if line.strip():
                print(f"you> {line.strip()}")
                yield line.strip()
        return
    while True:
        try:
            line = input("you> ")
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if line.strip():
            yield line.strip()


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    model = cast(str | None, args.model)
    topic = cast(str, args.topic)
    script = cast(Path | None, args.script)
    key = os.environ.get("OPENROUTER_API_KEY") if model else None
    if model and not key:
        print(
            "--model needs OPENROUTER_API_KEY in the environment, and it is not set.",
            file=sys.stderr,
        )
        return 2
    _ = os.environ.setdefault("MK_TURN_SPACY_MODEL", "en_core_web_sm")
    _ = os.environ.setdefault("HF_HUB_OFFLINE", "1")
    session = f"s-{uuid.uuid4().hex[:12]}"
    log_path = INTERVIEW_DIR / "logs" / f"{session}.jsonl"
    engine = RuntimeEngine(PORT, DATA_DIR, out=INTERVIEW_DIR / "engine")
    reader: Reader | None = None
    client: httpx.Client | None = None
    try:
        try:
            reader = demonstration_reader(engine)
        except RuntimeEngineError as exc:
            print(f"the runtime engine did not start: {exc}", file=sys.stderr)
            return 1
        harness = Harness(
            f"p-{secrets.token_hex(4)}",
            topic,
            reader,
            InputLog(log_path),
            Standing(INTERVIEW_DIR / "standing.json"),
            session=session,
        )
        agent: Agent
        if model and key:
            client = httpx.Client(
                base_url=OPENROUTER_URL,
                headers={"Authorization": f"Bearer {key}"},
                timeout=60.0,
            )
            agent = ModelAgent(model, client)
        else:
            agent = TemplateAgent()
        print(f"session {session}; log {log_path}", file=sys.stderr)
        line = agent.reply(harness, None)
        print(f"interviewer> {line}")
        for text in _lines(script):
            line = agent.reply(harness, text)
            print(f"interviewer> {line}")
            if line == CLOSING_LINE:
                break
    finally:
        try:
            if reader is not None:
                reader.close()
        finally:
            try:
                _ = engine.stop()  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
            finally:
                if client is not None:
                    client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
