"""The harness an interviewing agent talks to: it logs each turn before reading it, folds the session, admits or
refuses the agent's fills, and decides the interviewer's next move: a question, then the close. No reading is ever
echoed, checked or judged by a reply, whoever read it (a seed form, a form on trial: ``FRAGILE``; the agent): it is
carried in the next question (``test_recap``). The member check comes after the interview (``test_member_check``).

Every test but the last runs without the engine, on a fake reader built from a dict of invented sentences; the last
(``needs_fcg``) reads through the chat's demonstration grammar on the engine."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from construction_games.interview.agent import TemplateAgent, template_line
from construction_games.interview.harness import (
    Harness,
    HarnessError,
    Move,
    OlderLog,
    Place,
    TurnContext,
    shown_word,
    wording_refused,
)
from construction_games.interview.log import Event, InputLog
from construction_games.interview.policy import (
    CLOSING_LINE,
    FAILED_LINE,
    UNAVAILABLE_LINE,
)
from construction_games.interview.reader import EngineUnavailable
from construction_games.interview.recap import lines, member_check
from construction_games.interview.schema import STATES
from construction_games.interview.state import (
    Effect,
    Fill,
    Notice,
    Read,
    Receipt,
    Refused,
    SessionState,
    fold,
    paired,
)

TOPIC = "decentralization"
PERSON = "p-00000000"
SESSION = "s-test"

MEANING = "Decentralization means nobody owns it."
MEANING_AGAIN = "Again, nobody owns it."
HOLD = "Decentralization is too slow."
TWO_STEPS = "Decentralization is too slow because of the handoffs."
YES_ROLLUPS = "Yes. Rollups are the way forward."
BECAUSE = "Because of the handoffs."
UNREAD = "Honestly it is mostly about trust."
CORRECTION = "No, decentralization is too costly."
NO_SLOW = "No, decentralization is too slow."
MIXED = "Decentralization is too slow. I am not sure why."
REASON_FIRST = "Because of the fees, rollups help, and decentralization is too slow."
FOUR_THINGS = "Well, trust matters, speed matters, cost matters, and reach matters."
REPLY_WORDS = "No, no way. Yes!"
#: read, with notices (spec 2g)
CONDITIONAL = "I think it would only work if fees stay low."
CONDITIONAL_NOTICES = (Notice("hedge", "i think"), Notice("condition", "if"))
#: read by a form on trial (``cxn.test.trial``)
FRAGILE = "Decentralization is too fragile."


def receipt(tool: str, sentence: str, asked: str | None = None) -> Receipt:
    return Receipt((f"cxn.test.{tool}",), "g-test", (0, len(sentence)), asked)


def trial_effect(about: str, text: str, sentence: str, tool: str = "hold") -> Effect:
    """A reading by the form on trial ``cxn.test.trial`` (a position by default)."""
    return Effect(
        tool,
        about,
        text,
        None,
        Receipt(("cxn.test.trial",), "g-test", (0, len(sentence)), None, trial=True),
    )


def effect(tool: str, about: str, text: str, sentence: str) -> Effect:
    return Effect(tool, about, text, None, receipt(tool, sentence))


def read_of(sentence: str, *effects: Effect, reply: Any = None) -> Read:
    return Read(sentence, effects, reply, False)


def reply(word: str) -> Read:
    return Read(word, (), "yes" if word == "yes" else "no", False)


def unread(sentence: str) -> Read:
    return Read(sentence, (), None, True)


def because(asked: tuple[str, str] | None) -> list[Read]:
    """An answer form: read as a reason only when a reason was asked, about what was asked."""
    if asked is None or asked[0] != "reason":
        return [unread(BECAUSE)]
    found = Effect(
        "ground", asked[1], "handoffs", None, receipt("ground", BECAUSE, "reason")
    )
    return [read_of(BECAUSE, found)]


TABLE: dict[str, list[Read] | Callable[[tuple[str, str] | None], list[Read]]] = {
    MEANING: [read_of(MEANING, effect("mean", "it", "nobody owns it", MEANING))],
    HOLD: [read_of(HOLD, effect("hold", "decentralization", "too slow", HOLD))],
    TWO_STEPS: [
        read_of(
            TWO_STEPS,
            effect("hold", "decentralization", "too slow", TWO_STEPS),
            effect("ground", "decentralization", "handoffs", TWO_STEPS),
        )
    ],
    YES_ROLLUPS: [
        reply("yes"),
        read_of(
            "Rollups are the way forward.",
            effect("hold", "rollups", "the way forward", YES_ROLLUPS),
        ),
    ],
    BECAUSE: because,
    CORRECTION: [
        read_of(
            CORRECTION,
            effect("hold", "decentralization", "too costly", CORRECTION),
            reply="no",
        )
    ],
    NO_SLOW: [
        read_of(
            NO_SLOW, effect("hold", "decentralization", "too slow", NO_SLOW), reply="no"
        )
    ],
    MIXED: [
        read_of(
            "Decentralization is too slow.",
            effect("hold", "decentralization", "too slow", MIXED),
        ),
        unread("I am not sure why."),
    ],
    # a reason on rollups (no rollups position: it waits unattached) arrives before a placed position
    REASON_FIRST: [
        read_of(
            REASON_FIRST,
            effect("ground", "rollups", "the fees", REASON_FIRST),
            effect("hold", "decentralization", "too slow", REASON_FIRST),
        )
    ],
    FRAGILE: [
        read_of(FRAGILE, trial_effect("decentralization", "too fragile", FRAGILE))
    ],
    CONDITIONAL: [
        Read(
            CONDITIONAL,
            (
                effect(
                    "hold",
                    "decentralization",
                    "only work if fees stay low",
                    CONDITIONAL,
                ),
            ),
            None,
            False,
            CONDITIONAL_NOTICES,
        )
    ],
    "yes": [reply("yes")],
    "no": [reply("no")],
}


class FakeReader:
    """A reader from ``TABLE``: a text it knows gives its reads, any other one unread sentence. Records each call;
    raises ``EngineUnavailable`` while ``fail`` is set, and ``error`` while it is set; runs ``before`` (if set) on
    every call first."""

    #: the grammar hash a grade is logged with (``Reader.grammar``)
    grammar: str = "g-fake"

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[str, str] | None]] = []
        self.fail: bool = False
        self.error: Exception | None = None
        self.before: Callable[[str], None] | None = None

    def read(self, text: str, asked: tuple[str, str] | None = None) -> list[Read]:
        self.calls.append((text, asked))
        if self.before is not None:
            self.before(text)
        if self.fail:
            raise EngineUnavailable(
                "the runtime engine failed (FakeError); the turn was not read"
            )
        if self.error is not None:
            raise self.error
        found = TABLE.get(text)
        if found is None:
            return [unread(text)]
        return list(found(asked) if callable(found) else found)

    def read_fn(self, text: str, asked: tuple[str, str] | None) -> list[Read]:
        """The same reads as a plain function, for ``fold`` (not recorded, never failing)."""
        found = TABLE.get(text)
        if found is None:
            return [unread(text)]
        return list(found(asked) if callable(found) else found)


#: an agent's proposals for one turn: given the harness and the person's text, it calls ``propose_fill``
Proposer = Callable[[Harness, str], None]


class Session:
    """A harness on a fresh log under ``tmp_path``, with its fake reader."""

    def __init__(
        self,
        tmp_path: Path,
        session: str = SESSION,
        budget: int = 4,
    ) -> None:
        self.reader: FakeReader = FakeReader()
        self.log: InputLog = InputLog(tmp_path / "logs" / f"{session}.jsonl")
        self.session: str = session
        self.harness: Harness = self.new_harness(budget)

    def new_harness(self, budget: int = 4) -> Harness:
        return Harness(
            PERSON,
            TOPIC,
            self.reader,  # pyright: ignore[reportArgumentType]
            self.log,
            session=self.session,
            budget=budget,
        )

    def events(self) -> list[Event]:
        return self.log.events(self.session)

    def exchange(self, *turns: str, propose: Proposer | None = None) -> list[Move]:
        """The moves for ``turns``, one ``turn`` + ``next`` each; between them ``propose`` (if given) may propose
        fills, as an agent would."""
        moves: list[Move] = []
        for text in turns:
            _ = self.harness.turn(text)
            if propose is not None:
                propose(self.harness, text)
            moves.append(self.harness.next())
        return moves

    def opened(self) -> Move:
        _ = self.harness.start()
        return self.harness.next()


@pytest.fixture
def s(tmp_path: Path) -> Session:
    return Session(tmp_path)


def said_seq(s: Session, text: str) -> int:
    return next(e.seq for e in s.events() if e.kind == "said" and e.text == text)


# -- the first move, and no check ------------------------------------------------------------------------------------


def test_first_move_asks_for_the_meaning(s: Session):
    context = s.harness.start()
    assert context == TurnContext(
        fills=[],
        cited=[],
        open=[("meaning", TOPIC)],
        unread=[],
        failed=False,
    )
    assert s.harness.next() == Move("ask", "meaning", TOPIC)
    [asked] = s.events()
    assert (asked.kind, asked.state, asked.about, asked.seq) == (
        "asked",
        "meaning",
        TOPIC,
        1,
    )
    assert (asked.session, asked.person, asked.topic) == (SESSION, PERSON, TOPIC)


def test_no_reading_is_ever_put_back_to_the_person(s: Session):
    """A form on trial reads one turn and the agent reads another: neither reading is checked. Every move before the
    close is a question, nothing but turns, questions and the agent's fill is logged, and both readings stand."""
    moves = [s.opened(), *s.exchange(MEANING, FRAGILE)]
    _ = s.harness.turn(UNREAD)
    added = s.harness.propose_fill("reason", TOPIC, "mostly about trust", "model-a")
    assert isinstance(added, Fill) and added.status == "proposed"
    moves.append(s.harness.next())
    for _ in range(4):
        if moves[-1].kind == "close":
            break
        moves += s.exchange(UNREAD)
    assert [m.kind for m in moves[:-1]] == ["ask"] * (len(moves) - 1)
    assert moves[-1] == Move("close", text=CLOSING_LINE)
    assert {line[3] for line in lines(s.harness.state(), s.events())} == {
        "nobody owns it",
        "too fragile",
        "mostly about trust",
    }
    assert {e.kind for e in s.events()} == {"asked", "said", "agent_fill", "closed"}


