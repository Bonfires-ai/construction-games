"""The guards every experiment runs under: no benchmark data in the public tree, no chat call in the write path.

Every benchmark-shaped file here is SYNTHETIC: invented keys' values and filler text, never benchmark content."""

import asyncio
import http.server
import json
import subprocess
import threading
from pathlib import Path

import httpx
import pytest

from construction_games import guards

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_SUFFIXES = [".json", ".jsonl", ".csv", ".tsv", ".yaml", ".yml"]
MARKERS = [
    '"dia_id"',
    '"session_1_date_time"',
    '"sample_id": "conv-',
    '"groundTruth"',
    '"questionId": "conv-',
    '"hypothesis"',
    '"searchResults"',
]
#: the shape of a per-conversation run report of the benchmark harness, with invented ids and filler text
REPORT_SHAPED = {
    "runId": "invented-run-001",
    "evaluations": [
        {
            "questionId": "conv-00-q1",
            "question": "What colour is the invented kettle?",
            "groundTruth": "filler answer",
            "hypothesis": "filler guess",
            "searchResults": [{"content": "filler line one"}, {"content": "filler line two"}],
            "label": "correct",
            "score": 1,
        }
    ],
}
GENERATION_URLS = [
    "https://openrouter.ai/api/v1/chat/completions",
    "https://api.openai.com/v1/responses",
    "https://api.openai.com/v1/completions",
    "https://api.anthropic.com/v1/messages",
]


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


def test_the_module_checks_the_markers_listed_here():
    assert list(guards.MARKERS) == MARKERS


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


@pytest.mark.parametrize("marker", ['"questionId":"conv-', '"questionId" :  "conv-', '"sample_id":"conv-'])
def test_a_marker_is_found_whatever_the_spacing_around_its_colon(tmp_path, marker):
    (tmp_path / "min.json").write_text("{" + marker + '00-q1"}')
    assert guards.benchmark_data_in(tmp_path) == [tmp_path / "min.json"]


@pytest.mark.parametrize("indent", [None, 2])
@pytest.mark.parametrize("where", ["report.json", "copied/run-7/report.json", "results/locomo/report.json"])
def test_a_copied_harness_report_is_found_anywhere(tmp_path, where, indent):
    path = tmp_path / where
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(REPORT_SHAPED, indent=indent))
    assert guards.benchmark_data_in(tmp_path) == [path]


def test_a_harness_report_without_conversation_ids_is_still_found(tmp_path):
    report = json.loads(json.dumps(REPORT_SHAPED))
    report["evaluations"][0]["questionId"] = "q-1"  # its other keys still give it away
    (tmp_path / "report.json").write_text(json.dumps(report))
    assert guards.benchmark_data_in(tmp_path) == [tmp_path / "report.json"]


# -- what may live under results/ ------------------------------------------------------------------------------------


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


@pytest.mark.parametrize(
    "body",
    [
        {"note": "x" * (guards.RESULTS_MAX_STRING + 1)},
        {"rows": [{"id": 1, "text": "filler " * 40}]},
        {"k" * (guards.RESULTS_MAX_STRING + 1): 1},
    ],
)
def test_a_long_string_or_key_under_results_is_found(tmp_path, body):
    path = _write(tmp_path, "results/locomo/summary.json", json.dumps(body))
    assert guards.benchmark_data_in(tmp_path) == [path]


def test_strings_up_to_the_limit_under_results_pass(tmp_path):
    body = {"note": "x" * guards.RESULTS_MAX_STRING, "n": 1540, "ok": True, "none": None, "rows": [[0.5, 1, "a"]]}
    _write(tmp_path, "results/locomo/summary.json", json.dumps(body))
    assert guards.benchmark_data_in(tmp_path) == []


@pytest.mark.parametrize("rel, text", [("results/table.csv", "1,2\n3,4\n"), ("results/broken.json", "{"),
                                       ("results/run.log", "done"), ("results/rows.jsonl", '{"a": 1}\n{"a": 2}\n')])
def test_a_file_under_results_that_is_not_json_or_prose_is_found(tmp_path, rel, text):
    path = _write(tmp_path, rel, text)
    assert guards.benchmark_data_in(tmp_path) == [path]


def test_prose_and_the_placeholder_under_results_pass(tmp_path):
    _write(tmp_path, "results/notes.md", "A long paragraph of filler prose. " * 40)
    _write(tmp_path, "results/control/.gitkeep", "")
    assert guards.benchmark_data_in(tmp_path) == []


def test_a_long_string_outside_results_is_not_rule_three(tmp_path):
    _write(tmp_path, "data/notes.json", json.dumps({"note": "x" * 1000}))
    assert guards.benchmark_data_in(tmp_path) == []


def test_scanning_results_itself_in_a_work_tree_applies_the_results_rule(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    path = _write(tmp_path, "results/locomo/summary.json", json.dumps({"note": "x" * 500}))
    assert guards.benchmark_data_in(tmp_path / "results") == [path]


def test_the_committed_results_pass():
    committed = sorted(REPO_ROOT.glob("results/locomo/run-*.json"))
    assert [p.name for p in committed] == ["run-a.json", "run-b.json"]
    assert not set(committed) & set(guards.benchmark_data_in(REPO_ROOT))
    assert guards.benchmark_data_in(REPO_ROOT / "results") == []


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


@pytest.mark.parametrize("path", ["/api/alpha/decisions", "/v1/embeddings", "/v1/messages/count_tokens", "/v1/models"])
def test_a_request_that_only_contains_a_generation_path_goes_through(local_server, path):
    """The match is on the path's ending: the Jev decisions route, embeddings and a path that merely continues past a
    generation endpoint are not refused."""
    with guards.no_chat_calls() as requested:
        with httpx.Client(trust_env=False) as client:
            assert client.post(f"{local_server}{path}", json={}).status_code == 200
    assert requested == [f"{local_server}{path}"]


@pytest.mark.parametrize("url", GENERATION_URLS + [u + "/" for u in GENERATION_URLS])
def test_every_generation_endpoint_is_refused(url):
    with guards.no_chat_calls() as requested:
        with pytest.raises(guards.ChatCallInWritePath):
            httpx.post(url, json={})
    assert requested == [url]


@pytest.mark.parametrize("url", GENERATION_URLS)
def test_every_generation_endpoint_is_refused_on_the_async_transport(url):
    async def call() -> None:
        async with httpx.AsyncClient() as client:
            await client.post(url, json={})

    with guards.no_chat_calls():
        with pytest.raises(guards.ChatCallInWritePath):
            asyncio.run(call())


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
