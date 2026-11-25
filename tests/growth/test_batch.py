"""The batch: proposals from confirmed agent fills and from gaps, trial forms, a replay of every session under the new
grammar, and the counters.

Engine-free tests build each version on the interview tests' stub runtime (``tests.interview.test_reader``'s
``StubRuntime`` and ``Walk``) through a patched ``batch.build_version``: ``StubKernel`` teaches the seed's forms, then
the live ones, then the trial ones, and each form reads the sentences ``READS`` gives it. When two forms read one
sentence, the one with more literal characters takes it, whether it is a seed, live or trial form (the pinned kernel's
precedence: ``test_a_form_with_more_literal_words_takes_a_sentence_on_the_engine``). The ``needs_fcg`` tests run whole
batches on the engine. Seeds, forms, persons and sentences are invented."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, cast, override

import pytest
from memory_kernel.runtime.api import TurnPlan, unread_plan
from memory_kernel.runtime.engine import RuntimeEngineError
from memory_kernel.runtime.executor import Turn

from construction_games.analysis.categories import Categories
from construction_games.growth import batch
from construction_games.growth.batch import (
    CHANGES_READING,
    CHECK_FAILED,
    FORM_PROBLEMS,
    KERNEL_REFUSED,
    BatchError,
    BatchReport,
    run_batch,
    should_stop,
)
from construction_games.growth.replay import (
    Replayed,
    TurnRead,
    cached,
    changed_readings,
    replay,
    sessions,
)
from construction_games.growth.versions import (
    ALREADY_KNOWN,
    WITHDRAWN_EARLIER,
    GrammarVersion,
    Versions,
    build_version,
    drop_refused,
    extend,
    root,
    version_hash,
)
from construction_games.interview.grade import Standing, fold_grades
from construction_games.interview.harness import Harness
from construction_games.interview.log import Event, InputLog
from construction_games.interview.recap import member_check
from construction_games.interview.state import (
    Effect,
    Fill,
    Read,
    Receipt,
    SessionState,
    identity,
)
from construction_games.interview.reader import ASKED_ABOUT
from construction_games.seed.build import KERNEL_RAISED, Grammar, grammar_hash
from construction_games.seed.model import Form, Seed, Step
from construction_games.seed.texts import SeedError
from tests.growth.test_versions import UntouchableEngine, category, grammar_with
from tests.interview.test_reader import StepAndArgs, StubRuntime, Walk, claimed

TOPIC = "decentralization"
MODEL = "m-test"


def step(tool: str, about: str, text: str, category_id: str | None = None) -> Step:
    return Step(tool, {"about": about, "text": text}, category_id)


#: the seed: a meaning form and a position form; ``c-cost`` is a category no seed form carries
MEANS = Form("{X} means {Y}", (step("mean", "{X}", "{Y}"),))
SLOW = Form("{X} is too slow", (step("hold", "{X}", "too slow", "c-slow"),))
SEED = Seed(
    categories=(category("c-slow", "position"), category("c-cost", "position")),
    forms=(MEANS, SLOW),
    terms=(),
)
#: forms a proposer may give
STANDS = Form("{X} stands for {Y}", (step("mean", "{X}", "{Y}"),))
WORDS = Form("{X} is too {Y}", (step("hold", "{X}", "{Y}"),))
QUICK = Form("{X} is too quick", (step("hold", "{X}", "too quick"),))
COSTLY = Form("{X} is too costly", (step("hold", "{X}", "too costly", "c-cost"),))
DULL = Form("{X} is too dull", (step("hold", "{X}", "too dull", "c-slow"),))
CLUNKY = Form("{X} is too clunky", (step("hold", "{X}", "too clunky"),))
#: a seed whose position form is the generic one: ``SLOW``, with more literal characters, takes its sentences
SEED_GENERIC = Seed(categories=SEED.categories, forms=(MEANS, WORDS), terms=())
#: a seed with no position form: ``WORDS`` comes live in the head
SEED_MEANS = Seed(categories=SEED.categories, forms=(MEANS,), terms=())
#: a form that would take "onboarding is too slow" from ``SLOW`` and leave it unread (its step is refused)
BLURRY = Form("{X} is way too slow", (step("hold", "{X}", "way too slow"),))
#: a form that reads a gap sentence into the same words ``SLOW`` gives another sentence
WAY = Form("{X} is way {Y}", (step("hold", "{X}", "{Y}"),))
#: a form that reads a correction's sentence ("no. onboarding is way too fast.")
FAST = Form("{X} is way too {Y}", (step("hold", "{X}", "{Y}"),))
ANSWER = Form("because of {Y}", (step("ground", ASKED_ABOUT, "{Y}"),), answers="reason")
#: a form with a problem of its own: its step uses a slot its text does not have
BROKEN = Form("{X} is fine", (step("hold", "{X}", "{Y}"),))
#: a reason form: at a recap, "yes. the release matters because of the handoffs." adds a reason under "the release"
REASONED = Form("{X} matters because of {Y}", (step("ground", "{X}", "{Y}"),))
SEED_REASONED = Seed(categories=SEED.categories, forms=(MEANS, REASONED), terms=())

MEANING = "decentralization means nobody owns it."
SLOW_TURN = "onboarding is too slow."
STANDS_TURN = "decentralization stands for shared control."
FEE_TURN = "the fee is too high."
QUICK_TURN = "the release is too quick."
BECAUSE_TURN = "because of the handoffs."


def hold(about: str, text: str) -> StepAndArgs:
    return ("hold", {"about": about, "text": text})


#: what each form reads on the stub's kernel: the sentence as planned (no final mark) -> the steps it pends
READS: dict[str, dict[str, tuple[StepAndArgs, ...]]] = {
    MEANS.text: {
        "decentralization means nobody owns it": (
            ("mean", {"about": "decentralization", "text": "nobody owns it"}),
        )
    },
    SLOW.text: {"onboarding is too slow": (hold("onboarding", "too slow"),)},
    STANDS.text: {
        "decentralization stands for shared control": (
            ("mean", {"about": "decentralization", "text": "shared control"}),
        )
    },
    WORDS.text: {
        "the fee is too high": (hold("the fee", "high"),),
        "onboarding is too slow": (hold("onboarding", "slow"),),
    },
    QUICK.text: {"the release is too quick": (hold("the release", "too quick"),)},
    COSTLY.text: {"the bridge is too costly": (hold("the bridge", "too costly"),)},
    DULL.text: {"the forum is too dull": (hold("the forum", "too dull"),)},
    BLURRY.text: {"onboarding is too slow": (hold("onboarding", "?"),)},
    WAY.text: {
        "onboarding is way too slow": (hold("onboarding", "too slow"),),
        "the release is way too quick": (hold("the release", "too quick"),),
    },
    FAST.text: {"onboarding is way too fast": (hold("onboarding", "fast"),)},
    CLUNKY.text: {
        "onboarding is too clunky": (hold("onboarding", "too clunky"),),
        "the forum is too clunky": (hold("the forum", "too clunky"),),
    },
    ANSWER.text: {
        "because of the handoffs": (
            ("ground", {"about": ASKED_ABOUT, "text": "handoffs"}),
        )
    },
    REASONED.text: {
        "the release matters because of the handoffs": (
            ("ground", {"about": "the release", "text": "the handoffs"}),
        )
    },
}
#: each form's construction (its spec id, the same in every build, as the kernel's)
SPEC = {text: f"form{n}.t{n}.0" for n, text in enumerate(READS)}


class ByText(Walk):
    """The stub's kernel over several forms: each planned sentence is read by its own ``Walk``, as written or, as
    kernel 2.0.2 reads one, without its final run of "." and "!"; any other is unread. It strips by character, so it
    does not model a dot the tagger keeps in its word ("etc."), which the kernel never drops."""

    def __init__(self, walks: dict[str, Walk]) -> None:
        super().__init__()
        self.walks: dict[str, Walk] = walks
        self.by_plan: dict[str, Walk] = {}

    @override
    def plan(self, turn: Turn) -> TurnPlan:
        walk = self.walks.get(turn.text) or self.walks.get(turn.text.rstrip(".! "))
        if walk is None:
            return unread_plan("stub", turn, ["no construction read the turn"])
        found = walk.plan(turn)
        self.by_plan[found.plan_id] = walk
        return found

    @override
    def resume(self, plan_id: str) -> TurnPlan:
        return self.by_plan[plan_id].resume(plan_id)


def literal_characters(text: str) -> int:
    """A form's literal characters, its slots and spaces left out (the kernel's precedence between forms)."""
    return len(re.sub(r"\{[^{}]*\}|\s", "", text))


@dataclass
class StubKernel:
    """``build_version`` on the stub runtime. ``refuses``: form texts the kernel examines and refuses; ``faulty``:
    form texts it raises on while teaching, on every build; ``error``: what every plan raises (an engine failure), in
    every build, or only in a build holding the form ``error_with`` when that is given; ``drift``: sentences every build
    after the first leaves unread, whatever its forms (a reading that changes for no form's sake); ``install_faults``:
    how many builds, from the first, an engine fault ends while the argument grammar's examples are read (each raises
    the kernel's ``RuntimeEngineError`` before any form is taught, as ``build.build_grammar`` lets it out)."""

    refuses: frozenset[str] = frozenset()
    faulty: frozenset[str] = frozenset()
    error: Exception | None = None
    error_with: str | None = None
    drift: frozenset[str] = frozenset()
    install_faults: int = 0
    builds: list[str] = field(default_factory=list)

    def build(self, seed: Seed, v: GrammarVersion, _engine: object) -> Grammar:
        self.builds.append(v.hash)
        if self.install_faults:
            self.install_faults -= 1
            raise RuntimeEngineError("the engine timed out reading an example")
        given = (*seed.forms, *v.live, *v.trial)
        taught = [f for f in given if f.text not in self.refuses | self.faulty]
        walks: dict[str, Walk] = {}
        held: dict[
            str, int
        ] = {}  # sentence -> the literal characters of the form that reads it
        for form in taught:  # more literal characters take a sentence; on a tie the form taught first keeps it
            weight = literal_characters(form.text)
            for sentence, steps in READS.get(form.text, {}).items():
                if weight > held.get(sentence, -1):
                    held[sentence] = weight
                    walks[sentence] = Walk(*steps, applied=(SPEC[form.text],))
        refused = [
            (f.text, "the form has no literal word")
            for f in given
            if f.text in self.refuses
        ] + [
            (f.text, f"{KERNEL_RAISED}TimeoutError")
            for f in given
            if f.text in self.faulty
        ]
        if len(self.builds) > 1:
            for sentence in self.drift:
                _ = walks.pop(sentence, None)
        failing = self.error_with is None or any(
            f.text == self.error_with for f in taught
        )
        error = self.error if failing else None
        runtime = claimed(StubRuntime(walk=ByText(walks), error=error))
        forms = {f.text: (SPEC[f.text],) for f in taught}
        return grammar_with(
            forms,
            hash=v.hash,
            runtime=runtime,
            refused=refused,
            trial=frozenset(SPEC[f.text] for f in v.trial if f.text in forms),
            answer_specs=frozenset(SPEC[f.text] for f in taught if f.answers),
        )


@pytest.fixture
def kernel(monkeypatch: pytest.MonkeyPatch) -> StubKernel:
    stub = StubKernel()
    monkeypatch.setattr(batch, "build_version", stub.build)
    return stub


@dataclass(frozen=True)
class Call:
    text: str
    asked: str | None
    states: tuple[str, ...]
    example: tuple[str, str, str] | None


@dataclass
class FakeProposer:
    """A ``GapProposer`` that records each call and answers with ``answer(call)``."""

    answer: Callable[[Call], Form | None] = lambda _call: None
    calls: list[Call] = field(default_factory=list)

    def propose(
        self,
        text: str,
        asked: str | None,
        states: Sequence[str],
        example: tuple[str, str, str] | None = None,
    ) -> Form | None:
        call = Call(text, asked, tuple(states), example)
        self.calls.append(call)
        return self.answer(call)


def always(form: Form) -> FakeProposer:
    return FakeProposer(lambda _call: form)


# -- the log --------------------------------------------------------------------------------------------------------


def said(session: str, person: str, seq: int, text: str) -> Event:
    return Event("said", session, person, TOPIC, seq, text=text)


def asked(session: str, person: str, seq: int, state: str, about: str) -> Event:
    return Event("asked", session, person, TOPIC, seq, state=state, about=about)


def listed(
    session: str, person: str, seq: int, state: str, about: str, text: str, turn: int
) -> Event:
    """A recap that lists one line: the words ``text`` of ``turn``, put to the person at the member check."""
    return Event(
        "recap",
        session,
        person,
        TOPIC,
        seq,
        lines=((state, about, turn, text, None),),
    )


def closed(session: str, person: str, seq: int) -> Event:
    return Event("closed", session, person, TOPIC, seq)


def failed(session: str, person: str, seq: int, turn: int) -> Event:
    """The marker the live harness logs for the turn ``turn`` it could not read."""
    return Event("failed", session, person, TOPIC, seq, turn=turn)


def graded(
    session: str, person: str, seq: int, grade: str, turn: int, *forms: Form
) -> Event:
    """The grade the live harness logs for the reply at ``turn``, crediting ``forms`` (their constructions)."""
    names = tuple(SPEC[form.text] for form in forms)
    return Event(
        "graded",
        session,
        person,
        TOPIC,
        seq,
        grade=grade,
        constructions=names,
        grammar="g-live",
        turn=turn,
    )


def record(
    session: str,
    person: str,
    seq: int,
    turn: int,
    reply: str | None,
    grade: str | None = None,
    *forms: Form,
) -> Event:
    """The ``answered`` record of the turn ``turn`` that answered a showing of one line, logged before its grade: the
    reply word and, with ``grade``, the line it answered (place 0) and the constructions of ``forms`` that grade
    names; none for a turn that answered nothing."""
    names = tuple(SPEC[form.text] for form in forms)
    answers = ((0, grade, names),) if grade is not None else ()
    return Event(
        "answered", session, person, TOPIC, seq, turn=turn, reply=reply, answers=answers
    )


def agent(
    session: str,
    person: str,
    seq: int,
    state: str,
    about: str,
    turn_text: str,
    words: str,
) -> Event:
    start = turn_text.index(words)
    return Event(
        "agent_fill",
        session,
        person,
        TOPIC,
        seq,
        state=state,
        about=about,
        span=(start, start + len(words)),
        model=MODEL,
    )


def confirmed_agent(
    session: str, person: str, turn_text: str, state: str, about: str, words: str
) -> list[Event]:
    """A session in which the agent read ``words`` of the only turn as ``state`` about ``about``, the recap
    listed them, the person said yes (recorded, and graded crediting no construction: the agent's reading) and the
    session closed."""
    return [
        said(session, person, 1, turn_text),
        agent(session, person, 2, state, about, turn_text, words),
        listed(session, person, 3, state, about, words, 1),
        said(session, person, 4, "yes"),
        record(session, person, 5, 4, "yes", "bare_yes"),
        graded(session, person, 6, "bare_yes", 4),
        closed(session, person, 7),
    ]


def a_log(tmp_path: Path, *events: Event) -> InputLog:
    log = InputLog(tmp_path / "interview" / "logs" / "sessions.jsonl")
    for event in events:
        log.append(event)
    return log


STANDS_SESSION = confirmed_agent(
    "s-stands", "p-2", STANDS_TURN, "meaning", TOPIC, "shared control"
)


def head_with(
    trial: tuple[Form, ...] = (),
    live: tuple[Form, ...] = (),
    withdrawn: tuple[Form, ...] = (),
    seed: Seed = SEED,
) -> GrammarVersion:
    """A child of ``seed``'s root with these forms."""
    parent, seed_hash = root(seed).hash, grammar_hash(seed)
    return GrammarVersion(
        version_hash(parent, seed_hash, trial, live, withdrawn),
        parent,
        seed_hash,
        trial,
        live,
        withdrawn,
    )


class NoCategories:
    """A ``CategoryProposer`` that proposes nothing: with an empty category store, a batch builds no category grammar
    (``tests/analysis/test_categories.py`` tests the categories)."""

    def propose(
        self, texts: Sequence[str], state: str, topic: str
    ) -> list[tuple[str, list[str]]]:
        return []


def categories_beside(log: InputLog) -> Categories:
    """An empty category store beside ``log``."""
    return Categories(log.path.parent / "categories")


def batch_of(
    log: InputLog, head: GrammarVersion, proposer: FakeProposer, seed: Seed = SEED
) -> tuple[GrammarVersion, BatchReport]:
    child, report, _ = run_batch(  # the category set: ``tests/analysis`` tests it
        log,
        head,
        seed,
        proposer,
        UntouchableEngine(),  # pyright: ignore[reportArgumentType]
        categories_beside(log),
        NoCategories(),
    )
    return child, report


def replayed(
    kernel: StubKernel, v: GrammarVersion, log: InputLog, seed: Seed = SEED
) -> dict[str, Replayed]:
    """Every session of ``log`` replayed under ``v`` built on the stub's kernel."""
    grammar = kernel.build(seed, v, None)
    reader = grammar.reader()
    try:
        read = cached(reader.read)
        return {sid: replay(events, read) for sid, events in sessions(log).items()}
    finally:
        reader.close()


def entry(found: Replayed, state: str, text: str) -> Fill:
    [hit] = [
        fill for fill in found.entries() if (fill.state, fill.text) == (state, text)
    ]
    return hit


# -- proposals --------------------------------------------------------------------------------------------------------


def recapped(session: str, person: str, seq: int, *lines: tuple[str, str, int, str]) -> Event:  # fmt: skip
    """The session's recap, listing ``lines`` (state, about, turn, words)."""
    listed = tuple((state, about, turn, words, None) for state, about, turn, words in lines)  # fmt: skip
    return Event("recap", session, person, TOPIC, seq, lines=listed)


@pytest.mark.usefixtures("kernel")
def test_an_agent_reading_that_stood_through_the_member_check_is_an_example(
    tmp_path: Path,
):
    """Growth follows the member check. p-1's recap lists three agent readings and p-1 says no to the second: the
    first and the third stood (listed, and not rejected by a reply that answered the recap) and are examples, though
    no yes confirmed them; the rejected one is not. Nor is a reading whose session gave no recap (p-2), whose recap
    was never answered (p-3), or whose recap got a turn that is no reply (p-4)."""
    fee, rushed = "the fee feels high.", "the release seems rushed."
    doors = "decentralization stands for open doors."
    first = [
        said("s-1", "p-1", 1, STANDS_TURN),
        agent("s-1", "p-1", 2, "meaning", TOPIC, STANDS_TURN, "shared control"),
        said("s-1", "p-1", 3, fee),
        agent("s-1", "p-1", 4, "position", "the fee", fee, "feels high"),
        said("s-1", "p-1", 5, rushed),
        agent("s-1", "p-1", 6, "position", "the release", rushed, "seems rushed"),
        recapped(
            "s-1",
            "p-1",
            7,
            ("meaning", TOPIC, 1, "shared control"),
            ("position", "the fee", 3, "feels high"),
            ("position", "the release", 5, "seems rushed"),
        ),
        said("s-1", "p-1", 8, "no"),
        Event("answered", "s-1", "p-1", TOPIC, 9, turn=8, reply="no", answers=((1, "rejection", ()),)),
        graded("s-1", "p-1", 10, "rejection", 8),
    ]  # fmt: skip

    def unchecked(session: str, person: str, *after: Event) -> list[Event]:
        return [
            said(session, person, 1, doors),
            agent(session, person, 2, "meaning", TOPIC, doors, "open doors"),
            *after,
        ]

    line = ("meaning", TOPIC, 1, "open doors")
    log = a_log(
        tmp_path,
        *first,
        *unchecked("s-2", "p-2"),
        *unchecked("s-3", "p-3", recapped("s-3", "p-3", 3, line)),
        *unchecked(
            "s-4",
            "p-4",
            recapped("s-4", "p-4", 3, line),
            said("s-4", "p-4", 4, "hmm."),
            Event("answered", "s-4", "p-4", TOPIC, 5, turn=4, reply=None, answers=()),
        ),
    )
    proposer = FakeProposer()
    _ = batch_of(log, root(SEED), proposer)
    assert [call.example for call in proposer.calls if call.example] == [
        ("meaning", TOPIC, "shared control"),
        ("position", "the release", "seems rushed"),
    ]


def older(session: str, person: str) -> list[Event]:
    """A session an older version logged: it holds a ``reflected`` event (a check), which the fold does not read."""
    check = Event(
        "reflected",
        session,
        person,
        TOPIC,
        2,
        text="too quick",
        state="position",
        about="the release",
        turn=1,
    )
    return [
        said(session, person, 1, QUICK_TURN),
        check,
        said(session, person, 3, "yes"),
        graded(session, person, 4, "bare_yes", 3, QUICK),
        closed(session, person, 5),
    ]


def test_a_batch_leaves_out_the_sessions_an_older_version_logged(
    kernel: StubKernel, tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    """A log holds two sessions with a check from an older version beside one of this version: the batch drops the
    two before any grammar is built, says how many in a fixed line, and batches the rest. Their turns and their
    grades (a yes to a check, which would credit ``QUICK``) are not read. A log of such sessions alone builds
    nothing."""
    log = a_log(
        tmp_path / "mixed",
        *older("s-old-1", "p-8"),
        *STANDS_SESSION,
        *older("s-old-2", "p-9"),
    )
    proposer = FakeProposer(lambda call: STANDS if call.example else None)
    with caplog.at_level(logging.WARNING):
        child, report = batch_of(log, head_with(trial=(QUICK,)), proposer)
    assert report.sessions == ("s-stands",)
    assert (child.trial, report.new_forms) == ((QUICK, STANDS), 1)
    assert [call.text for call in proposer.calls] == [STANDS_TURN]
    assert "batch: 2 sessions hold a check from an older version and are left out" in [
        r.getMessage() for r in caplog.records
    ]
    built = len(kernel.builds)
    only_old = a_log(tmp_path / "old", *older("s-old-1", "p-8"))
    same, empty = batch_of(only_old, root(SEED), FakeProposer())
    assert same.hash == root(SEED).hash and empty.sessions == ()
    assert len(kernel.builds) == built  # no grammar was built for it


@pytest.mark.usefixtures("kernel")
def test_confirmed_agent_fill_becomes_a_trial_form(tmp_path: Path):
    """The proposer is given the sentence, the asked state, the open states and the example (state, target, span); an
    agent fill no member check put to the person is not used."""
    unconfirmed = "decentralization stands for open doors."
    log = a_log(
        tmp_path,
        *STANDS_SESSION,
        said("s-other", "p-3", 1, unconfirmed),
        agent("s-other", "p-3", 2, "meaning", TOPIC, unconfirmed, "open doors"),
    )
    proposer = FakeProposer(lambda call: STANDS if call.example else None)
    head = root(SEED)
    child, report = batch_of(log, head, proposer)
    assert proposer.calls == [
        Call(STANDS_TURN, None, ("meaning",), ("meaning", TOPIC, "shared control"))
    ]
    assert (child.parent, child.trial, child.live, child.withdrawn) == (
        head.hash,
        (STANDS,),
        (),
        (),
    )
    assert (report.version, report.new_forms, report.proposed) == (child.hash, 1, 1)
    # every session is replayed, closed (s-stands) or not (s-other)
    assert report.sessions == ("s-stands", "s-other")


def test_replay_turns_an_agent_fill_into_a_construction_fill(
    kernel: StubKernel, tmp_path: Path
):
    log = a_log(tmp_path, *STANDS_SESSION)
    head = root(SEED)
    same, before = batch_of(log, head, FakeProposer())
    assert same is head
    child, after = batch_of(log, head, always(STANDS))
    assert (before.construction_read_share, after.construction_read_share) == (0.0, 1.0)
    # the bare "yes" is no turn on the topic and no unit: only the first turn counts
    assert (before.turns_read, before.sentences_read) == (0.0, 0.0)
    assert (after.turns_read, after.sentences_read) == (1.0, 1.0)
    assert (after.trial_read, after.live_read) == (1, 0)
    found = replayed(kernel, child, log)["s-stands"]
    fill = entry(found, "meaning", "shared control")
    # one entry: the construction's reading, which the agent also made (kept as history: its model and the logged event)
    assert (fill.source, fill.also_agent, fill.model, fill.status, fill.turn) == (
        "construction",
        True,
        MODEL,
        "confirmed",
        1,
    )
    assert fill.receipt is not None and fill.receipt.grammar == child.hash
    assert any(e.kind == "agent_fill" for e in log.events("s-stands"))


@pytest.mark.usefixtures("kernel")
def test_an_agent_fill_that_names_an_earlier_turn_is_an_example_from_that_turn(
    tmp_path: Path,
):
    """A reading noted after a later turn, naming the turn it reads (as an analysis notes a member check's correction),
    that the person kept at their member check: the proposer is asked for its form with that turn's sentence."""
    log = a_log(
        tmp_path,
        said("s-1", "p-1", 1, STANDS_TURN),
        said("s-1", "p-1", 2, FEE_TURN),
        replace(
            agent("s-1", "p-1", 3, "meaning", TOPIC, STANDS_TURN, "shared control"),
            turn=1,
        ),
        listed("s-1", "p-1", 4, "meaning", TOPIC, "shared control", 1),
        said("s-1", "p-1", 5, "yes"),
        record("s-1", "p-1", 6, 5, "yes", "bare_yes"),
        graded("s-1", "p-1", 7, "bare_yes", 5),
        closed("s-1", "p-1", 8),
    )
    proposer = FakeProposer()
    _ = batch_of(log, root(SEED), proposer)
    assert [(c.text, c.example) for c in proposer.calls if c.example] == [
        (STANDS_TURN, ("meaning", TOPIC, "shared control"))
    ]


def test_gap_becomes_a_trial_form_for_the_asked_state(
    kernel: StubKernel, tmp_path: Path
):
    log = a_log(
        tmp_path,
        said("s-1", "p-1", 1, MEANING),
        said("s-1", "p-1", 2, SLOW_TURN),
        asked("s-1", "p-1", 3, "reason", "onboarding"),
        said("s-1", "p-1", 4, BECAUSE_TURN),
    )
    proposer = FakeProposer(lambda call: ANSWER if call.asked == "reason" else None)
    child, report = batch_of(log, root(SEED), proposer)
    [call] = proposer.calls
    assert (call.text, call.asked, call.example) == (BECAUSE_TURN, "reason", None)
    assert "reason" in call.states and call.states == tuple(dict.fromkeys(call.states))
    assert child.trial == (ANSWER,) and report.new_forms == 1
    reason = entry(replayed(kernel, child, log)["s-1"], "reason", "handoffs")
    assert (reason.about, reason.status, reason.provisional) == (
        "onboarding",
        "proposed",
        True,
    )


@pytest.mark.parametrize(
    "proposal, withdrawn, reason",
    [
        (BROKEN, (), FORM_PROBLEMS),
        (
            Form("{Y} is too slow", (step("hold", "{Y}", "too slow"),)),
            (),
            ALREADY_KNOWN,
        ),
        (QUICK, (QUICK,), WITHDRAWN_EARLIER),
    ],
    ids=["form-problems", "already-known", "withdrawn-earlier"],
)
@pytest.mark.usefixtures("kernel")
def test_refused_proposal_changes_nothing(
    tmp_path: Path, proposal: Form, withdrawn: tuple[Form, ...], reason: str
):
    log = a_log(tmp_path, *STANDS_SESSION)
    head = head_with(withdrawn=withdrawn)
    child, report = batch_of(log, head, always(proposal))
    assert child is head
    assert (report.version, report.new_forms, report.refused) == (
        head.hash,
        0,
        {reason: 1},
    )


@pytest.mark.usefixtures("kernel")
def test_form_with_problems_never_reaches_extend(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    given: list[tuple[Form, ...]] = []

    def recorded(v: GrammarVersion, seed: Seed, forms: Any) -> Any:
        held = tuple(forms)
        given.append(held)
        return extend(v, seed, held)

    monkeypatch.setattr(batch, "extend", recorded)
    log = a_log(
        tmp_path,
        *STANDS_SESSION,
        *confirmed_agent("s-fee", "p-3", FEE_TURN, "position", "the fee", "high"),
    )
    proposer = FakeProposer(
        lambda call: BROKEN if call.example and call.example[0] == "meaning" else WORDS
    )
    child, report = batch_of(log, root(SEED), proposer)
    assert all(BROKEN not in forms for forms in given)
    assert child.trial == (WORDS,)
    assert report.refused == {FORM_PROBLEMS: 1}


def test_a_proposal_the_kernel_refuses_is_withdrawn_and_the_child_built_again(
    kernel: StubKernel, tmp_path: Path
):
    kernel.refuses = frozenset({STANDS.text})
    log = a_log(tmp_path, *STANDS_SESSION)
    head = root(SEED)
    child, report = batch_of(log, head, always(STANDS))
    assert (child.parent, child.trial, child.withdrawn) == (head.hash, (), (STANDS,))
    assert (report.new_forms, report.refused, report.version) == (
        0,
        {KERNEL_REFUSED: 1},
        child.hash,
    )
    # the head, the child with the refused form, then the child that withdraws it (the one its receipts name)
    assert kernel.builds[0] == head.hash and kernel.builds[-1] == child.hash
    assert len(kernel.builds) == 3


@pytest.mark.usefixtures("kernel")
def test_a_proposer_that_raises_is_counted_and_the_batch_continues(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    log = a_log(
        tmp_path,
        *STANDS_SESSION,
        said("s-1", "p-1", 1, MEANING),
        said("s-1", "p-1", 2, SLOW_TURN),
        asked("s-1", "p-1", 3, "reason", "onboarding"),
        said("s-1", "p-1", 4, BECAUSE_TURN),
    )

    def answer(call: Call) -> Form | None:
        if call.example is not None:
            raise ValueError(f"the model choked on {call.text!r}")
        return ANSWER

    with caplog.at_level(logging.DEBUG):
        child, report = batch_of(log, root(SEED), FakeProposer(answer))
    assert (report.proposed, report.proposer_errors, report.new_forms) == (2, 1, 1)
    assert child.trial == (ANSWER,)
    warned = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert any("ValueError" in message for message in warned)
    logged = " ".join(r.getMessage() for r in caplog.records)
    for words in ("shared control", "stands for", "handoffs", "onboarding", "choked"):
        assert words not in logged


REASON_ASKED = [
    said("s-1", "p-1", 1, MEANING),
    said("s-1", "p-1", 2, SLOW_TURN),
    asked("s-1", "p-1", 3, "reason", "onboarding"),
    said("s-1", "p-1", 4, BECAUSE_TURN),
]


@pytest.mark.usefixtures("kernel")
def test_a_gap_an_example_came_from_is_not_asked_about_again(tmp_path: Path):
    log = a_log(
        tmp_path,
        *REASON_ASKED,
        agent("s-1", "p-1", 5, "reason", "onboarding", BECAUSE_TURN, "the handoffs"),
        listed("s-1", "p-1", 6, "reason", "onboarding", "the handoffs", 4),
        said("s-1", "p-1", 7, "yes"),
        record("s-1", "p-1", 8, 7, "yes", "bare_yes"),
        graded("s-1", "p-1", 9, "bare_yes", 7),
    )
    proposer = FakeProposer()
    _ = batch_of(log, root(SEED), proposer)
    assert [(c.text, c.asked, c.example) for c in proposer.calls] == [
        (BECAUSE_TURN, "reason", ("reason", "onboarding", "the handoffs"))
    ]


@pytest.mark.usefixtures("kernel")
def test_the_same_request_is_made_once(tmp_path: Path):
    """Two sessions leave the same sentence unread after the same question, with the same states open."""
    again = [replace(event, session="s-2", person="p-2") for event in REASON_ASKED]
    log = a_log(tmp_path, *REASON_ASKED, *again)
    proposer = FakeProposer()
    _, report = batch_of(log, root(SEED), proposer)
    assert len(proposer.calls) == 1 and report.proposed == 1


@pytest.mark.usefixtures("kernel")
def test_a_proposal_that_is_not_a_form_is_counted(tmp_path: Path):
    log = a_log(tmp_path, *STANDS_SESSION)
    not_a_form: Any = "{X} stands for {Y}"
    child, report = batch_of(log, root(SEED), FakeProposer(lambda _call: not_a_form))
    assert child.trial == () and (report.proposed, report.proposer_errors) == (1, 1)


@pytest.mark.usefixtures("kernel")
def test_a_confirmed_agent_fill_across_two_sentences_is_skipped(tmp_path: Path):
    turn = "onboarding is too slow. the docs are thin."
    log = a_log(
        tmp_path,
        *confirmed_agent(
            "s-1", "p-1", turn, "position", "onboarding", "slow. the docs"
        ),
    )
    proposer = FakeProposer()
    _, report = batch_of(log, root(SEED), proposer)
    assert proposer.calls == [] and (report.proposed, report.skipped) == (0, 1)


# -- standing, additivity and replay --------------------------------------------------------------------------------


@pytest.mark.usefixtures("kernel")
def test_standing_is_the_fold_of_logged_grades(tmp_path: Path):
    """Standing is the fold of the logged grades: two persons confirmed the trial form's readings, one elaborated, so
    it goes live, whatever a stored tally says (a ledger beside the log in which it was rejected three times). The same
    replies with no ``graded`` event (a log from before grades were logged) count for nothing."""
    replies = [
        said("s-1", "p-1", 1, QUICK_TURN),
        listed("s-1", "p-1", 2, "position", "the release", "too quick", 1),
        said("s-1", "p-1", 3, "yes. onboarding is too slow."),
        said("s-2", "p-2", 1, QUICK_TURN),
        listed("s-2", "p-2", 2, "position", "the release", "too quick", 1),
        said("s-2", "p-2", 3, "yes"),
    ]
    head = head_with(trial=(QUICK,))
    unlogged, _ = batch_of(a_log(tmp_path / "old", *replies), head, FakeProposer())
    assert unlogged is head
    log = a_log(
        tmp_path / "new",
        *replies,
        record("s-1", "p-1", 4, 3, "yes", "elaborated_yes", QUICK),
        graded("s-1", "p-1", 5, "elaborated_yes", 3, QUICK),
        record("s-2", "p-2", 4, 3, "yes", "bare_yes", QUICK),
        graded("s-2", "p-2", 5, "bare_yes", 3, QUICK),
    )
    stored = Standing(log.path.parent.parent / "standing.json")
    for _ in range(3):
        stored.record([SPEC[QUICK.text]], "rejection", "p-9")
    kept = (log.path.parent.parent / "standing.json").read_bytes()
    child, _ = batch_of(log, head, FakeProposer())
    assert (child.parent, child.trial, child.live) == (head.hash, (), (QUICK,))
    assert (log.path.parent.parent / "standing.json").read_bytes() == kept
    assert sorted(p.name for p in log.path.parent.iterdir()) == [log.path.name]


def interviewed(
    kernel: StubKernel,
    v: GrammarVersion,
    seed: Seed,
    log: InputLog,
    person: str,
    *turns: str,
    check: bool = False,
) -> list[str]:
    """One live session of ``person`` (its id is ``s-<person>``) on ``log``, read by ``v`` built on the stub's kernel,
    two questions long: the kinds of the moves the harness gave, the start's first. With ``check``, the person then
    gives their member check: that is my view."""
    grammar = kernel.build(seed, v, None)
    reader = grammar.reader()
    try:
        harness = Harness(
            person,
            TOPIC,
            reader,
            log,
            session=f"s-{person}",
            budget=2,
        )
        _ = harness.start()
        kinds = [harness.next().kind]
        for text in turns:
            _ = harness.turn(text)
            kinds.append(harness.next().kind)
        if check:
            member_check(log, f"s-{person}", reader, [], {}, 0)
    finally:
        reader.close()
    return kinds


#: a whole interview of two questions: the meaning (a seed form's), then the trial ``QUICK``'s reading
TWO_TURNS = (MEANING, QUICK_TURN)


def test_a_trial_form_goes_live_on_member_check_confirmations_from_two_people(
    kernel: StubKernel, tmp_path: Path
):
    """Live sessions, read through the head with ``QUICK`` on trial. An interview grades nothing, so two persons'
    finished interviews leave it on trial. Each then looks over their view and leaves its line as it is: a
    confirmation by place is the strongest credit the ledger has, and two of them make the form live."""
    head = head_with(trial=(QUICK,), seed=SEED_REASONED)
    unchecked = a_log(tmp_path / "unchecked")
    for person in ("p-1", "p-2"):
        kinds = interviewed(kernel, head, SEED_REASONED, unchecked, person, *TWO_TURNS)
        assert kinds == ["ask", "ask", "close"]
    assert not [e for e in unchecked.events() if e.kind in ("graded", "answered")]
    child, report = batch_of(unchecked, head, FakeProposer(), seed=SEED_REASONED)
    assert child is head and child.trial == (QUICK,)
    assert (report.ungraded_replies, report.held_back) == (0, 0)

    checked = a_log(tmp_path / "checked")
    for person in ("p-1", "p-2"):
        _ = interviewed(
            kernel, head, SEED_REASONED, checked, person, *TWO_TURNS, check=True
        )
    quick = SPEC[QUICK.text]
    found = [
        (e.person, e.grade, e.constructions)
        for e in checked.events()
        if e.kind == "graded"
    ]
    assert [row for row in found if row[2] == (quick,)] == [
        ("p-1", "elaborated_yes", (quick,)),
        ("p-2", "elaborated_yes", (quick,)),
    ]
    assert not [row for row in found if row[2] == ()]  # every line was a form's
    child, report = batch_of(checked, head, FakeProposer(), seed=SEED_REASONED)
    assert (child.parent, child.trial, child.live) == (head.hash, (), (QUICK,))
    assert (report.ungraded_replies, report.held_back) == (0, 0)


def test_a_recap_reply_missing_one_of_its_grades_is_counted(
    kernel: StubKernel, tmp_path: Path
):
    """The fold applied p-3's recap yes to both lines, but only the first line's grade is on the log (the process
    stopped between them): the reply is ungraded, and ``QUICK``, whose line its record names, is held back."""
    head = head_with(trial=(QUICK,))
    log = a_log(
        tmp_path,
        *TWO_YESES,
        *RECAPPED_BY_P3,
        answered_yes(5),
        graded("s-3", "p-3", 6, "bare_yes", 4, MEANS),
    )
    states = replayed(kernel, head, log)["s-3"].entries()
    assert [(f.text, f.status, f.replied) for f in states] == [
        ("nobody owns it", "confirmed", 4),
        ("too quick", "confirmed", 4),
    ]
    child, report = batch_of(log, head, FakeProposer())
    assert child is head and child.trial == (QUICK,)
    assert (report.ungraded_replies, report.held_back) == (1, 1)
    whole = a_log(
        tmp_path / "whole",
        *[e for e in log.events()],
        graded("s-3", "p-3", 7, "bare_yes", 4, QUICK),
    )
    child, report = batch_of(whole, head, FakeProposer())
    assert (child.trial, child.live) == ((), (QUICK,))
    assert (report.ungraded_replies, report.held_back) == (0, 0)


#: p-3's session up to a reply to its recap of two lines: the meaning (``MEANS``) and ``QUICK``'s position
RECAP_LINES = (
    ("meaning", TOPIC, 1, "nobody owns it", None),
    ("position", "the release", 2, "too quick", None),
)
RECAPPED_BY_P3 = (
    said("s-3", "p-3", 1, MEANING),
    said("s-3", "p-3", 2, QUICK_TURN),
    Event("recap", "s-3", "p-3", TOPIC, 3, lines=RECAP_LINES),
    said("s-3", "p-3", 4, "yes"),
)


def answered_yes(seq: int) -> Event:
    """The record of p-3's yes to both lines, as the harness logs it right after the reply."""
    answers = (
        (0, "bare_yes", (SPEC[MEANS.text],)),
        (1, "bare_yes", (SPEC[QUICK.text],)),
    )
    return Event(
        "answered", "s-3", "p-3", TOPIC, seq, turn=4, reply="yes", answers=answers
    )


def test_a_showing_with_no_record_answers_nothing_and_holds_nothing_back(
    kernel: StubKernel, tmp_path: Path
):
    """A showing of p-3's view with no record (a torn write, or an older version's log): the fold applies nothing (it
    reads the record and nothing else), nothing was graded, and the batch has nothing to count: p-3's view is still
    open for its member check (``recap.due``), and ``QUICK`` goes live on the two yeses there are."""
    head = head_with(trial=(QUICK,))
    log = a_log(tmp_path, *TWO_YESES, *RECAPPED_BY_P3)
    states = replayed(kernel, head, log)["s-3"].entries()
    assert [(f.text, f.status, f.replied) for f in states] == [
        ("nobody owns it", "proposed", None),
        ("too quick", "proposed", None),
    ]
    child, report = batch_of(log, head, FakeProposer())
    assert (child.trial, child.live) == ((), (QUICK,))
    assert (report.ungraded_replies, report.held_back) == (0, 0)


@pytest.mark.parametrize("shape", ["rejection-kept", "bare-stays-bare"])
@pytest.mark.usefixtures("kernel")
def test_replay_under_a_new_grammar_moves_no_standing(tmp_path: Path, shape: str):
    """D: ``WAY`` reads a gap turn into the words of a later ``QUICK`` reading that p-3 rejected; the rejection was
    logged when it was given, so it stays, and with p-2's bare yes added ``QUICK`` does not go live. E: ``WAY`` (grown
    from p-0's gap: a reply to the recap is read with no asked state and is never a gap) reads the rest of p-1's
    "yes. <gap>", which would make that yes elaborated if replies were graded again; the logged grade stays bare, so
    two bare yeses do not make ``QUICK`` live."""
    head = head_with(trial=(QUICK,))
    if shape == "rejection-kept":
        events = [
            said("s-1", "p-1", 1, QUICK_TURN),
            listed("s-1", "p-1", 2, "position", "the release", "too quick", 1),
            said("s-1", "p-1", 3, "yes. onboarding is too slow."),
            record("s-1", "p-1", 4, 3, "yes", "elaborated_yes", QUICK),
            graded("s-1", "p-1", 5, "elaborated_yes", 3, QUICK),
            said("s-3", "p-3", 1, MEANING),
            asked("s-3", "p-3", 2, "position", "the release"),
            said("s-3", "p-3", 3, "the release is way too quick."),
            said("s-3", "p-3", 4, QUICK_TURN),
            listed("s-3", "p-3", 5, "position", "the release", "too quick", 4),
            said("s-3", "p-3", 6, "no"),
            record("s-3", "p-3", 7, 6, "no", "rejection", QUICK),
            graded("s-3", "p-3", 8, "rejection", 6, QUICK),
        ]
    else:
        events = [
            asked("s-0", "p-0", 1, "position", "the release"),
            said("s-0", "p-0", 2, "the release is way too quick."),
            said("s-1", "p-1", 1, QUICK_TURN),
            listed("s-1", "p-1", 2, "position", "the release", "too quick", 1),
            said("s-1", "p-1", 3, "yes. the release is way too quick."),
            record("s-1", "p-1", 4, 3, "yes", "bare_yes", QUICK),
            graded("s-1", "p-1", 5, "bare_yes", 3, QUICK),
        ]
    log = a_log(tmp_path, *events)
    first, report = batch_of(log, head, FakeProposer(lambda _call: WAY))
    assert (first.trial, report.refused) == ((QUICK, WAY), {})
    for event in (
        said("s-2", "p-2", 1, QUICK_TURN),
        listed("s-2", "p-2", 2, "position", "the release", "too quick", 1),
        said("s-2", "p-2", 3, "yes"),
        record("s-2", "p-2", 4, 3, "yes", "bare_yes", QUICK),
        graded("s-2", "p-2", 5, "bare_yes", 3, QUICK),
    ):
        log.append(event)
    second, _ = batch_of(log, first, FakeProposer())
    assert QUICK in second.trial and QUICK not in second.live


#: two persons confirmed ``QUICK``'s reading, one elaborated: enough for it to go live, unless someone rejected it
TWO_YESES = (
    said("s-1", "p-1", 1, QUICK_TURN),
    listed("s-1", "p-1", 2, "position", "the release", "too quick", 1),
    said("s-1", "p-1", 3, "yes. onboarding is too slow."),
    record("s-1", "p-1", 4, 3, "yes", "elaborated_yes", QUICK),
    graded("s-1", "p-1", 5, "elaborated_yes", 3, QUICK),
    said("s-2", "p-2", 1, QUICK_TURN),
    listed("s-2", "p-2", 2, "position", "the release", "too quick", 1),
    said("s-2", "p-2", 3, "yes"),
    record("s-2", "p-2", 4, 3, "yes", "bare_yes", QUICK),
    graded("s-2", "p-2", 5, "bare_yes", 3, QUICK),
)


def quick_entry(found: dict[str, Replayed], session: str) -> Fill:
    [entry] = [f for f in found[session].entries() if f.text == "too quick"]
    return entry


def test_a_rejection_given_again_after_a_failed_turn_keeps_the_form_on_trial(
    kernel: StubKernel, tmp_path: Path
):
    """F: p-3's "no" to ``QUICK``'s reading came in a turn the harness could not read (marked ``failed``), and p-3 gave
    it again: the second "no" was graded, so the rejection is in standing and ``QUICK`` stays on trial. Every reply the
    fold applied has its grade."""
    head = head_with(trial=(QUICK,))
    log = a_log(
        tmp_path,
        *TWO_YESES,
        said("s-3", "p-3", 1, QUICK_TURN),
        listed("s-3", "p-3", 2, "position", "the release", "too quick", 1),
        said("s-3", "p-3", 3, "no"),
        failed("s-3", "p-3", 4, 3),
        said("s-3", "p-3", 5, "no"),
        record("s-3", "p-3", 6, 5, "no", "rejection", QUICK),
        graded("s-3", "p-3", 7, "rejection", 5, QUICK),
    )
    child, report = batch_of(log, head, FakeProposer())
    assert QUICK in child.trial and QUICK not in child.live
    assert report.ungraded_replies == 0
    entry = quick_entry(replayed(kernel, head, log), "s-3")
    assert (entry.status, entry.replied) == ("reopened", 5)


def test_a_reply_given_only_in_a_failed_turn_counts_for_nothing(
    kernel: StubKernel, tmp_path: Path
):
    """F, the person never answers again. A "no" given only in a failed turn: the entry is not reopened and standing
    shows no rejection (the two yeses stand as they are). A "yes" given only in a failed turn: the entry is not
    confirmed and, with one other person's yes, the form stays on trial: nothing is promoted on that person's account.
    No reply was applied, so none is ungraded."""
    head = head_with(trial=(QUICK,))
    lost = [
        said("s-3", "p-3", 1, QUICK_TURN),
        listed("s-3", "p-3", 2, "position", "the release", "too quick", 1),
    ]
    refused = a_log(
        tmp_path / "no",
        *TWO_YESES,
        *lost,
        said("s-3", "p-3", 3, "no"),
        failed("s-3", "p-3", 4, 3),
    )
    entry = quick_entry(replayed(kernel, head, refused), "s-3")
    assert (entry.status, entry.replied) == ("proposed", None)
    child, report = batch_of(refused, head, FakeProposer())
    assert child.live == (QUICK,)
    assert (report.ungraded_replies, report.held_back) == (0, 0)
    # standing, as the batch folds it from the logged grades: two yeses by two persons, no rejection
    standing = Standing(tmp_path / "tally.json")
    fold_grades(refused.events(), standing)
    assert standing.tally(SPEC[QUICK.text]) == {
        "elaborated_yes": 1,
        "bare_yes": 1,
        "correction": 0,
        "rejection": 0,
    }
    assert standing.people(SPEC[QUICK.text]) == {"p-1", "p-2"}
    agreed = a_log(
        tmp_path / "yes",
        *TWO_YESES[:5],
        *lost,
        said("s-3", "p-3", 3, "yes"),
        failed("s-3", "p-3", 4, 3),
    )
    entry = quick_entry(replayed(kernel, head, agreed), "s-3")
    assert (entry.status, entry.replied) == ("proposed", None)
    child, report = batch_of(agreed, head, FakeProposer())
    assert child is head and report.ungraded_replies == 0


@pytest.mark.usefixtures("kernel")
def test_an_applied_reply_without_a_grade_is_counted(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    """A log in which p-3's "no" was applied by the fold (its record is logged, and no ``failed`` marker) but has no
    ``graded`` event: the batch counts it in ``ungraded_replies`` and logs the count (no text)."""
    head = head_with(trial=(QUICK,))
    log = a_log(tmp_path, *TWO_YESES, *UNGRADED_NO)
    caplog.set_level(logging.WARNING)
    _, report = batch_of(log, head, FakeProposer())
    assert report.ungraded_replies == 1
    [line] = [r.getMessage() for r in caplog.records if "no grade" in r.getMessage()]
    assert line.startswith("batch: 1 ") and "too quick" not in line


#: p-3 rejected ``QUICK``'s reading at their member check, its record was logged and the process stopped before the
#: grade was: the fold applies the "no" from the record
UNGRADED_NO = (
    said("s-3", "p-3", 1, QUICK_TURN),
    listed("s-3", "p-3", 2, "position", "the release", "too quick", 1),
    said("s-3", "p-3", 3, "no"),
    record("s-3", "p-3", 4, 3, "no", "rejection", QUICK),
)


def test_a_trial_form_is_not_promoted_over_an_ungraded_reply_to_its_reading(
    kernel: StubKernel, tmp_path: Path
):
    """Two persons' graded yeses would make ``QUICK`` live, but the fold applied p-3's "no" to one of its readings
    (from its record) and no grade was logged for it. ``QUICK`` is held back: it stays on trial, counted in
    ``held_back``. The same log with the grade present behaves as before: the rejection is in standing, nothing is
    held back."""
    head = head_with(trial=(QUICK,))
    log = a_log(tmp_path / "ungraded", *TWO_YESES, *UNGRADED_NO)
    entry = quick_entry(replayed(kernel, head, log), "s-3")
    assert (entry.status, entry.replied) == ("reopened", 3)
    child, report = batch_of(log, head, FakeProposer())
    assert child is head and child.trial == (QUICK,)
    assert (report.ungraded_replies, report.held_back) == (1, 1)
    with_grade = a_log(
        tmp_path / "graded",
        *TWO_YESES,
        *UNGRADED_NO,
        graded("s-3", "p-3", 5, "rejection", 3, QUICK),
    )
    child, report = batch_of(with_grade, head, FakeProposer())
    assert child is head and child.trial == (QUICK,)
    assert (report.ungraded_replies, report.held_back) == (0, 0)


@pytest.mark.usefixtures("kernel")
def test_an_ungraded_reply_to_another_forms_reading_holds_nothing_back(tmp_path: Path):
    """The control: the ungraded "no" answered a reading of the seed's ``SLOW``, not of ``QUICK``, so ``QUICK`` goes
    live on its two yeses; and an ungraded "no" to the agent's reading (no receipt) holds nothing back either."""
    head = head_with(trial=(QUICK,))
    other = a_log(
        tmp_path / "other",
        *TWO_YESES,
        said("s-3", "p-3", 1, SLOW_TURN),
        listed("s-3", "p-3", 2, "position", "onboarding", "too slow", 1),
        said("s-3", "p-3", 3, "no"),
        record("s-3", "p-3", 4, 3, "no", "rejection", SLOW),
    )
    child, report = batch_of(other, head, FakeProposer())
    assert (child.trial, child.live) == ((), (QUICK,))
    assert (report.ungraded_replies, report.held_back) == (1, 0)
    by_agent = a_log(
        tmp_path / "agent",
        *TWO_YESES,
        said("s-3", "p-3", 1, FEE_TURN),
        agent("s-3", "p-3", 2, "position", "the fee", FEE_TURN, "too high"),
        listed("s-3", "p-3", 3, "position", "the fee", "too high", 1),
        said("s-3", "p-3", 4, "no"),
        record("s-3", "p-3", 5, 4, "no", "rejection"),
    )
    child, report = batch_of(by_agent, head, FakeProposer())
    assert (child.trial, child.live) == ((), (QUICK,))
    assert (report.ungraded_replies, report.held_back) == (1, 0)


@pytest.mark.usefixtures("kernel")
def test_a_failing_trial_form_is_still_withdrawn_beside_an_ungraded_reply(
    tmp_path: Path,
):
    """Holding back stops only the move to live: a trial form whose logged grades are failing is withdrawn though an
    ungraded reply also touched its reading."""
    head = head_with(trial=(QUICK,))
    log = a_log(
        tmp_path,
        said("s-1", "p-1", 1, QUICK_TURN),
        listed("s-1", "p-1", 2, "position", "the release", "too quick", 1),
        said("s-1", "p-1", 3, "no"),
        record("s-1", "p-1", 4, 3, "no", "rejection", QUICK),
        graded("s-1", "p-1", 5, "rejection", 3, QUICK),
        *UNGRADED_NO,
    )
    child, report = batch_of(log, head, FakeProposer())
    assert (child.trial, child.live, child.withdrawn) == ((), (), (QUICK,))
    assert (report.ungraded_replies, report.held_back) == (1, 0)


def test_a_failed_turn_is_replayed_with_no_asked_and_makes_no_gap_request(
    kernel: StubKernel, tmp_path: Path
):
    """A failed turn after a question is read with no ``asked`` on replay and leaves the question for the next turn;
    its unread sentence is no gap with an asked state, so the proposer is not asked about it."""
    log = a_log(
        tmp_path,
        said("s-1", "p-1", 1, MEANING),
        asked("s-1", "p-1", 2, "position", "the fee"),
        said("s-1", "p-1", 3, FEE_TURN),
        failed("s-1", "p-1", 4, 3),
        said("s-1", "p-1", 5, SLOW_TURN),
    )
    [lost, answer] = replayed(kernel, root(SEED), log)["s-1"].turns[1:]
    assert (lost.said.seq, lost.asked) == (3, None)
    assert (answer.said.seq, answer.asked) == (5, ("position", "the fee"))
    proposer = FakeProposer()
    _, report = batch_of(log, root(SEED), proposer)
    assert proposer.calls == [] and report.proposed == 0


@pytest.mark.parametrize("read_by", ["construction", "agent"])
def test_a_correction_a_new_form_reads_is_not_a_changed_reading(
    kernel: StubKernel, tmp_path: Path, read_by: str
):
    """Under the head "no. onboarding is way too fast." was a bare no, recorded as a rejection when it was given: it
    reopens the listed entry. Under the child ``FAST`` (grown from p-0's gap: a reply to the recap is read with no
    asked state and is never a gap) reads the rest as a new proposed entry beside it, and the
    recorded rejection stays (no later grammar makes it a correction): no entry of the head changed, so ``FAST`` and
    the unrelated ``COSTLY`` both stay on trial, nothing refused. The same for an entry the agent read."""
    names: tuple[Form, ...] = ()
    if read_by == "construction":
        first = [
            said("s-1", "p-1", 1, MEANING),
            said("s-1", "p-1", 2, SLOW_TURN),
            listed("s-1", "p-1", 3, "position", "onboarding", "too slow", 2),
        ]
        names = (SLOW,)
    else:
        turn = "onboarding feels slow."
        first = [
            said("s-1", "p-1", 1, MEANING),
            said("s-1", "p-1", 2, turn),
            agent("s-1", "p-1", 3, "position", "onboarding", turn, "feels slow"),
            listed("s-1", "p-1", 4, "position", "onboarding", "feels slow", 2),
        ]
    reply = len(first) + 1
    log = a_log(
        tmp_path,
        asked("s-0", "p-0", 1, "position", "onboarding"),
        said("s-0", "p-0", 2, "onboarding is way too fast."),
        *first,
        said("s-1", "p-1", reply, "no. onboarding is way too fast."),
        record("s-1", "p-1", reply + 1, reply, "no", "rejection", *names),
        graded("s-1", "p-1", reply + 2, "rejection", reply, *names),
        *confirmed_agent(
            "s-2",
            "p-2",
            "the bridge is too costly.",
            "position",
            "the bridge",
            "too costly",
        ),
    )
    proposer = FakeProposer(
        lambda call: COSTLY
        if call.example
        else FAST
        if call.asked == "position"
        else None
    )
    child, report = batch_of(log, root(SEED), proposer)
    assert (child.trial, report.refused) == ((COSTLY, FAST), {})
    entries = replayed(kernel, child, log)["s-1"].state.fills[
        ("position", "onboarding")
    ]
    assert [(f.text, f.status, f.replied) for f in entries] == [
        (entries[0].text, "reopened", reply),
        ("fast", "proposed", None),
    ]


@pytest.mark.usefixtures("kernel")
def test_batch_is_additive(tmp_path: Path):
    """Every live form of the parent is live in the child, every form of the parent is in it, and the child is saved as
    a child of the head."""
    log = a_log(
        tmp_path,
        *STANDS_SESSION,
        said("s-3", "p-3", 1, MEANING),
        said("s-3", "p-3", 2, QUICK_TURN),
        listed("s-3", "p-3", 3, "position", "the release", "too quick", 2),
        said("s-3", "p-3", 4, "no"),
        record("s-3", "p-3", 5, 4, "no", "rejection", QUICK),
        graded("s-3", "p-3", 6, "rejection", 4, QUICK),
    )
    head = head_with(trial=(QUICK,), live=(COSTLY,))
    child, report = batch_of(log, head, always(STANDS))
    assert child.live[: len(head.live)] == head.live
    held = {f.text for f in (*child.trial, *child.live, *child.withdrawn)}
    assert {f.text for f in (*head.trial, *head.live, *head.withdrawn)} <= held
    assert (child.trial, child.live, child.withdrawn) == (
        (STANDS,),
        (COSTLY,),
        (QUICK,),
    )
    versions = Versions(tmp_path / "versions")
    versions.save(root(SEED))
    versions.save(head)
    versions.save(child)
    assert versions.head() == child and report.version == child.hash


def test_replay_fills_an_earlier_session(kernel: StubKernel, tmp_path: Path):
    """A session before the one that taught the form is read by it on replay; nobody confirmed that fill."""
    log = a_log(tmp_path, said("s-early", "p-1", 1, STANDS_TURN), *STANDS_SESSION)
    child, _ = batch_of(log, root(SEED), always(STANDS))
    early = entry(replayed(kernel, child, log)["s-early"], "meaning", "shared control")
    assert (early.source, early.status, early.provisional) == (
        "construction",
        "proposed",
        True,
    )


#: a session whose position the generic seed form reads ("slow") and the person confirms
CONFIRMED_SLOW = [
    said("s-1", "p-1", 1, MEANING),
    said("s-1", "p-1", 2, SLOW_TURN),
    listed("s-1", "p-1", 3, "position", "onboarding", "slow", 2),
    said("s-1", "p-1", 4, "yes"),
    record("s-1", "p-1", 5, 4, "yes", "bare_yes"),
    graded("s-1", "p-1", 6, "bare_yes", 4),
]


def test_confirmed_fill_survives_a_different_reading(
    kernel: StubKernel, tmp_path: Path
):
    """A confirmed turn of two sentences: the head reads the first ("too slow", confirmed), the child also reads the
    second, a gap before, under the same key (the one way a child may read a confirmed turn differently: a new form
    reads only what nothing read before). The confirmed entry stays current, the table takes its status from it, and
    the new reading is a proposed sibling."""
    turn = "onboarding is too slow. onboarding is too clunky."
    log = a_log(
        tmp_path,
        said("s-1", "p-1", 1, MEANING),
        said("s-1", "p-1", 2, turn),
        listed("s-1", "p-1", 3, "position", "onboarding", "too slow", 2),
        said("s-1", "p-1", 4, "yes"),
        record("s-1", "p-1", 5, 4, "yes", "bare_yes"),
        graded("s-1", "p-1", 6, "bare_yes", 4),
        *confirmed_agent(
            "s-2",
            "p-2",
            "the forum is too clunky.",
            "position",
            "the forum",
            "too clunky",
        ),
    )
    child, report = batch_of(log, root(SEED), always(CLUNKY))
    assert child.trial == (CLUNKY,) and report.new_forms == 1
    state = replayed(kernel, child, log)["s-1"].state
    assert [
        (f.text, f.status, f.source) for f in state.entries("position", "onboarding")
    ] == [
        ("too slow", "confirmed", "construction"),
        ("too clunky", "proposed", "construction"),
    ]
    current = state.current("position", "onboarding")
    assert current is not None and (current.text, current.status) == (
        "too slow",
        "confirmed",
    )


# -- a new form reads only what nothing read before -----------------------------------------------------------------


def taking(where: str) -> tuple[Seed, GrammarVersion]:
    """The seed and head in which ``WORDS`` reads "onboarding is too slow": a seed form, or a live one."""
    if where == "seed":
        return SEED_GENERIC, root(SEED_GENERIC)
    return SEED_MEANS, head_with(live=(WORDS,), seed=SEED_MEANS)


@pytest.mark.parametrize("where", ["seed", "live"])
def test_a_new_form_that_takes_a_sentence_from_a_live_form_is_withdrawn(
    kernel: StubKernel, tmp_path: Path, where: str
):
    """``SLOW``, with more literal characters, would take "onboarding is too slow" from ``WORDS`` (a seed or a live
    form) and change a confirmed reading: it is withdrawn, the child built again, and the reading stays."""
    seed, head = taking(where)
    log = a_log(tmp_path, *CONFIRMED_SLOW, *STANDS_SESSION)
    child, report = batch_of(log, head, always(SLOW), seed)
    assert (child.parent, child.trial, child.live, child.withdrawn) == (
        head.hash,
        (),
        head.live,
        (SLOW,),
    )
    assert (report.new_forms, report.refused) == (0, {CHANGES_READING: 1})
    # the head, the child with SLOW, the child without it (the one returned)
    assert len(kernel.builds) == 3 and kernel.builds[-1] == child.hash
    state = replayed(kernel, child, log, seed)["s-1"].state
    assert [
        (f.text, f.status, f.source) for f in state.entries("position", "onboarding")
    ] == [("slow", "confirmed", "construction")]


@pytest.mark.usefixtures("kernel")
def test_a_reading_lost_to_no_named_form_withdraws_every_new_form(tmp_path: Path):
    """``BLURRY`` takes "onboarding is too slow" and leaves it unread, so the changed reading names no form: every form
    this batch added is taken out, ``STANDS`` too, in trial order."""
    log = a_log(
        tmp_path,
        said("s-1", "p-1", 1, MEANING),
        said("s-1", "p-1", 2, SLOW_TURN),
        *STANDS_SESSION,
        *confirmed_agent("s-fee", "p-3", FEE_TURN, "position", "the fee", "high"),
    )
    proposer = FakeProposer(
        lambda call: STANDS if call.example and call.example[0] == "meaning" else BLURRY
    )
    child, report = batch_of(log, root(SEED), proposer)
    assert (child.trial, child.withdrawn) == ((), (STANDS, BLURRY))
    assert report.refused == {CHANGES_READING: 2}


def test_a_reading_that_keeps_changing_stops_the_batch(
    kernel: StubKernel, tmp_path: Path
):
    """A reading that changes with every new build, whatever forms it holds: once every new form is out and it still
    differs, the batch stops with the head unchanged and nothing written."""
    kernel.drift = frozenset({"onboarding is too slow"})
    log = a_log(
        tmp_path,
        said("s-1", "p-1", 1, MEANING),
        said("s-1", "p-1", 2, SLOW_TURN),
        *STANDS_SESSION,
    )
    before = files_under(tmp_path)
    with pytest.raises(BatchError) as raised:
        _ = batch_of(log, root(SEED), always(STANDS))
    assert "EarlierReadingChanged" in str(raised.value)
    assert (raised.value.__cause__, raised.value.__context__) == (None, None)
    assert files_under(tmp_path) == before


@pytest.mark.usefixtures("kernel")
def test_a_form_taken_out_is_not_proposed_again(tmp_path: Path):
    seed, head = taking("seed")
    log = a_log(tmp_path, *CONFIRMED_SLOW, *STANDS_SESSION)
    first, _ = batch_of(log, head, always(SLOW), seed)
    assert first.withdrawn == (SLOW,)
    second, report = batch_of(log, first, always(SLOW), seed)
    assert second is first and report.refused == {WITHDRAWN_EARLIER: 1}


Reading = tuple[
    tuple[tuple[str, str, str, str | None], ...], tuple[tuple[str, ...], ...]
]


def reading(found: Any) -> Reading:
    """A unit's effects and the construction names on their receipts."""
    effects = tuple((e.tool, e.about, e.text, e.to) for e in found.effects)
    return effects, tuple(e.receipt.constructions for e in found.effects)


def lost_proposer() -> FakeProposer:
    return FakeProposer(
        lambda call: STANDS if call.example and call.example[0] == "meaning" else BLURRY
    )


#: batches over the fixtures above: (seed, head, log events, proposer)
SURVIVING: dict[
    str, Callable[[], tuple[Seed, GrammarVersion, list[Event], FakeProposer]]
] = {
    "example": lambda: (
        SEED,
        root(SEED),
        [*REASON_ASKED, *STANDS_SESSION],
        always(STANDS),
    ),
    "gap": lambda: (
        SEED,
        root(SEED),
        REASON_ASKED,
        FakeProposer(lambda c: ANSWER if c.asked == "reason" else None),
    ),
    "takes-from-seed": lambda: (
        *taking("seed"),
        [*CONFIRMED_SLOW, *STANDS_SESSION],
        always(SLOW),
    ),
    "takes-from-live": lambda: (
        *taking("live"),
        [*CONFIRMED_SLOW, *STANDS_SESSION],
        always(SLOW),
    ),
    "leaves-unread": lambda: (
        SEED,
        root(SEED),
        [
            said("s-1", "p-1", 1, MEANING),
            said("s-1", "p-1", 2, SLOW_TURN),
            *STANDS_SESSION,
            *confirmed_agent("s-fee", "p-3", FEE_TURN, "position", "the fee", "high"),
        ],
        lost_proposer(),
    ),
    "merges-into-confirmed": lambda: (SEED, root(SEED), R2_LOG, gap_way()),
    "makes-a-repeat": lambda: (SEED, root(SEED), R1_LOG, gap_way()),
    "promotes": lambda: (SEED, head_with(trial=(QUICK,)), PROMOTING, FakeProposer()),
    "withdraws": lambda: (SEED, head_with(trial=(QUICK,)), WITHDRAWING, always(STANDS)),
    "fewer-literal-words": lambda: (
        SEED,
        root(SEED),
        [
            *CONFIRMED_SLOW,
            *confirmed_agent("s-fee", "p-3", FEE_TURN, "position", "the fee", "high"),
        ],
        always(WORDS),
    ),
}


@pytest.mark.parametrize("name", list(SURVIVING))
def test_every_head_reading_survives_a_batch(
    kernel: StubKernel, tmp_path: Path, name: str
):
    """Each unit the head read (a construction's reading or a reply) reads the same under the child: the same effects
    and receipt names, the same reply. And each entry a construction read under the head is under the child with the
    same identity, status, receipt names and provisional flag (which only a promotion may lower, the names unchanged).
    What the head read through a trial form the batch withdrew is exempt, that reading or entry alone."""
    seed, head, events, proposer = SURVIVING[name]()
    log = a_log(tmp_path, *events)
    child, _ = batch_of(log, head, proposer, seed)
    gone = {f.text for f in child.withdrawn} - {f.text for f in head.withdrawn}
    exempt = {SPEC[text] for text in gone}

    def through_gone(names: tuple[str, ...]) -> bool:
        return any(name.split("#")[0] in exempt for name in names)

    old, new = replayed(kernel, head, log, seed), replayed(kernel, child, log, seed)
    units = entries = skipped = 0
    for sid, was in old.items():
        for turn_was, turn_now in zip(was.turns, new[sid].turns, strict=True):
            for unit_was, unit_now in zip(turn_was.reads, turn_now.reads, strict=True):
                if unit_was.unread:
                    continue
                if any(through_gone(e.receipt.constructions) for e in unit_was.effects):
                    skipped += 1
                    continue
                units += 1
                assert reading(unit_now) == reading(unit_was), (name, sid)
                assert unit_now.reply == unit_was.reply, (name, sid)
        held = {identity(f): f for f in new[sid].entries()}
        for fill in was.entries():
            if fill.receipt is None:
                continue
            if through_gone(fill.receipt.constructions):
                skipped += 1
                continue
            entries += 1
            now = held.get(identity(fill))
            assert now is not None and now.receipt is not None, (name, sid, fill.text)
            assert (now.status, now.receipt.constructions) == (
                fill.status,
                fill.receipt.constructions,
            ), (name, sid, fill.text)
            assert now.provisional == fill.provisional or (
                fill.provisional and not now.provisional
            ), (name, sid, fill.text)
    assert units > 0 and entries > 0
    assert (skipped > 0) == (name == "withdraws")


@pytest.mark.usefixtures("kernel")
def test_flagged_names_a_failing_seed_form_without_withdrawing_it(tmp_path: Path):
    log = a_log(
        tmp_path,
        said("s-1", "p-1", 1, SLOW_TURN),
        listed("s-1", "p-1", 2, "position", "onboarding", "too slow", 1),
        said("s-1", "p-1", 3, "no"),
        record("s-1", "p-1", 4, 3, "no", "rejection", SLOW),
        graded("s-1", "p-1", 5, "rejection", 3, SLOW),
    )
    head = head_with()
    child, report = batch_of(log, head, FakeProposer())
    assert child is head
    assert report.flagged == ["seed:1"]


@pytest.mark.parametrize(
    "others, goes_live", [(1, False), (2, True)], ids=["one", "two"]
)
@pytest.mark.usefixtures("kernel")
def test_a_trial_form_is_not_credited_with_the_fill_it_was_grown_from(
    tmp_path: Path, others: int, goes_live: bool
):
    """p-2's yes answered the agent's reading that ``STANDS`` was grown from, so it was logged crediting no
    construction: with one more person (elaborated) ``STANDS`` stays on trial; with two more, one elaborated, it goes
    live."""
    events = [*STANDS_SESSION]
    replies = [("yes. onboarding is too slow.", "elaborated_yes"), ("yes", "bare_yes")]
    for n, (reply, grade) in enumerate(replies[:others]):
        sid, person = f"s-{n + 3}", f"p-{n + 3}"
        events += [
            said(sid, person, 1, STANDS_TURN),
            listed(sid, person, 2, "meaning", TOPIC, "shared control", 1),
            said(sid, person, 3, reply),
            record(sid, person, 4, 3, "yes", grade, STANDS),
            graded(sid, person, 5, grade, 3, STANDS),
        ]
    head = head_with(trial=(STANDS,))
    child, _ = batch_of(a_log(tmp_path, *events), head, FakeProposer())
    if goes_live:
        assert (child.parent, child.trial, child.live) == (head.hash, (), (STANDS,))
    else:
        assert child is head


@pytest.mark.usefixtures("kernel")
def test_bare_replies_are_no_turns_and_no_units(tmp_path: Path):
    """Of four turns, "yes" alone is no turn; "yes. onboarding is too slow." is one turn of one unit, read; the last is
    unread. Two of three turns and two of three units read."""
    log = a_log(
        tmp_path,
        said("s-1", "p-1", 1, MEANING),
        said("s-1", "p-1", 2, "yes"),
        said("s-1", "p-1", 3, "yes. onboarding is too slow."),
        said("s-1", "p-1", 4, "the docs are thin."),
    )
    _, report = batch_of(log, root(SEED), FakeProposer())
    assert report.turns_read == pytest.approx(2 / 3)
    assert report.sentences_read == pytest.approx(2 / 3)


def test_every_new_grammar_is_checked_before_it_is_read(
    kernel: StubKernel, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """``drop_refused`` checks each build before any reader is made from it: here the head, the child the kernel
    refused a form of (checked, never read) and the child built again."""
    order: list[tuple[str, Grammar]] = []
    check, make_reader = drop_refused, Grammar.reader

    def checked(v: GrammarVersion, grammar: Grammar) -> GrammarVersion:
        order.append(("checked", grammar))
        return check(v, grammar)

    def reading(self: Grammar) -> Any:
        order.append(("read", self))
        return make_reader(self)

    monkeypatch.setattr(batch, "drop_refused", checked)
    monkeypatch.setattr(Grammar, "reader", reading)
    kernel.refuses = frozenset({STANDS.text})
    _ = batch_of(a_log(tmp_path, *STANDS_SESSION), root(SEED), always(STANDS))
    read = [grammar for kind, grammar in order if kind == "read"]
    assert (len(read), sum(1 for kind, _ in order if kind == "checked")) == (2, 3)
    for grammar in read:
        first = next(i for i, (_, g) in enumerate(order) if g is grammar)
        assert order[first][0] == "checked"


def test_an_empty_log_builds_nothing(kernel: StubKernel, tmp_path: Path):
    head = root(SEED)
    child, report = batch_of(InputLog(tmp_path / "no-log.jsonl"), head, FakeProposer())
    assert child is head and kernel.builds == []
    assert report == BatchReport(head.hash, 0.0, 0.0, 0.0, 0, 0, [])


@pytest.mark.usefixtures("kernel")
def test_a_form_the_check_raises_on_is_refused_without_its_words(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    odd = Form("{X} is an odd remark", (Step("hold", cast(Any, None)),))
    log, head = a_log(tmp_path, *STANDS_SESSION), root(SEED)
    with caplog.at_level(logging.WARNING):
        child, report = batch_of(log, head, always(odd))
    assert child is head
    # the check itself raised: counted apart from the forms it found problems with
    assert report.refused == {CHECK_FAILED: 1}
    warned = " ".join(r.getMessage() for r in caplog.records)
    assert "AttributeError" in warned and "odd remark" not in warned


WAY_TURN = "onboarding is way too slow."
#: R2: one turn; its first sentence, a gap after a question, is read by ``WAY`` into the words the person confirmed,
#: which ``SLOW`` read from its second sentence
R2_LOG = [
    said("s-1", "p-1", 1, MEANING),
    asked("s-1", "p-1", 2, "position", "onboarding"),
    said("s-1", "p-1", 3, "onboarding is way too slow. onboarding is too slow."),
    listed("s-1", "p-1", 4, "position", "onboarding", "too slow", 3),
    said("s-1", "p-1", 5, "yes"),
    record("s-1", "p-1", 6, 5, "yes", "bare_yes"),
    graded("s-1", "p-1", 7, "bare_yes", 5),
]
#: R1: an earlier gap turn that ``WAY`` reads into the words ``SLOW`` reads from the next turn
R1_LOG = [
    said("s-1", "p-1", 1, MEANING),
    asked("s-1", "p-1", 2, "position", "onboarding"),
    said("s-1", "p-1", 3, WAY_TURN),
    said("s-1", "p-1", 4, SLOW_TURN),
]
#: two persons confirm ``QUICK``'s reading, one elaborated: a head trial ``QUICK`` goes live
PROMOTING = [
    said("s-1", "p-1", 1, QUICK_TURN),
    listed("s-1", "p-1", 2, "position", "the release", "too quick", 1),
    said("s-1", "p-1", 3, "yes. onboarding is too slow."),
    record("s-1", "p-1", 4, 3, "yes", "elaborated_yes", QUICK),
    graded("s-1", "p-1", 5, "elaborated_yes", 3, QUICK),
    said("s-2", "p-2", 1, QUICK_TURN),
    listed("s-2", "p-2", 2, "position", "the release", "too quick", 1),
    said("s-2", "p-2", 3, "yes"),
    record("s-2", "p-2", 4, 3, "yes", "bare_yes", QUICK),
    graded("s-2", "p-2", 5, "bare_yes", 3, QUICK),
]
#: p-3 rejects ``QUICK``'s reading: a head trial ``QUICK`` is withdrawn in the batch
WITHDRAWING = [
    said("s-3", "p-3", 1, MEANING),
    said("s-3", "p-3", 2, QUICK_TURN),
    listed("s-3", "p-3", 3, "position", "the release", "too quick", 2),
    said("s-3", "p-3", 4, "no"),
    record("s-3", "p-3", 5, 4, "no", "rejection", QUICK),
    graded("s-3", "p-3", 6, "rejection", 4, QUICK),
    *STANDS_SESSION,
]


def gap_way() -> FakeProposer:
    return FakeProposer(lambda call: WAY if call.asked == "position" else None)


def test_a_new_form_merging_into_a_confirmed_entry_is_withdrawn(
    kernel: StubKernel, tmp_path: Path
):
    """R2. ``WAY`` reads only a gap, but its reading of it has the confirmed entry's identity and arrives first, so the
    fold would keep ``WAY``'s receipt on it (provisional). The entry changed: ``WAY`` is withdrawn, and the entry keeps
    ``SLOW``'s receipt."""
    log = a_log(tmp_path, *R2_LOG)
    child, report = batch_of(log, root(SEED), gap_way())
    assert (child.trial, child.withdrawn) == ((), (WAY,))
    assert report.refused == {CHANGES_READING: 1}
    [entry] = replayed(kernel, child, log)["s-1"].state.entries(
        "position", "onboarding"
    )
    assert entry.receipt is not None
    assert (entry.status, entry.receipt.constructions, entry.provisional) == (
        "confirmed",
        (SPEC[SLOW.text],),
        False,
    )


@pytest.mark.usefixtures("kernel")
def test_a_form_taken_out_for_a_merge_cannot_go_live_on_one_more_person(
    tmp_path: Path,
):
    """R2b. After R2's batch, p-2 confirms, elaborated, the same words from ``WAY``'s sentence. ``WAY`` was withdrawn, so
    it cannot go live on p-1's yes (given to ``SLOW``'s reading) and p-2's; proposed again, it is refused."""
    log = a_log(tmp_path, *R2_LOG)
    first, _ = batch_of(log, root(SEED), gap_way())
    for event in (
        said("s-2", "p-2", 1, WAY_TURN),
        listed("s-2", "p-2", 2, "position", "onboarding", "too slow", 1),
        said("s-2", "p-2", 3, "yes. onboarding is too slow."),
        record("s-2", "p-2", 4, 3, "yes", "elaborated_yes"),
        graded("s-2", "p-2", 5, "elaborated_yes", 3),
    ):
        log.append(event)
    second, report = batch_of(log, first, gap_way())
    assert WAY not in second.live and WAY in second.withdrawn
    assert report.refused == {WITHDRAWN_EARLIER: 1}


@pytest.mark.usefixtures("kernel")
def test_a_new_form_that_makes_a_later_entry_a_repeat_is_withdrawn(tmp_path: Path):
    """R1. ``WAY`` reads an earlier gap turn into the words ``SLOW`` reads from the next turn, so the fold would drop
    ``SLOW``'s live-read entry as a repeat of ``WAY``'s provisional one. ``WAY`` is withdrawn; the counts stay."""
    log = a_log(tmp_path, *R1_LOG)
    head = root(SEED)
    _, before = batch_of(log, head, FakeProposer())
    child, report = batch_of(log, head, gap_way())
    assert (child.trial, child.withdrawn) == ((), (WAY,))
    assert report.refused == {CHANGES_READING: 1}
    assert (report.live_read, report.trial_read) == (before.live_read, 0) == (2, 0)


def unit_replay(*reads: Read) -> dict[str, Replayed]:
    """One session of one turn whose reads are ``reads``."""
    turn = TurnRead(said("s-1", "p-1", 1, "x"), None, reads)
    return {"s-1": Replayed((turn.said,), SessionState(topic=TOPIC), (turn,))}


def effect_of(tool: str, text: str, *names: str) -> Effect:
    return Effect(tool, "onboarding", text, None, Receipt(names, "g", (0, 1), None))


def test_a_bare_reply_read_otherwise_is_a_changed_reading():
    yes = Read("yes", (), "yes", False)
    assert changed_readings(unit_replay(yes), unit_replay(yes), frozenset()) == []
    unread = Read("yes", (), None, True)
    assert changed_readings(unit_replay(yes), unit_replay(unread), frozenset()) == [()]
    read = Read("yes", (effect_of("hold", "yes", "new.t9.0"),), None, False)
    assert changed_readings(unit_replay(yes), unit_replay(read), frozenset()) == [
        ("new.t9.0",)
    ]


def test_the_guard_compares_the_forms_a_receipt_names_not_the_argument_rows():
    """Spec 2b: a receipt names the forms in ``constructions`` and the argument rows read inside their slots apart
    (``argument_constructions``), and the growth guard compares the forms alone: the head's and the child's searches may
    apply other argument rows (two stores, other roots) and the reading has not changed; another form has."""

    def argued(*rows: str, form: str = "seed.t2.0") -> Effect:
        return Effect("hold", "onboarding", "slow", None, Receipt((form,), "g", (0, 1), None, argument_constructions=rows))  # fmt: skip

    head = unit_replay(Read("x", (argued("cx.because", "op.not.mid"),), None, False))
    other_rows = unit_replay(Read("x", (argued("cx.since"),), None, False))
    assert changed_readings(head, other_rows, frozenset()) == []
    other_form = unit_replay(Read("x", (argued("cx.because", form="new.t3.0"),), None, False))  # fmt: skip
    assert changed_readings(head, other_form, frozenset()) == [("new.t3.0",)]


def test_only_the_effect_through_a_withdrawn_form_is_exempt():
    """A unit with an effect through a trial form this batch withdrew (``gone.t1.0``) and one through a seed form: the
    first may change, the second must stay."""
    gone = effect_of("hold", "slow", "gone.t1.0")
    kept = effect_of("ground", "the docs", "seed.t2.0")
    head = unit_replay(Read("x", (gone, kept), None, False))
    skip = frozenset({"gone.t1.0"})
    still = unit_replay(
        Read("x", (effect_of("hold", "fast", "new.t3.0"), kept), None, False)
    )
    assert changed_readings(head, still, skip) == []
    lost = unit_replay(Read("x", (effect_of("hold", "fast", "new.t3.0"),), None, False))
    assert changed_readings(head, lost, skip) == [("new.t3.0",)]


# -- faults -----------------------------------------------------------------------------------------------------------


def files_under(root_dir: Path) -> dict[Path, bytes]:
    return {p: p.read_bytes() for p in sorted(root_dir.rglob("*")) if p.is_file()}


@pytest.mark.parametrize("fault", ["engine", "child-engine", "build"])
def test_an_engine_fault_leaves_the_head_unchanged(
    kernel: StubKernel, tmp_path: Path, fault: str
):
    """An engine that fails a read (under the head, or only under the child), or a build that never finishes (the
    kernel raises while teaching the proposed form, on every build: built again twice, then the batch stops). No file
    is written or changed, and the error carries the fault's type alone."""
    if fault == "build":
        kernel.faulty = frozenset({STANDS.text})
    else:
        kernel.error = RuntimeEngineError("the engine stopped")
        kernel.error_with = STANDS.text if fault == "child-engine" else None
    log = a_log(tmp_path, *STANDS_SESSION)
    head = head_with(live=(COSTLY,))
    versions = Versions(tmp_path / "versions")
    versions.save(root(SEED))
    versions.save(head)
    before = files_under(tmp_path)
    with pytest.raises(BatchError) as raised:
        _ = batch_of(log, head, always(STANDS))
    message = str(raised.value)
    expected = "SeedError" if fault == "build" else "EngineUnavailable"
    assert expected in message
    assert "shared control" not in message and "{" not in message
    assert (raised.value.__cause__, raised.value.__context__) == (None, None)
    # the log, the versions directory and the scratch ledger: nothing written, nothing left
    assert files_under(tmp_path) == before
    if fault == "build":
        assert kernel.builds == [head.hash, *[kernel.builds[1]] * 3]
    if fault == "child-engine":
        assert len(kernel.builds) == 2 and kernel.builds[0] == head.hash


def test_a_build_an_engine_fault_ended_is_built_again(kernel: StubKernel):
    """An engine fault while the argument grammar's examples are read ends that build with ``RuntimeEngineError``:
    ``_built`` builds again, as after a teach the kernel raised on, at most ``REBUILDS`` more times in all (the two
    kinds of fault count together), then raises the last fault."""
    v = root(SEED)
    kernel.install_faults = batch.REBUILDS
    built, grammar = batch._built(SEED, v, UntouchableEngine())  # pyright: ignore[reportPrivateUsage, reportArgumentType]
    assert built is v and grammar.hash == v.hash
    assert kernel.builds == [v.hash] * (batch.REBUILDS + 1)
    kernel.builds.clear()
    kernel.install_faults = batch.REBUILDS + 1
    with pytest.raises(RuntimeEngineError):
        _ = batch._built(SEED, v, UntouchableEngine())  # pyright: ignore[reportPrivateUsage, reportArgumentType]
    assert kernel.builds == [v.hash] * (batch.REBUILDS + 1)
    # one install fault, then a teach that raises on every build: the same count, and the last fault is raised
    kernel.builds.clear()
    kernel.install_faults = 1
    kernel.faulty = frozenset({STANDS.text})
    child = head_with(trial=(STANDS,))
    with pytest.raises(SeedError, match="build again"):
        _ = batch._built(SEED, child, UntouchableEngine())  # pyright: ignore[reportPrivateUsage, reportArgumentType]
    assert kernel.builds == [child.hash] * (batch.REBUILDS + 1)


def test_an_engine_fault_in_every_build_leaves_the_head_unchanged(
    kernel: StubKernel, tmp_path: Path
):
    """The engine faults while the argument grammar's examples are read, in every build: the head's build is built
    again twice, then the batch stops with ``BatchError`` naming the fault's type, and nothing is written."""
    kernel.install_faults = batch.REBUILDS + 1
    log = a_log(tmp_path, *STANDS_SESSION)
    head = head_with(live=(COSTLY,))
    before = files_under(tmp_path)
    with pytest.raises(BatchError, match="RuntimeEngineError") as raised:
        _ = batch_of(log, head, always(STANDS))
    assert (raised.value.__cause__, raised.value.__context__) == (None, None)
    assert files_under(tmp_path) == before
    assert kernel.builds == [head.hash] * (batch.REBUILDS + 1)


# -- stopping -----------------------------------------------------------------------------------------------------------


def report(new_categories: int) -> BatchReport:
    return BatchReport("v", 0.0, 0.0, 0.0, 0, new_categories, [])


def test_stop_after_two_batches_without_a_new_category():
    assert not should_stop([])
    assert not should_stop([report(0)])
    assert not should_stop([report(1), report(0)])
    assert not should_stop([report(0), report(0), report(2)])
    assert should_stop([report(0), report(0)])
    assert should_stop([report(3), report(1), report(0), report(0)])


# -- on the engine ------------------------------------------------------------------------------------------------------


@pytest.mark.needs_fcg
def test_a_whole_batch_on_the_engine(interview_engine: Any, tmp_path: Path):
    """A confirmed agent fill becomes a trial form, and the replay reads the turn through it."""
    log = a_log(tmp_path, *STANDS_SESSION)
    head = root(SEED)
    proposer = FakeProposer(lambda call: STANDS if call.example else None)
    child, report, _ = run_batch(
        log,
        head,
        SEED,
        proposer,
        interview_engine,
        categories_beside(log),
        NoCategories(),
    )
    assert [call.example for call in proposer.calls] == [
        ("meaning", TOPIC, "shared control")
    ]
    assert (child.parent, child.trial) == (head.hash, (STANDS,))
    assert (report.version, report.new_forms, report.refused) == (child.hash, 1, {})
    assert (report.construction_read_share, report.trial_read) == (1.0, 1)
    grammar = build_version(SEED, child, interview_engine)
    reader = grammar.reader()
    try:
        found = replay(sessions(log)["s-stands"], cached(reader.read))
    finally:
        reader.close()
    fill = entry(found, "meaning", "shared control")
    assert fill.receipt is not None
    assert (fill.source, fill.also_agent, fill.status) == (
        "construction",
        True,
        "confirmed",
    )
    assert any(
        name.split("#")[0] in grammar.forms[STANDS.text]
        for name in fill.receipt.constructions
    )


def receipt_of(grammar: Grammar, text: str) -> tuple[str, tuple[str, ...]]:
    """The words and the construction names of the one effect ``text`` reads to."""
    reader = grammar.reader()
    try:
        [found] = reader.read(text)
    finally:
        reader.close()
    [effect] = found.effects
    return effect.text, effect.receipt.constructions


@pytest.mark.needs_fcg
def test_a_form_with_more_literal_words_takes_a_sentence_on_the_engine(
    interview_engine: Any, tmp_path: Path
):
    """The pinned kernel's precedence, whatever a form's status: of two forms that read one sentence, the one with
    more literal words takes it. A trial ``{X} is too {Y}`` does not take "onboarding is too slow" from the seed's
    ``{X} is too slow``; a trial ``{X} is too slow`` takes it from the seed's ``{X} is too {Y}``. So the batch guards:
    the new form that takes a confirmed turn's sentence is withdrawn, and the turn reads as before."""

    def owner(grammar: Grammar, names: tuple[str, ...]) -> str:
        [text] = [
            t
            for t, ids in grammar.forms.items()
            if any(n.split("#")[0] in ids for n in names)
        ]
        return text

    kept = build_version(SEED, extend(root(SEED), SEED, [WORDS])[0], interview_engine)
    words, names = receipt_of(kept, "onboarding is too slow")
    assert (words, owner(kept, names)) == ("too slow", SLOW.text)
    head = root(SEED_GENERIC)
    taken = build_version(
        SEED_GENERIC, extend(head, SEED_GENERIC, [SLOW])[0], interview_engine
    )
    words, names = receipt_of(taken, "onboarding is too slow")
    assert (words, owner(taken, names)) == ("too slow", SLOW.text)

    log = a_log(tmp_path, *CONFIRMED_SLOW, *STANDS_SESSION)
    child, report, _ = run_batch(
        log,
        head,
        SEED_GENERIC,
        always(SLOW),
        interview_engine,
        categories_beside(log),
        NoCategories(),
    )
    assert (child.parent, child.trial, child.withdrawn) == (head.hash, (), (SLOW,))
    assert report.refused == {CHANGES_READING: 1}
    grammar = build_version(SEED_GENERIC, child, interview_engine)
    words, names = receipt_of(grammar, "onboarding is too slow")
    assert (words, owner(grammar, names)) == ("slow", WORDS.text)
    reader = grammar.reader()
    try:
        state = replay(sessions(log)["s-1"], cached(reader.read)).state
    finally:
        reader.close()
    assert [
        (f.text, f.status, f.source) for f in state.entries("position", "onboarding")
    ] == [("slow", "confirmed", "construction")]
