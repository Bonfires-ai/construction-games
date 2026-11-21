"""One small study, offline, on the engine: three scripted participants talk to the template interviewer through the
server's API; the material is analysed; each looks over their view (one rejects a line, one corrects a line, one keeps
it all); it is analysed again; the team asks the group; and the study reports how it went. No model: every role is its
offline stand-in. The seed is small and invented (four forms; three position categories the forms carry, and one
meaning category no form carries, read only by its category grammar from its phrasing, as every category of the
shipped seed is read), so each build is quick."""

from __future__ import annotations

import http.client
import json
import re
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from construction_games.agent.harness import Brief, Draft
from construction_games.analysis.snapshot import Snapshot, load
from construction_games.growth.versions import Versions
from construction_games.interview.agent import TemplateAgent
from construction_games.roles import NoCategories, NoForms, NoNotes, NoPicks
from construction_games.seed.model import Form, Seed, Step
from construction_games.study import analyse, main, said
from construction_games.web.server import head_grammar, make_server, mint
from tests.growth.test_versions import category

TOPIC = "decentralization"


def hold(text: str, category_id: str) -> Form:
    return Form(
        f"{{X}} is {text}", (Step("hold", {"about": "{X}", "text": text}, category_id),)
    )


SEED = Seed(
    categories=(
        replace(category("m-owned", "meaning"), says=("nobody owns it",)),
        category("p-slow", "position"),
        category("p-costly", "position"),
        category("p-fragile", "position"),
    ),
    forms=(
        Form("{X} means {Y}", (Step("mean", {"about": "{X}", "text": "{Y}"}),)),
        hold("too slow", "p-slow"),
        hold("too costly", "p-costly"),
        hold("too fragile", "p-fragile"),
    ),
    terms=(),
)
MEANING = "decentralization means nobody owns it."
#: each participant's position; the first rejects it at their member check, the second corrects it
POSITIONS = (
    "decentralization is too fragile.",
    "decentralization is too slow.",
    "decentralization is too slow.",
)
CORRECTION = "Decentralization is too costly."
WORDS = (
    MEANING,
    *POSITIONS,
    CORRECTION,
    "nobody owns it",
    "too fragile",
    "too slow",
    "too costly",
)


class FixedParagraph:
    """The offline double of the group's agent: one fixed paragraph resting on the first record."""

    def write(self, brief: Brief) -> list[Draft]:
        del brief
        return [Draft("A fixed paragraph.", ("r1",))]


class Page:
    """The server over the data dir, serving in a thread, as ``python -m construction_games.web.server`` serves it:
    the head grammar version built on the engine, the latest analysis read once, the template interviewer and no
    account."""

    def __init__(self, data: Path, engine: Any) -> None:
        self.snapshot: Snapshot | None = load(data)
        self.server = make_server(
            data,
            head_grammar(data, SEED, engine),
            TemplateAgent(),
            FixedParagraph(),
            port=0,
            analysed=lambda: self.snapshot,
        )
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def call(self, method: str, path: str, payload: object = None) -> tuple[int, Any]:
        connection = http.client.HTTPConnection(
            "127.0.0.1", self.server.server_address[1], timeout=60
        )
        body = None if payload is None else json.dumps(payload).encode()
        connection.request(method, path, body=body)
        reply = connection.getresponse()
        found = (reply.status, json.loads(reply.read().decode()))
        connection.close()
        return found

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()


@contextmanager
def serving(data: Path, engine: Any) -> Iterator[Page]:
    page = Page(data, engine)
    try:
        yield page
    finally:
        page.stop()


def offline(data: Path, engine: Any, said_as_it_went: list[str] | None = None) -> Any:
    say = said_as_it_went.append if said_as_it_went is not None else (lambda _: None)
    return analyse(
        data, SEED, engine, NoForms(), NoCategories(), NoNotes(), NoPicks(), say=say
    )


def columns(snapshot: Snapshot) -> set[str]:
    """The categories any finding names: by a cell it rests on or in its slots."""
    held = {column[2] for found in snapshot.findings for _, column in found.cells}
    return held | {
        v
        for found in snapshot.findings
        for v in found.text_slots.values()
        if isinstance(v, str)
    }


