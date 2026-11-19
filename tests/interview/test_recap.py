"""No stand-alone echo: the reading is carried in the next question (uptake), checked outright only when an agent or a
form on trial read it, and confirmed in one recap at the end of the session, which alone counts in a construction's
favour.

Every test runs without the engine, on the harness tests' fake reader and invented sentences (``test_harness``)."""

from __future__ import annotations

from pathlib import Path
from typing import override

import pytest

from construction_games.interview.grade import Standing
from construction_games.interview.harness import (
    Harness,
    Move,
    reply_grades,
    wording_refused,
)
from construction_games.interview.log import Event, InputLog
from construction_games.interview.policy import (
    CLOSING_LINE,
    UNAVAILABLE_LINE,
    reflection,
)
from construction_games.interview.recap import (
    MAX_RECAPS,
    RECAP_CLOSING,
    RECAP_OPENING,
    lines,
    recap_text,
    verdicts,
)
from construction_games.interview.state import (
    Fill,
    Read,
    Refused,
    SessionState,
    fold,
    paired,
)
from tests.interview.test_harness import (
    BECAUSE,
    CORRECTION,
    FRAGILE,
    HOLD,
    MEANING,
    NO_SLOW,
    PERSON,
    SESSION,
    TOPIC,
    UNREAD,
    YES_ROLLUPS,
    Session,
    effect,
    read_of,
    reply,
    said_seq,
    unread,
)

NO_QUOTE = "No. Nobody owns it is not what I said."
YES_SLOW = "Yes. Decentralization is too slow."

#: the replies these tests give at a recap, beside the harness tests' table
REPLIES: dict[str, list[Read]] = {
    NO_QUOTE: [reply("no"), unread("Nobody owns it is not what I said.")],
    YES_SLOW: [
        reply("yes"),
        read_of(
            "Decentralization is too slow.",
            effect("hold", "decentralization", "too slow", YES_SLOW),
        ),
    ],
}