def test_a_log_that_holds_a_check_from_an_older_version_is_refused(s: Session):
    """A ``reflected`` event is an older version's check. ``start()`` refuses the session with a fixed message, before
    anything is read or logged; the harness then gives the unavailable close and takes no turn."""
    _ = s.opened()
    _ = s.exchange(MEANING)
    seq = max(e.seq for e in s.events()) + 1
    s.log.append(
        Event(
            "reflected",
            SESSION,
            PERSON,
            TOPIC,
            seq,
            state="meaning",
            about=TOPIC,
            text="nobody owns it",
            turn=2,
        )  # fmt: skip
    )
    logged, calls = s.log.path.read_bytes(), list(s.reader.calls)
    resumed = s.new_harness()
    with pytest.raises(OlderLog) as raised:
        _ = resumed.start()
    assert str(raised.value) == (
        "the session's log holds a check from an older version: it is not continued; start a new session"
    )
    assert resumed.next() == Move("close", text=UNAVAILABLE_LINE)
    with pytest.raises(HarnessError):
        _ = resumed.turn("yes")
    assert s.log.path.read_bytes() == logged and s.reader.calls == calls


def test_a_trial_forms_reading_is_carried_in_the_next_question_like_any_other(
    s: Session,
):
    """A form on trial read the position: the entry is proposed, nothing is said back, and the next question (about
    the reason) carries its words, as it would a seed form's."""
    _ = s.opened()
    _ = s.exchange(MEANING)
    context = s.harness.turn(FRAGILE)
    [entry] = context.fills
    assert (entry.state, entry.text, entry.status, entry.provisional) == (
        "position",
        "too fragile",
        "proposed",
        True,
    )
    assert s.harness.next() == Move("ask", "reason", TOPIC, quote="too fragile")
    asked = s.events()[-1]
    assert (asked.kind, asked.text, asked.turn) == (
        "asked",
        "too fragile",
        said_seq(s, FRAGILE),
    )


def test_a_carried_quote_is_the_entrys_words_without_their_final_marks(s: Session):
    """An entry noted from a whole sentence keeps its full stop. The words a question carries are the entry's words
    without their trailing run of marks, so the place offered, the move, the logged question and the check all hold the
    same words: a wording that ends the quote where the person's sentence ends is not refused."""
    _ = s.opened()
    _ = s.exchange(MEANING)
    _ = s.harness.turn(UNREAD)
    noted = s.harness.propose_fill("position", TOPIC, UNREAD, "model-a")
    assert isinstance(noted, Fill) and noted.text == UNREAD
    words = UNREAD.removesuffix(".")
    assert {place.quote for place in s.harness.places()} == {words}
    move = s.harness.next()
    assert move.quote == words and s.events()[-1].text == words
    assert wording_refused(move, f"When you say “{words}”, why is that?") is None
    assert template_line(move).startswith(f"When you say “{words}”, ")


def test_the_context_lists_new_entries_and_unread_sentences(s: Session):
    _ = s.opened()
    first = s.harness.turn(MIXED)
    assert [(f.state, f.text) for f in first.fills] == [("position", "too slow")]
    assert first.unread == ["I am not sure why."]
    assert first.cited == [] and first.failed is False
    assert first.open == s.harness.state().open()
    _ = s.harness.next()
    second = s.harness.turn("yes")
    # a reply adds no entry, and the entry already listed is not new
    assert second.fills == [] and second.unread == []


def test_the_context_holds_the_sentences_the_grammar_noticed_something_in(s: Session):
    _ = s.opened()
    plain = s.harness.turn(HOLD)
    assert plain.noticed == []
    _ = s.harness.next()
    context = s.harness.turn(CONDITIONAL)
    assert context.noticed == [(CONDITIONAL, CONDITIONAL_NOTICES)]
    assert [(f.state, f.text) for f in context.fills] == [
        ("position", "only work if fees stay low")
    ]
    assert context.unread == [] and context.failed is False


