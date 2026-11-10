"""The control-cost measurement script: prepared, not run. Nothing here calls a paid API or starts the game engine."""

import asyncio
import importlib.util
import json
import socket
import sys
from pathlib import Path

import httpx
import pytest

from construction_games import guards

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "measure_control_cost.py"


def _load():
    spec = importlib.util.spec_from_file_location("measure_control_cost", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look the module up by name
    spec.loader.exec_module(module)
    return module


mcc = _load()


def _refuse_sockets(monkeypatch, what: str) -> None:
    def refuse(*args, **kwargs):
        raise AssertionError(f"{what} opened a socket")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


def test_plan_mode_makes_no_network_call(monkeypatch, capsys):
    _refuse_sockets(monkeypatch, "plan mode")
    with guards.no_chat_calls() as requested:
        code = mcc.main(["--plan"])
    out = capsys.readouterr().out
    assert code == 0
    assert requested == []  # not one httpx request, chat or otherwise
    assert out.count("MOVE") >= 10 and out.count("ATTACK") >= 10 and out.count("TAKE") >= 10
    assert "NOT YET MEASURED" in out
    assert "old" in out.lower() and "construction" in out.lower()
    assert "unknown" in out.lower()  # tokens and dollars are not invented
    assert "match on action type and seed but not on entities" in out
    assert "lower bound" in out and "one comprehension call per turn" in out
    assert "260-420 calls" in out and "the smoke MOVE adds 6-10" in out
    assert "1860 in all if it holds" in out and "best-effort" in out
    assert "credit limit on the provider key" in out


def test_the_estimate_follows_the_protocol():
    """The cooldown is cleared before every action, so narration (2) and memory (1) are in every accepted action's
    floor: MOVE 3+3, ATTACK 8+3 (ability branch), TAKE 6+3; ten of each. The cap gives 31 windows of 60."""
    est = mcc.estimate()
    assert [mcc.protocol_floor(k) for k in mcc.KINDS] == [6, 11, 9]
    assert est["old_path_calls_for_30_actions"] == {"floor_under_protocol": 260, "high_before_tool_rounds": 420}
    assert est["smoke_move_calls"] == {"floor_under_protocol": 6, "high_before_tool_rounds": 10}
    assert est["rejected_action_calls"] == 4
    assert est["chat_calls_if_the_cap_holds"] == 31 * 60
    assert est["tokens_per_call"] is None and est["dollars"] is None


def test_real_run_refused_without_flag(monkeypatch, tmp_path, capsys):
    def boom(*args, **kwargs):
        raise AssertionError("a real run started without the green-light flag")

    monkeypatch.setattr(mcc, "run_measurement", boom)
    code = mcc.main(["--engine-repo", str(tmp_path), "--out", str(tmp_path / "cost.json")])
    assert code != 0
    assert "--i-have-the-green-light" in capsys.readouterr().err
    assert not (tmp_path / "cost.json").exists()


def test_real_run_without_flag_is_refused_even_with_no_arguments(monkeypatch):
    monkeypatch.setattr(mcc, "run_measurement", lambda *a, **k: pytest.fail("ran"))
    assert mcc.main([]) != 0


def test_plan_has_thirty_actions_ten_each_and_is_fixed_by_the_seed():
    actions = mcc.build_plan(seed=6)
    assert len(actions) == 30
    for kind in ("MOVE", "ATTACK", "TAKE"):
        assert sum(1 for a in actions if a["kind"] == kind) == 10
    assert actions == mcc.build_plan(seed=6)
    assert actions != mcc.build_plan(seed=7)  # the seed fixes the order


def _m(path, kind, calls, tin, tout, wall):
    return {"path": path, "kind": kind, "calls": calls, "input_tokens": tin, "output_tokens": tout, "wall_seconds": wall}


def test_summary_shape():
    measurements = [
        _m("old", "MOVE", 6, 3000, 600, 20.0),
        _m("old", "MOVE", 10, 5000, 1000, 40.0),
        _m("old", "ATTACK", 13, 9000, 1500, 60.0),
        _m("construction", "MOVE", 0, 0, 0, 0.002),
        _m("construction", "MOVE", 0, 0, 0, 0.004),
    ]
    summary = mcc.summarise(measurements, commit="359655c", models=["openrouter/google/gemini-2.5-flash"], seed=6)
    assert summary["commit"] == "359655c"
    assert summary["models"] == ["openrouter/google/gemini-2.5-flash"]
    assert summary["seed"] == 6
    move = summary["paths"]["old"]["MOVE"]
    assert move["n"] == 2
    assert move["calls"] == {"mean": 8.0, "min": 6, "max": 10}
    assert move["input_tokens"] == {"mean": 4000.0, "min": 3000, "max": 5000}
    assert move["output_tokens"] == {"mean": 800.0, "min": 600, "max": 1000}
    assert move["wall_seconds"] == {"mean": 30.0, "min": 20.0, "max": 40.0}
    assert summary["paths"]["old"]["ATTACK"]["calls"] == {"mean": 13.0, "min": 13, "max": 13}
    assert summary["paths"]["construction"]["MOVE"]["calls"] == {"mean": 0.0, "min": 0, "max": 0}
    assert "TAKE" not in summary["paths"]["old"]  # a kind with no measurement is absent, not zero
    json.dumps(summary)  # it is the cost.json body


def test_the_limits_name_both_comparison_limits_and_the_cap():
    assert any("not on entities" in n for n in mcc.LIMITS)
    assert any("lower bound" in n and "comprehension" in n for n in mcc.LIMITS)
    assert any("best-effort" in n for n in mcc.LIMITS) and any("credit limit" in n for n in mcc.LIMITS)
    assert all(len(n) <= guards.RESULTS_MAX_STRING for n in [*mcc.LIMITS, mcc.ZERO_CALLS_CAVEAT, *mcc.RUN_NOTES])


# -- the real run, with its engine-facing parts replaced (no engine, no network, no key) -----------------------------


def _old(kind, calls, warnings=()):
    return {"path": "old", "kind": kind, "calls": calls, "input_tokens": 10 * calls, "output_tokens": calls,
            "calls_without_usage": 0, "comprehension_requests": 0, "wall_seconds": 1.5, "warnings": list(warnings),
            "capped": False}


@pytest.fixture
def fake_run(monkeypatch, tmp_path):
    """``main`` behind the green-light flag, with the two action runners, the smoke step and the tree fingerprint
    patched: no engine import, no network. Returns ``run(smoke) -> (exit code, written cost.json, stdout)``; the file
    goes under ``<tmp>/out/results/control/`` so the benchmark guard's results rule can be run on it."""
    _refuse_sockets(monkeypatch, "the patched real run")
    monkeypatch.setattr(sys, "dont_write_bytecode", sys.dont_write_bytecode)  # run_measurement sets it; restore it
    monkeypatch.setattr(sys, "path", list(sys.path))  # and prepends the engine's src; restore that too
    engine = tmp_path / "engine-checkout"
    (engine / "engine" / "src" / "memento").mkdir(parents=True)
    monkeypatch.setattr(mcc, "tree_fingerprint", lambda root: "unchanged")
    monkeypatch.setattr(mcc, "run_old_action", lambda action, args: _old(action["kind"], 7))
    monkeypatch.setattr(mcc, "run_construction_action", lambda kind, repo: {
        "path": "construction", "kind": kind, "calls": 0, "input_tokens": 0, "output_tokens": 0,
        "calls_without_usage": 0, "comprehension_requests": 0, "wall_seconds": 0.001})
    out = tmp_path / "out" / "results" / "control" / "cost.json"

    def run(smoke, capsys):
        monkeypatch.setattr(mcc, "run_smoke", lambda plan, args: smoke)
        code = mcc.main(["--engine-repo", str(engine), "--out", str(out), mcc.GREEN_LIGHT_FLAG])
        return code, json.loads(out.read_text()), capsys.readouterr().out

    return run, tmp_path / "out"


def test_a_measured_run_leads_its_notes_with_the_limits(fake_run, capsys):
    run, root = fake_run
    with guards.no_chat_calls() as requested:
        code, written, _ = run(_old("MOVE", 6), capsys)
    assert code == 0 and requested == []
    assert written["status"] == "measured"
    assert written["notes"][: len(mcc.LIMITS)] == list(mcc.LIMITS)
    assert written["smoke"]["calls"] == 6 and len(written["actions"]) == 60
    assert guards.benchmark_data_in(root) == []  # a numeric summary: no long string, no benchmark key


@pytest.mark.parametrize(
    "smoke, says",
    [
        (_old("MOVE", 0), ["the smoke MOVE recorded zero chat calls", mcc.ZERO_CALLS_CAVEAT]),
        (_old("MOVE", 2, ["round_failed"]), ["the smoke MOVE ended with round_failed in its subsystem warnings"]),
    ],
)
def test_a_not_runnable_run_carries_the_limits_and_says_why(fake_run, capsys, smoke, says):
    run, root = fake_run
    code, written, stdout = run(smoke, capsys)
    assert code == 4
    assert written["status"] == "old_pipeline_not_runnable"
    assert written["notes"][: len(mcc.LIMITS)] == list(mcc.LIMITS)
    assert written["reasons"] == says
    assert all(reason in stdout for reason in says)  # the status message carries the caveat too
    assert "actions" not in written and "paths" not in written  # no old-path row is made up
    assert guards.benchmark_data_in(root) == []


def test_call_counter_counts_a_recorded_request_list():
    chat = "https://openrouter.ai/api/v1/chat/completions"
    recorded = [
        mcc.RecordedRequest(url=chat, prompt_tokens=100, completion_tokens=20),
        mcc.RecordedRequest(url="https://example.test/v1/kernel/index", prompt_tokens=None, completion_tokens=None),
        mcc.RecordedRequest(url=chat + "/", prompt_tokens=50, completion_tokens=None),
        mcc.RecordedRequest(url=chat, prompt_tokens=7, completion_tokens=3),
    ]
    counted = mcc.count_calls(recorded)
    assert counted["calls"] == 3  # the kernel/index request is not a chat call
    assert counted["input_tokens"] == 157
    assert counted["output_tokens"] == 23
    assert counted["calls_without_usage"] == 1  # one chat call reported no completion tokens


def test_recorder_sees_chat_requests_at_the_httpx_level(monkeypatch):
    """The recorder wraps whatever the transport is at entry. The network layer is replaced by a canned response so the
    test needs no socket."""
    original = httpx.HTTPTransport.handle_request
    assert original.__module__ == "httpx._transports.default"  # httpx's own: no other test's patch is still in place

    def canned(self, request):
        return httpx.Response(200, json={"usage": {"prompt_tokens": 11, "completion_tokens": 4}}, request=request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", canned)
    with mcc.record_requests() as recorded:
        with httpx.Client() as client:
            assert client.post("http://x.test/v1/chat/completions", json={"model": "m"}).json()["usage"]["prompt_tokens"] == 11
            client.post("http://x.test/v1/other", json={})
    assert mcc.count_calls(recorded)["calls"] == 1
    assert mcc.count_calls(recorded)["input_tokens"] == 11
    assert mcc.count_calls(recorded)["output_tokens"] == 4
    assert httpx.HTTPTransport.handle_request is canned  # restored to what it was on entry
    monkeypatch.undo()
    assert httpx.HTTPTransport.handle_request is original


def test_recorder_sees_chat_requests_on_the_async_transport(monkeypatch):
    """The async hook: a canned async transport answers, so no socket is opened; usage is read, a non-chat request is
    recorded but not counted, the cap refuses the next chat request, and the transport is restored on exit."""
    original = httpx.AsyncHTTPTransport.handle_async_request
    assert original.__module__ == "httpx._transports.default"
    sent: list[str] = []

    async def canned(self, request):
        sent.append(request.url.path)
        return httpx.Response(200, json={"usage": {"prompt_tokens": 13, "completion_tokens": 5}}, request=request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", canned)

    async def calls() -> None:
        async with httpx.AsyncClient() as client:
            answer = await client.post("http://x.test/api/v1/chat/completions", json={"model": "m"})
            assert answer.json()["usage"]["completion_tokens"] == 5  # the recorder read the body; the caller still can
            await client.post("http://x.test/v1/kernel/index", json={})
            with pytest.raises(mcc.CallCapExceeded):
                await client.post("http://x.test/api/v1/chat/completions/", json={})

    with mcc.record_requests(max_chat_calls=1) as recorded:
        asyncio.run(calls())
    assert sent == ["/api/v1/chat/completions", "/v1/kernel/index"]  # the capped request was never sent
    counted = mcc.count_calls(recorded)
    assert (counted["calls"], counted["input_tokens"], counted["output_tokens"]) == (1, 13, 5)
    assert len(recorded) == 2
    assert httpx.AsyncHTTPTransport.handle_async_request is canned  # restored to what it was on entry


def test_call_cap_stops_a_runaway_window(monkeypatch):
    monkeypatch.setattr(
        httpx.HTTPTransport, "handle_request", lambda self, request: httpx.Response(200, json={"usage": {}}, request=request)
    )
    with mcc.record_requests(max_chat_calls=2) as recorded:
        with httpx.Client() as client:
            client.post("http://x.test/v1/chat/completions", json={})
            client.post("http://x.test/v1/chat/completions", json={})
            with pytest.raises(mcc.CallCapExceeded):
                client.post("http://x.test/v1/chat/completions", json={})
    assert mcc.count_calls(recorded)["calls"] == 2


def test_engine_checkout_is_never_written_to(tmp_path):
    (tmp_path / "a.txt").write_text("x")
    before = mcc.tree_fingerprint(tmp_path)
    assert before == mcc.tree_fingerprint(tmp_path)
    (tmp_path / "a.txt").write_text("y")
    assert before != mcc.tree_fingerprint(tmp_path)
