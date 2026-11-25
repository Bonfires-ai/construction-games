"""The web page people use to take part: the interview, a participant's own view, and asking the group.

    python -m construction_games.web.server --model ID     # http://127.0.0.1:8770, the engine on 9771
    python -m construction_games.web.server --new-token    # one link per topic for a new participant

``--model`` (an OpenRouter model id; the key from ``OPENROUTER_API_KEY``, checked before the engine starts and never
printed) is required to serve, with one plain line without it: the interviewer is the model's (``ModelAgent``: it
notes through the harness the readings the forms missed, to know where the conversation is) and so is the group's
agent (``roles.ModelAnswerer``: it chooses what to read, then writes the account; ``roles_for``). New sessions are read with the head of the saved grammar
versions, as the latest analysis left it (``head_grammar``; the seed's root when none was saved), with the pairs that
analysis folded for the argument file (``Snapshot.choices``) folded again.

Routes (a token is 32 hex characters):

    GET  /s/{token}              the interview page
    GET  /api/s/{token}          the session so far
    POST /api/s/{token}/say      one turn: {"text": ...}
    POST /api/s/{token}/end      "that's all from me": the session closes
    GET  /me/{token}             my view
    GET  /api/me/{token}         the person's view, session by session
    POST /api/me/{token}/check   the member check of one session's view:
                                 {"topic": ..., "nth": ..., "shown": ...,
                                  "not_quite": [{"line": <place>, "instead": ...}, ...]}
    GET  /ask                    the group page
    POST /api/ask                a question: {"question": ...}
    GET  /api/graph              the graph of the ideas the group holds (``analysis.graph``), from the latest analysis
    GET  /api/map                the map of what the group covered: per topic and state, how many people hold a
                                 reading there (counts only)

The build is the standard library's ``http.server`` and three static pages beside this module (``interview.html``,
``me.html``, ``ask.html``), each with the shared ``page.css`` and ``page.js`` put inline when the server starts. No
framework, no build step, no request to another origin. Every response carries a Content-Security-Policy; a page's
allows its own inline script and style by their sha256 hashes and nothing else (``csp_for``). The pages put every piece
of text in with ``textContent``.

Tokens. ``data_dir/tokens.json`` maps each token to an opaque person id, a topic and the ids of the sessions begun
through it, the last being the current one (``Tokens``). ``mint`` makes one token per topic for a new participant. An
unknown token, like an unknown route, is a 404 whose body says nothing more. No name, no email, no cookie, no
analytics. Under ``data_dir`` the server also keeps each session's input log (``logs/<session>.jsonl``, as ``chat.py``
writes one), and nothing else.

The interview is the conversation and nothing else: a second surface over ``chat.py``'s pieces, a ``Harness`` per
session over its own log, with the grammar's reader and citations, and the interviewer (an ``agent.Agent``) answering
each turn through it. No response of it carries a reading: the person does not see an analysis of themselves while
they talk. The page needs the move behind the interviewer's line (its kind, the person's words it carries), so each
harness is ``_Watched``, which keeps the move ``next()`` gave. A session is begun (the first question logged) by the
first request for it, given again as it stands while it is served, and resumed from its log after a restart (the
thread then holds the person's turns and the move the log waits on: the interviewer's earlier lines are not logged,
and none is made up). It closes when the interviewer has nothing left to ask or the person says they are done
(``/end``); its log holding the close makes it finished: shown as such, never begun again. One begun by an older
version (``OlderLog``) is not continued: its token gets a new session and the page offers to start again. A turn that
could not be read, or an interviewer that is unavailable, ends in a plain notice, never a line in the interviewer's
voice, and the page keeps the person's text. When the interviewer raises after the person's turn was logged, the
session goes on from its log at once (``_after_failure``), so the turn is never sent twice; the thread is kept
whenever a harness is dropped.

My view is how we have understood the person, and it comes after analysis. The server is given the latest analysis
(``analysed``, given to ``make_server``: a callable that gives the snapshot, ``analysis.snapshot``; none unless given;
``main`` reads the data dir's at start). A session still being talked is not on my view at all, nor one an older
version logged. A finished one the analysis has not covered says only that the view will be ready (``ready`` false:
no tree). One it has covered shows its tree as this grammar reads it (``_tree``): one line per statement (two readings
of the same words in one place are one line), each with the words it was read from and the line it hangs from, and
its argument where the analysis kept one for that person's reading (spec 2f: its marks and inner relations in the
person's words; ``_kept``, joined exactly on the person's row in the analysis, ``_rows``, the place and the words,
``_arguments``), and the corrections the person wrote that no reading holds yet, as their own words (``_pending``).
The interview page is sent no argument. Its tree is the member check (``recap.member_check``) while the view is open
for one (``open``: ``recap.due``, one check per showing that changed, against the analysis that covered it): the page
knows which line a person means, so it sends the lines that are not quite their view by their places, each with what
they wrote instead (none: "that is my view"), and gives back the showing it was shown (``shown``: this grammar, that
analysis and the lines it lists). The check is recorded on the session's own log, in one write. ``checked`` is what
the last one said, read from that record: ``kept`` (every line) or ``corrected`` (``_summary``). A session is named by
its topic and its place among the person's sessions on it, never by an id. Asking the group is ``agent.answer.answer``
over the latest analysis's findings and their ground, under the line of when it was made and how many people it covers
(``analysis.snapshot.line``): the server never categorises and builds no category grammar. The map above the group's
question box is the same analysis's counts (``analysis.snapshot.places``): for each topic and state, how many people
hold a reading there, and nothing else.

Rules. One process, one engine, one lock around every route that reads the kernel or writes: two people answering at
once are served in order. A question to the group reads only the snapshot and is answered outside the lock. The
interviewer's turn stays under it: its reply runs the harness's reads and its model's calls in turn, and the reader is
the one engine's. A request body is capped at ``MAX_BODY`` bytes (413 beyond it, read no further). The request
log carries the route pattern (``/api/s/{token}/say``, never the path, which holds the token), the status and the time
taken; an error is logged by its type alone: never a token, a body or what a person said. ``http.server``'s own request
lines are silenced, since they print the path, and its own error answers (``send_error``) carry the same headers as
every response. No page may be framed (``frame-ancestors 'none'``).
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
import signal
import sys
import tempfile
import threading
import time
import uuid
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlsplit

from memory_kernel.runtime.engine import RuntimeEngine, RuntimeEngineError
from memory_kernel.runtime.grammar import GrammarError

from construction_games import roles
from construction_games.agent.answer import AccountFailed, Answerer, answer
from construction_games.agent.harness import FAULT, RecheckFault, argument_row
from construction_games.analysis.graph import group_graph
from construction_games.analysis.snapshot import (
    NOT_ANALYSED,
    OLDER,
    THICK,
    Snapshot,
    line,
    load,
    places,
    renamed,
    spoken,
)
from construction_games.analysis.table import Session
from construction_games.argument.outline import Clause
from construction_games.argument.read import FOLD
from construction_games.growth.replay import cached
from construction_games.growth.replay import sessions as sessions_in
from construction_games.growth.versions import Versions, build_version, root
from construction_games.interview.agent import Agent, ModelAgent
from construction_games.interview.chat import DATA_DIR as ENGINE_DATA
from construction_games.interview.chat import INTERVIEW_DIR
from construction_games.interview.chat import PORT as ENGINE_PORT
from construction_games.interview.harness import Harness, Move, OlderLog
from construction_games.interview.kernel_shims import ENGINE_TIMEOUT_S
from construction_games.interview.log import Event, InputLog, Line
from construction_games.interview.policy import FAILED_LINE, UNAVAILABLE_LINE
from construction_games.interview.reader import EngineUnavailable, Reader
from construction_games.interview.recap import (
    CheckRefused,
    corrections,
    due,
    layout,
    line_of,
    lines,
    member_check,
    parents,
    showings,
)
from construction_games.interview.schema import STATES, TOPICS
from construction_games.interview.state import (
    ReadFn,
    SessionState,
    closed,
    failed_turns,
    fold,
    paired,
    records,
)
from construction_games.seed.build import Grammar, refused_file
from construction_games.seed.model import SEED_FILE, Seed, load_seed
from construction_games.seed.texts import SeedError
from construction_games.usage import Billed, Tally, figures

__all__ = [
    "MAX_BODY",
    "PORT",
    "TRY_AGAIN",
    "Tokens",
    "csp_for",
    "main",
    "make_server",
    "mint",
]

_log = logging.getLogger(__name__)

#: the page's port (the engine is on ``chat.PORT``, 9771)
PORT = 8770
#: the largest request body read, in bytes
MAX_BODY = 8 * 1024
#: the questions a session asks on its topic before the interviewer closes it (the meaning's included); a session
#: closes earlier when no place is left to ask about
BUDGET = 8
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
        ("POST", "/api/s/{token}/end"),
        ("GET", "/me/{token}"),
        ("GET", "/api/me/{token}"),
        ("POST", "/api/me/{token}/check"),
        ("GET", "/ask"),
        ("POST", "/api/ask"),
        ("GET", "/api/map"),
        ("GET", "/api/graph"),
    )
)
#: the body of every 404: an unknown token says no more than an unknown route
NOT_FOUND: dict[str, object] = {"error": "not found"}
#: what the page says when the interviewer (or anything behind a route) is unavailable: a plain notice, never a line
#: in the interviewer's voice
TRY_AGAIN = "Try again in a moment"
#: the sha256 sources of the style text a vendored library inserts at run time, allowed on every page's ``style-src``:
#: Rough Notation's ``@keyframes rough-notation-dash { to { stroke-dashoffset: 0; } }``, which its first annotation
#: adds to the head (a test holds each hash to the text as the vendored file gives it)
VENDOR_STYLE_HASHES: tuple[str, ...] = (
    "'sha256-a2IHEXu1qFG5AB5vTDZCiFizZFFc0ZNcwdq6s6vt3Og='",
)
#: a page's marker of a file beside this module put inline in its place: ``/*@page.css*/``, ``/*@vendor/NAME.js*/``
_MARKER = re.compile(r"/\*@([\w./-]+)\*/")
#: the policy of a response that is not a page
_BARE_CSP = (
    "default-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)

Reply = tuple[int, dict[str, object]]
#: gives the latest analysis (``analysis.snapshot``), or None while nothing has been analysed
Analysed = Callable[[], Snapshot | None]


# -- tokens ----------------------------------------------------------------------------------------------------------


@dataclass
class Entry:
    """What a token names: an opaque person id, a topic, and the sessions begun through it (the last is current)."""

    person: str
    topic: str
    sessions: list[str] = field(default_factory=list)


class Tokens:
    """``tokens.json`` (see the module docstring). Read again when a token is not known, so a link minted while the
    server runs works, and before every write, so the server never drops one; written whole and atomically. The
    caller holds the server's lock (two processes writing in the same instant are not guarded)."""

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
        """Write the file: what it holds now (tokens minted elsewhere since it was read), with this one's entries over
        it."""
        self._held = {**self._load(), **self._held}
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
        self._held = {**self._held, **entries}
        self.save()

    def current(self, entry: Entry) -> str:
        """The id of ``entry``'s current session, a new one (``s-`` and 12 hex characters, as ``chat.py`` makes one)
        when none was begun yet."""
        return entry.sessions[-1] if entry.sessions else self.renew(entry)

    def renew(self, entry: Entry) -> str:
        """A new current session for ``entry``; the earlier ones stay listed (they are the person's too)."""
        entry.sessions.append(f"s-{uuid.uuid4().hex[:12]}")
        self.save()
        return entry.sessions[-1]

    def sessions_of(self, person: str) -> list[tuple[str, int, str]]:
        """Every session begun by ``person``, as ``(topic, nth, session id)``, token by token in the file's order;
        ``nth`` is the session's place among those begun through its token, which never changes (sessions are only
        added), so a topic and it name a session to the person's page without its id."""
        return [
            (entry.topic, nth, session)
            for entry in self._load().values()
            if entry.person == person
            for nth, session in enumerate(entry.sessions)
        ]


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
    """The policy of ``html``: nothing but its own inline scripts and styles, each allowed by its sha256 hash (the
    exact text between the tags, which is what the browser hashes, a ``type="module"`` script's as a classic one's),
    the styles a vendored library inserts (``VENDOR_STYLE_HASHES``), and requests to this origin."""

    def hashes(tag: str) -> str:
        bodies = re.findall(rf"<{tag}[^>]*>(.*?)</{tag}>", html, re.S)
        return " ".join(
            "'sha256-"
            + base64.b64encode(hashlib.sha256(body.encode()).digest()).decode()
            + "'"
            for body in bodies
        )

    styles = " ".join((hashes("style"), *VENDOR_STYLE_HASHES))
    return (
        f"default-src 'none'; script-src {hashes('script')}; style-src {styles}; "
        + "connect-src 'self'; img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    )


def _inline(name: str) -> str:
    """The text of the file ``name`` beside this module; a vendored ES module's global line (``NAME.global.js``, the
    file's binding put on ``window``) follows it when there is one, so the file itself stays as its package ships it.
    A missing file raises ``FileNotFoundError``."""
    text = (HERE / name).read_text(encoding="utf-8")
    exposed = HERE / f"{name.removesuffix('.js')}.global.js"
    if not name.endswith(".js") or not exposed.exists():
        return text
    return (
        text
        + ("" if text.endswith("\n") else "\n")
        + exposed.read_text(encoding="utf-8")
    )


def _filled(html: str) -> str:
    """``html`` with every marker (``/*@NAME*/``) replaced by the text of ``NAME`` beside this module (``_inline``), in
    one pass: text put in is not read for markers again. A marker naming a file that is not there raises
    ``FileNotFoundError``, when the server starts and not in a browser."""
    return _MARKER.sub(lambda found: _inline(found.group(1)), html)


def _page(name: str) -> tuple[bytes, str]:
    """The page ``name`` with the shared style and script, and the vendored libraries it names, put inline, and its
    policy."""
    html = _filled((HERE / f"{name}.html").read_text(encoding="utf-8"))
    return html.encode(), csp_for(html)


# -- the site --------------------------------------------------------------------------------------------------------


class _Watched(Harness):
    """A session's harness that keeps the move ``next()`` gave last. The page shows a move's kind and the words it
    carries, which the interviewer's reply (its line, a string) does not hold; nothing else changes."""

    move: Move | None = None

    def next(self, choice: int | None = None) -> Move:
        self.move = super().next(choice)
        return self.move


@dataclass
class _Live:
    """A session being served: its harness, the thread as the page shows it, the last move and the notice the last
    request ended with (a turn that could not be read, an interviewer that is unavailable)."""

    harness: _Watched
    thread: list[dict[str, object]]
    move: Move | None = None
    notice: str | None = None


def _said(events: Sequence[Event]) -> list[dict[str, object]]:
    """The person's turns of the interview on the log, as the thread shows them: those up to the close (what they
    wrote at a member check afterwards is no turn of it), without the ones that could not be read (they were sent
    again)."""
    failed = failed_turns(events)
    end = next((event.seq for event in events if event.kind == "closed"), None)
    return [
        {"who": "you", "text": event.text}
        for event in events
        if event.kind == "said"
        and event.text
        and event.seq not in failed
        and (end is None or event.seq < end)
    ]


def _tree(
    state: SessionState,
    listed: Sequence[Line],
    said: dict[int, str],
    argued: Mapping[Line, dict[str, object]],
) -> list[dict[str, object]]:
    """A person's view of a session: its lines (``listed``, ``recap.lines``: one per statement that counts, the
    reading that stands for it, in the tree's order, which is the order the member check names them by), each with its
    state, the person's own words, its depth (``recap.layout``), the place of the line it hangs from in the graph
    (``parent``: ``recap.parents``, None for the topic) and the words behind it: the turn it was read from (``said``,
    each turn's text by its ``seq``); then its statement's argument (``argued``, ``_arguments``), only for a line that
    has one, so a line with none is as it was. No status, no label, no link target (the agent gives one unchecked)."""
    tree: list[dict[str, object]] = []
    for one, depth, parent in zip(
        listed, layout(state, listed), parents(state, listed), strict=True
    ):
        row: dict[str, object] = {
            "state": one[0],
            "words": one[3],
            "depth": depth,
            "parent": parent,
            "said": said.get(one[2], ""),
        }
        if one in argued:
            row["argument"] = argued[one]
        tree.append(row)
    return tree


#: a counted statement as an analysis's readings name it: the person's row (``row-<n>``), the topic, the state and the
#: words as the person wrote them
Worded = tuple[str, str, str, str]


def _kept(snapshot: Snapshot | None) -> dict[Worded, Clause]:
    """The argument the latest analysis kept for each counted statement, by its person's row, topic, state and words as
    written (``Snapshot.readings``, which name no session and no key). Where one person has readings of the same words
    at one place (two sessions on a topic) kept with different arguments, none is taken: which is whose is not known."""
    found: dict[Worded, Clause | None] = {}
    for reading in snapshot.readings if snapshot is not None else ():
        at = (reading.row, reading.topic, reading.state, reading.words)
        found[at] = (
            reading.argument
            if found.get(at, reading.argument) == reading.argument
            else None
        )
    return {at: clause for at, clause in found.items() if clause is not None}


def _rows(data_dir: Path, covered: Iterable[str]) -> dict[str, str]:
    """The row each person of an analysis is named by in its readings, by person id: ``row-<n>``, n the place of the
    person's id among the sorted ids of the sessions the analysis covered (``covered``), each session's person the one
    its first event names (``analysis.snapshot.renamed`` over ``table.sessions_of``). Worked out as the analysis read
    them, from every session logged under ``data_dir/logs`` (``study._sessions``), never from the tokens, which hold no
    session begun outside them (``chat.py``): one such session would shift the numbering and join one person's lines to
    another's readings. {} when a covered session is not logged there or a log does not read (the numbering cannot be
    known, so no line is joined; one WARNING says why, in counts and types only)."""
    logged: dict[str, tuple[Event, ...]] = {}
    try:
        for path in sorted((data_dir / "logs").glob("*.jsonl")):
            logged.update(sessions_in(InputLog(path)))
    except (OSError, ValueError) as error:
        _log.warning("my view joins no argument (a log does not read: %s)", type(error).__name__)  # fmt: skip
        return {}
    held = {sid: logged.get(sid, ()) for sid in covered}
    missing = sum(1 for events in held.values() if not events)
    if missing:
        _log.warning(
            "my view joins no argument (%d covered %s not logged)",
            missing,
            "session is" if missing == 1 else "sessions are",
        )
        return {}
    named = renamed(
        {
            sid: Session(events[0].person, SessionState(), events=())
            for sid, events in held.items()
        }
    )
    return {held[sid][0].person: session.row for sid, session in named.items()}


def _arguments(
    state: SessionState,
    events: Sequence[Event],
    kept: Mapping[Worded, Clause],
    row: str | None,
) -> dict[Line, dict[str, object]]:
    """The argument of each line of a session's view whose statement has one kept (``kept``, ``_kept``) that is not
    bare, as a page is sent it (``agent.harness.argument_row``). A line's statement is joined exactly: the session's
    person by their row in the analysis (``row``, ``_rows``; None: not known, nothing is joined), its place, and its
    words as the analysis kept them (``analysis.snapshot.spoken``: the span it stands on in its turn, as the person
    wrote it). A line with no reading of that person's in the snapshot has none, whoever else said the same words."""
    if row is None or not kept:
        return {}
    alone = {"": Session(row, state, events=tuple(events))}
    out: dict[Line, dict[str, object]] = {}
    for _, _, (topic, kind), fill, words in spoken(alone):
        shown = argument_row(kept.get((row, topic, kind, words)))
        if shown is not None:
            out[line_of(fill)] = shown
    return out


def _named(listed: Sequence[Line]) -> str:
    """A short name of the lines ``listed`` (a hash of their identities' parts, in order): the lines a showing's
    places name. No id of anything."""
    held = json.dumps(listed, ensure_ascii=False).encode()
    return hashlib.sha256(held).hexdigest()[:16]


def _summary(events: Sequence[Event]) -> str | None:
    """What the session's last member check said, from its record: ``kept`` (that is my view: every line) or
    ``corrected`` (some line was not quite right); None when none was given."""
    answered = showings(events)
    if not answered:
        return None
    recorded = records(events)
    turn = next(t for t, move in paired(events)[0].items() if move is answered[-1])
    return "kept" if recorded[turn].reply == "yes" else "corrected"


def _pending(events: Sequence[Event], state: SessionState) -> list[dict[str, object]]:
    """The corrections the person wrote at a member check that no reading holds yet (``recap.corrections``), so that
    they do not vanish from their view: the line's state, the words it replaced and the person's own words. The next
    analysis reads them."""
    return [
        {"state": asked.state or "", "words": asked.text or "", "instead": said.text}
        for asked, said, read in corrections(events, state)
        if not read
    ]


def _older(events: Sequence[Event]) -> bool:
    """Whether a session's log holds a ``reflected`` event: an older version's, left out everywhere."""
    return any(event.kind == "reflected" for event in events)


def _not_quite(body: dict[str, object]) -> tuple[list[int], dict[int, str]] | None:
    """The member check's body: ``{"not_quite": [{"line": <place>, "instead": <the person's words, or "">}, …]}``, an
    empty list for "that is my view"; as the places rejected and the corrections given; None when it is not that."""
    given = body.get("not_quite")
    if not isinstance(given, list):
        return None
    rejected: list[int] = []
    corrections: dict[int, str] = {}
    for item in cast(list[object], given):
        if not isinstance(item, dict):
            return None
        row = cast(dict[str, object], item)
        at, instead = row.get("line"), row.get("instead", "")
        if type(at) is not int or not isinstance(instead, str):
            return None
        rejected.append(at)
        if instead.strip():
            corrections[at] = instead.strip()
    return rejected, corrections


def _shown(topic: str, **given: object) -> dict[str, object]:
    """What the interview page is given for a session on ``topic``: these fields, ``given`` set over their defaults."""
    view: dict[str, object] = {
        "topic": topic,
        "thread": [],
        "notice": None,
        "finished": False,
        "changed": False,
    }
    return {**view, **given}


class Site:
    """Everything the routes serve, behind one lock (see the module docstring)."""

    def __init__(
        self,
        data_dir: Path,
        grammar: Grammar,
        interviewer: Agent,
        answerer: Answerer,
        analysed: Analysed,
        tally: Tally | None = None,
    ) -> None:
        self.tally: Tally | None = (
            tally  # what the model requests used, counted (``usage``)
        )
        self.data_dir: Path = data_dir
        self.grammar: Grammar = grammar
        self.interviewer: Agent = interviewer
        self.answerer: Answerer = answerer
        self.analysed: Analysed = analysed
        self.reader: Reader = grammar.reader()
        self.read: ReadFn = cached(self.reader.read)
        self.tokens: Tokens = Tokens(data_dir / "tokens.json")
        self.lock: threading.Lock = threading.Lock()
        self.live: dict[str, _Live] = {}
        # the thread of a session whose harness was dropped, kept for the one that serves it next
        self.kept: dict[str, list[dict[str, object]]] = {}
        self.pages: dict[str, tuple[bytes, str]] = {
            name: _page(name) for name in ("interview", "me", "ask")
        }

    @contextmanager
    def metered(self, what: str) -> Iterator[None]:
        """Logs, when the block ends, one line of the figures the model requests inside it used (``what``: an
        interview turn, a group question): requests, tokens in and out, dollars; never a word of them."""
        if self.tally is None:
            yield
            return
        with self.tally.counting() as used:
            try:
                yield
            finally:
                _log.info("%s used %s", what, figures(used))

    def close(self) -> None:
        self.reader.close()

    def page(self, name: str, token: str | None) -> tuple[bytes, str] | None:
        """The page ``name``; None for a token it does not know."""
        with self.lock:
            if token is not None and self.tokens.entry(token) is None:
                return None
        return self.pages[name]

    def api(
        self, pattern: str, token: str | None, body: dict[str, object] | None
    ) -> Reply:
        """The JSON route ``pattern``, under the one lock: every kernel read, every turn and every write is served in
        order. A question to the group is not: it reads the latest analysis alone (no engine, no write), so its
        answerer's model call holds no one up. The map of what the group covered is not either: it reads the latest
        analysis alone."""
        if pattern == "/api/ask":
            return self.ask(body or {})
        if pattern == "/api/map":
            return self.places()
        if pattern == "/api/graph":
            return self.graph()
        with self.lock:
            entry = self.tokens.entry(token) if token is not None else None
            if token is not None and entry is None:
                return 404, NOT_FOUND
            if pattern == "/api/s/{token}" and entry is not None:
                return self.session(entry)
            if pattern == "/api/s/{token}/say" and entry is not None:
                return self.say(entry, body or {})
            if pattern == "/api/s/{token}/end" and entry is not None:
                return self.end(entry)
            if pattern == "/api/me/{token}" and entry is not None:
                return self.mine(entry)
            if pattern == "/api/me/{token}/check" and entry is not None:
                return self.check(entry, body or {})
            return 404, NOT_FOUND

    # -- the group ---------------------------------------------------------------------------------------------------

    def ask(self, body: dict[str, object]) -> Reply:
        """The group agent's answer to a question (``agent.answer``) from the latest analysis (``analysis.snapshot``:
        its findings and their ground, read under the grammar it names), as plain JSON: the account and the records
        under it (503 and the plain "try again" notice when the agent gave no account, never records alone; with no
        findings at all, no records); a withheld answer is its fixed message alone. Every answer carries ``analysed``, the plain line of when that analysis was made and
        how many people it covers; with no analysis, that line alone (``NOT_ANALYSED``). Under each record it carries
        the readings that record counts, each the kind of its place, the person's words and the sentiment; no
        pseudonym, person id, row id, token or session id is in it (``agent.answer``). The server never categorises:
        the analysis did."""
        question = body.get("question")
        if not isinstance(question, str) or not question.strip():
            return 400, {"error": "no question was asked"}
        snapshot = self.analysed()
        if snapshot is None:
            return 200, {"analysed": line(None)}
        read = replace(self.grammar, hash=snapshot.grammar)
        ground = snapshot.ground()
        try:
            with self.metered("group question"):
                given = answer(
                    question, list(snapshot.findings), read, self.answerer, ground
                )
        except RecheckFault:
            return 200, {"withheld": FAULT, "analysed": line(snapshot)}
        except AccountFailed:  # the reason is logged by ``agent.answer``, as counts
            return 503, {"notice": TRY_AGAIN}
        return 200, {
            **cast(dict[str, object], asdict(given)),
            "analysed": line(snapshot),
        }

    def places(self) -> Reply:
        """The map of what the group covered, from the latest analysis (``analysis.snapshot.places``): the topics, the
        states, and for each topic and state how many people hold a reading there, with the people a place needs to
        be thick (``THICK``). Counts only: no pseudonym, person id, row id, token, session id or word of anyone. With
        no analysis, the notice the page says elsewhere (``NOT_ANALYSED``)."""
        snapshot = self.analysed()
        if snapshot is None:
            return 200, {"notice": NOT_ANALYSED}
        return 200, {
            "topics": list(TOPICS),
            "states": list(STATES),
            "people": places(snapshot),
            "thick": THICK,
        }

    def graph(self) -> Reply:
        """The graph of the ideas the group holds, from the latest analysis alone (``analysis.graph.group_graph``): its
        nodes with their labels, holders and what was said, the edges between them, what was said with no category and
        how many people spoke on each topic. No pseudonym, person id, row id, token, session id or category id is in
        it. With no analysis, the notice the page says elsewhere (``NOT_ANALYSED``)."""
        snapshot = self.analysed()
        if snapshot is None:
            return 200, {"notice": NOT_ANALYSED}
        return 200, group_graph(snapshot)

    # -- my view -----------------------------------------------------------------------------------------------------

    def _covered(self) -> Mapping[str, int]:
        """The sessions the latest analysis covered, each with the last ``seq`` of it that analysis read."""
        snapshot = self.analysed()
        return snapshot.sessions if snapshot is not None else {}

    def _shown(self, since: int, listed: Sequence[Line]) -> str:
        """What names the tree a person is shown of a session: the grammar that read it, the analysis that covered it
        (``since``, the last ``seq`` of the session it read) and the lines it lists (``listed``, ``_named``). A member
        check gives it back: an analysis can change a tree under the same grammar, and the places of another tree (a
        page given its view before a statement appeared once included) name other lines."""
        return f"{self.reader.grammar}:{since}:{_named(listed)}"

    def mine(self, entry: Entry) -> Reply:
        """The person's view (any of their tokens names them): per finished session, its topic and its place among
        their sessions on it, and whether the latest analysis has covered it (``ready``). When it has: its tree as this
        grammar reads it, each line with the words behind it; the corrections no reading holds yet (``_pending``); the
        showing (``shown``: ``_shown``, which a member check gives back); whether its member check can be given now
        (``open``: ``recap.due``, against that analysis); and what the last one said (``checked``: ``_summary``). A
        line whose statement that analysis kept an argument for carries it (``_arguments``, spec 2f). A session still
        being talked is not listed, nor one an older version logged (left out everywhere)."""
        snapshot = self.analysed()
        covered: Mapping[str, int] = snapshot.sessions if snapshot is not None else {}
        kept = _kept(snapshot)
        rows = _rows(self.data_dir, covered) if kept else {}
        sessions: list[dict[str, object]] = []
        for topic, nth, session in self.tokens.sessions_of(entry.person):
            events = self._events(session)
            if not closed(events) or _older(events):
                continue
            row: dict[str, object] = {"topic": topic, "nth": nth, "ready": False}
            if session in covered:
                since = covered[session]
                state = self._replayed(events)
                listed = lines(state, events)
                said = {e.seq: e.text or "" for e in events if e.kind == "said"}
                row = {
                    **row,
                    "ready": True,
                    "lines": _tree(
                        state,
                        listed,
                        said,
                        _arguments(state, events, kept, rows.get(events[0].person)),
                    ),
                    "pending": _pending(events, state),
                    "shown": self._shown(since, listed),
                    "open": due(events, listed, since),
                    "checked": _summary(events),
                }
            sessions.append(row)
        return 200, {"sessions": sessions}

    def check(self, entry: Entry, body: dict[str, object]) -> Reply:
        """The member check of one of the person's sessions (``recap.member_check``), named by its topic and place
        (``mine``): the lines the person says are not quite their view, by their places in the tree, each with what
        they wrote instead; none is "that is my view". Recorded on the session's log, in one write, with nothing else
        kept. 404 for a session that is not theirs; 409, with nothing logged, when the latest analysis has not covered
        the session, the tree they were shown is not this one (``shown``: the places would name other lines), the view
        is not open for a check (``recap.due``), or a place is not a line of it; 503, with nothing logged, when the
        engine cannot read it now or the write fails (the check given again is then the whole of it)."""
        given = _not_quite(body)
        topic, nth = body.get("topic"), body.get("nth")
        if given is None or not isinstance(topic, str) or type(nth) is not int:
            return 400, {"error": "the member check was not understood"}
        session = next(
            (
                held
                for name, at, held in self.tokens.sessions_of(entry.person)
                if (name, at) == (topic, nth)
            ),
            None,
        )
        if session is None:
            return 404, NOT_FOUND
        covered = self._covered()
        if session not in covered:
            return 409, {"error": "this view cannot be checked now"}
        try:
            events = self._events(session)
            listed = lines(self._replayed(events), events)
            if body.get("shown") != self._shown(covered[session], listed):
                return 409, {"error": "this view cannot be checked now"}
            member_check(
                self._log(session), session, self.reader, *given, covered[session]
            )
        except CheckRefused:
            return 409, {"error": "this view cannot be checked now"}
        except (EngineUnavailable, OSError) as error:
            _log.warning("a member check was not taken (%s)", type(error).__name__)
            return 503, {"notice": TRY_AGAIN}
        return 200, {"checked": _summary(self._events(session))}

    # -- the interview -----------------------------------------------------------------------------------------------

    def _log(self, session: str) -> InputLog:
        return InputLog(self.data_dir / "logs" / f"{session}.jsonl")

    def _events(self, session: str) -> list[Event]:
        return sorted(self._log(session).events(session), key=lambda event: event.seq)

    def _replayed(self, events: Sequence[Event]) -> SessionState:
        """The fold of a session's logged events under this grammar; empty for a log an older version wrote."""
        if not events:
            return SessionState()
        try:
            return fold(events, self.read, events[0].topic)
        except ValueError:
            return SessionState()

    def session(self, entry: Entry) -> Reply:
        """The session so far: begun (the first question asked and logged) when it has not been, given again as it
        stands when it is being served, resumed from its log otherwise; shown as finished once its log holds the
        close."""
        session = self.tokens.current(entry)
        live = self._serving(entry, session)
        if not isinstance(live, _Live):
            return live
        return 200, self._served(entry, live)

    def _serving(self, entry: Entry, session: str) -> _Live | Reply:
        """The session being served, begun when it is not yet (``_begin``); for a finished one, the reply that shows it
        as finished."""
        events = self._events(session)
        if closed(events):
            return 200, self._finished(entry, session, events)
        live = self.live.get(session)
        if live is None:
            return self._begin(entry, session, events)
        live.notice = None  # a notice answers the request that met it, not a later one
        return live

    def say(self, entry: Entry, body: dict[str, object]) -> Reply:
        """One turn of the person's: the interviewer's reply to it, with the thread. 409 once the session is
        finished."""
        text = body.get("text")
        if not isinstance(text, str) or not text.strip():
            return 400, {"error": "nothing was said"}
        session = self.tokens.current(entry)
        live = self._serving(entry, session)
        if not isinstance(live, _Live):
            return (409 if live[1].get("finished") else live[0]), live[1]
        live.harness.move = None
        before = self._events(session)
        try:
            with self.metered("interview turn"):
                line = self.interviewer.reply(live.harness, text)
        except (
            Exception
        ) as error:  # the type alone: the message could hold what the person said
            _log.warning("the interviewer is unavailable (%s)", type(error).__name__)
            return self._after_failure(entry, session, live, before, text)
        _ = self._heard(live, line, text)
        return 200, self._served(entry, live)

    def _after_failure(
        self, entry: Entry, session: str, live: _Live, before: list[Event], text: str
    ) -> Reply:
        """The interviewer raised while it answered ``text``. Nothing logged: the same harness serves the person's
        resend. Their turn logged and not marked failed: the session goes on from its log at once (its next move,
        given by a new harness), so the turn is never sent, or logged, twice. Anything else: the harness is dropped
        and the next request begins the session again from its log. The thread is kept in every case."""
        after = self._events(session)
        if after == before:
            return 503, {"notice": TRY_AGAIN}
        _ = self.live.pop(session, None)
        failed = failed_turns(after)
        logged = [e for e in after[len(before) :] if e.kind == "said"]
        if not any(e.seq not in failed for e in logged):
            self.kept[session] = live.thread
            return 503, {"notice": TRY_AGAIN}
        thread: list[dict[str, object]] = [*live.thread, {"who": "you", "text": text}]
        begun = self._begin(entry, session, after, thread)
        if not isinstance(begun, _Live):
            return begun
        return 200, self._served(entry, begun)

    def end(self, entry: Entry) -> Reply:
        """The person says that is all from them: the session closes with the closing line (``Harness.end``). A session
        already finished is shown as it is."""
        session = self.tokens.current(entry)
        live = self._serving(entry, session)
        if not isinstance(live, _Live):
            return live
        move = live.harness.end()
        live.thread.append(
            {"who": "interviewer", "kind": move.kind, "text": move.text, "quote": None}
        )
        live.move = move
        return 200, self._served(entry, live)

    def _begin(
        self,
        entry: Entry,
        session: str,
        events: list[Event],
        thread: list[dict[str, object]] | None = None,
    ) -> _Live | Reply:
        """The session served from now on: a harness over its log, started by the interviewer (which asks the first
        question, or gives the move the log still waits on again), its thread the one given or kept (else the
        person's turns on the log). A session begun by an older version is not continued: the token gets a new
        session, and the page offers to start again."""
        if thread is None:
            thread = self.kept.pop(session, None)
        harness = _Watched(
            entry.person,
            entry.topic,
            self.reader,
            self._log(session),
            session=session,
            budget=BUDGET,
            cited=self.grammar.cite,
        )
        try:
            with self.metered("interview turn"):
                line = self.interviewer.reply(harness, None)
        except OlderLog:
            _ = self.tokens.renew(entry)  # nothing of it is logged until it is begun
            return 200, _shown(entry.topic, changed=True)
        except Exception as error:
            _log.warning("the interviewer is unavailable (%s)", type(error).__name__)
            if thread is not None:
                self.kept[session] = thread
            return 503, {"notice": TRY_AGAIN}
        live = _Live(harness, thread if thread is not None else _said(events))
        if not self._heard(live, line, None):
            self.kept[session] = (
                live.thread
            )  # it could not begin now: begun again on the next request
            return 503, {"notice": TRY_AGAIN}
        self.live[session] = live
        return live

    def _heard(self, live: _Live, line: str, text: str | None) -> bool:
        """Put the person's ``text`` and the interviewer's ``line`` in the thread, unless the move is the failure line
        or the unavailable close: then only the notice says so (the page keeps the person's text in its box)."""
        move = live.harness.move
        if move is None or move.kind == "failed" or move.text == UNAVAILABLE_LINE:
            live.notice = (
                FAILED_LINE if move is not None and move.kind == "failed" else TRY_AGAIN
            )
            return False
        if text is not None:
            live.thread.append({"who": "you", "text": text})
        live.thread.append(
            {"who": "interviewer", "kind": move.kind, "text": line, "quote": move.quote}
        )
        live.move, live.notice = move, None
        return True

    def _served(self, entry: Entry, live: _Live) -> dict[str, object]:
        move = live.move
        return _shown(
            entry.topic,
            thread=live.thread,
            notice=live.notice,
            finished=move is not None and move.kind == "close",
        )

    def _finished(
        self, entry: Entry, session: str, events: list[Event]
    ) -> dict[str, object]:
        """A finished session: its thread (the person's turns alone after a restart: the interviewer's words are not
        logged)."""
        live = self.live.get(session)
        return _shown(
            entry.topic,
            thread=live.thread if live is not None else _said(events),
            finished=True,
        )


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

    def send_error(
        self, code: int, message: str | None = None, explain: str | None = None
    ) -> None:
        """What ``http.server`` answers itself (a method with no handler, a malformed request line, a path too long),
        with the same headers as every response and a body that holds nothing of the request (its message can quote
        the request line, which holds the token)."""
        del message, explain
        self.close_connection = True
        if self.request_version == "HTTP/0.9":
            # a request line too broken to name a version is answered with headers all the same
            self.request_version = "HTTP/1.0"
        body = json.dumps({"error": "the request was refused"}).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", _BARE_CSP)
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD" and code >= 200 and code not in (204, 304):
            _ = self.wfile.write(body)
        _log.info("(refused) %d", code)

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
    analysed: Analysed = lambda: None,
    tally: Tally | None = None,
) -> ThreadingHTTPServer:
    """The server over ``data_dir`` (tokens, the sessions' logs), reading with ``grammar`` (already built: this never
    starts an engine), interviewing with ``interviewer`` and answering the group's questions with ``answerer``.
    ``analysed`` gives, each time it is called, the latest analysis (``analysis.snapshot``; None unless given): the
    group's questions are answered from it, and my view shows a session's tree and takes its member check only once
    it has covered the session. Not yet serving: the caller runs ``serve_forever``."""
    return _Server(
        (host, port),
        Site(data_dir, grammar, interviewer, answerer, analysed, tally),
    )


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
    _ = parser.add_argument(
        "--model",
        help="an OpenRouter model id for the interviewer and the group's agent (needs OPENROUTER_API_KEY); "
        + "required to serve",
    )
    return parser