def test_a_failed_turn_has_nothing_noticed(s: Session):
    _ = s.opened()
    s.reader.fail = True
    assert s.harness.turn(CONDITIONAL).noticed == []


def test_nothing_noticed_is_logged(s: Session):
    _ = s.opened()
    _ = s.harness.turn(CONDITIONAL)
    assert "i think" not in repr(s.events())


def test_a_notice_is_shown_in_the_persons_own_writing():
    assert shown_word("I think it would work.", "i think") == "I think"
    assert shown_word("It would work, I guess.", "i think") == "i think"
    assert shown_word("She doesn’t agree.", "n’t") == "n’t"
    assert shown_word("IF fees stay low.", "if") == "IF"
    assert shown_word("life is fine if it works", "if") == "if"
    assert shown_word("Life is fine IF it works", "if") == "IF"


# -- a log that cannot be read, and failures in a row ----------------------------------------------------------------


class FlakyLog(InputLog):
    """An input log whose next ``failures`` reads raise ``OSError``."""

    def __init__(self, path: Path, failures: int = 0) -> None:
        super().__init__(path)
        self.failures: int = failures

    def events(self, session: str | None = None) -> list[Event]:
        if self.failures > 0:
            self.failures -= 1
            raise OSError("the log could not be read")
        return super().events(session)


def _on_flaky_log(s: Session, failures: int) -> tuple[Harness, FlakyLog]:
    log = FlakyLog(s.log.path, failures)
    harness = Harness(
        PERSON,
        TOPIC,
        s.reader,  # pyright: ignore[reportArgumentType]
        log,
        session=SESSION,
    )
    return harness, log


def test_a_log_read_error_in_start_leaves_the_harness_failed(s: Session):
    assert s.opened() == Move(
        "ask", "meaning", TOPIC
    )  # the log ends in an unanswered question
    logged = s.log.path.read_bytes()
    resumed, _ = _on_flaky_log(s, failures=1)
    with pytest.raises(OSError):
        _ = resumed.start()
    assert resumed.next() == Move("failed", text=FAILED_LINE)
    assert s.log.path.read_bytes() == logged


def test_a_log_read_that_keeps_failing_gives_the_failed_move(s: Session):
    _ = s.opened()
    logged = s.log.path.read_bytes()
    resumed, log = _on_flaky_log(s, failures=1000)
    with pytest.raises(OSError):
        _ = resumed.start()
    assert resumed.next() == Move("failed", text=FAILED_LINE)  # does not raise
    with pytest.raises(OSError):
        _ = resumed.turn(MEANING)
    assert resumed.next() == Move("failed", text=FAILED_LINE)
    assert s.log.path.read_bytes() == logged
    assert log.failures > 0


def test_a_log_read_error_in_turn_propose_or_next_leaves_the_harness_failed(s: Session):
    harness, log = _on_flaky_log(s, failures=0)
    _ = harness.start()
    _ = harness.next()
    # turn: the log cannot be read before the turn is logged
    log.failures = 1
    logged = s.log.path.read_bytes()
    with pytest.raises(OSError):
        _ = harness.turn(MEANING)
    assert harness.next() == Move("failed", text=FAILED_LINE)
    assert s.log.path.read_bytes() == logged
    # propose_fill: the turn was read, then the log could not be read again
    _ = harness.turn(UNREAD)
    log.failures = 1
    with pytest.raises(OSError):
        _ = harness.propose_fill("meaning", TOPIC, "mostly about trust", "model-a")
    with pytest.raises(HarnessError):
        _ = harness.propose_fill("meaning", TOPIC, "mostly about trust", "model-a")
    logged = s.log.path.read_bytes()
    assert harness.next() == Move("failed", text=FAILED_LINE)
    assert s.log.path.read_bytes() == logged
    # next: its own read fails; it gives the failed move, appends nothing and does not raise
    _ = harness.turn(HOLD)
    log.failures = 1
    logged = s.log.path.read_bytes()
    assert harness.next() == Move("failed", text=FAILED_LINE)
    assert s.log.path.read_bytes() == logged


def test_failed_turns_are_bounded(s: Session):
    _ = s.opened()
    s.reader.fail = True
    moves = s.exchange("one", "two", "three", "four")
    unavailable = Move("close", text=UNAVAILABLE_LINE)
    assert moves == [Move("failed", text=FAILED_LINE)] * 2 + [unavailable] * 2
    assert [e.kind for e in s.events()] == ["asked"] + ["said", "failed"] * 4
    # a turn read again resets the count
    s.reader.fail = False
    assert s.exchange(UNREAD)[0].kind == "ask"
    s.reader.fail = True
    assert s.exchange("five") == [Move("failed", text=FAILED_LINE)]


# -- a turn the engine could not read --------------------------------------------------------------------------------


def test_turn_is_logged_before_it_is_read(s: Session):
    _ = s.opened()
    before = s.harness.state()
    logged: list[bool] = []
    s.reader.before = lambda text: logged.append(
        any(e.kind == "said" and e.text == text for e in s.events())
    )
    s.reader.fail = True
    context = s.harness.turn(MEANING)
    assert logged == [True]
    assert context == TurnContext(fills=[], cited=[], open=[], unread=[], failed=True)
    assert s.harness.next() == Move("failed", text=FAILED_LINE)
    assert [e.kind for e in s.events()] == ["asked", "said", "failed"]
    assert s.harness.state() == before
    with pytest.raises(HarnessError):
        _ = s.harness.propose_fill("meaning", TOPIC, "nobody owns it", "m")


def test_replay_after_failure_fills_the_state(s: Session):
    _ = s.opened()
    s.reader.fail = True
    _ = s.harness.turn(MEANING)
    _ = s.harness.next()
    replayed = fold(s.events(), s.reader.read_fn, TOPIC)
    assert replayed.current("meaning", TOPIC) is not None
    assert replayed.current("meaning", TOPIC).text == "nobody owns it"  # pyright: ignore[reportOptionalMemberAccess]
    # the harness reads the failed turn again with the next one, and the next question carries its reading
    s.reader.fail = False
    context = s.harness.turn(UNREAD)
    assert [(f.state, f.text) for f in context.fills] == [("meaning", "nobody owns it")]
    assert s.harness.next() == Move("ask", "position", TOPIC, quote="nobody owns it")


def test_an_unexpected_error_in_a_turn_marks_it_failed(s: Session):
    _ = s.opened()
    before = s.harness.state()
    s.reader.error = ValueError("a reader defect")
    with pytest.raises(ValueError):
        _ = s.harness.turn(MEANING)
    assert [e.kind for e in s.events()] == ["asked", "said", "failed"]
    with pytest.raises(HarnessError):
        _ = s.harness.propose_fill("meaning", TOPIC, "nobody owns it", "model-a")
    # no stale move: the failed line, and no event
    assert s.harness.next() == Move("failed", text=FAILED_LINE)
    assert [e.kind for e in s.events()] == ["asked", "said", "failed"]
    assert s.harness.state() == before
    s.reader.error = None
    _ = s.harness.turn(UNREAD)
    assert s.harness.next() == Move("ask", "position", TOPIC, quote="nobody owns it")


