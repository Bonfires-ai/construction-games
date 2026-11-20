"""The member check given by place (``Harness.member_check``): what a page sends when it knows which lines of the
recap a person means. Nothing rejected is a yes to every line; a rejected line is answered by its place, whatever its
words hold; a correction is the person's own words, read at the line's place. It writes the record a typed reply to the
recap would have produced, and the session closes. The typed recap stays as it is (``test_recap``).

Every test runs without the engine, on the harness tests' fake reader and invented sentences."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from construction_games.analysis.table import Session as Row
from construction_games.growth.batch import (
    _ungraded,  # pyright: ignore[reportPrivateUsage]
)
from construction_games.growth.replay import replay
from construction_games.analysis.table import build_table
from construction_games.interview.harness import Checked, Harness, HarnessError, Move
from construction_games.interview.policy import CLOSING_LINE
from construction_games.interview.reader import EngineUnavailable
from construction_games.interview.recap import layout, lines
from construction_games.interview.state import Effect, Read, fold
from tests.interview.test_harness import (
    PERSON,
    TOPIC,
    UNREAD,
    Session,
    effect,
    read_of,
    receipt,
    unread,
)
from tests.interview.test_recap import (
    NOT_QUITE,
    NOT_QUITE_BECAUSE,
    credits,
    recap_records,
    replies,
    to_the_recap,
)

__all__ = ["replies"]

COSTLY = "Decentralization is too costly."
#: a correction no form reads
FINE = "It is fine for us."
#: a meaning whose words hold curly double quotes
QUOTED = "Decentralization means “no owner” at all."
#: a reason through an answer form: read only when a reason is asked, about what was asked
FEES = "Because of the fees."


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


@pytest.fixture(autouse=True)
def member(replies: None, monkeypatch: pytest.MonkeyPatch) -> None:
    del replies
    from tests.interview import test_harness

    monkeypatch.setattr(test_harness, "TABLE", {**test_harness.TABLE, **MEMBER})


@pytest.fixture
def s(tmp_path: Path) -> Session:
    return Session(tmp_path)


def statuses(s: Session) -> dict[str, str]:
    state = s.harness.state()
    return {f.text: f.status for fills in state.fills.values() for f in fills}


def kinds_after(s: Session, seq: int) -> list[tuple[str, str | None, str | None]]:
    return [(e.kind, e.state, e.text) for e in s.events() if e.seq > seq]


def standing(s: Session) -> object:
    return json.loads(s.standing_path.read_text(encoding="utf-8"))


def test_yes_to_every_line_records_and_credits_what_a_typed_yes_does(tmp_path: Path):
    typed, given = Session(tmp_path / "typed"), Session(tmp_path / "given")
    for each in (typed, given):
        _ = to_the_recap(each)
    _ = typed.exchange("yes")
    recap = given.events()[-1].seq
    checked = given.harness.member_check([], {})
    assert checked == Checked(Move("close", text=CLOSING_LINE), ())
    assert recap_records(given) == recap_records(typed)
    assert recap_records(given) == [
        (
            "yes",
            (
                (0, "bare_yes", ("cxn.test.mean",)),
                (1, "bare_yes", ("cxn.test.hold",)),
                (2, "bare_yes", ("cxn.test.ground",)),
            ),
        )
    ]
    assert credits(given) == credits(typed)
    assert standing(given) == standing(typed)
    assert set(statuses(given).values()) == {"confirmed"}
    # the person said no words: the turn holds none, and its record says what it answered
    assert kinds_after(given, recap) == [
        ("said", None, None),
        ("answered", None, None),
        ("graded", None, None),
        ("graded", None, None),
        ("graded", None, None),
        ("closed", None, None),
    ]


def test_rejecting_one_line_of_three_rejects_only_it_and_closes(tmp_path: Path):
    typed, given = Session(tmp_path / "typed"), Session(tmp_path / "given")
    for each in (typed, given):
        _ = to_the_recap(each)
    _ = typed.exchange(NOT_QUITE)
    checked = given.harness.member_check([1], {})
    assert recap_records(given) == recap_records(typed)[:1]
    assert recap_records(given) == [("no", ((1, "rejection", ("cxn.test.hold",)),))]
    assert credits(given) == credits(typed) == [("rejection", ("cxn.test.hold",))]
    assert statuses(given) == {
        "nobody owns it": "proposed",
        "too slow": "reopened",
        "handoffs": "proposed",
    }
    assert checked.move == Move("close", text=CLOSING_LINE)
    assert given.events()[-1].kind == "closed"


def test_a_correction_by_place_takes_the_lines_place_and_counts(tmp_path: Path):
    typed, given = Session(tmp_path / "typed"), Session(tmp_path / "given")
    for each in (typed, given):
        _ = to_the_recap(each)
    _ = typed.exchange(NOT_QUITE_BECAUSE)
    recap = given.events()[-1].seq
    checked = given.harness.member_check([1], {1: COSTLY})
    assert checked.unread == ()
    assert recap_records(given) == recap_records(typed)[:1]
    assert recap_records(given) == [("no", ((1, "correction", ("cxn.test.hold",)),))]
    # the correction is the person's turn, answering the line's place
    assert kinds_after(given, recap) == [
        ("said", None, None),
        ("answered", None, None),
        ("graded", None, None),
        ("asked", "position", None),
        ("said", None, COSTLY),
        ("closed", None, None),
    ]
    state = given.harness.state()
    assert statuses(given)["too slow"] == "withdrawn"
    listed = lines(state)
    assert [line[3] for line in listed] == ["nobody owns it", "too costly", "handoffs"]
    assert layout(state, listed) == (0, 1, 2)
    assert fold(given.events(), given.reader.read_fn, TOPIC) == state
    table = build_table(
        {"s": Row(PERSON, state, events=tuple(given.events()))},
        lambda fill, topic: None,
    )
    assert table.spoke_here(("decentralization", "position")) == [PERSON]  # it counts
    # the batch reads the record as it reads a typed reply's: nothing it lacks
    replayed = replay(given.events(), given.reader.read_fn)
    assert _ungraded({"s": replayed}) == (0, set())


def test_a_correction_is_read_as_the_answer_at_the_lines_place(s: Session):
    """An answer form reads only when its state is asked: a correction of the reason is read at the reason's place."""
    _ = to_the_recap(s)
    checked = s.harness.member_check([2], {2: FEES})
    assert checked.unread == ()
    assert recap_records(s) == [("no", ((2, "correction", ("cxn.test.ground",)),))]
    assert statuses(s)["the fees"] == "proposed"
    assert statuses(s)["handoffs"] == "withdrawn"


