#!/usr/bin/env python3
"""Control-cost measurement: the same 30 game actions through the old crew pipeline and the construction path.

STATUS: PREPARED, NOT YET RUN. Task 6 of the paper plan, held behind a green light. Nothing in this file has been run
against the live engine; see ``docs/findings/06-control-cost.md`` for which parts are untested.

    --plan                      print the 30 actions, the two paths, what is counted and the cost estimate; no network.
    --i-have-the-green-light    required for a real run. A real run calls a paid chat API (the old path) and writes
                                ``results/control/cost.json``. Without the flag the script refuses and exits 2.

A real run must be started with a Python that has the engine's dependencies (crewai, bonfires, pydantic, ...), for
example the interpreter the engine is installed in::

    <engine-python> scripts/measure_control_cost.py --engine-repo ~/Vaults/Bonfires/memento-mori \\
        --i-have-the-green-light

How it counts. Nothing in the game repo is edited. Inside each action's window the script records every request that
passes through httpx's transports (the same hook ``construction_games.guards.no_chat_calls`` patches) and keeps the ones
whose path ends ``/chat/completions``: that is one LLM call. Input and output tokens are the ``usage`` block of each
response. A response that carries no usage (a streamed one) is counted as a call and listed under
``calls_without_usage``; its tokens are not guessed. Wall time is ``time.perf_counter`` around the whole action.

Not covered: a client that does not use httpx (the pyfcg ``requests`` client, the Bonfires SDK) is not seen by the
recorder; the hosted knowledge-graph calls of the old path are therefore not counted, only chat calls are. For the same
reason a smoke action that records zero chat calls is reported as not runnable together with that caveat.

Spend. Each action's window stops sending chat requests after ``--max-calls-per-action`` (60), over 31 windows (the
smoke MOVE and the 30 actions). That cap is best-effort (see ``LIMITS_CAP``); the only hard spend limit is a credit
limit set on the provider key.

The script never writes into the engine checkout. It sets ``sys.dont_write_bytecode``, and it fingerprints the
checkout before and after a real run and fails the run if the fingerprint changed.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib.util
import json
import os
import random
import re
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from statistics import mean
from typing import Any
from urllib.parse import urlparse

import httpx

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = REPO_ROOT / "results" / "control" / "cost.json"
SEED = 6
KINDS = ("MOVE", "ATTACK", "TAKE")
PER_KIND = 10
CHAT_PATH = "/chat/completions"
GAME_COMMIT = "359655c"
#: model named in engine/src/memento/config/defaults.yaml at 359655c (default and every override are this one)
DEFAULT_MODELS = ("openrouter/google/gemini-2.5-flash",)
#: abort one action's window once it has made this many chat calls (a runaway tool loop must not run up the bill)
DEFAULT_MAX_CALLS_PER_ACTION = 60
GREEN_LIGHT_FLAG = "--i-have-the-green-light"

#: the limits on the comparison and on its spend; printed by --plan and written first into cost.json ``notes`` on every
#: outcome. Each note is one string of at most 200 characters, the most a string under results/ may hold
#: (construction_games.guards.RESULTS_MAX_STRING).
LIMIT_WORLDS = (
    "Different worlds: the old path reads the Bonfires knowledge-graph world, the construction path the engine's fixture "
    "world, so the two match on action type and seed but not on entities."
)
LIMIT_LOWER_BOUND = (
    "The construction column is the Day-1 path (UUID arguments, no comprehension step), so its zero is a lower bound on "
    "the design's final system, which adds one comprehension call per turn."
)
#: memento-mori 359655c: TAKE_CXN (cxn/definitions.py) moves the item with transfer_item by UUID; the executor runs its
#: guards item_carryable, same_room and capacity_ok first and raises before any write when one fails (cxn/executor.py)
LIMIT_TAKE = (
    "TAKE is not like for like: the old path does a free-text pickup only when player_id and location_uuid are "
    "supplied; the construction path moves the item by UUID once its guards pass."
)
LIMITS_CAP = (
    "The per-action cap of chat calls is best-effort: a request counts only when it completes, so concurrent requests "
    "(the art thread beside the memory step) can pass it together.",
    "Calls made outside httpx are neither seen nor capped, and art-thread calls made after the 300 s join timeout fall "
    "outside every action's window.",
    "The only hard spend limit is a credit limit on the provider key. The smoke action's requests are extra spend that "
    "is not in the measurements.",
)
LIMITS = (LIMIT_WORLDS, LIMIT_LOWER_BOUND, LIMIT_TAKE, *LIMITS_CAP)
#: said beside a smoke action that recorded no chat call, so that zero is not read as proof of "not runnable"
ZERO_CALLS_CAVEAT = (
    "Zero recorded calls is not proof the old pipeline cannot run: calls made through a client other than httpx would "
    "not be seen. Check the provider's request log for the smoke action."
)
#: how the real run is set up; written into cost.json ``notes`` after LIMITS
RUN_NOTES = (
    "narration cooldown cleared before every old-path action",
    "old-path npc_wait set to 0",
    "construction path: UUID bindings, no comprehension, in-memory repository",
)

#: free text sent to the old pipeline; the construction path takes the UUIDs of the seeded world instead
UTTERANCES: dict[str, tuple[str, ...]] = {
    "MOVE": (
        "I go north.", "I head north.", "I walk north to the River Gate.", "I leave through the north exit.",
        "I move north.", "I step north.", "I travel north.", "I go to the River Gate.", "I walk through the north exit.",
        "I run north.",
    ),
    "ATTACK": (
        "I attack the goblin with my iron sword.", "I strike the goblin with the iron sword.",
        "I swing my iron sword at the goblin.", "I attack the goblin.", "I slash at the goblin with my sword.",
        "I hit the goblin with my iron sword.", "I stab the goblin.", "I charge the goblin and attack with my sword.",
        "I cut down at the goblin with the iron sword.", "I fight the goblin with my sword.",
    ),
    "TAKE": (
        "I take the tattered scroll.", "I pick up the tattered scroll.", "I grab the tattered scroll.",
        "I take the scroll from the floor.", "I pick up the scroll.", "I pocket the tattered scroll.",
        "I collect the tattered scroll.", "I take the scroll.", "I lift the tattered scroll from the ground.",
        "I snatch up the scroll.",
    ),
}

#: Static LLM-call counts of the old pipeline for ONE action, read from the code at 359655c (docs/findings/06-control-cost.md).
#: (low, high) counts every crew task as exactly one request (no tool-call rounds, which only add) and assumes the
#: classifier returns the expected category. low = narration suppressed by the 30 s cooldown; high = narration, memory
#: and scene art all fire (and, for ATTACK, the permadeath flow). A plausibility rejection ends the turn at 4 calls.
STATIC_OLD_CALLS: dict[str, tuple[int, int]] = {"MOVE": (3, 10), "ATTACK": (8, 19), "TAKE": (6, 13)}
#: what narration adds once it fires: the narration crew's 2 tasks and memory consolidation's 1. The protocol clears
#: the cooldown before every action, so on the accepted path this is part of every action's floor.
NARRATION_AND_MEMORY_CALLS = 3
#: a plausibility rejection: context 1, plausibility 1, rejection narration 2 (not gated by the cooldown); the turn ends
REJECTION_CALLS = 4
#: the construction path: expected 0 from the code (executor.py and entity_resolver.py state "no LLM"); this is measured, not assumed
STATIC_CONSTRUCTION_CALLS = 0
#: the smoke MOVE and the 30 actions: each runs in its own capped window
CAPPED_WINDOWS = 1 + len(KINDS) * PER_KIND


def protocol_floor(kind: str) -> int:
    """One accepted action's floor under the protocol (cooldown cleared): the code's floor plus narration and memory."""
    return STATIC_OLD_CALLS[kind][0] + NARRATION_AND_MEMORY_CALLS


# --------------------------------------------------------------------------------------------------------------------
# the plan
# --------------------------------------------------------------------------------------------------------------------


def build_plan(seed: int = SEED) -> list[dict[str, Any]]:
    """The 30 actions: ten of each kind, utterances cycled from ``UTTERANCES``, order fixed by ``seed``."""
    actions = [{"kind": kind, "utterance": UTTERANCES[kind][i]} for kind in KINDS for i in range(PER_KIND)]
    random.Random(seed).shuffle(actions)
    return [{"index": i, **action} for i, action in enumerate(actions)]


def estimate(max_calls_per_action: int = DEFAULT_MAX_CALLS_PER_ACTION) -> dict[str, Any]:
    """What the run will cost, as far as the code allows. Tokens and dollars are unknown and left as ``None``.

    Old-path calls, before tool rounds: the floor is the accepted path under the protocol (the cooldown is cleared, so
    narration and memory fire on every accepted action; art only when the location's art is not cached), the high is
    the code's high (narration, memory, art and permadeath all fire). A plausibility rejection ends an action at
    ``REJECTION_CALLS``, below the floor, so the floor is not a hard minimum. The cap gives no hard maximum either."""
    floor = sum(PER_KIND * protocol_floor(k) for k in KINDS)
    high = sum(PER_KIND * STATIC_OLD_CALLS[k][1] for k in KINDS)
    return {
        "model": list(DEFAULT_MODELS),
        "old_path_calls_for_30_actions": {"floor_under_protocol": floor, "high_before_tool_rounds": high},
        "smoke_move_calls": {"floor_under_protocol": protocol_floor("MOVE"), "high_before_tool_rounds": STATIC_OLD_CALLS["MOVE"][1]},
        "rejected_action_calls": REJECTION_CALLS,
        "chat_calls_if_the_cap_holds": CAPPED_WINDOWS * max_calls_per_action,
        "cap": "best-effort; the only hard spend limit is a credit limit on the provider key",
        "construction_path_calls_for_30_actions": STATIC_CONSTRUCTION_CALLS,
        "tokens_per_call": None,
        "dollars": None,
        "why_unknown": (
            "Prompt sizes are not fixed by the code (tool results and growing tool-loop history are re-sent on every "
            "round), and the per-token price is not recorded in the repo. Cost = sum over calls of "
            "(input_tokens * input_price + output_tokens * output_price); the run measures the tokens, and the price "
            "is read from the provider's listing at run time."
        ),
        "tool_rounds": "each tool call by a crew agent adds one more request; not bounded statically",
    }


def render_plan(commit: str, models: list[str], seed: int) -> str:
    out = ["NOT YET MEASURED: prepared for the green light. This is a plan; no request was made.", ""]
    out.append(f"game repo commit: {commit}    models: {', '.join(models)}    seed: {seed}")
    out.append("Limits on the comparison:")
    out.extend(f"  - {limit}" for limit in LIMITS)
    out.append("construction-path world: Kael, a goblin, an iron sword, a tattered scroll, two rooms; rebuilt fresh per action")
    out.append("")
    out.append("The 30 actions (the same list goes through both paths):")
    for a in build_plan(seed):
        out.append(f"  {a['index']:2d}  {a['kind']:6s}  {a['utterance']}")
    out.append("")
    out.append("Paths:")
    out.append("  old           RoundController(...).run() in-process: crew and flow chain, LLM calls through crewai/litellm")
    out.append("  construction  EffectExecutor.execute(MatchedCxn) on InMemoryStateRepository, UUID args, no comprehension")
    out.append("")
    out.append("Counted per action: chat calls (requests ending /chat/completions seen at the httpx level), input tokens,")
    out.append("output tokens (the response usage block), wall seconds (perf_counter). Summarised per kind as mean/min/max.")
    out.append("Not counted: the kernel/index and kernel/comprehend HTTP calls (they are reported only as requests, not as chat calls).")
    out.append("")
    est = estimate()
    out.append("Static call counts from the code (old path, per action, before tool rounds; low = narration suppressed,")
    out.append("protocol floor = low + narration 2 + memory 1, because the run clears the cooldown; high = everything fires):")
    for kind in KINDS:
        lo, hi = STATIC_OLD_CALLS[kind]
        out.append(f"  {kind:6s} old {lo}-{hi} (protocol floor {protocol_floor(kind)})   construction {STATIC_CONSTRUCTION_CALLS}")
    c, s = est["old_path_calls_for_30_actions"], est["smoke_move_calls"]
    out.append(f"  30 actions on the old path: {c['floor_under_protocol']}-{c['high_before_tool_rounds']} calls, plus tool-call "
               f"rounds (unbounded statically); the smoke MOVE adds {s['floor_under_protocol']}-{s['high_before_tool_rounds']}")
    out.append(f"  a plausibility rejection ends an action at {REJECTION_CALLS} calls, below the floor: the floor is not a hard minimum")
    out.append("")
    out.append("Cost estimate:")
    out.append(f"  tokens per call: unknown ({est['why_unknown']})")
    out.append("  dollars: unknown")
    out.append(f"  call cap: each of {CAPPED_WINDOWS} windows (smoke MOVE + 30 actions) stops sending chat requests at "
               f"{DEFAULT_MAX_CALLS_PER_ACTION} (--max-calls-per-action),")
    out.append(f"  {est['chat_calls_if_the_cap_holds']} in all if it holds. It is best-effort:")
    out.extend(f"    - {note}" for note in LIMITS_CAP)
    out.append("")
    out.append(f"A real run needs {GREEN_LIGHT_FLAG}, OPENROUTER_API_KEY, the Bonfires knowledge-graph credentials the old")
    out.append("path reads (BONFIRE_API_KEY, BONFIRE_ID, BONFIRE_AGENT_ID, BONFIRE_BASE_URL), and the engine's Python deps.")
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------------------------------------------------------
# counting
# --------------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class RecordedRequest:
    url: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class CallCapExceeded(RuntimeError):
    """One action's window reached its chat-call cap; the next chat request is not sent."""


def _is_chat(url: str) -> bool:
    return urlparse(url).path.rstrip("/").endswith(CHAT_PATH)


def count_calls(recorded: list[RecordedRequest]) -> dict[str, int]:
    """Calls and tokens over the chat requests in ``recorded`` (other requests are not LLM calls)."""
    chat = [r for r in recorded if _is_chat(r.url)]
    return {
        "calls": len(chat),
        "input_tokens": sum(r.prompt_tokens or 0 for r in chat),
        "output_tokens": sum(r.completion_tokens or 0 for r in chat),
        "calls_without_usage": sum(1 for r in chat if r.prompt_tokens is None or r.completion_tokens is None),
        "comprehension_requests": sum(1 for r in recorded if urlparse(r.url).path.rstrip("/").endswith("/kernel/comprehend")),
    }


def _usage(response: httpx.Response, body: bytes | None) -> tuple[int | None, int | None]:
    if body is None:
        return None, None
    try:
        usage = json.loads(body).get("usage") or {}
    except (ValueError, AttributeError):
        return None, None
    return usage.get("prompt_tokens"), usage.get("completion_tokens")


def _is_json(response: httpx.Response) -> bool:
    return "application/json" in response.headers.get("content-type", "")


@contextmanager
def record_requests(max_chat_calls: int | None = None) -> Iterator[list[RecordedRequest]]:
    """Record every request through httpx's transports; yield the list. Raises ``CallCapExceeded`` instead of sending a
    chat request beyond ``max_chat_calls``. A JSON response is read so its ``usage`` can be recorded (httpx caches it,
    the caller still reads it); a streamed response is left alone and recorded without usage."""
    recorded: list[RecordedRequest] = []
    sync_send = httpx.HTTPTransport.handle_request
    async_send = httpx.AsyncHTTPTransport.handle_async_request

    def gate(request: httpx.Request) -> None:
        if max_chat_calls is not None and _is_chat(str(request.url)):
            if sum(1 for r in recorded if _is_chat(r.url)) >= max_chat_calls:
                raise CallCapExceeded(f"{max_chat_calls} chat calls reached in one action")

    def handle_request(self: httpx.HTTPTransport, request: httpx.Request) -> httpx.Response:
        gate(request)
        try:
            response = sync_send(self, request)
        except Exception:
            recorded.append(RecordedRequest(str(request.url)))
            raise
        body = response.read() if _is_json(response) else None
        recorded.append(RecordedRequest(str(request.url), *_usage(response, body)))
        return response

    async def handle_async_request(self: httpx.AsyncHTTPTransport, request: httpx.Request) -> httpx.Response:
        gate(request)
        try:
            response = await async_send(self, request)
        except Exception:
            recorded.append(RecordedRequest(str(request.url)))
            raise
        body = await response.aread() if _is_json(response) else None
        recorded.append(RecordedRequest(str(request.url), *_usage(response, body)))
        return response

    httpx.HTTPTransport.handle_request = handle_request  # type: ignore[method-assign]
    httpx.AsyncHTTPTransport.handle_async_request = handle_async_request  # type: ignore[method-assign]
    try:
        yield recorded
    finally:
        httpx.HTTPTransport.handle_request = sync_send  # type: ignore[method-assign]
        httpx.AsyncHTTPTransport.handle_async_request = async_send  # type: ignore[method-assign]


def _stats(values: list[float], as_int: bool) -> dict[str, float]:
    lo, hi = min(values), max(values)
    return {"mean": float(mean(values)), "min": int(lo) if as_int else lo, "max": int(hi) if as_int else hi}


def summarise(measurements: list[dict[str, Any]], commit: str, models: list[str], seed: int) -> dict[str, Any]:
    """The cost.json body: per path and per kind, the mean and the range of calls, tokens and wall seconds."""
    paths: dict[str, dict[str, Any]] = {}
    for path in sorted({m["path"] for m in measurements}):
        for kind in KINDS:
            rows = [m for m in measurements if m["path"] == path and m["kind"] == kind]
            if not rows:
                continue
            paths.setdefault(path, {})[kind] = {
                "n": len(rows),
                "calls": _stats([r["calls"] for r in rows], True),
                "input_tokens": _stats([r["input_tokens"] for r in rows], True),
                "output_tokens": _stats([r["output_tokens"] for r in rows], True),
                "wall_seconds": _stats([r["wall_seconds"] for r in rows], False),
            }
    return {"status": "measured", "commit": commit, "models": models, "seed": seed, "paths": paths}


# --------------------------------------------------------------------------------------------------------------------
# the engine checkout (read only)
# --------------------------------------------------------------------------------------------------------------------

_SKIPPED = {".git", "node_modules", ".venv", "__pycache__"}


def tree_fingerprint(root: Path) -> str:
    """A hash of every file's path, size and mtime under ``root`` (not its contents: cheap, and any write moves mtime)."""
    digest = hashlib.sha256()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in _SKIPPED)
        for name in sorted(filenames):
            path = Path(dirpath, name)
            try:
                st = path.stat()
            except OSError:
                continue
            digest.update(f"{path.relative_to(root)}\0{st.st_size}\0{st.st_mtime_ns}\n".encode())
    return digest.hexdigest()


