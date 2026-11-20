"""The member check (``Harness.member_check``), given after the interview, on a closed session, by place: the person
looked over their whole view and said which lines are not quite theirs, with what they would say instead. Every line
they left as it is is confirmed; a rejected line stops counting; a correction is their own words, read at the line's
place. It appends the lines as shown (a ``recap`` event), the one ``answered`` record and its grades.

Every test runs without the engine, on the harness tests' fake reader and invented sentences."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from construction_games.analysis.table import Session as Row
from construction_games.analysis.table import build_table
from construction_games.growth.batch import (
    _stood,  # pyright: ignore[reportPrivateUsage]
    _ungraded,  # pyright: ignore[reportPrivateUsage]
)
from construction_games.growth.replay import replay
from construction_games.interview.harness import (
    Harness,
    HarnessError,
    Move,
    member_checked,
)
from construction_games.interview.log import Answer
from construction_games.interview.policy import CLOSING_LINE
from construction_games.interview.reader import EngineUnavailable
from construction_games.interview.recap import layout, lines
from construction_games.interview.state import Effect, Read, fold, identity
from tests.interview.test_harness import (
    BECAUSE,
    HOLD,
    MEANING,
    PERSON,
    TOPIC,
    UNREAD,
    FakeReader,
    Session,
    effect,
    read_of,
    receipt,
    unread,
)

COSTLY = "Decentralization is too costly."
#: a correction no form reads
FINE = "It is fine for us."
#: a meaning whose words hold curly double quotes
QUOTED = "Decentralization means “no owner” at all."
#: a reason through an answer form: read only when a reason is asked, about what was asked
FEES = "Because of the fees."

#: the three lines of the session ``interviewed`` runs: the meaning, a position on it and the position's reason
THREE = (
    ("meaning", TOPIC, 2, "nobody owns it", None),
    ("position", "decentralization", 4, "too slow", None),
    ("reason", "decentralization", 6, "handoffs", None),
)


def _fees(asked: tuple[str, str] | None) -> list[Read]:
    if asked is None or asked[0] != "reason":
        return [unread(FEES)]
    found = Effect(
        "ground", asked[1], "the fees", None, receipt("ground", FEES, "reason")
    )
    return [read_of(FEES, found)]


MEMBER: dict[str, list[Read] | Callable[[tuple[str, str] | None], list[Read]]] = {
    "": [],  # as the real reader reads a turn with no words (``test_reader``)
    COSTLY: [read_of(COSTLY, effect("hold", "decentralization", "too costly", COSTLY))],
    QUOTED: [read_of(QUOTED, effect("mean", "it", "“no owner” at all", QUOTED))],
    FEES: _fees,
}


class LaterGrammar(FakeReader):
    """The same reads under another grammar hash: the reader after a later analysis."""

    grammar: str = "g-later"


@pytest.fixture(autouse=True)
def member(monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.interview import test_harness

    monkeypatch.setattr(test_harness, "TABLE", {**test_harness.TABLE, **MEMBER})


@pytest.fixture
def s(tmp_path: Path) -> Session:
    return Session(tmp_path)


def interviewed(s: Session, *turns: str) -> int:
    """A finished interview: the meaning, a position and its reason (or ``turns``), every reading a seed form's, then
    the person ends it. Returns the ``seq`` of the close."""
    _ = s.opened()
    _ = s.exchange(*(turns or (MEANING, HOLD, BECAUSE)))
    assert s.harness.end() == Move("close", text=CLOSING_LINE)
    assert s.events()[-1].kind == "closed"
    return s.events()[-1].seq


def checker(s: Session, reader: FakeReader | None = None) -> Harness:
    """A harness over the session's log as the my-view page opens one: new, never started."""
    if reader is not None:
        s.reader = reader
    return s.new_harness()


def statuses(harness: Harness) -> dict[str, str]:
    state = harness.state()
    return {f.text: f.status for fills in state.fills.values() for f in fills}


def after(s: Session, seq: int) -> list[tuple[str, str | None, str | None]]:
    return [(e.kind, e.state, e.text) for e in s.events() if e.seq > seq]


def records(s: Session) -> list[tuple[str | None, tuple[Answer, ...]]]:
    return [(e.reply, e.answers or ()) for e in s.events() if e.kind == "answered"]


def credits(s: Session) -> list[tuple[str | None, tuple[str, ...] | None]]:
    return [(e.grade, e.constructions) for e in s.events() if e.kind == "graded"]


def tally(s: Session) -> dict[str, dict[str, int]]:
    ledger = json.loads(s.standing_path.read_text(encoding="utf-8"))
    return {name: row["tally"] for name, row in ledger["constructions"].items()}


