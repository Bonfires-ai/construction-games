"""Categories over fills: a fill's category from the construction in its receipt, else from a category grammar that
reads its text; the append-only category store; and the batch adding categories a proposer makes from uncategorised
fills.

Engine-free tests read through a stub category kernel (``StubCategories``, patched in for ``build_categories``): each
category's phrasings read the texts equal to them once squashed, on the interview tests' stub runtime. The batch tests
build the interview grammar on ``tests.growth.test_batch``'s ``StubKernel``. The ``needs_fcg`` tests build category
grammars on the engine; the first is the probe that decided the path (``category_grammar``'s module docstring). Fills,
phrasings, labels and persons are invented."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, cast, override

import pytest
from memory_kernel.runtime.api import TurnPlan, unread_plan
from memory_kernel.runtime.engine import RuntimeEngine, RuntimeEngineError
from memory_kernel.runtime.executor import Turn

from construction_games.analysis import categories
from construction_games.analysis.categories import (
    LABEL_KNOWN,
    MALFORMED,
    READS_TOO_FEW,
    Added,
    Categories,
    Category,
    CategorySet,
    add_categories,
    categorise,
    grown,
    seed_categories,
    set_hash,
)
from construction_games.analysis.category_grammar import (
    REFUSED_BY_KERNEL,
    CategoryGrammar,
    build_categories,
)
from construction_games.growth.batch import BatchError, run_batch
from construction_games.growth.replay import Replayed, cached, replay, sessions
from construction_games.growth.versions import build_version, root
from construction_games.interview.kernel_shims import StaleGrammar, engine_held
from construction_games.interview.log import InputLog
from construction_games.interview.reader import Reader
from construction_games.interview.state import Fill, Receipt, identity, squash
from tests.growth.test_batch import (
    FEE_TURN,
    MEANING,
    SEED,
    SEED_GENERIC,
    SLOW_TURN,
    STANDS_SESSION,
    TOPIC,
    FakeProposer,
    StubKernel,
    a_log,
    confirmed_agent,
    kernel,
    replayed,
    said,
)
from tests.growth.test_versions import UntouchableEngine, category, grammar_with
from tests.interview.test_reader import HOLD_STEP, StubRuntime, Walk, claimed

__all__ = ["kernel"]  # the fixture that patches the interview grammar's build

SINCE = "v-test"
#: an engine any use of which fails the test: the engine-free tests build no grammar on it (stubs stand in)
NO_ENGINE = cast(RuntimeEngine, cast(object, UntouchableEngine()))
#: seed categories: a position and a reason a two-step form carries
SLOW_VIEW = category("c-slow", "position")
HANDOFFS = category("c-handoffs", "reason")
OWNED_TURN = "decentralization means nobody controls it."


def batch_category(
    cid: str,
    label: str,
    forms: Sequence[str],
    state: str = "meaning",
    topic: str = TOPIC,
) -> Category:
    return Category(cid, label, state, topic, tuple(forms), "batch", SINCE)


def receipt(*names: str) -> Receipt:
    return Receipt(constructions=names, grammar=SINCE, span=(0, 10), asked=None)


def fill(state: str, text: str, receipt: Receipt | None = None) -> Fill:
    """A proposed entry: a construction's with ``receipt``, else the agent's."""
    return Fill(
        state=state,
        about=TOPIC if state == "meaning" else "onboarding",
        text=text,
        turn=1,
        status="proposed",
        source="construction" if receipt else "agent",
        receipt=receipt,
        model=None if receipt else "m-test",
    )


# -- the stub category kernel -------------------------------------------------------------------------------------


class ByWords(Walk):
    """The stub's category kernel: each planned text, squashed, is read by its own walk; any other is unread."""

    def __init__(self, walks: dict[str, Walk]) -> None:
        super().__init__()
        self.walks: dict[str, Walk] = walks
        self.by_plan: dict[str, Walk] = {}

    @override
    def plan(self, turn: Turn) -> TurnPlan:
        walk = self.walks.get(squash(turn.text))
        if walk is None:
            return unread_plan("stub", turn, ["no construction read the turn"])
        found = walk.plan(turn)
        self.by_plan[found.plan_id] = walk
        return found

    @override
    def resume(self, plan_id: str) -> TurnPlan:
        return self.by_plan[plan_id].resume(plan_id)