def failed_events(s: Session) -> list[Event]:
    return [e for e in s.events() if e.kind == "failed"]


def replayed(s: Session) -> SessionState:
    """The session's log folded from scratch, as a replay folds it."""
    return fold(s.events(), s.reader.read_fn, TOPIC)


def test_a_failed_turn_is_marked_and_answers_nothing(s: Session):
    """A turn that could not be read: a ``failed`` event names the turn (no text), the question stays pending, and
    the turn moves nothing when it is read later, live and on replay."""
    _ = s.opened()
    _ = s.exchange(MEANING)
    s.reader.fail = True
    assert s.exchange("no") == [Move("failed", text=FAILED_LINE)]
    s.reader.fail = False
    no = said_seq(s, "no")
    [marker] = failed_events(s)
    assert (marker.turn, marker.seq) == (no, no + 1)
    assert (marker.text, marker.state, marker.about, marker.span, marker.grade) == (
        (None,) * 5
    )
    pending = paired(s.events())[1]
    assert pending is not None and (pending.kind, pending.text) == (
        "asked",
        "nobody owns it",
    )
    _ = s.exchange(HOLD)  # the failed turn is read now, with the next one
    for state in (s.harness.state(), replayed(s)):
        entry = state.current("meaning", TOPIC)
        assert entry is not None
        assert (entry.status, entry.replied) == ("proposed", None)


def append_turn(s: Session, text: str) -> int:
    """A ``said`` event on the log with nothing after it: the process died before the turn was read."""
    seq = max(e.seq for e in s.events()) + 1
    s.log.append(Event("said", SESSION, PERSON, TOPIC, seq, text=text))
    return seq


def test_a_turn_logged_before_a_crash_is_read_on_resume(s: Session, tmp_path: Path):
    """A crash between the ``said`` append and the move: the resumed harness reads that turn, and its move is the one
    a harness that never stopped gives after the same turns."""
    _ = s.opened()
    _ = s.exchange(MEANING)
    _ = append_turn(s, HOLD)
    resumed = s.new_harness()
    context = resumed.start()
    assert context.failed is False
    assert ("position", "too slow") in [(f.state, f.text) for f in context.fills]
    assert failed_events(s) == []
    control = Session(tmp_path / "control")
    _ = control.opened()
    assert resumed.next() == control.exchange(MEANING, HOLD)[-1]
    assert s.events() == control.events()


def test_a_trailing_turn_that_cannot_be_read_on_resume_is_marked_failed(s: Session):
    _ = s.opened()
    _ = s.exchange(MEANING)
    first = append_turn(s, HOLD)
    s.reader.fail = True
    resumed = s.new_harness()
    assert resumed.start().failed is True
    assert resumed.next() == Move("failed", text=FAILED_LINE)
    [marker] = failed_events(s)
    assert marker.turn == first
    s.reader.fail = False
    _ = resumed.turn(HOLD)  # sent again: it answers the question that stayed pending
    assert s.reader.calls[-1] == (HOLD, ("position", TOPIC))
    assert resumed.next() == Move("ask", "reason", TOPIC, quote="too slow")


def test_resuming_after_a_failed_turn_reissues_the_pending_move(s: Session):
    """The log ends in a failed turn: the question it did not answer is still pending, so the resumed harness gives
    it again, carrying the same words, and appends nothing."""
    _ = s.opened()
    _ = s.exchange(MEANING)
    s.reader.fail = True
    _ = s.exchange(HOLD)
    s.reader.fail = False
    logged = s.events()
    assert logged[-1].kind == "failed"
    resumed = s.new_harness()
    _ = resumed.start()
    assert resumed.next() == Move("ask", "position", TOPIC, quote="nobody owns it")
    assert s.events() == logged


class NoMarkerLog(InputLog):
    """An input log whose next ``refuse`` appends of a ``failed`` event raise ``OSError``."""

    def __init__(self, path: Path) -> None:
        super().__init__(path)
        self.refuse: int = 0

    def append(self, event: Event) -> None:
        if event.kind == "failed" and self.refuse > 0:
            self.refuse -= 1
            raise OSError("the log could not be written")
        super().append(event)


def test_a_marker_that_could_not_be_written_is_written_before_the_next_turn(s: Session):
    log = NoMarkerLog(s.log.path)
    harness = Harness(
        PERSON,
        TOPIC,
        s.reader,  # pyright: ignore[reportArgumentType]
        log,
        session=SESSION,
    )
    _ = harness.start()
    _ = harness.next()
    _ = harness.turn(MEANING)
    assert harness.next().kind == "ask"  # it carries the meaning's words
    s.reader.fail, log.refuse = True, 1
    assert harness.turn("no").failed is True
    assert harness.next() == Move("failed", text=FAILED_LINE)
    assert failed_events(s) == [] and s.events()[-1].kind == "said"
    s.reader.fail = False
    _ = harness.turn("no")
    assert [e.kind for e in s.events()][-3:] == ["said", "failed", "said"]
    first, _ = [e.seq for e in s.events() if e.kind == "said" and e.text == "no"]
    [marker] = failed_events(s)
    assert marker.turn == first


def test_live_and_replay_fold_agree_after_a_failed_turn(s: Session):
    """The live harness, a replay of its log and a harness resumed from it hold the same state: the failed turn's
    "no" moved nothing, and its other words are an ordinary proposed entry."""
    _ = s.opened()
    _ = s.exchange(MEANING, FRAGILE)
    s.reader.fail = True
    _ = s.exchange(CORRECTION)
    s.reader.fail = False
    _ = s.exchange("yes", HOLD)
    live = s.harness.state()
    assert live == replayed(s)
    resumed = s.new_harness()
    _ = resumed.start()
    assert resumed.state() == live
    [fragile] = [f for f in live.entries("position", TOPIC) if f.text == "too fragile"]
    assert (fragile.status, fragile.replied) == ("proposed", None)
    costly = [f for f in live.entries("position", TOPIC) if f.text == "too costly"]
    assert [f.turn for f in costly] == [said_seq(s, CORRECTION)]


def _fills_the_whole_turn(refusals: list[str]) -> Proposer:
    """An agent that proposes every turn, word for word, as a position on "view"; it records each refusal."""

    def propose(harness: Harness, text: str) -> None:
        result = harness.propose_fill("position", "view", text, "model-a")
        if isinstance(result, Refused):
            refusals.append(result.reason)

    return propose


@pytest.mark.parametrize("filling", [False, True], ids=["no-fills", "agent-fills"])
def test_repeated_bare_no_does_not_loop(s: Session, filling: bool):
    refusals: list[str] = []
    propose = _fills_the_whole_turn(refusals) if filling else None
    turns = (MEANING, "no", MEANING, "no", MEANING, "no")
    moves = [s.opened(), *s.exchange(*turns, propose=propose)]
    assert {m.kind for m in moves} == {"ask", "close"}
    asked = [e for e in s.events() if e.kind == "asked"]
    assert len(asked) <= 4
    assert moves[-1] == Move("close", text=CLOSING_LINE)
    if not filling:
        # a "no" judges nothing: the meaning stands and is asked once; the position it left empty is not asked again,
        # and with nothing else open the session closes
        assert Counter((e.state, e.about) for e in asked) == {
            ("meaning", TOPIC): 1,
            ("position", TOPIC): 1,
        }
    else:
        # the agent's fills of the meaning turn are admitted and carried; its fills of each "no" are refused
        assert refusals == ["is_reply"] * 3


