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
import signal
import socket
import tempfile
import threading
import time
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, cast

import pytest

from construction_games.agent.answer import COUNTED
from construction_games.agent.harness import (
    FAULT,
    Brief,
    Draft,
    RecheckFault,
    argument_row,
)
from construction_games.analysis.categories import categorise, seed_categories
from construction_games.analysis import snapshot as snapshots
from construction_games.analysis.snapshot import NOT_ANALYSED, Snapshot, line, make
from construction_games.analysis.table import sessions_of
from construction_games.argument.outline import Clause, Mark, Relation, bare
from construction_games.growth.batch import _ungraded  # pyright: ignore[reportPrivateUsage]
from construction_games.growth.replay import replay, sessions
from construction_games.interview.agent import Agent, TemplateAgent
from construction_games.interview.harness import Harness
from construction_games.interview.log import Event, InputLog
from construction_games.interview.policy import CLOSING_LINE, FAILED_LINE
from construction_games.interview.reader import Reader
from construction_games.interview.schema import STATES, TOPICS
from construction_games.interview.state import Read, fold
from construction_games.seed.build import Grammar
from construction_games.seed.model import Seed
from construction_games import study
from construction_games.usage import Tally
from construction_games.web import server
from construction_games.web.server import TRY_AGAIN, main, make_server, mint
from tests.interview.test_harness import (
    BECAUSE,
    HOLD,
    MEANING,
    TOPIC,
    UNREAD,
    FakeReader,
    effect,
    read_of,
)

#: a sentence that must never reach a log line
SECRET = "Zqx the orchard keeps its own counsel."
#: another person's meaning of decentralization
OWN_MEANING = "Decentralization means a shared ledger."
#: a meaning whose words hold curly double quotes
QUOTED_MEANING = "Decentralization means “no owner” at all."
#: a correction the fake grammar reads as a position on decentralization
COSTLY = "Decentralization is too costly."
#: a correction no form reads
FINE = "It is fine for us."
#: a meaning read twice, the inner words and the whole clause: one statement, the whole clause standing for it
TWO_READINGS = "Decentralization means nobody owns the network."
STANDING, RIVAL = "nobody owns the network", "nobody owns"
#: the reads the page tests add to the interview tests' table
EXTRA: dict[str, list[Read]] = {
    "": [],  # as the real reader reads a turn with no words
    TWO_READINGS: [
        read_of(
            TWO_READINGS,
            effect("mean", "it", RIVAL, TWO_READINGS),
            effect("mean", "it", STANDING, TWO_READINGS),
        )
    ],
    OWN_MEANING: [
        read_of(OWN_MEANING, effect("mean", "it", "a shared ledger", OWN_MEANING))
    ],
    QUOTED_MEANING: [
        read_of(
            QUOTED_MEANING, effect("mean", "it", "“no owner” at all", QUOTED_MEANING)
        )
    ],
    COSTLY: [read_of(COSTLY, effect("hold", "decentralization", "too costly", COSTLY))],
}
#: a position whose argument an analysis kept (spec 2f): a hedge, a modal and a negation on it, a condition inside it
#: with a modal of its own; the grammar's words are lowercase, the person's are as written
ARGUED_WORDS = "I think it would not hold if one company could change the rules"
ARGUED = ARGUED_WORDS + "."
EXTRA[ARGUED] = [
    read_of(ARGUED, effect("hold", "decentralization", ARGUED_WORDS, ARGUED))
]
ARGUED_CLAUSE = Clause(
    ARGUED_WORDS,
    (Mark("hedge", "i think"), Mark("modal", "would"), Mark("negation", "not")),
    (
        Relation(
            "condition",
            "if",
            Clause("one company could change the rules", (Mark("modal", "could"),), ()),
        ),
    ),
)
#: what a page is sent of it: the person's own words, "not" for the negation, negations first; no id, no score
ARGUED_ROW = {
    "marks": [
        {"kind": "negation", "word": "not"},
        {"kind": "modal", "word": "would"},
        {"kind": "hedge", "word": "I think"},
    ],
    "relations": [
        {
            "kind": "condition",
            "word": "if",
            "words": "one company could change the rules",
            "marks": [{"kind": "modal", "word": "could"}],
            "relations": [],
        }
    ],
}


class PageReader(FakeReader):
    """The interview tests' fake reader with ``EXTRA``, which the server closes when it stops."""

    closed: bool = False

    def read(self, text: str, asked: tuple[str, str] | None = None) -> list[Read]:
        found = super().read(
            text, asked
        )  # records the call; raises while ``fail`` or ``error`` is set
        extra = EXTRA.get(text)
        return list(extra) if extra is not None else found

    def read_fn(self, text: str, asked: tuple[str, str] | None) -> list[Read]:
        found = EXTRA.get(text)
        return list(found) if found is not None else super().read_fn(text, asked)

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
    """An answerer that counts the times it is asked and writes one fixed paragraph on the first record."""

    def __init__(self) -> None:
        self.asked: int = 0

    def write(self, brief: Brief) -> list[Draft]:
        del brief
        self.asked += 1
        return [Draft("A fixed paragraph.", ("r1",))]


class Failing:
    """An answerer whose model fails."""

    def write(self, brief: Brief) -> list[Draft]:
        del brief
        raise RuntimeError("zqx")


class Mute:
    """An answerer that writes nothing."""

    def write(self, brief: Brief) -> list[Draft]:
        del brief
        return []


#: when the tests' analyses were made
MADE = "2026-11-20T10:04:31+00:00"
#: the fake grammar's seed: no category, no term
NO_SEED = Seed((), (), ())


class Everyone(dict[str, int]):
    """Every session, as an analysis that read none of it covers it: what the analysis has covered, in the tests that
    are not about it."""

    def __contains__(self, session: object) -> bool:
        return True

    def __missing__(self, session: str) -> int:
        return 0


def covering(sessions: Mapping[str, int]) -> Snapshot:
    """An analysis that covered ``sessions`` (each with the last ``seq`` of it read) and found nothing."""
    empty = make({}, lambda fill, topic: None, NO_SEED, seed_categories(NO_SEED), made=MADE, grammar="g-fake")  # fmt: skip
    return replace(empty, sessions=sessions)


def analysed(site: "Site") -> Snapshot:
    """An analysis of every session logged under the site's data dir, as ``study analyse`` makes one but with no
    engine: replayed under the fake grammar, each reading categorised by the categories its form carries (none
    here), the session read up to its last event."""
    read = site.grammar.fake.read_fn  # pyright: ignore[reportOptionalMemberAccess]
    replays = {
        sid: replay(events, read)
        for path in sorted((site.data / "logs").glob("*.jsonl"))
        for sid, events in sessions(InputLog(path)).items()
    }
    return make(
        sessions_of(replays),
        lambda fill, topic: categorise(fill, topic, site.grammar),
        NO_SEED,
        seed_categories(NO_SEED),
        made=MADE,
        grammar=site.grammar.hash,
        covered={sid: found.events[-1].seq for sid, found in replays.items()},
    )


class Site:
    """The server over ``data`` on an ephemeral port, serving in a thread. ``analysed`` is the latest analysis the
    server is given: one that covers every session, until a test sets another (or None)."""

    def __init__(
        self,
        data: Path,
        interviewer: Agent | None = None,
        answerer: Any = None,
        tally: Tally | None = None,
    ) -> None:
        self.data: Path = data
        self.grammar: FakeGrammar = fake_grammar()
        self.answerer: Any = answerer if answerer is not None else Silent()
        self.analysed: Snapshot | None = covering(Everyone())
        self.server = make_server(
            data,
            self.grammar,
            interviewer if interviewer is not None else TemplateAgent(),
            self.answerer,
            port=0,
            analysed=lambda: self.analysed,
            tally=tally,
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


def events_of(data: Path, token: str) -> list[Event]:
    """The events of the token's current session, from its own log."""
    session = cast(str, tokens_of(data)[token]["sessions"][-1])
    return InputLog(data / "logs" / f"{session}.jsonl").events(session)


def begun(site: Site, topic: str = "decentralization") -> str:
    """A new participant's token for ``topic``, its session begun (the first question asked)."""
    token = mint(site.data)[topic]
    status, _ = site.get(f"/api/s/{token}")
    assert status == 200
    return token


def say(site: Site, token: str, text: str) -> dict[str, Any]:
    status, view = site.post(f"/api/s/{token}/say", {"text": text})
    assert status == 200, view
    return cast(dict[str, Any], view)


class Watchful:
    """The template agent, counting how many replies run at once (a short pause in each widens the window)."""

    def __init__(self) -> None:
        self.inner: TemplateAgent = TemplateAgent()
        self.running: int = 0
        self.most: int = 0
        self.lock: threading.Lock = threading.Lock()

    def reply(self, harness: Harness, person_text: str | None) -> str:
        with self.lock:
            self.running += 1
            self.most = max(self.most, self.running)
        try:
            time.sleep(0.05)
            return self.inner.reply(harness, person_text)
        finally:
            with self.lock:
                self.running -= 1


class Unavailable:
    """An interviewer whose model cannot be reached once the person speaks: it raises, with private words in its
    error."""

    def reply(self, harness: Harness, person_text: str | None) -> str:
        if person_text is not None:
            raise RuntimeError(SECRET)
        return TemplateAgent().reply(harness, person_text)


class FailsOnce:
    """The template agent, which fails once on ``text``: before the turn is logged, or (``after``) once the harness has
    logged and read it."""

    def __init__(self, text: str, after: bool) -> None:
        self.text: str = text
        self.after: bool = after
        self.failed: bool = False

    def reply(self, harness: Harness, person_text: str | None) -> str:
        if person_text == self.text and not self.failed:
            self.failed = True
            if self.after:
                _ = harness.turn(self.text)
            raise RuntimeError(SECRET)
        return TemplateAgent().reply(harness, person_text)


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


def test_main_makes_sigterm_stop_the_server_as_ctrl_c_does(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    installed: dict[int, Any] = {}
    monkeypatch.setattr(
        signal, "signal", lambda number, handler: installed.update({number: handler})
    )
    assert main(["--new-token"], data_dir=tmp_path) == 0
    with pytest.raises(KeyboardInterrupt):
        installed[signal.SIGTERM](signal.SIGTERM, None)


#: a key that must never be printed or logged
KEY = "sk-or-test-0123456789abcdef"


class NoEngine:
    """An engine that cannot start: the command reports it and stops."""

    def __init__(self, *args: object, **kwargs: object) -> None:
        del args, kwargs

    def __getattr__(self, name: str) -> Any:
        from memory_kernel.runtime.engine import RuntimeEngineError

        raise RuntimeEngineError("no engine in this test")

    def stop(self) -> None:
        return None


def test_the_server_needs_the_key_for_a_model_and_never_prints_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
):
    """``--model`` names the OpenRouter model of every role; its key comes from ``OPENROUTER_API_KEY``, checked
    before the engine starts and never printed."""
    started: list[object] = []
    monkeypatch.setattr(
        "construction_games.web.server.RuntimeEngine",
        lambda *a, **k: started.append(a) or NoEngine(),
    )
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    assert main(["--model", "vendor/m"], data_dir=tmp_path) == 2
    assert "needs OPENROUTER_API_KEY" in capfd.readouterr().err
    assert started == []
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
    shown = [
        logging.getLogger(f"construction_games.{n}")
        for n in ("web.server", "agent.answer")
    ]
    try:
        assert (
            main(["--model", "vendor/m"], data_dir=tmp_path) == 1
        )  # the engine did not start
        out, err = capfd.readouterr()
        assert "the runtime engine did not start" in err
        assert KEY not in out + err and len(started) == 1
        # why an account's paragraphs were dropped is shown (counts and fixed reasons, no text): a real run watches it
        assert [logger.level for logger in shown] == [logging.INFO, logging.INFO]
    finally:
        for logger in shown:
            logger.setLevel(logging.NOTSET)


class Entrenching:
    """A built grammar for the record: its argument file's hash, and every call of ``entrench`` (its pairs)."""

    def __init__(self, argument: str | None) -> None:
        self.argument: str | None = argument
        self.entrenched: list[list[tuple[str, str]]] = []
        self.refused: list[tuple[str, str]] = []

    def entrench(self, pairs: Any) -> None:
        self.entrenched.append(list(pairs))


@pytest.mark.parametrize(
    "case",
    [
        "same file",
        "another file",
        "no argument file",
        "no pair",
        "no snapshot",
        "version 1 snapshot",
        "another rule",
    ],
)
def test_the_servers_build_folds_the_snapshots_pairs_under_its_own_argument_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str
):
    """Every build folds the kept picks (spec 2d): the server's folds the pairs the latest analysis folded
    (``Snapshot.choices``) when that analysis argued under the argument file this build installed; with another file,
    no file, no pair, no analysis, one of version 1 (argued under no file) or one whose pairs were folded by another
    rule than the current one (the next analysis folds them again), it folds nothing. It never reads
    ``argument.json``."""
    from construction_games.analysis.snapshot import SNAPSHOT, ArgumentSummary, write
    from construction_games.argument.read import ARGUMENT, FOLD
    from tests.analysis.test_snapshot import version_1

    sha = "f" * 64
    pairs = (("cx.reason.mid.because", "cx.condition.mid.if"), ("clause", "op.x"))
    summary = ArgumentSummary("argument", sha, 2, 1, 1, 0, 0, (1, 1), (1, 1))
    built = Entrenching(None if case == "no argument file" else sha)
    monkeypatch.setattr(server, "build_version", lambda *a, **k: built)
    if case != "no snapshot":
        held = make(
            {},
            lambda f, t: None,
            NO_SEED,
            seed_categories(NO_SEED),
            made="2026-11-20T10:04:31+00:00",
            grammar="v-1",
            argument=replace(summary, sha256="e" * 64)
            if case == "another file"
            else summary,
            choices=() if case == "no pair" else pairs,
            fold=FOLD - 1 if case == "another rule" else FOLD,
        )
        _ = write(held, tmp_path)
    if case == "version 1 snapshot":
        version_1(tmp_path / SNAPSHOT)
    (tmp_path / ARGUMENT).write_text("not read", encoding="utf-8")
    grammar = server.head_grammar(tmp_path, NO_SEED, NoEngine())  # pyright: ignore[reportArgumentType]
    assert grammar is built
    assert built.entrenched == ([list(pairs)] if case == "same file" else [])