@dataclass
class StubCategories:
    """``build_categories`` on the stub runtime: each category's phrasings, in order, read the texts equal to them once
    squashed, through a ``categorise`` step whose label is the category's id. ``refuses``: phrasings the kernel refuses
    (their category is refused, as the real build refuses it); ``error``: what every build raises."""

    refuses: frozenset[str] = frozenset()
    error: Exception | None = None
    builds: list[tuple[str, ...]] = field(default_factory=list)

    def build(self, given: Sequence[Category], _engine: object) -> CategoryGrammar:
        if self.error is not None:
            raise self.error
        self.builds.append(tuple(c.id for c in given))
        walks: dict[str, Walk] = {}
        cited: dict[str, str] = {}
        refused: dict[str, str] = {}
        for n, made in enumerate(given):
            if any(form in self.refuses for form in made.forms):
                refused[made.id] = REFUSED_BY_KERNEL
                continue
            for k, form in enumerate(made.forms):
                spec = f"phrase{n}x{k}.t{n}x{k}.0"
                step = ("categorise", {"label": made.id})
                walks[squash(form)] = Walk(step, applied=(spec,))
                cited[spec] = made.id
        runtime = claimed(StubRuntime(walk=ByWords(walks)))
        given_by_id = {c.id: c for c in given}
        return CategoryGrammar(runtime, cited, given_by_id, refused)  # pyright: ignore[reportArgumentType]


@pytest.fixture
def stub_categories(monkeypatch: pytest.MonkeyPatch) -> StubCategories:
    stub = StubCategories()
    monkeypatch.setattr(categories, "build_categories", stub.build)
    return stub


def grammar_of(*given: Category) -> CategoryGrammar:
    return StubCategories().build(given, None)


@dataclass(frozen=True)
class CategoryCall:
    texts: tuple[str, ...]
    state: str
    topic: str


@dataclass
class FakeCategoryProposer:
    """A ``CategoryProposer`` that records each call and answers with ``answer(call)``."""

    answer: Callable[[CategoryCall], list[tuple[str, list[str]]]] = lambda _c: []
    calls: list[CategoryCall] = field(default_factory=list)

    def propose(
        self, texts: Sequence[str], state: str, topic: str
    ) -> list[tuple[str, list[str]]]:
        call = CategoryCall(tuple(texts), state, topic)
        self.calls.append(call)
        return self.answer(call)


def proposing(*made: tuple[str, list[str]]) -> FakeCategoryProposer:
    return FakeCategoryProposer(lambda _call: list(made))


def store_of(tmp_path: Path) -> Categories:
    return Categories(tmp_path / "interview" / "categories")


# -- categorise ---------------------------------------------------------------------------------------------------


def test_seed_form_fill_gets_its_category():
    """A receipt names the construction, not the step: a two-step form's reading leads to both steps' categories, and
    each fill takes the one of its own state. The receipt's category comes before any category construction."""
    grammar = grammar_with({}, cited={"because.t1.0": (SLOW_VIEW, HANDOFFS)})
    position = fill("position", "too slow", receipt("because.t1.0", "np-bare"))
    reason = fill("reason", "the handoffs", receipt("because.t1.0#v1"))
    assert categorise(position, TOPIC, grammar) == "c-slow"
    assert categorise(reason, TOPIC, grammar) == "c-handoffs"
    reader = grammar_of(
        batch_category("cat-slow", "slow", ["too slow"], state="position")
    ).reader()
    try:
        assert categorise(position, TOPIC, grammar, reader) == "c-slow"
    finally:
        reader.close()


def test_two_phrasings_one_category():
    """ "takes forever" and "is too slow" land in one category; a final mark does not stop a reading (K3)."""
    slow = batch_category(
        "cat-slow", "slow", ["takes forever", "is too slow"], state="position"
    )
    reader = grammar_of(slow).reader()
    try:
        found = [
            categorise(fill("position", text), TOPIC, grammar_with({}), reader)
            for text in ("takes forever", "Is too slow", "takes forever.")
        ]
    finally:
        reader.close()
    assert found == ["cat-slow", "cat-slow", "cat-slow"]


