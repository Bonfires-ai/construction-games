"""The batch: proposals from confirmed agent fills and from gaps, trial forms, a replay of every session under the new
grammar, and the counters.

Engine-free tests build each version on the interview tests' stub runtime (``tests.interview.test_reader``'s
``StubRuntime`` and ``Walk``) through a patched ``batch.build_version``: ``StubKernel`` teaches the seed's forms, then
the live ones, then the trial ones, and each form reads the sentences ``READS`` gives it (a form taught later wins a
sentence, standing for the kernel's precedence). The last test (``needs_fcg``) runs a whole small batch on the engine.
Seeds, forms, persons and sentences are invented."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, override

import pytest
from memory_kernel.runtime.api import TurnPlan, unread_plan
from memory_kernel.runtime.engine import RuntimeEngineError
from memory_kernel.runtime.executor import Turn

from construction_games.growth import batch
from construction_games.growth.batch import (
    FORM_PROBLEMS,
    KERNEL_REFUSED,
    BatchError,
    BatchReport,
    due,
    run_batch,
    should_stop,
)
from construction_games.growth.replay import Replayed, cached, replay, sessions
from construction_games.growth.versions import (
    ALREADY_KNOWN,
    WITHDRAWN_EARLIER,
    GrammarVersion,
    Versions,
    build_version,
    extend,
    root,
    version_hash,
)
from construction_games.interview.grade import Standing
from construction_games.interview.log import Event, InputLog
from construction_games.interview.state import Fill
from construction_games.interview.reader import ASKED_ABOUT
from construction_games.seed.build import KERNEL_RAISED, Grammar, grammar_hash
from construction_games.seed.model import Form, Seed, Step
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
ANSWER = Form("because of {Y}", (step("ground", ASKED_ABOUT, "{Y}"),), answers="reason")
#: a form with a problem of its own: its step uses a slot its text does not have
BROKEN = Form("{X} is fine", (step("hold", "{X}", "{Y}"),))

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
    ANSWER.text: {
        "because of the handoffs": (
            ("ground", {"about": ASKED_ABOUT, "text": "handoffs"}),
        )
    },
}
#: each form's construction (its spec id, the same in every build, as the kernel's)
SPEC = {text: f"form{n}.t{n}.0" for n, text in enumerate(READS)}


class ByText(Walk):
    """The stub's kernel over several forms: each planned sentence is read by its own ``Walk``; any other is unread."""

    def __init__(self, walks: dict[str, Walk]) -> None:
        super().__init__()
        self.walks: dict[str, Walk] = walks
        self.by_plan: dict[str, Walk] = {}

    @override
    def plan(self, turn: Turn) -> TurnPlan:
        walk = self.walks.get(turn.text)
        if walk is None:
            return unread_plan("stub", turn, ["no construction read the turn"])
        found = walk.plan(turn)
        self.by_plan[found.plan_id] = walk
        return found

    @override
    def resume(self, plan_id: str) -> TurnPlan:
        return self.by_plan[plan_id].resume(plan_id)


@dataclass
class StubKernel:
    """``build_version`` on the stub runtime. ``refuses``: form texts the kernel examines and refuses; ``faulty``:
    form texts it raises on while teaching, on every build; ``error``: what every plan raises (an engine failure)."""

    refuses: frozenset[str] = frozenset()
    faulty: frozenset[str] = frozenset()
    error: Exception | None = None
    builds: list[str] = field(default_factory=list)

    def build(self, seed: Seed, v: GrammarVersion, _engine: object) -> Grammar:
        self.builds.append(v.hash)
        given = (*seed.forms, *v.live, *v.trial)
        taught = [f for f in given if f.text not in self.refuses | self.faulty]
        walks: dict[str, Walk] = {}
        for form in taught:  # a form taught later wins a sentence
            for sentence, steps in READS.get(form.text, {}).items():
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
        runtime = claimed(StubRuntime(walk=ByText(walks), error=self.error))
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


def reflected(
    session: str, person: str, seq: int, state: str, about: str, text: str, turn: int
) -> Event:
    return Event(
        "reflected",
        session,
        person,
        TOPIC,
        seq,
        text=text,
        state=state,
        about=about,
        turn=turn,
    )