def test_a_line_whose_words_hold_curly_quotes_is_rejected_by_place(s: Session):
    moves = [s.opened(), *s.exchange(QUOTED, UNREAD, UNREAD)]
    assert [m.kind for m in moves][-1] == "recap"
    assert [line[3] for line in moves[-1].lines] == ["“no owner” at all"]
    _ = s.harness.member_check([0], {})
    assert recap_records(s) == [("no", ((0, "rejection", ("cxn.test.mean",)),))]
    assert statuses(s) == {"“no owner” at all": "reopened"}


def test_a_member_check_is_refused_unless_the_last_move_is_a_recap(s: Session):
    _ = s.opened()  # the first question is pending
    before = s.events()
    with pytest.raises(HarnessError):
        _ = s.harness.member_check([], {})
    assert s.events() == before
    _ = to_the_recap_from_the_first_question(s)
    before = s.events()
    for rejected, corrections in (([3], {}), ([-1], {}), ([0], {1: COSTLY})):
        with pytest.raises(HarnessError):
            _ = s.harness.member_check(rejected, corrections)
        assert s.events() == before
    _ = s.harness.member_check([], {})
    closed = s.events()
    with pytest.raises(HarnessError):  # asked once: the recap is answered
        _ = s.harness.member_check([], {})
    assert s.events() == closed


def to_the_recap_from_the_first_question(s: Session) -> Move:
    moves = s.exchange(
        *("Decentralization means nobody owns it.", "Decentralization is too slow.")
    )
    moves += s.exchange("Because of the handoffs.", UNREAD)
    assert moves[-1].kind == "recap"
    return moves[-1]


def test_a_member_check_while_a_turn_waits_for_its_move_is_refused(s: Session):
    _ = to_the_recap(s)
    _ = s.harness.turn("yes")
    with pytest.raises(HarnessError):
        _ = s.harness.member_check([], {})


def test_a_correction_no_form_reads_leaves_the_rejection_and_keeps_its_words(
    s: Session,
):
    _ = to_the_recap(s)
    checked = s.harness.member_check([1], {1: FINE})
    assert checked.unread == (1,)
    assert recap_records(s) == [("no", ((1, "rejection", ("cxn.test.hold",)),))]
    assert [e.text for e in s.events() if e.kind == "said"][-1] == FINE
    assert statuses(s)["too slow"] == "reopened"
    assert s.events()[-1].kind == "closed"


def test_an_engine_failure_during_a_member_check_logs_nothing(s: Session):
    _ = to_the_recap(s)
    before = s.events()
    s.reader.fail = True
    with pytest.raises(EngineUnavailable):
        _ = s.harness.member_check([1], {1: COSTLY})
    assert s.events() == before
    s.reader.fail = False
    assert s.harness.member_check([1], {1: COSTLY}).unread == ()


def test_the_interviewer_fills_a_correction_the_forms_did_not_read(s: Session):
    _ = to_the_recap(s)
    filled: list[str] = []

    def fill(harness: Harness, text: str) -> None:
        filled.append(text)
        _ = harness.propose_fill(
            "position", "decentralization", "fine for us", "m-test"
        )

    checked = s.harness.member_check([1], {1: FINE}, fill=fill)
    assert filled == [FINE]
    assert checked.unread == ()  # the interviewer's reading stands in the line's place
    assert recap_records(s) == [("no", ((1, "rejection", ("cxn.test.hold",)),))]
    assert statuses(s)["fine for us"] == "proposed"
    assert [e.kind for e in s.events()][-3:] == ["said", "agent_fill", "closed"]


@pytest.mark.parametrize(
    ("rejected", "corrections"), [([1], {}), ([1], {1: COSTLY}), ([], {})]
)
def test_a_session_closed_by_its_member_check_stays_closed(
    s: Session, rejected: list[int], corrections: dict[int, str]
):
    """Asked once: a turn after the check gets the close, never another recap, whatever the check answered."""
    _ = to_the_recap(s)
    _ = s.harness.member_check(rejected, corrections)
    _ = s.harness.turn(UNREAD)
    assert s.harness.next() == Move("close", text=CLOSING_LINE)
    kinds = [e.kind for e in s.events()]
    assert (kinds.count("recap"), kinds.count("closed")) == (1, 1)


def test_a_session_after_its_member_check_is_closed_on_resume(s: Session):
    _ = to_the_recap(s)
    _ = s.harness.member_check([1], {1: COSTLY})
    before = s.events()
    again = s.new_harness()
    _ = again.start()
    assert again.next() == Move("close", text=CLOSING_LINE)
    assert s.events() == before
    assert again.state() == s.harness.state()