def test_uncategorised_fill_is_none():
    grammar = grammar_with({}, cited={"slow.t1.0": (SLOW_VIEW,)})
    reader = grammar_of(
        batch_category("cat-slow", "slow", ["takes forever"], state="position"),
        batch_category("cat-own", "ownerless", ["nobody owns it"], topic="ethereum"),
    ).reader()
    try:
        # nothing reads it
        assert categorise(fill("position", "is fine"), TOPIC, grammar, reader) is None
        # a category of another state, or of another topic, reads its text
        assert (
            categorise(fill("reason", "takes forever"), TOPIC, grammar, reader) is None
        )
        assert (
            categorise(fill("meaning", "nobody owns it"), TOPIC, grammar, reader)
            is None
        )
        # its receipt's category is of another state, and no category construction reads it
        slow = fill("reason", "too slow", receipt("slow.t1.0"))
        assert categorise(slow, TOPIC, grammar, reader) is None
    finally:
        reader.close()
    # no category grammar
    assert categorise(fill("position", "takes forever"), TOPIC, grammar) is None


# -- the engine holder --------------------------------------------------------------------------------------------


def test_a_category_grammar_never_reads_while_the_interview_grammar_is_held():
    interview = claimed(StubRuntime(walk=Walk(HOLD_STEP)))
    slow = batch_category("cat-slow", "slow", ["takes forever"], state="position")
    with engine_held(interview):  # pyright: ignore[reportArgumentType]
        with pytest.raises(RuntimeError, match="holds the engine for another grammar"):
            _ = build_categories([slow], interview.engine)  # pyright: ignore[reportArgumentType]
    turns = Reader(interview, SINCE)  # pyright: ignore[reportArgumentType]
    grammar = grammar_of(slow)
    # one engine for both grammars
    grammar.runtime.engine = interview.engine  # pyright: ignore[reportAttributeAccessIssue]
    try:
        _ = claimed(grammar.runtime)  # pyright: ignore[reportArgumentType]
        with pytest.raises(StaleGrammar):
            _ = turns.read("onboarding is too slow")
        reader = grammar.reader()
        assert reader.read("takes forever") == slow
        _ = claimed(interview)
        with pytest.raises(StaleGrammar):
            _ = reader.read("takes forever")
        with pytest.raises(StaleGrammar):
            _ = grammar.reader()
        reader.close()
    finally:
        turns.close()


# -- the store ----------------------------------------------------------------------------------------------------


def test_categories_are_additive_across_saves(tmp_path: Path):
    store = store_of(tmp_path)
    assert store.head() is None
    base = seed_categories(SEED)
    assert base.parent is None
    assert [(c.id, c.source, c.forms, c.since) for c in base.categories] == [
        ("c-slow", "seed", (), root(SEED).hash),
        ("c-cost", "seed", (), root(SEED).hash),
    ]
    store.save(base)
    slow = batch_category("cat-slow", "slow", ["takes forever", "is too slow"])
    child = grown(base, [slow])
    assert (child.parent, child.categories) == (base.hash, (*base.categories, slow))
    store.save(child)
    store.save(child)  # saving the head again does nothing
    assert (store.head(), store.load(base.hash)) == (child, base)

    # a child must keep every category of its parent and every phrasing of each
    dropped = CategorySet(
        set_hash(child.hash, base.categories), child.hash, base.categories
    )
    fewer = (*base.categories, replace(slow, forms=slow.forms[:1]))
    thinner = CategorySet(set_hash(child.hash, fewer), child.hash, fewer)
    relabelled = (*base.categories, replace(slow, label="quick"))
    renamed = CategorySet(set_hash(child.hash, relabelled), child.hash, relabelled)
    for bad in (dropped, thinner, renamed):
        with pytest.raises(ValueError, match="does not keep"):
            store.save(bad)
    # one more phrasing is kept
    more = (*base.categories, replace(slow, forms=(*slow.forms, "drags on")))
    store.save(CategorySet(set_hash(child.hash, more), child.hash, more))
    head = store.head()
    assert head is not None and head.categories[-1].forms[-1] == "drags on"

    # only a child of the head, whose hash is its content's, with each id once
    other = batch_category("cat-own", "ownerless", ["nobody owns it"])
    with pytest.raises(ValueError, match="not a child"):
        store.save(grown(base, [other]))
    with pytest.raises(ValueError, match="hash"):
        store.save(replace(grown(head, [other]), hash="0" * 64))
    with pytest.raises(ValueError, match="more than once"):
        store.save(grown(head, [slow]))
    assert store.head() == head
    names = sorted(p.name for p in (tmp_path / "interview" / "categories").iterdir())
    assert names == sorted([f"{s.hash}.json" for s in (base, child, head)] + ["HEAD"])
    with pytest.raises(KeyError):
        _ = store.load("f" * 64)