def roles_for(model: str, key: str, seed: Seed) -> tuple[Agent, Answerer, Billed]:
    """The interviewer and the group's answerer: ``ModelAgent`` (whose map is the seed's categories; it notes through
    the harness what the forms missed) and ``roles.ModelAnswerer`` (which also chooses what to read), on one
    OpenRouter client (returned, to close). There is no model-less mode: the agent is the interface."""
    on = roles.client(key)
    return ModelAgent(model, on, seed.categories), roles.ModelAnswerer(model, on), on


def head_grammar(data_dir: Path, seed: Seed, engine: RuntimeEngine) -> Grammar:
    """The grammar new sessions are read with: the head of the saved versions (``data_dir/versions``, as the latest
    analysis left it), or the seed's root when none was saved, built on ``engine``, with the latest analysis's pairs
    folded into it (``Snapshot.choices``, ``Grammar.entrench``: spec 2d, every build folds the kept picks) when that
    analysis argued under the argument file the build installed (``Snapshot.argument``'s hash is the grammar's) and
    folded them by the current rule (``Snapshot.fold`` is ``argument.read.FOLD``). No analysis, one of an older version,
    one under another file, one folded by another rule (the next analysis folds again) or with no pair: nothing is
    folded. ``argument.json`` is not read. Raises what ``build_version`` and ``Grammar.entrench`` raise."""
    head = Versions(data_dir / "versions").head() or root(seed)
    grammar = build_version(seed, head, engine)
    try:
        analysed = load(data_dir)
    except ValueError:  # an older version's: nothing to fold
        analysed = None
    if (
        analysed is not None
        and analysed.argument is not None
        and grammar.argument is not None
        and analysed.argument.sha256 == grammar.argument
        and analysed.fold == FOLD
        and analysed.choices
    ):
        grammar.entrench(analysed.choices)
    return grammar