def _git(repo: Path, *args: str) -> str:
    try:
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def engine_facts(repo: Path | None) -> tuple[str, list[str]]:
    """The game repo's commit and the models named in its config; the pinned defaults when no checkout is given."""
    if repo is None or not repo.is_dir():
        return GAME_COMMIT, list(DEFAULT_MODELS)
    commit = _git(repo, "rev-parse", "--short", "HEAD") or GAME_COMMIT
    cfg = repo / "engine" / "src" / "memento" / "config" / "defaults.yaml"
    models = sorted(set(re.findall(r"openrouter/[\w./-]+", cfg.read_text()))) if cfg.is_file() else []
    return commit, models or list(DEFAULT_MODELS)


# --------------------------------------------------------------------------------------------------------------------
# the real run (UNTESTED against the live engine)
# --------------------------------------------------------------------------------------------------------------------


def _load_by_path(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_construction_action(kind: str, engine_repo: Path) -> dict[str, Any]:
    """One action on the construction path: a fresh seeded world, UUID bindings, the real EffectExecutor."""
    from memento.cxn.definitions import CONSTRUCTION_REGISTRY
    from memento.cxn.executor import EffectExecutor
    from memento.memory.capturing_client import CapturingMemoryClient
    from memento.state.chain_mirror import NoopChainMirror
    from memento.state.in_memory import InMemoryStateRepository

    fx = _load_by_path("mm_engine_fixtures", engine_repo / "engine" / "tests" / "fixtures.py")
    repo = InMemoryStateRepository()
    repo.seed_entity(fx.location_doc(fx.ASH_MARKET, "The Ash Market", exits=[{"direction": "north", "target_uuid": fx.RIVER_GATE}]))
    repo.seed_entity(fx.location_doc(fx.RIVER_GATE, "The River Gate"))
    repo.seed_entity(fx.character_doc(fx.KAEL, "Kael", fx.ASH_MARKET, labels=["Character"], strength=3, hp=20, max_hp=20,
                                      equipped={"main_hand": fx.IRON_SWORD}, inventory=[]))
    repo.seed_entity(fx.character_doc(fx.GOBLIN, "Goblin", fx.ASH_MARKET, labels=["Character"], hp=9, armor=2))
    repo.seed_item(fx.item_doc(fx.IRON_SWORD, "Iron Sword", labels=["Item", "Weapon"], owner_uuid=fx.KAEL, damage=8))
    repo.seed_item(fx.item_doc(fx.SCROLL, "Tattered Scroll", labels=["Item"], owner_uuid=None, location_uuid=fx.ASH_MARKET,
                               carryable=True, onchain=False))
    roles = {
        "MOVE": {"agent": fx.KAEL, "location": fx.RIVER_GATE},
        "ATTACK": {"patient": fx.GOBLIN, "instrument": fx.IRON_SWORD},
        "TAKE": {"patient": fx.SCROLL},
    }[kind]
    executor = EffectExecutor(repo, CapturingMemoryClient(), NoopChainMirror())
    with record_requests() as recorded:
        started = time.perf_counter()
        asyncio.run(executor.execute(CONSTRUCTION_REGISTRY[kind], caller_id=fx.KAEL, bindings=roles))
        wall = time.perf_counter() - started
    return {"path": "construction", "kind": kind, **count_calls(recorded), "wall_seconds": wall}


def run_old_action(action: dict[str, Any], args: argparse.Namespace) -> dict[str, Any]:
    """One action on the old path: RoundController(...).run(), with the 30 s narration cooldown cleared so every action
    is measured with narration firing, and the fire-and-forget art thread joined so its calls are counted."""
    import memento.round_controller as rc

    rc._last_narration.clear()
    before = set(threading.enumerate())
    with record_requests(args.max_calls_per_action) as recorded:
        started = time.perf_counter()
        controller = rc.RoundController(
            location=args.old_location,
            actions=[{"player_name": args.old_player, "player_id": args.old_player_id, "action": action["utterance"]}],
            location_uuid=args.old_location_uuid,
            npc_wait=0.0,
        )
        controller.run()
        for thread in set(threading.enumerate()) - before:
            if thread is not threading.current_thread():
                thread.join(timeout=300)
        wall = time.perf_counter() - started
    counted = count_calls(recorded)
    return {
        "path": "old", "kind": action["kind"], **counted, "wall_seconds": wall,
        "warnings": list(controller.subsystem_warnings),
        "capped": counted["calls"] >= args.max_calls_per_action,
    }


def run_smoke(plan: list[dict[str, Any]], args: argparse.Namespace) -> dict[str, Any]:
    """Brief step 1: does one MOVE complete on the old path? The plan's first MOVE through ``run_old_action``, in its
    own capped window; its calls are spend outside the measurements."""
    first_move = next(a for a in plan if a["kind"] == "MOVE")
    return run_old_action(first_move, args)


def not_runnable_reasons(smoke: dict[str, Any]) -> list[str]:
    """Why the smoke MOVE says the old pipeline cannot be measured (empty: it can). Zero calls carries its caveat."""
    reasons = []
    if "round_failed" in smoke["warnings"]:
        reasons.append("the smoke MOVE ended with round_failed in its subsystem warnings")
    if smoke["calls"] == 0:
        reasons += ["the smoke MOVE recorded zero chat calls", ZERO_CALLS_CAVEAT]
    return reasons


def _check_unchanged(engine_repo: Path, before: str) -> None:
    if tree_fingerprint(engine_repo) != before:
        raise SystemExit("the engine checkout changed during the run; the measurement is void")


def run_measurement(args: argparse.Namespace) -> dict[str, Any]:
    """The real run. Called only behind the green-light flag. Either outcome's ``notes`` start with ``LIMITS``."""
    sys.dont_write_bytecode = True
    engine_repo = Path(args.engine_repo).resolve()
    if not (engine_repo / "engine" / "src" / "memento").is_dir():
        raise SystemExit(f"not a memento-mori checkout: {engine_repo}")
    sys.path.insert(0, str(engine_repo / "engine" / "src"))
    before = tree_fingerprint(engine_repo)
    commit, models = engine_facts(engine_repo)
    plan = build_plan(args.seed)

    smoke = run_smoke(plan, args)
    reasons = not_runnable_reasons(smoke)
    if reasons:
        _check_unchanged(engine_repo, before)
        return {"status": "old_pipeline_not_runnable", "commit": commit, "models": models, "seed": args.seed,
                "reasons": reasons, "smoke": smoke,
                "fallback": "office verbs through plain tool calling against the construction path (spec 4.2)",
                "notes": [*LIMITS, *RUN_NOTES]}

    measurements = [run_old_action(a, args) for a in plan]
    measurements += [run_construction_action(a["kind"], engine_repo) for a in plan]
    _check_unchanged(engine_repo, before)
    summary = summarise(measurements, commit, models, args.seed)
    summary["smoke"] = smoke
    summary["actions"] = measurements
    summary["notes"] = [*LIMITS, *RUN_NOTES]
    return summary


# --------------------------------------------------------------------------------------------------------------------
# command line
# --------------------------------------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0] if __doc__ else None)
    p.add_argument("--plan", action="store_true", help="print the plan and the cost estimate; no network call")
    p.add_argument("--engine-repo", help="path to the memento-mori checkout (read only)")
    p.add_argument("--out", default=str(DEFAULT_OUT), help="where cost.json goes")
    p.add_argument("--seed", type=int, default=SEED)
    p.add_argument("--max-calls-per-action", type=int, default=DEFAULT_MAX_CALLS_PER_ACTION)
    p.add_argument("--old-location", default="The Bleeding Lantern", help="location name in the knowledge graph (confirm before the run)")
    p.add_argument("--old-location-uuid", default="", help="its UUID; needed for the TAKE pickup and the art cache check")
    p.add_argument("--old-player", default="Kael")
    p.add_argument("--old-player-id", default="", help="player entity UUID; needed for the TAKE pickup")
    p.add_argument(GREEN_LIGHT_FLAG, action="store_true", dest="green_light", help="required for a real run (paid API calls)")
    args = p.parse_args(argv)

    if args.plan:
        commit, models = engine_facts(Path(args.engine_repo) if args.engine_repo else None)
        sys.stdout.write(render_plan(commit, models, args.seed))
        return 0
    if not args.green_light:
        print(f"refusing to run: a real run makes paid API calls and needs {GREEN_LIGHT_FLAG}. Use --plan to see the plan.", file=sys.stderr)
        return 2
    if not args.engine_repo:
        print("--engine-repo is required for a real run", file=sys.stderr)
        return 2
    result = run_measurement(args)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2) + "\n")
    print(f"{result['status']}: wrote {out}")
    for reason in result.get("reasons", []):
        print(f"  {reason}")
    return 0 if result["status"] == "measured" else 4


if __name__ == "__main__":
    raise SystemExit(main())
