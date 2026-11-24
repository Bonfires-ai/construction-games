"""The member check (``recap.member_check``), given after the interview, on a closed session's log, by place: the
person looked over their whole view and said which lines are not quite theirs, with what they would say instead. Every
line they left as it is is confirmed; a rejected line stops counting; a correction is their own words, read at the
line's place. The showing (a ``recap`` event), the answer, its ``answered`` record, its grades and the correction turns
reach the log in one write.

Every test runs without the engine, on the harness tests' fake reader and invented sentences."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

import pytest

from construction_games.analysis.table import Session as Row
from construction_games.analysis.table import build_table
from construction_games.growth.batch import (
    _stood,  # pyright: ignore[reportPrivateUsage]
    _ungraded,  # pyright: ignore[reportPrivateUsage]
)
from construction_games.growth.replay import replay
from construction_games.interview.harness import Harness, Move
from construction_games.interview.log import Answer, Event, InputLog
from construction_games.interview.policy import CLOSING_LINE
from construction_games.interview.reader import EngineUnavailable
from construction_games.interview.recap import (
    CheckRefused,
    corrections,
    due,
    layout,
    lines,
    member_check,
)
from construction_games.interview.state import (
    Effect,
    Read,
    SessionState,
    fold,
    identity,
)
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
    """The same reads under another grammar hash: the reader after an analysis that read nothing new here."""

    grammar: str = "g-later"


class LaterReads(FakeReader):
    """The reader after an analysis that grew a form: under its grammar hash, ``FINE`` reads as a position."""

    grammar: str = "g-grown"

    def read_fn(self, text: str, asked: tuple[str, str] | None) -> list[Read]:
        if text == FINE:
            return [read_of(FINE, effect("hold", "decentralization", "fine for us", FINE))]  # fmt: skip
        return super().read_fn(text, asked)

    def read(self, text: str, asked: tuple[str, str] | None = None) -> list[Read]:
        found = super().read(text, asked)
        return self.read_fn(text, asked) if text == FINE else found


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


def check(
    s: Session,
    rejected: Sequence[int] = (),
    corrections: Mapping[int, str] | None = None,
    log: InputLog | None = None,
    since: int = 0,
) -> None:
    """The member check of the session, as the my-view route gives it: over its log, with the reader there is, under
    the analysis that read the session up to ``since`` (by default, one that read none of it)."""
    member_check(
        log or s.log,
        s.session,
        s.reader,  # pyright: ignore[reportArgumentType]
        rejected,
        corrections or {},
        since,
    )


def state(s: Session) -> SessionState:
    return fold(s.events(), s.reader.read_fn, TOPIC)


def statuses(s: Session) -> dict[str, str]:
    return {f.text: f.status for fills in state(s).fills.values() for f in fills}


def after(s: Session, seq: int) -> list[tuple[str, str | None, str | None]]:
    return [(e.kind, e.state, e.text) for e in s.events() if e.seq > seq]


def records(s: Session) -> list[tuple[str | None, tuple[Answer, ...]]]:
    return [(e.reply, e.answers or ()) for e in s.events() if e.kind == "answered"]


def credits(s: Session) -> list[tuple[str | None, tuple[str, ...] | None]]:
    return [(e.grade, e.constructions) for e in s.events() if e.kind == "graded"]


def test_that_is_my_view_appends_the_lines_shown_one_record_and_its_grades(s: Session):
    close = interviewed(s)
    check(s)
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
    assert {(e.person, e.topic, e.session) for e in s.events()} == {
        (PERSON, TOPIC, s.session)
    }
    assert set(statuses(s).values()) == {"confirmed"}
    # grades are logged events and nothing else: no ledger file is written
    assert sorted(p.name for p in s.log.path.parent.parent.iterdir()) == ["logs"]


def test_rejecting_one_line_confirms_every_line_left_as_it_is(s: Session):
    _ = interviewed(s)
    check(s, [1])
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
    assert statuses(s) == {
        "nobody owns it": "confirmed",
        "too slow": "reopened",
        "handoffs": "confirmed",
    }
    table = build_table(
        {"s": Row(PERSON, state(s), events=tuple(s.events()))},
        lambda fill, topic: None,
    )
    # the rejected line stops counting
    assert table.spoke_here(("decentralization", "position")) == []
    assert table.spoke_here(("decentralization", "meaning")) == [PERSON]


def test_a_correction_takes_the_lines_place_and_counts(s: Session):
    close = interviewed(s)
    check(s, [1], {1: COSTLY})
    assert records(s)[0][1][1] == (1, "correction", ("cxn.test.hold",))
    # the correction is the person's turn, answering a question at the line's place that names the line it replaces
    assert after(s, close) == [
        ("recap", None, None),
        ("said", None, None),
        ("answered", None, None),
        ("graded", None, None),
        ("graded", None, None),
        ("graded", None, None),
        ("asked", "position", "too slow"),
        ("said", None, COSTLY),
    ]
    asked = s.events()[-2]
    assert (asked.about, asked.turn, asked.grammar) == ("decentralization", 4, "g-fake")
    found = state(s)
    assert statuses(s)["too slow"] == "withdrawn"
    listed = lines(found, s.events())
    assert [line[3] for line in listed] == ["nobody owns it", "too costly", "handoffs"]
    assert layout(found, listed) == (0, 1, 2)
    table = build_table(
        {"s": Row(PERSON, found, events=tuple(s.events()))}, lambda fill, topic: None
    )
    assert table.spoke_here(("decentralization", "position")) == [PERSON]  # it counts
    # the batch reads the record: nothing it lacks
    assert _ungraded({"s": replay(s.events(), s.reader.read_fn)}) == (0, set())


def test_a_correction_is_read_as_the_answer_at_the_lines_place(s: Session):
    """An answer form reads only when its state is asked: a correction of the reason is read at the reason's place."""
    _ = interviewed(s)
    check(s, [2], {2: FEES})
    assert records(s)[0][1][2] == (2, "correction", ("cxn.test.ground",))
    assert statuses(s)["the fees"] == "proposed"
    assert statuses(s)["handoffs"] == "withdrawn"


