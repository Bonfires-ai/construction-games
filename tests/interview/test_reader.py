"""The reader: a turn split into sentences, each read by the runtime grammar into effects with receipts.

Engine tests (``needs_fcg``) run on a runtime taught ``{X} is too slow`` (the conftest's ``make_runtime``) and
``{X} is too slow because of {Y}`` (here); the answer-form tests teach ``because of {Y}`` as an answer for ``reason``
in the same runtime. All runtimes share one engine, which holds the grammar of the runtime claimed last
(``kernel_shims.claim_engine``: ``make_runtime`` claims), so a test reads with the runtime it made last; a test that
calls the kernel directly does so inside ``kernel_shims.engine_held``. The last engine tests read on the shipped seed's
grammar with the argument grammar installed (``build_grammar``'s default), built once for the module and claimed back
before each test. The split rule, the reply rule, the plans the reader refuses, the argument steps it sorts, what it
notices, long sentences and its failures are tested on a stub runtime (a real store, an engine that only counts loads),
claimed before it is read, without the engine. Every sentence is made up."""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import threading
from collections.abc import Callable, Iterator, Mapping
from dataclasses import replace
from typing import Any, Literal
from urllib.parse import urlsplit

import pytest
from memory_kernel.runtime.api import (
    Alternative,
    Alternatives,
    Runtime,
    TurnPlan,
    unread_plan,
)
from memory_kernel.runtime.api import default_registry
from memory_kernel.runtime.catalogue import parse_catalogue
from memory_kernel.runtime.constructions import spec_id
from memory_kernel.runtime.engine import RuntimeEngineError
from memory_kernel.runtime.executor import Turn
from memory_kernel.runtime.lexicon import Lexicon, QuestionMap
from memory_kernel.runtime.program import ToolSpec
from memory_kernel.runtime.store import ConstructionStore
from memory_kernel.runtime.teach import TeachRequest, confirm, teach

from construction_games import guards
from construction_games.argument import STATEMENT_ROOT
from construction_games.interview.kernel_shims import (
    StaleGrammar,
    claim_engine,
    engine_held,
)
from construction_games.interview.reader import (
    ASKED_ABOUT,
    MAX_PLANNED,
    MAX_RESUMES,
    AnswerForm,
    ArgumentReadings,
    EngineUnavailable,
    Reader,
    split_long,
    split_sentences,
    teach_answer_forms,
)
from construction_games.interview.state import Effect, Notice, Read, Receipt
from construction_games.seed.build import Grammar, build_grammar
from construction_games.seed.model import SEED_FILE, load_seed
from tests.interview.conftest import CATALOGUE, CHAT, TEACHER
from tests.probe.conftest import MemoryWriter, NoGraph

GRAMMAR = "grammar-hash-for-tests"
BECAUSE_FORM = "{X} is too slow because of {Y}"
BECAUSE_BODY: list[str | dict[str, Any]] = [
    {"call": "hold", "args": {"about": "{X}", "text": "too slow"}},
    {"call": "ground", "args": {"about": "{X}", "text": "{Y}"}},
]
TWO_STEPS = "onboarding is too slow because of the docs"


# -- without the engine -------------------------------------------------------------------------------------------

#: the stub's tools: the test catalogue's two, one without ``about``, one without ``text``, and a link
STUB_TOOLS = [
    *(ToolSpec.simple(name, ("about", "text"), True) for name in ("hold", "ground")),
    ToolSpec.simple("note", ("text",), True),
    ToolSpec.simple("tag", ("about",), True),
    ToolSpec.simple("link", ("about", "text", "to"), True),
]


class FakeEngine:
    """An engine that only counts the grammars loaded into it (or refuses them with ``error``)."""

    def __init__(self) -> None:
        self.loads: int = 0
        self.error: Exception | None = None

    def load(
        self, cxns: object, *, tiers: object = None, slot_order: bool = False
    ) -> None:
        if self.error is not None:
            raise self.error
        self.loads += 1


#: a tool step the stub's kernel pends: its tool and its arguments
StepAndArgs = tuple[str, Mapping[str, object]]


class Walk:
    """What the stub's kernel makes of a sentence that needs tools: a reading (``applied``; ``complete``) whose plan
    pends ``steps[0]``, a ``(tool, args)``; each resume of that plan pends the next step, and after the last one the
    plan's status is ``last``. One walk serves any number of plans, each by its id. A resume raises ``error`` when one
    is given; every plan carries ``diagnostics``."""

    def __init__(
        self,
        *steps: StepAndArgs,
        last: str = "answered",
        complete: bool = True,
        applied: tuple[str, ...] = ("taught.t0", "np-bare"),
        error: Exception | None = None,
        diagnostics: tuple[str, ...] = (),
    ) -> None:
        self.steps: tuple[StepAndArgs, ...] = steps
        self.last: str = last
        self.complete: bool = complete
        self.applied: tuple[str, ...] = applied
        self.error: Exception | None = error
        self.diagnostics: tuple[str, ...] = diagnostics
        self._open: dict[str, tuple[TurnPlan, int]] = {}

    def plan(self, turn: Turn) -> TurnPlan:
        base = unread_plan("stub", turn, list(self.diagnostics))
        reading = {
            **base.reading,
            "applied": list(self.applied),
            "root": spec_id(self.applied[0]) if self.applied else None,
            "complete": self.complete,
        }
        return self._at(replace(base, reading=reading), 0)

    def resume(self, plan_id: str) -> TurnPlan:
        if self.error is not None:
            raise self.error
        base, index = self._open[plan_id]
        return self._at(base, index + 1)

    def _at(self, base: TurnPlan, index: int) -> TurnPlan:
        self._open[base.plan_id] = (base, index)
        if index >= len(self.steps):
            return replace(base, status=self.last, tool_steps=[])
        tool, args = self.steps[index]
        step: dict[str, object] = {
            "step_id": f"{base.plan_id}:{index}:0",
            "tool": tool,
            "args": dict(args),
            "side_effect": True,
            "needs_confirmation": False,
            "actor": "person",
            "checks": [],
        }
        return replace(base, status="needs_tools", tool_steps=[step])


#: the kernel's base reply rows (``reply.yes``, ``reply.yes.period``, …) as the stub's kernel reads them: the word alone
#: or with one final "." or "!", any case, spaces dropped. These are the rows as written, without kernel 2.0.2's re-read
#: without final marks, so the stub reads "yes!!", "yes," or "No —" as no reply where 2.0.2 reads a reply (the engine
#: tests pin 2.0.2's readings; the stub tests pin only that the reader defers to the plan's reply frame)
BASE_REPLIES: dict[str, Literal["yes", "no"]] = {
    f"{word}{mark}": word for word in ("yes", "no") for mark in ("", ".", "!")
}


def reply_frame(word: str, analysis: int = 0) -> dict[str, object]:
    """The Frame JSON the kernel gives a reply root (``frames._root_frame``) in analysis ``analysis``."""
    return {
        "name": word,
        "kind": "reply",
        "construction": f"reply.{word}",
        "roles": {},
        "complete": True,
        "analysis": analysis,
        "composed_with": None,
    }


def replying(turn: Turn) -> TurnPlan | None:
    """What the stub's kernel makes of a bare reply its base rows read: an unread plan with the reply's frame (as
    ``Runtime.plan`` gives one); None for any other text."""
    word = BASE_REPLIES.get(turn.text.lower().replace(" ", ""))
    if word is None:
        return None
    diagnostic = f"the turn is a reply ({word}): it answers the turn before"
    return unread_plan("stub", turn, [diagnostic], frames=[reply_frame(word)])


class StubRuntime:
    """A runtime whose ``plan`` records each call and answers a bare reply its base rows read, with the reply frame a
    kernel plan carries (``replying``: the rows as written, 2.0.1's reading; ``BASE_REPLIES``) unless ``replies`` is
    False; any other text with ``walk`` when one
    is given, else with ``answer(turn)``, unread by default, or it raises ``error``. Its ``alternatives`` records each
    call and gives one alternative per ``(walk, path)`` of ``alternatives`` (cut short when ``cut_short``), or raises
    ``alternatives_error``. Its ``resume`` records each call and moves the walk on (an alternative's own walk for its
    plan), or raises ``resume_error``. Its store is real and empty; its engine is a ``FakeEngine``."""

    def __init__(
        self,
        answer: Callable[[Turn], TurnPlan] | None = None,
        error: Exception | None = None,
        walk: Walk | None = None,
        replies: bool = True,
    ) -> None:
        self.registry: Any = default_registry(STUB_TOOLS)
        self.store: ConstructionStore = ConstructionStore(MemoryWriter())
        self.engine: FakeEngine = FakeEngine()
        self.record_standing: bool = True
        self.answer: Callable[[Turn], TurnPlan] | None = answer
        self.error: Exception | None = error
        self.walk: Walk | None = walk
        self.replies: bool = replies
        self.resume_error: Exception | None = None
        self.calls: list[tuple[Turn, int]] = []
        self.resumes: list[tuple[str, list[dict[str, object]]]] = []
        self.alternatives_found: list[tuple[Walk, tuple[tuple[str, str], ...]]] = []
        self.alternatives_error: Exception | None = None
        self.cut_short: bool = False
        self.searched: list[tuple[Turn, str | None]] = []
        self._routes: dict[str, Walk] = {}

    def start(self) -> None:
        pass

    async def alternatives(
        self, turn: Turn, *, through: str | None = None, **_: object
    ) -> Alternatives:
        self.searched.append((turn, through))
        if self.alternatives_error is not None:
            raise self.alternatives_error
        found: list[Alternative] = []
        for walk, path in self.alternatives_found:
            plan = walk.plan(turn)
            self._routes[plan.plan_id] = walk
            found.append(Alternative(plan=plan, path=path))
        return Alternatives(found=tuple(found), cut_short=self.cut_short)

    async def plan(self, turn: Turn, *, window: int = 5, **_: object) -> TurnPlan:
        self.calls.append((turn, window))
        reply = replying(turn) if self.replies else None
        if reply is not None:
            return reply
        if self.error is not None:
            raise self.error
        if self.walk is not None:
            return self.walk.plan(turn)
        if self.answer is not None:
            return self.answer(turn)
        return unread_plan("stub", turn, ["no construction read the turn"])

    async def resume(self, plan_id: str, results: list[dict[str, object]]) -> TurnPlan:
        self.resumes.append((plan_id, [dict(result) for result in results]))
        if self.resume_error is not None:
            raise self.resume_error
        walk = self._routes.get(plan_id, self.walk)
        if walk is None:
            raise AssertionError("the stub never pended a step")
        return walk.resume(plan_id)


@pytest.fixture
def stub() -> StubRuntime:
    return StubRuntime()