@pytest.fixture(autouse=True)
def replies(monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.interview import test_harness

    monkeypatch.setattr(test_harness, "TABLE", {**test_harness.TABLE, **REPLIES})


@pytest.fixture
def s(tmp_path: Path) -> Session:
    return Session(tmp_path)


def graded_events(s: Session) -> list[Event]:
    return [e for e in s.events() if e.kind == "graded"]


def credits(s: Session) -> list[tuple[str | None, tuple[str, ...] | None]]:
    return [(e.grade, e.constructions) for e in graded_events(s)]


def replayed(s: Session) -> SessionState:
    return fold(s.events(), s.reader.read_fn, TOPIC)


#: the three lines of the session ``to_the_recap`` runs: the meaning, a position on it and the position's reason
THREE = (
    ("meaning", TOPIC, 2, "nobody owns it", None),
    ("position", "decentralization", 4, "too slow", None),
    ("reason", "decentralization", 6, "handoffs", None),
)


def to_the_recap(s: Session) -> Move:
    """A session of four questions (the meaning, a position, its reason, the reason's example), every reading a seed
    form's, then the recap."""
    moves = [s.opened(), *s.exchange(MEANING, HOLD, BECAUSE, UNREAD)]
    assert [m.kind for m in moves] == ["ask"] * 4 + ["recap"]
    return moves[-1]


# -- no echo, and the reading carried in the next question ------------------------------------------------------------


def test_no_echo_after_a_fill(s: Session):
    moves = [s.opened(), *s.exchange(MEANING, HOLD, BECAUSE)]
    assert [m.kind for m in moves] == ["ask"] * 4
    assert not any(e.kind == "reflected" for e in s.events())


def test_a_question_carries_the_parents_exact_words(s: Session):
    # the meaning hangs under nothing: its question carries nothing
    assert s.opened() == Move("ask", "meaning", TOPIC)
    assert s.events()[-1].text is None and s.events()[-1].turn is None
    assert s.exchange(MEANING) == [
        Move("ask", "position", TOPIC, quote="nobody owns it")
    ]
    asked = s.events()[-1]
    assert (asked.kind, asked.state, asked.about, asked.text, asked.turn) == (
        "asked",
        "position",
        TOPIC,
        "nobody owns it",
        said_seq(s, MEANING),
    )
    assert s.exchange(HOLD) == [Move("ask", "reason", TOPIC, quote="too slow")]
    assert s.events()[-1].turn == said_seq(s, HOLD)


def test_a_wording_that_drops_or_alters_the_carried_words_is_refused():
    move = Move("ask", "reason", TOPIC, quote="too slow")
    assert wording_refused(move, "When you say “too slow”, why is that?") is None
    for wording in (
        "When you say it is slow, why is that?",
        "Why is it Too Slow?",
        "Why do you see it that way?",
        "",
    ):
        assert wording_refused(move, wording) == Refused("quote_dropped")
    # a question that carries nothing may be worded freely; a line the harness gives is said exactly
    assert wording_refused(Move("ask", "meaning", TOPIC), "What is it to you?") is None
    check = Move("reflect", "meaning", TOPIC, reflection("nobody owns it"))
    assert wording_refused(check, reflection("nobody owns it")) is None
    assert wording_refused(check, "So nobody owns it?") == Refused("not_the_text")


def test_uptake_changes_no_status_and_logs_no_credit(s: Session):
    _ = s.opened()
    _ = s.exchange(
        MEANING, HOLD
    )  # HOLD answers the question that carried "nobody owns it"
    meaning = s.harness.state().current("meaning", TOPIC)
    assert meaning is not None and (meaning.status, meaning.replied) == (
        "proposed",
        None,
    )
    # a yes to a question is uptake too
    _ = s.exchange("yes")
    position = s.harness.state().current("position", TOPIC)
    assert position is not None and (position.status, position.replied) == (
        "proposed",
        None,
    )
    assert graded_events(s) == [] and not s.standing_path.exists()


@pytest.mark.parametrize(
    ("word", "grade", "status"),
    [("no", "rejection", "reopened"), (CORRECTION, "correction", "withdrawn")],
)
def test_a_no_to_a_carried_reading_rejects_and_debits_at_once(
    s: Session, word: str, grade: str, status: str
):
    _ = s.opened()
    _ = s.exchange(MEANING, HOLD)  # the reason question carries "too slow"
    _ = s.exchange(word)
    no = said_seq(s, word)
    [logged] = graded_events(s)
    assert (logged.grade, logged.constructions, logged.turn, logged.seq) == (
        grade,
        ("cxn.test.hold",),
        no,
        no + 1,
    )
    assert s.standing().tally("cxn.test.hold")[grade] == 1  # pyright: ignore[reportArgumentType]
    for state in (s.harness.state(), replayed(s)):
        [slow] = [f for f in state.fills[("position", TOPIC)] if f.text == "too slow"]
        assert (slow.status, slow.replied) == (status, no)
    if word == CORRECTION:
        costly = s.harness.state().current("position", TOPIC)
        assert costly is not None and (costly.text, costly.status) == (
            "too costly",
            "proposed",
        )


# -- checks ------------------------------------------------------------------------------------------------------------


def test_a_check_is_issued_for_an_agent_read_fill_and_a_trial_form_fill_only(
    tmp_path: Path,
):
    trial = Session(tmp_path / "trial")
    _ = trial.opened()
    _ = trial.exchange(MEANING)
    assert trial.exchange(FRAGILE) == [
        Move("reflect", "position", "decentralization", reflection("too fragile"))
    ]
    agent = Session(tmp_path / "agent")
    _ = agent.opened()
    _ = agent.harness.turn(UNREAD)
    _ = agent.harness.propose_fill("meaning", TOPIC, "mostly about trust", "model-a")
    assert agent.harness.next() == Move(
        "reflect", "meaning", TOPIC, reflection("mostly about trust")
    )
    # a seed form's reading, and a seed form's reading the agent also made word for word: no check
    seed = Session(tmp_path / "seed")
    _ = seed.opened()
    _ = seed.harness.turn(MEANING)
    added = seed.harness.propose_fill("meaning", TOPIC, "nobody owns it", "model-a")
    assert isinstance(added, Fill) and added.also_agent
    assert seed.harness.next().kind == "ask"
    _ = seed.exchange(HOLD, BECAUSE)
    assert not any(e.kind == "reflected" for e in seed.events())


def test_a_yes_to_a_check_confirms_and_credits_nothing(tmp_path: Path):
    s = Session(tmp_path / "yes")
    _ = s.opened()
    _ = s.exchange(MEANING, FRAGILE, "yes")
    fragile = s.harness.state().current("position", TOPIC)
    assert fragile is not None and (fragile.text, fragile.status) == (
        "too fragile",
        "confirmed",
    )
    assert credits(s) == [("bare_yes", ())]
    assert not s.standing_path.exists()
    # a no to a check counts against the form that read it
    refused = Session(tmp_path / "no")
    _ = refused.opened()
    _ = refused.exchange(MEANING, FRAGILE, "no")
    assert credits(refused) == [("rejection", ("cxn.test.trial",))]
    assert refused.standing().tally("cxn.test.trial")["rejection"] == 1


# -- the recap ---------------------------------------------------------------------------------------------------------


TREE: dict[str, list[Read]] = {
    "t-meaning": [read_of("t-meaning", effect("mean", TOPIC, "nobody owns it", "t"))],
    "t-two": [
        read_of(
            "t-two",
            effect("hold", "decentralization", "too slow", "t"),
            effect("ground", "decentralization", "handoffs", "t"),
        )
    ],
    "t-rollups": [
        read_of("t-rollups", effect("hold", "rollups", "the way forward", "t"))
    ],
    "t-more": [
        read_of(
            "t-more",
            effect("ground", "rollups", "the fees", "t"),
            effect("exemplify", "decentralization", "the queue", "t"),
            effect("ground", "bridges", "no owner", "t"),
            effect("hold", "decentralization", "too old", "t"),
        )
    ],
    "no": [reply("no")],
    "t-dead": [
        read_of("t-dead", effect("hold", "rollups", "a dead end", "t"), reply="no")
    ],
}


def _tree_read(text: str, asked: tuple[str, str] | None) -> list[Read]:
    del asked
    return list(TREE.get(text, [unread(text)]))


def test_the_recap_lists_every_live_fill_once_in_tree_order():
    """Every placed entry neither rejected (reopened) nor withdrawn, once, the meaning first and then each position
    with what hangs under it, whatever the order of arrival; an unattached entry (a reason on a subject nobody holds a
    view on) is not listed."""

    def ev(seq: int, kind: str, **fields: object) -> Event:
        return Event(kind, SESSION, PERSON, TOPIC, seq, **fields)  # pyright: ignore[reportArgumentType]

    events = [
        ev(1, "said", text="t-meaning"),
        ev(2, "said", text="t-two"),
        ev(3, "said", text="t-rollups"),
        ev(4, "said", text="t-more"),
        ev(5, "reflected", state="position", about="decentralization", text="too old", turn=4),
        ev(6, "said", text="no"),
        ev(7, "reflected", state="position", about="rollups", text="the way forward", turn=3),
        ev(8, "said", text="t-dead"),
    ]  # fmt: skip
    state = fold(events, _tree_read, TOPIC)
    assert [f.text for f in state.unattached] == ["no owner"]
    assert lines(state) == (
        ("meaning", TOPIC, 1, "nobody owns it", None),
        ("position", "decentralization", 2, "too slow", None),
        ("reason", "decentralization", 2, "handoffs", None),
        ("example", "decentralization", 4, "the queue", None),
        ("position", "rollups", 8, "a dead end", None),
        ("reason", "rollups", 4, "the fees", None),
    )
    assert recap_text(lines(state)) == "\n".join(
        [
            RECAP_OPENING,
            "- “nobody owns it”",
            "  - “too slow”",
            "    - “handoffs”",
            "      - “the queue”",
            "  - “a dead end”",
            "    - “the fees”",
            RECAP_CLOSING,
        ]
    )


def test_a_bare_yes_at_the_recap_credits_every_construction_read_line_once(s: Session):
    recap = to_the_recap(s)
    assert recap == Move("recap", text=recap_text(THREE), lines=THREE)
    [event] = [e for e in s.events() if e.kind == "recap"]
    assert event.lines == THREE and event.text is None
    assert s.exchange("yes") == [Move("close", text=CLOSING_LINE)]
    yes = said_seq(s, "yes")
    assert credits(s) == [
        ("bare_yes", ("cxn.test.mean",)),
        ("bare_yes", ("cxn.test.hold",)),
        ("bare_yes", ("cxn.test.ground",)),
    ]
    assert [(e.turn, e.seq) for e in graded_events(s)] == [
        (yes, yes + 1),
        (yes, yes + 2),
        (yes, yes + 3),
    ]
    for name in ("cxn.test.mean", "cxn.test.hold", "cxn.test.ground"):
        assert s.standing().tally(name)["bare_yes"] == 1
        assert s.standing().people(name) == {PERSON}
    for state in (s.harness.state(), replayed(s)):
        assert [f.status for f in state.fills[("meaning", TOPIC)]] == ["confirmed"]
        assert [f.status for f in state.fills[("position", TOPIC)]] == ["confirmed"]
        assert [f.status for f in state.fills[("reason", TOPIC)]] == ["confirmed"]
    assert [e.kind for e in s.events()].count("closed") == 1


def test_an_agent_read_line_confirmed_at_the_recap_credits_no_construction(s: Session):
    _ = s.opened()
    _ = s.harness.turn(UNREAD)
    _ = s.harness.propose_fill("meaning", TOPIC, "mostly about trust", "model-a")
    assert s.harness.next().kind == "reflect"
    # the check is answered with no reply: the agent's reading stays proposed until the recap
    moves = s.exchange(UNREAD, UNREAD, UNREAD)
    assert [m.kind for m in moves] == ["ask", "ask", "recap"]
    assert moves[-1].lines == (("meaning", TOPIC, 2, "mostly about trust", None),)
    _ = s.exchange("yes")
    assert credits(s) == [("bare_yes", ())]
    entry = s.harness.state().current("meaning", TOPIC)
    assert entry is not None and (entry.source, entry.status) == ("agent", "confirmed")
    assert not s.standing_path.exists()


def test_a_yes_with_more_is_elaborated_for_the_lines_the_added_words_hang_under(
    tmp_path: Path,
):
    """A position added at the recap hangs under the meaning: the meaning's line is elaborated, the others bare. A
    reading that only says a line's words again adds nothing."""
    more = Session(tmp_path / "more")
    _ = to_the_recap(more)
    _ = more.exchange(YES_ROLLUPS)
    assert credits(more) == [
        ("elaborated_yes", ("cxn.test.mean",)),
        ("bare_yes", ("cxn.test.hold",)),
        ("bare_yes", ("cxn.test.ground",)),
    ]
    rollups = more.harness.state().current("position", "rollups")
    assert rollups is not None and rollups.status == "proposed"
    again = Session(tmp_path / "again")
    _ = to_the_recap(again)
    _ = again.exchange(YES_SLOW)
    assert [grade for grade, _ in credits(again)] == ["bare_yes"] * 3


def test_a_correction_at_the_recap_corrects_that_line_and_a_second_recap_confirms_the_rest(
    s: Session,
):
    _ = to_the_recap(s)
    [second] = s.exchange(CORRECTION)
    no = said_seq(s, CORRECTION)
    # the corrected line is graded against at once, and nothing else is confirmed
    assert credits(s) == [("correction", ("cxn.test.hold",))]
    state = s.harness.state()
    assert [(f.text, f.status) for f in state.fills[("position", TOPIC)]] == [
        ("too slow", "withdrawn"),
        ("too costly", "proposed"),
    ]
    assert [f.status for f in state.fills[("meaning", TOPIC)]] == ["proposed"]
    # the second recap lists the lines again without it, the correction in its place
    assert second.kind == "recap" and second.lines == (
        THREE[0],
        ("position", "decentralization", no, "too costly", None),
        THREE[2],
    )
    assert s.exchange("yes") == [Move("close", text=CLOSING_LINE)]
    assert credits(s)[1:] == [
        ("bare_yes", ("cxn.test.mean",)),
        ("bare_yes", ("cxn.test.hold",)),
        ("bare_yes", ("cxn.test.ground",)),
    ]
    tally = s.standing().tally("cxn.test.hold")
    assert (tally["correction"], tally["bare_yes"]) == (1, 1)
    assert s.harness.state() == replayed(s)


def test_a_no_that_quotes_a_line_rejects_it(s: Session):
    _ = to_the_recap(s)
    [second] = s.exchange(NO_QUOTE)
    assert credits(s) == [("rejection", ("cxn.test.mean",))]
    meaning = s.harness.state().current("meaning", TOPIC)
    assert meaning is not None and meaning.status == "reopened"
    assert second.lines == THREE[1:]


def test_recaps_are_bounded(s: Session):
    _ = to_the_recap(s)
    moves = s.exchange(CORRECTION, NO_SLOW, CORRECTION)
    assert [m.kind for m in moves] == ["recap", "recap", "close"]
    assert [e.kind for e in s.events()].count("recap") == MAX_RECAPS == 3
    assert credits(s) == [("correction", ("cxn.test.hold",))] * 3
    assert s.exchange("yes") == [Move("close", text=CLOSING_LINE)]
    assert len(graded_events(s)) == 3


@pytest.mark.parametrize("answer", ["no", UNREAD])
def test_a_reply_that_names_no_line_closes_with_nothing_confirmed(
    s: Session, answer: str
):
    _ = to_the_recap(s)
    assert s.exchange(answer) == [Move("close", text=CLOSING_LINE)]
    assert graded_events(s) == [] and not s.standing_path.exists()
    for state in (s.harness.state(), replayed(s)):
        assert {f.status for fills in state.fills.values() for f in fills} == {
            "proposed"
        }


def test_an_abandoned_session_credits_nothing(tmp_path: Path):
    """The recap was given and never answered; or a check was confirmed and the session ended before its recap; or
    the turns after the recap could not be read: no construction is credited, and only a real close is logged."""
    s = Session(tmp_path / "abandoned")
    _ = s.opened()
    _ = s.exchange(
        MEANING, FRAGILE, "yes"
    )  # the trial form's reading confirmed at its check
    assert credits(s) == [("bare_yes", ())]
    _ = s.exchange(UNREAD, UNREAD)
    assert s.events()[-1].kind == "recap"
    assert not s.standing_path.exists()
    s.reader.fail = True
    moves = s.exchange("yes", "yes", "yes")
    assert moves[-1] == Move("close", text=UNAVAILABLE_LINE)
    assert not any(e.kind == "closed" for e in s.events())
    assert credits(s) == [("bare_yes", ())]
    assert not s.standing_path.exists()


def test_a_reply_to_a_recap_in_a_failed_turn_answers_nothing(s: Session):
    _ = to_the_recap(s)
    s.reader.fail = True
    _ = s.exchange("yes")
    s.reader.fail = False
    pending = paired(s.events())[1]
    assert pending is not None and pending.kind == "recap"
    assert graded_events(s) == []
    assert s.exchange("yes") == [Move("close", text=CLOSING_LINE)]
    second = [e.seq for e in s.events() if e.kind == "said" and e.text == "yes"][-1]
    assert [e.turn for e in graded_events(s)] == [second] * 3
    for state in (s.harness.state(), replayed(s)):
        [meaning] = state.fills[("meaning", TOPIC)]
        assert (meaning.status, meaning.replied) == ("confirmed", second)


def test_resuming_reissues_a_pending_recap(s: Session):
    recap = to_the_recap(s)
    logged = s.events()
    resumed = s.new_harness()
    _ = resumed.start()
    assert resumed.next() == recap
    assert s.events() == logged
    _ = resumed.turn("yes")
    assert len(graded_events(s)) == 3
    assert resumed.next() == Move("close", text=CLOSING_LINE)


class SecondGradeFails(InputLog):
    """An input log whose next ``refuse`` appends of a ``graded`` event after the first raise ``OSError``."""

    def __init__(self, path: Path) -> None:
        super().__init__(path)
        self.refuse: int = 0
        self.grades: int = 0

    @override
    def append(self, event: Event) -> None:
        if event.kind == "graded":
            self.grades += 1
            if self.grades > 1 and self.refuse > 0:
                self.refuse -= 1
                raise OSError("the log could not be written")
        super().append(event)


def test_a_resume_completes_the_grades_of_a_recap_reply(s: Session):
    """The process could write only the first of a recap reply's three grades: the session's resume logs the other
    two, after it, in line order, and logs nothing twice."""
    _ = to_the_recap(s)
    log = SecondGradeFails(s.log.path)
    log.refuse = 1
    harness = Harness(
        PERSON,
        TOPIC,
        s.reader,  # pyright: ignore[reportArgumentType]
        log,
        Standing(s.standing_path),
        session=SESSION,
    )
    _ = harness.start()
    assert harness.next().kind == "recap"  # given again: nothing appended
    with pytest.raises(OSError):
        _ = harness.turn("yes")
    assert len(graded_events(s)) == 1
    resumed = s.new_harness()
    _ = resumed.start()
    yes = said_seq(s, "yes")
    assert credits(s) == [
        ("bare_yes", ("cxn.test.mean",)),
        ("bare_yes", ("cxn.test.hold",)),
        ("bare_yes", ("cxn.test.ground",)),
    ]
    assert [(e.turn, e.seq) for e in graded_events(s)] == [
        (yes, yes + 1),
        (yes, yes + 2),
        (yes, yes + 3),
    ]
    _ = s.new_harness().start()
    assert len(graded_events(s)) == 3


def test_live_and_replay_agree(s: Session):
    """Uptake, a no to a carried reading, a check, the recap's correction and the second recap: the live harness, a
    replay of its log and a harness resumed from it hold the same state at every turn."""
    _ = s.opened()
    script = (MEANING, HOLD, CORRECTION, FRAGILE, "yes", NO_QUOTE, "yes")
    moves: list[Move] = []
    for text in script:
        moves += s.exchange(text)
        assert s.harness.state() == replayed(s)
        resumed = s.new_harness()
        _ = resumed.start()
        assert resumed.state() == s.harness.state()
    assert [m.kind for m in moves] == [
        *["ask"] * 3,
        "reflect",
        "recap",
        "recap",
        "close",
    ]
    assert credits(s) == [
        (
            "correction",
            ("cxn.test.hold",),
        ),  # the carried "too slow", corrected in the flow
        ("bare_yes", ()),  # the trial form's reading, confirmed at its check
        ("rejection", ("cxn.test.mean",)),  # the quoted meaning, at the first recap
        ("bare_yes", ("cxn.test.hold",)),  # "too costly", at the second
        ("bare_yes", ("cxn.test.trial",)),  # "too fragile", at the second
    ]


def test_reply_grades_names_what_a_turn_answers(s: Session):
    """``reply_grades`` gives nothing for uptake, the names behind the carried entry for a no to it, and one grade
    per line for a reply to the recap."""
    _ = s.opened()
    _ = s.exchange(MEANING)
    before = s.events()
    assert reply_grades(before, HOLD, s.reader.read_fn, TOPIC) == []
    assert reply_grades(before, "no", s.reader.read_fn, TOPIC) == [
        (("cxn.test.mean",), "rejection")
    ]


def test_verdicts_follow_the_reply():
    three = THREE
    assert verdicts(three, [reply("yes")], "yes", TOPIC) == tuple(
        (line, "bare_yes") for line in three
    )
    assert verdicts(three, [reply("no")], "no", TOPIC) == ()
    assert verdicts(three, [unread("hmm")], "hmm", TOPIC) == ()


# -- the log -----------------------------------------------------------------------------------------------------------


def test_a_recap_event_and_a_carried_question_round_trip(tmp_path: Path):
    log = InputLog(tmp_path / "log.jsonl")
    recap = Event("recap", SESSION, PERSON, TOPIC, 3, lines=THREE)
    asked = Event(
        "asked",
        SESSION,
        PERSON,
        TOPIC,
        4,
        state="reason",
        about=TOPIC,
        text="too slow",
        turn=2,
    )
    log.append(recap)
    log.append(asked)
    assert log.events() == [recap, asked]
