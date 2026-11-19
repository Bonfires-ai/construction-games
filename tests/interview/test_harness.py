"""The harness an interviewing agent talks to: it logs each turn before reading it, folds the session, grades replies
(to checks, to carried readings, to the recap), admits or refuses the agent's fills, and decides the interviewer's next
move. A seed form's reading is never echoed: it is carried in the next question; checks are for a fill the agent or a
form on trial read (``FRAGILE``, ``TRIAL_FIRST``); ``test_recap`` tests the recap and uptake.

Every test but the last runs without the engine, on a fake reader built from a dict of invented sentences; the last
(``needs_fcg``) reads through the chat's demonstration grammar on the engine."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from construction_games.interview.grade import Standing
from construction_games.interview.harness import (
    Harness,
    HarnessError,
    Move,
    TurnContext,
)
from construction_games.interview.log import Event, InputLog
from construction_games.interview.policy import (
    CLOSING_LINE,
    FAILED_LINE,
    UNAVAILABLE_LINE,
    reflection,
)
from construction_games.interview.reader import EngineUnavailable
from construction_games.interview.state import (
    Effect,
    Fill,
    Read,
    Receipt,
    Refused,
    SessionState,
    fold,
    paired,
    reply_of,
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
#: read by a form on trial (``cxn.test.trial``): its fill gets an explicit check
FRAGILE = "Decentralization is too fragile."
#: as ``REASON_FIRST``, read by forms on trial: a reason on rollups (unattached) arrives before a placed position
TRIAL_FIRST = "Because of the fees, rollups help, and decentralization is too fragile."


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
    TRIAL_FIRST: [
        read_of(
            TRIAL_FIRST,
            trial_effect("rollups", "the fees", TRIAL_FIRST, tool="ground"),
            trial_effect("decentralization", "too fragile", TRIAL_FIRST),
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
    """A harness on a fresh log and standing ledger under ``tmp_path``, with its fake reader."""

    def __init__(
        self,
        tmp_path: Path,
        session: str = SESSION,
        budget: int = 4,
        reflections: int = 12,
    ) -> None:
        self.reader: FakeReader = FakeReader()
        self.log: InputLog = InputLog(tmp_path / "logs" / f"{session}.jsonl")
        self.standing_path: Path = tmp_path / "standing.json"
        self.session: str = session
        self.harness: Harness = self.new_harness(budget, reflections)

    def new_harness(self, budget: int = 4, reflections: int = 12) -> Harness:
        return Harness(
            PERSON,
            TOPIC,
            self.reader,  # pyright: ignore[reportArgumentType]
            self.log,
            Standing(self.standing_path),
            session=self.session,
            budget=budget,
            reflections=reflections,
        )

    def events(self) -> list[Event]:
        return self.log.events(self.session)

    def standing(self) -> Standing:
        return Standing(self.standing_path)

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


# -- the first move and reflections ----------------------------------------------------------------------------------


def test_first_move_asks_for_the_meaning(s: Session):
    context = s.harness.start()
    assert context == TurnContext(
        fills=[], cited=[], open=[("meaning", TOPIC)], unread=[], failed=False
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


def test_move_reflects_own_words(s: Session):
    """A check says the person's own words back exactly (here a form on trial read them)."""
    _ = s.opened()
    context = s.harness.turn(FRAGILE)
    [entry] = context.fills
    assert (entry.state, entry.text, entry.status) == (
        "position",
        "too fragile",
        "proposed",
    )
    assert s.harness.next() == Move(
        "reflect", "position", "decentralization", reflection("too fragile")
    )
    reflected = s.events()[-1]
    assert (
        reflected.kind,
        reflected.state,
        reflected.about,
        reflected.text,
        reflected.turn,
    ) == (
        "reflected",
        "position",
        "decentralization",
        "too fragile",
        said_seq(s, FRAGILE),
    )