def test_a_model_that_fills_every_no_still_reaches_close(tmp_path: Path):
    s = Session(tmp_path)
    answer = "No, not at all."
    count = 0

    def fresh_position(harness: Harness, text: str) -> None:
        nonlocal count
        count += 1
        _ = harness.propose_fill(
            "position", f"subject {count}", "not at all", "model-a"
        )

    moves = [s.opened(), *s.exchange(MEANING, propose=fresh_position)]
    for _ in range(100):
        moves += s.exchange(answer, propose=fresh_position)
        if moves[-1].kind == "close":
            break
    assert moves[-1] == Move("close", text=CLOSING_LINE)
    # the bound is the questions: every fresh position is admitted, none is said back
    kinds = [e.kind for e in s.events()]
    assert kinds.count("asked") <= 4
    assert kinds.count("agent_fill") >= kinds.count("said") - 1
    assert len(moves) <= 1 + 4


# -- the agent's fills -----------------------------------------------------------------------------------------------


def test_propose_fill_accepts_a_verbatim_quote_on_an_open_state(s: Session):
    _ = s.opened()
    context = s.harness.turn(UNREAD)
    assert context.unread == [UNREAD]
    fill = s.harness.propose_fill("meaning", TOPIC, "mostly about trust", "model-a")
    assert isinstance(fill, Fill)
    assert (fill.source, fill.state, fill.text, fill.status, fill.model) == (
        "agent",
        "meaning",
        "mostly about trust",
        "proposed",
        "model-a",
    )
    assert fill.turn == said_seq(s, UNREAD)
    added = s.events()[-1]
    start = UNREAD.index("mostly about trust")
    assert (added.kind, added.state, added.about, added.span, added.model) == (
        "agent_fill",
        "meaning",
        TOPIC,
        (start, start + len("mostly about trust")),
        "model-a",
    )
    assert s.harness.state().current("meaning", TOPIC) == fill
    # the agent's reading is not checked: the next question carries it
    assert s.harness.next() == Move(
        "ask", "position", TOPIC, quote="mostly about trust"
    )


def _refused_without_trace(
    s: Session, refused: Fill | Refused, reason: str, events: list[Event], state: Any
) -> None:
    assert refused == Refused(reason)  # pyright: ignore[reportArgumentType]
    assert s.events() == events
    assert s.harness.state() == state


def test_propose_fill_refuses_a_paraphrase(s: Session):
    _ = s.opened()
    _ = s.harness.turn(UNREAD)
    events, state = s.events(), s.harness.state()
    refused = s.harness.propose_fill("meaning", TOPIC, "it is about trust", "model-a")
    _refused_without_trace(s, refused, "span_not_in_turn", events, state)
    for quote in (
        "",
        "   ",
        "honestly it is mostly about trust",
    ):  # nothing, blank, another case
        again = s.harness.propose_fill("meaning", TOPIC, quote, "model-a")
        _refused_without_trace(s, again, "span_not_in_turn", events, state)


def test_propose_fill_refuses_a_quote_from_an_earlier_turn(s: Session):
    _ = s.opened()
    _ = s.exchange(MEANING)
    _ = s.harness.turn(UNREAD)
    events, state = s.events(), s.harness.state()
    refused = s.harness.propose_fill("meaning", TOPIC, "nobody owns it", "model-a")
    _refused_without_trace(s, refused, "span_not_in_turn", events, state)


def test_propose_fill_refuses_a_closed_state(s: Session):
    _ = s.opened()
    _ = s.harness.turn(UNREAD)
    events, state = s.events(), s.harness.state()
    # no position yet: a reason is not reachable
    refused = s.harness.propose_fill("reason", TOPIC, "mostly about trust", "model-a")
    _refused_without_trace(s, refused, "state_not_open", events, state)
    # no meaning yet: a position is not reachable either, and a state outside the schema never is
    for name in ("position", "mood"):
        again = s.harness.propose_fill(name, TOPIC, "mostly about trust", "model-a")
        _refused_without_trace(s, again, "state_not_open", events, state)


def test_propose_fill_refuses_a_blank_about(s: Session):
    _ = s.opened()
    _ = s.exchange(MEANING, "yes")
    _ = s.harness.turn(UNREAD)
    events, state = s.events(), s.harness.state()
    for about in ("", "  "):
        refused = s.harness.propose_fill(
            "position", about, "mostly about trust", "model-a"
        )
        _refused_without_trace(s, refused, "state_not_open", events, state)
    # the meaning's about is the topic whatever is given
    fill = s.harness.propose_fill("meaning", "", "mostly about trust", "model-a")
    assert isinstance(fill, Fill) and fill.about == TOPIC


def test_propose_fill_of_words_already_held_returns_the_held_entry(s: Session):
    _ = s.opened()
    _ = s.exchange(MEANING)
    held = s.harness.state().current("meaning", TOPIC)
    assert held is not None and held.status == "proposed"
    _ = s.harness.turn(MEANING_AGAIN)
    fill = s.harness.propose_fill("meaning", TOPIC, "nobody owns it", "model-a")
    # logged as an input, but the fold drops a repeat of held words: the held entry is what the words resolve to
    assert s.events()[-1].kind == "agent_fill"
    assert fill == held
    # a seed form's entry: no check; the position (asked once, answered with nothing) is not asked again, and with
    # nothing else open the session closes
    assert s.harness.next() == Move("close", text=CLOSING_LINE)


def test_a_fourth_fill_in_a_turn_is_refused(s: Session):
    _ = s.opened()
    _ = s.harness.turn(FOUR_THINGS)
    # a refused proposal does not count against the limit
    assert s.harness.propose_fill(
        "meaning", TOPIC, "trust is all", "model-a"
    ) == Refused("span_not_in_turn")
    for quote in ("trust matters", "speed matters", "cost matters"):
        assert isinstance(
            s.harness.propose_fill("meaning", TOPIC, quote, "model-a"), Fill
        )
    events, state = s.events(), s.harness.state()
    refused = s.harness.propose_fill("meaning", TOPIC, "reach matters", "model-a")
    _refused_without_trace(s, refused, "turn_limit", events, state)
    assert [e.kind for e in events].count("agent_fill") == 3
    # the limit is per turn
    _ = s.harness.next()
    _ = s.harness.turn(UNREAD)
    assert isinstance(
        s.harness.propose_fill("meaning", TOPIC, "mostly about trust", "model-a"), Fill
    )


def test_a_reply_word_is_not_a_fill(s: Session):
    _ = s.opened()
    _ = s.exchange(MEANING, "yes")
    _ = s.harness.turn(REPLY_WORDS)
    events, state = s.events(), s.harness.state()
    for quote in ("No", "No,", "Yes!", " Yes!", "no"):
        refused = s.harness.propose_fill("position", "view", quote, "model-a")
        _refused_without_trace(s, refused, "is_reply", events, state)
    # words that only begin with a reply word are a fill, and the refusals did not count against the limit
    for quote in ("no way", "no way.", "No, no way"):
        assert isinstance(
            s.harness.propose_fill("position", "view", quote, "model-a"), Fill
        )