def claimed(runtime: StubRuntime) -> StubRuntime:
    """``runtime``, its engine claimed for it (its store loaded once into the fake engine)."""
    with claim_engine(runtime):  # pyright: ignore[reportArgumentType]
        pass
    return runtime


def reader_of(
    runtime: StubRuntime,
    answer_specs: frozenset[str] = frozenset(),
    trial: frozenset[str] = frozenset(),
) -> Reader:
    """A reader over ``runtime``, claimed first."""
    return Reader(claimed(runtime), GRAMMAR, answer_specs, trial)  # pyright: ignore[reportArgumentType]


@pytest.fixture
def stub_reader(stub: StubRuntime) -> Iterator[Reader]:
    reader = reader_of(stub)
    yield reader
    reader.close()


def read_with(runtime: StubRuntime, text: str) -> list[Read]:
    reader = reader_of(runtime)
    try:
        return reader.read(text)
    finally:
        reader.close()


HOLD_ARGS: dict[str, object] = {"about": "onboarding", "text": "too slow"}
GROUND_ARGS: dict[str, object] = {"about": "onboarding", "text": "docs"}
#: the two steps of ``TWO_STEPS``, as the kernel pends them
HOLD_STEP = ("hold", HOLD_ARGS)
GROUND_STEP = ("ground", GROUND_ARGS)


def committed(
    plan_id: str, index: int, tool: str, args: Mapping[str, object]
) -> dict[str, object]:
    """The result the reader gives the kernel for the step it pended at ``index``."""
    return {
        "step_id": f"{plan_id}:{index}:0",
        "tool": tool,
        "args": args,
        "verdict": "committed",
        "value": None,
    }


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


# -- long sentences, without the engine ---------------------------------------------------------------------------

#: made up: over ``MAX_PLANNED``, three commas
LONG = (
    "Because the fees are too high for ordinary people, the wallets are confusing for anyone who has never used one "
    "before, the exchanges keep changing their rules without telling anybody, and in the end it doesn’t scale to the "
    "number of people who would need it every single day."
)
#: made up: far past ``MAX_PLANNED``, no clause mark
RUN_ON = "it works " + "because it is open and " * 40 + "it is free"
#: made up: a reply, then a piece that starts with "no," after the clause mark nearest the middle
YES_THEN_NO = (
    "yes, the fees are too high for ordinary people and the wallets are confusing for anyone who has never used one "
    "before in their life, no, that is wrong because the exchanges keep changing their rules without telling anybody "
    "what changed or why."
)
#: made up: exactly ``MAX_PLANNED`` characters, with clause marks
AT_BOUND = (
    "Because the fees are too high for ordinary people, the wallets are confusing for anyone who has never used one "
    "before and the exchanges keep changing their rules without telling anybody what changed, or why it changed "
    "this year, it is hard."
)


def test_split_long_cuts_at_the_clause_mark_nearest_the_middle_and_keeps_offsets():
    assert len(LONG) > MAX_PLANNED
    pieces = split_long(LONG, (10, 10 + len(LONG)))
    assert [LONG[a - 10 : b - 10] for _, (a, b) in pieces] == [
        text for text, _ in pieces
    ]
    assert pieces[0][0].endswith("used one before") and pieces[1][0].startswith(
        "the exchanges"
    )
    assert len(pieces) == 2 and all(len(text) <= MAX_PLANNED for text, _ in pieces)


def test_split_long_cuts_again_until_each_piece_fits():
    """Every clause mark counts (``,`` ``;`` ``:`` ``—`` ``–`` followed by whitespace); the mark and the whitespace
    after it are in neither piece, a space before a dash is stripped off its piece, and a piece still over the bound
    is cut again at its own middle."""
    c = "the wallets are confusing for anyone who has never used one before"
    text = f"{c}; {c} — {c}: {c} – {c}, {c}, {c} ; {c}"
    assert len(text) > 2 * MAX_PLANNED
    pieces = split_long(text, (0, len(text)))
    assert [piece for piece, _ in pieces] == [
        f"{c}; {c}",
        f"{c}: {c}",
        f"{c}, {c}",
        f"{c} ; {c}",
    ]
    assert [text[a:b] for _, (a, b) in pieces] == [piece for piece, _ in pieces]


def test_split_long_leaves_a_sentence_within_the_bound_and_a_piece_with_no_clause_mark_whole():
    assert split_long(AT_BOUND, (3, 3 + len(AT_BOUND))) == [
        (AT_BOUND, (3, 3 + len(AT_BOUND)))
    ]
    assert split_long(RUN_ON, (0, len(RUN_ON))) == [(RUN_ON, (0, len(RUN_ON)))]
    # a comma with no whitespace after it is no clause mark, and one with no words before it is no place to cut
    numbers = ", " + " ".join(["it costs 1,000"] * 20)
    assert len(numbers) > MAX_PLANNED
    assert split_long(numbers, (0, len(numbers))) == [(numbers, (0, len(numbers)))]


def test_a_long_sentence_is_planned_in_pieces():
    runtime = StubRuntime()
    reads = read_with(runtime, LONG)
    planned = [turn.text for turn, _ in runtime.calls]
    assert planned == [text for text, _ in split_long(LONG, (0, len(LONG)))]
    assert [r.sentence for r in reads] == planned and all(r.unread for r in reads)


def test_a_long_question_or_one_with_a_kernel_mark_is_never_planned_in_any_piece():
    runtime = StubRuntime()
    question = LONG[:-1] + "?"
    marked = LONG.replace("scale", "⟦scale⟧")
    assert read_with(runtime, question) == [Read(question, (), None, True)]
    assert read_with(runtime, marked) == [Read(marked, (), None, True)]
    # a leading reply is peeled as from a short question; the question after it is unread whole
    assert read_with(runtime, f"Yes, {question}") == [
        Read("Yes", (), "yes", False),
        Read(question, (), None, True),
    ]
    assert runtime.calls == []


def test_a_piece_with_no_clause_mark_is_unread_and_never_planned_on_the_stub():
    runtime = StubRuntime()
    reads = read_with(runtime, f"yes, {RUN_ON}, it is free")
    assert reads == [
        Read("yes", (), "yes", False),
        Read(RUN_ON, (), None, True),
        Read("it is free", (), None, True),
    ]
    assert [turn.text for turn, _ in runtime.calls] == ["yes", "it is free"]


def test_a_later_piece_keeps_its_reply_word():
    """Replies are peeled from the first piece only: "no, that is wrong …" after the cut is one piece, planned as
    written, and the first piece's spans start after its peeled "yes"."""
    runtime = StubRuntime()
    reads = read_with(runtime, YES_THEN_NO)
    assert [(r.sentence[:17], r.reply) for r in reads] == [
        ("yes", "yes"),
        ("the fees are too ", None),
        ("no, that is wrong", None),
    ]
    first, second = (text for text, _ in split_long(YES_THEN_NO, (0, len(YES_THEN_NO))))
    assert [turn.text for turn, _ in runtime.calls] == [first[5:], second]


def test_yes_and_no_are_replies(stub: StubRuntime, stub_reader: Reader):
    assert stub_reader.read("yes") == [Read("yes", (), "yes", False)]
    assert stub_reader.read("No.") == [Read("No", (), "no", False)]
    assert stub_reader.read("YES !") == [Read("YES", (), "yes", False)]
    # a sentence that is only a reply is the kernel's to read (its base reply rows), each as written
    assert [turn.text for turn, _ in stub.calls] == ["yes", "No.", "YES !"]
    assert stub.engine.loads == 1  # the claim's: a read loads nothing


def test_a_bare_reply_is_the_reply_the_kernel_reads():
    """The kernel is the authority for a bare reply: its plan's reply frame (in the primary analysis) gives the reply.
    A plan with no reply frame leaves the sentence unread, and a reply frame of a competing analysis is not the
    turn's."""
    silent = StubRuntime(replies=False)  # a kernel that reads no reply
    assert read_with(silent, "yes") == [Read("yes", (), None, True)]
    assert [turn.text for turn, _ in silent.calls] == ["yes"]

    def competing(turn: Turn) -> TurnPlan:
        return unread_plan("stub", turn, [], frames=[reply_frame("yes", analysis=1)])

    assert read_with(StubRuntime(answer=competing, replies=False), "yes") == [
        Read("yes", (), None, True)
    ]


def test_a_bare_reply_the_kernel_leaves_unread_is_unread_whatever_its_marks():
    """The reader has no reply rule of its own for a bare reply (kernel 2.0.2 reads one under any run of final marks,
    K3): whatever marks follow the token, a bare reply the kernel leaves unread (an unread plan with no reply frame)
    is unread, and it is planned as written."""
    for text in ("yes!!", "Yes...", "no!.", "no .!", "No.", "yes!", "YES !"):
        runtime = StubRuntime(replies=False)
        assert read_with(runtime, text) == [Read(text, (), None, True)], text
        assert [turn.text for turn, _ in runtime.calls] == [text]  # asked as written


def test_a_bare_reply_with_other_marks_is_unread_unless_the_kernel_reads_it():
    """A reply word followed by other punctuation alone is what the kernel makes of it (here, nothing)."""
    for text in ("No —", "yes,", "yes :)", "no ;"):
        runtime = StubRuntime()
        assert read_with(runtime, text) == [Read(text, (), None, True)], text
        assert [turn.text for turn, _ in runtime.calls] == [text]
    # a bare reply that is a question, or holds a kernel mark, is never planned
    for text in ("No?", "yes?!", "yes ⟧"):
        runtime = StubRuntime()
        assert read_with(runtime, text) == [Read(text, (), None, True)], text
        assert runtime.calls == []


def test_a_bare_reply_is_planned_and_never_walked():
    """A bare reply's plan is read for its reply frame only: whatever the plan pends, nothing is resumed and no effect
    is read from it, so a plan that needs tools leaves the reply unread, a run of marks after it or not."""
    runtime = StubRuntime(walk=Walk(HOLD_STEP), replies=False)
    for text in ("No!!", "No.", "No"):
        assert read_with(runtime, text) == [Read(text, (), None, True)], text
    assert runtime.resumes == []


def test_an_engine_failure_on_a_bare_reply_raises_engine_unavailable():
    runtime = StubRuntime(error=RuntimeEngineError("down"), replies=False)
    with pytest.raises(EngineUnavailable, match="RuntimeEngineError"):
        _ = read_with(runtime, "yes")


def test_a_reply_is_a_whole_token(stub: StubRuntime, stub_reader: Reader):
    for text in ("nothing is too slow", "yesterday it was slow", "nope"):
        assert [r.reply for r in stub_reader.read(text)] == [None]
    assert [turn.text for turn, _ in stub.calls] == [
        "nothing is too slow",
        "yesterday it was slow",
        "nope",
    ]