def _terminate(signum: int, frame: object) -> None:
    """SIGTERM stops the server as Ctrl-C does, so the ``finally`` blocks of ``main`` stop the engine."""
    raise KeyboardInterrupt


def main(argv: Sequence[str] | None = None, data_dir: Path = INTERVIEW_DIR) -> int:
    """``--new-token``: one link per topic for a new participant. Otherwise serve: with ``--model``, its key checked
    first (``OPENROUTER_API_KEY``, never printed); the head grammar version (``head_grammar``) built on the engine
    (port ``chat.PORT``, data dir ``chat.DATA_DIR``), the parser model pinned as ``chat.py`` pins it; the latest
    analysis read once (``analysis.snapshot``: the analysis cannot run while this does, as the engine's port is in
    use); the interviewer and the answerer (``roles_for``). The server is closed, then the engine stopped, then the
    client closed, in nested ``finally`` blocks."""
    args = _parser().parse_args(argv)
    _ = signal.signal(signal.SIGTERM, _terminate)
    host, port = cast(str, args.host), cast(int, args.port)
    if cast(bool, args.new_token):
        for topic, token in mint(data_dir).items():
            print(f"{topic}: http://{host}:{port}/s/{token}")
        return 0
    model = cast(str | None, args.model)
    if not model:
        print("--model is required: the agent is the interface.", file=sys.stderr)
        return 2
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        print(
            "--model needs OPENROUTER_API_KEY in the environment, and it is not set.",
            file=sys.stderr,
        )
        return 2
    try:
        seed = load_seed(SEED_FILE)
    except SeedError as exc:
        print(f"the seed was not loaded: {exc}", file=sys.stderr)
        return 2
    _ = os.environ.setdefault("MK_TURN_SPACY_MODEL", "en_core_web_sm")
    _ = os.environ.setdefault("HF_HUB_OFFLINE", "1")
    # the request log (this module's INFO lines), why an account's paragraphs were dropped (``agent.answer``'s INFO
    # lines: counts and fixed reasons, no text) and every library's warnings; no other library's INFO, which this
    # module's rules do not cover
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    _log.setLevel(logging.INFO)
    logging.getLogger("construction_games.agent.answer").setLevel(logging.INFO)
    # the kernel's warnings can quote a slot's text (a person's words): errors only
    logging.getLogger("memory_kernel").setLevel(logging.ERROR)
    interviewer, answerer, on = roles_for(model, key, seed)
    engine = RuntimeEngine(
        ENGINE_PORT,
        ENGINE_DATA,
        out=data_dir / "engine",
        request_timeout=ENGINE_TIMEOUT_S,
    )
    server: ThreadingHTTPServer | None = None
    try:
        try:
            grammar = head_grammar(data_dir, seed, engine)
        except RuntimeEngineError as exc:
            print(f"the runtime engine did not start: {exc}", file=sys.stderr)
            return 1
        except GrammarError as exc:
            # a refused argument file: its problems counted, never shown
            print(refused_file(exc), file=sys.stderr)
            return 2
        if (
            grammar.refused
        ):  # a grown form's text can hold a person's words: a count only
            print(f"the kernel refused {len(grammar.refused)} forms", file=sys.stderr)
        try:
            snapshot = load(data_dir)
        except (
            ValueError
        ):  # an older version's: said plainly, and served without (``NOT_ANALYSED``)
            print(OLDER, file=sys.stderr)
            snapshot = None
        server = make_server(
            data_dir,
            grammar,
            interviewer,
            answerer,
            host,
            port,
            analysed=lambda: snapshot,
            tally=on.tally,
        )
        print(f"serving http://{host}:{port}/ask", file=sys.stderr)
        print(line(snapshot), file=sys.stderr)
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        try:
            if server is not None:
                server.server_close()
        finally:
            try:
                _ = engine.stop()  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
            finally:
                on.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