def test_propose_fill_after_next_raises(s: Session):
    _ = s.harness.start()
    with pytest.raises(HarnessError):  # after the start, before any turn
        _ = s.harness.propose_fill("meaning", TOPIC, "x", "model-a")
    _ = s.harness.next()
    _ = s.harness.turn(UNREAD)
    _ = s.harness.next()
    events = s.events()
    with pytest.raises(HarnessError) as raised:
        _ = s.harness.propose_fill("meaning", TOPIC, "mostly about trust", "model-a")
    assert "trust" not in str(raised.value)
    assert s.events() == events


def test_next_twice_raises(s: Session):
    with pytest.raises(HarnessError):  # nothing to move on yet
        _ = s.harness.next()
    _ = s.opened()
    with pytest.raises(HarnessError):
        _ = s.harness.next()
    _ = s.harness.turn(UNREAD)
    _ = s.harness.next()
    events = s.events()
    with pytest.raises(HarnessError):
        _ = s.harness.next()
    assert s.events() == events


def test_the_harness_keeps_one_move_per_turn(s: Session):
    _ = s.harness.start()
    with pytest.raises(HarnessError):  # the start is answered by a move first
        _ = s.harness.turn(UNREAD)
    with pytest.raises(HarnessError):  # one start per harness
        _ = s.harness.start()
    _ = s.harness.next()
    _ = s.harness.turn(UNREAD)
    with pytest.raises(
        HarnessError
    ):  # a turn is answered by a move before the next turn
        _ = s.harness.turn(MEANING)
    assert [e.kind for e in s.events()] == ["asked", "said"]


# -- reading once, resuming ------------------------------------------------------------------------------------------


def test_earlier_turns_are_not_read_again(s: Session):
    _ = s.opened()
    _ = s.exchange(TWO_STEPS, YES_ROLLUPS, "yes", "no", BECAUSE)
    _ = s.harness.turn(UNREAD)
    assert isinstance(
        s.harness.propose_fill("meaning", TOPIC, "mostly about trust", "model-a"), Fill
    )
    _ = s.harness.next()
    said = [e for e in s.events() if e.kind == "said"]
    # one read per turn, every later fold, grade and move included
    assert len(s.reader.calls) == len(said)
    assert [text for text, _ in s.reader.calls] == [e.text for e in said]


def test_resuming_a_session_from_its_log(s: Session):
    _ = s.opened()
    _ = s.exchange(MEANING)  # the next question carries its words
    _ = s.harness.turn(HOLD)  # and the harness stopped before its move
    first_events = s.events()
    assert first_events[-1].kind == "said"
    resumed = s.new_harness()
    context = resumed.start()
    assert [(f.state, f.text) for f in context.fills] == [
        ("meaning", "nobody owns it"),
        ("position", "too slow"),
    ]
    # the log ends in a turn: the session goes on from it, and nothing logged before is logged again
    move = resumed.next()
    assert move == Move("ask", "reason", TOPIC, quote="too slow")
    _ = resumed.turn(UNREAD)
    assert resumed.next() == Move("ask", "objection", TOPIC)
    events = s.events()
    assert events[: len(first_events)] == first_events
    assert [e.kind for e in events[len(first_events) :]] == ["asked", "said", "asked"]
    seqs = [e.seq for e in events]
    assert seqs == sorted(set(seqs))


def test_resuming_after_an_unanswered_move_reissues_it(s: Session):
    _ = s.opened()
    _ = s.exchange(MEANING, FRAGILE)  # asked, carrying the reading; never answered
    logged = s.events()
    resumed = s.new_harness()
    _ = resumed.start()
    assert resumed.next() == Move("ask", "reason", TOPIC, quote="too fragile")
    assert s.events() == logged  # nothing appended
    with pytest.raises(HarnessError):
        _ = resumed.next()
    # the person's answer is paired with the original question: it is read at its place
    _ = resumed.turn(BECAUSE)
    entry = resumed.state().current("reason", TOPIC)
    assert entry is not None and entry.text == "handoffs"


def test_resuming_after_an_unanswered_question_reissues_it(tmp_path: Path):
    s = Session(tmp_path)
    assert s.opened() == Move("ask", "meaning", TOPIC)
    logged = s.events()
    resumed = s.new_harness()
    _ = resumed.start()
    assert resumed.next() == Move("ask", "meaning", TOPIC)
    assert s.events() == logged
    _ = resumed.turn(MEANING)
    assert s.reader.calls[-1] == (MEANING, ("meaning", TOPIC))
    assert resumed.next() == Move("ask", "position", TOPIC, quote="nobody owns it")
    # the reissued question was not logged again
    assert [(e.state, e.about) for e in s.events() if e.kind == "asked"] == [
        ("meaning", TOPIC),
        ("position", TOPIC),
    ]


def test_close_is_logged_once_across_a_resume(tmp_path: Path):
    """The closing move logs a ``closed`` event (no words); a resumed closed session gives the close again without
    logging it, and whatever is said after it gets the close, not logged again. (The unavailable close, after failed
    turns, logs nothing: ``test_failed_turns_are_bounded``.)"""
    s = Session(tmp_path, budget=0)
    assert s.opened() == Move("close", text=CLOSING_LINE)
    [closed] = [e for e in s.events() if e.kind == "closed"]
    assert (closed.session, closed.person, closed.topic, closed.seq) == (
        SESSION,
        PERSON,
        TOPIC,
        1,
    )
    assert (closed.text, closed.state, closed.about, closed.turn) == (None,) * 4
    logged = s.events()
    resumed = s.new_harness(budget=0)
    _ = resumed.start()
    assert resumed.next() == Move("close", text=CLOSING_LINE)
    assert s.events() == logged  # given again, not logged again
    # the person speaks after the close: the turn is kept and read, and the move is the close, not logged again
    _ = resumed.turn(MEANING)
    assert resumed.next() == Move("close", text=CLOSING_LINE)
    assert [e.kind for e in s.events()].count("closed") == 1
    entry = resumed.state().current("meaning", TOPIC)
    assert entry is not None and entry.status == "proposed"


# -- the interview only elicits ----------------------------------------------------------------------------------------


def test_a_session_is_questions_then_the_close(s: Session):
    """Through the template interviewer: every line is a question until the budget is used, then the closing line.
    Nothing is put back to the person: no recap, no record of an answer, no grade."""
    agent = TemplateAgent()
    said = [agent.reply(s.harness, None)]
    for text in (MEANING, HOLD, BECAUSE, UNREAD):
        said.append(agent.reply(s.harness, text))
    assert said[-1] == CLOSING_LINE and CLOSING_LINE not in said[:-1]
    assert [e.kind for e in s.events()] == ["asked", "said"] * 4 + ["closed"]


