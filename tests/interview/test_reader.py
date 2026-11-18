"""The reader: a turn split into sentences, each read by the runtime grammar into effects with receipts.

Engine tests (``needs_fcg``) run on a runtime taught ``{X} is too slow`` (the conftest's ``make_runtime``) and
``{X} is too slow because of {Y}`` (here). Every runtime loads its grammar into the one shared engine when it starts, so
a test reads with the runtime it made last. The split rule, the reply rule and the reader's own handling of a failed
plan are tested on a stub runtime, without the engine."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterator
from typing import Any

import pytest
from memory_kernel.runtime.api import default_registry, unread_plan
from memory_kernel.runtime.constructions import spec_id
from memory_kernel.runtime.executor import Turn
from memory_kernel.runtime.teach import TeachRequest, confirm, teach

from construction_games.interview.reader import Reader, split_sentences
from construction_games.interview.state import Read
from tests.interview.conftest import CATALOGUE, CHAT, TEACHER

GRAMMAR = "grammar-hash-for-tests"
BECAUSE_FORM = "{X} is too slow because of {Y}"
BECAUSE_BODY: list[str | dict[str, Any]] = [
    {"call": "hold", "args": {"about": "{X}", "text": "too slow"}},
    {"call": "ground", "args": {"about": "{X}", "text": "{Y}"}},
]


# -- without the engine -------------------------------------------------------------------------------------------


class StubRuntime:
    """A runtime whose ``plan`` records each call and answers unread (or raises ``error``)."""

    def __init__(self, error: Exception | None = None) -> None:
        self.registry = default_registry()
        self.record_standing = True
        self.error = error
        self.calls: list[tuple[Turn, int]] = []

    async def plan(self, turn: Turn, *, window: int = 5, **_: Any) -> Any:
        self.calls.append((turn, window))
        if self.error is not None:
            raise self.error
        return unread_plan("stub", turn, ["no construction read the turn"])


@pytest.fixture
def stub() -> StubRuntime:
    return StubRuntime()


@pytest.fixture
def stub_reader(stub: StubRuntime) -> Iterator[Reader]:
    reader = Reader(stub, GRAMMAR)  # pyright: ignore[reportArgumentType]
    yield reader
    reader.close()


def test_split_on_marks_before_whitespace_and_on_newlines():
    text = "Onboarding is slow. Is it?  Yes!\nThe docs\n\n  are 3.5 times worse...ok"
    assert split_sentences(text) == [
        ("Onboarding is slow.", (0, 19)),
        ("Is it?", (20, 26)),
        ("Yes!", (28, 32)),
        ("The docs", (33, 41)),
        ("are 3.5 times worse...ok", (45, 69)),
    ]
    for sentence, (start, end) in split_sentences(text):
        assert text[start:end] == sentence


def test_split_drops_empty_sentences():
    assert split_sentences("") == []
    assert split_sentences("   \n\t ") == []
    assert split_sentences(" one.  \n ") == [("one.", (1, 5))]


def test_yes_and_no_are_replies(stub: StubRuntime, stub_reader: Reader):
    assert stub_reader.read("yes") == [Read("yes", (), "yes", False)]
    assert stub_reader.read("No.") == [Read("No", (), "no", False)]
    assert stub_reader.read("YES !") == [Read("YES", (), "yes", False)]
    assert stub.calls == []  # the rule is the reader's: the grammar never saw them


def test_a_reply_is_a_whole_token(stub: StubRuntime, stub_reader: Reader):
    for text in ("nothing is too slow", "yesterday it was slow", "nope"):
        assert [r.reply for r in stub_reader.read(text)] == [None]
    assert [turn.text for turn, _ in stub.calls] == [
        "nothing is too slow",
        "yesterday it was slow",
        "nope",
    ]


def test_a_reply_peels_off_and_the_rest_is_planned_without_its_mark(
    stub: StubRuntime, stub_reader: Reader
):
    reads = stub_reader.read("No, it is too slow.")
    assert reads == [
        Read("No", (), "no", False),
        Read("it is too slow.", (), None, True),
    ]
    [(turn, window)] = stub.calls
    assert turn.text == "it is too slow"
    assert window == 0


def test_the_planned_turn_is_fixed_and_has_no_final_marks(
    stub: StubRuntime, stub_reader: Reader
):
    _ = stub_reader.read("Onboarding is too slow?!  \nthe docs.")
    assert [(turn.text, window) for turn, window in stub.calls] == [
        ("Onboarding is too slow", 0),
        ("the docs", 0),
    ]
    for turn, _ in stub.calls:
        assert (turn.speaker, turn.chat_id, turn.participants) == (
            "person",
            "interview",
            ("person",),
        )


def test_a_sentence_of_marks_alone_is_unread_without_planning(
    stub: StubRuntime, stub_reader: Reader
):
    assert stub_reader.read("...") == [Read("...", (), None, True)]
    assert stub.calls == []


def test_the_reader_turns_off_standing(stub: StubRuntime):
    assert stub.record_standing is True
    _ = Reader(stub, GRAMMAR)  # pyright: ignore[reportArgumentType]
    assert stub.record_standing is False


def test_a_plan_that_raises_is_unread_and_logged_without_text(
    caplog: pytest.LogCaptureFixture,
):
    runtime = StubRuntime(error=ValueError("the secret words leaked"))
    reader = Reader(runtime, GRAMMAR)  # pyright: ignore[reportArgumentType]
    try:
        with caplog.at_level(logging.WARNING):
            reads = reader.read("the secret words. yes")
    finally:
        reader.close()
    assert reads == [
        Read("the secret words.", (), None, True),
        Read("yes", (), "yes", False),
    ]
    [record] = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert "ValueError" in record.getMessage()
    assert "secret" not in record.getMessage()


def test_a_failure_of_the_readers_own_loop_raises(
    stub: StubRuntime, stub_reader: Reader, monkeypatch: pytest.MonkeyPatch
):
    def refuse(*_: object) -> None:
        raise RuntimeError("the loop is gone")

    monkeypatch.setattr(asyncio, "run_coroutine_threadsafe", refuse)
    with pytest.raises(RuntimeError, match="the loop is gone"):
        _ = stub_reader.read("onboarding is too slow")
    assert stub.calls == []  # the plan never ran: plumbing, not a sentence


def test_close_is_idempotent_and_a_later_read_starts_again(stub_reader: Reader):
    _ = stub_reader.read("one")
    stub_reader.close()
    stub_reader.close()
    assert stub_reader.read("two") == [Read("two", (), None, True)]


# -- on the engine ------------------------------------------------------------------------------------------------


@pytest.fixture
def two_forms(make_runtime: Any) -> tuple[Any, str, str]:
    """A runtime taught both forms, the spec id of ``{X} is too slow`` and of the ``because of`` form."""
    runtime = make_runtime(CATALOGUE)
    first = {s.id for s in runtime.store.live() if s.kind == "taught"}
    request = TeachRequest([BECAUSE_FORM], BECAUSE_BODY, {}, TEACHER, CHAT)
    draft = teach(runtime.store, runtime.engine, request, registry=runtime.registry)
    assert not draft.problems, draft.problems
    _ = confirm(runtime.store, runtime.engine, draft.draft_id, by=TEACHER)
    [too_slow] = first
    [because] = {s.id for s in draft.specs}
    return runtime, too_slow, because


@pytest.fixture
def reader(two_forms: tuple[Any, str, str]) -> Iterator[Reader]:
    reader = Reader(two_forms[0], GRAMMAR)
    yield reader
    reader.close()


def _shape(reads: list[Read]) -> list[tuple[Any, ...]]:
    """What a reading says, apart from where the sentence sits."""
    return [
        (r.reply, r.unread)
        + tuple(
            (e.tool, e.about, e.text, e.to, e.receipt.constructions) for e in r.effects
        )
        for r in reads
    ]


@pytest.mark.needs_fcg
def test_reads_a_position(two_forms: tuple[Any, str, str], reader: Reader):
    _, too_slow, _ = two_forms
    text = "onboarding is too slow"
    [read] = reader.read(text, ("position", "onboarding"))
    [effect] = read.effects
    assert (read.sentence, read.reply, read.unread) == (text, None, False)
    assert (effect.tool, effect.about, effect.text, effect.to) == (
        "hold",
        "onboarding",
        "too slow",
        None,
    )
    receipt = effect.receipt
    assert too_slow in {spec_id(name) for name in receipt.constructions}
    assert (receipt.grammar, receipt.span, receipt.asked) == (
        GRAMMAR,
        (0, len(text)),
        "position",
    )
    [again] = reader.read(text)
    assert again.effects[0].receipt.asked is None


@pytest.mark.needs_fcg
def test_two_steps_give_two_effects(two_forms: tuple[Any, str, str], reader: Reader):
    runtime, _, because = two_forms
    text = "onboarding is too slow because of the docs"
    [read] = reader.read(text)
    assert [(e.tool, e.about, e.text) for e in read.effects] == [
        ("hold", "onboarding", "too slow"),
        ("ground", "onboarding", "docs"),
    ]
    assert because in {spec_id(n) for n in read.effects[0].receipt.constructions}
    turn = Turn(text, "person", None, ("person",), "interview", None)
    plan = asyncio.run(runtime.plan(turn, window=0))
    [pending] = (
        plan.tool_steps
    )  # the kernel plans one step at a time: the first effect is that step
    first = read.effects[0]
    assert pending["tool"] == first.tool
    assert pending["args"] == {"about": first.about, "text": first.text}


@pytest.mark.needs_fcg
def test_two_sentences_two_reads(reader: Reader):
    text = "Onboarding is too slow. The docs are too slow."
    reads = reader.read(text)
    assert [r.sentence for r in reads] == [
        "Onboarding is too slow.",
        "The docs are too slow.",
    ]
    assert [[(e.tool, e.about) for e in r.effects] for r in reads] == [
        [("hold", "Onboarding")],
        [("hold", "docs")],
    ]
    for r in reads:
        start, end = r.effects[0].receipt.span
        assert text[start:end] == r.sentence


@pytest.mark.needs_fcg
def test_a_final_mark_does_not_change_the_reading(reader: Reader):
    bare = _shape(reader.read("onboarding is too slow"))
    for mark in (".", "!", "?", "?!", " ."):
        assert _shape(reader.read("onboarding is too slow" + mark)) == bare
    [read] = reader.read("onboarding is too slow!")
    assert read.sentence == "onboarding is too slow!"
    assert read.effects[0].receipt.span == (0, len("onboarding is too slow!"))


@pytest.mark.needs_fcg
def test_a_trailing_slot_has_no_mark(reader: Reader):
    [read] = reader.read("onboarding is too slow because of the docs.")
    assert [(e.tool, e.text) for e in read.effects] == [
        ("hold", "too slow"),
        ("ground", "docs"),
    ]


@pytest.mark.needs_fcg
def test_a_reply_with_more_words_gives_two_reads(reader: Reader):
    text = "No, onboarding is too slow."
    reply, rest = reader.read(text)
    assert reply == Read("No", (), "no", False)
    assert (rest.sentence, rest.reply, rest.unread) == (
        "onboarding is too slow.",
        None,
        False,
    )
    [effect] = rest.effects
    assert (effect.tool, effect.about, effect.text) == (
        "hold",
        "onboarding",
        "too slow",
    )
    assert effect.receipt.span == (4, len(text))


@pytest.mark.needs_fcg
def test_unread_turn(reader: Reader):
    text = "honestly the docs are a mess"
    assert reader.read(text) == [Read(text, (), None, True)]


@pytest.mark.needs_fcg
def test_replay_without_the_construction_is_unread(make_runtime: Any):
    text = "onboarding is too slow because of the docs"
    runtime = make_runtime(CATALOGUE)
    request = TeachRequest([BECAUSE_FORM], BECAUSE_BODY, {}, TEACHER, CHAT)
    draft = teach(runtime.store, runtime.engine, request, registry=runtime.registry)
    _ = confirm(runtime.store, runtime.engine, draft.draft_id, by=TEACHER)
    taught = Reader(runtime, GRAMMAR)
    try:
        [read] = taught.read(text)
    finally:
        taught.close()
    assert [e.tool for e in read.effects] == ["hold", "ground"]
    without = Reader(
        make_runtime(CATALOGUE), "another-grammar-hash"
    )  # loads its grammar last
    try:
        assert without.read(text) == [Read(text, (), None, True)]
    finally:
        without.close()


@pytest.mark.needs_fcg
def test_same_turn_same_receipt(reader: Reader):
    text = (
        "No. Onboarding is too slow because of the docs. honestly the docs are a mess"
    )
    first = reader.read(text, ("reason", "onboarding"))
    assert first == reader.read(text, ("reason", "onboarding"))
    assert [r.unread for r in first] == [False, False, True]


@pytest.mark.needs_fcg
def test_empty_whitespace_and_oversize_turns(reader: Reader):
    assert reader.read("") == []
    assert reader.read("   ") == []
    run = "x" * 5000
    assert reader.read(run) == [Read(run, (), None, True)]
    oversize = "y" * 210 + " is too slow"
    assert reader.read(oversize) == [Read(oversize, (), None, True)]


@pytest.mark.needs_fcg
def test_refused_characters_do_not_raise(reader: Reader):
    refused = 'it is (very) slow + "bad" \\ ^'
    assert reader.read(refused) == [Read(refused, (), None, True)]
    for text in ("the ⟦ thing is too slow", "⟦", "onboarding ⟧ is ⟪ too slow"):
        reads = reader.read(text)
        assert all(isinstance(r, Read) for r in reads)


@pytest.mark.needs_fcg
def test_reads_leave_standing_unchanged(
    two_forms: tuple[Any, str, str], reader: Reader
):
    runtime = two_forms[0]

    def standing() -> dict[str, Any]:
        return {s.id: s.standing for s in runtime.store.all()}

    before = standing()
    repairs = ("it is too slow", "y" * 210 + " is too slow")
    for text in (*repairs, "onboarding is too slow because of the docs", "honestly no"):
        _ = reader.read(text)
    assert standing() == before
    # the control: the same repair planned with standing on does count a failed use
    runtime.record_standing = True
    turn = Turn(repairs[0], "person", None, ("person",), "interview", None)
    assert asyncio.run(runtime.plan(turn, window=0)).status == "repair"
    assert standing() != before


@pytest.mark.needs_fcg
def test_read_inside_a_running_event_loop(reader: Reader):
    text = "onboarding is too slow because of the docs. yes"

    async def inside() -> list[Read]:
        return reader.read(text)

    outside = reader.read(text)
    assert asyncio.run(inside()) == outside
    assert [len(r.effects) for r in outside] == [2, 0]
