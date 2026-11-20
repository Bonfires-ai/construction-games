"""Categories over fills: a fill's category from the construction in its receipt, else from a category grammar that
reads its text; the append-only category store; and the batch adding categories a proposer makes from uncategorised
fills.

Engine-free tests read through a stub category kernel (``StubCategories``, patched in for ``build_categories``): each
category's phrasings read the texts of their kernel skeleton (``seed.model.skeleton``), and a second phrasing of one
skeleton is refused as the kernel refuses it, on the interview tests' stub runtime. The batch tests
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
from memory_kernel.runtime.teach import TeachRequest, confirm, teach

from construction_games.analysis import categories
from construction_games.analysis.categories import (
    _candidate,  # pyright: ignore[reportPrivateUsage]
    COMPETES,
    COPIES_TEXT,
    LABEL_IS_TEXT,
    LABEL_KNOWN,
    LABEL_QUOTES,
    MALFORMED,
    PHRASING_MALFORMED,
    PHRASING_REPEATS,
    READS_TOO_FEW,
    Added,
    Categories,
    Category,
    CategorySet,
    add_categories,
    categorise,
    grown,
    seed_categories,
    seed_phrasings,
    set_hash,
)
from construction_games.analysis.category_grammar import (
    REFUSED_BY_KERNEL,
    CategoryGrammar,
    CategoryReader,
    Kept,
    build_categories,
    teachable,
)
from construction_games.analysis.table import Session, build_table
from construction_games.growth.batch import BatchError, run_batch
from construction_games.growth.replay import Replayed, cached, replay, sessions
from construction_games.growth.versions import Versions, build_version, root
from construction_games.interview.kernel_shims import StaleGrammar, engine_held
from construction_games.interview.log import Event, InputLog
from construction_games.interview.reader import EngineUnavailable, Reader
from construction_games.interview.state import Fill, Read, Receipt, identity
from construction_games.seed.model import Seed, skeleton
from tests.analysis.test_table import E, entry, state
from tests.growth.test_batch import (
    FEE_TURN,
    MEANING,
    SEED,
    SEED_GENERIC,
    SLOW,
    SLOW_TURN,
    SPEC,
    STANDS,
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
from tests.interview.conftest import CATALOGUE as INTERVIEW_CATALOGUE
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
    """The stub's category kernel: each planned text is read by the walk of its kernel skeleton
    (``seed.model.skeleton``: verbs as lemmas, case and spacing ignored), as a slotless root reads it; any other is
    unread. Like the kernel it reads a text again without its final "." and "!", but by character: it does not model a
    dot the tagger keeps in its word ("etc."), which the kernel never drops (an engine test pins that)."""

    def __init__(self, walks: dict[tuple[str, ...], Walk]) -> None:
        super().__init__()
        self.walks: dict[tuple[str, ...], Walk] = walks
        self.by_plan: dict[str, Walk] = {}

    @override
    def plan(self, turn: Turn) -> TurnPlan:
        # as kernel 2.0.2 does, a text no root reads as written is read again without its final run of "." and "!"
        walk = self.walks.get(skeleton(turn.text)) or self.walks.get(
            skeleton(turn.text.rstrip(".! "))
        )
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
    """``build_categories`` on the stub runtime: each category's phrasings, in order, read the texts of their kernel
    skeleton, through a ``categorise`` step whose label is the category's id. As the kernel does, a phrasing whose
    skeleton is taught already (by an earlier phrasing of the build, its own category's included) is refused, and with
    it its category, whose earlier phrasings stay taught but read as no category. ``refuses``: phrasings the kernel
    refuses besides; ``error``: what a build raises (every build, or only the ``fail_at``-th when given)."""

    refuses: frozenset[str] = frozenset()
    error: Exception | None = None
    fail_at: int | None = None
    builds: list[tuple[str, ...]] = field(default_factory=list)

    def build(self, given: Sequence[Category], _engine: object) -> CategoryGrammar:
        self.builds.append(tuple(c.id for c in given))
        if self.error is not None and self.fail_at in (None, len(self.builds)):
            raise self.error
        walks: dict[tuple[str, ...], Walk] = {}
        cited: dict[str, str] = {}
        refused: dict[str, str] = {}
        for n, made in enumerate(given):
            specs: list[str] = []
            for k, form in enumerate(made.forms):
                shape = skeleton(form)
                if form in self.refuses or shape in walks:
                    refused[made.id] = REFUSED_BY_KERNEL
                    break
                spec = f"phrase{n}x{k}.t{n}x{k}.0"
                step = ("categorise", {"label": made.id})
                walks[shape] = Walk(step, applied=(spec,))
                specs.append(spec)
            if made.id not in refused:
                cited.update(dict.fromkeys(specs, made.id))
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


def counts(added: Added) -> tuple[int, int, int, dict[str, int]]:
    """``added`` but its category set: new, asked, errors, refused."""
    return (added.new, added.asked, added.errors, added.refused)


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
    """ "takes forever" and "is too slow" land in one category; a final mark does not stop a reading (the kernel reads
    a text without it, K3)."""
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


def test_a_text_is_planned_as_written():
    """The category reader hands the kernel a text as written, its final marks included (kernel 2.0.2 reads it without
    them, K3). A blank text, one of "." and "!" alone, and one holding a kernel mark are never planned."""
    grammar = grammar_of(
        batch_category("cat-slow", "slow", ["takes forever"], state="position")
    )
    reader = grammar.reader()
    try:
        assert getattr(reader.read("takes forever!."), "id", None) == "cat-slow"
        for text in ("", "  ", "...", "! .", "takes ⟦ forever"):
            assert reader.read(text) is None, text
    finally:
        reader.close()
    assert isinstance(grammar.runtime, StubRuntime)
    assert [turn.text for turn, _ in grammar.runtime.calls] == ["takes forever!."]


def test_a_phrasing_keeps_what_the_kernel_keeps_of_its_final_marks():
    """A proposed phrasing drops exactly the final marks the kernel drops when it reads the text (its tokens, kernel
    2.0.2): so the root taught from a phrasing reads the text it was copied from. An ordinary final "." or "!" is
    dropped as before, and the id is the unmarked phrasing's (``test_only_uncategorised_fills_…`` pins "nobody runs
    it."). Ids change only where the kernel's rule and the old character strip of "." and "!" differ: a dot the tagger
    keeps in its word stays ("etc.", "a.m."), other final punctuation goes (",", ";", "—", ":("), and a final run that
    holds a question mark stays whole ("?.", "?!")."""

    def made(text: str) -> Category:
        found = _candidate(("label", [text]), TOPIC, "reason", SINCE)
        assert found is not None, text
        return found

    assert made("nobody runs it.").forms == ("nobody runs it",)
    assert made("nobody runs it.").id == made("nobody runs it").id
    assert made("takes forever!!").forms == ("takes forever",)
    assert made("who owns it?").forms == ("who owns it?",)
    for text in ("of meetings, emails, etc.", "it starts at 9 a.m."):
        assert made(text).forms == (text,), text
    for text in (
        "nobody runs it,",
        "nobody runs it;",
        "nobody runs it —",
        "nobody runs it :(",
    ):
        assert made(text).forms == ("nobody runs it",), text
    for text in ("who owns it?.", "who owns it?!"):
        assert made(text).forms == (text,), text
    # a phrasing of marks alone is no phrasing
    assert _candidate(("label", ["..."]), TOPIC, "reason", SINCE) is None


def test_a_reading_the_category_grammar_cannot_vouch_for_is_no_category():
    slow = batch_category("cat-slow", "slow", ["takes forever"], state="position")
    spec = "phrase0x0.t0x0.0"
    mine = ("categorise", {"label": "cat-slow"})
    cases = {
        "the control": Walk(mine, applied=(spec,)),
        "another category's label": Walk(
            ("categorise", {"label": "cat-other"}), applied=(spec,)
        ),
        "another tool": Walk(
            ("hold", {"about": "onboarding", "text": "slow"}), applied=(spec,)
        ),
        "a plan that does not end answered": Walk(mine, applied=(spec,), last="repair"),
        "an incomplete reading": Walk(mine, applied=(spec,), complete=False),
        "a root that is no category's": Walk(mine, applied=("other.t1.0",)),
    }
    found: dict[str, Category | None] = {}
    for name, walk in cases.items():
        runtime = claimed(StubRuntime(walk=walk))
        reader = CategoryReader(runtime, {spec: "cat-slow"}, {"cat-slow": slow})  # pyright: ignore[reportArgumentType]
        try:
            found[name] = reader.read("takes forever")
        finally:
            reader.close()
    assert found == {name: slow if name == "the control" else None for name in cases}


def test_a_category_read_raises_engine_unavailable_when_the_engine_fails():
    def diagnosed(turn: Turn) -> TurnPlan:
        return unread_plan("stub", turn, ["runtime engine: the engine went away"])

    for runtime in (
        StubRuntime(error=RuntimeEngineError("the engine went away")),
        StubRuntime(answer=diagnosed),
    ):
        reader = CategoryReader(claimed(runtime), {}, {})  # pyright: ignore[reportArgumentType]
        try:
            with pytest.raises(EngineUnavailable) as raised:
                _ = reader.read("takes forever")
        finally:
            reader.close()
        assert raised.value.__cause__ is None and raised.value.__context__ is None
        assert "takes forever" not in str(raised.value)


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


def test_a_receipt_category_of_another_topic_leaves_the_fill_to_its_own_topic(
    tmp_path: Path, stub_categories: StubCategories
):
    """A seed form has no topic: its step's category (here of ``TOPIC``) is cited wherever it reads. In a session on
    another topic its fill falls through to that topic's category grammar, then to none, and is offered for its own
    topic; in a ``TOPIC`` session the receipt's category is the fill's."""
    grammar = grammar_with({}, cited={"slow.t1.0": (SLOW_VIEW,)})
    slow = fill("position", "too slow", receipt("slow.t1.0"))
    assert categorise(slow, TOPIC, grammar) == "c-slow"
    assert categorise(slow, "ethereum", grammar) is None
    reader = grammar_of(
        batch_category("cat-eth", "sluggish", ["too slow"], "position", "ethereum")
    ).reader()
    try:
        assert categorise(slow, "ethereum", grammar, reader) == "cat-eth"
    finally:
        reader.close()

    def on(topic: str, sid: str, person: str) -> list[Event]:
        """A session on ``topic`` whose turns the seed's forms read: a meaning, then "too slow" (``SLOW``, c-slow)."""
        return [
            Event("said", sid, person, topic, 1, text=MEANING),
            Event("said", sid, person, topic, 2, text=SLOW_TURN),
        ]

    log = a_log(
        tmp_path,
        *on(TOPIC, "s-1", "p-1"),
        *on("ethereum", "s-2", "p-2"),
        *on("ethereum", "s-3", "p-3"),
    )
    interview = StubKernel()
    head = root(SEED)
    built = interview.build(SEED, head, None)
    built = replace(built, cited={SPEC[SLOW.text]: (SLOW_VIEW,)})
    proposer = proposing(("sluggish", ["too slow"]))
    added = add_categories(
        replayed(interview, head, log),
        built,
        seed_categories(SEED),
        proposer,
        NO_ENGINE,
        head.hash,
    )
    by_group = [(call.topic, call.state, call.texts) for call in proposer.calls]
    assert ("ethereum", "position", ("too slow", "too slow")) in by_group
    assert all(
        topic == "ethereum" for topic, state, _ in by_group if state == "position"
    )
    assert added.new == 1
    [made] = [c for c in added.categories.categories if c.source == "batch"]
    assert (made.topic, made.state) == ("ethereum", "position")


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
        # a category read while a read of the interview grammar holds the engine: the holder refuses it
        with engine_held(interview):  # pyright: ignore[reportArgumentType]
            with pytest.raises(
                RuntimeError, match="holds the engine for another grammar"
            ):
                _ = reader.read("takes forever")
        with pytest.raises(StaleGrammar):
            _ = reader.read("takes forever")
        with pytest.raises(StaleGrammar):
            _ = grammar.reader()
        reader.close()
    finally:
        turns.close()


# -- the seed's phrasings -------------------------------------------------------------------------------------------


def test_seed_phrasings_take_the_guards_a_proposed_phrasing_takes():
    """Each seed category's ``says``, in seed order, through ``_candidate``'s guards and ``COMPETES`` within its topic
    and state: the kernel's final marks dropped, and a phrasing a guard refuses skipped and counted, never forced (the
    category keeps the rest). Another state's categories are another grammar, so they never compete."""
    slow = replace(
        category("c-slow", "position"),
        says=(
            "It takes forever.",
            "it took forever",
            "x" * 121,
            "...",
            "it is too slow",
        ),
    )
    cost = replace(
        category("c-cost", "position"),
        says=("it takes forever", "it costs too much!"),
    )
    why = replace(category("c-why", "reason"), says=("it takes forever",))
    kept = seed_phrasings(Seed((slow, cost, why), (), ()))
    assert kept == Kept(
        {
            "c-slow": ("It takes forever", "it is too slow"),
            "c-cost": ("it costs too much",),
            "c-why": ("it takes forever",),
        },
        {PHRASING_MALFORMED: 2, PHRASING_REPEATS: 1, COMPETES: 1},
    )
    # what the guards keep, they keep again
    again = Seed(
        tuple(replace(c, says=kept.phrasings[c.id]) for c in (slow, cost, why)), (), ()
    )
    assert seed_phrasings(again) == Kept(kept.phrasings, {})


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
    said = replace(
        SEED,
        categories=(
            replace(SEED.categories[0], says=("it takes forever", "it is too slow")),
            SEED.categories[1],
        ),
    )
    # a seed category's phrasings are its says, as the seed file holds them
    assert [(c.id, c.source, c.forms) for c in seed_categories(said).categories] == [
        ("c-slow", "seed", ("it takes forever", "it is too slow")),
        ("c-cost", "seed", ()),
    ]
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


def nothing_reads(text: str, _asked: tuple[str, str] | None) -> list[Read]:
    """A reader that reads nothing: no engine, no construction."""
    return [Read(sentence=text, effects=(), reply=None, unread=True)]


def agent_meaning(sid: str, words: str) -> Replayed:
    """A session whose one turn the agent read, ``words`` as the topic's meaning (proposed); nothing else reads."""
    turn = f"well, {words}"
    events = [
        Event("said", sid, f"p-{sid}", TOPIC, 1, text=turn),
        Event(
            "agent_fill",
            sid,
            f"p-{sid}",
            TOPIC,
            2,
            state="meaning",
            about=TOPIC,
            span=(len("well, "), len(turn)),
            model="m-test",
        ),
    ]
    return replay(events, nothing_reads)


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
    child, report, grown_set = run_batch(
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
    assert store.head() is None  # the batch saves nothing: saving is the caller's
    assert grown_set.parent == seed_categories(SEED).hash
    assert [c.source for c in grown_set.categories] == ["seed", "seed", "batch"]
    made = grown_set.categories[-1]
    assert (made.label, made.state, made.topic, made.forms, made.since) == (
        "ownerless",
        "meaning",
        TOPIC,
        ("nobody owns it", "shared control"),
        child.hash,
    )
    assert made.id not in {c.id for c in SEED.categories}


def test_a_proposed_category_that_reads_none_of_its_texts_is_refused(
    tmp_path: Path, stub_categories: StubCategories
):
    """A category may read a single text (``MIN_TEXTS`` is 1); one that reads none of its texts is refused."""
    log = two_meanings(tmp_path)
    interview = StubKernel()
    head = root(SEED)
    replays = replayed(interview, head, log)
    grammar = interview.build(SEED, head, None)
    base = seed_categories(SEED)
    unread = ("shared", ["shared control is good", "nobody controls it"])
    added = add_categories(
        replays, grammar, base, proposing(unread), NO_ENGINE, head.hash
    )
    assert counts(added) == (0, 1, 0, {READS_TOO_FEW: 1})
    assert added.categories is base  # nothing accepted: the set it grew from
    one = ("ownerless", ["nobody owns it"])
    added = add_categories(
        replays, grammar, base, proposing(one, unread), NO_ENGINE, head.hash
    )
    assert counts(added) == (1, 1, 0, {READS_TOO_FEW: 1})
    assert added.categories.parent == base.hash
    assert added.categories.categories[-1].label == "ownerless"
    # one build per proposal, each beside the categories kept so far
    assert len(stub_categories.builds) == 3


def test_a_single_uncategorised_reading_is_offered_to_the_proposer_alone():
    """ "None of these" leaves a reading to the category proposer, which may make a category for a single text."""
    proposer = proposing()
    added = add_categories(
        {"s-1": agent_meaning("s-1", "nobody runs it")},
        grammar_with({}),
        seed_categories(SEED),
        proposer,
        NO_ENGINE,
        SINCE,
    )
    assert proposer.calls == [CategoryCall(("nobody runs it",), "meaning", TOPIC)]
    assert counts(added) == (0, 1, 0, {})


def test_a_reading_coded_to_a_category_is_not_offered_again():
    """``categorise``'s last step is the reading's code: a reading the picker coded to a category is that category's
    from then on, so the proposer is not offered it; one coded "none of these" (no category) is. The code is asked for
    a reading no category reads, before the proposer, with its session, its topic and its group's categories (what a
    pick chooses among)."""
    replays = {
        sid: agent_meaning(sid, words)
        for sid, words in (("s-1", "nobody runs it"), ("s-2", "it has no boss"))
    }
    seen: list[tuple[str, str, str, list[str]]] = []

    def coded(sid: str, fill: Fill, topic: str, held: Sequence[Category]) -> str | None:
        seen.append((sid, fill.text, topic, [c.id for c in held]))
        return "c-slow" if sid == "s-1" else None

    proposer = proposing()
    _ = add_categories(
        replays,
        grammar_with({}),
        seed_categories(SEED),
        proposer,
        NO_ENGINE,
        SINCE,
        coded,
    )
    assert proposer.calls == [CategoryCall(("it has no boss",), "meaning", TOPIC)]
    assert seen == [
        ("s-1", "nobody runs it", TOPIC, []),  # SEED's categories are positions
        ("s-2", "it has no boss", TOPIC, []),
    ]
    fill = replays["s-1"].state.fills[("meaning", TOPIC)][0]
    assert categorise(fill, TOPIC, grammar_with({}), None, "c-slow") == "c-slow"
    assert categorise(fill, TOPIC, grammar_with({}), None) is None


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
    stored = grown(
        seed_categories(SEED),
        [batch_category("cat-own", "Ownerless", ["nobody owns it"])],
    )
    stub_categories.refuses = frozenset({"refused phrase"})
    proposer = proposing(
        ("ownerless", ["shared control", "nobody runs it"]),
        ("", ["shared control"]),
        ("shared", []),
        ("shared", ["refused phrase", "shared control", "nobody runs it"]),
        # a variant of the stored category's phrasing: it would compete
        ("shared", ["shared control", "nobody owned it"]),
        ("shared", ["shared control", "nobody runs it."]),
    )
    added = add_categories(replays, grammar, stored, proposer, NO_ENGINE, head.hash)
    # "nobody owns it" (the seed's form read it) is in the stored category
    assert proposer.calls == [
        CategoryCall(("shared control", "nobody runs it"), "meaning", TOPIC)
    ]
    assert counts(added) == (
        1,
        1,
        0,
        {LABEL_KNOWN: 1, MALFORMED: 2, REFUSED_BY_KERNEL: 1, COMPETES: 1},
    )
    assert added.categories.parent == stored.hash
    # a phrasing's final mark is dropped, as a text's is before it is read (K3)
    assert added.categories.categories[-1].forms == ("shared control", "nobody runs it")


def test_a_label_that_copies_four_words_of_its_texts_is_refused(
    stub_categories: StubCategories, caplog: pytest.LogCaptureFixture
):
    """A batch category's label is shown to the group agent, so it must not quote a person: a label sharing a run of
    four or more consecutive words with a text it was proposed from is refused, counted under a fixed reason and never
    logged. Words are compared as lower-cased runs of letters and digits, so case, a full stop, a comma or a hyphen
    inside the run, and the text's own commas, change nothing; and they are compared whole, so "his" is not "this".
    Both sides are NFKC-normalised and case-folded first, so a fullwidth label or one whose accents are combining
    marks is still caught. Three shared words are not refused."""
    texts = [
        "honestly it takes forever to ship anything, fees, delays and outages, a naïve plan",
        "this is too slow, it takes forever to ship",
    ]
    replays = {f"s-{n}": agent_meaning(f"s-{n}", text) for n, text in enumerate(texts)}
    proposer = proposing(
        ("Takes Forever To Ship", list(texts)),
        ("Takes forever to ship.", list(texts)),
        ("Takes forever, to ship", list(texts)),
        ("takes-forever-to-ship", list(texts)),
        ("fees delays and outages", list(texts)),
        ("Ｔａｋｅｓ ｆｏｒｅｖｅｒ ｔｏ ｓｈｉｐ", list(texts)),  # fullwidth
        ("outages, a naïve plan", list(texts)),  # "naïve" as i + a combining diaeresis
        ("his is too slow", list(texts)),
        ("forever to ship", ["forever to ship"]),
    )
    caplog.set_level(logging.DEBUG)
    added = add_categories(
        replays, grammar_with({}), seed_categories(SEED), proposer, NO_ENGINE, SINCE
    )
    # the three-word label is not a copy: it is refused only for reading neither text
    assert added.refused == {COPIES_TEXT: 7, READS_TOO_FEW: 1}
    assert added.new == 1
    assert added.categories.categories[-1].label == "his is too slow"
    assert "orever" not in caplog.text and "outages" not in caplog.text
    assert (
        len(stub_categories.builds) == 2
    )  # the copying labels were refused before any build


def test_a_label_that_is_a_whole_fill_is_refused(
    stub_categories: StubCategories, caplog: pytest.LogCaptureFixture
):
    """A label shorter than the four-word run can still be a person's whole words: a label equal to a fill's text,
    case and spacing aside, is refused under a fixed reason and never logged. Part of a fill is not refused here (the
    run rule covers four words or more)."""
    texts = ["zq lantern fund", "the zq lantern fund grows"]
    replays = {f"s-{n}": agent_meaning(f"s-{n}", text) for n, text in enumerate(texts)}
    proposer = proposing(
        ("ZQ  Lantern Fund", list(texts)),
        ("zq lantern fund grows", list(texts)),
        ("lantern fund", list(texts)),
    )
    caplog.set_level(logging.DEBUG)
    added = add_categories(
        replays, grammar_with({}), seed_categories(SEED), proposer, NO_ENGINE, SINCE
    )
    assert added.refused == {LABEL_IS_TEXT: 1, COPIES_TEXT: 1}
    assert [c.label for c in added.categories.categories[-added.new :]] == [
        "lantern fund"
    ]
    assert "lantern" not in caplog.text
    assert len(stub_categories.builds) == 1  # refused before any build


def test_a_label_is_a_whole_fill_whatever_its_marks_and_hyphens(
    stub_categories: StubCategories,
):
    """The whole-fill refusal compares words as the copy rule does (``analysis.words``): a fill that ends in a full
    stop, or holds a hyphen or a comma, is the same words as the label without them."""
    del stub_categories
    texts = ["Zq lantern fund.", "zq-lantern fund grows here now"]
    replays = {f"s-{n}": agent_meaning(f"s-{n}", text) for n, text in enumerate(texts)}
    proposer = proposing(
        ("zq lantern fund", list(texts)),
        ("ZQ-Lantern, Fund", list(texts)),
        ("lantern fund", list(texts)),
    )
    added = add_categories(
        replays, grammar_with({}), seed_categories(SEED), proposer, NO_ENGINE, SINCE
    )
    assert added.refused == {LABEL_IS_TEXT: 2}
    assert [c.label for c in added.categories.categories[-added.new :]] == [
        "lantern fund"
    ]


QUOTED_LABELS = [
    'the "zq" view',
    "the 'zq' view",
    "the “zq” view",
    "the ‘zq’ view",
    "the zqs' view",  # an apostrophe at a word's edge
    "’zq view",
    "the «zq» view",
    "the ‹zq› view",
    "the „zq“ view",
    "the ‚zq‘ view",
    "the 「zq」 view",
    "the 『zq』 view",
    "the ＂zq＂ view",
    "the ＇zq＇ view",
    "the ❝zq❞ view",
    "the 〝zq〞 view",
]


def test_a_label_holding_a_quotation_mark_is_refused(stub_categories: StubCategories):
    """A label is written bare into the agent's sentences, where a quotation mark reads as a quotation: a batch label
    holding any quotation mark (straight or curly, single or double, guillemets, low marks, corner brackets, fullwidth
    and ornament forms, an apostrophe at a word's edge) is refused under a fixed reason. An apostrophe between two
    letters (a contraction or possessive) is no quotation mark: that label is accepted."""
    del stub_categories
    texts = ["zq beacon now", "the zq beacon grows"]
    replays = {f"s-{n}": agent_meaning(f"s-{n}", text) for n, text in enumerate(texts)}
    proposer = proposing(
        *((label, list(texts)) for label in QUOTED_LABELS),
        ("the zq’s beacon", list(texts)),
    )
    added = add_categories(
        replays, grammar_with({}), seed_categories(SEED), proposer, NO_ENGINE, SINCE
    )
    assert added.refused == {LABEL_QUOTES: len(QUOTED_LABELS)}
    assert [c.label for c in added.categories.categories[-added.new :]] == [
        "the zq’s beacon"
    ]


@pytest.mark.parametrize(
    ("text", "holds"),
    [
        ("people's view", False),
        ("people’s view", False),
        ("it's fine and it’s fair", False),
        ("don't", False),
        ("peoples' view", True),  # at a word's end
        ("'tis", True),  # at a word's start
        ("the ’90s view", True),  # before a digit, not between letters
        ("a ' b", True),
        ("'", True),
        ("the ‘zq’ view", True),
        ('the "zq" view', True),
        ("the «zq» view", True),
        ("the 「zq」 view", True),
        ("the `zq` view", True),  # the backtick
        ("the ´zq´ view", True),  # the acute accent used as a quote
        ("the ′zq′ view", True),  # the primes
        ("the ″zq″ view", True),
        ("the ‵zq‵ view", True),
        ("the ʹzqʹ view", True),
        ("the ʼzqʼ view", True),  # U+02BC at a word's edge
        ("peopleʼs view", False),  # U+02BC between two letters, like an apostrophe
        ("the ʼ90s view", True),
        ("no marks here", False),
    ],
)
def test_an_apostrophe_between_two_letters_is_no_quotation_mark(text: str, holds: bool):
    assert categories.quotation_mark_in(text) is holds


def test_every_fill_the_table_counts_is_offered_to_the_proposer(
    stub_categories: StubCategories,
):
    """The proposer is offered the entries that stand, as the table takes them (one definition, ``statements.standing``):
    under one key, two reasons of two turns and two reasons from two sentences of one answer are four texts, all of
    which the table tallies as uncategorised. An agent reading nothing confirmed stands and counts like them: a fifth
    text, and a fifth uncategorised entry."""
    graph = state(
        E,
        entry("position", "it is fair"),
        entry("reason", "a first reason nothing reads", turn=-10),
        entry("reason", "a second reason nothing reads", turn=-9),
        entry("reason", "one answer, first", turn=-8, span=(0, 18)),
        entry("reason", "one answer, second", turn=-8, span=(19, 40)),
        entry("reason", "the agent's own reading", turn=-7, agent=True),
    )
    proposer = FakeCategoryProposer()
    _ = add_categories(
        {"s-1": Replayed((), graph, ())},
        grammar_with({}),
        seed_categories(SEED),
        proposer,
        NO_ENGINE,
        SINCE,
    )
    reasons = (
        "a first reason nothing reads",
        "a second reason nothing reads",
        "one answer, first",
        "one answer, second",
        "the agent's own reading",
    )
    # the position alone is a group too: a single text is offered (``MIN_TEXTS`` is 1)
    assert proposer.calls == [
        CategoryCall(("it is fair",), "position", E),
        CategoryCall(reasons, "reason", E),
    ]
    table = build_table(
        {"s-1": Session("p1", graph, events=())}, lambda fill, topic: None
    )
    assert table.uncategorised[(E, "reason")] == {"p1": 5}
    assert stub_categories.builds == []


def test_variants_of_one_phrasing_make_one_category(stub_categories: StubCategories):
    """Phrasings copied from people's words: those one kernel skeleton holds ("takes forever", "took forever", "Takes
    forever"; "is too slow", "was too slow") are taught once, as the first of them, and the category reads them all.
    (On ``en_core_web_sm`` a capitalised "Took" at the start is tagged with the lemma "took": "Took forever" is a
    skeleton of its own, the tagger's limit, as in K9.)"""
    texts = ["takes forever", "was too slow", "took forever."]
    replays = {f"s-{n}": agent_meaning(f"s-{n}", text) for n, text in enumerate(texts)}
    variants = [
        "takes forever",
        "took forever",
        "Takes forever",
        "is too slow",
        "was too slow",
    ]
    added = add_categories(
        replays,
        grammar_with({}),
        seed_categories(SEED),
        proposing(("slow", variants)),
        NO_ENGINE,
        SINCE,
    )
    assert counts(added) == (1, 1, 0, {})
    made = added.categories.categories[-1]
    assert made.forms == ("takes forever", "is too slow")
    reader = StubCategories().build([made], None).reader()
    try:
        assert [getattr(reader.read(t), "id", None) for t in texts] == [made.id] * 3
    finally:
        reader.close()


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
    child, report, grown_set = run_batch(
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
    assert grown_set.categories[-1].label == "too much"
    assert "ValueError" in caplog.text
    for words in ("nobody owns it", "too much", "high"):
        assert words not in caplog.text


@pytest.mark.usefixtures("kernel")
@pytest.mark.parametrize("fail_at", [1, 2])
def test_an_engine_fault_while_categorising_ends_the_batch_with_both_heads_unchanged(
    tmp_path: Path, stub_categories: StubCategories, fail_at: int
):
    """The first build of the first group; or the second group's, after the first group's category was accepted."""
    stub_categories.error = RuntimeEngineError("the engine went away")
    stub_categories.fail_at = fail_at
    store = store_of(tmp_path)
    store.save(seed_categories(SEED_GENERIC))
    log = a_log(
        tmp_path,
        said("s-1", "p-1", 1, MEANING),
        said("s-1", "p-1", 2, FEE_TURN),
        said("s-2", "p-2", 1, MEANING),
        said("s-2", "p-2", 2, SLOW_TURN),
    )
    proposer = FakeCategoryProposer(
        lambda call: [("ownerless", ["nobody owns it"])]
        if call.state == "meaning"
        else [("too much", ["high", "slow"])]
    )
    with pytest.raises(BatchError, match="RuntimeEngineError"):
        _ = run_batch(
            log,
            root(SEED_GENERIC),
            SEED_GENERIC,
            FakeProposer(),
            NO_ENGINE,
            store,
            proposer,
        )
    assert len(stub_categories.builds) == fail_at
    assert store.head() == seed_categories(SEED_GENERIC)


@pytest.mark.usefixtures("kernel", "stub_categories")
def test_the_caller_saves_the_version_then_the_categories(tmp_path: Path):
    """``run_batch`` saves nothing. A caller that drops the child drops its categories with it: run again from the same
    head, the proposer is asked again and the batch counts the same new category. A caller that keeps it saves the
    version, then the categories, and every category's ``since`` names a saved version."""
    log = two_meanings(tmp_path)
    versions = Versions(tmp_path / "interview" / "versions")
    store = store_of(tmp_path)
    head = root(SEED)
    versions.save(head)
    store.save(seed_categories(SEED))
    proposer = proposing(("ownerless", ["nobody owns it", "shared control"]))
    gaps = FakeProposer(lambda call: STANDS if call.example else None)

    first, report, _ = run_batch(log, head, SEED, gaps, NO_ENGINE, store, proposer)
    assert (first.trial, report.new_categories) == ((STANDS,), 1)
    assert (versions.head(), store.head()) == (head, seed_categories(SEED))
    # the caller drops the child and runs the batch again
    child, again, grown_set = run_batch(
        log, head, SEED, gaps, NO_ENGINE, store, proposer
    )
    assert (again.new_categories, len(proposer.calls)) == (1, 2)
    versions.save(child)
    store.save(grown_set)
    assert store.head() == grown_set
    for made in grown_set.categories:
        assert versions.load(made.since).hash == made.since


@pytest.mark.usefixtures("stub_categories")
def test_a_broken_category_store_ends_the_batch_before_the_engine(
    tmp_path: Path, kernel: StubKernel
):
    store = store_of(tmp_path)
    store.save(seed_categories(SEED))
    _ = (tmp_path / "interview" / "categories" / "HEAD").write_text("not a hash\n")
    with pytest.raises(BatchError, match="SeedError"):
        _ = run_batch(
            two_meanings(tmp_path),
            root(SEED),
            SEED,
            FakeProposer(),
            NO_ENGINE,
            store,
            proposing(),
        )
    assert kernel.builds == []  # no interview grammar was built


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
    # K3, closed by kernel 2.0.2: the kernel itself reads a slotless root before a final mark (the reader strips nothing)
    import asyncio

    turn = Turn("takes forever.", "person", None, ("person",), "categories", None)
    with engine_held(grammar.runtime):
        plan = asyncio.run(grammar.runtime.plan(turn, window=0))
    assert plan.status == "needs_tools"


@pytest.mark.needs_fcg
def test_a_phrasing_the_kernel_refuses_is_skipped_and_the_rest_are_taught(
    interview_engine: Any,
):
    """``teachable`` teaches each phrasing alone, as ``build_categories`` would in that order: a phrasing that keeps a
    closing quote (the kernel's self-read refuses it, ledger) or that is a base reply ("yes") is skipped and counted,
    and the category keeps its other phrasings; built from what was kept, nothing is refused."""
    given = [
        batch_category(
            "cat-own",
            "ownerless",
            ["nobody runs it", '"nobody owns it"', "it takes forever"],
        ),
        batch_category("cat-yes", "assent", ["yes"]),
    ]
    kept = teachable(given, interview_engine)
    assert kept == Kept(
        {"cat-own": ("nobody runs it", "it takes forever"), "cat-yes": ()},
        {REFUSED_BY_KERNEL: 2},
    )
    rebuilt = [replace(c, forms=kept.phrasings[c.id]) for c in given]
    grammar = build_categories(rebuilt, interview_engine)
    assert grammar.refused == {}
    reader = grammar.reader()
    try:
        assert getattr(reader.read("it takes forever"), "id", None) == "cat-own"
    finally:
        reader.close()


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
    proposer = proposing(("ownerless", ["nobody owns it", "nobody controls it"]))
    added = add_categories(
        before,
        grammar,
        seed_categories(SEED),
        proposer,
        interview_engine,
        head.hash,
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
    child, report, grown_set = run_batch(
        log, root(SEED), SEED, FakeProposer(), interview_engine, store, proposer
    )
    assert (report.new_categories, report.category_errors) == (1, 0)
    assert proposer.calls == [
        CategoryCall(("nobody owns it", "nobody controls it"), "meaning", TOPIC)
    ]
    [made] = [c for c in grown_set.categories if c.source == "batch"]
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


@pytest.mark.needs_fcg
def test_variants_of_one_phrasing_make_one_category_on_the_engine(
    interview_engine: Any,
):
    """The kernel takes the variants of one skeleton as one phrasing: the proposal is accepted with the first of each,
    and reads every variant."""
    texts = ["takes forever", "was too slow", "took forever."]
    replays = {f"s-{n}": agent_meaning(f"s-{n}", text) for n, text in enumerate(texts)}
    variants = [
        "takes forever",
        "took forever",
        "Takes forever",
        "is too slow",
        "was too slow",
    ]
    added = add_categories(
        replays,
        grammar_with({}),
        seed_categories(SEED),
        proposing(("slow", variants)),
        interview_engine,
        SINCE,
    )
    assert counts(added) == (1, 1, 0, {})
    made = added.categories.categories[-1]
    assert made.forms == ("takes forever", "is too slow")
    reader = build_categories([made], interview_engine).reader()
    try:
        assert [getattr(reader.read(t), "id", None) for t in texts] == [made.id] * 3
    finally:
        reader.close()


@pytest.mark.needs_fcg
def test_a_category_reads_the_fill_texts_it_was_proposed_from(
    make_runtime: Any, interview_engine: Any
):
    """A fill that ends in a dot the tagger keeps in its word ("etc.", "a.m.") keeps it (the interview reads the reason
    as the kernel gives it, 2.0.2). A category proposed from such fills keeps the dot in its phrasings too, so it reads
    the very texts it came from; the fills come from the interview reader under the clause rule, with the control
    "nobody runs it." (fill "nobody runs it")."""
    runtime = make_runtime(INTERVIEW_CATALOGUE)
    body: list[str | dict[str, Any]] = [
        {"call": "ground", "args": {"about": "{X}", "text": "{Y}"}}
    ]
    request = TeachRequest(
        ["{X} is too slow because {Y:clause}"], body, {}, "interviewer", "c-interview"
    )
    draft = teach(runtime.store, runtime.engine, request, registry=runtime.registry)
    assert not draft.problems, draft.problems
    _ = confirm(runtime.store, runtime.engine, draft.draft_id, by="interviewer")
    reader = Reader(runtime, SINCE)
    try:
        fills = [
            effect.text
            for sentence in (
                "onboarding is too slow because of meetings, emails, etc.",
                "onboarding is too slow because it starts at 9 a.m.",
                "onboarding is too slow because nobody runs it.",
            )
            for read in reader.read(sentence)
            for effect in read.effects
        ]
    finally:
        reader.close()
    assert fills == [
        "of meetings, emails, etc.",
        "it starts at 9 a.m.",
        "nobody runs it",
    ]
    replays = {f"s-{n}": agent_meaning(f"s-{n}", text) for n, text in enumerate(fills)}
    added = add_categories(
        replays,
        grammar_with({}),
        seed_categories(SEED),
        proposing(("glued", fills)),
        interview_engine,
        SINCE,
    )
    assert counts(added) == (1, 1, 0, {})
    made = added.categories.categories[-1]
    assert made.forms == tuple(fills)
    category_reader = build_categories([made], interview_engine).reader()
    try:
        assert [getattr(category_reader.read(t), "id", None) for t in fills] == [
            made.id
        ] * 3
    finally:
        category_reader.close()


@pytest.mark.needs_fcg
def test_the_first_category_taught_keeps_a_text_two_could_read(interview_engine: Any):
    """Two categories of one group whose phrasings share a skeleton: the kernel refuses the one taught second, so the
    first keeps the text, whichever it is ("a batch only adds" for categories)."""
    slow = batch_category("cat-slow", "slow", ["takes forever"], state="position")
    late = batch_category("cat-late", "late", ["took forever"], state="position")
    for first, second in ((slow, late), (late, slow)):
        grammar = build_categories([first, second], interview_engine)
        assert grammar.refused == {second.id: REFUSED_BY_KERNEL}
        reader = grammar.reader()
        try:
            assert [reader.read(t) for t in ("takes forever", "took forever")] == [
                first,
                first,
            ]
        finally:
            reader.close()
