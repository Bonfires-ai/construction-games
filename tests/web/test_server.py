"""The web page over plain HTTP, against a server on an ephemeral port: the interview, a participant's own view and
asking the group, with their rules (tokens, the CSP, the body cap, the request log). The grammar is a fake over the
interview tests' invented sentences (``tests/interview/test_harness.py``): no engine starts and no model is called;
the interviewer is the template agent (no model) unless a test gives another, and the answerer is a fake."""

from __future__ import annotations

import base64
import hashlib
import http.client
import json
import logging
import re
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pytest

from construction_games.agent.harness import Brief, Draft
from construction_games.interview.agent import Agent, TemplateAgent
from construction_games.interview.reader import Reader
from construction_games.interview.schema import TOPICS
from construction_games.seed.build import Grammar
from construction_games.web.server import main, make_server, mint
from tests.interview.test_harness import FakeReader

#: a sentence that must never reach a log line
SECRET = "Zqx the orchard keeps its own counsel."


class PageReader(FakeReader):
    """The interview tests' fake reader, which the server closes when it stops."""

    closed: bool = False

    def close(self) -> None:
        self.closed = True


@dataclass
class FakeGrammar(Grammar):
    """A grammar whose reader is the fake (no runtime is touched)."""

    fake: PageReader | None = None

    def reader(self) -> Reader:
        assert self.fake is not None
        return self.fake  # pyright: ignore[reportReturnType]


def fake_grammar() -> FakeGrammar:
    return FakeGrammar(
        hash="g-fake",
        runtime=None,  # pyright: ignore[reportArgumentType]
        cited={},
        refused=[],
        terms=(),
        categories={},
        fake=PageReader(),
    )


class Silent:
    """An answerer that counts the times it is asked and writes nothing."""

    def __init__(self) -> None:
        self.asked: int = 0

    def write(self, brief: Brief) -> list[Draft]:
        del brief
        self.asked += 1
        return []


class Site:
    """The server over ``data`` on an ephemeral port, serving in a thread."""

    def __init__(
        self, data: Path, interviewer: Agent | None = None, answerer: Any = None
    ) -> None:
        self.data: Path = data
        self.grammar: FakeGrammar = fake_grammar()
        self.answerer: Any = answerer if answerer is not None else Silent()
        self.server = make_server(
            data,
            self.grammar,
            interviewer if interviewer is not None else TemplateAgent(),
            self.answerer,
            port=0,
        )
        self.port: int = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def request(
        self, method: str, path: str, body: bytes | None = None
    ) -> tuple[int, dict[str, str], str]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        connection.request(method, path, body=body)
        reply = connection.getresponse()
        text = reply.read().decode()
        connection.close()
        return reply.status, {k.lower(): v for k, v in reply.getheaders()}, text

    def get(self, path: str) -> tuple[int, Any]:
        status, _, text = self.request("GET", path)
        return status, json.loads(text)

    def post(self, path: str, payload: object) -> tuple[int, Any]:
        status, _, text = self.request("POST", path, json.dumps(payload).encode())
        return status, json.loads(text)


@pytest.fixture
def site(tmp_path: Path) -> Iterator[Site]:
    running = Site(tmp_path / "data")
    yield running
    running.stop()


def tokens_of(data: Path) -> dict[str, dict[str, Any]]:
    return cast(
        dict[str, dict[str, Any]],
        json.loads((data / "tokens.json").read_text(encoding="utf-8")),
    )


# -- tokens ----------------------------------------------------------------------------------------------------------


