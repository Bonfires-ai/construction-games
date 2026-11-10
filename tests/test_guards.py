"""The guards every experiment runs under: no benchmark data in the public tree, no chat call in the write path."""

import asyncio
import http.server
import subprocess
import threading
from pathlib import Path

import httpx
import pytest

from construction_games import guards

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_SUFFIXES = [".json", ".jsonl", ".csv", ".tsv", ".yaml", ".yml"]
MARKERS = ['"dia_id"', '"session_1_date_time"', '"sample_id": "conv-']


def test_no_benchmark_data():
    assert guards.benchmark_data_in(REPO_ROOT) == []


def test_benchmark_data_is_found(tmp_path):
    (tmp_path / "x.json").write_text('{"dia_id": "D1:3"}')
    assert guards.benchmark_data_in(tmp_path) == [tmp_path / "x.json"]


def test_write_path_makes_no_chat_call():
    with pytest.raises(guards.ChatCallInWritePath):
        with guards.no_chat_calls():
            httpx.post("https://openrouter.ai/api/v1/chat/completions", json={})


# -- what benchmark_data_in looks at ---------------------------------------------------------------------------------


@pytest.mark.parametrize("marker", MARKERS)
@pytest.mark.parametrize("suffix", DATA_SUFFIXES)
def test_every_marker_is_found_in_every_data_file(tmp_path, marker, suffix):
    path = tmp_path / "nested" / f"sample{suffix}"
    path.parent.mkdir()
    path.write_text(f"prefix {marker} suffix")
    assert guards.benchmark_data_in(tmp_path) == [path]


@pytest.mark.parametrize("name", ["locomo10.json", "locomo.json", "LoCoMo_conv.json"])
def test_a_locomo_file_is_found_by_its_name_alone(tmp_path, name):
    path = tmp_path / "deep" / "er" / name
    path.parent.mkdir(parents=True)
    path.write_text("{}")
    assert guards.benchmark_data_in(tmp_path) == [path]


@pytest.mark.parametrize("name", ["notes.md", "guards.py", "paper.tex", "plan.txt"])
def test_a_marker_in_prose_or_code_outside_results_is_not_flagged(tmp_path, name):
    (tmp_path / name).write_text(f"the guard looks for {MARKERS[0]} and {MARKERS[2]}")
    assert guards.benchmark_data_in(tmp_path) == []


@pytest.mark.parametrize("name", ["table.md", "run.log", "sub/figure.tex", "no-suffix"])
def test_every_file_under_results_is_checked(tmp_path, name):
    path = tmp_path / "results" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"row {MARKERS[1]} row")
    assert guards.benchmark_data_in(tmp_path) == [path]


def test_a_clean_data_file_is_not_flagged(tmp_path):
    (tmp_path / "scores.json").write_text('{"f1": 0.86, "session": 1}')
    (tmp_path / "results").mkdir()
    (tmp_path / "results" / "headline.json").write_text('{"accuracy": 0.86}')
    assert guards.benchmark_data_in(tmp_path) == []


def test_the_superpowers_ledger_and_git_store_are_skipped(tmp_path):
    for skipped in (".superpowers/sdd/rows.json", ".git/objects/locomo10.json", "sub/.git/x.json"):
        path = tmp_path / skipped
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(MARKERS[0])
    assert guards.benchmark_data_in(tmp_path) == []


def test_git_ignored_paths_are_skipped(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("cache/\n*.local.json\n")
    for ignored in ("cache/locomo10.json", "cache/rows.json", "scratch.local.json"):
        path = tmp_path / ignored
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(MARKERS[0])
    kept = tmp_path / "kept.json"
    kept.write_text(MARKERS[0])
    assert guards.benchmark_data_in(tmp_path) == [kept]


def test_findings_are_sorted(tmp_path):
    for name in ("b.json", "a.json", "results/c.md"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(MARKERS[0])
    assert guards.benchmark_data_in(tmp_path) == sorted(guards.benchmark_data_in(tmp_path))
    assert len(guards.benchmark_data_in(tmp_path)) == 3


# -- what no_chat_calls lets through ---------------------------------------------------------------------------------


@pytest.fixture
def local_server():
    """An HTTP server on loopback that answers every POST with 200: a request that passes the guard reaches it."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


def test_a_non_chat_request_is_recorded_and_goes_through(local_server):
    with guards.no_chat_calls() as requested:
        with httpx.Client(trust_env=False) as client:
            response = client.post(f"{local_server}/v1/embeddings", json={})
    assert response.status_code == 200 and response.text == "ok"
    assert requested == [f"{local_server}/v1/embeddings"]


def test_a_refused_chat_call_is_recorded_before_it_is_sent():
    url = "https://openrouter.ai/api/v1/chat/completions"
    with guards.no_chat_calls() as requested:
        with pytest.raises(guards.ChatCallInWritePath, match="chat/completions"):
            httpx.post(url, json={})
    assert requested == [url]


def test_an_async_chat_call_is_refused():
    async def call() -> None:
        async with httpx.AsyncClient() as client:
            await client.post("https://example.invalid/api/v1/chat/completions/", json={})

    with guards.no_chat_calls() as requested:
        with pytest.raises(guards.ChatCallInWritePath):
            asyncio.run(call())
    assert requested == ["https://example.invalid/api/v1/chat/completions/"]


def test_the_transport_is_restored_on_exit():
    sync_send = httpx.HTTPTransport.handle_request
    async_send = httpx.AsyncHTTPTransport.handle_async_request
    with pytest.raises(guards.ChatCallInWritePath):
        with guards.no_chat_calls():
            assert httpx.HTTPTransport.handle_request is not sync_send
            httpx.post("https://openrouter.ai/api/v1/chat/completions", json={})
    assert httpx.HTTPTransport.handle_request is sync_send
    assert httpx.AsyncHTTPTransport.handle_async_request is async_send