def test_the_server_serves_a_snapshot_of_version_1_and_folds_nothing_from_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
):
    """An analysis saved before the argument fields (version 1) is served as it is until the next analysis: no line
    that it is older, the group's questions answered from it; it argued under no file, so the build folds nothing."""
    from construction_games.analysis.snapshot import (
        OLDER,
        SNAPSHOT,
        ArgumentSummary,
        write,
    )
    from tests.analysis.test_snapshot import version_1

    sha = "f" * 64
    summary = ArgumentSummary("argument", sha, 2, 1, 1, 0, 0, (1, 1), (1, 1))
    held = make({}, lambda f, t: None, NO_SEED, seed_categories(NO_SEED), made=MADE, grammar="v-1", argument=summary, choices=(("cx.a", "cx.b"),))  # fmt: skip
    _ = write(held, tmp_path)
    version_1(tmp_path / SNAPSHOT)
    built = Entrenching(sha)
    given: dict[str, Any] = {}

    class Serving:
        def serve_forever(self) -> None:
            raise KeyboardInterrupt

        def server_close(self) -> None:
            return None

    def made(*args: Any, **kwargs: Any) -> Serving:
        given.update(kwargs)
        return Serving()

    monkeypatch.setattr(server, "RuntimeEngine", lambda *a, **k: NoEngine())
    monkeypatch.setattr(server, "build_version", lambda *a, **k: built)
    monkeypatch.setattr(server, "make_server", made)
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
    shown = [
        logging.getLogger(f"construction_games.{n}")
        for n in ("web.server", "agent.answer")
    ]
    try:
        assert main(["--model", "vendor/m"], data_dir=tmp_path) == 0
    finally:
        for logger in shown:
            logger.setLevel(logging.NOTSET)
    served = given["analysed"]()
    assert (
        isinstance(served, Snapshot)
        and served.argument is None
        and served.choices == ()
    )
    assert served.unargued == len(served.readings)
    assert built.entrenched == []
    assert OLDER not in capfd.readouterr().err


def test_a_refused_argument_file_stops_the_server_in_one_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
):
    """The argument grammar file refused while the head grammar is built (``GrammarError``): one line that counts its
    problems and shows none, and the server does not start."""
    from memory_kernel.runtime.grammar import GrammarError

    def refused(*args: object, **kwargs: object) -> Grammar:
        raise GrammarError(["an invented problem quoting words"])

    monkeypatch.setattr(server, "RuntimeEngine", lambda *a, **k: NoEngine())
    monkeypatch.setattr(server, "head_grammar", refused)
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
    shown = [
        logging.getLogger(f"construction_games.{n}")
        for n in ("web.server", "agent.answer")
    ]
    try:
        assert main(["--model", "vendor/m"], data_dir=tmp_path) == 2
    finally:
        for logger in shown:
            logger.setLevel(logging.NOTSET)
    out, err = capfd.readouterr()
    assert (
        "the argument grammar file was refused (1 problem); no grammar was built" in err
    )
    assert "invented problem" not in out + err and KEY not in out + err


def test_the_server_starts_on_a_snapshot_of_an_older_shape_and_says_so_in_one_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
):
    """A saved analysis that does not read (an older version's): one plain line, and the server serves without it,
    so asking the group says the material has not been analysed yet."""
    from types import SimpleNamespace

    from construction_games.analysis.snapshot import OLDER, SNAPSHOT
    from construction_games.web import server

    tmp_path.mkdir(exist_ok=True)
    _ = (tmp_path / SNAPSHOT).write_text(
        '{"made": "2026-11-20T10:04:31+00:00"}', encoding="utf-8"
    )
    given: dict[str, Any] = {}

    class Serving:
        def serve_forever(self) -> None:
            raise KeyboardInterrupt

        def server_close(self) -> None:
            return None

    def made(*args: Any, **kwargs: Any) -> Serving:
        given.update(kwargs)
        return Serving()

    monkeypatch.setattr(server, "RuntimeEngine", lambda *a, **k: NoEngine())
    monkeypatch.setattr(server, "head_grammar", lambda *a: SimpleNamespace(refused=[]))
    monkeypatch.setattr(server, "make_server", made)
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
    shown = [
        logging.getLogger(f"construction_games.{n}")
        for n in ("web.server", "agent.answer")
    ]
    try:
        assert main(["--model", "vendor/m"], data_dir=tmp_path) == 0
    finally:
        for logger in shown:
            logger.setLevel(logging.NOTSET)
    err = capfd.readouterr().err
    assert OLDER in err and "Traceback" not in err
    assert given["analysed"]() is None


def test_the_roles_are_the_model_interviewer_and_answerer(
    monkeypatch: pytest.MonkeyPatch,
):
    from construction_games.interview.agent import ModelAgent
    from construction_games.roles import ModelAnswerer
    from construction_games.web.server import roles_for

    interviewer, answerer, client = roles_for("vendor/m", KEY, NO_SEED)
    try:
        assert (type(interviewer), type(answerer)) == (ModelAgent, ModelAnswerer)
        assert client is not None and client.headers["authorization"] == f"Bearer {KEY}"
    finally:
        assert client is not None
        client.close()


def test_the_model_interviewer_notes_a_reading_the_forms_missed_on_the_log(
    tmp_path: Path,
):
    """Through the server, the model interviewer reads the turn the forms could not read and notes a reading of it
    (``propose_fill``, the harness's bounds): an ``agent_fill`` on the session's log."""
    import httpx

    from construction_games.interview.agent import ModelAgent

    replies: list[dict[str, Any]] = [
        {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "1\nWhat does it mean to you?",
                    }
                }
            ]
        },
        {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "c-1",
                                "type": "function",
                                "function": {
                                    "name": "propose_fill",
                                    "arguments": json.dumps(
                                        {
                                            "state": "meaning",
                                            "about": TOPIC,
                                            "quote": "mostly about trust",
                                        }
                                    ),
                                },
                            }
                        ],
                    }
                }
            ]
        },
        {"choices": [{"message": {"role": "assistant", "content": ""}}]},
        {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "1\nWhat is your view on it?",
                    }
                }
            ]
        },
    ]

    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=replies.pop(0))

    client = httpx.Client(
        transport=httpx.MockTransport(handle), base_url="https://openrouter.test/api/v1"
    )
    site = Site(tmp_path / "data", interviewer=ModelAgent("vendor/m", client))
    try:
        token = begun(site)
        view = say(site, token, UNREAD)
    finally:
        site.stop()
        client.close()
    notes = [e for e in events_of(site.data, token) if e.kind == "agent_fill"]
    assert [(e.state, e.model) for e in notes] == [("meaning", "vendor/m")]
    assert view["thread"][-1]["kind"] == "ask" and replies == []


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
            ("POST", f"/api/s/{token}/end", b"{}"),
            (
                "POST",
                f"/api/me/{token}/check",
                b'{"topic": "decentralization", "nth": 0, "not_quite": []}',
            ),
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
    later = mint(site.data)[
        "ethereum"
    ]  # minted by another process while the server holds the file
    assert (
        site.get(f"/api/s/{token}")[0] == 200
    )  # the server writes the file: it begins a session
    assert (
        site.request("GET", f"/s/{later}")[0] == 200
    )  # and the later link is still there
    assert set(tokens_of(site.data)) >= {token, later}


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
        assert "default-src 'none'" in csp and "frame-ancestors 'none'" in csp
        assert "unsafe-inline" not in csp and "unsafe-eval" not in csp
        assert "connect-src 'self'" in csp
        scripts = re.findall(r"<script[^>]*>(.*?)</script>", html, re.S)
        styles = re.findall(r"<style[^>]*>(.*?)</style>", html, re.S)
        assert scripts and styles, path
        script_src = re.search(r"script-src ([^;]*)", csp)
        style_src = re.search(r"style-src ([^;]*)", csp)
        assert script_src is not None and style_src is not None
        assert {_sha256(body) for body in scripts} == set(script_src.group(1).split())
        assert {_sha256(body) for body in styles} | set(
            server.VENDOR_STYLE_HASHES
        ) == set(style_src.group(1).split())  # and the styles a library inserts
        assert not re.search(r"\sstyle=", html), path  # no inline style attribute
        assert not re.search(r"\son[a-z]+=", html), path  # no inline handler
        assert not re.search(r"(src|href)=\"(https?:)?//", html), (
            path
        )  # nothing from another origin


def test_a_vendored_library_is_put_inline_and_allowed_by_its_hash(site: Site):
    token = mint(site.data)["cosmolocalism"]
    status, headers, html = site.request("GET", f"/s/{token}")
    assert status == 200
    assert "/*@vendor/" not in html  # every marker was filled
    scripts = re.findall(r"<script[^>]*>(.*?)</script>", html, re.S)
    script_src = re.search(r"script-src ([^;]*)", headers["content-security-policy"])
    assert script_src is not None
    allowed = set(script_src.group(1).split())
    assert {_sha256(body) for body in scripts} == allowed


def test_a_page_naming_a_library_that_is_not_vendored_fails_at_start_not_in_the_browser(
    tmp_path: Path,
):
    with pytest.raises(FileNotFoundError):
        server._filled("<script>/*@vendor/nothing-here.js*/</script>")


def test_the_vendor_readme_names_each_file_with_its_version_licence_and_hash():
    readme = (server.HERE / "vendor" / "README.md").read_text(encoding="utf-8")
    for held in sorted((server.HERE / "vendor").glob("*.js")):
        if held.name.endswith(".global.js"):
            continue
        assert held.name in readme
        assert hashlib.sha256(held.read_bytes()).hexdigest() in readme


def test_the_libraries_in_a_script_and_a_module_script_are_each_allowed_by_the_hash_of_their_exact_text():
    """What the browser hashes is the exact text between the tags, for a module script as for a classic one; the
    module's text is the vendored file's with its global line after it."""
    vendor = server.HERE / "vendor"
    html = server._filled(
        "<script>/*@vendor/rough-notation.js*/</script>"
        + '<script type="module">/*@vendor/auto-animate.js*/</script>'
    )
    rough, animate = re.findall(r"<script[^>]*>(.*?)</script>", html, re.S)
    assert rough == (vendor / "rough-notation.js").read_text(encoding="utf-8")
    assert animate == (vendor / "auto-animate.js").read_text(encoding="utf-8") + (
        vendor / "auto-animate.global.js"
    ).read_text(encoding="utf-8")
    csp = server.csp_for(html)
    script_src = re.search(r"script-src ([^;]*)", csp)
    style_src = re.search(r"style-src ([^;]*)", csp)
    assert script_src is not None and style_src is not None
    assert set(script_src.group(1).split()) == {_sha256(rough), _sha256(animate)}
    assert set(style_src.group(1).split()) == set(server.VENDOR_STYLE_HASHES)


def test_the_global_line_of_auto_animate_names_the_binding_its_file_exports_as_auto_animate():
    """The module exports its function under a minified local name; the global line must name that one, so that an
    update of the library that renames it fails here and not silently in the browser."""
    vendor = server.HERE / "vendor"
    exports = re.findall(
        r"export\s*\{([^}]*)\}",
        (vendor / "auto-animate.js").read_text(encoding="utf-8"),
    )
    assert len(exports) == 1
    local = {
        name.strip(): binding.strip()
        for binding, name in (
            part.split(" as ") for part in exports[0].split(",") if " as " in part
        )
    }["autoAnimate"]
    held = (vendor / "auto-animate.global.js").read_text(encoding="utf-8")
    assert held == f"window.autoAnimate = {local};\n"