def test_reflection_order_follows_arrival(s: Session):
    _ = s.opened()

    def propose(*quotes: str) -> None:
        for quote in quotes:
            assert isinstance(
                s.harness.propose_fill("meaning", TOPIC, quote, "model-a"), Fill
            )

    _ = s.harness.turn(FOUR_THINGS)
    propose("trust matters", "speed matters")
    moves = [s.harness.next()]
    _ = s.harness.turn(UNREAD)
    propose("mostly about trust")
    moves += [s.harness.next(), *s.exchange("yes", "yes")]
    # one turn, two readings: the first to arrive is checked first
    assert moves[0] == Move("reflect", "meaning", TOPIC, reflection("trust matters"))
    # the most recent turn wins over an older entry not yet checked
    assert moves[1] == Move(
        "reflect", "meaning", TOPIC, reflection("mostly about trust")
    )
    # then the older one
    assert moves[2] == Move("reflect", "meaning", TOPIC, reflection("speed matters"))
    assert moves[3].kind == "ask"


def test_reflection_order_is_arrival_not_placement(s: Session):
    _ = s.opened()
    _ = s.exchange(MEANING)
    _ = s.harness.turn(TRIAL_FIRST)
    state = s.harness.state()
    assert [f.text for f in state.unattached] == ["the fees"]
    assert state.current("position", "decentralization") is not None
    # the agent's fill of the same turn arrives after both readings
    assert isinstance(
        s.harness.propose_fill("meaning", TOPIC, "rollups help", "model-a"), Fill
    )
    moves = [s.harness.next(), *s.exchange("yes", "yes")]
    assert [m.text for m in moves] == [
        reflection("the fees"),
        reflection("too fragile"),
        reflection("rollups help"),
    ]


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
        Standing(s.standing_path),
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
    """A "no" in a turn that could not be read: a ``failed`` event names the turn (no text), no grade is logged, the
    question that carried the reading stays pending, and the entry is not reopened when the turn is read later, live
    and on replay."""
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
    _ = s.exchange(
        HOLD
    )  # the failed turn is read now, with the next one (HOLD is uptake)
    assert graded_events(s) == [] and not s.standing_path.exists()
    for state in (s.harness.state(), replayed(s)):
        entry = state.current("meaning", TOPIC)
        assert entry is not None
        assert (entry.status, entry.replied) == ("proposed", None)


@pytest.mark.parametrize(
    ("word", "grade", "names", "status"),
    [
        ("yes", "bare_yes", (), "confirmed"),
        ("no", "rejection", ("cxn.test.trial",), "reopened"),
    ],
)
def test_a_reply_given_again_after_a_failed_turn_is_graded_once(
    s: Session, word: str, grade: str, names: tuple[str, ...], status: str
):
    """The reply turn could not be read, and the person sends it again as the failure line asks: the failed turn
    answered nothing, so the second reply answers the check, is graded (one ``graded`` event) and moves the entry
    once. (Before fix round 4 this test pinned the opposite for "yes": the failed turn's reply confirmed on replay
    with no standing, which let a rejection given the same way go ungraded.)"""
    _ = s.opened()
    _ = s.exchange(MEANING, FRAGILE)
    s.reader.fail = True
    assert s.exchange(word) == [Move("failed", text=FAILED_LINE)]
    s.reader.fail = False
    moves = s.exchange(word)
    first, second = [e.seq for e in s.events() if e.kind == "said" and e.text == word]
    [marker] = failed_events(s)
    assert marker.turn == first
    [logged] = graded_events(s)
    assert (logged.grade, logged.turn, logged.constructions) == (grade, second, names)
    # a yes to a check credits no construction; a no counts against the form on trial
    assert dict(s.standing().tally("cxn.test.trial"))[grade] == len(names)  # pyright: ignore[reportArgumentType]
    for state in (s.harness.state(), replayed(s)):
        [entry] = [
            f for f in state.entries("position", TOPIC) if f.text == "too fragile"
        ]
        assert (entry.status, entry.replied) == (status, second)
    if word == "yes":
        assert moves == [Move("ask", "reason", TOPIC, quote="too fragile")]