def closed(session: str, person: str, seq: int) -> Event:
    return Event("closed", session, person, TOPIC, seq)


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
    """A session in which the agent read ``words`` of the only turn as ``state`` about ``about``, the interviewer
    reflected them, the person said yes and the session closed."""
    return [
        said(session, person, 1, turn_text),
        agent(session, person, 2, state, about, turn_text, words),
        reflected(session, person, 3, state, about, words, 1),
        said(session, person, 4, "yes"),
        closed(session, person, 5),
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
) -> GrammarVersion:
    """A child of SEED's root with these forms."""
    parent, seed_hash = root(SEED).hash, grammar_hash(SEED)
    return GrammarVersion(
        version_hash(parent, seed_hash, trial, live, withdrawn),
        parent,
        seed_hash,
        trial,
        live,
        withdrawn,
    )


def batch_of(
    log: InputLog, head: GrammarVersion, proposer: FakeProposer
) -> tuple[GrammarVersion, BatchReport]:
    return run_batch(log, head, SEED, proposer, UntouchableEngine())  # pyright: ignore[reportArgumentType]


def replayed(
    kernel: StubKernel, v: GrammarVersion, log: InputLog
) -> dict[str, Replayed]:
    """Every session of ``log`` replayed under ``v`` built on the stub's kernel."""
    grammar = kernel.build(SEED, v, None)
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


@pytest.mark.usefixtures("kernel")
def test_confirmed_agent_fill_becomes_a_trial_form(tmp_path: Path):
    """The proposer is given the sentence, the asked state, the open states and the example (state, target, span); an
    unconfirmed agent fill is not used."""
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
    assert (before.turns_read, before.sentences_read) == (0.5, 0.5)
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
        reflected("s-1", "p-1", 6, "reason", "onboarding", "the handoffs", 4),
        said("s-1", "p-1", 7, "yes"),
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
def test_standing_is_recomputed_from_the_log(tmp_path: Path):
    """Two persons confirmed the trial form's readings, one with more said: it goes live, whatever a stored tally says
    (here, a ledger beside the log in which it was rejected three times)."""
    log = a_log(
        tmp_path,
        said("s-1", "p-1", 1, QUICK_TURN),
        reflected("s-1", "p-1", 2, "position", "the release", "too quick", 1),
        said("s-1", "p-1", 3, "yes. onboarding is too slow."),
        said("s-2", "p-2", 1, QUICK_TURN),
        reflected("s-2", "p-2", 2, "position", "the release", "too quick", 1),
        said("s-2", "p-2", 3, "yes"),
    )
    stored = Standing(log.path.parent.parent / "standing.json")
    for _ in range(3):
        stored.record([SPEC[QUICK.text]], "rejection", "p-9")
    kept = (log.path.parent.parent / "standing.json").read_bytes()
    head = head_with(trial=(QUICK,))
    child, _ = batch_of(log, head, FakeProposer())
    assert (child.parent, child.trial, child.live) == (head.hash, (), (QUICK,))
    assert (log.path.parent.parent / "standing.json").read_bytes() == kept
    assert sorted(p.name for p in log.path.parent.iterdir()) == [log.path.name]