@pytest.mark.needs_fcg
def test_a_small_study_runs_end_to_end_offline(
    interview_engine: Any, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    data = tmp_path / "data"
    tokens = [mint(data, (TOPIC,))[TOPIC] for _ in POSITIONS]
    # the interviews
    with serving(data, interview_engine) as page:
        for token, position in zip(tokens, POSITIONS, strict=True):
            assert page.call("GET", f"/api/s/{token}")[0] == 200
            for text in (MEANING, position):
                assert (
                    page.call("POST", f"/api/s/{token}/say", {"text": text})[0] == 200
                )
            assert page.call("POST", f"/api/s/{token}/end", {})[1]["finished"]
        assert (
            page.call("GET", f"/api/me/{tokens[0]}")[1]["sessions"][0]["ready"] is False
        )
    # the first analysis
    first = offline(data, interview_engine)
    assert (first.covered, first.people, len(first.passes)) == (3, 3, 1)
    assert first.snapshot is not None and "p-fragile" in columns(first.snapshot)
    # the meaning is categorised by the category grammar alone: three people hold it, and they agree
    assert "m-owned" in columns(first.snapshot)
    assert any(
        f.kind == "consensus" and f.text_slots.get("category") == "m-owned"
        for f in first.snapshot.findings
    )
    assert "p-costly" not in columns(first.snapshot)
    assert Versions(data / "versions").head() is not None
    # each looks over their view: one rejects a line, one corrects a line, one keeps it all
    with serving(data, interview_engine) as page:
        assert (
            page.snapshot is not None
            and page.snapshot.grammar == first.snapshot.grammar
        )
        for n, token in enumerate(tokens):
            [row] = page.call("GET", f"/api/me/{token}")[1]["sessions"]
            assert row["ready"] and row["open"]
            words = [line["words"] for line in row["lines"]]
            not_quite: list[dict[str, object]] = []
            if n == 0:
                not_quite = [{"line": words.index("too fragile"), "instead": ""}]
            elif n == 1:
                not_quite = [{"line": words.index("too slow"), "instead": CORRECTION}]
            body = {
                "topic": TOPIC,
                "nth": 0,
                "shown": row["shown"],
                "not_quite": not_quite,
            }
            assert page.call("POST", f"/api/me/{token}/check", body)[0] == 200
        assert not page.call("GET", f"/api/me/{tokens[2]}")[1]["sessions"][0]["open"]
    # the second analysis reads the member checks
    progress: list[str] = []
    second = offline(data, interview_engine, progress)
    assert second.snapshot is not None and len(second.passes) >= 1
    assert progress[0].startswith("Pass 1 begins over 3 finished sessions;")
    # between a pass's lines, only its category picks say when they begin and what they filed
    done = next(at for at, p in enumerate(progress) if p.startswith("Pass 1 done, version "))  # fmt: skip
    assert all(p.startswith("Pass 1") for p in progress[: done + 1])
    categorising = next(
        at
        for at, p in enumerate(progress)
        if p.startswith("Categorising every reading")
    )
    # then the sentiment picks say how many readings they pick for
    assert all(
        p.startswith("Sentiment picks begin") for p in progress[categorising + 1 : -1]
    )
    # the offline picker codes each reading no category reads "none of these", and every reading "neutral"
    assert progress[-1].startswith("Sentiment picked for ") and " 0 picks failed;" in progress[-1]  # fmt: skip
    assert second.corrections == (
        1,
        0,
        0,
    )  # the correction is read by the grammar's forms
    assert "p-fragile" not in columns(
        second.snapshot
    )  # the rejected line is in no finding
    assert "p-costly" in columns(second.snapshot)  # the correction's reading is
    lines = said(second, data)
    assert (
        "Corrections: 1 read by the grammar's forms, 0 noted by the analyst, 0 left unread."
        in lines
    )
    # the team asks the group
    with serving(data, interview_engine) as page:
        question = "which positions on decentralization have reasons behind them"
        status, found = page.call("POST", "/api/ask", {"question": question})
    assert (
        status == 200 and found["sentences"] and found["account"]
    )  # the double's paragraph
    assert found["analysed"].endswith("which covers 3 people.")
    body = json.dumps(found)
    held = json.loads((data / "tokens.json").read_text(encoding="utf-8"))
    assert not any(
        e["person"] in body or any(s in body for s in e["sessions"])
        for e in held.values()
    )
    # people's words are under the records (each reading's words and sentiment) and nowhere else; no pseudonym
    assert len(found["readings"]) == len(found["references"])
    outside = json.dumps({k: v for k, v in found.items() if k != "readings"})
    assert not any(words in outside for words in WORDS)
    assert not re.search(r"\bP\d+\b", body)
    # how the study went
    _ = capsys.readouterr()
    assert main(["report"], data_dir=data) == 0
    printed = capsys.readouterr().out
    for expected in (
        "Sessions: 3 people; 3 finished sessions, 0 still open.",
        "Member check: 3 of the 3 people with a finished session have looked over their view; 0 have not.",
        "Lines looked over: 4 kept, 1 corrected, 1 rejected.",
        "Read per grammar version, of what people said:",
        "Did the grammar stop finding anything new: yes;",
        f"  {TOPIC}: meaning 3 thick, position 2 thick,",
        "Categories the group's readings touched: 3 of the 4 from the seed, 0 of the 0 grown.",
    ):
        assert expected in printed, expected
    assert not any(words in printed for words in WORDS)
    print(
        "\n".join(["-- analyse, the second time --", *lines, "-- report --", printed])
    )