# -- the batch ----------------------------------------------------------------------------------------------------


def two_meanings(tmp_path: Path) -> InputLog:
    """Two sessions: the seed's form reads the first meaning ("nobody owns it"); the agent read the second ("shared
    control"), confirmed."""
    return a_log(tmp_path, said("s-1", "p-1", 1, MEANING), *STANDS_SESSION)


@pytest.mark.usefixtures("kernel", "stub_categories")
def test_batch_category_is_marked(tmp_path: Path):
    log = two_meanings(tmp_path)
    store = store_of(tmp_path)
    proposer = proposing(("ownerless", ["nobody owns it", "shared control"]))
    head = root(SEED)
    child, report = run_batch(
        log,
        head,
        SEED,
        FakeProposer(),
        NO_ENGINE,
        store,
        proposer,
    )
    assert proposer.calls == [
        CategoryCall(("nobody owns it", "shared control"), "meaning", TOPIC)
    ]
    assert (report.new_categories, report.category_errors) == (1, 0)
    saved = store.head()
    assert saved is not None and saved.parent is not None
    assert store.load(saved.parent) == seed_categories(SEED)
    assert [c.source for c in saved.categories] == ["seed", "seed", "batch"]
    made = saved.categories[-1]
    assert (made.label, made.state, made.topic, made.forms, made.since) == (
        "ownerless",
        "meaning",
        TOPIC,
        ("nobody owns it", "shared control"),
        child.hash,
    )
    assert made.id not in {c.id for c in SEED.categories}


def test_a_proposed_category_that_reads_fewer_than_two_of_its_texts_is_refused(
    tmp_path: Path, stub_categories: StubCategories
):
    log = two_meanings(tmp_path)
    interview = StubKernel()
    head = root(SEED)
    replays = replayed(interview, head, log)
    grammar = interview.build(SEED, head, None)
    store = store_of(tmp_path)
    one = ("ownerless", ["nobody owns it"])
    unread = ("shared", ["shared control is good", "nobody controls it"])
    added = add_categories(
        replays,
        grammar,
        SEED,
        store,
        proposing(one, unread),
        NO_ENGINE,
        head.hash,
    )
    assert added == Added(new=0, asked=1, errors=0, refused={READS_TOO_FEW: 2})
    assert store.head() is None  # nothing accepted, nothing written
    both = ("both", ["nobody owns it", "shared control"])
    added = add_categories(
        replays,
        grammar,
        SEED,
        store,
        proposing(one, both),
        NO_ENGINE,
        head.hash,
    )
    assert added == Added(new=1, asked=1, errors=0, refused={READS_TOO_FEW: 1})
    saved = store.head()
    assert saved is not None and saved.categories[-1].label == "both"
    # one build per proposal, each beside the categories kept so far
    assert len(stub_categories.builds) == 4