def append_turn(s: Session, text: str) -> int:
    """A ``said`` event on the log with nothing after it: the process died before the turn was read."""
    seq = max(e.seq for e in s.events()) + 1
    s.log.append(Event("said", SESSION, PERSON, TOPIC, seq, text=text))
    return seq


def test_a_turn_logged_before_a_crash_is_processed_on_resume(
    s: Session, tmp_path: Path
):
    """A crash between the ``said`` append and the grade: the resumed harness reads that turn and grades its reply
    before it issues anything, once however often the session is resumed."""
    _ = s.opened()
    _ = s.exchange(MEANING)
    no = append_turn(s, "no")
    resumed = s.new_harness()
    assert resumed.start().failed is False
    [logged] = graded_events(s)
    # its record first (what it answered), then its grade
    assert (logged.grade, logged.turn, logged.seq) == ("rejection", no, no + 2)
    assert [e.kind for e in s.events() if e.turn == no] == ["answered", "graded"]
    assert failed_events(s) == []
    [entry] = resumed.state().entries("meaning", TOPIC)
    assert (entry.status, entry.replied) == ("reopened", no)
    again = s.new_harness()  # a crash right after the grade, and another resume
    _ = again.start()
    assert graded_events(s) == [logged]
    # the move is the one a harness that never stopped gives after the same turns
    control = Session(tmp_path / "control")
    _ = control.opened()
    assert again.next() == control.exchange(MEANING, "no")[-1]
    assert [e.kind for e in s.events()] == [e.kind for e in control.events()]
    assert s.standing().tally("cxn.test.mean")["rejection"] == 1


def test_a_trailing_turn_that_cannot_be_read_on_resume_is_marked_failed(s: Session):
    _ = s.opened()
    _ = s.exchange(MEANING)
    first = append_turn(s, "no")
    s.reader.fail = True
    resumed = s.new_harness()
    assert resumed.start().failed is True
    assert resumed.next() == Move("failed", text=FAILED_LINE)
    [marker] = failed_events(s)
    assert marker.turn == first and graded_events(s) == []
    s.reader.fail = False
    _ = resumed.turn("no")
    [logged] = graded_events(s)
    assert (logged.grade, logged.turn) == ("rejection", marker.seq + 1)


def test_resuming_after_a_failed_turn_reissues_the_pending_move(s: Session):
    """The log ends in a failed turn: the question it did not answer is still pending, so the resumed harness gives
    it again, carrying the same words, appends nothing, and the person's "no" to them is graded."""
    _ = s.opened()
    _ = s.exchange(MEANING)
    s.reader.fail = True
    _ = s.exchange("no")
    s.reader.fail = False
    logged = s.events()
    assert logged[-1].kind == "failed"
    resumed = s.new_harness()
    _ = resumed.start()
    assert resumed.next() == Move("ask", "position", TOPIC, quote="nobody owns it")
    assert s.events() == logged
    _ = resumed.turn("no")
    [grade] = graded_events(s)
    assert (grade.grade, grade.turn) == ("rejection", logged[-1].seq + 1)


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
        Standing(s.standing_path),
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
    assert [e.kind for e in s.events()][-5:] == [
        "said",
        "failed",
        "said",
        "answered",
        "graded",
    ]
    first, second = [e.seq for e in s.events() if e.kind == "said" and e.text == "no"]
    [marker] = failed_events(s)
    [logged] = graded_events(s)
    assert (marker.turn, logged.turn, logged.grade) == (first, second, "rejection")