def test_a_line_whose_words_hold_curly_quotes_is_rejected_by_place(s: Session):
    _ = interviewed(s, QUOTED)
    check(s, [0])
    assert records(s) == [("no", ((0, "rejection", ("cxn.test.mean",)),))]
    assert statuses(s) == {"“no owner” at all": "reopened"}


def test_a_member_check_on_an_open_session_is_refused(s: Session):
    _ = s.opened()
    _ = s.exchange(MEANING, HOLD)
    before = s.events()
    assert not due(before, lines(state(s), s.events()), 0)
    with pytest.raises(CheckRefused):
        check(s)
    assert s.events() == before


def test_a_member_check_of_a_session_with_no_line_is_refused(s: Session):
    _ = interviewed(s, UNREAD)
    before = s.events()
    with pytest.raises(CheckRefused):
        check(s)
    assert s.events() == before


@pytest.mark.parametrize(
    ("rejected", "corrections"), [([3], {}), ([-1], {}), ([0], {1: COSTLY})]
)
def test_a_place_that_is_not_a_rejected_line_is_refused(
    s: Session, rejected: list[int], corrections: dict[int, str]
):
    _ = interviewed(s)
    before = s.events()
    with pytest.raises(CheckRefused):
        check(s, rejected, corrections)
    assert s.events() == before


def test_a_view_is_checked_again_only_when_a_later_analysis_changed_it(s: Session):
    """One check per showing that changed. Under the analysis it was given under (one that read the session up to
    before the check): never again. A later analysis (it read the check) that shows no line the person has not
    answered: not again. A later one that reads something new (here, their own correction, by a grown form): a new
    showing, of the lines as they then stand."""
    _ = interviewed(s)
    assert due(s.events(), lines(state(s), s.events()), 0)
    check(s, [1], {1: FINE})  # no form reads the correction yet
    once = s.events()
    assert not due(once, lines(state(s), s.events()), 0)
    with pytest.raises(CheckRefused):
        check(s)
    read = once[-1].seq  # a later analysis read the session up to here
    s.reader = LaterGrammar()
    assert [line[3] for line in lines(state(s), s.events())] == [
        "nobody owns it",
        "handoffs",
    ]
    assert not due(once, lines(state(s), s.events()), read)
    with pytest.raises(CheckRefused):
        check(s, since=read)
    assert s.events() == once
    s.reader = LaterReads()
    shown = lines(state(s), s.events())
    assert [line[3] for line in shown] == ["nobody owns it", "fine for us", "handoffs"]
    assert due(once, shown, read)
    check(s, since=read)
    showings = [e for e in s.events() if e.kind == "recap"]
    assert [e.grammar for e in showings] == ["g-fake", "g-grown"]
    assert showings[1].lines == shown
    assert records(s)[1][0] == "yes"
    assert statuses(s)["too slow"] == "reopened"  # what was rejected stays so
    assert statuses(s)["fine for us"] == "confirmed"
    assert not due(s.events(), lines(state(s), s.events()), read)