def test_each_style_a_vendored_library_inserts_is_allowed_by_its_hash():
    """Rough Notation adds one style element of its own at its first annotation; the policy allows exactly the text
    the vendored file gives it, and a library that inserts a style any other way fails here."""
    texts = [
        text
        for held in sorted((server.HERE / "vendor").glob("*.js"))
        for text in re.findall(
            r'createElement\("style"\);\w+\.textContent="([^"\\]*)"',
            held.read_text(encoding="utf-8"),
        )
    ]
    inserted = sum(
        held.read_text(encoding="utf-8").count('createElement("style")')
        for held in (server.HERE / "vendor").glob("*.js")
    )
    assert texts == ["@keyframes rough-notation-dash { to { stroke-dashoffset: 0; } }"]
    assert inserted == len(texts)
    assert {_sha256(text) for text in texts} == set(server.VENDOR_STYLE_HASHES)


def test_every_response_carries_a_csp(site: Site):
    token = mint(site.data)["ethereum"]
    for method, path, body in (
        ("GET", "/nowhere", None),
        ("GET", f"/api/me/{token}", None),
        ("POST", "/api/ask", b'{"question": "what is the weather"}'),
    ):
        _, headers, _ = site.request(method, path, body)
        csp = headers["content-security-policy"]
        assert "default-src 'none'" in csp and "frame-ancestors 'none'" in csp, path
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["cache-control"] == "no-store"


def _raw(site: Site, request: bytes) -> str:
    """What the server answers to ``request``, sent as bytes (a request ``http.client`` would not send)."""
    with socket.create_connection(("127.0.0.1", site.port), timeout=10) as connection:
        connection.sendall(request)
        found = b""
        while b"\r\n\r\n" not in found:
            chunk = connection.recv(4096)
            if not chunk:
                break
            found += chunk
    return found.decode("latin-1")


def test_the_servers_own_error_responses_carry_the_csp(site: Site):
    """``http.server`` answers some requests itself (a method with no handler, a malformed request line, a path too
    long); those answers carry the same headers, and nothing of the request."""
    for method in ("HEAD", "PUT", "OPTIONS", "DELETE", "PATCH"):
        status, headers, text = site.request(method, "/ask")
        assert status == 501, method
        assert "frame-ancestors 'none'" in headers["content-security-policy"], method
        assert headers["x-content-type-options"] == "nosniff", method
        assert "/ask" not in text
    for request, code in (
        (b"GARBAGE\r\n\r\n", "400"),
        (b"GET /" + b"a" * 70000 + b" HTTP/1.1\r\n\r\n", "414"),
    ):
        head = _raw(site, request)
        assert head.split("\r\n", 1)[0].split(" ")[1] == code
        assert "Content-Security-Policy: default-src 'none'" in head
        assert "frame-ancestors 'none'" in head and "nosniff" in head


def test_a_body_over_8_kb_is_413(site: Site):
    token = mint(site.data)["ethereum"]
    for path in (
        f"/api/s/{token}/say",
        f"/api/s/{token}/end",
        "/api/ask",
        f"/api/me/{token}/check",
    ):
        body = json.dumps({"text": "x" * 9000}).encode()
        status, headers, _ = site.request("POST", path, body)
        assert status == 413, path
        assert "frame-ancestors 'none'" in headers["content-security-policy"], path
        assert headers["x-content-type-options"] == "nosniff", path
    head = _raw(site, f"POST /api/s/{token}/say HTTP/1.1\r\nHost: x\r\n\r\n".encode())
    assert head.split("\r\n", 1)[0].split(" ")[1] == "411"  # no length
    assert "frame-ancestors 'none'" in head and "nosniff" in head
    assert not (site.data / "logs").exists()


def test_the_log_holds_the_route_status_and_timing_and_no_token_or_body(
    site: Site, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
):
    token = mint(site.data)["decentralization"]
    with caplog.at_level(logging.DEBUG):
        _ = site.request("GET", f"/s/{token}")
        _ = site.request("GET", f"/api/s/{token}")
        for text in (SECRET, MEANING, HOLD, BECAUSE):
            _ = site.request(
                "POST", f"/api/s/{token}/say", json.dumps({"text": text}).encode()
            )
        _ = site.request("POST", f"/api/s/{token}/end", b"{}")
        checked = {
            "topic": "decentralization",
            "nth": 0,
            "shown": mine(site, token)[0]["shown"],
            "not_quite": [{"line": 1, "instead": SECRET}],
        }
        _ = site.request("POST", f"/api/me/{token}/check", json.dumps(checked).encode())
        _ = site.request(
            "POST", f"/api/s/{'0' * 32}/say", json.dumps({"text": SECRET}).encode()
        )
        _ = site.request("POST", "/api/ask", json.dumps({"question": SECRET}).encode())
        _ = site.request("GET", f"/api/me/{token}")
        _ = site.request("GET", f"/nowhere/{token}")
    said = caplog.text + capfd.readouterr().err
    assert re.search(r"GET /s/\{token\} 200 \d+ms", said)
    assert re.search(r"POST /api/s/\{token\}/say 200 \d+ms", said)
    assert re.search(r"POST /api/s/\{token\}/say 404 \d+ms", said)
    assert re.search(r"POST /api/s/\{token\}/end 200 \d+ms", said)
    assert re.search(r"POST /api/me/\{token\}/check 200 \d+ms", said)
    assert re.search(r"POST /api/ask 200 \d+ms", said)
    assert re.search(r"GET \(other\) 404 \d+ms", said)
    assert token not in said and "0" * 32 not in said
    assert "Zqx" not in said and "orchard" not in said
    assert "nobody owns it" not in said and "Decentralization" not in said


# -- the interview ---------------------------------------------------------------------------------------------------


def test_a_session_begins_with_the_first_question(site: Site):
    token = mint(site.data)["decentralization"]
    status, view = site.get(f"/api/s/{token}")
    assert status == 200
    assert view["topic"] == "decentralization"
    assert view["thread"] == [
        {
            "who": "interviewer",
            "kind": "ask",
            "text": "What does decentralization mean to you?",
            "quote": None,
        }
    ]
    # the conversation and nothing else: no view of the person, no member check
    assert set(view) == {"topic", "thread", "notice", "finished", "changed"}
    assert (view["notice"], view["finished"], view["changed"]) == (None, False, False)
    assert [e.kind for e in events_of(site.data, token)] == ["asked"]
    assert site.get(f"/api/s/{token}") == (
        200,
        view,
    )  # asked once: the same move, nothing more logged
    assert [e.kind for e in events_of(site.data, token)] == ["asked"]
    assert "p-" not in json.dumps(view) and "s-" not in json.dumps(view)


def test_a_turn_gives_the_line_and_the_carried_words_and_no_view_tree(site: Site):
    one, other = begun(site), begun(site)
    first = say(site, one, MEANING)
    assert first["thread"][-2:] == [
        {"who": "you", "text": MEANING},
        {
            "who": "interviewer",
            "kind": "ask",
            "text": "When you say “nobody owns it”, what is your view on decentralization?",
            "quote": "nobody owns it",
        },
    ]
    # the interview's API returns the conversation alone: no tree of readings, no state names
    assert set(first) == {"topic", "thread", "notice", "finished", "changed"}
    assert "meaning" not in json.dumps(first) and "depth" not in json.dumps(first)
    second = say(site, other, OWN_MEANING)
    assert "nobody owns it" not in json.dumps(second)
    third = say(site, one, HOLD)
    assert "shared ledger" not in json.dumps(third)
    assert third["thread"][-1]["quote"] == "too slow"


