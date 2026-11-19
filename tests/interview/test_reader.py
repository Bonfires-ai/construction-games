"""The reader: a turn split into sentences, each read by the runtime grammar into effects with receipts.

Engine tests (``needs_fcg``) run on a runtime taught ``{X} is too slow`` (the conftest's ``make_runtime``) and
``{X} is too slow because of {Y}`` (here); the answer-form tests add a second runtime (the answers) taught
``because of {Y}`` as an answer for ``reason``. All runtimes share one engine; the reader loads its own runtime's grammar
for every turn (``kernel_shims.reading_with``), so a test may read with any runtime it made, in any order; a test that
calls the kernel directly does so inside ``reading_with``. The split rule, the reply rule, the plans the reader refuses
and its failures are tested on a stub runtime (a real store, an engine that only counts loads), without the engine."""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Callable, Iterator
from dataclasses import replace
from typing import Any
from urllib.parse import urlsplit

import pytest
from memory_kernel.runtime.api import Runtime, TurnPlan, unread_plan
from memory_kernel.runtime.api import default_registry
from memory_kernel.runtime.constructions import spec_id
from memory_kernel.runtime.engine import RuntimeEngineError
from memory_kernel.runtime.executor import Turn
from memory_kernel.runtime.lexicon import Lexicon, QuestionMap
from memory_kernel.runtime.program import ToolSpec
from memory_kernel.runtime.store import ConstructionStore
from memory_kernel.runtime.teach import TeachRequest, confirm, teach

from construction_games import guards
from construction_games.interview.kernel_shims import reading_with
from construction_games.interview.reader import (
    ASKED_ABOUT,
    AnswerForm,
    EngineUnavailable,
    Reader,
    split_sentences,
    teach_answer_forms,
)
from construction_games.interview.state import Effect, Read, Receipt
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

    def load(self, cxns: object, *, tiers: object = None) -> None:
        if self.error is not None:
            raise self.error
        self.loads += 1


