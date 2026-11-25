"""A terminal chat with the interviewer, to try the harness by hand:

    python -m construction_games.interview.chat --topic decentralization [--model M] [--script FILE] [--seed FILE]

It starts the runtime engine on port 9771 (data dir ``.tools/mk-data``) and builds the grammar with
``seed.build.build_grammar`` from a seed: the file ``--seed`` names, else the demo's seed (``seed.model.SEED_FILE``,
the synthesised seed: generic capture forms, no terms), each read with ``seed.model.load_seed`` (a seed that cannot be
read or built is reported before the engine starts, or before any turn). ``DEMO_SEED`` is a small built-in seed the
tests build: ``{X} is too slow`` (a position), ``{X} is too slow because of {Y}`` (a position and its reason, in two
steps), ``{X} means {Y}`` (a meaning), and the answer form ``because of {Y}`` (a reason, read only when one was asked),
with no categories and no terms. What the kernel refused is listed on stderr (seed text, never the person's).
The harness cites through the grammar's ``cite`` (forms by receipt, terms by lookup); the model agent draws the topic's
map from the seed's categories. The grammar lives in this process only.

The person gets a fresh id (``p-`` and 8 hex characters) that is never printed; the session's input log goes to
``data/interview-chat/logs/<session>.jsonl`` (``CHAT_DIR``), which is git-ignored: its own folder, so a conversation
tried by hand is never read by ``study analyse``, which reads ``data/interview/logs``.
The person's lines come from stdin, or from ``--script`` (one line per turn, blank lines skipped, each echoed); the
interviewer's lines are printed. The chat ends at the closing line or when the lines run out. Without ``--model`` the
interviewer is the ``TemplateAgent``; with it, the ``ModelAgent`` on OpenRouter, which needs ``OPENROUTER_API_KEY`` in
the environment (checked before the engine starts; the key is never printed). The reader is closed and then the engine
stopped in nested ``finally`` blocks, so the engine is stopped even when closing the reader fails.
"""

from __future__ import annotations

import argparse
import os
import secrets
import sys
import uuid
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import cast

import httpx
from memory_kernel.runtime.engine import RuntimeEngine, RuntimeEngineError
from memory_kernel.runtime.grammar import GrammarError

from construction_games.interview.agent import Agent, ModelAgent, TemplateAgent
from construction_games.interview.harness import Harness
from construction_games.interview.kernel_shims import ENGINE_TIMEOUT_S
from construction_games.interview.log import InputLog
from construction_games.interview.policy import CLOSING_LINE
from construction_games.interview.reader import ASKED_ABOUT, Reader
from construction_games.interview.schema import TOPICS
from construction_games.seed.build import build_grammar, refused_file
from construction_games.seed.model import SEED_FILE, Form, Seed, Step, load_seed
from construction_games.seed.texts import SeedError

PORT = 9771
REPO_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = REPO_ROOT / ".tools" / "mk-data"
INTERVIEW_DIR = REPO_ROOT / "data" / "interview"
#: where a chat tried by hand keeps its logs: its own folder, never the one ``study analyse`` reads (``INTERVIEW_DIR``)
CHAT_DIR = REPO_ROOT / "data" / "interview-chat"
OPENROUTER_URL = "https://openrouter.ai/api/v1"


def _hold() -> Step:
    return Step("hold", {"about": "{X}", "text": "too slow"})


#: a small built-in seed the tests build: four forms, no categories, no terms (the chat builds ``SEED_FILE`` without
#: ``--seed``)
DEMO_SEED = Seed(
    categories=(),
    forms=(
        Form("{X} is too slow", (_hold(),)),
        Form(
            "{X} is too slow because of {Y}",
            (_hold(), Step("ground", {"about": "{X}", "text": "{Y}"})),
        ),
        Form("{X} means {Y}", (Step("mean", {"about": "{X}", "text": "{Y}"}),)),
        Form(
            "because of {Y}",
            (Step("ground", {"about": ASKED_ABOUT, "text": "{Y}"}),),
            answers="reason",
        ),
    ),
    terms=(),
)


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
    _ = parser.add_argument(
        "--seed",
        type=Path,
        help="a seed JSON file to build the grammar from; without it, the demo's seed",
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
    seed_path = cast(Path | None, args.seed)
    key = os.environ.get("OPENROUTER_API_KEY") if model else None
    if model and not key:
        print(
            "--model needs OPENROUTER_API_KEY in the environment, and it is not set.",
            file=sys.stderr,
        )
        return 2
    try:
        seed = load_seed(seed_path if seed_path is not None else SEED_FILE)
    except SeedError as exc:
        print(f"the seed was not loaded: {exc}", file=sys.stderr)
        return 2
    _ = os.environ.setdefault("MK_TURN_SPACY_MODEL", "en_core_web_sm")
    _ = os.environ.setdefault("HF_HUB_OFFLINE", "1")
    session = f"s-{uuid.uuid4().hex[:12]}"
    log_path = CHAT_DIR / "logs" / f"{session}.jsonl"
    engine = RuntimeEngine(
        PORT, DATA_DIR, out=CHAT_DIR / "engine", request_timeout=ENGINE_TIMEOUT_S
    )
    reader: Reader | None = None
    client: httpx.Client | None = None
    try:
        try:
            grammar = build_grammar(seed, engine)
        except RuntimeEngineError as exc:
            print(f"the runtime engine did not start: {exc}", file=sys.stderr)
            return 1
        except SeedError as exc:
            print(f"the seed was not built: {exc}", file=sys.stderr)
            return 2
        except GrammarError as exc:
            # a refused argument file: its problems counted, never shown
            print(refused_file(exc), file=sys.stderr)
            return 2
        for text, reason in grammar.refused:
            print(f"the kernel refused {text!r}: {reason}", file=sys.stderr)
        reader = grammar.reader()
        harness = Harness(
            f"p-{secrets.token_hex(4)}",
            topic,
            reader,
            InputLog(log_path),
            session=session,
            cited=grammar.cite,
        )
        agent: Agent
        if model and key:
            client = httpx.Client(
                base_url=OPENROUTER_URL,
                headers={"Authorization": f"Bearer {key}"},
                timeout=60.0,
            )
            agent = ModelAgent(model, client, seed.categories)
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