def test_that_is_my_view_appends_the_lines_shown_one_record_and_its_grades(s: Session):
    close = interviewed(s)
    harness = checker(s)
    assert harness.member_check([], {}) is None
    shown, said, record, *grades = [e for e in s.events() if e.seq > close]
    assert (shown.kind, shown.lines, shown.grammar) == ("recap", THREE, "g-fake")
    # the person said no words: the turn holds none, and its record says what it answered
    assert (said.kind, said.text) == ("said", None)
    assert (record.kind, record.turn, record.reply) == ("answered", said.seq, "yes")
    assert record.answers == (
        (0, "elaborated_yes", ("cxn.test.mean",)),
        (1, "elaborated_yes", ("cxn.test.hold",)),
        (2, "elaborated_yes", ("cxn.test.ground",)),
    )
    assert [e.kind for e in grades] == ["graded"] * 3
    assert credits(s) == [(grade, names) for _, grade, names in record.answers or ()]
    assert {e.grammar for e in grades} == {"g-fake"}
    assert {e.turn for e in grades} == {said.seq}
    assert set(statuses(harness).values()) == {"confirmed"}
    # a confirmation by place is the strongest credit the ledger has
    assert {name: row["elaborated_yes"] for name, row in tally(s).items()} == {
        "cxn.test.mean": 1,
        "cxn.test.hold": 1,
        "cxn.test.ground": 1,
    }
    assert fold(s.events(), s.reader.read_fn, TOPIC) == harness.state()


def test_rejecting_one_line_confirms_every_line_left_as_it_is(s: Session):
    _ = interviewed(s)
    harness = checker(s)
    harness.member_check([1], {})
    assert records(s) == [
        (
            "no",
            (
                (0, "elaborated_yes", ("cxn.test.mean",)),
                (1, "rejection", ("cxn.test.hold",)),
                (2, "elaborated_yes", ("cxn.test.ground",)),
            ),
        )
    ]
    assert statuses(harness) == {
        "nobody owns it": "confirmed",
        "too slow": "reopened",
        "handoffs": "confirmed",
    }
    state = harness.state()
    table = build_table(
        {"s": Row(PERSON, state, events=tuple(s.events()))}, lambda fill, topic: None
    )
    # the rejected line stops counting
    assert table.spoke_here(("decentralization", "position")) == []
    assert table.spoke_here(("decentralization", "meaning")) == [PERSON]


def test_a_correction_takes_the_lines_place_and_counts(s: Session):
    close = interviewed(s)
    harness = checker(s)
    harness.member_check([1], {1: COSTLY})
    assert records(s)[0][1][1] == (1, "correction", ("cxn.test.hold",))
    # the correction is the person's turn, answering a question at the line's place
    assert after(s, close) == [
        ("recap", None, None),
        ("said", None, None),
        ("answered", None, None),
        ("graded", None, None),
        ("graded", None, None),
        ("graded", None, None),
        ("asked", "position", None),
        ("said", None, COSTLY),
    ]
    state = harness.state()
    assert statuses(harness)["too slow"] == "withdrawn"
    listed = lines(state)
    assert [line[3] for line in listed] == ["nobody owns it", "too costly", "handoffs"]
    assert layout(state, listed) == (0, 1, 2)
    assert fold(s.events(), s.reader.read_fn, TOPIC) == state
    table = build_table(
        {"s": Row(PERSON, state, events=tuple(s.events()))}, lambda fill, topic: None
    )
    assert table.spoke_here(("decentralization", "position")) == [PERSON]  # it counts
    # the batch reads the record: nothing it lacks
    assert _ungraded({"s": replay(s.events(), s.reader.read_fn)}) == (0, set())


def test_a_correction_is_read_as_the_answer_at_the_lines_place(s: Session):
    """An answer form reads only when its state is asked: a correction of the reason is read at the reason's place."""
    _ = interviewed(s)
    harness = checker(s)
    harness.member_check([2], {2: FEES})
    assert records(s)[0][1][2] == (2, "correction", ("cxn.test.ground",))
    assert statuses(harness)["the fees"] == "proposed"
    assert statuses(harness)["handoffs"] == "withdrawn"


def test_a_line_whose_words_hold_curly_quotes_is_rejected_by_place(s: Session):
    _ = interviewed(s, QUOTED)
    harness = checker(s)
    harness.member_check([0], {})
    assert records(s) == [("no", ((0, "rejection", ("cxn.test.mean",)),))]
    assert statuses(harness) == {"“no owner” at all": "reopened"}


def test_a_member_check_on_an_open_session_is_refused(s: Session):
    _ = s.opened()
    _ = s.exchange(MEANING, HOLD)
    before = s.events()
    for harness in (s.harness, checker(s)):
        with pytest.raises(HarnessError):
            harness.member_check([], {})
    assert s.events() == before


def test_a_member_check_of_a_session_with_no_line_is_refused(s: Session):
    _ = interviewed(s, UNREAD)
    before = s.events()
    with pytest.raises(HarnessError):
        checker(s).member_check([], {})
    assert s.events() == before


