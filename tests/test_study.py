"""``study analyse`` without an engine: what it refuses, what it says with nothing (new) to read, what makes it run a
pass, and its passes to saturation (the batch scripted). The whole path on the engine is the dry run
(``tests/test_dry_run.py``). Persons, sessions and sentences are invented."""

from __future__ import annotations

import json
import os
import re
import signal
import socket
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import pytest

from construction_games import roles, study
from construction_games.analysis.categories import (
    LABEL_KNOWN,
    READS_TOO_FEW,
    Categories,
    Category,
    CategorySet,
    add_categories,
    grown,
    seed_categories,
)
from construction_games.analysis.codes import (
    CODES,
    NONE_OF_THESE,
    SENTIMENTS,
    Code,
    Coded,
    key,
    load_codes,
    pick_category,
    save_codes,
)
from construction_games.analysis.snapshot import (
    OLDER,
    SNAPSHOT,
    Snapshot,
    load,
    make,
    write,
)
from construction_games.analysis.table import sessions_of
from construction_games.growth.batch import BatchReport
from construction_games.growth.replay import Replayed
from construction_games.growth.versions import Versions, root
from construction_games.interview.log import Event, InputLog, Line
from construction_games.interview.schema import STATES
from construction_games.roles import NoCategories, NoForms, NoJson, NoNotes, NoPicks
from construction_games.seed.model import Seed
from construction_games.study import analyse, main, said
from construction_games.usage import CostLimit, CutOff, ModelError, Tally, Used
from tests.analysis.test_categories import (
    CategoryCall,
    FakeCategoryProposer,
    agent_meaning,
    proposing,
)
from tests.growth.test_batch import SEED, TOPIC, asked, closed
from tests.growth.test_batch import said as turn
from tests.growth.test_versions import UntouchableEngine, category, grammar_with

KEY = "sk-or-test-0123456789abcdef"
MADE = "2026-11-20T10:04:31+00:00"


def logged(data: Path, *events: Event) -> None:
    """Each session's events on its own log, as the server keeps them."""
    for event in events:
        InputLog(data / "logs" / f"{event.session}.jsonl").append(event)


def finished(session: str, person: str) -> list[Event]:
    return [
        asked(session, person, 1, "meaning", TOPIC),
        turn(session, person, 2, "decentralization means nobody owns it."),
        closed(session, person, 3),
    ]


def offline(data: Path) -> study.Analysis:
    return analyse(
        data,
        SEED,
        UntouchableEngine(),  # pyright: ignore[reportArgumentType]
        NoForms(),
        NoCategories(),
        NoNotes(),
        NoPicks(),
    )


@pytest.fixture
def listening() -> Iterator[int]:
    """A port something listens on (an ephemeral one, standing for the engine's while the server is up)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as held:
        held.bind(("127.0.0.1", 0))
        held.listen()
        yield held.getsockname()[1]


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def test_analyse_refuses_while_the_engines_port_is_in_use(
    tmp_path: Path, listening: int, capsys: pytest.CaptureFixture[str]
):
    logged(tmp_path, *finished("s-1", "p-1"))
    before = sorted(tmp_path.rglob("*"))
    assert (
        main(["analyse", "--model", "vendor/m"], data_dir=tmp_path, port=listening) == 1
    )
    err = capsys.readouterr().err
    assert f"port {listening} is in use" in err and "Stop the server" in err
    assert sorted(tmp_path.rglob("*")) == before


def test_analyse_without_a_model_is_refused_with_one_line_and_starts_no_engine(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
):
    def never(*args: object, **kwargs: object) -> object:
        raise AssertionError("an engine was built")

    monkeypatch.setattr(study, "RuntimeEngine", never)
    assert main(["analyse"], data_dir=tmp_path, port=free_port()) == 2
    assert (
        capsys.readouterr().err.strip()
        == "--model is required: the agent is the interface."
    )


def test_a_model_needs_its_key_and_the_key_is_never_printed(
    tmp_path: Path,
    listening: int,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    assert (
        main(["analyse", "--model", "vendor/m"], data_dir=tmp_path, port=free_port())
        == 2
    )
    assert "needs OPENROUTER_API_KEY" in capfd.readouterr().err
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
    assert (
        main(["analyse", "--model", "vendor/m"], data_dir=tmp_path, port=listening) == 1
    )
    out, err = capfd.readouterr()
    assert KEY not in out + err
    assert not (tmp_path / SNAPSHOT).exists()


def test_with_nothing_to_analyse_it_writes_a_snapshot_that_says_so(tmp_path: Path):
    """No finished session: a snapshot that covers none, written with no engine. A session still open is left for the
    next analysis, and one an older version logged is left out; each is counted in one line."""
    logged(
        tmp_path,
        asked("s-open", "p-1", 1, "meaning", TOPIC),
        Event("reflected", "s-old", "p-2", TOPIC, 1, state="meaning", about=TOPIC),
        closed("s-old", "p-2", 2),
    )
    made = offline(tmp_path)
    assert (made.covered, made.open, made.older, made.passes) == (0, 1, 1, ())
    kept = load(tmp_path)
    assert kept is not None and kept == made.snapshot
    assert (dict(kept.sessions), kept.people, kept.passes) == ({}, 0, 0)
    assert kept.grammar == root(SEED).hash
    lines = said(made, tmp_path)
    assert lines[:3] == [
        "Read 0 finished sessions of 0 people.",
        "1 session is still open: left for the next analysis.",
        "1 session logged by an older version left out.",
    ]
    assert "Nothing to analyse yet: the snapshot says so." in lines


def test_a_session_left_open_with_an_answer_is_closed_and_analysed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """At the start of an analysis, a session that holds at least one answer and no close gets the close, as the
    harness writes it at an ordinary end (the next ``seq``, the grammar it was asked under), so it is analysed. One
    with no answer stays open; one an older version logged is left as it is. One progress line says how many."""
    logged(
        tmp_path,
        replace(asked("s-left", "p-1", 1, "meaning", TOPIC), grammar="g-asked"),
        turn("s-left", "p-1", 2, "decentralization means nobody owns it."),
        replace(asked("s-left", "p-1", 3, "position", TOPIC), grammar="g-asked"),
        asked("s-empty", "p-2", 1, "meaning", TOPIC),
        Event("reflected", "s-old", "p-3", TOPIC, 1, state="meaning", about=TOPIC),
        turn("s-old", "p-3", 2, "decentralization means nobody owns it."),
    )
    monkeypatch.setattr(study, "run_batch", each_pass_asks(()))
    monkeypatch.setattr(study, "build_version", lambda *args: grammar_with({}))
    monkeypatch.setattr(study, "_read", lambda *args: ({}, (0, 0, 0)))
    lines: list[str] = []
    engine: Any = UntouchableEngine()
    made = analyse(tmp_path, SEED, engine, NoForms(), NoCategories(), NoNotes(), NoPicks(), say=lines.append)  # fmt: skip
    assert (
        lines[0]
        == "1 session left open with an answer was closed, so this analysis reads it."
    )
    assert (made.covered, made.open, made.older) == (1, 1, 1)
    held = study._sessions(tmp_path)  # pyright: ignore[reportPrivateUsage]
    assert held["s-left"][1][-1] == Event(
        "closed", "s-left", "p-1", TOPIC, 4, grammar="g-asked"
    )
    assert [e.kind for e in held["s-empty"][1]] == ["asked"]
    assert [e.kind for e in held["s-old"][1]] == ["reflected", "said"]


def test_with_nothing_new_it_leaves_the_snapshot_as_it_was(tmp_path: Path):
    logged(tmp_path, *finished("s-1", "p-1"))
    standing = make(
        {},
        lambda fill, topic: None,
        SEED,
        seed_categories(SEED),
        made=MADE,
        grammar="v-1",
        covered={"s-1": 3},
    )
    _ = write(standing, tmp_path)
    before = (tmp_path / SNAPSHOT).read_text(encoding="utf-8")
    made = offline(tmp_path)
    assert (made.snapshot, made.standing) == (None, standing)
    assert (tmp_path / SNAPSHOT).read_text(encoding="utf-8") == before
    assert said(made, tmp_path)[-2:] == [
        "Nothing new since the analysis made on 20 November 2026 at 10:04 UTC: no session has finished and no "
        + "member check was given since.",
        "The snapshot stands as it was.",
    ]


class Ran(Exception):
    """The analysis began its passes."""


@pytest.mark.parametrize("why", ["a new session", "a member check after the analysis"])
def test_a_new_session_or_a_member_check_the_last_analysis_has_not_read_runs_a_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, why: str
):
    """The operator's running the command makes an analysis due: one new finished session is enough (the batch's
    rule of three is not consulted), and so is a member check given after the last analysis read the session."""
    logged(tmp_path, *finished("s-1", "p-1"))
    covered = {"s-1": 3} if why != "a new session" else {}
    _ = write(make({}, lambda f, t: None, SEED, seed_categories(SEED), made=MADE, grammar="v-1", covered=covered), tmp_path)  # fmt: skip
    if why != "a new session":
        logged(
            tmp_path, Event("said", "s-1", "p-1", TOPIC, 4)
        )  # a member check's answer, after the close

    def grown(*args: object) -> object:
        raise Ran

    monkeypatch.setattr(study, "_grow", grown)
    with pytest.raises(Ran):
        _ = offline(tmp_path)


def test_readings_left_uncoded_run_the_analysis_and_an_older_snapshot_is_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Uncoded readings count as work, as a new session does; a snapshot of the older shape (no readings) does not
    read, so it stands for nothing read and the analysis runs and replaces it."""
    logged(tmp_path, *finished("s-1", "p-1"))
    standing = make({}, lambda f, t: None, SEED, seed_categories(SEED), made=MADE, grammar="v-1", covered={"s-1": 3})  # fmt: skip

    def grown(*args: object) -> object:
        raise Ran

    monkeypatch.setattr(study, "_grow", grown)
    _ = write(replace(standing, uncoded=2), tmp_path)
    with pytest.raises(Ran):
        _ = offline(tmp_path)
    older = json.loads((tmp_path / SNAPSHOT).read_text(encoding="utf-8"))
    del older["readings"], older["uncoded"]
    _ = (tmp_path / SNAPSHOT).write_text(json.dumps(older), encoding="utf-8")
    with pytest.raises(Ran):
        _ = offline(tmp_path)