class StubRuntime:
    """A runtime whose ``plan`` records each call and answers with ``answer(turn)``, unread by default, or raises
    ``error``. Its store is real and empty; its engine is a ``FakeEngine``."""

    def __init__(
        self,
        answer: Callable[[Turn], TurnPlan] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.registry: Any = default_registry(STUB_TOOLS)
        self.store: ConstructionStore = ConstructionStore(MemoryWriter())
        self.engine: FakeEngine = FakeEngine()
        self.record_standing: bool = True
        self.answer: Callable[[Turn], TurnPlan] | None = answer
        self.error: Exception | None = error
        self.calls: list[tuple[Turn, int]] = []

    def start(self) -> None:
        pass

    async def plan(self, turn: Turn, *, window: int = 5, **_: object) -> TurnPlan:
        self.calls.append((turn, window))
        if self.error is not None:
            raise self.error
        if self.answer is not None:
            return self.answer(turn)
        return unread_plan("stub", turn, ["no construction read the turn"])


@pytest.fixture
def stub() -> StubRuntime:
    return StubRuntime()


@pytest.fixture
def stub_reader(stub: StubRuntime) -> Iterator[Reader]:
    reader = Reader(stub, GRAMMAR)  # pyright: ignore[reportArgumentType]
    yield reader
    reader.close()


def read_with(runtime: StubRuntime, text: str) -> list[Read]:
    reader = Reader(runtime, GRAMMAR)  # pyright: ignore[reportArgumentType]
    try:
        return reader.read(text)
    finally:
        reader.close()


HOLD: list[object] = ["hold", "?s1", "?x", "?c"]
GROUND: list[object] = ["ground", "?s2", "?x", "?y"]
HOLD_ARGS = {"about": "onboarding", "text": "too slow"}
VALUES: dict[str, object] = {"?x": "onboarding", "?c": "too slow", "?y": "docs"}


def taught(*calls: list[object], positions: tuple[int, ...] = ()) -> list[list[object]]:
    """A program in the shape teach compiles a body to: a root procedure whose ``seq`` steps (at ``positions``, by
    default 1, 2, …) are one procedure per call, each holding its tool op."""
    program: list[list[object]] = [["procedure", "?t", "taught"]]
    for n, call in enumerate(calls):
        proc = f"?p{n}"
        steps: list[list[object]] = [
            ["seq", "?t", positions[n] if positions else n + 1, proc],
            ["procedure", proc, call[0]],
            ["seq", proc, 1, call[1]],
            list(call),
        ]
        program += steps
    return program


def needs_tools(
    program: list[list[object]],
    *,
    values: dict[str, object] = VALUES,
    pending: list[object] = HOLD,
    args: dict[str, str] = HOLD_ARGS,
    complete: bool = True,
) -> Callable[[Turn], TurnPlan]:
    """An answer for the stub: a complete reading of ``program`` whose execution bound ``values`` and waits on
    ``pending`` (an op of ``program``) with ``args``."""

    def answer(turn: Turn) -> TurnPlan:
        base = unread_plan("stub", turn, [])
        step = {
            "step_id": f"{base.plan_id}:{program.index(pending)}:0",
            "tool": pending[0],
            "args": dict(args),
            "side_effect": True,
            "needs_confirmation": False,
            "actor": "person",
            "checks": [],
        }
        return replace(
            base,
            status="needs_tools",
            program=program,
            memory_results=dict(values),
            tool_steps=[step],
            reading={
                **base.reading,
                "applied": ["taught.t0", "np-bare"],
                "complete": complete,
            },
        )

    return answer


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
    assert stub.engine.loads == 0  # and a turn with nothing to plan loads nothing


def test_a_reply_is_a_whole_token(stub: StubRuntime, stub_reader: Reader):
    for text in ("nothing is too slow", "yesterday it was slow", "nope"):
        assert [r.reply for r in stub_reader.read(text)] == [None]
    assert [turn.text for turn, _ in stub.calls] == [
        "nothing is too slow",
        "yesterday it was slow",
        "nope",
    ]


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
    _ = stub_reader.read("Onboarding is too slow!.  \nthe docs.")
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
    assert stub.engine.loads == 0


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


def test_every_turn_that_plans_loads_the_grammar_once(
    stub: StubRuntime, stub_reader: Reader
):
    _ = stub_reader.read("onboarding is too slow. the docs are too slow")
    assert stub.engine.loads == 1
    _ = stub_reader.read("yes")
    assert stub.engine.loads == 1
    _ = stub_reader.read("no, onboarding is too slow")
    assert stub.engine.loads == 2


def test_a_read_waits_for_the_engine_lock(stub: StubRuntime, stub_reader: Reader):
    held, release, done = threading.Event(), threading.Event(), threading.Event()

    def hold() -> None:
        with reading_with(stub):  # pyright: ignore[reportArgumentType]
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


def test_reentering_for_the_same_runtime_does_not_reload(
    stub: StubRuntime, stub_reader: Reader
):
    with reading_with(stub):  # pyright: ignore[reportArgumentType]
        assert stub.engine.loads == 1
        with reading_with(stub):  # pyright: ignore[reportArgumentType]
            pass
        assert stub_reader.read("onboarding is too slow")[0].unread
        assert stub.engine.loads == 1
    _ = stub_reader.read("onboarding is too slow")
    assert stub.engine.loads == 2  # out of the block, a read loads again


def test_nesting_for_another_runtime_on_the_engine_is_an_error(stub: StubRuntime):
    other = StubRuntime()
    other.engine = stub.engine  # two runtimes, one engine
    reader = Reader(other, GRAMMAR)  # pyright: ignore[reportArgumentType]
    try:
        with reading_with(stub):  # pyright: ignore[reportArgumentType]
            with pytest.raises(RuntimeError, match="another runtime"):
                with reading_with(other):  # pyright: ignore[reportArgumentType]
                    pass
            with pytest.raises(RuntimeError, match="another runtime"):
                _ = reader.read("onboarding is too slow")
        assert other.calls == []
        assert reader.read("onboarding is too slow")[
            0
        ].unread  # once the block ends, it reads
    finally:
        reader.close()
    assert stub.engine.loads == 2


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


def test_an_engine_failure_while_loading_raises_engine_unavailable():
    runtime = StubRuntime()
    runtime.engine.error = RuntimeEngineError(
        "runtime engine is not running: start() it first"
    )
    with pytest.raises(EngineUnavailable, match="RuntimeEngineError") as raised:
        _ = read_with(runtime, "the secret words are too slow")
    assert runtime.calls == []
    assert (raised.value.__cause__, raised.value.__context__) == (None, None)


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


def test_a_taught_program_reads_in_seq_order():
    [read] = read_with(StubRuntime(answer=needs_tools(taught(HOLD, GROUND))), TWO_STEPS)
    assert [(e.tool, e.about, e.text, e.to) for e in read.effects] == [
        ("hold", "onboarding", "too slow", None),
        ("ground", "onboarding", "docs", None),
    ]
    assert read.effects[0].receipt.constructions == ("taught.t0", "np-bare")


def applying(
    names: list[str], answer: Callable[[Turn], TurnPlan]
) -> Callable[[Turn], TurnPlan]:
    """``answer`` with the reading's applied construction names replaced by ``names``."""

    def renamed(turn: Turn) -> TurnPlan:
        plan = answer(turn)
        return replace(plan, reading={**plan.reading, "applied": names})

    return renamed


def test_a_receipt_is_on_trial_when_a_construction_it_names_is_on_trial():
    def receipt_of(
        answer: Callable[[Turn], TurnPlan], trial: frozenset[str]
    ) -> Receipt:
        reader = Reader(StubRuntime(answer=answer), GRAMMAR, trial=trial)  # pyright: ignore[reportArgumentType]
        try:
            [read] = reader.read(TWO_STEPS)
        finally:
            reader.close()
        receipts = {effect.receipt for effect in read.effects}
        assert len(receipts) == 1  # one receipt per sentence
        return receipts.pop()

    plain = needs_tools(taught(HOLD, GROUND))
    alternate = applying(["taught.t0#v1", "np-bare"], plain)
    assert receipt_of(plain, frozenset({"taught.t0"})).trial is True
    # an alternate's name maps to its spec id (the kernel's spec_id)
    assert receipt_of(alternate, frozenset({"taught.t0"})).trial is True
    for trial in (frozenset[str](), frozenset({"taught.t1"}), frozenset({"np"})):
        assert receipt_of(plain, trial).trial is False, trial
        assert receipt_of(alternate, trial).trial is False, trial
    # by default nothing is on trial
    [read] = read_with(StubRuntime(answer=plain), TWO_STEPS)
    assert {effect.receipt.trial for effect in read.effects} == {False}


def test_steps_follow_seq_positions_not_program_order():
    program = taught(GROUND, HOLD, positions=(2, 1))
    [read] = read_with(StubRuntime(answer=needs_tools(program)), TWO_STEPS)
    assert [e.tool for e in read.effects] == ["hold", "ground"]


def test_a_deeper_nested_procedure_reads_in_place():
    program: list[list[object]] = [
        ["procedure", "?r", "outer"],
        ["seq", "?r", 1, "?t"],
        *taught(HOLD, GROUND),
    ]
    [read] = read_with(StubRuntime(answer=needs_tools(program)), TWO_STEPS)
    assert [e.tool for e in read.effects] == ["hold", "ground"]


def test_a_link_carries_its_target():
    link: list[object] = ["link", "?s1", "?x", "?c", "?z"]
    answer = needs_tools(
        taught(link),
        values={**VALUES, "?z": "pricing"},
        pending=link,
        args={**HOLD_ARGS, "to": "pricing"},
    )
    [read] = read_with(
        StubRuntime(answer=answer), "onboarding is too slow like pricing"
    )
    assert [(e.tool, e.to) for e in read.effects] == [("link", "pricing")]


UNREAD_PLANS: dict[str, Callable[[Turn], TurnPlan]] = {
    "a distribute op": needs_tools(
        [*taught(HOLD, GROUND), ["distribute", "?p0", "?x"]]
    ),
    "an arity mismatch": needs_tools(taught(HOLD, ["ground", "?s2", "?x"])),
    "an unbound argument": needs_tools(
        taught(HOLD, GROUND), values={"?x": "onboarding", "?c": "too slow"}
    ),
    "a non-string argument": needs_tools(
        taught(HOLD, GROUND), values={**VALUES, "?y": ["docs"]}
    ),
    "an empty argument": needs_tools(
        taught(HOLD, GROUND), values={**VALUES, "?y": "  "}
    ),
    "an empty about": needs_tools(taught(HOLD, ["note", "?s2", "?y"])),
    "an empty text": needs_tools(taught(HOLD, ["tag", "?s2", "?x"])),
    "a pending step that is not the first": needs_tools(
        taught(HOLD, GROUND),
        pending=GROUND,
        args={"about": "onboarding", "text": "docs"},
    ),
    "a pending step with other arguments": needs_tools(
        taught(HOLD, GROUND), args={"about": "onboarding", "text": "slow"}
    ),
    "a tool op outside any procedure": needs_tools([*taught(HOLD), list(GROUND)]),
    "an incomplete reading": needs_tools(taught(HOLD, GROUND), complete=False),
}


@pytest.mark.parametrize("branch", list(UNREAD_PLANS))
def test_a_plan_the_reader_cannot_vouch_for_is_unread(branch: str):
    runtime = StubRuntime(answer=UNREAD_PLANS[branch])
    assert read_with(runtime, TWO_STEPS) == [Read(TWO_STEPS, (), None, True)]


# -- answer forms, without the engine -------------------------------------------------------------------------------

SHORT = "because of the handoffs"
#: an answer form's step: its ``about`` is the literal ``ASKED_ABOUT``
GROUND_ASKED: list[object] = ["ground", "?s1", "?a", "?y"]
HOLD_ASKED: list[object] = ["hold", "?s2", "?a", "?c"]
ANSWER_VALUES: dict[str, object] = {"?a": ASKED_ABOUT, "?y": "handoffs", "?c": "slow"}
ANSWER_ARGS = {"about": ASKED_ABOUT, "text": "handoffs"}


def answering(*calls: list[object]) -> StubRuntime:
    """An answers stub reading every sentence through ``calls`` (by default one ``ground`` about ``ASKED_ABOUT``)."""
    steps = calls or (GROUND_ASKED,)
    return StubRuntime(
        answer=needs_tools(
            taught(*steps), values=ANSWER_VALUES, pending=steps[0], args=ANSWER_ARGS
        )
    )


def read_answering(
    main: StubRuntime,
    answers: StubRuntime,
    text: str,
    asked: tuple[str, str] | None,
) -> list[Read]:
    reader = Reader(main, GRAMMAR, answers)  # pyright: ignore[reportArgumentType]
    try:
        return reader.read(text, asked)
    finally:
        reader.close()


def test_without_asked_the_answers_are_never_consulted(stub: StubRuntime):
    answers = answering()
    assert read_answering(stub, answers, SHORT, None) == [Read(SHORT, (), None, True)]
    assert answers.calls == []
    assert answers.engine.loads == 0
    assert [turn.text for turn, _ in stub.calls] == [SHORT]


def test_an_asked_about_with_no_words_never_reaches_the_answers(stub: StubRuntime):
    answers = (
        answering()
    )  # an answer would be about nothing: every effect needs an about
    for blank in ("", "  "):
        assert read_answering(stub, answers, SHORT, ("reason", blank)) == [
            Read(SHORT, (), None, True)
        ]
    assert answers.calls == []


def test_an_unread_sentence_is_read_by_the_answers_when_asked(stub: StubRuntime):
    answers = answering()
    text = "No, because of the handoffs."
    reply, rest = read_answering(stub, answers, text, ("reason", "onboarding flow"))
    assert reply == Read("No", (), "no", False)
    receipt = Receipt(("taught.t0", "np-bare"), GRAMMAR, (4, len(text)), "reason")
    assert rest == Read(
        "because of the handoffs.",
        (Effect("ground", "onboarding flow", "handoffs", None, receipt),),
        None,
        False,
    )
    # the same stripped sentence, on the same fixed turn, after the main grammar left it unread
    assert [(turn.text, window) for turn, window in stub.calls] == [(SHORT, 0)]
    assert [(turn.text, window) for turn, window in answers.calls] == [(SHORT, 0)]
    assert answers.calls[0][0].speaker == "person"


def test_an_answer_read_by_a_construction_on_trial_carries_it(stub: StubRuntime):
    cases = ((frozenset({"taught.t0"}), True), (frozenset[str](), False))
    for trial, expected in cases:
        reader = Reader(stub, GRAMMAR, answering(), trial=trial)  # pyright: ignore[reportArgumentType]
        try:
            [read] = reader.read(SHORT, ("reason", "onboarding"))
        finally:
            reader.close()
        [effect] = read.effects
        assert effect.receipt.trial is expected


def test_an_answer_for_another_state_stays_unread(stub: StubRuntime):
    answers = answering()
    for asked in (("objection", "onboarding"), ("position", "onboarding")):
        assert read_answering(stub, answers, SHORT, asked) == [
            Read(SHORT, (), None, True)
        ]
    assert len(answers.calls) == 2


def test_an_answer_counts_only_when_every_effect_answers_the_asked_state(
    stub: StubRuntime,
):
    mixed = answering(GROUND_ASKED, HOLD_ASKED)
    assert read_answering(stub, mixed, SHORT, ("reason", "onboarding")) == [
        Read(SHORT, (), None, True)
    ]
    both = answering(GROUND_ASKED, ["ground", "?s2", "?a", "?c"])
    [read] = read_answering(stub, both, SHORT, ("reason", "onboarding"))
    assert [(e.tool, e.about, e.text) for e in read.effects] == [
        ("ground", "onboarding", "handoffs"),
        ("ground", "onboarding", "slow"),
    ]


def test_a_sentence_the_main_grammar_reads_never_reaches_the_answers():
    main = StubRuntime(answer=needs_tools(taught(HOLD)))
    answers = answering(HOLD_ASKED)
    [read] = read_answering(main, answers, TWO_STEPS, ("position", "pricing"))
    assert [(e.tool, e.about) for e in read.effects] == [("hold", "onboarding")]
    assert answers.calls == []
    assert answers.engine.loads == 0


def test_replies_and_questions_never_reach_the_answers(stub: StubRuntime):
    answers = answering()
    text = "Yes. Is it because of the handoffs? ⟦ because of the handoffs"
    reads = read_answering(stub, answers, text, ("reason", "onboarding"))
    assert [(r.reply, r.unread) for r in reads] == [
        ("yes", False),
        (None, True),
        (None, True),
    ]
    assert answers.calls == []
    assert stub.calls == []


def test_the_answers_block_follows_the_main_block_on_a_shared_engine(
    stub: StubRuntime,
):
    answers = answering()
    answers.engine = stub.engine  # one engine: a nested block would raise
    reader = Reader(stub, GRAMMAR, answers)  # pyright: ignore[reportArgumentType]
    try:
        [read] = reader.read(SHORT, ("reason", "onboarding"))
        assert not read.unread
        assert stub.engine.loads == 2  # the main grammar, then the answers
        _ = reader.read("onboarding is too slow", ("reason", "onboarding"))
        assert (
            stub.engine.loads == 4
        )  # the next turn loads the main grammar again first
    finally:
        reader.close()


def test_the_reader_turns_off_the_answers_standing(stub: StubRuntime):
    answers = answering()
    _ = Reader(stub, GRAMMAR, answers)  # pyright: ignore[reportArgumentType]
    assert answers.record_standing is False


def test_an_engine_failure_in_the_answers_raises_engine_unavailable(
    stub: StubRuntime,
):
    answers = StubRuntime(error=RuntimeEngineError("answered 'the secret words'"))
    with pytest.raises(EngineUnavailable, match="RuntimeEngineError") as raised:
        _ = read_answering(stub, answers, "the secret words", ("reason", "x"))
    assert "secret" not in str(raised.value)
    assert (raised.value.__cause__, raised.value.__context__) == (None, None)
    loading = answering()
    loading.engine.error = RuntimeEngineError("runtime engine is not running")
    with pytest.raises(EngineUnavailable, match="RuntimeEngineError") as raised:
        _ = read_answering(stub, loading, "the secret words", ("reason", "x"))
    assert loading.calls == []
    assert (raised.value.__cause__, raised.value.__context__) == (None, None)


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
    with reading_with(runtime):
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
    taught_both = with_because(make_runtime)
    taught_one = make_runtime(
        CATALOGUE
    )  # started last: the engine holds its grammar until a read loads another
    with_form, without = (
        Reader(taught_both, GRAMMAR),
        Reader(taught_one, "another-grammar-hash"),
    )
    try:
        [read] = with_form.read(TWO_STEPS)
        assert [e.tool for e in read.effects] == ["hold", "ground"]
        assert without.read(TWO_STEPS) == [Read(TWO_STEPS, (), None, True)]
    finally:
        with_form.close()
        without.close()


@pytest.mark.needs_fcg
def test_a_reader_reads_with_its_own_grammar(make_runtime: Any):
    a = Reader(with_because(make_runtime), GRAMMAR)
    b = Reader(make_runtime(CATALOGUE), "another-grammar-hash")  # B started last
    try:
        assert [len(r.effects) for r in a.read(TWO_STEPS)] == [2]
        assert b.read(TWO_STEPS) == [Read(TWO_STEPS, (), None, True)]
        assert [len(r.effects) for r in a.read(TWO_STEPS)] == [2]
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
    with reading_with(runtime):
        assert asyncio.run(runtime.plan(_turn(repairs[0]), window=0)).status == "repair"
    assert standing() != before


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


def answers_runtime(make_runtime: Any) -> Any:
    """A runtime (its own store, on the shared engine) taught ``because of {Y}`` as an answer for ``reason``."""
    answers = make_runtime(CATALOGUE)
    teach_answer_forms(answers, [BECAUSE_ANSWER])
    return answers


@pytest.mark.needs_fcg
def test_because_reads_only_when_reason_was_asked(make_runtime: Any):
    main, answers = make_runtime(CATALOGUE), answers_runtime(make_runtime)
    [because] = {
        s.id
        for s in answers.store.live()
        if s.provenance.get("form") == BECAUSE_ANSWER.text
    }
    reader = Reader(main, GRAMMAR, answers)
    try:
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
        # the reply rule and the final-mark strip hold for an answer as for any read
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
    # the main grammar alone does not read it, asked or not
    alone = Reader(main, GRAMMAR)
    try:
        assert alone.read(SHORT, ("reason", "onboarding")) == [
            Read(SHORT, (), None, True)
        ]
    finally:
        alone.close()


@pytest.mark.needs_fcg
def test_an_answer_form_for_another_state_stays_unread(make_runtime: Any):
    reader = Reader(make_runtime(CATALOGUE), GRAMMAR, answers_runtime(make_runtime))
    try:
        for asked in (("objection", "onboarding"), ("position", "onboarding")):
            assert reader.read(SHORT, asked) == [Read(SHORT, (), None, True)], asked
    finally:
        reader.close()


@pytest.mark.needs_fcg
def test_a_sentence_the_main_grammar_reads_is_not_read_again_as_an_answer(
    make_runtime: Any,
):
    # both runtimes read "{X} is too slow" as a position; read as an answer its about would be the asked one
    reader = Reader(make_runtime(CATALOGUE), GRAMMAR, answers_runtime(make_runtime))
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
    main, answers = with_because(make_runtime), answers_runtime(make_runtime)
    control = Reader(
        answers, GRAMMAR
    )  # the control: the answers' grammar does not read the main sentence
    try:
        assert control.read(TWO_STEPS) == [Read(TWO_STEPS, (), None, True)]
    finally:
        control.close()
    reader = Reader(main, GRAMMAR, answers)
    try:
        [answer] = reader.read(SHORT, ("reason", "onboarding"))
        assert [(e.tool, e.about) for e in answer.effects] == [("ground", "onboarding")]
        # the engine last held the answers' grammar, which has no "{X} is too slow because of {Y}"
        [read] = reader.read(TWO_STEPS, ("reason", "onboarding"))
        assert [(e.tool, e.about, e.text) for e in read.effects] == [
            ("hold", "onboarding", "too slow"),
            ("ground", "onboarding", "docs"),
        ]
        # and in one turn: the main grammar reads its sentence, the answers the one it left unread
        both = reader.read(TWO_STEPS + ". " + SHORT, ("reason", "pricing"))
        assert [[(e.tool, e.about) for e in r.effects] for r in both] == [
            [("hold", "onboarding"), ("ground", "onboarding")],
            [("ground", "pricing")],
        ]
    finally:
        reader.close()