@pytest.mark.parametrize(
    ("rejected", "corrections"), [([3], {}), ([-1], {}), ([0], {1: COSTLY})]
)
def test_a_place_that_is_not_a_rejected_line_is_refused(
    s: Session, rejected: list[int], corrections: dict[int, str]
):
    _ = interviewed(s)
    before = s.events()
    with pytest.raises(HarnessError):
        checker(s).member_check(rejected, corrections)
    assert s.events() == before


def test_a_member_check_while_a_turn_waits_for_its_move_is_refused(s: Session):
    _ = interviewed(s)
    _ = s.harness.turn(UNREAD)
    with pytest.raises(HarnessError):
        s.harness.member_check([], {})


def test_a_view_is_checked_once_and_again_after_a_later_analysis(s: Session):
    """Once per showing: the same view under the same grammar is not checked twice; under the grammar a later analysis
    gave, it is a new showing, of the lines as they then stand."""
    _ = interviewed(s)
    assert not member_checked(s.events(), "g-fake")
    checker(s).member_check([1], {})
    assert member_checked(s.events(), "g-fake")
    once = s.events()
    with pytest.raises(HarnessError):
        checker(s).member_check([], {})
    assert s.events() == once
    assert not member_checked(once, "g-later")
    later = checker(s, LaterGrammar())
    later.member_check([], {})
    shown = [e for e in s.events() if e.kind == "recap"]
    assert [e.grammar for e in shown] == ["g-fake", "g-later"]
    assert [line[3] for line in shown[1].lines or ()] == ["nobody owns it", "handoffs"]
    assert records(s)[1][0] == "yes"
    assert statuses(later)["too slow"] == "reopened"  # what was rejected stays so


def test_a_correction_no_form_reads_leaves_the_line_rejected_and_keeps_its_words(
    s: Session,
):
    _ = interviewed(s)
    harness = checker(s)
    harness.member_check([1], {1: FINE})
    assert records(s)[0][1][1] == (1, "rejection", ("cxn.test.hold",))
    assert [e.text for e in s.events() if e.kind == "said"][-1] == FINE
    assert statuses(harness)["too slow"] == "reopened"


def test_an_engine_failure_during_a_member_check_logs_nothing(s: Session):
    _ = interviewed(s)
    before = s.events()
    harness = checker(s)
    s.reader.fail = True
    with pytest.raises(EngineUnavailable):
        harness.member_check([1], {1: COSTLY})
    assert s.events() == before
    s.reader.fail = False
    harness.member_check([1], {1: COSTLY})
    assert statuses(harness)["too costly"] == "proposed"


def test_the_interviewer_fills_a_correction_the_forms_did_not_read(s: Session):
    _ = interviewed(s)
    filled: list[str] = []

    def fill(harness: Harness, text: str) -> None:
        filled.append(text)
        _ = harness.propose_fill(
            "position", "decentralization", "fine for us", "m-test"
        )

    harness = checker(s)
    harness.member_check([1], {1: FINE}, fill=fill)
    assert filled == [FINE]
    assert statuses(harness)["fine for us"] == "proposed"
    assert [e.kind for e in s.events()][-2:] == ["said", "agent_fill"]


def test_growth_learns_from_an_agent_reading_that_stood_through_the_member_check(
    s: Session,
):
    """The batch's rule (``growth.batch._stood``): an agent reading the person saw in their view and left as it is."""

    def propose(harness: Harness, text: str) -> None:
        if text == UNREAD:
            _ = harness.propose_fill("meaning", TOPIC, "mostly about trust", "m-test")

    _ = s.opened()
    _ = s.exchange(UNREAD, propose=propose)
    _ = s.harness.end()
    assert _stood(s.events()) == set()  # no member check yet: nothing to learn from
    harness = checker(s)
    harness.member_check([], {})
    (entry,) = [f for fills in harness.state().fills.values() for f in fills]
    assert (entry.source, entry.status) == ("agent", "confirmed")
    assert _stood(s.events()) == {identity(entry)}
    assert credits(s) == [("elaborated_yes", ())]  # no construction read it


def test_a_line_the_agent_also_read_credits_no_construction(s: Session):
    """The agent proposed, word for word, what a seed form read: the entry is one (``also_agent``). The person
    confirmed the agent's reading as much as the form's, so no construction is credited."""

    def propose(harness: Harness, text: str) -> None:
        if text == MEANING:
            _ = harness.propose_fill("meaning", TOPIC, "nobody owns it", "m-test")

    _ = s.opened()
    _ = s.exchange(MEANING, propose=propose)
    _ = s.harness.end()
    harness = checker(s)
    harness.member_check([], {})
    assert set(statuses(harness).values()) == {"confirmed"}
    assert credits(s) == [("elaborated_yes", ())]
    assert not s.standing_path.exists()


def test_a_checked_session_is_closed_on_resume(s: Session):
    _ = interviewed(s)
    checked = checker(s)
    checked.member_check([1], {1: COSTLY})
    before = s.events()
    again = s.new_harness()
    _ = again.start()
    assert again.places() == []
    assert again.next() == Move("close", text=CLOSING_LINE)
    assert s.events() == before
    assert again.state() == checked.state()