def test_a_later_analysis_that_reads_a_correction_under_the_same_grammar_opens_the_view(
    s: Session,
):
    """An analysis can change a view without changing the grammar: it notes a reading of a correction no form read
    (an ``agent_fill`` naming the correction's turn). The view is open again under that analysis (it read the session
    up to its note), and not under the one before it."""
    _ = interviewed(s)
    check(s, [1], {1: FINE})
    before = s.events()
    turn = before[-1].seq  # the correction's turn
    start = FINE.index("fine for us")
    s.log.append(
        Event(
            "agent_fill",
            s.session,
            before[0].person,
            TOPIC,
            turn + 1,
            state="position",
            about="decentralization",
            span=(start, start + len("fine for us")),
            model="m-analyst",
            turn=turn,
        )
    )
    shown = lines(state(s), s.events())
    assert [line[3] for line in shown] == ["nobody owns it", "fine for us", "handoffs"]
    assert not due(
        s.events(), shown, before[0].seq
    )  # the analysis the check was given under
    assert due(
        s.events(), shown, turn + 1
    )  # the one that read the check and noted the reading
    check(s, since=turn + 1)
    assert statuses(s)["fine for us"] == "confirmed"


def test_a_correction_is_unread_until_a_reading_from_its_own_turn_stands_at_its_place(
    s: Session,
):
    """A member check's corrections (``recap.corrections``): each correction turn with the line's place it answers,
    and whether a reading from that turn stands there: a form's reading, or the analyst's note of it."""
    _ = interviewed(s)
    check(s, [1, 2], {1: FINE, 2: COSTLY})
    found = corrections(s.events(), state(s))
    assert [(a.state, a.text, w.text, read) for a, w, read in found] == [
        ("position", "too slow", FINE, False),
        (
            "reason",
            "handoffs",
            COSTLY,
            False,
        ),  # read as a position, not at the reason's place
    ]


def test_a_correction_no_form_reads_leaves_the_line_rejected_and_keeps_its_words(
    s: Session,
):
    _ = interviewed(s)
    check(s, [1], {1: FINE})
    assert records(s)[0][1][1] == (1, "rejection", ("cxn.test.hold",))
    assert [e.text for e in s.events() if e.kind == "said"][-1] == FINE
    assert statuses(s)["too slow"] == "reopened"


def test_an_engine_failure_during_a_member_check_logs_nothing(s: Session):
    _ = interviewed(s)
    before = s.events()
    s.reader.fail = True
    with pytest.raises(EngineUnavailable):
        check(s, [1], {1: COSTLY})
    assert s.events() == before
    s.reader.fail = False
    check(s, [1], {1: COSTLY})
    assert statuses(s)["too costly"] == "proposed"


class FailsOnce(InputLog):
    """An input log whose first write fails, and which counts its writes."""

    def __init__(self, path: Path) -> None:
        super().__init__(path)
        self.fail: bool = True
        self.writes: list[int] = []

    def extend(self, events: Sequence[Event]) -> None:
        if self.fail:
            self.fail = False
            raise OSError("the log could not be written")
        self.writes.append(len(events))
        super().extend(events)


def test_a_member_check_is_one_write_so_a_failed_write_leaves_none_of_it(s: Session):
    """The showing, the answer, its record, its grades and the correction turns are one write: when it fails nothing
    of the check is on the log, and the check given again lands whole, the correction kept."""
    _ = interviewed(s)
    before = s.events()
    log = FailsOnce(s.log.path)
    with pytest.raises(OSError):
        check(s, [1, 2], {1: COSTLY}, log=log)
    assert s.events() == before
    check(s, [1, 2], {1: COSTLY}, log=log)
    assert log.writes == [8]  # recap, said, answered, three grades, asked, said
    assert statuses(s) == {
        "nobody owns it": "confirmed",
        "too slow": "withdrawn",
        "too costly": "proposed",
        "handoffs": "reopened",
    }
    assert [e.text for e in s.events() if e.kind == "said"][-1] == COSTLY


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
    check(s)
    (entry,) = [f for fills in state(s).fills.values() for f in fills]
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
    check(s)
    assert set(statuses(s).values()) == {"confirmed"}
    assert credits(s) == [("elaborated_yes", ())]


def test_a_checked_session_is_closed_on_resume(s: Session):
    _ = interviewed(s)
    check(s, [1], {1: COSTLY})
    before = s.events()
    again = s.new_harness()
    _ = again.start()
    assert again.places() == []
    assert again.next() == Move("close", text=CLOSING_LINE)
    assert s.events() == before
    assert again.state() == state(s)
