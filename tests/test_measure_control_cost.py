"""The control-cost measurement script: prepared, not run. Nothing here calls a paid API or starts the game engine."""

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


def test_plan_mode_makes_no_network_call(monkeypatch, capsys):
    def refuse(self, *args, **kwargs):
        raise AssertionError("plan mode opened a socket")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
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


def test_run_summary_notes_carry_both_limits():
    assert any("not on entities" in n for n in mcc.LIMITS)
    assert any("lower bound" in n and "comprehension" in n for n in mcc.LIMITS)
    # run_measurement puts LIMITS first in summary["notes"]; check the source line so no live run is needed
    assert 'summary["notes"] = [*LIMITS' in SCRIPT.read_text()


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