def test_live_and_replay_fold_agree_after_a_failed_turn(s: Session):
    """The live harness, a replay of its log and a harness resumed from it hold the same state: the failed turn's
    "no" moved nothing (the check stayed pending for the "yes"), and its other words are an ordinary proposed entry."""
    _ = s.opened()
    _ = s.exchange(MEANING, FRAGILE)
    s.reader.fail = True
    _ = s.exchange(CORRECTION)
    s.reader.fail = False
    _ = s.exchange("yes", HOLD, "no")
    live = s.harness.state()
    assert live == replayed(s)
    resumed = s.new_harness()
    _ = resumed.start()
    assert resumed.state() == live
    [fragile] = [f for f in live.entries("position", TOPIC) if f.text == "too fragile"]
    assert fragile.status == "confirmed"
    costly = [f for f in live.entries("position", TOPIC) if f.text == "too costly"]
    assert [f.turn for f in costly] == [said_seq(s, CORRECTION)]
    assert [(e.grade, e.turn) for e in graded_events(s)] == [
        ("bare_yes", said_seq(s, "yes")),
        ("rejection", said_seq(s, "no")),
    ]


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
    # a "no" to a recap asks which line is wrong (at most ``MAX_RECAPS`` recaps): the person keeps saying no
    for _ in range(10):
        if moves[-1].kind == "close":
            break
        moves += s.exchange("no", propose=propose)
    reflections = [m.text for m in moves if m.kind == "reflect"]
    assert len(set(reflections)) == len(reflections)
    assert "close" in [m.kind for m in moves]
    asked = [e for e in s.events() if e.kind == "asked"]
    assert len(asked) <= 4
    assert [e.kind for e in s.events()].count("recap") <= 3
    assert moves[-1] == Move("close", text=CLOSING_LINE)
    if not filling:
        # a seed form's reading is never checked: its "no" came to the question that carried it
        assert reflections == []
        assert Counter((e.state, e.about) for e in asked)[("meaning", TOPIC)] == 2
    else:
        # the agent's fill of the first turn is checked once; its fills of "no" are refused, its repeats dropped
        assert reflections == [reflection(MEANING)]
        assert refusals == ["is_reply"] * (3 + len(moves) - 7)


def test_a_model_that_fills_every_no_still_reaches_close(tmp_path: Path):
    s = Session(tmp_path, reflections=12)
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
    reflected = [e for e in s.events() if e.kind == "reflected"]
    # without the bound every fresh position would be reflected, and the "no" answers would never end
    assert len(reflected) == 12
    assert len([e for e in s.events() if e.kind == "asked"]) <= 4
    assert len([e for e in s.events() if e.kind == "agent_fill"]) > 12