@pytest.mark.parametrize("text", ["no", CORRECTION, NO_SLOW])
def test_a_no_to_a_question_that_carried_the_persons_words_rejects_nothing(
    s: Session, text: str
):
    """A turn after a question that carried a reading is just a turn: its "no" judges nothing."""
    _ = s.opened()
    _ = s.exchange(MEANING, HOLD)  # the reason's question carries "too slow"
    assert s.events()[-1].text == "too slow"
    _ = s.exchange(text)
    held = s.harness.state().fills[("position", TOPIC)]
    assert ("too slow", "proposed") in [(f.text, f.status) for f in held]
    assert {e.kind for e in s.events()} == {"asked", "said"}
    assert fold(s.events(), s.reader.read_fn, TOPIC) == s.harness.state()


def test_the_person_ends_the_session(s: Session):
    _ = s.opened()
    _ = s.exchange(MEANING)
    assert s.harness.end() == Move("close", text=CLOSING_LINE)
    assert [e.kind for e in s.events()] == ["asked", "said", "asked", "closed"]
    logged = s.events()
    assert s.harness.end() == Move("close", text=CLOSING_LINE)  # logged once
    # a closed session asks nothing more, whatever is said
    _ = s.harness.turn(HOLD)
    assert s.harness.places() == []
    assert s.harness.next() == Move("close", text=CLOSING_LINE)
    assert [e.kind for e in s.events()] == [*(e.kind for e in logged), "said"]


def test_ending_while_a_turn_waits_for_its_move_is_refused(s: Session):
    _ = s.harness.start()
    with pytest.raises(HarnessError):
        _ = s.harness.end()
    assert s.events() == []


def test_a_session_goes_on_under_the_grammar_a_later_analysis_gave(s: Session):
    """The interview decides nothing under a grammar, so a session is not tied to the one it began under: the pending
    question is given again and the turns are read with the reader there is."""
    _ = s.opened()
    _ = s.exchange(MEANING)
    logged = s.events()

    class Later(FakeReader):
        grammar: str = "g-later"

    s.reader = Later()
    resumed = s.new_harness()
    _ = resumed.start()
    assert resumed.next() == Move("ask", "position", TOPIC, quote="nobody owns it")
    assert s.events() == logged
    _ = resumed.turn(HOLD)
    assert resumed.next() == Move("ask", "reason", TOPIC, quote="too slow")
    assert [e.grammar for e in s.events() if e.kind == "asked"] == [
        "g-fake",
        "g-fake",
        "g-later",
    ]


# -- the agent chooses where to go, from a map -----------------------------------------------------------------------


def _held_position(s: Session) -> None:
    """The meaning and a position are read, and the position's turn waits for its move: its four children are open."""
    _ = s.opened()
    _ = s.exchange(MEANING)
    _ = s.harness.turn(HOLD)


def test_the_agent_is_offered_at_most_three_places_ranked_as_the_policy_ranks_them(
    s: Session,
):
    """Each place is a state, the key it hangs under and the person's words a question about it would carry. The
    position has four open children: three are offered, the policy's first choice first."""
    _ = s.harness.start()
    assert s.harness.places() == [Place("meaning", TOPIC, None, None)]
    _ = s.harness.next()
    _ = s.exchange(MEANING)
    _ = s.harness.turn(HOLD)
    under = ("position", TOPIC)
    assert s.harness.places() == [
        Place("reason", TOPIC, under, "too slow"),
        Place("objection", TOPIC, under, "too slow"),
        Place("condition", TOPIC, under, "too slow"),
    ]
    assert (
        s.harness.places() == s.harness.places()
    )  # asking what is offered logs nothing
    assert [e.kind for e in s.events()] == ["asked", "said", "asked", "said"]


def test_the_agents_choice_is_asked_and_logged(s: Session):
    """The agent picks the third place: the move is that question, the ``asked`` event names it (with the words it
    carries), and the next turn is read with that state asked, so answer forms are gated by what was asked."""
    _held_position(s)
    assert s.harness.next(choice=2) == Move("ask", "condition", TOPIC, quote="too slow")
    asked = s.events()[-1]
    assert (asked.kind, asked.state, asked.about, asked.text, asked.turn) == (
        "asked",
        "condition",
        TOPIC,
        "too slow",
        said_seq(s, HOLD),
    )
    assert asked.chosen is True
    _ = s.harness.turn(UNREAD)
    assert s.reader.calls[-1] == (UNREAD, ("condition", TOPIC))


def test_a_place_is_asked_once_and_an_entrys_words_are_carried_only_the_first_time(
    s: Session,
):
    """An answer that was not read leaves its place open, and it is not asked again: the next question is about the
    next place. Every child of the position carries the position's words, so only the first question carries them; a
    later one whose words would be the same, from the same turn, carries none (logged with no text and no turn)."""
    _held_position(s)
    assert s.harness.next() == Move("ask", "reason", TOPIC, quote="too slow")
    _ = s.harness.turn(UNREAD)
    assert s.harness.places()[0] == Place("objection", TOPIC, ("position", TOPIC), None)
    assert s.harness.next() == Move("ask", "objection", TOPIC)
    asked = s.events()[-1]
    assert (asked.kind, asked.state, asked.text, asked.turn) == (
        "asked",
        "objection",
        None,
        None,
    )


@pytest.mark.parametrize("choice", [None, 3, 99, -1])
def test_no_choice_or_a_choice_out_of_range_is_the_first_place_and_logged_as_no_choice(
    s: Session, choice: int | None
):
    _held_position(s)
    first = Move("ask", "reason", TOPIC, quote="too slow")
    assert (s.harness.next() if choice is None else s.harness.next(choice)) == first
    asked = s.events()[-1]
    assert (asked.kind, asked.state, asked.chosen) == ("asked", "reason", False)


def test_choosing_the_first_place_is_a_choice(s: Session):
    """The ``asked`` event says whether the place was the agent's choice (``chosen``): True for a place it named, the
    first included; False when it named none or one that was not offered. Read back from the log as written."""
    _held_position(s)
    assert s.harness.next(0) == Move("ask", "reason", TOPIC, quote="too slow")
    assert [e.chosen for e in s.log.events() if e.kind == "asked"] == [
        False,
        False,
        True,
    ]


def test_a_choice_spends_the_budget_like_any_question(tmp_path: Path):
    """Whatever the agent chooses, the session asks ``budget`` questions and then closes."""
    s = Session(tmp_path, budget=3)
    moves = [s.opened(), *s.exchange(MEANING)]
    _ = s.harness.turn(HOLD)
    moves.append(s.harness.next(choice=1))
    _ = s.harness.turn(UNREAD)
    assert s.harness.places() == []  # the three questions are asked: nothing is offered
    moves.append(s.harness.next(choice=1))
    assert [m.kind for m in moves] == ["ask", "ask", "ask", "close"]
    assert [e.state for e in s.events() if e.kind == "asked"] == [
        "meaning",
        "position",
        "objection",
    ]