def test_only_uncategorised_fills_are_offered_and_a_proposal_is_checked(
    tmp_path: Path, stub_categories: StubCategories
):
    """A fill a stored category reads is not offered again; a proposal whose label its state holds (any case), that is
    no label with phrasings, or a phrasing of which the kernel refuses, is refused before anything reads with it."""
    runs = "decentralization means nobody runs it."
    log = a_log(
        tmp_path,
        said("s-1", "p-1", 1, MEANING),
        *STANDS_SESSION,
        *confirmed_agent("s-3", "p-3", runs, "meaning", TOPIC, "nobody runs it"),
    )
    interview = StubKernel()
    head = root(SEED)
    replays = replayed(interview, head, log)
    grammar = interview.build(SEED, head, None)
    store = store_of(tmp_path)
    base = seed_categories(SEED)
    stored = grown(base, [batch_category("cat-own", "Ownerless", ["nobody owns it"])])
    store.save(base)
    store.save(stored)
    stub_categories.refuses = frozenset({"refused phrase"})
    proposer = proposing(
        ("ownerless", ["shared control", "nobody runs it"]),
        ("", ["shared control"]),
        ("shared", []),
        ("shared", ["refused phrase", "shared control", "nobody runs it"]),
        ("shared", ["shared control", "nobody runs it."]),
    )
    added = add_categories(
        replays,
        grammar,
        SEED,
        store,
        proposer,
        NO_ENGINE,
        head.hash,
    )
    # "nobody owns it" (the seed's form read it) is in the stored category
    assert proposer.calls == [
        CategoryCall(("shared control", "nobody runs it"), "meaning", TOPIC)
    ]
    assert added == Added(
        new=1,
        asked=1,
        errors=0,
        refused={LABEL_KNOWN: 1, MALFORMED: 2, REFUSED_BY_KERNEL: 1},
    )
    saved = store.head()
    assert saved is not None and saved.parent == stored.hash
    # a phrasing's final mark is dropped, as a text's is before it is read (K3)
    assert saved.categories[-1].forms == ("shared control", "nobody runs it")