def test_reflections_are_budgeted(tmp_path: Path):
    s = Session(tmp_path, reflections=1)
    _ = s.opened()
    moves = s.exchange(TRIAL_FIRST, "yes")
    assert moves[0] == Move("reflect", "reason", "rollups", reflection("the fees"))
    # the position is still proposed and not checked, but the one check is spent: the harness asks instead
    assert moves[1].kind == "ask"
    position = next(f for f in s.harness.state().unattached if f.state == "position")
    assert position.status == "proposed"
    assert [e.kind for e in s.events()].count("reflected") == 1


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
    assert s.harness.next() == Move(
        "reflect", "meaning", TOPIC, reflection("mostly about trust")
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
    # a seed form's entry: no check, and the position (asked once, answered with nothing) is asked again
    assert s.harness.next() == Move("ask", "position", TOPIC, quote="nobody owns it")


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


def test_agent_fill_counts_only_after_yes(s: Session):
    _ = s.opened()
    _ = s.harness.turn(UNREAD)
    _ = s.harness.propose_fill("meaning", TOPIC, "mostly about trust", "model-a")
    assert s.harness.state().status("meaning", TOPIC) == "proposed"
    _ = s.harness.next()
    assert s.harness.state().status("meaning", TOPIC) == "proposed"
    _ = s.harness.turn("yes")
    entry = s.harness.state().current("meaning", TOPIC)
    assert entry is not None
    assert (entry.status, entry.source) == ("confirmed", "agent")


# -- standing --------------------------------------------------------------------------------------------------------


def test_a_yes_records_standing_for_a_construction_read_entry(s: Session):
    """Only a yes at the recap records standing: a yes to the question that carried the reading (uptake) does not."""
    _ = s.opened()
    _ = s.exchange(MEANING, "yes")
    assert not s.standing_path.exists()
    assert s.exchange(HOLD, BECAUSE)[-1].kind == "recap"
    assert not s.standing_path.exists()
    _ = s.exchange("yes")
    standing = s.standing()
    assert standing.tally("cxn.test.mean")["bare_yes"] == 1
    assert standing.people("cxn.test.mean") == {PERSON}
    # a later turn that answers nothing records nothing more
    _ = s.exchange(UNREAD)
    assert s.standing().tally("cxn.test.mean")["bare_yes"] == 1


def test_an_agent_read_entry_records_no_standing(s: Session):
    _ = s.opened()
    _ = s.harness.turn(UNREAD)
    _ = s.harness.propose_fill("meaning", TOPIC, "mostly about trust", "model-a")
    assert s.harness.next().kind == "reflect"
    _ = s.harness.turn("yes")
    assert s.harness.state().status("meaning", TOPIC) == "confirmed"
    assert not s.standing_path.exists()


def test_a_reading_the_agent_also_made_records_no_standing(s: Session):
    """The agent proposes, word for word, what a seed form read: the entry is one (``also_agent``) and gets no check;
    a yes to it at the recap answered the agent's reading as much as the construction's, so no construction is
    credited (``reply_grades``)."""
    _ = s.opened()
    _ = s.harness.turn(MEANING)
    added = s.harness.propose_fill("meaning", TOPIC, "nobody owns it", "model-a")
    assert isinstance(added, Fill) and added.also_agent and added.receipt is not None
    assert s.harness.next() == Move("ask", "position", TOPIC, quote="nobody owns it")
    assert s.exchange(UNREAD, UNREAD)[-1].kind == "recap"
    _ = s.harness.turn("yes")
    assert s.harness.state().status("meaning", TOPIC) == "confirmed"
    assert [(e.grade, e.constructions) for e in graded_events(s)] == [("bare_yes", ())]
    assert not s.standing_path.exists()


def _carry_too_slow(s: Session) -> None:
    _ = s.opened()
    _ = s.exchange(MEANING, HOLD)
    assert s.events()[-1].kind == "asked" and s.events()[-1].text == "too slow"


def test_a_correction_records_a_correction(tmp_path: Path):
    corrected = Session(tmp_path / "corrected")
    _carry_too_slow(corrected)
    _ = corrected.exchange(CORRECTION)
    tally = corrected.standing().tally("cxn.test.hold")
    assert (tally["correction"], tally["rejection"]) == (1, 0)
    # grade is given the carried words: a "no" that repeats them is a rejection, not a correction
    refused = Session(tmp_path / "refused")
    _carry_too_slow(refused)
    _ = refused.exchange(NO_SLOW)
    tally = refused.standing().tally("cxn.test.hold")
    assert (tally["correction"], tally["rejection"]) == (0, 1)


# -- reading once, resuming ------------------------------------------------------------------------------------------


def test_earlier_turns_are_not_read_again(s: Session):
    _ = s.opened()
    _ = s.exchange(TWO_STEPS, YES_ROLLUPS, "yes", "no", BECAUSE)
    _ = s.harness.turn(UNREAD)
    assert isinstance(
        s.harness.propose_fill("meaning", TOPIC, "mostly about trust", "model-a"), Fill
    )
    assert s.harness.next().kind == "reflect"
    said = [e for e in s.events() if e.kind == "said"]
    # one read per turn, every later fold, grade and move included
    assert len(s.reader.calls) == len(said)
    assert [text for text, _ in s.reader.calls] == [e.text for e in said]


def test_resuming_a_session_from_its_log(s: Session):
    _ = s.opened()
    _ = s.exchange(MEANING)  # the next question carries its words
    _ = s.harness.turn(
        UNREAD
    )  # answered with no reply (its record says so), and the harness stopped before its move
    first_events = s.events()
    assert [e.kind for e in first_events][-2:] == ["said", "answered"]
    resumed = s.new_harness()
    context = resumed.start()
    assert [(f.state, f.text) for f in context.fills] == [("meaning", "nobody owns it")]
    # the log ends in a turn: the session goes on from it, and nothing logged before is logged again
    move = resumed.next()
    assert move == Move("ask", "position", TOPIC, quote="nobody owns it")
    _ = resumed.turn(HOLD)
    assert resumed.next() == Move("ask", "reason", TOPIC, quote="too slow")
    events = s.events()
    assert events[: len(first_events)] == first_events
    assert [e.kind for e in events[len(first_events) :]] == [
        "asked",
        "said",
        "answered",
        "asked",
    ]
    seqs = [e.seq for e in events]
    assert seqs == sorted(set(seqs))


def test_resuming_after_an_unanswered_move_reissues_it(s: Session):
    _ = s.opened()
    _ = s.exchange(MEANING, FRAGILE)  # checked; the person never answered
    logged = s.events()
    resumed = s.new_harness()
    _ = resumed.start()
    assert resumed.next() == Move(
        "reflect", "position", "decentralization", reflection("too fragile")
    )
    assert s.events() == logged  # nothing appended
    with pytest.raises(HarnessError):
        _ = resumed.next()
    # the person's answer is paired with the original check (a yes to it credits no construction)
    _ = resumed.turn("yes")
    entry = resumed.state().current("position", TOPIC)
    assert entry is not None and (entry.text, entry.status) == (
        "too fragile",
        "confirmed",
    )
    assert [(e.grade, e.constructions) for e in graded_events(s)] == [("bare_yes", ())]
    assert resumed.next() == Move("ask", "reason", TOPIC, quote="too fragile")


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


def graded_events(s: Session) -> list[Event]:
    return [e for e in s.events() if e.kind == "graded"]


def test_a_grade_is_logged_once_with_names_and_grammar_hash(s: Session):
    """A graded reply appends one ``graded`` event: the grade, the construction names it debits (here a "no" to the
    reading the question carried), the reader's grammar hash and the reply's turn, no text. A reply to the agent's
    reading is logged too, naming no construction."""
    _ = s.opened()
    _ = s.exchange(MEANING, "no")
    [logged] = graded_events(s)
    no = said_seq(s, "no")
    assert (logged.grade, logged.constructions, logged.grammar, logged.turn) == (
        "rejection",
        ("cxn.test.mean",),
        "g-fake",
        no,
    )
    # right after the reply's record (what it answered: ``test_recap``)
    assert (logged.seq, logged.session, logged.person) == (no + 2, SESSION, PERSON)
    assert (logged.text, logged.state, logged.about, logged.span) == (None,) * 4
    assert s.standing().tally("cxn.test.mean")["rejection"] == 1
    # the agent's reading: graded and logged, no construction named, the ledger untouched
    _ = s.harness.turn(UNREAD)
    _ = s.harness.propose_fill("position", TOPIC, "mostly about trust", "model-a")
    assert s.harness.next().kind == "reflect"
    _ = s.harness.turn("no")
    agent = graded_events(s)[-1]
    assert (agent.grade, agent.constructions, agent.turn) == (
        "rejection",
        (),
        [e.seq for e in s.events() if e.kind == "said" and e.text == "no"][-1],
    )
    assert s.standing().tally("cxn.test.mean")["rejection"] == 1
    assert len(graded_events(s)) == 2


def test_a_resume_does_not_log_a_grade_twice(s: Session):
    _ = s.opened()
    _ = s.exchange(MEANING, "no")
    logged = graded_events(s)
    assert len(logged) == 1
    resumed = s.new_harness()
    _ = resumed.start()
    _ = resumed.next()
    _ = resumed.turn(HOLD)
    _ = resumed.next()
    assert graded_events(s) == logged  # the earlier reply is not graded again
    assert s.standing().tally("cxn.test.mean")["rejection"] == 1


def test_close_is_logged_once_across_a_resume(tmp_path: Path):
    """The closing move logs a ``closed`` event (no words); a resumed closed session gives the close again without
    logging it, and a later close in the same session is not logged again. (The unavailable close, after failed turns,
    logs nothing: ``test_failed_turns_are_bounded``.)"""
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
    # the person speaks after a close that had no recap (nothing was filled): the session goes on to its recap, and
    # its next close is not logged again
    _ = resumed.turn(MEANING)
    assert resumed.next().kind == "recap"
    _ = resumed.turn("yes")
    assert resumed.next() == Move("close", text=CLOSING_LINE)
    assert [e.kind for e in s.events()].count("closed") == 1
    entry = resumed.state().current("meaning", TOPIC)
    assert entry is not None and entry.status == "confirmed"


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
        Standing(s.standing_path),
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
        harness = Harness(
            PERSON, TOPIC, reader, log, Standing(tmp_path / "standing.json"), budget=3
        )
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
        recap = harness.next()
        assert recap.kind == "recap"
        assert [line[3] for line in recap.lines] == [
            "nobody can switch it off",
            "too slow",
            "handoffs",
        ]
        [form] = [
            name for name in meaning.receipt.constructions if name.startswith("means")
        ]
        assert Standing(tmp_path / "standing.json").tally(form)["bare_yes"] == 0
        # the "yes" to the recap graded the form that read the meaning
        _ = harness.turn("yes")
        assert harness.next() == Move("close", text=CLOSING_LINE)
        assert Standing(tmp_path / "standing.json").tally(form)["bare_yes"] == 1
    finally:
        reader.close()


@pytest.mark.needs_fcg
def test_a_no_after_a_sentence_a_root_read_is_no_reply_at_a_check_or_the_recap(
    interview_engine: Any, tmp_path: Path
):
    """On the demonstration grammar, "Because of the handoffs. No one coordinates them." at a check of a position and
    at the recap: the answer form ``because of {Y}`` reads the first sentence (a root applied) and the asked state
    gates it off, so it is unread but rooted, and the "No" peeled off "No one" after it is no reply. Nothing is
    rejected or graded: the checked reading stays proposed, and the recap is given again."""
    from construction_games.interview.chat import DEMO_SEED
    from construction_games.seed.build import build_grammar

    text = "Because of the handoffs. No one coordinates them."
    reader = build_grammar(DEMO_SEED, interview_engine).reader()
    try:
        for asked in (("position", TOPIC), None):
            reads = reader.read(text, asked)
            assert [(r.unread, r.rooted, r.reply) for r in reads[:2]] == [
                (True, True, None),
                (False, False, "no"),
            ], asked
            assert reply_of(reads) is None
        log = InputLog(tmp_path / "log.jsonl")
        standing = Standing(tmp_path / "standing.json")
        harness = Harness(PERSON, TOPIC, reader, log, standing, budget=2)
        _ = harness.start()
        assert harness.next() == Move("ask", "meaning", TOPIC)
        _ = harness.turn("decentralization means nobody can switch it off")
        assert harness.next().kind == "ask"
        quote = "the docs are a mess"
        _ = harness.turn(f"Honestly {quote}.")
        added = harness.propose_fill("position", TOPIC, quote, "model-a")
        assert isinstance(added, Fill)
        assert harness.next() == Move("reflect", "position", TOPIC, reflection(quote))
        _ = harness.turn(text)  # at the check
        entry = harness.state().current("position", TOPIC)
        assert entry is not None and (entry.text, entry.status) == (quote, "proposed")
        recap = harness.next()
        assert recap.kind == "recap"
        assert [line[3] for line in recap.lines] == ["nobody can switch it off", quote]
        _ = harness.turn(text)  # at the recap
        assert harness.next().kind == "recap"
        events = log.events()
        assert not any(e.kind == "graded" for e in events)
        assert [(e.reply, e.answers) for e in events if e.kind == "answered"][-2:] == [
            (None, ()),
            (None, ()),
        ]
        assert {f.status for fs in harness.state().fills.values() for f in fs} == {
            "proposed"
        }
    finally:
        reader.close()