def test_a_reply_token_followed_by_a_word_is_read_whole(
    stub: StubRuntime, stub_reader: Reader
):
    """A leading "No" or "Yes" is peeled only when it ends the sentence or punctuation follows it (after any spaces):
    followed by a word it opens a statement, which is planned whole ("No one should own it.", never a reply and
    "one should own it.")."""
    texts = (
        "No one should own it.",
        "Yes because it works.",
        "no single party runs it",
    )
    for text in texts:
        assert [r.reply for r in stub_reader.read(text)] == [None], text
    assert [turn.text for turn, _ in stub.calls] == list(texts)


def test_a_joiner_makes_the_token_part_of_a_word(stub_reader: Reader):
    joined = (
        "No-one reads the docs",
        "no-code tools are too slow",
        "Yes-men are too slow",
        "No’s are rare",
        "no'thing",
        "No\u2011one reads the docs",
    )
    for text in joined:
        assert [r.reply for r in stub_reader.read(text)] == [None], text
    for text in (
        "No — it is too slow",
        "No, it is too slow",
        "No- it is too slow",
        "No—it is",
    ):
        assert [r.reply for r in stub_reader.read(text)][0] == "no", text


def test_a_reply_peels_off_and_the_rest_is_planned_as_written(
    stub: StubRuntime, stub_reader: Reader
):
    reads = stub_reader.read("No, it is too slow.")
    assert reads == [
        Read("No", (), "no", False),
        Read("it is too slow.", (), None, True),
    ]
    [(turn, window)] = stub.calls
    assert turn.text == "it is too slow."
    assert window == 0


def test_the_planned_turn_is_fixed_and_as_written(
    stub: StubRuntime, stub_reader: Reader
):
    """The text handed to the kernel is the sentence as written, its final marks included: the kernel reads a sentence
    without them (2.0.2, K3), so the reader never strips them."""
    _ = stub_reader.read("Onboarding is too slow!.  \nthe docs.")
    assert [(turn.text, window) for turn, window in stub.calls] == [
        ("Onboarding is too slow!.", 0),
        ("the docs.", 0),
    ]
    for turn, _ in stub.calls:
        assert (turn.speaker, turn.chat_id, turn.participants) == (
            "person",
            "interview",
            ("person",),
        )


def test_a_question_is_never_planned(stub: StubRuntime, stub_reader: Reader):
    for text in (
        "onboarding is too slow?",
        "onboarding is too slow?!",
        "onboarding is too slow?.",
        "onboarding is too slow? ",
        "?",
    ):
        assert stub_reader.read(text) == [Read(text.strip(), (), None, True)], text
    assert stub_reader.read("No, is it too slow?") == [
        Read("No", (), "no", False),
        Read("is it too slow?", (), None, True),
    ]
    assert stub.calls == []
    assert stub.engine.loads == 1  # the claim's: a read loads nothing


def test_a_sentence_of_marks_alone_is_unread_without_planning(
    stub: StubRuntime, stub_reader: Reader
):
    assert stub_reader.read("...") == [Read("...", (), None, True)]
    assert stub.calls == []


def test_a_sentence_with_a_kernel_mark_is_unread_without_planning(
    stub: StubRuntime, stub_reader: Reader
):
    for text in ("the ⟦ thing is too slow", "a ⟫ b", "⟧"):
        assert stub_reader.read(text) == [Read(text, (), None, True)]
    assert stub.calls == []


def test_the_reader_turns_off_standing(stub: StubRuntime):
    assert stub.record_standing is True
    _ = Reader(stub, GRAMMAR)  # pyright: ignore[reportArgumentType]
    assert stub.record_standing is False


def test_a_read_never_loads_the_grammar(stub: StubRuntime, stub_reader: Reader):
    assert stub.engine.loads == 1  # the claim loaded it
    _ = stub_reader.read("onboarding is too slow. the docs are too slow")
    _ = stub_reader.read("yes")
    _ = stub_reader.read("no, onboarding is too slow")
    assert stub.engine.loads == 1
    assert len(stub.calls) == 4


def test_a_read_waits_for_the_engine_lock(stub: StubRuntime, stub_reader: Reader):
    held, release, done = threading.Event(), threading.Event(), threading.Event()

    def hold() -> None:
        with claim_engine(stub):  # pyright: ignore[reportArgumentType]
            held.set()
            _ = release.wait(10)

    def read() -> None:
        _ = stub_reader.read("onboarding is too slow")
        done.set()

    holder = threading.Thread(target=hold)
    holder.start()
    assert held.wait(10)
    reader = threading.Thread(target=read)
    reader.start()
    assert not done.wait(0.3)  # another holder of the lock keeps the engine
    release.set()
    assert done.wait(10)
    holder.join()
    reader.join()


def test_reentering_a_claim_for_the_same_runtime_does_not_reload(
    stub: StubRuntime, stub_reader: Reader
):
    with claim_engine(stub):  # pyright: ignore[reportArgumentType]
        assert stub.engine.loads == 2  # the fixture's claim, then this one
        with claim_engine(stub):  # pyright: ignore[reportArgumentType]
            pass
        assert stub_reader.read("onboarding is too slow")[0].unread
        assert stub.engine.loads == 2


def test_a_reader_whose_engine_another_runtime_claimed_raises(stub: StubRuntime):
    """One engine holds one grammar: once another runtime's store is loaded into the engine, a reader of the first
    raises ``StaleGrammar`` (never reading with the other grammar, never reloading its own), before planning."""
    other = StubRuntime()
    other.engine = stub.engine  # two runtimes, one engine
    first = reader_of(stub)
    try:
        assert first.read("onboarding is too slow")[0].unread
        second = reader_of(other)
        try:
            with pytest.raises(StaleGrammar, match="another grammar"):
                _ = first.read("onboarding is too slow")
            assert [r.unread for r in second.read("onboarding is too slow")] == [True]
        finally:
            second.close()
    finally:
        first.close()
    assert [len(runtime.calls) for runtime in (stub, other)] == [1, 1]
    assert stub.engine.loads == 2  # one load per claim, none per read


def test_a_runtime_that_was_never_claimed_raises(stub: StubRuntime):
    reader = Reader(stub, GRAMMAR)  # pyright: ignore[reportArgumentType]
    try:
        with pytest.raises(StaleGrammar):
            _ = reader.read("yes")
    finally:
        reader.close()
    assert stub.calls == []


def test_two_runtimes_over_one_store_read_alike(stub: StubRuntime):
    """The engine holds a store's grammar, so a runtime over the claimed store reads too."""
    again = StubRuntime()
    again.engine, again.store = stub.engine, stub.store
    _ = claimed(stub)
    reader = Reader(again, GRAMMAR)  # pyright: ignore[reportArgumentType]
    try:
        assert reader.read("onboarding is too slow")[0].unread
    finally:
        reader.close()
    assert len(again.calls) == 1


def test_a_claim_inside_a_block_for_another_store_on_the_engine_is_an_error(
    stub: StubRuntime,
):
    other = StubRuntime()
    other.engine = stub.engine
    with claim_engine(stub):  # pyright: ignore[reportArgumentType]
        with pytest.raises(RuntimeError, match="another grammar"):
            with claim_engine(other):  # pyright: ignore[reportArgumentType]
                pass
        with engine_held(stub):  # pyright: ignore[reportArgumentType]
            pass  # the same store's block nests
    assert stub.engine.loads == 1


def test_a_claim_whose_load_fails_leaves_the_engine_nobodys(stub: StubRuntime):
    reader = reader_of(stub)
    try:
        stub.engine.error = RuntimeEngineError("runtime engine is not running")
        with pytest.raises(RuntimeEngineError):
            _ = claimed(stub)
        stub.engine.error = None
        with pytest.raises(StaleGrammar):
            _ = reader.read("onboarding is too slow")
    finally:
        reader.close()


def test_a_plan_that_raises_is_unread_and_logged_without_text(
    caplog: pytest.LogCaptureFixture,
):
    runtime = StubRuntime(error=ValueError("the secret words leaked"))
    with caplog.at_level(logging.WARNING):
        reads = read_with(runtime, "the secret words. yes")
    assert reads == [
        Read("the secret words.", (), None, True),
        Read("yes", (), "yes", False),
    ]
    [record] = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert "ValueError" in record.getMessage()
    assert "secret" not in record.getMessage()


def test_an_engine_failure_raises_engine_unavailable(caplog: pytest.LogCaptureFixture):
    def failed(turn: Turn) -> TurnPlan:
        return unread_plan("stub", turn, [f"runtime engine: answered {turn.text!r}"])

    with caplog.at_level(logging.WARNING), pytest.raises(EngineUnavailable) as raised:
        _ = read_with(StubRuntime(answer=failed), "the secret words are too slow")
    assert "RuntimeEngineError" in str(raised.value)
    assert "secret" not in str(raised.value)
    [record] = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert "RuntimeEngineError" in record.getMessage()
    assert "secret" not in record.getMessage()
    assert (raised.value.__cause__, raised.value.__context__) == (None, None)


def test_an_engine_error_out_of_plan_raises_engine_unavailable():
    runtime = StubRuntime(error=RuntimeEngineError("answered 'the secret words'"))
    with pytest.raises(EngineUnavailable, match="RuntimeEngineError") as raised:
        _ = read_with(runtime, "the secret words are too slow")
    assert "secret" not in str(raised.value)
    assert (raised.value.__cause__, raised.value.__context__) == (None, None)


# -- a statement's argument (``Reader.argument``) on the stub ------------------------------------------------------

#: the statement every stub alternative reads (its words must never reach a message or a log record)
SECRET = "the secret words are open"
NOT_STEP: StepAndArgs = (
    "mark",
    {"kind": "negation", "word": "not", "clause": SECRET, "scope": "open", "rest": "-"},
)


def _path(cxn: str) -> tuple[tuple[str, str], ...]:
    """A made-up path through the statement root (the stub does not check a path against its steps)."""
    return (("", STATEMENT_ROOT), ("s", cxn))


def _statement(*more: StepAndArgs, **options: Any) -> Walk:
    """A walk of ``SECRET`` through the statement root: its statement step, then ``more``."""
    return Walk(("statement", {"text": SECRET}), *more, **options)


def argued(runtime: StubRuntime, words: str = SECRET) -> ArgumentReadings:
    reader = reader_of(runtime)
    try:
        return reader.argument(words)
    finally:
        reader.close()


def test_argument_reads_every_alternative_through_the_statement_root():
    runtime = StubRuntime()
    runtime.alternatives_found = [
        (_statement(), _path("clause")),
        (_statement(NOT_STEP), _path("op.not")),
    ]
    runtime.cut_short = True
    statement = ("statement", {"text": SECRET})
    assert argued(runtime) == ArgumentReadings(
        [
            ((statement,), _path("clause")),
            ((statement, (NOT_STEP[0], dict(NOT_STEP[1]))), _path("op.not")),
        ],
        True,
        False,
    )
    [(turn, through)] = runtime.searched
    assert through == STATEMENT_ROOT
    assert (turn.text, turn.speaker, turn.chat_id) == (SECRET, "person", "interview")
    assert runtime.calls == []  # nothing was planned: the turn's read is not used
    assert runtime.record_standing is False


