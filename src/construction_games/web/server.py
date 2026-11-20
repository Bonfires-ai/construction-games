"""The web page people use to take part: the interview, a participant's own view, and asking the group.

    python -m construction_games.web.server                # http://127.0.0.1:8770, the engine on 9771
    python -m construction_games.web.server --new-token    # one link per topic for a new participant

Routes (a token is 32 hex characters):

    GET  /s/{token}              the interview page
    GET  /api/s/{token}          the session so far
    POST /api/s/{token}/say      one turn: {"text": ...}
    GET  /me/{token}             my view
    GET  /api/me/{token}         the person's view across their sessions
    POST /api/me/{token}/check   the member check: {"answer": "right" | "partly" | "wrong"}
    GET  /ask                    the group page
    POST /api/ask                a question: {"question": ...}

The build is the standard library's ``http.server`` and three static pages beside this module (``interview.html``,
``me.html``, ``ask.html``), each with the shared ``page.css`` and ``page.js`` put inline when the server starts. No
framework, no build step, no request to another origin. Every response carries a Content-Security-Policy; a page's
allows its own inline script and style by their sha256 hashes and nothing else (``csp_for``). The pages put every piece
of text in with ``textContent``.

Tokens. ``data_dir/tokens.json`` maps each token to an opaque person id, a topic and the ids of the sessions begun
through it, the last being the current one (``Tokens``). ``mint`` makes one token per topic for a new participant. An
unknown token, like an unknown route, is a 404 whose body says nothing more. No name, no email, no cookie, no
analytics.

Rules. A request body is capped at ``MAX_BODY`` bytes (413 beyond it, read no further). The request log carries the
route pattern (``/api/s/{token}/say``, never the path, which holds the token), the status and the time taken; an error
is logged by its type alone: never a token, a body or what a person said. ``http.server``'s own request lines are
silenced, since they print the path.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import logging
import os
import re
import secrets
import sys
import tempfile
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlsplit

from construction_games.agent.answer import Answerer
from construction_games.interview.agent import Agent
from construction_games.interview.chat import INTERVIEW_DIR
from construction_games.interview.reader import Reader
from construction_games.interview.schema import TOPICS
from construction_games.seed.build import Grammar

__all__ = ["MAX_BODY", "PORT", "Tokens", "csp_for", "main", "make_server", "mint"]

_log = logging.getLogger(__name__)

#: the page's port (the engine is on ``chat.PORT``, 9771)
PORT = 8770
#: the largest request body read, in bytes
MAX_BODY = 8 * 1024
HERE = Path(__file__).resolve().parent
_TOKEN = re.compile(r"[0-9a-f]{32}")
#: the routes: method, pattern (what the log names) and the path's shape
ROUTES: tuple[tuple[str, str, re.Pattern[str]], ...] = tuple(
    (
        method,
        pattern,
        re.compile(re.escape(pattern).replace(r"\{token\}", "(?P<token>[^/]+)")),
    )
    for method, pattern in (
        ("GET", "/s/{token}"),
        ("GET", "/api/s/{token}"),
        ("POST", "/api/s/{token}/say"),
        ("GET", "/me/{token}"),
        ("GET", "/api/me/{token}"),
        ("POST", "/api/me/{token}/check"),
        ("GET", "/ask"),
        ("POST", "/api/ask"),
    )
)
#: the body of every 404: an unknown token says no more than an unknown route
NOT_FOUND: dict[str, object] = {"error": "not found"}
#: the policy of a response that is not a page
_BARE_CSP = "default-src 'none'; base-uri 'none'; form-action 'none'"

Reply = tuple[int, dict[str, object]]


# -- tokens ----------------------------------------------------------------------------------------------------------


@dataclass
class Entry:
    """What a token names: an opaque person id, a topic, and the sessions begun through it (the last is current)."""

    person: str
    topic: str
    sessions: list[str] = field(default_factory=list)


class Tokens:
    """``tokens.json`` (see the module docstring). Read again when a token is not known, so a link minted while the
    server runs works; written whole and atomically. The caller holds the server's lock."""

    def __init__(self, path: Path) -> None:
        self.path: Path = path
        self._held: dict[str, Entry] = self._load()

    def _load(self) -> dict[str, Entry]:
        if not self.path.exists():
            return {}
        raw = cast(
            dict[str, dict[str, Any]], json.loads(self.path.read_text(encoding="utf-8"))
        )
        return {
            token: Entry(
                str(row["person"]), str(row["topic"]), [str(s) for s in row["sessions"]]
            )
            for token, row in raw.items()
        }

    def entry(self, token: str) -> Entry | None:
        """The token's entry; None for a token that is not 32 hex characters or not in the file."""
        if not _TOKEN.fullmatch(token):
            return None
        if token not in self._held:
            self._held = self._load()
        return self._held.get(token)

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(
            {t: asdict(e) for t, e in self._held.items()}, ensure_ascii=False, indent=1
        )
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=self.path.parent, delete=False, suffix=".tmp"
        ) as handle:
            _ = handle.write(text + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(handle.name, self.path)

    def add(self, entries: dict[str, Entry]) -> None:
        self._held = {**self._load(), **entries}
        self.save()


def mint(data_dir: Path, topics: Sequence[str] = TOPICS) -> dict[str, str]:
    """A new participant: an opaque person id (``p-`` and 8 hex characters, as ``chat.py`` makes one) and one new token
    per topic, written to ``data_dir/tokens.json``; returns each topic's token."""
    person = f"p-{secrets.token_hex(4)}"
    made = {topic: secrets.token_hex(16) for topic in topics}
    Tokens(data_dir / "tokens.json").add(
        {token: Entry(person, topic) for topic, token in made.items()}
    )
    return made


# -- the pages -------------------------------------------------------------------------------------------------------


def csp_for(html: str) -> str:
    """The policy of ``html``: nothing but its own inline scripts and styles, each allowed by its sha256 hash, and
    requests to this origin."""

    def hashes(tag: str) -> str:
        bodies = re.findall(rf"<{tag}[^>]*>(.*?)</{tag}>", html, re.S)
        return " ".join(
            "'sha256-"
            + base64.b64encode(hashlib.sha256(body.encode()).digest()).decode()
            + "'"
            for body in bodies
        )

    return (
        f"default-src 'none'; script-src {hashes('script')}; style-src {hashes('style')}; "
        + "connect-src 'self'; img-src data:; base-uri 'none'; form-action 'none'"
    )


def _page(name: str) -> tuple[bytes, str]:
    """The page ``name`` with the shared style and script put inline, and its policy."""
    html = (
        (HERE / f"{name}.html")
        .read_text(encoding="utf-8")
        .replace("/*@page.css*/", (HERE / "page.css").read_text(encoding="utf-8"))
        .replace("/*@page.js*/", (HERE / "page.js").read_text(encoding="utf-8"))
    )
    return html.encode(), csp_for(html)


# -- the site --------------------------------------------------------------------------------------------------------


class Site:
    """Everything the routes serve, behind one lock (see the module docstring)."""

    def __init__(
        self, data_dir: Path, grammar: Grammar, interviewer: Agent, answerer: Answerer
    ) -> None:
        self.data_dir: Path = data_dir
        self.grammar: Grammar = grammar
        self.interviewer: Agent = interviewer
        self.answerer: Answerer = answerer
        self.reader: Reader = grammar.reader()
        self.tokens: Tokens = Tokens(data_dir / "tokens.json")
        self.pages: dict[str, tuple[bytes, str]] = {
            name: _page(name) for name in ("interview", "me", "ask")
        }

    def close(self) -> None:
        self.reader.close()

    def page(self, name: str, token: str | None) -> tuple[bytes, str] | None:
        """The page ``name``; None for a token it does not know."""
        if token is not None and self.tokens.entry(token) is None:
            return None
        return self.pages[name]

    def api(
        self, pattern: str, token: str | None, body: dict[str, object] | None
    ) -> Reply:
        del pattern, token, body
        return 404, NOT_FOUND


# -- HTTP ------------------------------------------------------------------------------------------------------------


def _route(method: str, path: str) -> tuple[str, str | None] | None:
    for verb, pattern, shape in ROUTES:
        found = shape.fullmatch(path)
        if verb == method and found is not None:
            return pattern, found.groupdict().get("token")
    return None


_PAGES = {"/s/{token}": "interview", "/me/{token}": "me", "/ask": "ask"}


class _Handler(BaseHTTPRequestHandler):
    server_version = "interview"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        del format, args  # http.server's lines carry the path, which holds the token

    def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
        del code, size  # ``_serve`` logs the route pattern instead

    def do_GET(self) -> None:  # noqa: N802
        self._serve("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._serve("POST")

    @property
    def _site(self) -> Site:
        return cast(_Server, self.server).site

    def _serve(self, method: str) -> None:
        started = time.monotonic()
        pattern, status = "(other)", 500
        try:
            found = _route(method, urlsplit(self.path).path)
            if found is None:
                status = self._json(404, NOT_FOUND)
                return
            pattern, token = found
            if pattern in _PAGES:
                page = self._site.page(_PAGES[pattern], token)
                status = (
                    self._json(404, NOT_FOUND)
                    if page is None
                    else self._send(200, page[0], "text/html; charset=utf-8", page[1])
                )
                return
            body: dict[str, object] | None = None
            if method == "POST":
                read = self._body()
                if isinstance(read, int):
                    status = self._json(read, {"error": "the body was refused"})
                    return
                body = read
            status = self._json(*self._site.api(pattern, token, body))
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except (
            Exception
        ) as error:  # the type alone: a message could hold what a person said
            _log.warning("%s %s failed (%s)", method, pattern, type(error).__name__)
            status = self._json(503, {"notice": "Try again in a moment"})
        finally:
            elapsed = round((time.monotonic() - started) * 1000)
            _log.info("%s %s %d %dms", method, pattern, status, elapsed)

    def _body(self) -> dict[str, object] | int:
        """The request's JSON object, or the status that refuses it: 411 with no length, 413 over ``MAX_BODY`` (the body
        is not read, and the connection is closed), 400 when it is not a JSON object."""
        length = self.headers.get("Content-Length")
        if length is None or not length.isdigit():
            self.close_connection = True
            return 411
        if int(length) > MAX_BODY:
            self.close_connection = True
            return 413
        try:
            found = cast(object, json.loads(self.rfile.read(int(length)) or b"null"))
        except ValueError:
            return 400
        return cast(dict[str, object], found) if isinstance(found, dict) else 400

    def _json(self, status: int, payload: dict[str, object]) -> int:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
        return self._send(status, body, "application/json; charset=utf-8", _BARE_CSP)

    def _send(self, status: int, body: bytes, content_type: str, csp: str) -> int:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", csp)
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        _ = self.wfile.write(body)
        return status


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: tuple[str, int], site: Site) -> None:
        self.site: Site = site
        super().__init__(address, _Handler)

    def handle_error(self, request: object, client_address: object) -> None:
        del request, client_address
        _log.warning("a connection failed (%s)", type(sys.exc_info()[1]).__name__)

    def server_close(self) -> None:
        super().server_close()
        self.site.close()


def make_server(
    data_dir: Path,
    grammar: Grammar,
    interviewer: Agent,
    answerer: Answerer,
    host: str = "127.0.0.1",
    port: int = PORT,
) -> ThreadingHTTPServer:
    """The server over ``data_dir`` (tokens, the sessions' logs, the standing ledger, the member checks), reading with
    ``grammar`` (already built: this never starts an engine), interviewing with ``interviewer`` and answering the
    group's questions with ``answerer``. Not yet serving: the caller runs ``serve_forever``."""
    return _Server((host, port), Site(data_dir, grammar, interviewer, answerer))


# -- the entry point -------------------------------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m construction_games.web.server",
        description="Serve the interview, my view and the group page.",
    )
    _ = parser.add_argument(
        "--new-token",
        action="store_true",
        help="print one link per topic for a new participant and stop",
    )
    _ = parser.add_argument("--host", default="127.0.0.1")
    _ = parser.add_argument("--port", type=int, default=PORT)
    return parser


def main(argv: Sequence[str] | None = None, data_dir: Path = INTERVIEW_DIR) -> int:
    args = _parser().parse_args(argv)
    host, port = cast(str, args.host), cast(int, args.port)
    if cast(bool, args.new_token):
        for topic, token in mint(data_dir).items():
            print(f"{topic}: http://{host}:{port}/s/{token}")
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