def test_a_new_participant_gets_one_link_per_topic(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    assert main(["--new-token"], data_dir=tmp_path) == 0
    printed = capsys.readouterr().out.split()
    links = [word for word in printed if word.startswith("http://")]
    assert len(links) == len(TOPICS)
    held = tokens_of(tmp_path)
    found = {link.rsplit("/", 1)[1] for link in links}
    assert found == set(held)
    assert all(re.fullmatch(r"[0-9a-f]{32}", token) for token in found)
    assert sorted(entry["topic"] for entry in held.values()) == sorted(TOPICS)
    (person,) = {entry["person"] for entry in held.values()}
    assert re.fullmatch(r"p-[0-9a-f]{8}", person)
    assert person not in " ".join(printed)  # the opaque id stays in the file
    assert all(entry["sessions"] == [] for entry in held.values())
    assert main(["--new-token"], data_dir=tmp_path) == 0  # a second participant
    assert len({e["person"] for e in tokens_of(tmp_path).values()}) == 2


def test_an_unknown_token_is_404_with_no_detail(site: Site):
    known = mint(site.data)["decentralization"]
    nowhere = site.request("GET", "/nowhere")
    assert nowhere[0] == 404
    for token in ("0" * 32, "not-a-token", known.upper(), known + "0"):
        for method, path, body in (
            ("GET", f"/s/{token}", None),
            ("GET", f"/api/s/{token}", None),
            ("POST", f"/api/s/{token}/say", b'{"text": "hello"}'),
            ("GET", f"/me/{token}", None),
            ("GET", f"/api/me/{token}", None),
            ("POST", f"/api/me/{token}/check", b'{"answer": "right"}'),
        ):
            status, _, text = site.request(method, path, body)
            assert (status, text) == (404, nowhere[2]), (method, path)
    assert not (site.data / "logs").exists()  # nothing was begun


def test_a_link_minted_while_the_server_runs_works(site: Site):
    _ = site.request(
        "GET", "/ask"
    )  # the server is up and has read tokens.json (none yet)
    token = mint(site.data)["ethereum"]
    status, headers, _ = site.request("GET", f"/s/{token}")
    assert status == 200
    assert headers["content-type"].startswith("text/html")


# -- the rules -------------------------------------------------------------------------------------------------------


def _sha256(body: str) -> str:
    return (
        "'sha256-"
        + base64.b64encode(hashlib.sha256(body.encode()).digest()).decode()
        + "'"
    )


def test_every_page_carries_a_csp_holding_a_hash_of_each_inline_script_and_style(
    site: Site,
):
    token = mint(site.data)["cosmolocalism"]
    for path in (f"/s/{token}", f"/me/{token}", "/ask"):
        status, headers, html = site.request("GET", path)
        assert status == 200, path
        csp = headers["content-security-policy"]
        assert "default-src 'none'" in csp
        assert "unsafe-inline" not in csp and "unsafe-eval" not in csp
        assert "connect-src 'self'" in csp
        scripts = re.findall(r"<script[^>]*>(.*?)</script>", html, re.S)
        styles = re.findall(r"<style[^>]*>(.*?)</style>", html, re.S)
        assert scripts and styles, path
        script_src = re.search(r"script-src ([^;]*)", csp)
        style_src = re.search(r"style-src ([^;]*)", csp)
        assert script_src is not None and style_src is not None
        assert {_sha256(body) for body in scripts} == set(script_src.group(1).split())
        assert {_sha256(body) for body in styles} == set(style_src.group(1).split())
        assert not re.search(r"\sstyle=", html), path  # no inline style attribute
        assert not re.search(r"\son[a-z]+=", html), path  # no inline handler
        assert not re.search(r"(src|href)=\"(https?:)?//", html), (
            path
        )  # nothing from another origin


def test_every_response_carries_a_csp(site: Site):
    token = mint(site.data)["ethereum"]
    for method, path, body in (
        ("GET", "/nowhere", None),
        ("GET", f"/api/me/{token}", None),
        ("POST", "/api/ask", b'{"question": "what is the weather"}'),
    ):
        _, headers, _ = site.request(method, path, body)
        assert "default-src 'none'" in headers["content-security-policy"], path
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["cache-control"] == "no-store"


def test_a_body_over_8_kb_is_413(site: Site):
    token = mint(site.data)["ethereum"]
    for path in (f"/api/s/{token}/say", "/api/ask", f"/api/me/{token}/check"):
        body = json.dumps({"text": "x" * 9000}).encode()
        status, _, _ = site.request("POST", path, body)
        assert status == 413, path
    assert not (site.data / "logs").exists()


def test_the_log_holds_the_route_status_and_timing_and_no_token_or_body(
    site: Site, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
):
    token = mint(site.data)["decentralization"]
    with caplog.at_level(logging.DEBUG):
        _ = site.request("GET", f"/s/{token}")
        _ = site.request(
            "POST", f"/api/s/{'0' * 32}/say", json.dumps({"text": SECRET}).encode()
        )
        _ = site.request("POST", "/api/ask", json.dumps({"question": SECRET}).encode())
        _ = site.request("GET", f"/nowhere/{token}")
    said = caplog.text + capfd.readouterr().err
    assert re.search(r"GET /s/\{token\} 200 \d+ms", said)
    assert re.search(r"POST /api/s/\{token\}/say 404 \d+ms", said)
    assert re.search(r"GET \(other\) 404 \d+ms", said)
    assert token not in said and "0" * 32 not in said
    assert "Zqx" not in said and "orchard" not in said