def report(new_forms: int, new_categories: int) -> BatchReport:
    return BatchReport(root(SEED).hash, 0.0, 0.0, 0.0, new_forms, new_categories, [])


@pytest.mark.parametrize(
    ("added", "passes"),
    [
        ([(0, 0)], 1),
        ([(1, 0), (0, 1), (0, 0)], 3),
        ([(2, 0), (1, 0), (1, 0)], 2),  # the last two added no category: should_stop
    ],
)
def test_passes_run_until_one_adds_nothing_or_growth_stops(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    added: list[tuple[int, int]],
    passes: int,
):
    """Each pass gets one log of every finished session (a scratch file, removed after) and grows from the saved
    head; the stores' roots are saved before the first."""
    logged(tmp_path, *finished("s-1", "p-1"), *finished("s-2", "p-2"))
    logged(tmp_path, asked("s-open", "p-3", 1, "meaning", TOPIC))
    given: list[dict[str, Any]] = []
    left = list(added)

    def batch(
        log: InputLog, head: Any, seed: Any, *rest: Any
    ) -> tuple[Any, BatchReport, Any]:
        given.append(
            {
                "sessions": sorted({e.session for e in log.events()}),
                "head": head.hash,
                "path": log.path,
            }
        )
        forms, categories = left.pop(0)
        return head, report(forms, categories), seed_categories(seed)

    monkeypatch.setattr(study, "run_batch", batch)
    head, reports = study._grow(  # pyright: ignore[reportPrivateUsage]
        tmp_path,
        {
            sid: value
            for sid, value in study._sessions(tmp_path).items()
            if sid != "s-open"
        },  # pyright: ignore[reportPrivateUsage]
        SEED,
        UntouchableEngine(),  # pyright: ignore[reportArgumentType]
        Versions(tmp_path / "versions"),
        Categories(tmp_path / "categories"),
        NoForms(),
        NoCategories(),
    )
    assert len(reports) == passes == len(given)
    assert all(
        g["sessions"] == ["s-1", "s-2"] and g["head"] == root(SEED).hash for g in given
    )
    assert not any(g["path"].exists() for g in given)
    assert Versions(tmp_path / "versions").head() == head == root(SEED)
    assert Categories(tmp_path / "categories").head() == seed_categories(SEED)


class Asking:
    """A proposer that counts the requests it is given, and raises on each when it ``fails`` (a model that cannot be
    reached)."""

    def __init__(self, fails: bool = False) -> None:
        self.calls: int = 0
        self.fails: bool = fails

    def propose(self, *given: object) -> None:
        del given
        self.calls += 1
        if self.fails:
            raise RuntimeError("the model cannot be reached")


def asking(added: list[tuple[int, int]]) -> Any:
    """A batch that asks the same two things each pass, as the real one asks again what its forms still do not read:
    one sentence of the form proposer, one group of the category proposer; a raise is counted, as the batch counts it.
    Each pass adds what ``added`` says."""
    left = list(added)

    def batch(log: InputLog, head: Any, seed: Any, forms: Any, engine: Any, store: Any, grouper: Any, *coded: Any) -> Any:  # fmt: skip
        del log, engine, store, coded
        errors = [0, 0]
        for at, ask in enumerate(
            (
                lambda: forms.propose(
                    "an unread sentence.", "reason", ("reason",), None
                ),  # fmt: skip
                lambda: grouper.propose(("a text", "another text"), "position", TOPIC),
            )
        ):
            try:
                ask()
            except Exception:
                errors[at] += 1
        new_forms, new_categories = left.pop(0)
        made = BatchReport(root(SEED).hash, 0.0, 0.0, 0.0, new_forms, new_categories, [], proposed=1,  # fmt: skip
                           proposer_errors=errors[0], category_errors=errors[1])  # fmt: skip
        return head, made, seed_categories(seed)

    return batch


def grow(data: Path, forms: Any, grouper: Any, said_lines: list[str]) -> Any:
    return study._grow(  # pyright: ignore[reportPrivateUsage]
        data,
        study._sessions(data),  # pyright: ignore[reportPrivateUsage]
        SEED,
        UntouchableEngine(),  # pyright: ignore[reportArgumentType]
        Versions(data / "versions"),
        Categories(data / "categories"),
        forms,
        grouper,
        say=said_lines.append,
    )


def test_each_pass_says_when_it_begins_and_what_it_did_and_asks_nothing_twice_in_a_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """A pass can take minutes: it says when it begins and, when it ends, what it sent to the proposers and what it
    added, refused and failed. A request a later pass of the same run makes again (its sentence still unread) gets
    the first reply, and is not sent again."""
    logged(tmp_path, *finished("s-1", "p-1"), *finished("s-2", "p-2"))
    monkeypatch.setattr(study, "run_batch", asking([(1, 0), (0, 0)]))
    forms, grouper, lines = Asking(), Asking(), []
    _, reports = grow(tmp_path, forms, grouper, lines)
    assert (len(reports), forms.calls, grouper.calls) == (2, 1, 1)
    version = root(SEED).hash[:12]
    assert lines == [
        "Pass 1 begins over 2 finished sessions; a pass builds the category grammars, which takes a few minutes.",
        f"Pass 1 done, version {version}: 1 sentence and 1 group sent to the proposers, 0 more answered from "
        + "earlier in this run, 0 remembered from earlier runs; 1 new form and 0 new categories; refused: none; "
        + "category refused: 0; failed: 0; this pass used 0 requests, 0 tokens in, 0 tokens out, $0.0000.",
        "Pass 2 begins over 2 finished sessions; a pass builds the category grammars, which takes a few minutes.",
        f"Pass 2 done, version {version}: 0 sentences and 0 groups sent to the proposers, 2 more answered from "
        + "earlier in this run, 0 remembered from earlier runs; 0 new forms and 0 new categories; refused: none; "
        + "category refused: 0; failed: 0; this pass used 0 requests, 0 tokens in, 0 tokens out, $0.0000.",
    ]