@pytest.mark.usefixtures("kernel")
def test_batch_is_additive(tmp_path: Path):
    """Every live form of the parent is live in the child, every form of the parent is in it, and the child is saved as
    a child of the head."""
    log = a_log(
        tmp_path,
        *STANDS_SESSION,
        said("s-3", "p-3", 1, MEANING),
        said("s-3", "p-3", 2, QUICK_TURN),
        reflected("s-3", "p-3", 3, "position", "the release", "too quick", 2),
        said("s-3", "p-3", 4, "no"),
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


def test_confirmed_fill_survives_a_different_reading(
    kernel: StubKernel, tmp_path: Path
):
    """The child reads a confirmed turn differently: the confirmed version stays current, and the new reading is a
    proposed sibling listed in ``rereads`` by session, turn and state."""
    log = a_log(
        tmp_path,
        said("s-1", "p-1", 1, MEANING),
        said("s-1", "p-1", 2, SLOW_TURN),
        reflected("s-1", "p-1", 3, "position", "onboarding", "too slow", 2),
        said("s-1", "p-1", 4, "yes"),
        *confirmed_agent("s-fee", "p-2", FEE_TURN, "position", "the fee", "high"),
    )
    child, report = batch_of(log, root(SEED), always(WORDS))
    assert child.trial == (WORDS,)
    assert report.rereads == [("s-1", 2, "position")]
    state = replayed(kernel, child, log)["s-1"].state
    current = state.current("position", "onboarding")
    assert current is not None and (current.text, current.status) == (
        "too slow",
        "confirmed",
    )
    assert [(f.text, f.status) for f in state.entries("position", "onboarding")] == [
        ("slow", "proposed"),
        ("too slow", "confirmed"),
    ]


@pytest.mark.usefixtures("kernel")
def test_new_categories_counts_what_no_earlier_form_carries(tmp_path: Path):
    """``c-cost`` is carried by no seed form, ``c-slow`` by the seed's ``SLOW``."""
    log = a_log(
        tmp_path,
        *confirmed_agent(
            "s-1",
            "p-1",
            "the bridge is too costly.",
            "position",
            "the bridge",
            "too costly",
        ),
        *confirmed_agent(
            "s-2", "p-2", "the forum is too dull.", "position", "the forum", "too dull"
        ),
    )
    proposer = FakeProposer(
        lambda call: COSTLY
        if call.example and call.example[1] == "the bridge"
        else DULL
    )
    child, report = batch_of(log, root(SEED), proposer)
    assert child.trial == (COSTLY, DULL)
    assert (report.new_forms, report.new_categories) == (2, 1)


@pytest.mark.usefixtures("kernel")
def test_flagged_names_a_failing_seed_form_without_withdrawing_it(tmp_path: Path):
    log = a_log(
        tmp_path,
        said("s-1", "p-1", 1, SLOW_TURN),
        reflected("s-1", "p-1", 2, "position", "onboarding", "too slow", 1),
        said("s-1", "p-1", 3, "no"),
    )
    head = head_with()
    child, report = batch_of(log, head, FakeProposer())
    assert child is head
    assert report.flagged == ["seed:1"]


# -- faults -----------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("fault", ["engine", "build"])
def test_an_engine_fault_leaves_the_head_unchanged(
    kernel: StubKernel, tmp_path: Path, fault: str
):
    """An engine that fails a read, or a build that never finishes (the kernel raises while teaching the proposed
    form, on every build: built again twice, then the batch stops). Nothing is written, and the error carries the
    fault's type alone."""
    if fault == "engine":
        kernel.error = RuntimeEngineError("the engine stopped")
    else:
        kernel.faulty = frozenset({STANDS.text})
    log = a_log(tmp_path, *STANDS_SESSION)
    head = head_with(live=(COSTLY,))
    versions = Versions(tmp_path / "versions")
    versions.save(root(SEED))
    versions.save(head)
    with pytest.raises(BatchError) as raised:
        _ = batch_of(log, head, always(STANDS))
    message = str(raised.value)
    expected = "EngineUnavailable" if fault == "engine" else "SeedError"
    assert expected in message
    assert "shared control" not in message and "{" not in message
    assert (raised.value.__cause__, raised.value.__context__) == (None, None)
    assert versions.head() == head
    assert sorted(p.name for p in log.path.parent.iterdir()) == [log.path.name]
    if fault == "build":
        assert kernel.builds == [head.hash, *[kernel.builds[1]] * 3]


# -- when a batch is due ---------------------------------------------------------------------------------------------


def test_due_after_three_closed_sessions(tmp_path: Path):
    """Two closed sessions and one still open are not due; three closed are; three closed that were all batched are
    not; a fourth closed one makes three unbatched again."""
    log = a_log(
        tmp_path,
        said("s-1", "p-1", 1, MEANING),
        closed("s-1", "p-1", 2),
        said("s-2", "p-2", 1, MEANING),
        closed("s-2", "p-2", 2),
        said("s-3", "p-3", 1, MEANING),
    )
    assert not due(log, set())
    log.append(closed("s-3", "p-3", 2))
    assert due(log, set())
    assert not due(log, {"s-1", "s-2", "s-3"})
    assert not due(log, {"s-1"})
    log.append(said("s-4", "p-4", 1, MEANING))
    log.append(closed("s-4", "p-4", 2))
    assert due(log, {"s-1"})
    assert not due(InputLog(tmp_path / "no-log.jsonl"), set())


# -- stopping -----------------------------------------------------------------------------------------------------------


def report(new_categories: int) -> BatchReport:
    return BatchReport("v", 0.0, 0.0, 0.0, 0, new_categories, [], [])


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
    child, report = run_batch(log, head, SEED, proposer, interview_engine)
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