@pytest.mark.usefixtures("kernel", "stub_categories")
def test_a_category_proposer_that_raises_is_counted_and_the_batch_continues(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    """Two groups: the proposer raises on the meanings and makes a category of the positions. The identical words of
    two fills are two texts."""
    log = a_log(
        tmp_path,
        said("s-1", "p-1", 1, MEANING),
        said("s-1", "p-1", 2, FEE_TURN),
        said("s-2", "p-2", 1, MEANING),
        said("s-2", "p-2", 2, SLOW_TURN),
    )

    def answer(call: CategoryCall) -> list[tuple[str, list[str]]]:
        if call.state == "meaning":
            raise ValueError("nobody owns it")  # its message holds a person's words
        return [("too much", ["high", "slow"])]

    proposer = FakeCategoryProposer(answer)
    store = store_of(tmp_path)
    caplog.set_level(logging.INFO)
    child, report = run_batch(
        log,
        root(SEED_GENERIC),
        SEED_GENERIC,
        FakeProposer(),
        NO_ENGINE,
        store,
        proposer,
    )
    assert [(call.state, call.texts) for call in proposer.calls] == [
        ("meaning", ("nobody owns it", "nobody owns it")),
        ("position", ("high", "slow")),
    ]
    assert (report.category_errors, report.new_categories) == (1, 1)
    assert child == root(SEED_GENERIC)
    saved = store.head()
    assert saved is not None and saved.categories[-1].label == "too much"
    assert "ValueError" in caplog.text
    for words in ("nobody owns it", "too much", "high"):
        assert words not in caplog.text


@pytest.mark.usefixtures("kernel")
def test_an_engine_fault_while_categorising_ends_the_batch_with_both_heads_unchanged(
    tmp_path: Path, stub_categories: StubCategories
):
    stub_categories.error = RuntimeEngineError("the engine went away")
    store = store_of(tmp_path)
    store.save(seed_categories(SEED))
    proposer = proposing(("ownerless", ["nobody owns it", "shared control"]))
    with pytest.raises(BatchError, match="RuntimeEngineError"):
        _ = run_batch(
            two_meanings(tmp_path),
            root(SEED),
            SEED,
            FakeProposer(),
            NO_ENGINE,
            store,
            proposer,
        )
    assert store.head() == seed_categories(SEED)


# -- on the engine ------------------------------------------------------------------------------------------------


@pytest.mark.needs_fcg
def test_the_category_grammar_reads_fill_texts_on_the_engine(interview_engine: Any):
    """The probe that decided the path (``category_grammar``'s module docstring): slotless roots over fill texts teach
    and read in a runtime of their own, two phrasings of one category both read, and an unrelated text is unread."""
    given = [
        batch_category(
            "cat-slow",
            "slow",
            ["takes forever", "is too slow", "slow"],
            state="position",
        ),
        batch_category("cat-own", "ownerless", ["nobody owns it"]),
        batch_category("cat-small", "small", ["the team is small"], state="reason"),
        batch_category("cat-ages", "ages", ["{X} takes ages"], state="position"),
    ]
    grammar = build_categories(given, interview_engine)
    # a one-slot root: with categorise(label) alone the body never names the slot's referent
    assert grammar.refused == {"cat-ages": REFUSED_BY_KERNEL}
    expected = {
        "takes forever": "cat-slow",
        "is too slow": "cat-slow",
        "the release is fine": None,
        "took forever": "cat-slow",
        "taking forever": "cat-slow",
        "are too slow": "cat-slow",
        "Takes Forever": "cat-slow",
        "takes forever.": "cat-slow",
        "slow": "cat-slow",
        "slower": None,
        "far too slow": None,
        "takes forever and a day": None,
        "nobody owns it": "cat-own",
        "nobody owned it": "cat-own",
        "nobody owns them": None,
        "the team is small": "cat-small",
        "team is small": None,
        "the teams are small": None,
        "the release takes ages": None,
        "yes": None,
    }
    reader = grammar.reader()
    try:
        found = {text: getattr(reader.read(text), "id", None) for text in expected}
    finally:
        reader.close()
    assert found == expected
    # K3: the kernel leaves a slotless root unread before a final mark; the reader strips the mark
    import asyncio

    turn = Turn("takes forever.", "person", None, ("person",), "categories", None)
    with engine_held(grammar.runtime):
        plan = asyncio.run(grammar.runtime.plan(turn, window=0))
    assert plan.status == "unread"


def entries_of(replays: dict[str, Replayed]) -> list[tuple[Any, ...]]:
    return [
        (sid, identity(f), f.status, f.source, f.receipt)
        for sid, found in replays.items()
        for f in found.entries()
    ]


def replays_under(seed_grammar: Any, log: InputLog) -> dict[str, Replayed]:
    reader = seed_grammar.reader()
    try:
        read = cached(reader.read)
        return {sid: replay(events, read) for sid, events in sessions(log).items()}
    finally:
        reader.close()


@pytest.mark.needs_fcg
def test_adding_a_category_changes_no_turn_reading(
    interview_engine: Any, tmp_path: Path
):
    """The same log replayed under the interview grammar before and after a category grammar was built on the engine
    and a category added: the same fills and receipts, and nothing logged."""
    log = a_log(
        tmp_path, said("s-1", "p-1", 1, MEANING), said("s-2", "p-2", 1, OWNED_TURN)
    )
    events = log.events()
    head = root(SEED)
    grammar = build_version(SEED, head, interview_engine)
    before = replays_under(grammar, log)
    store = store_of(tmp_path)
    proposer = proposing(("ownerless", ["nobody owns it", "nobody controls it"]))
    added = add_categories(
        before, grammar, SEED, store, proposer, interview_engine, head.hash
    )
    assert added.new == 1
    with pytest.raises(StaleGrammar):
        _ = grammar.reader()
    after = replays_under(build_version(SEED, head, interview_engine), log)
    assert entries_of(after) == entries_of(before)
    assert [f[1][3] for f in entries_of(before)] == [
        "nobody owns it",
        "nobody controls it",
    ]
    assert log.events() == events


@pytest.mark.needs_fcg
def test_two_phrasings_from_two_sessions_end_in_one_batch_category(
    interview_engine: Any, tmp_path: Path
):
    log = a_log(
        tmp_path, said("s-1", "p-1", 1, MEANING), said("s-2", "p-2", 1, OWNED_TURN)
    )
    store = store_of(tmp_path)
    proposer = proposing(("ownerless", ["nobody owns it", "nobody controls it"]))
    child, report = run_batch(
        log, root(SEED), SEED, FakeProposer(), interview_engine, store, proposer
    )
    assert (report.new_categories, report.category_errors) == (1, 0)
    assert proposer.calls == [
        CategoryCall(("nobody owns it", "nobody controls it"), "meaning", TOPIC)
    ]
    saved = store.head()
    assert saved is not None
    [made] = [c for c in saved.categories if c.source == "batch"]
    assert (made.since, made.state, made.topic) == (child.hash, "meaning", TOPIC)
    grammar = build_version(SEED, child, interview_engine)
    fills = [
        (found.state.topic, f)
        for found in replays_under(grammar, log).values()
        for f in found.entries()
    ]
    reader = build_categories([made], interview_engine).reader()
    try:
        assert [categorise(f, topic, grammar, reader) for topic, f in fills] == [
            made.id,
            made.id,
        ]
    finally:
        reader.close()
