"""No stand-alone echo and no check: the reading is carried in the next question (uptake), whoever read it. And the
person's view (``recap.lines``, ``recap.layout``): what a page shows them at their member check, after the interview
(``test_member_check`` tests the check itself).

Every test runs without the engine, on the harness tests' fake reader and invented sentences (``test_harness``)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from construction_games.interview.harness import Move, wording_refused
from construction_games.interview.log import Event, InputLog
from construction_games.interview.policy import CLOSING_LINE
from construction_games.interview.recap import (
    corrections,
    due,
    layout,
    lines,
    parents,
    rivals,
    showings,
)
from construction_games.interview.state import Read, Refused, SessionState, fold
from tests.interview.test_harness import (
    BECAUSE,
    HOLD,
    MEANING,
    PERSON,
    SESSION,
    TOPIC,
    Session,
    effect,
    read_of,
    reply,
    said_seq,
    unread,
)


@pytest.fixture
def s(tmp_path: Path) -> Session:
    return Session(tmp_path)


# -- no echo, and the reading carried in the next question ------------------------------------------------------------


def test_no_echo_after_a_fill(s: Session):
    moves = [s.opened(), *s.exchange(MEANING, HOLD, BECAUSE)]
    assert [m.kind for m in moves] == ["ask"] * 4
    assert {e.kind for e in s.events()} == {"asked", "said"}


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
    for allowed in (
        "When you say “too slow”, why is that?",
        "Why is it too slow?",
        "too slow: why?",
    ):
        assert wording_refused(move, allowed) is None
    for wording in (
        "When you say it is slow, why is that?",
        "Why is it Too Slow?",
        "Why do you see it that way?",
        "Why is it too slower?",  # the words must stand whole: altered, not carried
        "Why is it ttoo slow?",
        "",
    ):
        assert wording_refused(move, wording) == Refused("quote_dropped")
    # a question that carries nothing may be worded freely; a line the harness gives is said exactly
    assert wording_refused(Move("ask", "meaning", TOPIC), "What is it to you?") is None
    close = Move("close", text=CLOSING_LINE)
    assert wording_refused(close, CLOSING_LINE) is None
    assert wording_refused(close, "Thanks, that is all!") == Refused("not_the_text")


# -- the person's view ---------------------------------------------------------------------------------------------------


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
    "t-dead": [
        read_of("t-dead", effect("hold", "rollups", "a dead end", "t"), reply="no")
    ],
}


def _tree_read(text: str, asked: tuple[str, str] | None) -> list[Read]:
    del asked
    return list(TREE.get(text, [unread(text)]))


def ev(seq: int, kind: str, **fields: object) -> Event:
    return Event(kind, SESSION, PERSON, TOPIC, seq, **fields)  # pyright: ignore[reportArgumentType]


def test_the_view_lists_every_live_fill_once_in_tree_order():
    """Every placed entry neither rejected (reopened) nor withdrawn, once, the meaning first and then each position
    with what hangs under it, whatever the order of arrival; an unattached entry (a reason on a subject nobody holds a
    view on) is not listed. Two member checks, each of one line shown: the first rejects it, the second corrects it
    (the correction is the turn at the line's place that follows)."""
    events = [
        ev(1, "said", text="t-meaning"),
        ev(2, "said", text="t-two"),
        ev(3, "said", text="t-rollups"),
        ev(4, "said", text="t-more"),
        ev(5, "recap", lines=(("position", "decentralization", 4, "too old", None),)),
        ev(6, "said"),
        ev(7, "answered", turn=6, reply="no", answers=((0, "rejection", ()),)),
        ev(8, "recap", lines=(("position", "rollups", 3, "the way forward", None),)),
        ev(9, "said"),
        ev(10, "answered", turn=9, reply="no", answers=((0, "correction", ()),)),
        ev(11, "asked", state="position", about="rollups"),
        ev(12, "said", text="t-dead"),
    ]  # fmt: skip
    state = fold(events, _tree_read, TOPIC)
    assert [f.text for f in state.unattached] == ["no owner"]
    listed = lines(state, events)
    assert listed == (
        ("meaning", TOPIC, 1, "nobody owns it", None),
        ("position", "decentralization", 2, "too slow", None),
        ("reason", "decentralization", 2, "handoffs", None),
        ("example", "decentralization", 4, "the queue", None),
        ("position", "rollups", 12, "a dead end", None),
        ("reason", "rollups", 4, "the fees", None),
    )
    assert layout(state, listed) == (0, 1, 2, 3, 1, 2)


def test_the_first_of_two_records_for_one_answer_is_the_record():
    """A malformed log with two ``answered`` records for one member check: the first is the record."""
    shown = (
        ("meaning", TOPIC, 1, "nobody owns it", None),
        ("position", "decentralization", 2, "too slow", None),
    )
    events = [
        ev(1, "said", text="t-meaning"),
        ev(2, "said", text="t-two"),
        ev(3, "recap", lines=shown),
        ev(4, "said"),
        ev(5, "answered", turn=4, reply="no", answers=((0, "rejection", ()),)),
        ev(6, "answered", turn=4, reply="yes", answers=((0, "bare_yes", ()), (1, "bare_yes", ()))),
    ]  # fmt: skip
    state = fold(events, _tree_read, TOPIC)
    statuses = {f.text: f.status for fills in state.fills.values() for f in fills}
    assert statuses == {
        "nobody owns it": "reopened",
        "too slow": "proposed",
        "handoffs": "proposed",
    }


LAYOUT: dict[str, list[Read]] = {
    "t-meaning": TREE["t-meaning"],
    "t-slow": [read_of("t-slow", effect("hold", "decentralization", "too slow", "t"))],
    "t-why1": [
        read_of("t-why1", effect("ground", "decentralization", "handoffs", "t"))
    ],
    "t-eg1": [
        read_of("t-eg1", effect("exemplify", "decentralization", "the queue", "t"))
    ],
    "t-why2": [
        read_of("t-why2", effect("ground", "decentralization", "the fees", "t"))
    ],
    "t-eg2": [
        read_of("t-eg2", effect("exemplify", "decentralization", "gas spikes", "t"))
    ],
    "t-rollups": [
        read_of(
            "t-rollups",
            effect("hold", "rollups", "the way forward", "t"),
            effect("ground", "rollups", "cheap", "t"),
        )
    ],
    "no": [reply("no")],
}


def _layout_read(text: str, asked: tuple[str, str] | None) -> list[Read]:
    del asked
    return list(LAYOUT.get(text, [unread(text)]))


def test_an_example_sits_under_its_own_reason_and_an_orphan_at_the_top():
    """An example is keyed by its subject, shared by every reason on it: it is listed under the reason that was the
    latest given when the example came. A reason whose position was rejected (its key still live, the position not
    listed) is listed at the top level, not under the position before it."""
    texts = ("t-meaning", "t-slow", "t-why1", "t-eg1", "t-why2", "t-eg2", "t-rollups")
    events = [ev(seq, "said", text=text) for seq, text in enumerate(texts, start=1)]
    events += [
        ev(8, "recap", lines=(("position", "rollups", 7, "the way forward", None),)),
        ev(9, "said"),
        ev(10, "answered", turn=9, reply="no", answers=((0, "rejection", ()),)),
    ]  # fmt: skip
    state = fold(events, _layout_read, TOPIC)
    listed = lines(state, events)
    assert [line[3] for line in listed] == [
        "nobody owns it",
        "too slow",
        "handoffs",
        "the queue",
        "the fees",
        "gas spikes",
        "cheap",
    ]
    assert layout(state, listed) == (0, 1, 2, 3, 2, 3, 0)


def test_an_example_whose_own_reason_is_not_listed_is_at_the_top_level_at_the_end():
    """The own reason of "gas spikes" is "the fees" (the latest reason given in or before its turn), rejected at a
    member check; "handoffs", an earlier reason on the same subject, is listed. The example is never put under it: it
    is a top-level row after every other line, so the next position's rows do not look like its children."""
    texts = ("t-meaning", "t-slow", "t-why1", "t-eg1", "t-why2", "t-eg2")
    events = [ev(seq, "said", text=text) for seq, text in enumerate(texts, start=1)]
    events += [
        ev(7, "recap", lines=(("reason", "decentralization", 5, "the fees", None),)),
        ev(8, "said"),
        ev(9, "answered", turn=8, reply="no", answers=((0, "rejection", ()),)),
        ev(10, "said", text="t-rollups"),
    ]  # fmt: skip
    state = fold(events, _layout_read, TOPIC)
    listed = lines(state, events)
    assert [line[3] for line in listed] == [
        "nobody owns it",
        "too slow",
        "handoffs",
        "the queue",
        "the way forward",
        "cheap",
        "gas spikes",
    ]
    assert layout(state, listed) == (0, 1, 2, 3, 1, 2, 0)


# -- a statement appears once, with the line it hangs from -----------------------------------------------------------

#: one meaning read twice, the inner words and the whole clause: one statement
ONCE = "Decentralization means nobody owns the network."
SLOW = "Decentralization is too slow."
#: two reasons of one turn whose words do not overlap: two statements
TWO_REASONS = "Because of the fees and the handoffs."
#: one sentence read at two places, a meaning and a reason: two statements
BOTH_PLACES = "Because the queue never moves."
EXAMPLE = "For example the queue at the bridge."
LONE = "It is the handoffs."
INNER = ("meaning", TOPIC, 1, "nobody owns", None)
STANDS = ("meaning", TOPIC, 1, "nobody owns the network", None)

STATEMENTS: dict[str, list[Read]] = {
    MEANING: [read_of(MEANING, effect("mean", TOPIC, "nobody owns it", MEANING))],
    ONCE: [
        read_of(
            ONCE,
            effect("mean", TOPIC, "nobody owns", ONCE),
            effect("mean", TOPIC, "nobody owns the network", ONCE),
        )
    ],
    SLOW: [read_of(SLOW, effect("hold", "decentralization", "too slow", SLOW))],
    TWO_REASONS: [
        read_of(
            TWO_REASONS,
            effect("ground", "decentralization", "the fees", TWO_REASONS),
            effect("ground", "decentralization", "the handoffs", TWO_REASONS),
        )
    ],
    BOTH_PLACES: [
        read_of(
            BOTH_PLACES,
            effect("mean", TOPIC, "the queue never moves", BOTH_PLACES),
            effect("ground", "decentralization", "the queue never moves", BOTH_PLACES),
        )
    ],
    EXAMPLE: [
        read_of(
            EXAMPLE,
            effect("exemplify", "decentralization", "the queue at the bridge", EXAMPLE),
        )
    ],
    LONE: [read_of(LONE, effect("ground", "decentralization", "the handoffs", LONE))],
}


def _statements_read(text: str, asked: tuple[str, str] | None) -> list[Read]:
    del asked
    return list(STATEMENTS.get(text, [unread(text)]))


def told(*texts: str) -> tuple[SessionState, list[Event]]:
    """A session of ``texts``, said in turn from seq 1, folded with ``STATEMENTS``: its state and its events."""
    events = [ev(seq, "said", text=text) for seq, text in enumerate(texts, start=1)]
    return fold(events, _statements_read, TOPIC), events


def test_overlapping_readings_of_one_state_and_turn_are_one_line():
    """The two readings of the meaning overlap: one line, the reading that stands (the later one). Two reasons of one
    turn whose words do not overlap stay two lines."""
    state, events = told(ONCE, SLOW, TWO_REASONS)
    listed = lines(state, events)
    assert len([line for line in listed if line[0] == "meaning"]) == 1
    assert listed == (
        STANDS,
        ("position", "decentralization", 2, "too slow", None),
        ("reason", "decentralization", 3, "the fees", None),
        ("reason", "decentralization", 3, "the handoffs", None),
    )
    assert layout(state, listed) == (0, 1, 2, 2)


def test_one_sentence_read_at_two_places_stays_two_lines():
    state, events = told(ONCE, SLOW, BOTH_PLACES)
    listed = lines(state, events)
    assert {line[0] for line in listed} >= {"meaning", "reason"}
    assert [line[0] for line in listed if line[3] == "the queue never moves"] == ["meaning", "reason"]  # fmt: skip


def test_the_rivals_of_a_line_are_the_other_readings_of_its_statement():
    state, events = told(ONCE, SLOW)
    assert rivals(state, events, STANDS) == (INNER,)
    assert rivals(state, events, INNER) == (STANDS,)
    assert rivals(state, events, ("position", "decentralization", 2, "too slow", None)) == ()  # fmt: skip


def test_a_position_and_a_meaning_hang_from_the_topic_and_an_example_from_its_reason():
    state, events = told(ONCE, SLOW, LONE, EXAMPLE)
    listed = lines(state, events)
    by_state = {line[0]: at for at, line in enumerate(listed)}
    hung = parents(state, listed)
    assert hung[by_state["meaning"]] is None and hung[by_state["position"]] is None
    assert hung[by_state["reason"]] == by_state["position"]
    assert hung[by_state["example"]] == by_state["reason"]
    assert layout(state, listed) == (0, 1, 2, 3)  # the depths, as they were


def test_a_line_whose_parent_is_not_listed_hangs_from_the_topic():
    """The meaning and the position were rejected at a member check (their keys still live): the reason is listed
    alone, with no line above it."""
    _, events = told(MEANING, SLOW, LONE)
    rejected = (
        ("meaning", TOPIC, 1, "nobody owns it", None),
        ("position", "decentralization", 2, "too slow", None),
    )
    events += [
        ev(4, "recap", lines=rejected),
        ev(5, "said"),
        ev(6, "answered", turn=5, reply="no", answers=((0, "rejection", ()), (1, "rejection", ()))),
    ]  # fmt: skip
    state = fold(events, _statements_read, TOPIC)
    listed = lines(state, events)
    assert listed == (("reason", "decentralization", 3, "the handoffs", None),)
    assert parents(state, listed) == (None,)  # a lone reason
    assert layout(state, listed) == (0,)


def test_each_line_hangs_from_a_line_listed_before_it():
    """Whatever the view, a parent comes before its children: a page can lay the tree out in one pass."""
    for texts in ((ONCE, SLOW, TWO_REASONS, EXAMPLE), (MEANING, SLOW, LONE, EXAMPLE, BOTH_PLACES), (EXAMPLE, ONCE)):  # fmt: skip
        state, events = told(*texts)
        listed = lines(state, events)
        hung = parents(state, listed)
        assert listed and all(p is None or p < at for at, p in enumerate(hung))


@pytest.mark.parametrize("rejected", [0, 1])
def test_a_check_recorded_before_a_statement_appeared_once_reads_as_it_did(
    rejected: int,
):
    """A member check given before the view listed statements: it showed both readings of the meaning, by their places
    in that longer list, and the person rejected one and left the other. The fold applies the record to the lines that
    showing holds, so the statuses are as they were; the view now lists the reading left as it is, once; and it is not
    open again, under the analysis it was given under or under a later one that read it."""
    old = (INNER, STANDS)
    answers = tuple((at, "rejection" if at == rejected else "elaborated_yes", ()) for at in (0, 1))  # fmt: skip
    events = [
        ev(1, "said", text=ONCE),
        ev(2, "closed"),
        ev(3, "recap", lines=old, grammar="g-old"),
        ev(4, "said"),
        ev(5, "answered", turn=4, reply="no", answers=answers),
    ]
    state = fold(events, _statements_read, TOPIC)
    statuses = {f.text: f.status for fills in state.fills.values() for f in fills}
    assert statuses == {old[rejected][3]: "reopened", old[1 - rejected][3]: "confirmed"}
    listed = lines(state, events)
    assert listed == (old[1 - rejected],)
    assert showings(events) == [events[2]]
    assert not due(events, listed, 0) and not due(events, listed, 5)
    assert corrections(events, state) == []


@pytest.mark.parametrize(
    "program", ["construction_games.web.server", "construction_games.study"]
)
def test_each_program_starts_with_no_import_circle(program: str):
    """``recap`` reads the analysis's statements: each program that imports it starts, alone, in a new process."""
    done = subprocess.run(
        [sys.executable, "-m", program, "--help"],
        capture_output=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr.decode()[-2000:]


# -- the log -----------------------------------------------------------------------------------------------------------


def test_a_recap_event_and_a_carried_question_round_trip(tmp_path: Path):
    log = InputLog(tmp_path / "log.jsonl")
    shown = (
        ("meaning", TOPIC, 2, "nobody owns it", None),
        ("position", "decentralization", 4, "too slow", None),
    )
    recap = ev(3, "recap", lines=shown, grammar="g-test")
    asked = ev(4, "asked", state="reason", about=TOPIC, text="too slow", turn=2)
    answered = ev(
        6,
        "answered",
        turn=5,
        reply="no",
        answers=((0, "elaborated_yes", ("cxn.test.mean",)), (1, "rejection", ())),
    )
    for event in (recap, asked, answered):
        log.append(event)
    assert log.events() == [recap, asked, answered]


def test_how_many_lines_a_showing_showed_survives_a_write_and_a_read(tmp_path: Path):
    log = InputLog(tmp_path / "log.jsonl")
    shown = (STANDS, INNER)
    recap = ev(3, "recap", lines=shown, lines_shown=1, grammar="g-test")
    log.append(recap)
    (held,) = log.events()
    assert held == recap and held.lines_shown == 1


#: a showing and a turn as a log recorded them before a showing said how many lines it showed: every field, no
#: ``lines_shown``
OLDER_LINES = (
    {"kind": "recap", "session": SESSION, "person": PERSON, "topic": TOPIC, "seq": 3, "text": None, "state": None,
     "about": None, "span": None, "model": None, "to": None, "turn": None, "grade": None, "constructions": None,
     "grammar": "g-old", "lines": [list(INNER), list(STANDS)], "reply": None, "answers": None, "chosen": None},
    {"kind": "said", "session": SESSION, "person": PERSON, "topic": TOPIC, "seq": 4, "text": "it’s “mine”",
     "state": None, "about": None, "span": None, "model": None, "to": None, "turn": None, "grade": None,
     "constructions": None, "grammar": None, "lines": None, "reply": None, "answers": None, "chosen": None},
)  # fmt: skip


def test_an_older_log_reads_with_no_count_of_lines_shown_and_is_written_again_byte_for_byte(
    tmp_path: Path,
):
    older = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in OLDER_LINES)
    path = tmp_path / "older.jsonl"
    _ = path.write_text(older, encoding="utf-8")
    events = InputLog(path).events()
    assert [e.lines_shown for e in events] == [None, None]  # every line was shown
    again = InputLog(tmp_path / "again.jsonl")
    again.extend(events)
    assert again.path.read_bytes() == path.read_bytes()


def test_a_count_of_lines_shown_that_is_not_an_integer_is_refused(tmp_path: Path):
    path = tmp_path / "bad.jsonl"
    row = {**OLDER_LINES[0], "lines_shown": "1"}
    _ = path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="lines_shown"):
        _ = InputLog(path).events()