def test_a_pass_line_says_which_categories_were_refused_by_fixed_reason():
    """The categories a pass's category step refused are said apart from the forms', with each fixed reason."""
    made = replace(report(0, 0), category_refused={LABEL_KNOWN: 2, READS_TOO_FEW: 1})
    line = study._pass_line(1, made, 0, 1, 0, Used())  # pyright: ignore[reportPrivateUsage]
    assert (
        "refused: none; category refused: 3 (it reads none of the texts it was proposed from 1, its label is not new "
        "for its state 2); failed: 0;"
    ) in line


class FailingEachWay:
    """A form proposer whose request for each sentence fails as the sentence says, or proposes nothing."""

    FAILURES: dict[str, Exception] = {
        "a reply cut off.": CutOff("the reply was cut off by the output limit"),
        "a reply of prose.": NoJson("the reply holds no JSON"),
        "a network down.": httpx.ConnectError("the network is down"),
        "a broken form.": ModelError("the form is not one"),
    }

    def propose(self, text: str, *rest: object) -> None:
        del rest
        if text in self.FAILURES:
            raise self.FAILURES[text]


def test_a_pass_says_why_its_requests_failed_by_fixed_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Each failure is counted by its cause in fixed words: a model error's fixed message (cut off, no JSON, a field
    malformed), else the exception's class name; never a reply's words."""

    def batch(log: InputLog, head: Any, seed: Any, forms: Any, *rest: Any) -> Any:
        del log, rest
        errors = 0
        for sentence in [*FailingEachWay.FAILURES, "a readable sentence."]:
            try:
                forms.propose(sentence, "reason", ("reason",), None)
            except Exception:
                errors += 1
        made = replace(report(0, 0), proposed=5, proposer_errors=errors)
        return head, made, seed_categories(seed)

    logged(tmp_path, *finished("s-1", "p-1"))
    monkeypatch.setattr(study, "run_batch", batch)
    lines: list[str] = []
    _ = grow(tmp_path, FailingEachWay(), Asking(), lines)
    assert (
        "failed: 4 (ConnectError 1; the form is not one 1; the reply holds no JSON 1; the reply was cut off by the "
        + "output limit 1); this pass used"
    ) in lines[1]
    assert "a reply" not in lines[1] and "network" not in lines[1]


def each_pass_asks(*passes: tuple[str, ...]) -> Any:
    """A batch whose pass n asks the form proposer the sentences ``passes[n]`` (a raise counted, as the batch counts
    it), and adds a form while passes are left."""
    left = list(passes)

    def batch(log: InputLog, head: Any, seed: Any, forms: Any, *rest: Any) -> Any:
        del log, rest
        sentences, errors = left.pop(0), 0
        for sentence in sentences:
            try:
                forms.propose(sentence, "reason", ("reason",), None)
            except Exception:
                errors += 1
        made = replace(report(1 if left else 0, 0), proposed=len(sentences), proposer_errors=errors)  # fmt: skip
        return head, made, seed_categories(seed)

    return batch


def analysing(
    data: Path, monkeypatch: pytest.MonkeyPatch, batch: Any, said_lines: list[str]
) -> study.Analysis:
    """``study analyse`` of one finished session with the batch ``batch`` and ``FailingEachWay`` as the form
    proposer, no engine: the final grammar and the replay stood in for (no reading)."""
    logged(data, *finished("s-1", "p-1"))
    monkeypatch.setattr(study, "run_batch", batch)
    monkeypatch.setattr(study, "build_version", lambda *args: grammar_with({}))
    monkeypatch.setattr(study, "_read", lambda *args: ({}, (0, 0, 0)))
    engine: Any = UntouchableEngine()
    forms: Any = FailingEachWay()
    return analyse(data, SEED, engine, forms, NoCategories(), NoNotes(), NoPicks(), say=said_lines.append)  # fmt: skip


def test_a_later_pass_whose_only_call_fails_is_an_ordinary_pass_when_an_earlier_call_succeeded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """The all-calls-failed stop is for a wrong key or model id: once a call of the run has succeeded, a pass whose
    calls all fail is an ordinary pass that added nothing, and the analysis ends with its snapshot."""
    lines: list[str] = []
    batch = each_pass_asks(("a readable sentence.",), ("a broken form.",))
    made = analysing(tmp_path, monkeypatch, batch, lines)
    assert len(made.passes) == 2 and made.snapshot is not None
    assert load(tmp_path) == made.snapshot
    assert "failed: 1 (the form is not one 1)" in lines[3]


def test_a_run_whose_every_call_fails_stops_with_no_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    with pytest.raises(study.ModelFailed) as stopped:
        _ = analysing(tmp_path, monkeypatch, each_pass_asks(("a broken form.",)), [])
    assert (stopped.value.passno, stopped.value.calls) == (1, 1)
    assert not (tmp_path / SNAPSHOT).exists()


def test_a_request_that_failed_is_not_sent_again_in_a_later_pass_of_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """The in-run memory keeps a failure: a later pass meets it again without sending it (the next run asks again),
    and still counts it as failed, by its cause."""
    logged(tmp_path, *finished("s-1", "p-1"))
    monkeypatch.setattr(study, "run_batch", asking([(1, 0), (0, 0)]))
    forms, grouper, lines = Asking(fails=True), Asking(), []
    _, reports = grow(tmp_path, forms, grouper, lines)
    assert (len(reports), forms.calls, grouper.calls) == (2, 1, 1)
    assert (
        "0 sentences and 0 groups sent to the proposers, 2 more answered from earlier"
        in lines[3]
    )
    assert (
        "failed: 1 (RuntimeError 1)" in lines[1]
        and "failed: 1 (RuntimeError 1)" in lines[3]
    )


def test_a_pass_whose_every_model_call_failed_stops_the_analysis(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """A wrong model id or a bad key fails every call: such a pass adds nothing, which is no saturation. The analysis
    stops with the number of calls that failed, and keeps nothing of that pass."""
    logged(tmp_path, *finished("s-1", "p-1"))
    monkeypatch.setattr(study, "run_batch", asking([(0, 0)]))
    with pytest.raises(study.ModelFailed) as stopped:
        _ = grow(tmp_path, Asking(fails=True), Asking(fails=True), [])
    assert (stopped.value.passno, stopped.value.calls) == (1, 2)
    monkeypatch.setattr(study, "run_batch", asking([(0, 0)]))
    _, reports = grow(
        tmp_path, Asking(fails=True), Asking(), []
    )  # one failed of two: a pass like any other
    assert reports[0].proposer_errors == 1


class StoppedEngine:
    """An engine never started: the command only stops it."""

    def __init__(self, *args: object, **kwargs: object) -> None:
        del args, kwargs

    def stop(self) -> None:
        return None


def test_when_every_model_call_failed_the_command_says_so_and_writes_no_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    logged(tmp_path, *finished("s-1", "p-1"))

    def failing(*args: object, **kwargs: object) -> object:
        raise study.ModelFailed(1, 7)

    monkeypatch.setattr(study, "RuntimeEngine", StoppedEngine)
    monkeypatch.setattr(study, "analyse", failing)
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
    assert (
        main(["analyse", "--model", "vendor/m"], data_dir=tmp_path, port=free_port())
        == 1
    )
    assert capsys.readouterr().err.strip() == (
        "Every model call of pass 1 failed (7 calls): check the model id and the key. The passes before it are "
        + "saved; no snapshot was written, and the last one stands."
    )
    assert not (tmp_path / SNAPSHOT).exists()


def test_a_refused_argument_file_stops_the_analysis_with_its_type_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    """The argument grammar file refused while the analysis builds (``GrammarError``): one line naming the type, no
    problem shown, and nothing written."""
    from memory_kernel.runtime.grammar import GrammarError

    logged(tmp_path, *finished("s-1", "p-1"))

    def refused(*args: object, **kwargs: object) -> object:
        raise GrammarError(["an invented problem quoting words"])

    monkeypatch.setattr(study, "RuntimeEngine", StoppedEngine)
    monkeypatch.setattr(study, "analyse", refused)
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
    assert (
        main(["analyse", "--model", "vendor/m"], data_dir=tmp_path, port=free_port())
        == 1
    )
    assert capsys.readouterr().err.strip() == (
        "The analysis stopped: GrammarError. What it saved before stands."
    )
    assert not (tmp_path / SNAPSHOT).exists()


@pytest.mark.parametrize(
    ("given", "kind"),
    [
        ([], roles.ModelPicker),
        (["--picker", "model"], roles.ModelPicker),
        (["--picker", "jev"], roles.JevPicker),
    ],
)
def test_analyse_codes_with_the_picker_it_is_given(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, given: list[str], kind: type
):
    """``--picker jev|model`` (default ``model``): the chat model's picker, or Jev's through the kernel's sender."""
    seen: dict[str, object] = {}

    def analysed(*args: object, **kwargs: object) -> study.Analysis:
        seen["picker"] = kwargs["picker"]
        return study.Analysis(0, 0, 0, 0)

    monkeypatch.setattr(study, "RuntimeEngine", StoppedEngine)
    monkeypatch.setattr(study, "analyse", analysed)
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
    assert (
        main(
            ["analyse", "--model", "vendor/m", *given],
            data_dir=tmp_path,
            port=free_port(),
        )
        == 0
    )
    assert type(seen["picker"]) is kind