def test_argument_leaves_out_a_refused_a_spent_and_a_foreign_reading():
    runtime = StubRuntime()
    runtime.alternatives_found = [
        (_statement(NOT_STEP), _path("op.not")),
        # an argument the kernel left None (an earlier tool's result): the step is refused
        (_statement(("mark", {"kind": "negation", "clause": None})), _path("r1")),
        # a tool the reader does not know: refused
        (_statement(("delete", {"text": "x"})), _path("r2")),
        # still waiting after MAX_RESUMES resumes
        (_statement(*[NOT_STEP] * MAX_RESUMES), _path("r3")),
        # a state-change step walks to its end, but is no argument step
        (_statement(("hold", {"about": "it", "text": "open"})), _path("r4")),
        # the control: one step fewer is walked to its end
        (_statement(*[NOT_STEP] * (MAX_RESUMES - 1)), _path("op.many")),
        (_statement(), _path("clause")),
    ]
    found = argued(runtime)
    assert [path for _, path in found.readings] == [
        _path("op.not"),
        _path("op.many"),
        _path("clause"),
    ]
    assert len(found.readings[1][0]) == MAX_RESUMES
    assert (found.cut_short, found.first_left_out) == (False, False)


def test_argument_leaves_out_a_walk_that_raises_and_names_only_its_type(
    caplog: pytest.LogCaptureFixture,
):
    runtime = StubRuntime()
    runtime.alternatives_found = [
        (_statement(NOT_STEP), _path("op.not")),
        (_statement(NOT_STEP, error=ValueError(f"answered {SECRET!r}")), _path("r1")),
        (_statement(), _path("clause")),
    ]
    with caplog.at_level(logging.WARNING):
        found = argued(runtime)
    assert [path for _, path in found.readings] == [_path("op.not"), _path("clause")]
    assert found.first_left_out is False
    [record] = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert "ValueError" in record.getMessage()
    assert "secret" not in record.getMessage()
    assert record.exc_info is None


def test_argument_says_when_the_grammars_first_reading_was_left_out():
    runtime = StubRuntime()
    refused = _statement(("mark", {"kind": "negation", "clause": None}))
    runtime.alternatives_found = [
        (refused, _path("r0")),
        (_statement(NOT_STEP), _path("op.not")),
    ]
    found = argued(runtime)
    assert [path for _, path in found.readings] == [_path("op.not")]
    assert found.first_left_out is True
    # every reading left out, while the kernel found some
    runtime.alternatives_found = [
        (refused, _path("r0")),
        (_statement(NOT_STEP, error=ValueError("x")), _path("r1")),
    ]
    assert argued(runtime) == ArgumentReadings([], False, True)
    # the kernel found none
    runtime.alternatives_found = []
    assert argued(runtime) == ArgumentReadings([], False, False)


def test_argument_an_engine_failure_diagnostic_raises_engine_unavailable(
    caplog: pytest.LogCaptureFixture,
):
    runtime = StubRuntime()
    runtime.alternatives_found = [
        (_statement(), _path("clause")),
        (
            _statement(diagnostics=(f"runtime engine: answered {SECRET!r}",)),
            _path("op.not"),
        ),
    ]
    with caplog.at_level(logging.WARNING), pytest.raises(EngineUnavailable) as raised:
        _ = argued(runtime)
    assert "RuntimeEngineError" in str(raised.value)
    assert "secret" not in str(raised.value)
    [record] = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert "RuntimeEngineError" in record.getMessage()
    assert "secret" not in record.getMessage()
    assert (raised.value.__cause__, raised.value.__context__) == (None, None)


def test_argument_an_engine_error_raises_engine_unavailable_with_no_trace():
    # out of the search
    runtime = StubRuntime()
    runtime.alternatives_error = RuntimeEngineError(f"answered {SECRET!r}")
    with pytest.raises(EngineUnavailable, match="RuntimeEngineError") as raised:
        _ = argued(runtime)
    assert "secret" not in str(raised.value)
    assert (raised.value.__cause__, raised.value.__context__) == (None, None)
    # the line says what was being read: a statement's argument, not a turn
    assert str(raised.value) == (
        "the runtime engine failed (RuntimeEngineError); a statement's argument was not read"
    )
    # out of a resume of one alternative: not a reading left out, the engine failed
    runtime = StubRuntime()
    runtime.alternatives_found = [
        (_statement(), _path("clause")),
        (
            _statement(NOT_STEP, error=RuntimeEngineError(f"answered {SECRET!r}")),
            _path("op.not"),
        ),
    ]
    with pytest.raises(EngineUnavailable, match="RuntimeEngineError") as raised:
        _ = argued(runtime)
    assert "secret" not in str(raised.value)
    assert (raised.value.__cause__, raised.value.__context__) == (None, None)