def test_two_turns_at_once_are_both_logged_in_order(tmp_path: Path):
    watchful = Watchful()
    site = Site(tmp_path / "data", interviewer=watchful)
    try:
        one, other = begun(site), begun(site)
        replies: dict[str, int] = {}

        def send(token: str, text: str) -> None:
            replies[token] = site.post(f"/api/s/{token}/say", {"text": text})[0]

        threads = [
            threading.Thread(target=send, args=(one, MEANING)),
            threading.Thread(target=send, args=(other, OWN_MEANING)),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert replies == {one: 200, other: 200}
        assert watchful.most == 1  # never two at once
        for token, text in ((one, MEANING), (other, OWN_MEANING)):
            events = events_of(site.data, token)
            assert [(e.kind, e.text) for e in events] == [
                ("asked", None),
                ("said", text),
                ("asked", events[2].text),
            ]
            assert [e.seq for e in events] == [1, 2, 3]
    finally:
        site.stop()


def test_a_turn_that_could_not_be_read_says_so_and_is_not_put_in_the_thread(
    site: Site,
):
    token = begun(site)
    site.grammar.fake.fail = True  # pyright: ignore[reportOptionalMemberAccess]
    failed = say(site, token, MEANING)
    assert failed["notice"] == FAILED_LINE
    assert [item["who"] for item in failed["thread"]] == ["interviewer"]
    assert say(site, token, MEANING)["notice"] == FAILED_LINE
    assert say(site, token, MEANING)["notice"] == TRY_AGAIN  # the third in a row
    site.grammar.fake.fail = False  # pyright: ignore[reportOptionalMemberAccess]
    read = say(site, token, MEANING)
    assert read["notice"] is None
    assert [item["who"] for item in read["thread"]] == [
        "interviewer",
        "you",
        "interviewer",
    ]
    assert read["thread"][-1]["quote"] == "nobody owns it"


def test_an_unavailable_interviewer_gives_the_plain_message_and_logs_no_text(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    capfd: pytest.CaptureFixture[str],
):
    site = Site(tmp_path / "data", interviewer=Unavailable())
    try:
        token = begun(site)
        with caplog.at_level(logging.DEBUG):
            status, view = site.post(f"/api/s/{token}/say", {"text": MEANING})
        assert (status, view) == (503, {"notice": TRY_AGAIN})
        said = caplog.text + capfd.readouterr().err
        assert "RuntimeError" in said
        assert "Zqx" not in said and "orchard" not in said and "nobody" not in said
        assert [e.kind for e in events_of(site.data, token)] == ["asked"]
        assert site.get(f"/api/s/{token}")[0] == 200  # the session itself goes on
    finally:
        site.stop()


def test_an_interviewer_failure_after_the_turn_was_logged_needs_no_resend(
    tmp_path: Path,
):
    """The turn is on the log and was read: the session goes on from the log at once (the next question), so the box
    clears and the turn is never sent, or logged, twice; the earlier questions stay."""
    site = Site(tmp_path / "data", interviewer=FailsOnce(HOLD, after=True))
    try:
        token = begun(site)
        first = say(site, token, MEANING)["thread"]
        view = say(site, token, HOLD)
        assert view["notice"] is None
        assert view["thread"][: len(first)] == first
        assert view["thread"][len(first) :] == [
            {"who": "you", "text": HOLD},
            {
                "who": "interviewer",
                "kind": "ask",
                "text": "When you say “too slow”, why do you see decentralization that way?",
                "quote": "too slow",
            },
        ]
        said = [e.text for e in events_of(site.data, token) if e.kind == "said"]
        assert said == [MEANING, HOLD]
    finally:
        site.stop()


def test_after_an_interviewer_failure_the_earlier_questions_stay(tmp_path: Path):
    site = Site(tmp_path / "data", interviewer=FailsOnce(HOLD, after=False))
    try:
        token = begun(site)
        first = say(site, token, MEANING)["thread"]
        assert site.post(f"/api/s/{token}/say", {"text": HOLD}) == (
            503,
            {"notice": TRY_AGAIN},
        )
        view = say(site, token, HOLD)  # sent again
        assert view["thread"][: len(first)] == first
        assert [item["who"] for item in view["thread"][len(first) :]] == [
            "you",
            "interviewer",
        ]
        said = [e.text for e in events_of(site.data, token) if e.kind == "said"]
        assert said == [MEANING, HOLD]
    finally:
        site.stop()


CLOSE = {"who": "interviewer", "kind": "close", "text": CLOSING_LINE, "quote": None}


def _to_the_close(site: Site, token: str) -> dict[str, Any]:
    """Seven questions, each answered: the meaning, a position and its reason, then each place left (an example of
    the reason, an objection, a condition, a link), each asked once and answered with nothing read; the interviewer
    has nothing left to ask and closes."""
    for text in (MEANING, HOLD, BECAUSE, UNREAD, UNREAD, UNREAD):
        assert say(site, token, text)["finished"] is False
    return say(site, token, UNREAD)


def test_a_session_is_questions_then_the_close_with_nothing_put_back(site: Site):
    token = begun(site)
    closed = _to_the_close(site, token)
    assert closed["finished"] is True and closed["thread"][-1] == CLOSE
    assert {item.get("kind") for item in closed["thread"]} == {None, "ask", "close"}
    kinds = [e.kind for e in events_of(site.data, token)]
    assert kinds == ["asked", "said"] * 7 + ["closed"]
    assert not (site.data / "standing.json").exists()


def test_a_session_asks_up_to_the_servers_budget_of_questions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """The server passes its own question budget (``BUDGET``, eight) to each session's harness: a session goes on
    past four questions while places are open, and closes once the budget is spent (here set to five)."""
    assert server.BUDGET == 8
    monkeypatch.setattr(server, "BUDGET", 5)
    site = Site(tmp_path / "data")
    try:
        token = begun(site)
        for text in (MEANING, HOLD, UNREAD, UNREAD):
            assert say(site, token, text)["finished"] is False
        assert say(site, token, UNREAD)["finished"] is True
        kinds = [e.kind for e in events_of(site.data, token)]
        assert kinds == ["asked", "said"] * 5 + ["closed"]
    finally:
        site.stop()


def test_thats_all_from_me_closes_the_session(site: Site):
    token = begun(site)
    asked = say(site, token, MEANING)["thread"]
    status, closed = site.post(f"/api/s/{token}/end", {})
    assert (status, closed["finished"], closed["notice"]) == (200, True, None)
    assert closed["thread"] == [*asked, CLOSE]
    logged = events_of(site.data, token)
    assert [e.kind for e in logged] == ["asked", "said", "asked", "closed"]
    assert site.post(f"/api/s/{token}/end", {}) == (200, closed)  # once
    assert site.post(f"/api/s/{token}/say", {"text": HOLD})[0] == 409
    assert events_of(site.data, token) == logged


def test_a_finished_session_is_shown_as_finished_and_never_restarted(tmp_path: Path):
    site = Site(tmp_path / "data")
    token = begun(site)
    try:
        closed = _to_the_close(site, token)
        assert closed["finished"] is True
        assert closed["thread"][-1]["text"] == CLOSING_LINE
        assert site.get(f"/api/s/{token}")[1]["finished"] is True
        logged = events_of(site.data, token)
        status, view = site.post(f"/api/s/{token}/say", {"text": HOLD})
        assert (status, view["finished"]) == (409, True)
        assert events_of(site.data, token) == logged
        assert check(site, token, (1, COSTLY))[0] == 200  # the member check, afterwards
        logged = events_of(site.data, token)
    finally:
        site.stop()
    again = Site(
        tmp_path / "data"
    )  # a restart: the finished session is still finished, never begun again
    try:
        status, view = again.get(f"/api/s/{token}")
        assert (status, view["finished"], view["changed"]) == (200, True, False)
        # the thread is the interview: what the person wrote at their member check is no turn of it
        assert view["thread"] == [
            {"who": "you", "text": text}
            for text in (MEANING, HOLD, BECAUSE, UNREAD, UNREAD, UNREAD, UNREAD)
        ]
        assert events_of(again.data, token) == logged
        assert len(tokens_of(again.data)[token]["sessions"]) == 1
    finally:
        again.stop()


def test_after_a_restart_the_session_goes_on_from_its_log(tmp_path: Path):
    site = Site(tmp_path / "data")
    token = begun(site)
    try:
        asked = say(site, token, MEANING)["thread"][-1]
    finally:
        site.stop()
    again = Site(tmp_path / "data")
    try:
        status, view = again.get(f"/api/s/{token}")
        assert status == 200
        # the person's turns and the question still pending, given again; no earlier question is made up
        assert view["thread"] == [{"who": "you", "text": MEANING}, asked]
        assert [e.kind for e in events_of(again.data, token)] == [
            "asked",
            "said",
            "asked",
        ]
        assert say(again, token, HOLD)["thread"][-1]["quote"] == "too slow"
    finally:
        again.stop()


def test_a_session_goes_on_under_the_grammar_a_later_analysis_gave(tmp_path: Path):
    site = Site(tmp_path / "data")
    token = begun(site)
    try:
        asked = say(site, token, MEANING)["thread"][-1]
    finally:
        site.stop()
    later = Site(tmp_path / "data")
    later.grammar.fake.grammar = "g-later"  # pyright: ignore[reportOptionalMemberAccess]
    try:
        status, view = later.get(f"/api/s/{token}")
        assert (status, view["changed"], view["finished"]) == (200, False, False)
        assert view["thread"] == [{"who": "you", "text": MEANING}, asked]
        assert say(later, token, HOLD)["thread"][-1]["quote"] == "too slow"
        assert len(tokens_of(later.data)[token]["sessions"]) == 1
        asked_under = [e.grammar for e in events_of(later.data, token) if e.kind == "asked"]  # fmt: skip
        assert asked_under == ["g-fake", "g-fake", "g-later"]
    finally:
        later.stop()


def test_a_session_an_older_version_logged_is_not_continued_and_can_start_again(
    tmp_path: Path,
):
    data = tmp_path / "data"
    token = mint(data)["decentralization"]
    session = "s-000000000000"
    held = tokens_of(data)
    held[token]["sessions"] = [session]
    _ = (data / "tokens.json").write_text(json.dumps(held), encoding="utf-8")
    person = cast(str, held[token]["person"])
    log = InputLog(data / "logs" / f"{session}.jsonl")
    old = Event("reflected", session, person, TOPIC, 1, state="meaning", about=TOPIC)
    log.append(old)
    site = Site(data)
    try:
        done = begun(site)
        _ = _to_the_close(site, done)
        status, view = site.get(f"/api/s/{token}")
        assert (status, view["changed"], view["finished"]) == (200, True, False)
        assert view["thread"] == []
        # a new session for the next request; the old log is left as it was
        sessions = tokens_of(data)[token]["sessions"]
        assert len(sessions) == 2 and log.events() == [old]
        status, view = site.get(f"/api/s/{token}")  # starting again
        assert (status, view["changed"]) == (200, False)
        assert view["thread"][0]["text"] == "What does decentralization mean to you?"
        status, view = site.get(f"/api/s/{done}")  # a finished one stays finished
        assert (status, view["finished"], view["changed"]) == (200, True, False)
        assert len(tokens_of(data)[done]["sessions"]) == 1
    finally:
        site.stop()


# -- my view, and the member check on it -----------------------------------------------------------------------------


def _interviewed(site: Site, topic: str = "decentralization") -> str:
    """A new participant's finished interview on ``topic``: the meaning, a position and its reason; its token."""
    token = begun(site, topic)
    _ = _to_the_close(site, token)
    return token


def mine(site: Site, token: str) -> list[dict[str, Any]]:
    status, view = site.get(f"/api/me/{token}")
    assert status == 200
    return cast(list[dict[str, Any]], view["sessions"])


def check(
    site: Site,
    token: str,
    *not_quite: tuple[int, str],
    topic: str = "decentralization",
    nth: int = 0,
    shown: str | None = None,
) -> tuple[int, dict[str, Any]]:
    """The page's member check of one session's view: the lines not quite right by their places, each with what the
    person wrote instead, and the showing they were looking at (``shown``: the one the server gives now, unless
    given; for a session my view does not show, the grammar's under an analysis that read none of it)."""
    rows = site.get(f"/api/me/{token}")[1].get("sessions", [])
    now = next(
        (r.get("shown") for r in rows if (r["topic"], r["nth"]) == (topic, nth)), None
    )
    status, view = site.post(
        f"/api/me/{token}/check",
        {
            "topic": topic,
            "nth": nth,
            "shown": shown or now or f"{site.grammar.fake.grammar}:0",  # pyright: ignore[reportOptionalMemberAccess]
            "not_quite": [{"line": at, "instead": text} for at, text in not_quite],
        },
    )
    return status, cast(dict[str, Any], view)


def statuses_of(site: Site, token: str) -> dict[str, str]:
    state = fold(events_of(site.data, token), site.grammar.fake.read_fn, TOPIC)  # pyright: ignore[reportOptionalMemberAccess]
    return {f.text: f.status for fills in state.fills.values() for f in fills}


def record_after(site: Site, token: str, seq: int) -> tuple[str | None, object]:
    (record,) = [
        e for e in events_of(site.data, token) if e.kind == "answered" and e.seq > seq
    ]
    return record.reply, record.answers


THREE = [
    {
        "state": "meaning",
        "words": "nobody owns it",
        "depth": 0,
        "parent": None,
        "said": MEANING,
    },  # fmt: skip
    {
        "state": "position",
        "words": "too slow",
        "depth": 1,
        "parent": None,
        "said": HOLD,
    },  # fmt: skip
    {
        "state": "reason",
        "words": "handoffs",
        "depth": 2,
        "parent": 1,
        "said": BECAUSE,
    },  # fmt: skip
]


def session_of(site: Site, token: str) -> str:
    return cast(str, tokens_of(site.data)[token]["sessions"][-1])


def test_a_session_the_analysis_closed_is_shown_finished_and_takes_its_member_check(
    tmp_path: Path,
):
    """A person left with a question pending; the analysis (run while the server is down) closed the session. After
    the restart the page shows it finished, with the person's turns, never begun again; my view lists it, and its member
    check is taken as any other's."""
    site = Site(tmp_path / "data")
    try:
        token = begun(site)
        _ = say(site, token, MEANING)
    finally:
        site.stop()
    held = study._sessions(tmp_path / "data")  # pyright: ignore[reportPrivateUsage]
    assert study._close_left_open(held, ()) == 1  # pyright: ignore[reportPrivateUsage]
    again = Site(tmp_path / "data")
    try:
        status, view = again.get(f"/api/s/{token}")
        assert (status, view["finished"]) == (200, True)
        assert view["thread"] == [{"who": "you", "text": MEANING}]
        [row] = mine(again, token)
        assert row["ready"] and row["open"]
        assert check(again, token)[0] == 200
        assert len(tokens_of(again.data)[token]["sessions"]) == 1
    finally:
        again.stop()


def test_my_view_waits_for_the_close_and_then_for_the_analysis(site: Site):
    """The member check comes after analysis. A session still being talked is not on my view at all (the person sees
    no analysis of themselves while they talk); a finished one the analysis has not covered says only that the view
    will be ready; one it has covered shows the tree and its card."""
    site.analysed = None
    token = begun(site)
    for text in (MEANING, HOLD, BECAUSE):
        _ = say(site, token, text)
    assert mine(site, token) == []  # open: not listed
    logged = events_of(site.data, token)
    assert check(site, token)[0] == 409
    assert site.post(f"/api/s/{token}/end", {})[0] == 200
    waiting = [{"topic": "decentralization", "nth": 0, "ready": False}]
    assert mine(site, token) == waiting  # closed, not analysed: no tree, no card
    assert "nobody owns it" not in json.dumps(site.get(f"/api/me/{token}"))
    logged = events_of(site.data, token)
    assert check(site, token)[0] == 409
    assert events_of(site.data, token) == logged
    site.analysed = covering({"s-another": 3})
    assert mine(site, token) == waiting
    site.analysed = covering({session_of(site, token): 9})
    (row,) = mine(site, token)
    assert row.pop("shown").startswith(
        "g-fake:9:"
    )  # this grammar, that analysis, these lines
    assert row == {
        "topic": "decentralization",
        "nth": 0,
        "ready": True,
        "lines": THREE,
        "pending": [],
        "open": True,
        "checked": None,
    }
    assert check(site, token) == (200, {"checked": "kept"})


def test_none_is_analysed_unless_the_server_is_told(tmp_path: Path):
    server = make_server(tmp_path, fake_grammar(), TemplateAgent(), Silent(), port=0)
    try:
        assert server.site.analysed() is None  # pyright: ignore[reportAttributeAccessIssue]
    finally:
        server.server_close()


def test_that_is_my_view_confirms_every_line_and_is_taken_once(site: Site):
    token = _interviewed(site)
    before = events_of(site.data, token)
    assert check(site, token) == (200, {"checked": "kept"})
    shown, said, *_ = events_of(site.data, token)[len(before) :]
    assert (shown.kind, shown.grammar, said.kind, said.text) == (
        "recap",
        "g-fake",
        "said",
        None,
    )
    assert [line[3] for line in shown.lines or ()] == [row["words"] for row in THREE]
    assert record_after(site, token, before[-1].seq) == (
        "yes",
        (
            (0, "elaborated_yes", ("cxn.test.mean",)),
            (1, "elaborated_yes", ("cxn.test.hold",)),
            (2, "elaborated_yes", ("cxn.test.ground",)),
        ),
    )
    after = events_of(site.data, token)[len(before) :]
    assert [e.kind for e in after] == ["recap", "said", "answered"] + ["graded"] * 3
    assert set(statuses_of(site, token).values()) == {"confirmed"}
    (row,) = mine(site, token)
    assert (row["lines"], row["open"], row["checked"]) == (THREE, False, "kept")
    logged = events_of(site.data, token)
    assert check(site, token, (1, ""))[0] == 409  # sent once
    assert events_of(site.data, token) == logged
    # the record and the grades are on the session's log, and nowhere else
    assert sorted(p.name for p in site.data.iterdir()) == ["logs", "tokens.json"]


def test_not_quite_on_one_line_rejects_it_and_confirms_the_others(site: Site):
    token = _interviewed(site)
    before = events_of(site.data, token)
    assert check(site, token, (1, "")) == (200, {"checked": "corrected"})
    assert record_after(site, token, before[-1].seq) == (
        "no",
        (
            (0, "elaborated_yes", ("cxn.test.mean",)),
            (1, "rejection", ("cxn.test.hold",)),
            (2, "elaborated_yes", ("cxn.test.ground",)),
        ),
    )
    assert statuses_of(site, token) == {
        "nobody owns it": "confirmed",
        "too slow": "reopened",
        "handoffs": "confirmed",
    }
    (row,) = mine(site, token)
    assert "too slow" not in [line["words"] for line in row["lines"]]
    assert (row["open"], row["checked"]) == (False, "corrected")


def test_a_correction_takes_the_lines_place_and_stays_the_persons_own_words(
    site: Site,
):
    token = _interviewed(site)
    assert check(site, token, (1, COSTLY)) == (200, {"checked": "corrected"})
    (row,) = mine(site, token)
    assert [(line["words"], line["depth"]) for line in row["lines"]] == [
        ("nobody owns it", 0),
        ("too costly", 1),
        ("handoffs", 2),
    ]
    said = {line["words"]: line["said"] for line in row["lines"]}
    assert said["too costly"] == COSTLY  # what they wrote, nothing composed
    # the interview's thread is the interview: the correction is no turn of it
    thread = site.get(f"/api/s/{token}")[1]["thread"]
    assert COSTLY not in [item["text"] for item in thread]


def test_a_correction_that_cannot_be_read_yet_is_kept_and_its_line_rejected(
    site: Site,
):
    token = _interviewed(site)
    assert check(site, token, (1, FINE), (2, ""))[0] == 200
    assert statuses_of(site, token)["too slow"] == "reopened"
    assert statuses_of(site, token)["handoffs"] == "reopened"
    assert [e.text for e in events_of(site.data, token) if e.kind == "said"][-1] == FINE
    # it does not vanish: my view shows it as the person's own words for the line it replaces, not yet read
    (row,) = mine(site, token)
    assert [line["words"] for line in row["lines"]] == ["nobody owns it"]
    assert row["pending"] == [
        {"state": "position", "words": "too slow", "instead": FINE}
    ]
    # a correction the forms read is in the tree, and is not pending
    other = _interviewed(site)
    assert check(site, other, (1, COSTLY))[0] == 200
    assert mine(site, other)[0]["pending"] == []


def test_a_line_whose_words_hold_curly_quotes_is_rejected_by_place(site: Site):
    token = begun(site)
    _ = say(site, token, QUOTED_MEANING)
    assert site.post(f"/api/s/{token}/end", {})[0] == 200
    (row,) = mine(site, token)
    assert [line["words"] for line in row["lines"]] == ["“no owner” at all"]
    assert check(site, token, (0, ""))[0] == 200
    assert statuses_of(site, token) == {"“no owner” at all": "reopened"}


def test_a_member_check_that_cannot_be_taken_logs_nothing(site: Site):
    token = _interviewed(site)
    logged = events_of(site.data, token)
    for body in (
        {"topic": "decentralization", "nth": 0, "not_quite": "1"},
        {"topic": "decentralization", "nth": 0, "not_quite": [{"line": "1"}]},
        {"topic": "decentralization", "nth": 0, "not_quite": [{"line": True}]},
        {
            "topic": "decentralization",
            "nth": 0,
            "not_quite": [{"line": 1, "instead": 3}],
        },  # fmt: skip
        {"topic": "decentralization", "nth": 0},
        {"topic": "decentralization", "nth": "0", "not_quite": []},
        {"nth": 0, "not_quite": []},
        {},
    ):
        assert site.post(f"/api/me/{token}/check", body)[0] == 400, body
    unnamed = {"topic": "decentralization", "nth": 0, "not_quite": []}
    assert site.post(f"/api/me/{token}/check", unnamed)[0] == 409  # of no showing
    assert check(site, token, (7, ""))[0] == 409  # no such line
    assert check(site, token, nth=1)[0] == 404  # no such session of theirs
    assert check(site, token, topic="ethereum")[0] == 404  # begun by nobody
    stranger = _interviewed(site)
    held = tokens_of(site.data)
    assert held[stranger]["person"] != held[token]["person"]
    site.grammar.fake.fail = True  # pyright: ignore[reportOptionalMemberAccess]
    assert check(site, token, (1, COSTLY)) == (503, {"notice": TRY_AGAIN})
    site.grammar.fake.fail = False  # pyright: ignore[reportOptionalMemberAccess]
    assert events_of(site.data, token) == logged
    assert check(site, token, (1, COSTLY))[0] == 200
    # a person's check lands on their own session alone
    assert not any(e.kind == "recap" for e in events_of(site.data, stranger))


def test_a_later_analysis_reopens_a_card_only_when_it_changed_the_view(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """One check per showing that changed. After a later analysis (another grammar; it read the check) that shows the
    person no line they have not answered, the tree says they looked it over and has no card. After one that reads
    something new (here, their own correction), the card is open again, on the lines as they now stand."""
    site = Site(tmp_path / "data")
    try:
        token = _interviewed(site)
        assert check(site, token, (1, FINE))[0] == 200  # no form reads the correction
    finally:
        site.stop()
    read_up_to = {session_of(site, token): events_of(site.data, token)[-1].seq}
    later = Site(tmp_path / "data")
    later.grammar.fake.grammar = "g-later"  # pyright: ignore[reportOptionalMemberAccess]
    later.analysed = covering(read_up_to)
    try:
        (row,) = mine(later, token)
        assert [line["words"] for line in row["lines"]] == ["nobody owns it", "handoffs"]  # fmt: skip
        assert (row["open"], row["checked"]) == (False, "corrected")
        assert row["shown"].startswith(
            f"g-later:{read_up_to[session_of(later, token)]}:"
        )
        stale = row["shown"]
        logged = events_of(later.data, token)
        assert check(later, token)[0] == 409
        assert events_of(later.data, token) == logged
    finally:
        later.stop()
    # the next analysis grew a form that reads the correction
    read = [read_of(FINE, effect("hold", "decentralization", "fine for us", FINE))]
    monkeypatch.setitem(EXTRA, FINE, read)
    grown = Site(tmp_path / "data")
    grown.grammar.fake.grammar = "g-grown"  # pyright: ignore[reportOptionalMemberAccess]
    grown.analysed = covering(read_up_to)
    try:
        (row,) = mine(grown, token)
        assert [line["words"] for line in row["lines"]] == [
            "nobody owns it",
            "fine for us",
            "handoffs",
        ]
        assert (row["open"], row["checked"], row["pending"]) == (True, "corrected", [])
        # a page still open from before the analysis names lines of a view that is no longer shown: refused
        assert check(grown, token, (1, ""), shown=stale)[0] == 409
        assert events_of(grown.data, token) == logged
        assert check(grown, token) == (200, {"checked": "kept"})
        shown = [e for e in events_of(grown.data, token) if e.kind == "recap"]
        assert [e.grammar for e in shown] == ["g-fake", "g-grown"]
        (row,) = mine(grown, token)
        assert (row["open"], row["checked"]) == (False, "kept")
    finally:
        grown.stop()


def test_my_view_is_the_persons_tree_across_their_sessions_with_the_words_behind_each_line(
    site: Site,
):
    links = mint(site.data)
    for topic, texts in (
        ("decentralization", (MEANING, HOLD)),
        ("ethereum", (OWN_MEANING,)),
    ):
        assert site.get(f"/api/s/{links[topic]}")[0] == 200
        for text in texts:
            _ = say(site, links[topic], text)
        assert site.post(f"/api/s/{links[topic]}/end", {})[0] == 200
    assert (
        site.get(f"/api/s/{links['cosmolocalism']}")[0] == 200
    )  # begun, nothing said yet: not listed
    stranger = begun(site, "ethereum")
    _ = say(site, stranger, QUOTED_MEANING)
    assert site.post(f"/api/s/{stranger}/end", {})[0] == 200
    status, view = site.get(f"/api/me/{links['decentralization']}")
    assert status == 200
    body = json.dumps(view)
    shown = [row.pop("shown") for row in view["sessions"]]
    # each names this grammar, the analysis and its own lines
    assert all(name.startswith("g-fake:0:") for name in shown) and shown[0] != shown[1]
    assert view == {
        "sessions": [
            {
                "topic": "ethereum",
                "nth": 0,
                "ready": True,
                "pending": [],
                "open": True,
                "checked": None,
                "lines": [
                    {
                        "state": "meaning",
                        "words": "a shared ledger",
                        "depth": 0,
                        "parent": None,
                        "said": OWN_MEANING,
                    }
                ],
            },
            {
                "topic": "decentralization",
                "nth": 0,
                "ready": True,
                "pending": [],
                "open": True,
                "checked": None,
                "lines": [
                    {
                        "state": "meaning",
                        "words": "nobody owns it",
                        "depth": 0,
                        "parent": None,
                        "said": MEANING,
                    },
                    {
                        "state": "position",
                        "words": "too slow",
                        "depth": 1,
                        "parent": None,
                        "said": HOLD,
                    },
                ],
            },
        ],
    }
    assert site.get(f"/api/me/{links['cosmolocalism']}") == (
        200,
        json.loads(body),
    )  # any of the person's links
    assert "no owner" not in body  # nothing of another person's
    held = tokens_of(site.data)
    assert not any(
        e["person"] in body or any(s in body for s in e["sessions"])
        for e in held.values()
    )


def test_each_of_a_persons_sessions_takes_its_own_member_check(site: Site):
    links = mint(site.data)
    for topic, text in (("decentralization", MEANING), ("ethereum", OWN_MEANING)):
        assert site.get(f"/api/s/{links[topic]}")[0] == 200
        _ = say(site, links[topic], text)
        assert site.post(f"/api/s/{links[topic]}/end", {})[0] == 200
    any_link = links["cosmolocalism"]
    assert [row["open"] for row in mine(site, any_link)] == [True, True]
    assert check(site, any_link, (0, ""), topic="ethereum") == (
        200,
        {"checked": "corrected"},
    )
    found = {row["topic"]: row for row in mine(site, any_link)}
    # every line of the other was rejected: its card stays, empty, and still says what the person did
    assert (found["ethereum"]["lines"], found["ethereum"]["open"], found["ethereum"]["checked"]) == ([], False, "corrected")  # fmt: skip
    assert (found["decentralization"]["open"], found["decentralization"]["checked"]) == (True, None)  # fmt: skip
    assert check(site, any_link, topic="decentralization") == (200, {"checked": "kept"})
    assert [e.kind for e in events_of(site.data, links["ethereum"])].count("recap") == 1


# -- a statement appears once ----------------------------------------------------------------------------------------


def _read_twice(site: Site, *more: str) -> str:
    """A new participant's finished interview whose meaning was read twice (``TWO_READINGS``), then ``more``; its
    token."""
    token = begun(site)
    for text in (TWO_READINGS, *more):
        _ = say(site, token, text)
    assert site.post(f"/api/s/{token}/end", {})[0] == 200
    return token


def _turn_of(site: Site, token: str, text: str) -> int:
    return next(e.seq for e in events_of(site.data, token) if e.text == text and e.kind == "said")  # fmt: skip


def test_my_view_shows_a_statement_once_and_says_what_each_line_hangs_from(
    site: Site,
):
    token = _read_twice(site, HOLD, BECAUSE)
    (row,) = mine(site, token)
    assert [
        (line["state"], line["words"], line["depth"], line["parent"])
        for line in row["lines"]
    ] == [  # fmt: skip
        ("meaning", STANDING, 0, None),
        ("position", "too slow", 1, None),
        ("reason", "handoffs", 2, 1),
    ]
    assert all(set(line) == {"state", "words", "depth", "parent", "said"} for line in row["lines"])  # fmt: skip
    # both readings are still there: the view lists the statement, not each reading
    assert statuses_of(site, token) == {
        RIVAL: "proposed",
        STANDING: "proposed",
        "too slow": "proposed",
        "handoffs": "proposed",
    }


def test_not_quite_on_a_statement_withdraws_every_reading_of_it(site: Site):
    token = _read_twice(site)
    before = events_of(site.data, token)
    turn = _turn_of(site, token, TWO_READINGS)
    assert len(analysed(site).table.spoke_here(("decentralization", "meaning"))) == 1
    assert check(site, token, (0, "")) == (200, {"checked": "corrected"})
    shown, said, record, *grades = events_of(site.data, token)[len(before) :]
    # one write: the line shown, then its rival, each answered and graded; the rival's grade names no construction
    assert shown.lines == (
        ("meaning", TOPIC, turn, STANDING, None),
        ("meaning", TOPIC, turn, RIVAL, None),
    )
    assert shown.lines_shown == 1  # the line shown; its rival after it
    assert (said.kind, said.text, record.reply) == ("said", None, "no")
    assert record.answers == ((0, "rejection", ("cxn.test.mean",)), (1, "rejection", ()))  # fmt: skip
    assert [(e.kind, e.grade, e.constructions) for e in grades] == [
        ("graded", "rejection", ("cxn.test.mean",)),
        ("graded", "rejection", ()),
    ]
    assert statuses_of(site, token) == {STANDING: "reopened", RIVAL: "reopened"}
    # the batch finds every answer graded: the check is whole
    replayed = replay(events_of(site.data, token), site.grammar.fake.read_fn)  # pyright: ignore[reportOptionalMemberAccess]
    assert _ungraded({"s": replayed}) == (0, set())
    # after a replay neither reading counts, and the view of the next analysis shows neither
    site.analysed = next_analysis = analysed(site)
    assert next_analysis.table.spoke_here(("decentralization", "meaning")) == []
    (row,) = mine(site, token)
    assert (row["lines"], row["open"], row["checked"], row["pending"]) == ([], False, "corrected", [])  # fmt: skip


def test_that_is_my_view_confirms_the_reading_that_stands(site: Site):
    token = _read_twice(site)
    before = events_of(site.data, token)
    assert check(site, token) == (200, {"checked": "kept"})
    shown, _, record, *grades = events_of(site.data, token)[len(before) :]
    assert ([line[3] for line in shown.lines or ()], shown.lines_shown) == (
        [STANDING],
        1,
    )
    assert record.answers == ((0, "elaborated_yes", ("cxn.test.mean",)),)
    assert [e.kind for e in grades] == ["graded"]
    assert statuses_of(site, token) == {STANDING: "confirmed", RIVAL: "proposed"}
    (row,) = mine(site, token)
    assert ([line["words"] for line in row["lines"]], row["open"], row["checked"]) == ([STANDING], False, "kept")  # fmt: skip


def test_a_reading_corrected_in_an_earlier_check_does_not_come_back_through_its_rival(
    site: Site,
):
    """The person corrects the one line of a statement read twice. Were only that reading withdrawn, its rival would
    stand and come back at the next analysis without ever having been shown. The view holds the correction and never
    either reading, under the analysis the check was given under, under the next one, and after the next check."""
    token = _read_twice(site)
    assert check(site, token, (0, OWN_MEANING)) == (200, {"checked": "corrected"})
    assert statuses_of(site, token) == {
        STANDING: "withdrawn",
        RIVAL: "reopened",
        "a shared ledger": "proposed",
    }
    opened: list[bool] = []
    for analysis in (site.analysed, analysed(site)):
        site.analysed = analysis
        (row,) = mine(site, token)
        assert [line["words"] for line in row["lines"]] == ["a shared ledger"]
        assert row["pending"] == []
        opened.append(row["open"])
    # open again under the next analysis only: it read a line the person has not answered
    assert opened == [False, True]
    assert check(site, token) == (200, {"checked": "kept"})
    assert statuses_of(site, token)[RIVAL] == "reopened"
    (row,) = mine(site, token)
    assert ([line["words"] for line in row["lines"]], row["open"]) == (["a shared ledger"], False)  # fmt: skip


def test_a_correction_of_a_statement_is_shown_back_once(site: Site):
    """One statement, one correction: what the person wrote instead belongs to the line they were shown, and no
    reading of the statement waits as a correction of its own."""
    token = _read_twice(site)
    assert check(site, token, (0, FINE)) == (200, {"checked": "corrected"})
    (row,) = mine(site, token)
    assert row["lines"] == []
    assert row["pending"] == [{"state": "meaning", "words": STANDING, "instead": FINE}]
    asked = [e for e in events_of(site.data, token) if e.kind == "asked"][-1]
    assert (asked.state, asked.text) == ("meaning", STANDING)


@pytest.mark.parametrize(
    ("instead", "counted"),
    [
        ("", "Lines looked over: 2 kept, 0 corrected, 1 rejected."),
        (OWN_MEANING, "Lines looked over: 2 kept, 1 corrected, 0 rejected."),
    ],
)
def test_the_report_counts_the_lines_a_person_looked_at_not_their_rivals(
    site: Site, instead: str, counted: str
):
    """A "not quite" on the meaning, read twice, and the position and reason left as they are: the showing holds the
    three lines shown and the rival rejected with the meaning, and says how many were shown. ``study report`` counts
    the three the person looked at, with or without a correction."""
    token = _read_twice(site, HOLD, BECAUSE)
    assert check(site, token, (0, instead))[0] == 200
    assert counted in study.report(site.data)
    (shown,) = [e for e in events_of(site.data, token) if e.kind == "recap"]
    assert (len(shown.lines or ()), shown.lines_shown) == (4, 3)


def test_a_page_that_names_its_view_by_grammar_and_analysis_alone_is_refused(
    site: Site,
):
    """The showing a check gives back names the lines it was shown. A page given its view before a statement appeared
    once names it by the grammar and the analysis alone, and its places are places in a longer list: refused, with
    nothing logged."""
    token = _read_twice(site)
    (row,) = mine(site, token)
    assert row["shown"].startswith("g-fake:0:")
    logged = events_of(site.data, token)
    assert check(site, token, (0, ""), shown="g-fake:0")[0] == 409
    assert events_of(site.data, token) == logged
    assert check(site, token, (0, ""))[0] == 200


# -- asking the group ------------------------------------------------------------------------------------------------

#: a question the unanticipated readings answer: the fake grammar's forms carry no category, so every reading is one
UNREAD_BY_CATEGORIES = (
    "what did the group say about decentralization that no category reads"
)


class Scripted:
    """An answerer that writes the paragraphs it was given to write, and keeps what it was given."""

    def __init__(self, *written: Draft) -> None:
        self.written: list[Draft] = list(written)
        self.given: list[Brief] = []

    def write(self, brief: Brief) -> list[Draft]:
        self.given.append(brief)
        return list(self.written)


def _two_people(site: Site) -> list[str]:
    """Two people's turns, then an analysis of them, which the site is given."""
    one, other = begun(site), begun(site)
    for text in (MEANING, HOLD):
        _ = say(site, one, text)
    _ = say(site, other, OWN_MEANING)
    site.analysed = analysed(site)
    return [one, other]


def test_asking_the_group_gives_the_account_over_its_records_and_no_id_of_a_person(
    tmp_path: Path,
):
    """The account, the records under it, and under each record the readings it counts: the kind of the reading's
    place, the person's words and the sentiment (the operator's decision of 2026-11-20 replaces "no contributor's words
    in the answer"; the kind was added on 2026-11-24, so that the page can show a reading as a card), with no
    pseudonym, person id, token or session id."""
    written = Draft("The meanings people gave are their own.", ("r1",))
    scripted = Scripted(written)
    site = Site(tmp_path / "data", answerer=scripted)
    try:
        _ = _two_people(site)
        status, found = site.post("/api/ask", {"question": UNREAD_BY_CATEGORIES})
    finally:
        site.stop()
    assert status == 200
    assert found["account"] == [
        {"text": written.text, "references": ["r1"], "quotations": []}
    ]
    assert found["sentences"] and len(found["sentences"]) == len(found["references"])
    assert found["references"][0] == "r1"
    assert "On decentralization" in found["sentences"][0]
    assert [r["reference"] for r in found["activation"]["records"]] == found[
        "references"
    ]
    assert found["activation"]["grammar"] == "g-fake"
    # each record names its forms and, apart, the argument rows read inside them (none in this grammar)
    assert all(
        set(r)
        == {"reference", "constructions", "argument_constructions", "contributions"}
        and r["argument_constructions"] == []
        for r in found["activation"]["records"]
    )
    assert found["counted"] == COUNTED
    assert "forms" not in found and "note" not in found
    assert found["analysed"] == (
        "From the analysis made on 20 November 2026 at 10:04 UTC, which covers 2 people."
    )
    assert len(scripted.given) == 1
    assert len(found["readings"]) == len(found["references"])
    under = [r for record in found["readings"] for r in record]
    assert {(r["words"], r["state"]) for r in under} == {
        ("nobody owns it", "meaning"),
        ("a shared ledger", "meaning"),
        ("too slow", "position"),
    }
    assert all(set(r) == {"state", "words", "sentiment"} for r in under)
    given = [r.words for offer in scripted.given[0].records for r in offer.readings]
    assert sorted(given) == sorted(r["words"] for r in under)
    body = json.dumps(found)
    assert not re.search(r"\bP\d+\b", body) and "row-" not in body
    for entry in tokens_of(tmp_path / "data").values():
        assert entry["person"] not in body
        assert not any(session in body for session in entry["sessions"])
    assert "p-" not in body and "s-" not in body


def test_every_question_is_answered_from_the_findings(
    site: Site, caplog: pytest.LogCaptureFixture
):
    """Replaces "a question that matches nothing lists the questions that can be asked": every question gets the
    agent's account; the forms are not on the page's side (the field is kept, empty)."""
    caplog.set_level(logging.INFO)
    _ = _two_people(site)
    status, found = site.post("/api/ask", {"question": "what is the weather like"})
    assert status == 200 and found["account"] and found["sentences"]
    assert site.answerer.asked == 1
    assert "entries offered, fallback chosen" in caplog.text
    assert "what is the weather" not in caplog.text
    assert site.post("/api/ask", {"question": "  "})[0] == 400


def test_each_interview_turn_and_group_question_logs_the_figures_its_requests_used(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    """One line per interview turn and per group question: requests, tokens in and out, dollars. Never a word."""
    import httpx

    from construction_games.interview.agent import ModelAgent
    from construction_games.roles import client
    from construction_games.usage import body, send

    usage = {"prompt_tokens": 40, "completion_tokens": 10, "cost": 0.0125}

    def says(text: str) -> dict[str, Any]:
        return {
            "choices": [{"message": {"role": "assistant", "content": text}}],
            "usage": usage,
        }

    replies = [says("1\nWhat does it mean to you?")] * 40

    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=replies.pop(0))

    tally = Tally()
    on = client(KEY, transport=httpx.MockTransport(handle), tally=tally)

    class Sending:
        """An answerer whose one request goes through the same client (so the tally counts it)."""

        def write(self, brief: Brief) -> list[Draft]:
            del brief
            _ = send(on, "writer", body("vendor/m", [], 3000))
            return [Draft("A fixed paragraph.", ("r1",))]

    caplog.set_level(logging.INFO)
    site = Site(tmp_path / "data", ModelAgent("vendor/m", on), Sending(), tally=tally)
    try:
        _ = _two_people(site)
        caplog.clear()
        _ = say(site, begun(site), UNREAD)
        turns = [r.getMessage() for r in caplog.records if "interview turn" in r.getMessage()]  # fmt: skip
        caplog.clear()
        status, _found = site.post("/api/ask", {"question": UNREAD_BY_CATEGORIES})
    finally:
        site.stop()
        on.close()
    assert status == 200
    assert turns and all(
        re.fullmatch(
            r"interview turn used \d+ requests?, \d+ tokens in, \d+ tokens out, \$\d\.\d{4}",
            line,
        )
        for line in turns
    )
    asked = [r.getMessage() for r in caplog.records if "group question" in r.getMessage()]  # fmt: skip
    assert asked == [
        "group question used 1 request, 40 tokens in, 10 tokens out, $0.0125"
    ]
    assert "fixed paragraph" not in caplog.text and "weather" not in caplog.text


def test_a_writer_that_gives_nothing_usable_is_try_again_with_no_records():
    """Replaces "the records alone with the fixed note": no account is a plain notice, nothing of the findings."""
    for writer in (Mute(), Failing()):
        with tempfile.TemporaryDirectory() as raw:
            site = Site(Path(raw) / "data", answerer=writer)
            try:
                _ = _two_people(site)
                status, found = site.post(
                    "/api/ask", {"question": UNREAD_BY_CATEGORIES}
                )
            finally:
                site.stop()
        assert (status, found) == (503, {"notice": TRY_AGAIN})


def test_the_group_page_shows_how_a_record_was_read_with_the_shared_list(site: Site):
    """ "How it was read" is the shared ``readAs`` (``page.js``, tested by node: "Constructions" as before, then
    "Argument" only when a record has argument rows), given the record's entry and the grammar."""
    from construction_games.web import server as web

    _, _, page = site.request("GET", "/ask")
    assert (
        "readAs(entry, grammar)" in page and "function readAs(entry, grammar)" in page
    )
    own = (web.HERE / "ask.html").read_text(
        encoding="utf-8"
    )  # the page's own script lists nothing of its own
    assert "readAs(entry, grammar)" in own and '"Constructions"' not in own


def test_the_group_page_clears_the_last_answer_when_a_question_gets_a_notice(
    site: Site,
):
    """On a 503 the earlier question's paragraphs must not stay under the notice."""
    _, _, page = site.request("GET", "/ask")
    assert re.search(
        r'else \{\s*byId\("answer"\)\.replaceChildren\(\);\s*showNotice\(', page
    )


def test_the_group_page_shows_under_a_record_the_readings_it_counts_by_text(site: Site):
    """On request, under each record: each reading it counts as the shared card (its kind, the person's words) with
    its sentiment, put in with ``textContent`` (the shared ``card`` and ``el``); never a pseudonym (the API carries
    none either)."""
    _, _, page = site.request("GET", "/ask")
    assert "answer.readings" in page
    assert (
        "card({ state: reading.state, words: reading.words, argument: reading.argument }, GROUP_WORDS)"
        in page
    )
    assert "text: reading.sentiment" in page
    assert '" readings)"' in page  # the label counts readings, not people
    assert "innerHTML" not in page and ".person" not in page


# -- a statement's argument on the pages (spec 2f) --------------------------------------------------------------------


#: each person's meaning in the argument tests, by what they said: their meaning's reading tells their readings apart
#: in an analysis without its numbering
MEANINGS = {
    MEANING: "nobody owns it",
    OWN_MEANING: "a shared ledger",
    QUOTED_MEANING: "“no owner” at all",
}
#: three outlines of ``ARGUED_WORDS``, one per person where they must differ
OUTLINES = (
    ARGUED_CLAUSE,
    replace(ARGUED_CLAUSE, relations=()),
    Clause(ARGUED_WORDS, (Mark("modal", "would"),), ()),
)


def _interviewed_on(site: Site, meaning: str) -> str:
    """A new participant's finished interview: ``meaning``, then ``ARGUED`` as the position; its token."""
    token = begun(site)
    for text in (meaning, ARGUED):
        _ = say(site, token, text)
    assert site.post(f"/api/s/{token}/end", {})[0] == 200
    return token


def _argue(
    site: Site, kept: Mapping[str, Clause | None], dropped: Sequence[str] = ()
) -> None:
    """The site given an analysis of every logged session that kept, for ``ARGUED_WORDS``, the outline ``kept`` gives
    the person who said that meaning (None: none kept), each person's row found by their meaning's reading and not by
    any numbering; a person whose meaning is in ``dropped`` has no reading of ``ARGUED_WORDS`` in it (an analysis older
    than their line)."""
    made = analysed(site)
    by_words = {r.words: r.row for r in made.readings if r.state == "meaning"}
    whose = {by_words[MEANINGS[meaning]]: meaning for meaning in kept}
    site.analysed = replace(
        made,
        readings=tuple(
            r if r.words != ARGUED_WORDS else replace(r, argument=kept[whose[r.row]])
            for r in made.readings
            if r.words != ARGUED_WORDS or whose[r.row] not in dropped
        ),
    )


def _argued(
    site: Site, kept: Mapping[str, Clause | None], dropped: Sequence[str] = ()
) -> dict[str, str]:
    """One finished interview per meaning of ``kept`` (``_interviewed_on``), then the analysis ``_argue`` gives; the
    tokens by meaning."""
    tokens = {meaning: _interviewed_on(site, meaning) for meaning in kept}
    _argue(site, kept, dropped)
    return tokens


def _argument_of(site: Site, token: str) -> object:
    """The argument my view sends with the person's position line (None: no field)."""
    (row,) = mine(site, token)
    [position] = [line for line in row["lines"] if line["state"] == "position"]
    assert position["words"] == ARGUED_WORDS
    return position.get("argument")


def _no_id(site: Site, body: str) -> None:
    """Nothing in ``body`` names a person, a session, a key, a row, a pseudonym or a construction."""
    for entry in tokens_of(site.data).values():
        assert entry["person"] not in body
        assert not any(session in body for session in entry["sessions"])
    assert "|" not in body and "row-" not in body and not re.search(r"\bP\d+\b", body)
    assert "cxn." not in body and "arg." not in body and "score" not in body


def test_my_views_line_carries_its_statements_argument_in_the_persons_words_and_a_bare_line_none(
    site: Site,
):
    """A line whose statement the analysis kept an argument for carries it (``argument``: its marks, each the person's
    own word and ``not`` for a negation, negations first; its relations, each with the connective as written, its
    clause's words, marks and relations); a line with none is exactly as before. No key, id or construction."""
    token = _argued(site, {MEANING: ARGUED_CLAUSE})[MEANING]
    status, view = site.get(f"/api/me/{token}")
    assert status == 200
    (row,) = view["sessions"]
    assert row["lines"] == [
        {
            "state": "meaning",
            "words": "nobody owns it",
            "depth": 0,
            "parent": None,
            "said": MEANING,
        },
        {
            "state": "position",
            "words": ARGUED_WORDS,
            "depth": 1,
            "parent": None,
            "said": ARGUED,
            "argument": ARGUED_ROW,
        },
    ]
    _no_id(site, json.dumps(view))
    # the interview page is unchanged: it is sent no argument
    status, session = site.get(f"/api/s/{token}")
    assert status == 200 and session["finished"]
    assert "argument" not in json.dumps(session)


def test_a_bare_argument_or_none_kept_leaves_my_views_line_as_it_was(tmp_path: Path):
    """A bare outline ("keep the statement whole") and no argument kept are the same on the page: no field."""
    for at, kept in enumerate((bare(ARGUED_WORDS), None)):
        site = Site(tmp_path / f"data-{at}")
        try:
            token = _argued(site, {MEANING: kept})[MEANING]
            (row,) = mine(site, token)
        finally:
            site.stop()
        assert all(set(line) == {"state", "words", "depth", "parent", "said"} for line in row["lines"])  # fmt: skip
        assert [line["words"] for line in row["lines"]] == [
            "nobody owns it",
            ARGUED_WORDS,
        ]


def test_two_people_who_said_the_same_words_each_see_their_own_argument(
    tmp_path: Path,
):
    """My view joins a line to its argument exactly: the person's row in the analysis, the place and the words. Two
    people who said the same words at one place, argued apart (two picks), each see their own; one with none kept sees
    none, beside one who has one."""
    for at, kept in enumerate(
        (
            {MEANING: OUTLINES[0], OWN_MEANING: OUTLINES[1]},
            {MEANING: OUTLINES[1], OWN_MEANING: OUTLINES[0]},
            {MEANING: OUTLINES[0], OWN_MEANING: None},
        )
    ):
        site = Site(tmp_path / f"data-{at}")
        try:
            tokens = _argued(site, kept)
            for meaning, token in tokens.items():
                assert _argument_of(site, token) == argument_row(kept[meaning])
                _no_id(site, json.dumps(site.get(f"/api/me/{token}")[1]))
        finally:
            site.stop()


def test_a_line_with_no_reading_of_its_own_in_the_analysis_shows_no_argument(
    site: Site,
):
    """A line for which the person has no reading in the snapshot (an analysis older than the line) shows none, even
    when another person's identical words at the same place have one kept."""
    tokens = _argued(
        site, {MEANING: OUTLINES[0], OWN_MEANING: OUTLINES[0]}, dropped=(MEANING,)
    )
    assert site.analysed is not None
    assert [r.argument for r in site.analysed.readings if r.words == ARGUED_WORDS] == [
        OUTLINES[0]
    ]
    assert _argument_of(site, tokens[MEANING]) is None
    assert _argument_of(site, tokens[OWN_MEANING]) == ARGUED_ROW


def test_the_rows_are_numbered_from_the_sessions_logged_never_from_the_tokens(
    tmp_path: Path,
):
    """An analysis numbers its people by every session it covered, whether or not a token names it (``chat.py``
    begins sessions outside the tokens). A covered session of a person no token names, whose id sorts first, shifts
    everyone else's row: each still sees their own argument."""
    data = tmp_path / "data"
    site = Site(data)
    try:
        tokens = {meaning: _interviewed_on(site, meaning) for meaning in MEANINGS}
    finally:
        site.stop()
    held = tokens_of(data)
    person = {meaning: held[token]["person"] for meaning, token in tokens.items()}
    outside = min(person, key=person.__getitem__)
    _ = (data / "tokens.json").write_text(
        json.dumps({t: e for t, e in held.items() if e["person"] != person[outside]}),
        encoding="utf-8",
    )
    kept = dict(zip(MEANINGS, OUTLINES, strict=True))
    again = Site(data)
    try:
        _argue(again, kept)
        assert (
            again.analysed is not None
            and len({r.row for r in again.analysed.readings}) == 3
        )
        for meaning, token in tokens.items():
            if meaning != outside:
                assert _argument_of(again, token) == argument_row(kept[meaning]), (
                    meaning
                )
                _no_id(again, json.dumps(again.get(f"/api/me/{token}")[1]))
    finally:
        again.stop()


def _logged_sessions(data: Path, *sessions: tuple[str, str]) -> None:
    """One finished session per ``(session id, person id)``, each on its own log (made-up ids)."""
    for sid, person in sessions:
        log = InputLog(data / "logs" / f"{sid}.jsonl")
        log.append(Event("asked", sid, person, TOPICS[0], 1, state="meaning", about=TOPICS[0]))  # fmt: skip
        log.append(Event("closed", sid, person, TOPICS[0], 2))


def test_the_rows_are_numbered_by_the_sessions_the_analysis_covered_alone(
    tmp_path: Path,
):
    """``_rows`` numbers a person by the sorted ids of the people of the sessions the snapshot covers, as the analysis
    numbered them: a session logged since (a person whose id sorts first) shifts no one, and a covered session is
    found in whichever log holds it."""
    _logged_sessions(tmp_path, ("s-a", "p-a"), ("s-b", "p-b"), ("s-c", "p-c"))
    assert server._rows(tmp_path, ["s-b", "s-c"]) == {"p-b": "row-1", "p-c": "row-2"}  # pyright: ignore[reportPrivateUsage]
    assert server._rows(tmp_path, ["s-c", "s-a", "s-b"]) == {
        "p-a": "row-1",
        "p-b": "row-2",
        "p-c": "row-3",
    }  # pyright: ignore[reportPrivateUsage]
    assert server._rows(tmp_path, []) == {}  # pyright: ignore[reportPrivateUsage]


def test_a_covered_session_whose_log_is_missing_joins_no_one_and_says_so_in_counts(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    """A covered session whose log is gone leaves the numbering unknown: ``_rows`` joins no one (never another
    person's row), and one WARNING says so in counts alone. On my view every line is then bare: nobody's outline."""
    _logged_sessions(tmp_path, ("s-b", "p-b"), ("s-c", "p-c"))
    with caplog.at_level(logging.WARNING, logger="construction_games.web.server"):
        assert server._rows(tmp_path, ["s-a", "s-b", "s-c"]) == {}  # pyright: ignore[reportPrivateUsage]
    [record] = caplog.records
    assert (
        record.getMessage()
        == "my view joins no argument (1 covered session is not logged)"
    )
    site = Site(tmp_path / "data")
    try:
        tokens = _argued(site, {MEANING: OUTLINES[0], OWN_MEANING: OUTLINES[1]})
        assert all(
            _argument_of(site, t) is not None for t in tokens.values()
        )  # the control
        [gone] = tokens_of(site.data)[tokens[MEANING]]["sessions"]
        (site.data / "logs" / f"{gone}.jsonl").unlink()
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="construction_games.web.server"):
            assert _argument_of(site, tokens[OWN_MEANING]) is None
        assert [r.getMessage() for r in caplog.records] == [
            "my view joins no argument (1 covered session is not logged)"
        ]
        _no_id(site, json.dumps(site.get(f"/api/me/{tokens[OWN_MEANING]}")[1]))
    finally:
        site.stop()


def test_the_group_page_is_sent_a_readings_argument_and_a_bare_reading_as_before(
    tmp_path: Path,
):
    """Under a record, a reading whose argument was kept carries it as my view's line does; every other reading is
    its kind, words and sentiment alone. No pseudonym, key, id or construction."""
    site = Site(tmp_path / "data")
    try:
        _ = _argued(site, {MEANING: ARGUED_CLAUSE})
        status, found = site.post("/api/ask", {"question": UNREAD_BY_CATEGORIES})
    finally:
        site.stop()
    assert status == 200
    under = [r for record in found["readings"] for r in record]
    argued = [r for r in under if r["words"] == ARGUED_WORDS]
    assert argued and all(
        r == {"state": "position", "words": ARGUED_WORDS, "sentiment": None, "argument": ARGUED_ROW}
        for r in argued
    )  # fmt: skip
    assert all(set(r) == {"state", "words", "sentiment"} for r in under if r["words"] != ARGUED_WORDS)  # fmt: skip
    _no_id(site, json.dumps(found))


def test_the_group_page_holds_no_list_of_questions_that_can_be_asked(site: Site):
    _, _, page = site.request("GET", "/ask")
    assert "can be asked" not in page and "matches nothing" not in page
    assert 'class="forms"' not in page and "You can also ask" not in page


@pytest.mark.parametrize("command", [["--port", "0"], ["--host", "127.0.0.1"]])
def test_serving_without_a_model_is_refused_with_one_line(
    command: list[str],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
):
    def never(*args: object, **kwargs: object) -> object:
        raise AssertionError("an engine was built")

    monkeypatch.setattr("construction_games.web.server.RuntimeEngine", never)
    assert main(command, data_dir=tmp_path) == 2
    assert (
        capsys.readouterr().err.strip()
        == "--model is required: the agent is the interface."
    )


def test_a_withheld_answer_says_its_fixed_message_only(
    site: Site, monkeypatch: pytest.MonkeyPatch
):
    def withheld(*args: object, **kwargs: object) -> object:
        raise RecheckFault(FAULT)

    _ = _two_people(site)
    monkeypatch.setattr("construction_games.web.server.answer", withheld)
    assert site.post("/api/ask", {"question": UNREAD_BY_CATEGORIES}) == (
        200,
        {"withheld": FAULT, "analysed": line(site.analysed)},
    )


def test_with_no_analysis_the_group_page_says_the_material_has_not_been_analysed_yet(
    site: Site,
):
    _ = _two_people(site)
    site.analysed = None
    assert site.post("/api/ask", {"question": UNREAD_BY_CATEGORIES}) == (
        200,
        {"analysed": NOT_ANALYSED},
    )
    assert site.answerer.asked == 0


def test_the_answer_comes_from_the_analysis_not_from_the_logs_as_they_are_now(
    site: Site,
):
    """Turns given after the analysis are in no answer until the next one: the server reads, it does not analyse."""
    _ = _two_people(site)
    before = site.post("/api/ask", {"question": UNREAD_BY_CATEGORIES})
    third = begun(site)
    _ = say(site, third, QUOTED_MEANING)
    assert site.post("/api/ask", {"question": UNREAD_BY_CATEGORIES}) == before
    site.analysed = analysed(site)
    after = site.post("/api/ask", {"question": UNREAD_BY_CATEGORIES})[1]
    assert after["analysed"].endswith("which covers 3 people.")


def test_the_server_never_builds_a_category_grammar(
    site: Site, monkeypatch: pytest.MonkeyPatch
):
    """Whatever it serves (an interview, my view, a member check, a question to the group), the server builds no
    category grammar: the analysis categorised, and the snapshot holds what it found."""
    built: list[object] = []

    def builder(*args: object, **kwargs: object) -> object:
        built.append(args)
        raise AssertionError("the server built a category grammar")

    for where in ("category_grammar", "categories"):
        monkeypatch.setattr(
            f"construction_games.analysis.{where}.build_categories", builder
        )
    token = _interviewed(site)
    assert mine(site, token)[0]["ready"]
    assert check(site, token)[0] == 200
    _ = _two_people(site)
    assert site.post("/api/ask", {"question": UNREAD_BY_CATEGORIES})[0] == 200
    assert built == []


def test_the_map_of_what_the_group_covered_is_counts_and_holds_no_id_or_word(
    site: Site,
):
    """``GET /api/map`` (no token, as ``/ask``): every topic and every state, and for each place how many people hold
    a reading there (``snapshot.places``), with the line a place needs to be thick; integers only, and no row, no
    pseudonym, no session id and no word of anyone (the fixture's every text is "words …")."""
    from tests.analysis.test_findings import SIX
    from tests.analysis.test_snapshot import made

    site.analysed = made()
    status, headers, text = site.request("GET", "/api/map")
    assert status == 200
    assert headers["content-security-policy"].startswith("default-src 'none'")
    found = json.loads(text)
    assert set(found) == {"topics", "states", "people", "thick"}
    assert found["topics"] == list(TOPICS)
    assert found["states"] == list(STATES)
    assert found["thick"] == 2
    assert list(found["people"]) == list(TOPICS)
    assert all(list(row) == list(STATES) for row in found["people"].values())
    assert all(type(n) is int for row in found["people"].values() for n in row.values())  # fmt: skip
    assert found["people"] == snapshots.places(site.analysed)
    assert found["people"]["ethereum"]["reason"] == 4
    assert "row-" not in text and not re.search(r"\bP\d+\b", text)
    assert not any(session in text for session in site.analysed.sessions)
    assert "words" not in text and not any(said in text for said in SIX.texts)
    assert not any(r.words in text for r in site.analysed.readings)


def test_the_map_counts_the_people_of_the_analysis_and_none_of_their_words(
    site: Site,
):
    """Two people, both with a meaning of decentralization, one with a position: two and one, and nothing of what
    they said, of their tokens or of their sessions."""
    tokens = _two_people(site)
    status, found = site.get("/api/map")
    assert status == 200
    held = found["people"]["decentralization"]
    assert (held["meaning"], held["position"], held["reason"]) == (2, 1, 0)
    assert sum(n for row in found["people"].values() for n in row.values()) == 3
    body = json.dumps(found)
    for words in (MEANING, HOLD, OWN_MEANING, "nobody owns it", "a shared ledger", "too slow"):  # fmt: skip
        assert words not in body
    for token in tokens:
        assert token not in body
    for entry in tokens_of(site.data).values():
        assert entry["person"] not in body
        assert not any(session in body for session in entry["sessions"])


def test_with_no_analysis_the_map_is_the_notice_the_page_says_elsewhere(site: Site):
    site.analysed = None
    assert site.get("/api/map") == (200, {"notice": NOT_ANALYSED})


def test_the_graph_route_serves_the_snapshot_and_says_so_when_there_is_no_analysis(
    site: Site,
):
    """``GET /api/graph`` (no token): the snapshot's graph (``analysis.graph.group_graph``) under the page's policy,
    and with no analysis the notice ``/api/map`` gives."""
    from construction_games.analysis.graph import group_graph
    from tests.analysis.test_snapshot import made

    site.analysed = made()
    status, headers, text = site.request("GET", "/api/graph")
    assert status == 200
    assert headers["content-security-policy"].startswith("default-src 'none'")
    assert json.loads(text) == json.loads(json.dumps(group_graph(site.analysed)))
    assert json.loads(text)["nodes"]
    site.analysed = None
    assert site.get("/api/graph") == (200, {"notice": NOT_ANALYSED})


def test_a_record_names_the_nodes_it_counts(tmp_path: Path):
    """Under each record of an answer (same order as ``readings``) are the ids of the graph's nodes it counts, every
    one an id of ``/api/graph``'s nodes; a record counts at least one."""
    site = Site(tmp_path / "data", answerer=Scripted(Draft("Two meanings.", ("r1",))))
    try:
        from tests.analysis.test_snapshot import made

        site.analysed = (
            made()
        )  # categories and findings: the two people's analysis has none
        status, found = site.post(
            "/api/ask", {"question": "where does the group split on ethereum"}
        )
        graph = site.get("/api/graph")[1]
    finally:
        site.stop()
    assert status == 200
    ids = {n["id"] for n in graph["nodes"]} | {o["id"] for o in graph["other"]}
    said = {n["id"]: n["said"] for n in [*graph["nodes"], *graph["other"]]}
    assert ids and len(found["nodes"]) == len(found["references"]) > 0
    assert any(found["nodes"])
    for under, shown_here in zip(found["nodes"], found["readings"], strict=True):
        for (
            reading
        ) in shown_here:  # every reading a record shows is under one of its nodes
            assert any(reading in said[i] for i in under)


def test_a_records_nodes_are_exactly_its_cells_columns_and_its_unanticipated_places():
    """Under each record: the sorted ids of its cells' columns; an unanticipated record (it rests on no cell) names the
    ``other`` entry of its place instead, and so is never empty."""
    from construction_games.agent.answer import answer
    from construction_games.agent.harness import readings_of
    from construction_games.analysis.graph import OTHER, node_id
    from tests.analysis.test_snapshot import made

    s = made()
    ground = s.ground()
    grammar = fake_grammar()
    kinds: set[str] = set()
    for finding in s.findings:
        got = answer("x", [finding], grammar, Scripted(Draft("t", ("r1",))), ground)
        if not got.references:
            continue
        kinds.add(finding.kind)
        expected = {node_id(c) for _, c in finding.cells}
        expected |= {
            node_id((r.topic, r.state, OTHER))
            for r in readings_of(finding, ground)
            if r.category is None
        }
        assert got.nodes == [sorted(expected)]
        if finding.kind == "unanticipated":
            assert got.nodes[0] and any(got.readings[0])
    assert "unanticipated" in kinds and len(kinds) > 3


def test_the_map_logs_one_line_its_route_and_status(
    site: Site, caplog: pytest.LogCaptureFixture
):
    """The request line every route logs (the route, the status and the time taken), and nothing of the counts."""
    from tests.analysis.test_snapshot import made

    site.analysed = made()
    with caplog.at_level(logging.INFO):
        caplog.clear()
        assert site.get("/api/map")[0] == 200
        deadline = time.monotonic() + 2
        while not caplog.records and time.monotonic() < deadline:
            time.sleep(0.01)  # the line is logged once the reply is sent
        time.sleep(0.05)
        said = [record.getMessage() for record in caplog.records]
    assert len(said) == 1, said
    assert re.fullmatch(r"GET /api/map 200 \d+ms", said[0])


def test_the_map_is_served_while_a_turn_holds_the_lock(site: Site):
    """It reads the snapshot alone, as a question to the group does."""
    from tests.analysis.test_snapshot import made

    site.analysed = made()
    held = cast(Any, site.server).site.lock
    held.acquire()
    try:
        status, found = site.get("/api/map")
    finally:
        held.release()
    assert status == 200 and found["thick"] == 2


def test_a_question_to_the_group_is_answered_while_a_turn_holds_the_lock(site: Site):
    """The answer reads the snapshot alone, so it waits for no interview (ruling 4)."""
    _ = _two_people(site)
    held = cast(Any, site.server).site.lock
    held.acquire()
    try:
        status, found = site.post("/api/ask", {"question": UNREAD_BY_CATEGORIES})
    finally:
        held.release()
    assert status == 200 and found["sentences"]


def test_an_analysis_that_reads_a_correction_under_the_same_grammar_reopens_the_card(
    tmp_path: Path,
):
    """An analysis notes the analyst's reading of a correction no form read (an ``agent_fill`` naming its turn) and
    leaves the grammar as it was: under it, the reading is in the tree, the correction no longer pending, and the
    card open again, once."""
    site = Site(tmp_path / "data")
    try:
        token = _interviewed(site)
        assert check(site, token, (1, FINE))[0] == 200
        [pending] = mine(site, token)[0]["pending"]
        assert pending["instead"] == FINE
    finally:
        site.stop()
    log = InputLog(tmp_path / "data" / "logs" / f"{session_of(site, token)}.jsonl")
    last = log.events()[-1]
    start = FINE.index("fine for us")
    note = replace(
        last,
        kind="agent_fill",
        seq=last.seq + 1,
        text=None,
        state="position",
        about="decentralization",
        span=(start, start + len("fine for us")),
        model="m-analyst",
        turn=last.seq,
    )
    log.append(note)
    again = Site(tmp_path / "data")
    again.analysed = covering({session_of(again, token): note.seq})
    try:
        (row,) = mine(again, token)
        assert [line["words"] for line in row["lines"]] == [
            "nobody owns it",
            "fine for us",
            "handoffs",
        ]
        assert (row["open"], row["pending"]) == (True, [])
        assert check(again, token) == (200, {"checked": "kept"})
        assert not mine(again, token)[0]["open"]
    finally:
        again.stop()


def test_a_session_an_older_version_logged_is_not_on_my_view(tmp_path: Path):
    data = tmp_path / "data"
    token = mint(data)["decentralization"]
    session = "s-000000000old"
    person = tokens_of(data)[token]["person"]
    held = json.loads((data / "tokens.json").read_text(encoding="utf-8"))
    held[token]["sessions"] = [session]
    (data / "tokens.json").write_text(json.dumps(held), encoding="utf-8")
    log = InputLog(data / "logs" / f"{session}.jsonl")
    log.append(Event("reflected", session, person, TOPIC, 1, state="meaning", about=TOPIC))  # fmt: skip
    log.append(Event("closed", session, person, TOPIC, 2))
    site = Site(data)
    try:
        assert mine(site, token) == []
    finally:
        site.stop()