def test_an_unknown_picker_is_refused(tmp_path: Path):
    with pytest.raises(SystemExit) as refused:
        _ = main(
            ["analyse", "--model", "vendor/m", "--picker", "other"],
            data_dir=tmp_path,
            port=free_port(),
        )
    assert refused.value.code == 2


def test_what_analyse_says_holds_counts_and_hashes_and_no_word_of_an_interview(
    tmp_path: Path,
):
    logged(tmp_path, *finished("s-1", "p-1"))
    snapshot = make({}, lambda f, t: None, SEED, seed_categories(SEED), made=MADE, grammar="v-1", covered={"s-1": 3})  # fmt: skip
    one = report(1, 0)
    made = study.Analysis(
        1, 1, 0, 0, passes=(one, report(0, 0)), corrections=(1, 1, 0), snapshot=snapshot
    )
    lines = said(made, tmp_path)
    assert lines[1] == "The grammar stopped finding anything new after 2 passes."
    assert not any(line.startswith("Pass ") for line in lines)  # each said as it ended
    assert (
        "Corrections: 1 read by the grammar's forms, 1 noted by the analyst, 0 left unread."
        in lines
    )
    assert lines[-1].startswith("The analysis covers 0 people: ")
    assert "nobody owns it" not in json.dumps(lines)


# -- the report ----------------------------------------------------------------------------------------------------------

MEANS = "decentralization means nobody owns it."
COSTS = "Decentralization is too costly."
LINES = (
    ("meaning", TOPIC, 2, "nobody owns it", None),
    ("position", TOPIC, 2, "too slow", None),
)


def looked_over(
    session: str, person: str, grades: tuple[str, ...], instead: str | None = None
) -> list[Event]:
    """A finished session and the member check of its view: the lines shown, the answer, its record and grades, and,
    with ``instead``, a correction of the first rejected line."""
    answers = tuple((at, grade, ()) for at, grade in enumerate(grades))
    reply = "yes" if all(g == "elaborated_yes" for g in grades) else "no"
    check = [
        Event(
            "recap",
            session,
            person,
            TOPIC,
            4,
            lines=LINES[: len(grades)],
            grammar="v-1",
        ),
        Event("said", session, person, TOPIC, 5),
        Event(
            "answered", session, person, TOPIC, 6, turn=5, reply=reply, answers=answers
        ),
        *(
            Event(
                "graded",
                session,
                person,
                TOPIC,
                7 + at,
                grade=g,
                turn=5,
                constructions=(),
            )
            for at, g in enumerate(grades)
        ),
    ]
    if instead is not None:
        at = next(n for n, g in enumerate(grades) if g != "elaborated_yes")
        state, about, words_turn, words, _ = LINES[at]
        seq = check[-1].seq + 1
        check += [
            Event(
                "asked",
                session,
                person,
                TOPIC,
                seq,
                state=state,
                about=about,
                text=words,
                turn=words_turn,
            ),
            Event("said", session, person, TOPIC, seq + 1, text=instead),
        ]
    return [
        asked(session, person, 1, "meaning", TOPIC),
        turn(session, person, 2, MEANS),
        closed(session, person, 3),
        *check,
    ]