@pytest.mark.parametrize(
    "error",
    [ValueError(f"answered {SECRET!r}"), KeyError(SECRET), RuntimeError(SECRET)],
)
def test_argument_a_search_that_raises_is_kept_as_a_cut_short_read_and_names_only_its_type(
    error: Exception, caplog: pytest.LogCaptureFixture
):
    """A search that raises anything but the engine's error (the kernel's message can quote the statement) leaves
    ``Reader.argument`` as no reading, cut short, nothing left out: the caller keeps the statement bare as a cut-short
    read is and does not read it again. One WARNING names the type; nothing of the message reaches a log record (its
    message, its exception) or the caller, and the reader reads again after it."""
    runtime = StubRuntime()
    runtime.alternatives_error = error
    with caplog.at_level(logging.DEBUG):
        reader = reader_of(runtime)
        try:
            assert reader.argument(SECRET) == ArgumentReadings([], True, False)
            runtime.alternatives_error = None
            runtime.alternatives_found = [(_statement(), _path("clause"))]
            assert len(reader.argument(SECRET).readings) == 1
        finally:
            reader.close()
    [record] = [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert type(error).__name__ in record.getMessage()
    for r in caplog.records:
        assert (
            "secret" not in r.getMessage() and r.exc_info is None and r.exc_text is None
        )


def test_argument_peels_a_leading_reply_as_read_does():
    """A statement that opens with a reply ("No, it is decentralized") is read without it, peeled by the rule ``read``
    peels by (so "no" is no negation of the statement); its clauses stay spans of the statement's words. A reply alone,
    or a question after one, is not read; "No one ..." opens a statement and is read whole."""
    runtime = StubRuntime()
    runtime.alternatives_found = [(_statement(), _path("clause"))]
    for words in (f"No, {SECRET}", f"Yes, no. {SECRET}", f"no — {SECRET}"):
        found = argued(runtime, words)
        assert len(found.readings) == 1, words
        assert runtime.searched[-1][0].text == SECRET and SECRET in words
    before = len(runtime.searched)
    for words in ("No.", "Yes!", "no, is it open?"):
        assert argued(runtime, words) == ArgumentReadings([], False, False), words
    assert len(runtime.searched) == before
    _ = argued(runtime, "No one owns it")
    assert runtime.searched[-1][0].text == "No one owns it"


def test_a_receipt_names_the_forms_and_the_argument_rows_apart():
    """Spec 2b (the operator's decision of 2026-11-25): a receipt keeps the forms in ``constructions``, as before the
    argument grammar, and the argument file's rows that applied inside a form's slot in ``argument_constructions``,
    told apart by spec id (``argument_rows``: the installed file's row ids). Without the file's ids every name is a
    form's, as before."""
    applied = ("taught.t0", "cx.because", "np-bare", "op.not.mid#v1")
    runtime = StubRuntime(walk=Walk(HOLD_STEP, MARK_STEP, applied=applied))
    reader = Reader(
        claimed(runtime), GRAMMAR, argument_rows=frozenset({"cx.because", "op.not.mid"})
    )  # pyright: ignore[reportArgumentType]
    try:
        [read] = reader.read(TWO_STEPS)
    finally:
        reader.close()
    [effect] = read.effects
    assert effect.receipt.constructions == ("taught.t0", "np-bare")
    assert effect.receipt.argument_constructions == ("cx.because", "op.not.mid#v1")
    [read] = read_with(
        StubRuntime(walk=Walk(HOLD_STEP, MARK_STEP, applied=applied)), TWO_STEPS
    )
    assert (
        read.effects[0].receipt.constructions,
        read.effects[0].receipt.argument_constructions,
    ) == (applied, ())


def test_argument_of_words_the_reader_never_plans_searches_nothing():
    runtime = StubRuntime()
    runtime.alternatives_found = [(_statement(), _path("clause"))]
    long = "it works for me, " * 15 + "and that is all"
    assert len(long) > MAX_PLANNED
    for words in ("is it open?", "?!", "", long):
        assert argued(runtime, words) == ArgumentReadings([], False, False), words
    assert runtime.searched == []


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


def test_the_reader_walks_the_plan_one_step_at_a_time():
    """The kernel pends one tool step at a time (K4). The reader records each pending step's tool and arguments and
    resumes it as committed with the value None, until the plan is answered: the effects are the steps in the order the
    kernel pended them, every one with the sentence's receipt."""
    runtime = StubRuntime(walk=Walk(HOLD_STEP, GROUND_STEP))
    [read] = read_with(runtime, TWO_STEPS)
    assert [(e.tool, e.about, e.text, e.to) for e in read.effects] == [
        ("hold", "onboarding", "too slow", None),
        ("ground", "onboarding", "docs", None),
    ]
    assert {e.receipt.constructions for e in read.effects} == {("taught.t0", "np-bare")}
    [(plan_id, first), (same, second)] = runtime.resumes
    assert same == plan_id
    assert first == [committed(plan_id, 0, *HOLD_STEP)]
    assert second == [committed(plan_id, 1, *GROUND_STEP)]
    # the order is the kernel's: steps pended the other way round read the other way round
    [read] = read_with(StubRuntime(walk=Walk(GROUND_STEP, HOLD_STEP)), TWO_STEPS)
    assert [e.tool for e in read.effects] == ["ground", "hold"]


def test_a_plan_still_waiting_after_max_resumes_is_unread():
    """``MAX_RESUMES`` is 32: a form's steps and the argument steps read inside its slots (one per statement,
    relation and mark)."""
    assert MAX_RESUMES == 32
    over = StubRuntime(walk=Walk(*[HOLD_STEP] * (MAX_RESUMES + 1)))
    assert read_with(over, TWO_STEPS) == [Read(TWO_STEPS, (), None, True)]
    assert len(over.resumes) == MAX_RESUMES
    at = StubRuntime(walk=Walk(*[HOLD_STEP] * MAX_RESUMES))
    [read] = read_with(at, TWO_STEPS)
    assert (len(read.effects), len(at.resumes)) == (MAX_RESUMES, MAX_RESUMES)


#: the argument grammar's steps as the kernel pends them (``argument.ARGUMENT_TOOLS``): no ``about``, no ``text`` for a
#: relation or a mark, and ``-`` for a missing piece
STATEMENT_STEP = (
    "statement",
    {"text": "onboarding is not too slow because of the docs"},
)
MARK_STEP = (
    "mark",
    {
        "kind": "negation",
        "word": "not",
        "clause": "onboarding is not too slow",
        "scope": "too slow",
        "rest": "-",
    },
)
RELATION_STEP = (
    "relation",
    {
        "kind": "reason",
        "word": "because",
        "whole": "it is open because anyone can read it",
        "head": "-",
        "text": "anyone can read it",
    },
)


def test_argument_steps_are_walked_and_are_no_effects():
    """A step of an argument tool is resumed like any other, with string arguments only; the effects are the
    state-change steps alone, in the order the kernel pended them."""
    runtime = StubRuntime(
        walk=Walk(STATEMENT_STEP, HOLD_STEP, MARK_STEP, RELATION_STEP, GROUND_STEP)
    )
    [read] = read_with(runtime, TWO_STEPS)
    assert [(e.tool, e.about, e.text) for e in read.effects] == [
        ("hold", "onboarding", "too slow"),
        ("ground", "onboarding", "docs"),
    ]
    assert (read.reply, read.unread) == (None, False)
    assert [results[0]["tool"] for _, results in runtime.resumes] == [
        "statement",
        "hold",
        "mark",
        "relation",
        "ground",
    ]


def test_a_reading_with_argument_steps_only_is_unread():
    """The statement root read the sentence and no form did: no effect, so unread, with what the grammar noticed."""
    runtime = StubRuntime(walk=Walk(STATEMENT_STEP, MARK_STEP, RELATION_STEP))
    noticed = (Notice("negation", "not"), Notice("reason", "because"))
    assert read_with(runtime, TWO_STEPS) == [Read(TWO_STEPS, (), None, True, noticed)]
    assert len(runtime.resumes) == 3


@pytest.mark.parametrize(
    "step",
    [
        ("mark", {**MARK_STEP[1], "word": None}),
        ("relation", {**RELATION_STEP[1], "text": ["anyone"]}),
        ("statement", {"text": 1}),
    ],
)
def test_an_argument_step_with_an_argument_that_is_not_a_string_ends_the_walk(
    step: StepAndArgs,
):
    runtime = StubRuntime(walk=Walk(HOLD_STEP, step, GROUND_STEP))
    assert read_with(runtime, TWO_STEPS) == [Read(TWO_STEPS, (), None, True)]
    assert len(runtime.resumes) == 1


def test_an_argument_step_needs_neither_about_nor_text_and_may_hold_marks_alone():
    """``-`` (a missing piece) and a blank argument are what an argument step may hold; a state-change step may not."""
    blank = ("mark", {**MARK_STEP[1], "rest": "-", "scope": " "})
    runtime = StubRuntime(walk=Walk(blank, ("relation", RELATION_STEP[1]), HOLD_STEP))
    [read] = read_with(runtime, TWO_STEPS)
    assert [e.tool for e in read.effects] == ["hold"]
    assert read_with(
        StubRuntime(walk=Walk(("hold", {"about": "-", "text": "too slow"}))), TWO_STEPS
    ) == [Read(TWO_STEPS, (), None, True)]


def test_a_step_of_a_tool_neither_a_state_change_nor_an_argument_tool_ends_the_walk():
    """The reader fails closed: a step of a tool it does not know is no effect, and the sentence is unread, as when a
    step is refused; nothing after it is resumed."""
    unknown = ("remember", {"about": "onboarding", "text": "docs"})
    runtime = StubRuntime(walk=Walk(HOLD_STEP, unknown, GROUND_STEP))
    assert read_with(runtime, TWO_STEPS) == [Read(TWO_STEPS, (), None, True)]
    assert [len(results) for _, results in runtime.resumes] == [1]
    # the same steps without it are read
    [read] = read_with(StubRuntime(walk=Walk(HOLD_STEP, GROUND_STEP)), TWO_STEPS)
    assert [e.tool for e in read.effects] == ["hold", "ground"]


def test_the_reader_notices_each_relation_and_mark_once_in_order():
    """``Read.noticed`` holds one ``Notice(kind, word)`` per ``relation`` and ``mark`` step, in the order the kernel
    pended them, without duplicates; a ``statement`` step notices nothing, and the effects are the state-change steps."""
    again = ("mark", {**MARK_STEP[1], "clause": "it is not open", "scope": "open"})
    modal = ("mark", {**MARK_STEP[1], "kind": "modal", "word": "would"})
    runtime = StubRuntime(
        walk=Walk(STATEMENT_STEP, RELATION_STEP, HOLD_STEP, MARK_STEP, again, modal)
    )
    [read] = read_with(runtime, TWO_STEPS)
    assert [e.tool for e in read.effects] == ["hold"] and not read.unread
    assert read.noticed == (
        Notice("reason", "because"),
        Notice("negation", "not"),
        Notice("modal", "would"),
    )
    # a reading with no argument step notices nothing
    [plain] = read_with(StubRuntime(walk=Walk(HOLD_STEP, GROUND_STEP)), TWO_STEPS)
    assert plain.noticed == ()


def test_a_reading_the_reader_cannot_vouch_for_notices_nothing():
    """A reading the engine cut short (not complete), a plan that ended otherwise than answered, or a refused step:
    unread and no notice, as before the argument grammar."""
    for walk in (
        Walk(STATEMENT_STEP, MARK_STEP, complete=False),
        Walk(STATEMENT_STEP, MARK_STEP, last="repair"),
        Walk(MARK_STEP, ("ground", {"about": "onboarding", "text": None})),
        Walk(*[MARK_STEP] * (MAX_RESUMES + 1)),
    ):
        assert read_with(StubRuntime(walk=walk), TWO_STEPS) == [
            Read(TWO_STEPS, (), None, True)
        ]


def test_a_step_the_reader_refuses_ends_the_walk():
    """A step with an argument the kernel left None (an earlier tool's result, which the reader never has) makes the
    sentence unread, and nothing after it is resumed."""
    unbound = ("ground", {"about": "onboarding", "text": None})
    runtime = StubRuntime(walk=Walk(HOLD_STEP, unbound, GROUND_STEP))
    assert read_with(runtime, TWO_STEPS) == [Read(TWO_STEPS, (), None, True)]
    assert [len(results) for _, results in runtime.resumes] == [1]


def test_a_resume_that_raises_is_unread_and_logged_without_text(
    caplog: pytest.LogCaptureFixture,
):
    runtime = StubRuntime(walk=Walk(HOLD_STEP, GROUND_STEP))
    runtime.resume_error = ValueError("the secret words leaked")
    with caplog.at_level(logging.WARNING):
        reads = read_with(runtime, "the secret words. yes")
    assert reads[0] == Read("the secret words.", (), None, True)
    [record] = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert "ValueError" in record.getMessage()
    assert "secret" not in record.getMessage()


def test_a_receipt_is_on_trial_when_a_construction_it_names_is_on_trial():
    def receipt_of(walk: Walk, trial: frozenset[str]) -> Receipt:
        reader = reader_of(StubRuntime(walk=walk), trial=trial)
        try:
            [read] = reader.read(TWO_STEPS)
        finally:
            reader.close()
        receipts = {effect.receipt for effect in read.effects}
        assert len(receipts) == 1  # one receipt per sentence
        return receipts.pop()

    plain = Walk(HOLD_STEP, GROUND_STEP)
    alternate = Walk(HOLD_STEP, GROUND_STEP, applied=("taught.t0#v1", "np-bare"))
    assert receipt_of(plain, frozenset({"taught.t0"})).trial is True
    # an alternate's name maps to its spec id (the kernel's spec_id)
    assert receipt_of(alternate, frozenset({"taught.t0"})).trial is True
    for trial in (frozenset[str](), frozenset({"taught.t1"}), frozenset({"np"})):
        assert receipt_of(plain, trial).trial is False, trial
        assert receipt_of(alternate, trial).trial is False, trial
    # by default nothing is on trial
    [read] = read_with(StubRuntime(walk=plain), TWO_STEPS)
    assert {effect.receipt.trial for effect in read.effects} == {False}


def test_a_link_carries_its_target():
    link = ("link", {**HOLD_ARGS, "to": "pricing"})
    [read] = read_with(
        StubRuntime(walk=Walk(link)), "onboarding is too slow like pricing"
    )
    assert [(e.tool, e.to) for e in read.effects] == [("link", "pricing")]


UNREAD_WALKS: dict[str, Walk] = {
    "an argument the kernel left unbound": Walk(
        HOLD_STEP, ("ground", {"about": "onboarding", "text": None})
    ),
    "a non-string argument": Walk(
        HOLD_STEP, ("ground", {"about": "onboarding", "text": ["docs"]})
    ),
    "an empty argument": Walk(
        HOLD_STEP, ("ground", {"about": "onboarding", "text": "  "})
    ),
    "an empty target": Walk(("link", {**HOLD_ARGS, "to": " "})),
    # K3b's residual: kernel 2.0.2 keeps the final marks out of a slot, but a slot away from them can hold marks alone
    "a text of marks alone": Walk(("ground", {"about": "onboarding", "text": "?"})),
    "a text of a final mark alone": Walk(
        ("ground", {"about": "onboarding", "text": " . "})
    ),
    "an about of marks alone": Walk(("hold", {"about": "?!", "text": "too slow"})),
    "a target of marks alone": Walk(("link", {**HOLD_ARGS, "to": "…"})),
    "a step without an about": Walk(HOLD_STEP, ("note", {"text": "docs"})),
    "a step without a text": Walk(HOLD_STEP, ("tag", {"about": "onboarding"})),
    "an incomplete reading": Walk(HOLD_STEP, GROUND_STEP, complete=False),
    "a plan that ends in a repair": Walk(HOLD_STEP, GROUND_STEP, last="repair"),
    "a plan that waits on no step": Walk(last="needs_tools"),
    "a plan answered without a tool step": Walk(last="answered"),
}


@pytest.mark.parametrize("branch", list(UNREAD_WALKS))
def test_a_plan_the_reader_cannot_vouch_for_is_unread(branch: str):
    runtime = StubRuntime(walk=UNREAD_WALKS[branch])
    assert read_with(runtime, TWO_STEPS) == [Read(TWO_STEPS, (), None, True)]


def test_a_value_with_a_word_among_its_marks_is_read():
    """The control for K3b: only a value of punctuation and whitespace alone is refused."""
    step = ("link", {"about": "(onboarding)", "text": "it's broken!", "to": "-x-"})
    [read] = read_with(StubRuntime(walk=Walk(step)), TWO_STEPS)
    assert [(e.about, e.text, e.to) for e in read.effects] == [
        ("(onboarding)", "it's broken!", "-x-")
    ]


# -- answer forms, without the engine -------------------------------------------------------------------------------

SHORT = "because of the handoffs"
#: an answer form's step: its ``about`` is the literal ``ASKED_ABOUT``
GROUND_ASKED = ("ground", {"about": ASKED_ABOUT, "text": "handoffs"})
HOLD_ASKED = ("hold", {"about": ASKED_ABOUT, "text": "slow"})


#: the stub answer form's spec id: the default walk's root (``taught.t0``)
ANSWER_SPECS = frozenset({"taught.t0"})


def answering(*steps: StepAndArgs) -> StubRuntime:
    """A stub whose one grammar reads every sentence through an answer form (its root is ``taught.t0``, one of
    ``ANSWER_SPECS``) with ``steps`` (by default one ``ground`` about ``ASKED_ABOUT``)."""
    return StubRuntime(walk=Walk(*(steps or (GROUND_ASKED,))))


def read_asked(
    runtime: StubRuntime,
    text: str,
    asked: tuple[str, str] | None,
    answer_specs: frozenset[str] = ANSWER_SPECS,
) -> list[Read]:
    reader = reader_of(runtime, answer_specs)
    try:
        return reader.read(text, asked)
    finally:
        reader.close()


def test_without_asked_an_answer_form_reading_is_unread():
    runtime = answering()
    # the answer form's root read it, its effects gated off: unread
    assert read_asked(runtime, SHORT, None) == [Read(SHORT, (), None, True)]
    assert [turn.text for turn, _ in runtime.calls] == [SHORT]  # planned once


def test_an_asked_about_with_no_words_leaves_an_answer_unread():
    runtime = (
        answering()
    )  # an answer would be about nothing: every effect needs an about
    for blank in ("", "  "):
        assert read_asked(runtime, SHORT, ("reason", blank)) == [
            Read(SHORT, (), None, True)
        ]


def test_an_answer_form_reading_counts_when_asked():
    runtime = answering()
    text = "No, because of the handoffs."
    reply, rest = read_asked(runtime, text, ("reason", "onboarding flow"))
    assert reply == Read("No", (), "no", False)
    receipt = Receipt(("taught.t0", "np-bare"), GRAMMAR, (4, len(text)), "reason")
    assert rest == Read(
        "because of the handoffs.",
        (Effect("ground", "onboarding flow", "handoffs", None, receipt),),
        None,
        False,
    )
    # the sentence as written, planned once on the fixed turn
    assert [(turn.text, window) for turn, window in runtime.calls] == [(SHORT + ".", 0)]
    assert runtime.calls[0][0].speaker == "person"


def test_an_answer_read_by_a_construction_on_trial_carries_it():
    cases = ((frozenset({"taught.t0"}), True), (frozenset[str](), False))
    for trial, expected in cases:
        reader = reader_of(answering(), ANSWER_SPECS, trial)
        try:
            [read] = reader.read(SHORT, ("reason", "onboarding"))
        finally:
            reader.close()
        [effect] = read.effects
        assert effect.receipt.trial is expected


def test_an_answer_for_another_state_stays_unread():
    runtime = answering()
    for asked in (("objection", "onboarding"), ("position", "onboarding")):
        assert read_asked(runtime, SHORT, asked) == [Read(SHORT, (), None, True)]
    assert len(runtime.calls) == 2


def test_an_answer_counts_only_when_every_effect_answers_the_asked_state():
    mixed = answering(GROUND_ASKED, HOLD_ASKED)
    assert read_asked(mixed, SHORT, ("reason", "onboarding")) == [
        Read(SHORT, (), None, True)
    ]
    both = answering(GROUND_ASKED, ("ground", {"about": ASKED_ABOUT, "text": "slow"}))
    [read] = read_asked(both, SHORT, ("reason", "onboarding"))
    assert [(e.tool, e.about, e.text) for e in read.effects] == [
        ("ground", "onboarding", "handoffs"),
        ("ground", "onboarding", "slow"),
    ]


def test_the_answer_gate_reads_the_effects_alone():
    """An argument step inside an answer form's slot answers no state, and the gate never looks at it: the answer
    counts when every state-change step answers the asked state, and stays unread when one does not. What the grammar
    noticed is kept either way: the gate decides what counts, not what the grammar saw in the person's words."""
    inside = answering(RELATION_STEP, GROUND_ASKED, MARK_STEP)
    noticed = (Notice("reason", "because"), Notice("negation", "not"))
    [read] = read_asked(inside, SHORT, ("reason", "onboarding"))
    assert [(e.tool, e.about, e.text) for e in read.effects] == [
        ("ground", "onboarding", "handoffs")
    ]
    assert read.noticed == noticed
    for asked in (None, ("objection", "onboarding")):
        assert read_asked(inside, SHORT, asked) == [
            Read(SHORT, (), None, True, noticed)
        ]
    mixed = answering(MARK_STEP, GROUND_ASKED, HOLD_ASKED)
    assert read_asked(mixed, SHORT, ("reason", "onboarding")) == [
        Read(SHORT, (), None, True, (Notice("negation", "not"),))
    ]


def test_a_reading_through_no_answer_form_is_read_whatever_was_asked():
    """The gate is on the applied root's spec id, never on the literal ``about``: a main form's reading counts as it
    is, asked or not, even when its about is the word "asked"."""
    other = frozenset(
        {"answer.t9"}
    )  # the grammar's answer form is another construction
    runtime = StubRuntime(walk=Walk(HOLD_STEP))
    for asked in (None, ("position", "pricing"), ("reason", "pricing")):
        [read] = read_asked(runtime, TWO_STEPS, asked, other)
        assert [(e.tool, e.about) for e in read.effects] == [("hold", "onboarding")]
    literal = StubRuntime(walk=Walk(("hold", {"about": ASKED_ABOUT, "text": "x"})))
    [read] = read_asked(literal, "asked is too slow", None, other)
    assert [(e.tool, e.about) for e in read.effects] == [("hold", ASKED_ABOUT)]
    # the root is the kernel's spec id, so an answer form read through an alternate is gated as well
    alternate = StubRuntime(walk=Walk(GROUND_ASKED, applied=("taught.t0#v1", "np-the")))
    assert read_asked(alternate, SHORT, None) == [Read(SHORT, (), None, True)]


def test_questions_and_kernel_marks_never_reach_the_grammar():
    runtime = answering()
    text = "Yes. Is it because of the handoffs? ⟦ because of the handoffs"
    reads = read_asked(runtime, text, ("reason", "onboarding"))
    assert [(r.reply, r.unread) for r in reads] == [
        ("yes", False),
        (None, True),
        (None, True),
    ]
    # only the bare reply is planned (for the kernel's reply frame), never walked
    assert [turn.text for turn, _ in runtime.calls] == ["Yes."]
    assert runtime.resumes == []


def test_teaching_an_answer_form_for_a_tool_of_another_state_is_refused(
    stub: StubRuntime,
):
    for form in (
        AnswerForm("because of {Y}", "hold", "reason"),
        AnswerForm("because of {Y}", "no-such-tool", "reason"),
    ):
        forms = [AnswerForm("mostly {Y}", "hold", "position"), form]
        with pytest.raises(ValueError, match="reason"):
            teach_answer_forms(stub, forms)  # pyright: ignore[reportArgumentType]
    assert stub.engine.loads == 0  # refused before anything was taught
    assert stub.store.all() == []


def test_an_answer_form_has_one_slot(stub: StubRuntime):
    for text in ("because of the handoffs", "because of {Y} and {Z}"):
        with pytest.raises(ValueError, match="one slot"):
            teach_answer_forms(stub, [AnswerForm(text, "ground", "reason")])  # pyright: ignore[reportArgumentType]
    assert stub.store.all() == []


def test_an_answer_form_slot_of_another_kind_is_refused(stub: StubRuntime):
    """A slot is ``{Name}``, ``{Name:np}`` or ``{Name:clause}``; any other kind is refused with a fixed sentence before
    anything is taught."""
    for text in ("because of {Y:verb}", "because of {Y:}", "because of {Y:Clause}"):
        with pytest.raises(ValueError, match="a slot is written"):
            teach_answer_forms(stub, [AnswerForm(text, "ground", "reason")])  # pyright: ignore[reportArgumentType]
    assert stub.engine.loads == 0
    assert stub.store.all() == []


def test_a_form_the_kernel_refuses_raises_with_its_problem(stub: StubRuntime):
    with pytest.raises(ValueError, match="no literal with a letter or digit"):
        teach_answer_forms(stub, [AnswerForm("{Y}", "ground", "reason")])  # pyright: ignore[reportArgumentType]
    assert stub.store.all() == []


# -- on the engine ------------------------------------------------------------------------------------------------


def with_because(make_runtime: Any) -> Any:
    """A runtime taught both forms (``make_runtime`` teaches the first)."""
    runtime = make_runtime(CATALOGUE)
    request = TeachRequest([BECAUSE_FORM], BECAUSE_BODY, {}, TEACHER, CHAT)
    draft = teach(runtime.store, runtime.engine, request, registry=runtime.registry)
    assert not draft.problems, draft.problems
    _ = confirm(runtime.store, runtime.engine, draft.draft_id, by=TEACHER)
    return runtime


@pytest.fixture
def two_forms(make_runtime: Any) -> tuple[Any, str, str]:
    """A runtime taught both forms, the spec id of ``{X} is too slow`` and of the ``because of`` form."""
    runtime = make_runtime(CATALOGUE)
    [too_slow] = {s.id for s in runtime.store.live() if s.kind == "taught"}
    request = TeachRequest([BECAUSE_FORM], BECAUSE_BODY, {}, TEACHER, CHAT)
    draft = teach(runtime.store, runtime.engine, request, registry=runtime.registry)
    assert not draft.problems, draft.problems
    _ = confirm(runtime.store, runtime.engine, draft.draft_id, by=TEACHER)
    [because] = {s.id for s in draft.specs}
    return runtime, too_slow, because


@pytest.fixture
def reader(two_forms: tuple[Any, str, str]) -> Iterator[Reader]:
    reader = Reader(two_forms[0], GRAMMAR)
    yield reader
    reader.close()


def _turn(text: str) -> Turn:
    return Turn(text, "person", None, ("person",), "interview", None)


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
    [read] = reader.read(TWO_STEPS)
    first, second = read.effects
    assert [(e.tool, e.about, e.text) for e in read.effects] == [
        ("hold", "onboarding", "too slow"),
        ("ground", "onboarding", "docs"),
    ]
    assert because in {spec_id(n) for n in first.receipt.constructions}
    # the kernel plans one step at a time: its pending step is the first effect, and resumed with that step's
    # result it pends the second
    with engine_held(runtime):
        plan = asyncio.run(runtime.plan(_turn(TWO_STEPS), window=0))
    [step] = plan.tool_steps
    assert (step["tool"], step["args"]) == (
        first.tool,
        {"about": first.about, "text": first.text},
    )
    result = {"step_id": step["step_id"], "tool": step["tool"], "args": step["args"]}
    resumed = asyncio.run(
        runtime.resume(
            plan.plan_id, [{**result, "verdict": "committed", "value": None}]
        )
    )
    [next_step] = resumed.tool_steps
    assert (next_step["tool"], next_step["args"]) == (
        second.tool,
        {"about": second.about, "text": second.text},
    )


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
    assert bare[0][1] is False
    for mark in (".", "!", " .", "!.", "...", "!!"):
        assert _shape(reader.read("onboarding is too slow" + mark)) == bare, mark
    [read] = reader.read("onboarding is too slow!")
    assert read.sentence == "onboarding is too slow!"
    assert read.effects[0].receipt.span == (0, len("onboarding is too slow!"))


@pytest.mark.needs_fcg
def test_a_question_is_not_read_as_a_statement(reader: Reader):
    for text in (
        "onboarding is too slow?",
        "onboarding is too slow?!",
        "onboarding is too slow?.",
        TWO_STEPS + "?",
        TWO_STEPS + "?!",
    ):
        assert reader.read(text) == [Read(text, (), None, True)], text


@pytest.mark.needs_fcg
def test_a_trailing_slot_has_no_mark(reader: Reader):
    for text in (TWO_STEPS + ".", TWO_STEPS + "!"):
        [read] = reader.read(text)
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
def test_a_bare_reply_is_read_by_the_kernel(reader: Reader):
    """A sentence that is only a reply is read by the kernel's base reply rows, alone, with one final mark or with a
    run of them (kernel 2.0.2, K3). A reply word followed by other punctuation alone is what the kernel makes of it:
    since 2.0.2 any trailing punctuation but a question mark is a final mark to it, so "no —" and "yes," are replies
    too. A question is never planned."""
    cases: tuple[tuple[str, Literal["yes", "no"]], ...] = (
        ("yes", "yes"),
        ("No.", "no"),
        ("YES !", "yes"),
        ("no!", "no"),
        ("yes!!", "yes"),
        ("Yes...", "yes"),
        ("no —", "no"),
        ("yes,", "yes"),
    )
    for text, reply in cases:
        expected = Read(text[: len(reply)], (), reply, False)
        assert reader.read(text) == [expected], text
    assert reader.read("No?") == [Read("No?", (), None, True)]


@pytest.mark.needs_fcg
def test_a_repeated_reply_token_is_peeled_again(reader: Reader):
    text = "No, no, onboarding is too slow"
    first, second, rest = reader.read(text)
    assert (first, second) == (Read("No", (), "no", False), Read("no", (), "no", False))
    [effect] = rest.effects
    assert (effect.about, effect.text, effect.receipt.span) == (
        "onboarding",
        "too slow",
        (8, len(text)),
    )


@pytest.mark.needs_fcg
def test_unread_turn(reader: Reader):
    text = "honestly the docs are a mess"
    assert reader.read(text) == [Read(text, (), None, True)]


@pytest.mark.needs_fcg
def test_replay_without_the_construction_is_unread(make_runtime: Any):
    with_form = Reader(with_because(make_runtime), GRAMMAR)
    try:
        [read] = with_form.read(TWO_STEPS)
        assert [e.tool for e in read.effects] == ["hold", "ground"]
    finally:
        with_form.close()
    # made last, so the engine now holds its grammar, which lacks the because form
    without = Reader(make_runtime(CATALOGUE), "another-grammar-hash")
    try:
        assert without.read(TWO_STEPS) == [Read(TWO_STEPS, (), None, True)]
    finally:
        without.close()


@pytest.mark.needs_fcg
def test_a_reader_whose_engine_holds_another_grammar_raises(make_runtime: Any):
    """One engine holds one grammar: once a runtime made later loads its own, a reader of the earlier runtime raises
    ``StaleGrammar`` rather than read with the later grammar, and nothing reloads the earlier one."""
    a = Reader(with_because(make_runtime), GRAMMAR)
    b = Reader(make_runtime(CATALOGUE), "another-grammar-hash")  # B made last
    try:
        with pytest.raises(StaleGrammar):
            _ = a.read(TWO_STEPS)
        assert b.read(TWO_STEPS) == [Read(TWO_STEPS, (), None, True)]
        with pytest.raises(StaleGrammar):
            _ = a.read(TWO_STEPS)
    finally:
        a.close()
        b.close()


@pytest.mark.needs_fcg
def test_a_second_runtime_over_the_same_store_reads_the_same(
    two_forms: tuple[Any, str, str], reader: Reader, interview_engine: Any
):
    runtime = two_forms[0]
    text = (
        "No. Onboarding is too slow because of the docs! honestly the docs are a mess"
    )
    again = Runtime(
        "construction-games-interview",
        interview_engine,
        NoGraph(),
        runtime.registry,
        store=runtime.store,
        lexicon=Lexicon([], QuestionMap.load()),
        cards=runtime.cards,
    )
    replay = Reader(again, GRAMMAR)
    try:
        assert replay.read(text) == reader.read(text)
    finally:
        replay.close()


@pytest.mark.needs_fcg
def test_same_turn_same_receipt(reader: Reader, offline: list[str]):
    text = (
        "No. Onboarding is too slow because of the docs. honestly the docs are a mess"
    )
    first = reader.read(text, ("reason", "onboarding"))
    assert first == reader.read(text, ("reason", "onboarding"))
    assert [r.unread for r in first] == [False, False, True]
    generation = [
        url
        for url in offline
        if urlsplit(url).path.rstrip("/").endswith(guards.CHAT_PATHS)
    ]
    assert generation == []


@pytest.mark.needs_fcg
def test_empty_whitespace_and_oversize_turns(reader: Reader):
    assert reader.read("") == []
    assert reader.read("   ") == []
    run = "x" * 5000
    assert reader.read(run) == [Read(run, (), None, True)]
    oversize = "y" * 210 + " is too slow"
    # a root read it, incomplete (the slot takes at most 200 characters): unread
    assert reader.read(oversize) == [Read(oversize, (), None, True)]


@pytest.mark.needs_fcg
def test_refused_characters_do_not_raise(reader: Reader):
    refused = 'it is (very) slow + "bad" \\ ^'
    assert reader.read(refused) == [Read(refused, (), None, True)]
    for text in ("the ⟦ thing is too slow", "⟦", "onboarding ⟧ is ⟪ too slow"):
        reads = reader.read(text)
        assert reads == [Read(text, (), None, True)], text
        texts = [e.about + e.text for r in reads for e in r.effects]
        assert not any(mark in t for t in texts for mark in "⟦⟧⟪⟫")


@pytest.mark.needs_fcg
def test_reads_leave_standing_unchanged(
    two_forms: tuple[Any, str, str], reader: Reader
):
    runtime = two_forms[0]

    def standing() -> dict[str, Any]:
        return {s.id: s.standing for s in runtime.store.all()}

    before = standing()
    repairs = ("it is too slow", "y" * 210 + " is too slow")
    for text in (*repairs, TWO_STEPS, "honestly no"):
        _ = reader.read(text)
    assert standing() == before
    # the control: the same repair planned with standing on does count a failed use
    runtime.record_standing = True
    with engine_held(runtime):
        assert asyncio.run(runtime.plan(_turn(repairs[0]), window=0)).status == "repair"
    assert standing() != before


class RecordingGraph(NoGraph):
    """The empty graph's memory reader, recording every query it is asked."""

    def __init__(self) -> None:
        self.queries: list[str] = []

    async def rows(self, cypher: str, params: Any) -> list[dict[str, Any]]:
        self.queries.append(cypher)
        return []


@pytest.mark.needs_fcg
def test_a_multi_step_read_writes_no_standing_and_no_memory(interview_engine: Any):
    """The walk resumes every step, and still nothing is written: the store's standing and rows (its writer's nodes)
    are unchanged, and the memory reader is never asked anything."""
    graph, writer = RecordingGraph(), MemoryWriter()
    store = ConstructionStore(writer)
    runtime = Runtime(
        "construction-games-interview",
        interview_engine,
        graph,
        default_registry(parse_catalogue(json.dumps(CATALOGUE).encode(), "c").tools),
        store=store,
        lexicon=Lexicon([], QuestionMap.load()),
    )
    with claim_engine(runtime):
        request = TeachRequest([BECAUSE_FORM], BECAUSE_BODY, {}, TEACHER, CHAT)
        draft = teach(store, interview_engine, request, registry=runtime.registry)
        assert not draft.problems, draft.problems
        _ = confirm(store, interview_engine, draft.draft_id, by=TEACHER)
    standing = {s.id: s.standing for s in store.all()}
    nodes = copy.deepcopy(writer.nodes)
    reader = Reader(runtime, GRAMMAR)
    try:
        [read] = reader.read(TWO_STEPS)
    finally:
        reader.close()
    assert [e.tool for e in read.effects] == ["hold", "ground"]
    assert {s.id: s.standing for s in store.all()} == standing
    assert writer.nodes == nodes
    assert graph.queries == []


@pytest.mark.needs_fcg
def test_read_inside_a_running_event_loop(reader: Reader):
    text = TWO_STEPS + ". yes"

    async def inside() -> list[Read]:
        return reader.read(text)

    outside = reader.read(text)
    assert asyncio.run(inside()) == outside
    assert [len(r.effects) for r in outside] == [2, 0]


# -- answer forms, on the engine ------------------------------------------------------------------------------------

BECAUSE_ANSWER = AnswerForm("because of {Y}", "ground", "reason")


def with_answer(runtime: Any) -> tuple[Any, frozenset[str]]:
    """``runtime`` taught ``because of {Y}`` as an answer for ``reason`` too, and that answer form's spec ids."""
    teach_answer_forms(runtime, [BECAUSE_ANSWER])
    specs = frozenset(
        s.id
        for s in runtime.store.live()
        if s.provenance.get("form") == BECAUSE_ANSWER.text
    )
    assert specs
    return runtime, specs


@pytest.mark.needs_fcg
def test_because_reads_only_when_reason_was_asked(make_runtime: Any):
    runtime, specs = with_answer(make_runtime(CATALOGUE))
    [because] = specs
    reader = Reader(runtime, GRAMMAR, specs)
    try:
        # not asked: the answer form's root read it, gated off (unread)
        assert reader.read(SHORT) == [Read(SHORT, (), None, True)]
        [read] = reader.read(SHORT, ("reason", "onboarding"))
        [effect] = read.effects
        assert (read.sentence, read.reply, read.unread) == (SHORT, None, False)
        assert (effect.tool, effect.about, effect.text, effect.to) == (
            "ground",
            "onboarding",
            "handoffs",
            None,
        )
        receipt = effect.receipt
        assert because in {spec_id(name) for name in receipt.constructions}
        assert (receipt.grammar, receipt.span, receipt.asked) == (
            GRAMMAR,
            (0, len(SHORT)),
            "reason",
        )
        # the reply rule, and the kernel's reading of a final mark, hold for an answer as for any read
        reply, rest = reader.read("No, because of the handoffs.", ("reason", "pricing"))
        assert reply == Read("No", (), "no", False)
        assert [(e.tool, e.about, e.text) for e in rest.effects] == [
            ("ground", "pricing", "handoffs")
        ]
        assert reader.read(SHORT + "?", ("reason", "onboarding")) == [
            Read(SHORT + "?", (), None, True)
        ]
    finally:
        reader.close()
    # the main forms alone do not read it, asked or not
    alone = Reader(make_runtime(CATALOGUE), GRAMMAR)
    try:
        assert alone.read(SHORT, ("reason", "onboarding")) == [
            Read(SHORT, (), None, True)
        ]
    finally:
        alone.close()


@pytest.mark.needs_fcg
def test_an_answer_form_for_another_state_stays_unread(make_runtime: Any):
    runtime, specs = with_answer(make_runtime(CATALOGUE))
    reader = Reader(runtime, GRAMMAR, specs)
    try:
        for asked in (("objection", "onboarding"), ("position", "onboarding")):
            # gated off: unread
            expected = [Read(SHORT, (), None, True)]
            assert reader.read(SHORT, asked) == expected, asked
    finally:
        reader.close()


@pytest.mark.needs_fcg
def test_a_sentence_the_main_grammar_reads_is_not_read_again_as_an_answer(
    make_runtime: Any,
):
    # "{X} is too slow" is a main form: its reading is a position whatever was asked, never an answer about the
    # asked key
    runtime, specs = with_answer(make_runtime(CATALOGUE))
    reader = Reader(runtime, GRAMMAR, specs)
    try:
        [read] = reader.read("onboarding is too slow", ("position", "pricing"))
        assert [(e.tool, e.about, e.text) for e in read.effects] == [
            ("hold", "onboarding", "too slow")
        ]
        assert read.effects[0].receipt.asked == "position"
    finally:
        reader.close()


@pytest.mark.needs_fcg
def test_after_an_answer_the_main_grammar_reads_the_next_turn(make_runtime: Any):
    runtime, specs = with_answer(with_because(make_runtime))
    reader = Reader(runtime, GRAMMAR, specs)
    try:
        [answer] = reader.read(SHORT, ("reason", "onboarding"))
        assert [(e.tool, e.about) for e in answer.effects] == [("ground", "onboarding")]
        # the next turn, asked the same, is read by the main forms
        [read] = reader.read(TWO_STEPS, ("reason", "onboarding"))
        assert [(e.tool, e.about, e.text) for e in read.effects] == [
            ("hold", "onboarding", "too slow"),
            ("ground", "onboarding", "docs"),
        ]
        # and in one turn: the main forms read their sentence, the answer form the other
        both = reader.read(TWO_STEPS + ". " + SHORT, ("reason", "pricing"))
        assert [[(e.tool, e.about) for e in r.effects] for r in both] == [
            [("hold", "onboarding"), ("ground", "onboarding")],
            [("ground", "pricing")],
        ]
    finally:
        reader.close()


@pytest.mark.needs_fcg
def test_an_answer_form_may_write_a_clause_slot(make_runtime: Any):
    """``because {Y:clause}``: the reader reads the slot's name without its kind and teaches the body with ``{Y}``; the
    kernel keeps the clause as written (2.0.2), its determiner and quantifier included."""
    runtime = make_runtime(CATALOGUE)
    form = AnswerForm("because {Y:clause}", "ground", "reason")
    teach_answer_forms(runtime, [form])
    specs = frozenset(
        s.id for s in runtime.store.live() if s.provenance.get("form") == form.text
    )
    assert specs
    reader = Reader(runtime, GRAMMAR, specs)
    try:
        for sentence, text in {
            "because the team is small.": "the team is small",
            "because no one owns it": "no one owns it",
        }.items():
            [read] = reader.read(sentence, ("reason", "onboarding"))
            assert [(e.tool, e.about, e.text) for e in read.effects] == [
                ("ground", "onboarding", text)
            ], sentence
    finally:
        reader.close()


# -- the shipped seed's grammar, the argument grammar installed, on the engine --------------------------------------


@pytest.fixture(scope="module")
def shipped_grammar(interview_engine: Any) -> Grammar:
    """The shipped seed's grammar with the argument file installed (``build_grammar``'s default), built once for this
    module. The tests above claim the engine for runtimes of their own, so ``seed_grammar`` claims it back."""
    return build_grammar(load_seed(SEED_FILE), interview_engine)


@pytest.fixture
def seed_grammar(shipped_grammar: Grammar) -> Grammar:
    """``shipped_grammar``, its store loaded into the engine again (a test before may have loaded another grammar)."""
    with claim_engine(shipped_grammar.runtime):
        pass
    return shipped_grammar


@pytest.fixture
def seed_reader(seed_grammar: Grammar) -> Iterator[Reader]:
    reader = seed_grammar.reader()
    yield reader
    reader.close()


@pytest.fixture
def planned(seed_grammar: Grammar, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The texts handed to ``Runtime.plan`` on the seed grammar's runtime, in order."""
    texts: list[str] = []
    plan = seed_grammar.runtime.plan

    async def recording(turn: Turn, **kwargs: Any) -> TurnPlan:
        texts.append(turn.text)
        return await plan(turn, **kwargs)

    monkeypatch.setattr(seed_grammar.runtime, "plan", recording)
    return texts


@pytest.mark.needs_fcg
def test_a_form_keeps_its_words_and_the_grammar_notices_what_is_inside(
    seed_reader: Reader,
):
    [read] = seed_reader.read(
        "because it only works if people run their own nodes",
        asked=("reason", "ethereum"),
    )
    assert [(e.tool, e.about, e.text) for e in read.effects] == [
        ("ground", "ethereum", "it only works if people run their own nodes")
    ]
    assert Notice("condition", "if") in read.noticed


@pytest.mark.needs_fcg
def test_a_sentence_only_the_statement_root_read_is_unread_with_a_notice(
    seed_reader: Reader,
):
    [read] = seed_reader.read("I think it would not scale.")
    assert read.unread and read.effects == ()
    assert {(n.kind, n.word.lower()) for n in read.noticed} == {
        ("hedge", "i think"),
        ("modal", "would"),
        ("negation", "not"),
    }


@pytest.mark.needs_fcg
def test_an_answer_form_asked_another_state_is_still_unread(seed_reader: Reader):
    text = "because it is open"
    assert seed_reader.read(text, asked=("meaning", "ethereum")) == [
        Read(text, (), None, True)
    ]
    # the control: asked its own state, the answer form reads it
    [read] = seed_reader.read(text, asked=("reason", "ethereum"))
    assert [(e.tool, e.about, e.text) for e in read.effects] == [
        ("ground", "ethereum", "it is open")
    ]


@pytest.mark.needs_fcg
def test_a_bare_reply_is_still_the_kernels(seed_reader: Reader):
    """The kernel's reply rows read a bare reply before the statement root does, with the argument file installed:
    alone, with one final mark, and with any trailing run of punctuation but a question mark (kernel 2.0.2)."""
    cases: tuple[tuple[str, Literal["yes", "no"]], ...] = (
        ("yes", "yes"),
        ("No.", "no"),
        ("yes!!", "yes"),
        ("Yes...", "yes"),
        ("yes,", "yes"),
        ("No —", "no"),
    )
    for text, reply in cases:
        assert seed_reader.read(text) == [Read(text[: len(reply)], (), reply, False)], (
            text
        )


@pytest.mark.needs_fcg
def test_a_long_sentence_is_read_in_pieces(seed_reader: Reader, planned: list[str]):
    reads = seed_reader.read(LONG, asked=("reason", "ethereum"))
    assert len(reads) == 2 and all(len(text) <= MAX_PLANNED for text in planned)
    assert planned and LONG not in planned
    [reason] = reads[0].effects  # the form reads the first piece
    assert reason.tool == "ground" and reason.text.startswith("the fees are too high")
    assert reason.text.endswith("used one before")
    assert reads[1].unread and Notice("negation", "n’t") in reads[1].noticed
    # spans are offsets in the turn, and pieces do not overlap
    assert reason.receipt.span == (0, LONG.index(", the exchanges"))
    assert reason.receipt.span[1] <= LONG.index("the exchanges")


@pytest.mark.needs_fcg
def test_a_piece_with_no_clause_mark_is_unread_and_never_planned(
    seed_reader: Reader, planned: list[str]
):
    reads = seed_reader.read(
        "Because the fees are too high. " + RUN_ON + ". It doesn’t scale.",
        asked=("reason", "ethereum"),
    )
    assert [e.text for e in reads[0].effects] == ["the fees are too high"]
    assert reads[1] == Read(RUN_ON + ".", (), None, True)
    # the run-on sentence was never handed to the kernel: only the two sentences around it were planned
    assert planned == ["Because the fees are too high.", "It doesn’t scale."]
    assert Notice("negation", "n’t") in reads[2].noticed


@pytest.mark.needs_fcg
def test_only_the_first_piece_has_a_reply_peeled(
    seed_reader: Reader, planned: list[str]
):
    reads = seed_reader.read(YES_THEN_NO)
    assert [r.reply for r in reads] == ["yes", None, None]
    assert reads[2].sentence.startswith("no, that is wrong")
    assert planned == [reads[1].sentence, reads[2].sentence]


@pytest.mark.needs_fcg
def test_a_sentence_of_exactly_the_bound_is_planned_whole(
    seed_reader: Reader, planned: list[str]
):
    assert len(AT_BOUND) == MAX_PLANNED
    [read] = seed_reader.read(AT_BOUND, asked=("reason", "ethereum"))
    assert planned == [AT_BOUND]
    # the control: one character more, and it is read in pieces
    over = AT_BOUND.replace("hard.", "harsh.")
    assert len(over) == MAX_PLANNED + 1
    planned.clear()
    assert len(seed_reader.read(over, asked=("reason", "ethereum"))) == 2
    assert len(planned) == 2 and over not in planned


@pytest.mark.needs_fcg
def test_the_reader_s_runtime_reads_one_analysis(seed_grammar: Grammar):
    assert seed_grammar.runtime.analyses == 1