def test_no_place_is_offered_when_the_move_is_not_a_question(s: Session):
    """Out of turn it raises; after a turn that could not be read, on a resumed pending move and once the session is
    closed, nothing is offered."""
    with pytest.raises(HarnessError):
        _ = s.harness.places()
    _ = s.opened()
    with pytest.raises(HarnessError):
        _ = s.harness.places()
    s.reader.fail = True
    _ = s.harness.turn(MEANING)
    assert s.harness.places() == []
    assert s.harness.next(choice=1) == Move("failed", text=FAILED_LINE)
    s.reader.fail = False
    resumed = (
        s.new_harness()
    )  # the meaning's question is still pending: it is given again, whatever is chosen
    _ = resumed.start()
    assert resumed.places() == []
    assert resumed.next(choice=2) == Move("ask", "meaning", TOPIC)
    ended = Session(s.log.path.parent / "ended", budget=1)
    assert ended.opened().kind == "ask" and ended.exchange(MEANING)[0].kind == "close"
    _ = ended.harness.turn(UNREAD)
    assert ended.harness.places() == []


def test_the_harness_says_how_far_the_person_has_gone_after_the_turns_fills(
    s: Session,
):
    """``coverage()`` is read from the latest fold: per state, filled, thin or untouched. A fill the agent proposes
    this turn is in it at once. The harness holds no seed category and its context no map: the labels and claims of
    the map live with the agent."""
    _ = s.opened()
    _ = s.exchange(MEANING)
    context = s.harness.turn(UNREAD)
    assert not hasattr(context, "map")
    assert list(s.harness.coverage()) == list(STATES)
    assert (s.harness.coverage()["meaning"], s.harness.coverage()["position"]) == (
        "filled",
        "untouched",
    )
    added = s.harness.propose_fill("position", TOPIC, "mostly about trust", "model-a")
    assert isinstance(added, Fill)
    assert s.harness.coverage()["position"] == "thin"
    with pytest.raises(TypeError):
        _ = Harness(
            PERSON,
            TOPIC,
            s.reader,  # pyright: ignore[reportArgumentType]
            s.log,
            categories=[],  # pyright: ignore[reportCallIssue]
        )


# -- cited categories ------------------------------------------------------------------------------------------------


class Cite:
    """Stands in for ``Grammar.cite``: records each fill it is given and answers one category per fill (by its source
    and state) and one every fill shares."""

    def __init__(self) -> None:
        self.given: list[Fill] = []

    def __call__(self, fill: Fill) -> list[str]:
        self.given.append(fill)
        return [f"category of {fill.source} {fill.state}", "shared category"]


def cited_harness(s: Session, cite: Cite) -> Harness:
    return Harness(
        PERSON,
        TOPIC,
        s.reader,  # pyright: ignore[reportArgumentType]
        s.log,
        session=SESSION,
        cited=cite,
    )


def test_cited_lists_the_categories_of_the_turns_new_fills(s: Session):
    cite = Cite()
    harness = cited_harness(s, cite)
    assert harness.start().cited == []
    _ = harness.next()
    context = harness.turn(TWO_STEPS)
    assert cite.given == context.fills and len(context.fills) == 2
    assert context.cited == [
        "category of construction position",
        "shared category",
        "category of construction reason",
    ]
    _ = harness.next()
    # a reply adds no entry, and the entries already listed are not cited again
    assert harness.turn("yes").cited == []
    assert len(cite.given) == 2


def test_an_agent_fill_is_cited_too(s: Session):
    _ = s.opened()
    _ = s.harness.turn(UNREAD)
    fill = s.harness.propose_fill("meaning", TOPIC, "mostly about trust", "a-model")
    assert isinstance(fill, Fill) and fill.source == "agent"
    _ = s.harness.next()
    cite = Cite()
    context = cited_harness(
        s, cite
    ).start()  # a resumed start lists the agent's entry as new
    assert cite.given == context.fills and [f.source for f in context.fills] == [
        "agent"
    ]
    assert context.cited == ["category of agent meaning", "shared category"]


def test_start_cites_the_entries_a_resumed_log_holds(s: Session):
    _ = s.opened()
    _ = s.harness.turn(HOLD)
    _ = s.harness.next()
    assert cited_harness(s, Cite()).start().cited == [
        "category of construction position",
        "shared category",
    ]


def test_without_cited_the_context_cites_nothing(s: Session):
    _ = s.opened()
    assert s.harness.turn(TWO_STEPS).cited == []


# -- on the engine ---------------------------------------------------------------------------------------------------


@pytest.mark.needs_fcg
def test_the_demonstration_grammar_reads_a_meaning_and_an_asked_reason(
    interview_engine: Any, tmp_path: Path
):
    from construction_games.interview.chat import DEMO_SEED
    from construction_games.seed.build import build_grammar

    reader = build_grammar(DEMO_SEED, interview_engine).reader()
    try:
        log = InputLog(tmp_path / "log.jsonl")
        harness = Harness(PERSON, TOPIC, reader, log, budget=3)
        _ = harness.start()
        assert harness.next() == Move("ask", "meaning", TOPIC)
        _ = harness.turn("decentralization means nobody can switch it off")
        meaning = harness.state().current("meaning", TOPIC)
        assert meaning is not None and meaning.receipt is not None
        assert (meaning.text, meaning.source) == (
            "nobody can switch it off",
            "construction",
        )
        # no echo: the next question carries the reading
        assert harness.next() == Move(
            "ask", "position", TOPIC, quote="nobody can switch it off"
        )
        _ = harness.turn("decentralization is too slow")
        assert harness.next() == Move("ask", "reason", TOPIC, quote="too slow")
        context = harness.turn("because of the handoffs")
        assert context.unread == []
        reason = harness.state().current("reason", TOPIC)
        assert reason is not None and reason.receipt is not None
        assert (reason.text, reason.source, reason.receipt.asked) == (
            "handoffs",
            "construction",
            "reason",
        )
        # the three questions are asked: the close, with nothing put back to the person
        assert harness.next() == Move("close", text=CLOSING_LINE)
        assert [line[3] for line in lines(harness.state(), log.events())] == [
            "nobody can switch it off",
            "too slow",
            "handoffs",
        ]
        assert {e.kind for e in log.events()} == {"asked", "said", "closed"}
        # the member check, afterwards, grades the form that read the meaning
        [form] = [
            name for name in meaning.receipt.constructions if name.startswith("means")
        ]
        member_check(log, log.events()[0].session, reader, [], {}, 0)
        graded = [(e.grade, e.constructions) for e in log.events() if e.kind == "graded"]  # fmt: skip
        assert ("elaborated_yes", meaning.receipt.constructions) in graded
        assert form in meaning.receipt.constructions and len(graded) == 3
        # a turn opening with "No" judges nothing in an interview (ledger K11 cannot hurt one): the meaning stands; the
        # position, asked once and answered with nothing read, is not asked again, so the session closes
        again = Harness(PERSON, TOPIC, reader, InputLog(tmp_path / "again.jsonl"))
        _ = again.start()
        _ = again.next()
        _ = again.turn("decentralization means nobody can switch it off")
        assert again.next().quote == "nobody can switch it off"
        _ = again.turn("No one asked me before.")
        assert again.next() == Move("close", text=CLOSING_LINE)
        entry = again.state().current("meaning", TOPIC)
        assert entry is not None and entry.status == "proposed"
        assert {e.kind for e in again._log.events()} == {"asked", "said", "closed"}  # pyright: ignore[reportPrivateUsage]
    finally:
        reader.close()