def test_main_makes_sigterm_stop_the_analysis_as_ctrl_c_does(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    installed: dict[int, Any] = {}
    monkeypatch.setattr(
        signal, "signal", lambda number, handler: installed.update({number: handler})
    )
    assert main(["report"], data_dir=tmp_path) == 0
    with pytest.raises(KeyboardInterrupt):
        installed[signal.SIGTERM](signal.SIGTERM, None)


@pytest.mark.parametrize(
    ("stop", "code", "said"),
    [
        (
            KeyboardInterrupt(),
            130,
            "The analysis was stopped. What it saved before stands, the codes included; no snapshot was written.",
        ),
        (
            CostLimit(Used(2, 200, 40, 1.2), 1.0),
            1,
            "The analysis stopped: the cost limit of $1.0000 was reached (2 requests, 200 tokens in, 40 tokens out, "
            "$1.2000). The pass in hand was not saved; the passes before it and the codes made so far are, and no "
            "snapshot was written.",
        ),
    ],
    ids=["ctrl-c or sigterm", "cost limit"],
)
def test_a_stopped_analysis_says_so_in_one_plain_line(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    stop: BaseException,
    code: int,
    said: str,
):
    """Ctrl-C, or SIGTERM (which ``main`` turns into it), during ``study analyse`` prints one plain line, no
    traceback, and returns 130; the cost limit's line says the codes made so far were kept."""
    logged(tmp_path, *finished("s-1", "p-1"))

    def stopped(*args: object, **kwargs: object) -> object:
        raise stop

    monkeypatch.setattr(study, "RuntimeEngine", StoppedEngine)
    monkeypatch.setattr(study, "analyse", stopped)
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
    got = main(["analyse", "--model", "vendor/m"], data_dir=tmp_path, port=free_port())
    assert got == code
    assert capsys.readouterr().err.strip() == said


def studied(data: Path) -> None:
    """Four finished sessions (three looked over: all kept; one line corrected; one line rejected), one open, one an
    older version logged; the seed's root saved; the snapshot tests' analysis."""
    from tests.analysis.test_findings import SEED as FOUND_SEED
    from tests.analysis.test_snapshot import made

    logged(
        data,
        *looked_over("s-1", "p-1", ("elaborated_yes", "elaborated_yes")),
        *looked_over("s-2", "p-2", ("elaborated_yes", "rejection"), instead=COSTS),
        *looked_over("s-3", "p-3", ("rejection",)),
        *finished("s-4", "p-4"),
        asked("s-5", "p-5", 1, "meaning", TOPIC),
        Event("reflected", "s-old", "p-6", TOPIC, 1, state="meaning", about=TOPIC),
    )
    Versions(data / "versions").save(root(FOUND_SEED))
    _ = write(made(), data)


def test_the_report_says_how_the_study_went_in_counts_and_opaque_ids(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    """People and sessions; the member check (lines kept, corrected, rejected; who has looked over their view and who
    has not); per grammar version, how much of what people said its forms read and the interviewer read; whether the
    grammar stopped finding anything new; which places are thick, thin or empty; the categories touched. Old logs are
    left out, in one line."""
    from tests.analysis.test_findings import SEED as FOUND_SEED

    studied(tmp_path)
    assert main(["report"], data_dir=tmp_path) == 0
    printed = capsys.readouterr().out
    lines = printed.splitlines()
    kept = load(tmp_path)
    assert kept is not None
    for expected in (
        "Sessions: 5 people; 4 finished sessions, 1 still open.",
        "Left out: 1 session logged by an older version.",
        "Member check: 3 of the 4 people with a finished session have looked over their view; 1 has not.",
        "Lines looked over: 3 kept, 1 corrected, 1 rejected.",
        f"Grammar: version {root(FOUND_SEED).hash[:12]} (1 version saved): 0 grown forms live, 0 on trial, 0 withdrawn.",  # fmt: skip
        "Read per grammar version, of what people said:",
        "  (each row is one analysis, over the sessions finished by then: rows over different sessions are not like "
        + "for like)",
        "  v-1, in the analysis of 20 November 2026 at 10:04 UTC (2 sessions): its forms read 6 of 9 sentences "
        + "(67%); of the readings, 5 by the forms, 2 noted by the interviewer, 1 noted by the analyst, 1 from a "
        + "member check.",
        "Did the grammar stop finding anything new: yes; the analysis made on 20 November 2026 at 10:04 UTC ran 2 "
        + "passes and the last added nothing.",
        "Places, by how many people hold a reading there (thick: 2 or more; thin: 1; empty: none):",
    ):
        assert expected in lines, expected
    table = kept.table
    eth = [
        len(table.spoke_here(("ethereum", s)))
        for s in ("meaning", "position", "reason")
    ]
    assert lines[
        lines.index(
            "Places, by how many people hold a reading there (thick: 2 or more; thin: 1; empty: none):"
        )
        + 1
    ].startswith(  # fmt: skip
        f"  ethereum: meaning {eth[0]} thick, position {eth[1]} thick, reason {eth[2]} thick"
    )
    assert "  cosmolocalism: meaning 0 empty" in printed
    seeded = {c.id for c in kept.categories.categories if c.source == "seed"}
    touched = {column[2] for column in table.columns}
    assert (
        f"Categories the group's readings touched: {len(touched & seeded)} of the {len(seeded)} from the seed, "
        f"{len(touched - seeded)} of the {len(kept.categories.categories) - len(seeded)} grown."
    ) in lines
    for words in (MEANS, COSTS, "nobody owns it", "too slow", "p-1", "s-1"):
        assert words not in printed


#: the report's "Places" lines for ``studied``'s analysis, as they were printed before the map of the group page
#: shared their counts (``snapshot.places``): byte for byte
PLACES = [
    "Places, by how many people hold a reading there (thick: 2 or more; thin: 1; empty: none):",
    "  ethereum: meaning 6 thick, position 6 thick, reason 4 thick, objection 2 thick, example 3 thick, "
    + "condition 6 thick, link 2 thick",
    "  decentralization: meaning 6 thick, position 6 thick, reason 0 empty, objection 0 empty, example 0 empty, "
    + "condition 0 empty, link 0 empty",
    "  cosmolocalism: meaning 0 empty, position 0 empty, reason 0 empty, objection 0 empty, example 0 empty, "
    + "condition 0 empty, link 0 empty",
]


def test_the_reports_places_lines_are_as_they_were(tmp_path: Path):
    studied(tmp_path)
    lines = study.report(tmp_path)
    at = lines.index(PLACES[0])
    assert lines[at : at + len(PLACES)] == PLACES
    assert lines[at + len(PLACES)].startswith("Readings per topic")


def test_the_reports_places_lines_are_the_counts_of_the_snapshots_places(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """The report prints the counts the group page's map serves (``snapshot.places``), each thick (``THICK`` or more),
    thin (one) or empty, topic by topic, in the order it gives."""
    studied(tmp_path)
    counts: dict[str, dict[str, int]] = {
        topic: dict(zip(STATES, (n, 1, 0, 2, 0, 1, 5), strict=True))
        for n, topic in enumerate(("ethereum", "decentralization", "cosmolocalism"), 3)
    }

    def given(snapshot: Snapshot) -> dict[str, dict[str, int]]:
        del snapshot
        return counts

    monkeypatch.setattr(study, "places", given)
    lines = study.report(tmp_path)
    at = lines.index(PLACES[0])
    assert lines[at + 1 : at + 4] == [
        f"  {topic}: meaning {n} thick, position 1 thin, reason 0 empty, objection 2 thick, example 0 empty, "
        + "condition 1 thin, link 5 thick"
        for n, topic in enumerate(("ethereum", "decentralization", "cosmolocalism"), 3)
    ]


def showing(
    session: str, seq: int, lines: tuple[Line, ...], grades: tuple[str, ...]
) -> list[Event]:
    """A showing of ``lines`` at ``seq``, the person's answer and its record (each line its grade)."""
    answers = tuple((at, grade, ()) for at, grade in enumerate(grades))
    reply = "yes" if all(g == "elaborated_yes" for g in grades) else "no"
    return [
        Event("recap", session, "p-1", TOPIC, seq, lines=lines, grammar="v-1"),
        Event("said", session, "p-1", TOPIC, seq + 1),
        Event(
            "answered",
            session,
            "p-1",
            TOPIC,
            seq + 2,
            turn=seq + 1,
            reply=reply,
            answers=answers,
        ),  # fmt: skip
    ]


def test_the_analysts_notes_are_counted_apart_from_the_interviewers():
    """A note on an interview turn is the interviewer's; one on a correction after the close is the analyst's."""
    from construction_games.growth.replay import replay
    from construction_games.interview.state import Read

    turn_text, correction = (
        "decentralization means nobody owns it.",
        "It is fine for us.",
    )

    def nothing(text: str, asked: tuple[str, str] | None) -> list[Read]:
        return [Read(text, (), None, True)] if text else []

    def note(seq: int, text: str, words: str, turn: int) -> Event:
        """A meaning noted in ``text`` (the turn ``turn``)."""
        start = text.index(words)
        span = (start, start + len(words))
        return Event("agent_fill", "s-1", "p-1", TOPIC, seq, state="meaning", about=TOPIC, span=span, model="m", turn=turn)  # fmt: skip

    events = [
        asked("s-1", "p-1", 1, "meaning", TOPIC),
        turn("s-1", "p-1", 2, turn_text),
        note(3, turn_text, "nobody owns it", 2),  # the interviewer's
        closed("s-1", "p-1", 4),
        *showing(
            "s-1", 5, (("meaning", TOPIC, 2, "nobody owns it", None),), ("rejection",)
        ),  # fmt: skip
        Event(
            "asked",
            "s-1",
            "p-1",
            TOPIC,
            8,
            state="meaning",
            about=TOPIC,
            text="nobody owns it",
            turn=2,
        ),  # fmt: skip
        Event("said", "s-1", "p-1", TOPIC, 9, text=correction),
        note(10, correction, "fine for us", 9),  # the analyst's
    ]
    row = study._version_read(root(SEED), MADE, {"s-1": replay(events, nothing)})  # pyright: ignore[reportPrivateUsage]
    assert (row.forms, row.interviewer, row.analyst, row.member_check) == (0, 1, 1, 0)
    assert (row.made, row.sessions, row.sentences, row.read) == (MADE, 1, 2, 0)


def test_a_line_looked_over_twice_counts_once_by_its_latest_answer(tmp_path: Path):
    """A later analysis reads a correction, so the view is shown again, every line of it: each line counts once, as
    the person last answered it (three kept, one corrected), not once per showing."""
    means, slow = LINES
    handoffs: Line = ("reason", TOPIC, 2, "handoffs", None)
    fine: Line = ("position", TOPIC, 8, "fine for us", None)
    logged(
        tmp_path,
        *finished("s-1", "p-1"),
        *showing(
            "s-1",
            4,
            (means, slow, handoffs),
            ("elaborated_yes", "rejection", "elaborated_yes"),
        ),  # fmt: skip
        Event(
            "asked",
            "s-1",
            "p-1",
            TOPIC,
            7,
            state="position",
            about=TOPIC,
            text="too slow",
            turn=2,
        ),  # fmt: skip
        Event("said", "s-1", "p-1", TOPIC, 8, text="It is fine for us."),
        *showing("s-1", 9, (means, fine, handoffs), ("elaborated_yes",) * 3),
    )
    assert "Lines looked over: 3 kept, 1 corrected, 0 rejected." in study.report(
        tmp_path
    )


@pytest.mark.parametrize(
    ("shown", "counted"),
    [
        (None, "Lines looked over: 0 kept, 0 corrected, 2 rejected."),
        (1, "Lines looked over: 0 kept, 0 corrected, 1 rejected."),
    ],
)
def test_only_the_lines_a_showing_showed_are_counted(
    tmp_path: Path, shown: int | None, counted: str
):
    """A showing says how many of its lines it showed (``lines_shown``): the rest are the readings rejected with a
    rejected line, never shown, and are not counted. A showing recorded without it showed every line (a log from
    before it existed): both rejections count, as before."""
    means, slow = LINES
    events = showing("s-1", 4, (means, slow), ("rejection", "rejection"))
    events[0] = replace(events[0], lines_shown=shown)
    logged(tmp_path, *finished("s-1", "p-1"), *events)
    (held,) = InputLog(tmp_path / "logs" / "s-1.jsonl").events()[3:4]
    assert (held.kind, held.lines_shown) == ("recap", shown)
    assert counted in study.report(tmp_path)


def test_the_report_before_any_analysis_says_so(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    logged(tmp_path, *finished("s-1", "p-1"))
    assert main(["report"], data_dir=tmp_path) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "Sessions: 1 person; 1 finished session, 0 still open."
    assert "Grammar: the seed alone; no version saved yet." in lines
    assert "Analysis: nothing has been analysed yet." in lines


def test_the_report_on_a_snapshot_of_an_older_shape_says_so_in_one_line_and_carries_on(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    logged(tmp_path, *finished("s-1", "p-1"))
    older = make({}, lambda f, t: None, SEED, seed_categories(SEED), made=MADE, grammar="v-1")  # fmt: skip
    _ = write(older, tmp_path)
    raw = json.loads((tmp_path / SNAPSHOT).read_text(encoding="utf-8"))
    del raw["readings"], raw["uncoded"]
    _ = (tmp_path / SNAPSHOT).write_text(json.dumps(raw), encoding="utf-8")
    assert main(["report"], data_dir=tmp_path) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "Sessions: 1 person; 1 finished session, 0 still open."
    assert (
        lines[-1]
        == OLDER
        == ("The saved analysis is from an older version: run `study analyse`.")
    )


# -- coding the readings -----------------------------------------------------------------------------------------------

#: a seed of two meaning categories no form carries, so no category reads a reading and each is picked
MEANINGS = Seed(
    categories=(category("c-owned", "meaning"), category("c-shared", "meaning")),
    forms=(),
    terms=(),
)
OWNED = "label of c-owned: the claim of c-owned"


class Picking:
    """A picker that takes the option starting with ``category`` and the sentiment ``sentiment``, or fails every pick
    (``fails``); it keeps what each pick was given."""

    def __init__(
        self, category: str = OWNED, sentiment: str = "critical", fails: bool = False
    ) -> None:
        self.wanted: tuple[str, str] = (category, sentiment)
        self.fails: bool = fails
        self.given: list[tuple[str, str, tuple[str, ...]]] = []

    def pick(self, text: str, question: str, options: Sequence[str]) -> int | None:
        self.given.append((text, question, tuple(options)))
        if self.fails:
            return None
        return next(
            (at for at, o in enumerate(options) if o.startswith(self.wanted)), None
        )


def two_meanings() -> dict[str, Replayed]:
    return {
        "s-1": agent_meaning("s-1", "nobody runs it"),
        "s-2": agent_meaning("s-2", "it has no boss"),
    }


def coding(
    categories: CategorySet, picker: Picking, codes: dict[str, Code]
) -> tuple[Any, Any, Any]:
    return study._categorised(  # pyright: ignore[reportPrivateUsage]
        two_meanings(),
        grammar_with({}),
        categories,
        UntouchableEngine(),  # pyright: ignore[reportArgumentType]
        MEANINGS,
        picker,
        codes,
    )


def test_a_reading_no_category_reads_is_picked_into_a_seed_category_and_coded_once():
    """Every reading the table tallies is coded: when no category reads it, its category is picked among its topic
    and state's (a seed one as label and claim) and "none of these"; then its sentiment among the four. The pick is
    the reading's category in the table and in a finding that names the category. A coded reading is never sent
    again."""
    picker, codes = Picking(), {}
    categorised, felt, made = coding(seed_categories(MEANINGS), picker, codes)
    text, asked, options = picker.given[0]
    assert (text, options) == (
        "nobody runs it",
        (OWNED, "label of c-shared: the claim of c-shared", NONE_OF_THESE),
    )
    assert "meaning" in asked and TOPIC in asked
    assert (
        picker.given[1][2]
        == SENTIMENTS
        == ("in favour", "critical", "mixed", "neutral")
    )
    assert len(picker.given) == 4
    assert sorted(codes.values(), key=str) == [Code("c-owned", "critical")] * 2
    assert made == Coded(seed=2, sentiments=Counter({"critical": 2}))
    snapshot = make(sessions_of(two_meanings()), categorised, MEANINGS, seed_categories(MEANINGS), made=MADE, grammar="v-1", sentiment=felt)  # fmt: skip
    assert snapshot.table.holders((TOPIC, "meaning", "c-owned")) == ["row-1", "row-2"]
    assert any(
        f.kind == "consensus" and f.text_slots["category"] == "c-owned"
        for f in snapshot.findings
    )
    assert [(r.category, r.sentiment) for r in snapshot.readings] == [("c-owned", "critical")] * 2  # fmt: skip
    again = Picking()
    _, _, nothing = coding(seed_categories(MEANINGS), again, codes)
    assert (again.given, nothing) == ([], Coded())


class Filing:
    """A picker that files each text under the option starting with what ``files`` gives it (a category's option, or
    "none of these"), and gives every reading the sentiment ``critical``; it keeps what each pick was given."""

    def __init__(self, files: dict[str, str]) -> None:
        self.files: dict[str, str] = files
        self.given: list[tuple[str, tuple[str, ...]]] = []

    def pick(self, text: str, question: str, options: Sequence[str]) -> int | None:
        del question
        self.given.append((text, tuple(options)))
        wanted = "critical" if tuple(options) == SENTIMENTS else self.files[text]
        return next((at for at, o in enumerate(options) if o.startswith(wanted)), None)


def offered(coder: Any) -> FakeCategoryProposer:
    """The proposer a growth pass's category step offers the uncategorised readings of ``two_meanings`` to, the
    ``coder`` asked first."""
    proposer = proposing()
    _ = add_categories(
        two_meanings(),
        grammar_with({}),
        seed_categories(MEANINGS),
        proposer,
        UntouchableEngine(),  # pyright: ignore[reportArgumentType]
        "v-1",
        coder,
    )
    return proposer


def test_a_reading_filed_under_a_seed_category_by_the_pick_is_never_offered_to_the_proposer():
    """Fix round 1: in a growth pass's category step, a reading no category reads is picked before the proposer sees
    it. Filed under a category (a seed one here), it is that category's: the proposer is never offered its text, and
    it is in the category in the table and in a finding naming it. Its sentiment is picked after the passes, once, and
    its category is not picked again."""
    codes: dict[str, Code] = {}
    picker = Filing({"nobody runs it": OWNED, "it has no boss": OWNED})
    coder = study._Coder(codes, picker, MEANINGS)  # pyright: ignore[reportPrivateUsage]
    assert offered(coder).calls == []
    assert list(codes.values()) == [Code("c-owned", None)] * 2
    lines: list[str] = []
    categorised, felt, made = study._categorised(  # pyright: ignore[reportPrivateUsage]
        two_meanings(),
        grammar_with({}),
        seed_categories(MEANINGS),
        UntouchableEngine(),  # pyright: ignore[reportArgumentType]
        MEANINGS,
        picker,
        codes,
        coder.made,
        lines.append,
    )
    assert lines == [
        "Sentiment picks begin: 2 readings."
    ]  # so a few hundred picks do not look like a hang
    assert made == Coded(seed=2, sentiments=Counter({"critical": 2}))
    assert [options for _, options in picker.given].count(SENTIMENTS) == 2
    assert (
        len(picker.given) == 4
    )  # one category pick and one sentiment pick per reading
    assert list(codes.values()) == [Code("c-owned", "critical")] * 2
    snapshot = make(sessions_of(two_meanings()), categorised, MEANINGS, seed_categories(MEANINGS), made=MADE, grammar="v-1", sentiment=felt)  # fmt: skip
    assert snapshot.table.holders((TOPIC, "meaning", "c-owned")) == ["row-1", "row-2"]
    assert any(
        f.kind == "consensus" and f.text_slots["category"] == "c-owned"
        for f in snapshot.findings
    )


def test_a_reading_picked_none_of_these_is_offered_to_the_proposer():
    codes: dict[str, Code] = {}
    filing = Filing({"nobody runs it": OWNED, "it has no boss": NONE_OF_THESE})
    lines: list[str] = []
    coder = study._Coder(codes, filing, MEANINGS, lines.append)  # pyright: ignore[reportPrivateUsage]
    coder.start(1)
    assert offered(coder).calls == [CategoryCall(("it has no boss",), "meaning", TOPIC)]
    assert sorted(codes.values(), key=str) == [Code("c-owned", None), Code(None, None)]
    assert coder.made == Coded(seed=1, none=1)
    # a pass's category picks say when they begin, for how many readings, and, when it ends, what they filed: counts
    assert lines == ["Pass 1: category picks begin: 2 readings."]
    assert coder.done(1) == (
        "Pass 1 category picks done: 2 readings picked: 1 filed under a seed category, 0 under a grown one, "
        + "1 none of these; 0 failed."
    )
    again, lines = (
        Filing({}),
        [],
    )  # a second pass meets the same readings: nothing is picked again, nor said
    coder = study._Coder(codes, again, MEANINGS, lines.append)  # pyright: ignore[reportPrivateUsage]
    coder.start(2)
    assert offered(coder).calls == [CategoryCall(("it has no boss",), "meaning", TOPIC)]
    assert again.given == [] and lines == []


def test_a_grown_category_is_offered_as_its_label_and_a_failed_pick_leaves_the_reading_uncoded():
    grown_one = Category(  # no phrasings: no category grammar is built, so no category reads the readings
        "cat-1", "Nobody in charge", "meaning", TOPIC, (), "batch", "v-1"
    )
    held = grown(seed_categories(MEANINGS), [grown_one])
    picker, codes = Picking("Nobody in charge", "neutral"), {}
    categorised, _, made = coding(held, picker, codes)
    assert picker.given[0][2][2:] == ("Nobody in charge", NONE_OF_THESE)
    assert made == Coded(grown=2, sentiments=Counter({"neutral": 2}))
    failing, none = Picking(fails=True), {}
    categorised, felt, made = coding(held, failing, none)
    assert (none, made) == ({}, Coded(failed=2))
    fill = two_meanings()["s-1"].state.fills[("meaning", TOPIC)][0]
    assert (categorised(fill, TOPIC), felt(fill, TOPIC)) == (None, None)


@pytest.mark.parametrize("state", STATES)
def test_the_category_pick_asks_in_plain_words_for_every_state(state: str):
    """No "a objection" or "a example": the question names the state after "a person's"."""
    picker = Picking()
    _ = pick_category("words", TOPIC, state, [(None, NONE_OF_THESE)], picker)
    [(_, asked, _)] = picker.given
    assert asked == (
        f"This text states a person's {state} about {TOPIC}. Which category holds what it says?"
    )


def test_the_coding_line_says_what_was_coded_in_counts():
    made = Coded(seed=2, grown=1, none=3, failed=1, sentiments=Counter({"critical": 4, "mixed": 2}))  # fmt: skip
    assert study._coding_line(made, Used(7, 700, 7, 0.0021)) == (  # pyright: ignore[reportPrivateUsage]
        "Sentiment picked for 6 readings: in favour 0, critical 4, mixed 2, neutral 0; category picks: 2 seed, "
        + "1 grown, 3 none of these; 1 pick failed; this used 7 requests, 700 tokens in, 7 tokens out, $0.0021."
    )


def test_the_codes_file_keeps_each_code_by_what_identifies_its_reading_and_survives_a_crash_mid_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    fill = two_meanings()["s-1"].state.fills[("meaning", TOPIC)][0]
    at = key("s-1", fill)
    assert at.startswith(f"s-1|{fill.turn}|meaning|") and "nobody" not in at
    save_codes(tmp_path, {at: Code("c-owned", "critical")})
    assert json.loads((tmp_path / CODES).read_text(encoding="utf-8")) == {
        at: {"category": "c-owned", "sentiment": "critical"}
    }

    def crash(*args: object) -> None:
        raise OSError("the disk is gone")

    monkeypatch.setattr(os, "replace", crash)
    with pytest.raises(OSError):
        save_codes(tmp_path, {at: Code(None, "neutral")})
    monkeypatch.undo()
    assert load_codes(tmp_path) == {at: Code("c-owned", "critical")}
    assert sorted(p.name for p in tmp_path.iterdir()) == [CODES]
    assert load_codes(tmp_path / "none") == {}


def test_the_report_says_per_topic_the_sentiments_and_where_the_readings_sit(
    tmp_path: Path,
):
    categorised, felt, _ = coding(seed_categories(MEANINGS), Picking(), {})
    _ = write(make(sessions_of(two_meanings()), categorised, MEANINGS, seed_categories(MEANINGS), made=MADE, grammar="v-1", sentiment=felt), tmp_path)  # fmt: skip
    lines = study.report(tmp_path)
    assert (
        "Readings per topic, by sentiment and by where their category comes from:"
        in lines
    )
    assert (
        f"  {TOPIC}: in favour 0, critical 2, mixed 0, neutral 0, not coded 0; 2 in seed categories, 0 in grown "
        + "ones, 0 in none."
    ) in lines
    assert "  ethereum: in favour 0, critical 0, mixed 0, neutral 0, not coded 0; 0 in seed categories, 0 in grown ones, 0 in none." in lines  # fmt: skip
    assert not any("nobody runs it" in line for line in lines)


# -- what the requests cost --------------------------------------------------------------------------------------------


class Billing:
    """A scripted OpenRouter that answers every request with ``{"form": null}`` and a usage of its own; it counts the
    requests that reached it."""

    def __init__(self, cost: float | None = 0.6) -> None:
        self.cost: float | None = cost
        self.seen: int = 0

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.seen += 1
        usage: dict[str, Any] = {"prompt_tokens": 100, "completion_tokens": 20}
        if self.cost is not None:
            usage["cost"] = self.cost
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {"role": "assistant", "content": '{"form": null}'},
                        "finish_reason": "stop",
                    }
                ],
                "usage": usage,
            },
        )


def spending(sentences: int) -> Any:
    """A batch that sends ``sentences`` distinct sentences to the form proposer, then adds nothing."""

    def batch(log: InputLog, head: Any, seed: Any, forms: Any, engine: Any, store: Any, grouper: Any, *coded: Any) -> Any:  # fmt: skip
        del log, engine, store, grouper, coded
        for n in range(sentences):
            _ = forms.propose(f"an unread sentence {n}.", "reason", ("reason",), None)
        return head, report(0, 0), seed_categories(seed)

    return batch


def test_a_pass_says_what_its_requests_used_apart_from_the_passes_before(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    logged(tmp_path, *finished("s-1", "p-1"))
    billing, tally = Billing(0.005), Tally()
    on = roles.client(KEY, transport=httpx.MockTransport(billing.handle), tally=tally)
    forms = roles.ModelFormProposer("vendor/m", on)
    monkeypatch.setattr(study, "run_batch", spending(1))
    lines: list[str] = []
    _ = study._grow(  # pyright: ignore[reportPrivateUsage]
        tmp_path,
        study._sessions(tmp_path),  # pyright: ignore[reportPrivateUsage]
        SEED,
        UntouchableEngine(),  # pyright: ignore[reportArgumentType]
        Versions(tmp_path / "versions"),
        Categories(tmp_path / "categories"),
        forms,
        Asking(),  # pyright: ignore[reportArgumentType]
        say=lines.append,
        tally=tally,
    )
    assert lines[1].endswith(
        "this pass used 1 request, 100 tokens in, 20 tokens out, $0.0050."
    )
    assert tally.total() == Used(1, 100, 20, 0.005)


def test_max_cost_stops_before_the_next_request_saves_nothing_of_the_pass_and_exits_1(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    logged(tmp_path, *finished("s-1", "p-1"))
    billing = Billing(0.6)
    made = roles.client
    monkeypatch.setattr(
        study.roles,
        "client",
        lambda key, transport=None, tally=None: made(
            key, transport=httpx.MockTransport(billing.handle), tally=tally
        ),
    )
    monkeypatch.setattr(study, "RuntimeEngine", StoppedEngine)
    monkeypatch.setattr(study, "run_batch", spending(5))
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
    code = main(
        ["analyse", "--model", "vendor/m", "--max-cost", "1.0"],
        data_dir=tmp_path,
        port=free_port(),
    )
    out, err = capsys.readouterr()
    assert (
        code == 1 and billing.seen == 2
    )  # 0.6, then 1.2 >= 1.0: the third is never sent
    assert (
        "the cost limit of $1.0000 was reached (2 requests, 200 tokens in, 40 tokens out, $1.2000)"
        in err
    )
    assert KEY not in out + err and "an unread sentence" not in out + err
    assert not (tmp_path / SNAPSHOT).exists()
    head = Versions(tmp_path / "versions").head()
    assert (
        head is not None and head.parent is None
    )  # the root only: nothing of the pass in hand


def test_without_max_cost_there_is_no_limit_and_the_run_says_its_totals(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    logged(tmp_path, *finished("s-1", "p-1"))
    billing, tally = Billing(5.0), Tally()
    on = roles.client(KEY, transport=httpx.MockTransport(billing.handle), tally=tally)
    monkeypatch.setattr(study, "run_batch", spending(3))
    _ = study._grow(  # pyright: ignore[reportPrivateUsage]
        tmp_path,
        study._sessions(tmp_path),  # pyright: ignore[reportPrivateUsage]
        SEED,
        UntouchableEngine(),  # pyright: ignore[reportArgumentType]
        Versions(tmp_path / "versions"),
        Categories(tmp_path / "categories"),
        roles.ModelFormProposer("vendor/m", on),
        Asking(),  # pyright: ignore[reportArgumentType]
        tally=tally,
    )
    assert billing.seen == 3 and tally.total().cost == 15.0


# -- answers remembered across runs ------------------------------------------------------------------------------------


class Proposing:
    """A scripted OpenRouter for the two proposers: a form request is answered ``{"form": null}``, a group request
    ``{"categories": []}``, each cut off by the output limit when ``cut``; it counts the requests that reached it."""

    def __init__(self, cut: bool = False) -> None:
        self.cut: bool = cut
        self.seen: int = 0

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.seen += 1
        system = json.loads(request.content)["messages"][0]["content"]
        reply = (
            '{"form": null}' if system == roles.FORM_PROMPT else '{"categories": []}'
        )
        choice = {
            "message": {"role": "assistant", "content": reply},
            "finish_reason": "length" if self.cut else "stop",
        }
        usage = {"prompt_tokens": 10, "completion_tokens": 5, "cost": 0.001}
        return httpx.Response(200, json={"choices": [choice], "usage": usage})


def run_remembering(
    data: Path, model: Proposing, lines: list[str]
) -> tuple[Any, Tally]:
    """One run of the passes (``asking``: one sentence and one group asked a pass, nothing added) with both proposers
    on the model, through the answers kept under ``data``; the reports and the run's tally."""
    tally = Tally()
    on = roles.client(KEY, transport=httpx.MockTransport(model.handle), tally=tally)
    answers = roles.Answers(data / roles.ANSWERS)
    _, reports = study._grow(  # pyright: ignore[reportPrivateUsage]
        data,
        study._sessions(data),  # pyright: ignore[reportPrivateUsage]
        SEED,
        UntouchableEngine(),  # pyright: ignore[reportArgumentType]
        Versions(data / "versions"),
        Categories(data / "categories"),
        roles.ModelFormProposer("vendor/m", on, answers),
        roles.ModelCategoryProposer("vendor/m", on, answers),
        say=lines.append,
        tally=tally,
        answers=answers,
    )
    return reports, tally


def test_a_models_answer_is_remembered_across_runs_and_asked_again_when_its_prompt_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """The next run's same requests are answered from the answers file, parsed again: no request, nothing tallied,
    and the pass line says how many were remembered. The file holds each request's digest and the reply text as
    received. A request whose role's prompt changed is a new request, asked again."""
    logged(tmp_path, *finished("s-1", "p-1"))
    monkeypatch.setattr(study, "run_batch", asking([(0, 0)]))
    first, second = Proposing(), Proposing()
    lines: list[str] = []
    _ = run_remembering(tmp_path, first, lines)
    assert first.seen == 2 and "0 remembered from earlier runs" in lines[1]
    kept = json.loads((tmp_path / roles.ANSWERS).read_text(encoding="utf-8"))
    assert sorted(kept.values()) == ['{"categories": []}', '{"form": null}']
    assert all(re.fullmatch(r"[0-9a-f]{64}", key) for key in kept)
    monkeypatch.setattr(study, "run_batch", asking([(0, 0)]))
    lines = []
    reports, tally = run_remembering(tmp_path, second, lines)
    assert second.seen == 0 and tally.total() == Used()
    assert (reports[0].proposer_errors, reports[0].category_errors) == (0, 0)
    assert (
        "0 sentences and 0 groups sent to the proposers, 0 more answered from earlier in this run, 2 remembered from "
        "earlier runs;"
    ) in lines[1]
    monkeypatch.setattr(roles, "CATEGORY_PROMPT", roles.CATEGORY_PROMPT + " Be brief.")
    monkeypatch.setattr(study, "run_batch", asking([(0, 0)]))
    third = Proposing()
    lines = []
    _ = run_remembering(tmp_path, third, lines)
    assert third.seen == 1 and "1 remembered from earlier runs" in lines[1]


def test_a_failed_or_cut_off_request_is_never_remembered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    logged(tmp_path, *finished("s-1", "p-1"))
    monkeypatch.setattr(study, "run_batch", asking([(0, 0)]))
    with pytest.raises(study.ModelFailed):
        _ = run_remembering(tmp_path, Proposing(cut=True), [])
    assert not (tmp_path / roles.ANSWERS).exists()
    monkeypatch.setattr(study, "run_batch", asking([(0, 0)]))
    again = Proposing()
    _ = run_remembering(tmp_path, again, [])
    assert again.seen == 2


def test_a_remembered_answer_counts_as_a_success_for_the_every_call_failed_stop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """A run whose one sent request fails, beside an answer remembered from an earlier run, is no wrong key or model
    id: an ordinary pass, not ``ModelFailed``."""
    logged(tmp_path, *finished("s-1", "p-1"))
    monkeypatch.setattr(study, "run_batch", asking([(0, 0)]))
    _ = run_remembering(tmp_path, Proposing(), [])
    monkeypatch.setattr(roles, "CATEGORY_PROMPT", roles.CATEGORY_PROMPT + " Be brief.")
    monkeypatch.setattr(study, "run_batch", asking([(0, 0)]))
    failing, lines = Proposing(cut=True), []
    reports, _ = run_remembering(tmp_path, failing, lines)
    assert failing.seen == 1 and reports[0].category_errors == 1
    assert "1 remembered from earlier runs" in lines[1]
