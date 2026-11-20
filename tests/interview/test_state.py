"""The input log and the fold of a session's events into its state graph. No engine: the reader is a fake built from a
dict of text to reads, and every sentence here is invented."""

from __future__ import annotations

import json
import random
from dataclasses import asdict, fields, replace
from pathlib import Path
from typing import cast

import pytest

from construction_games.interview.log import Answer, Event, EventKind, InputLog
from construction_games.interview.recap import checked
from construction_games.interview.schema import Status
from construction_games.interview.state import (
    Effect,
    Fill,
    Read,
    ReadFn,
    Receipt,
    Refused,
    SessionState,
    admit_agent_fill,
    fold,
    identity,
    paired,
    squash,
)

SESSION = "s-test"
PERSON = "p-00000000"
TOPIC = "ethereum"

MEANING = "To me it is a shared computer."
HOLD = "Ethereum is too slow."
GROUND = "Because the fees are high."
GROUND_AGAIN = "Because THE fees are  high."
GROUND_OTHER = "Also nobody runs a node."
EXAMPLE = "Like the gas spike last spring."
LINK = "It is like the early web."
HOLD_ROLLUPS = "Rollups are the way forward."
GROUND_ROLLUPS = "Rollups help because the  Fees are high."
YES_BECAUSE = "Yes, because the fees are high."
UNREAD = "Honestly the docs are a mess."
CORRECTION = "No, it is too expensive."
UNKNOWN_TOOL = "I would rather not say."
AGENT_TURN = "The gas costs hurt small users."
AGENT_LINK_TURN = "It reminds me of the early web."
AGENT_MEANING_TURN = "I think of it as a world computer."
SLOW_AGAIN = "Ethereum is just too slow."
TWO_REASONS = "The fees are high and nobody runs a node."
NO_SLOW = "No, ethereum is too slow."
NO_WALLETS = "No, the wallets are confusing."
NO_SLOW_AFTER_ALL = "No, too slow after all."
YES_THEN_NO = "Yes. Well, no."
NO_THEN_YES = "No. Well, yes."

A = "the fees are high"
B = "nobody runs a node"
WALLETS = "the wallets are confusing"


def receipt(tool: str, sentence: str) -> Receipt:
    return Receipt((f"cxn.test.{tool}",), "g-test", (0, len(sentence)), None)


def effect(
    tool: str, about: str, text: str, sentence: str, to: str | None = None
) -> Effect:
    return Effect(tool, about, text, to, receipt(tool, sentence))


def read_of(sentence: str, *effects: Effect) -> Read:
    return Read(sentence, effects, None, False)


def reply(word: str) -> Read:
    assert word in ("yes", "no")
    return Read(word, (), "yes" if word == "yes" else "no", False)


def no_with(sentence: str, *effects: Effect) -> Read:
    return Read(sentence, effects, "no", False)


def span_of(turn: str, words: str) -> tuple[int, int]:
    start = turn.index(words)
    return (start, start + len(words))


TABLE: dict[str, list[Read]] = {
    # the `about` of a `mean` is ignored: meaning is keyed by the session topic
    MEANING: [read_of(MEANING, effect("mean", "it", "a shared computer", MEANING))],
    HOLD: [read_of(HOLD, effect("hold", "Ethereum", "too slow", HOLD))],
    GROUND: [read_of(GROUND, effect("ground", "ethereum", A, GROUND))],
    GROUND_AGAIN: [
        read_of(
            GROUND_AGAIN,
            effect("ground", " Ethereum", "THE fees are  high", GROUND_AGAIN),
        )
    ],
    GROUND_OTHER: [
        read_of(GROUND_OTHER, effect("ground", "ethereum", B, GROUND_OTHER))
    ],
    EXAMPLE: [
        read_of(
            EXAMPLE,
            effect("exemplify", "ethereum", "the gas spike last spring", EXAMPLE),
        )
    ],
    LINK: [
        read_of(
            LINK,
            effect("link", "ethereum", "like the early web", LINK, to="the early web"),
        )
    ],
    HOLD_ROLLUPS: [
        read_of(
            HOLD_ROLLUPS, effect("hold", "rollups", "the way forward", HOLD_ROLLUPS)
        )
    ],
    GROUND_ROLLUPS: [
        read_of(
            GROUND_ROLLUPS,
            effect("ground", "rollups", "the  Fees are high", GROUND_ROLLUPS),
        )
    ],
    TWO_REASONS: [
        read_of(
            TWO_REASONS,
            effect("ground", "ethereum", A, TWO_REASONS),
            effect("ground", "ethereum", B, TWO_REASONS),
        )
    ],
    YES_BECAUSE: [
        Read(YES_BECAUSE, (effect("ground", "ethereum", A, YES_BECAUSE),), "yes", False)
    ],
    "yes": [reply("yes")],
    "no": [reply("no")],
    YES_THEN_NO: [reply("yes"), reply("no")],
    NO_THEN_YES: [reply("no"), reply("yes")],
    CORRECTION: [
        no_with(CORRECTION, effect("hold", "ethereum", "too expensive", CORRECTION))
    ],
    NO_SLOW: [no_with(NO_SLOW, effect("hold", "ethereum", "too slow", NO_SLOW))],
    NO_WALLETS: [
        no_with(NO_WALLETS, effect("ground", "ethereum", WALLETS, NO_WALLETS))
    ],
    NO_SLOW_AFTER_ALL: [
        no_with(
            NO_SLOW_AFTER_ALL,
            effect("hold", "ethereum", "too slow", NO_SLOW_AFTER_ALL),
        )
    ],
    UNKNOWN_TOOL: [
        read_of(
            UNKNOWN_TOOL, effect("decline", "ethereum", "rather not say", UNKNOWN_TOOL)
        )
    ],
}
# what every reader below reads the same way: the person's answers to a line put to them
ANSWERS = ("yes", "no", YES_THEN_NO, NO_THEN_YES, CORRECTION, NO_SLOW, NO_WALLETS)


class FakeRead:
    """A reader from a dict: a text it knows gives its reads, any other text one unread sentence. Records each call."""

    def __init__(self, table: dict[str, list[Read]]) -> None:
        self.table: dict[str, list[Read]] = table
        self.calls: list[tuple[str, tuple[str, str] | None]] = []

    def __call__(self, text: str, asked: tuple[str, str] | None) -> list[Read]:
        self.calls.append((text, asked))
        return list(self.table.get(text, [Read(text, (), None, True)]))


def reader(
    changes: dict[str, list[Read]] | None = None, drop: tuple[str, ...] = ()
) -> FakeRead:
    """The session's reader with some turns read differently (``changes``) or not at all (``drop``)."""
    table = {text: reads for text, reads in TABLE.items() if text not in drop}
    table.update(changes or {})
    return FakeRead(table)


def only(*texts: str) -> FakeRead:
    """A reader that reads the answers and ``texts``, nothing else."""
    return FakeRead({text: TABLE[text] for text in (*ANSWERS, *texts)})


def reads_nothing(text: str, _asked: tuple[str, str] | None) -> list[Read]:
    return [Read(text, (), None, True)]


SLOW = {HOLD: [read_of(HOLD, effect("hold", "ethereum", "slow", HOLD))]}
OLD_WEB = {
    LINK: [
        read_of(
            LINK,
            effect("link", "ethereum", "like the early web", LINK, to="the old web"),
        )
    ]
}
ONLY_A = {
    TWO_REASONS: [read_of(TWO_REASONS, effect("ground", "ethereum", A, TWO_REASONS))]
}
ONLY_B = {
    TWO_REASONS: [read_of(TWO_REASONS, effect("ground", "ethereum", B, TWO_REASONS))]
}


class Script:
    """Events of one session, numbered in the order they are added; ``last`` is the latest."""

    def __init__(self) -> None:
        self.events: list[Event] = []

    @property
    def last(self) -> Event:
        return self.events[-1]

    def _seq(self) -> int:
        return len(self.events) + 1

    def said(self, text: str) -> int:
        self.events.append(
            Event("said", SESSION, PERSON, TOPIC, self._seq(), text=text)
        )
        return self.last.seq

    def reply(self, text: str, read: ReadFn | None = None) -> int:
        """A turn and, when it answers a showing of one line (``listed``), its ``answered`` record right after it: what
        the turn answered of that line, decided once under the session's reader (``read``, this module's ``TABLE`` by
        default). The fold applies a record whatever decided it, so these tests write one from the turn's words (the
        live member check has none: ``Harness.member_check``): the first "yes" or "no" read in the turn answers, a yes
        confirms the line (elaborated when the turn reads anything more), a no with other words for its key corrects
        it and any other no rejects it (``recap.checked``); a turn with neither answers nothing. A turn that answers a
        question has no record. The fold applies the record under any reader."""
        pending = paired(self.events)[1]
        turn = self.said(text)
        if pending is None or pending.kind != "recap" or not pending.lines:
            return turn
        reads = (read or FakeRead(TABLE))(text, None)
        reply = next((r.reply for r in reads if r.reply is not None), None)
        answers: tuple[Answer, ...] = ()
        if reply == "yes":
            more = any(r.effects for r in reads)
            answers = ((0, "elaborated_yes" if more else "bare_yes", ()),)
        elif reply == "no":
            answers = ((0, checked(pending.lines, {0}, {0: reads}, TOPIC)[0], ()),)
        self.events.append(
            Event(
                "answered",
                SESSION,
                PERSON,
                TOPIC,
                self._seq(),
                turn=turn,
                reply=reply,
                answers=answers,
            )
        )
        return turn

    def asked(self, state: str, about: str) -> None:
        self.events.append(
            Event(
                "asked", SESSION, PERSON, TOPIC, self._seq(), state=state, about=about
            )
        )

    def listed(
        self, state: str, about: str, words: str, turn: int, to: str | None = None
    ) -> None:
        """A recap that lists one line: the words of one entry, put to the person at the member check."""
        self.events.append(
            Event(
                "recap",
                SESSION,
                PERSON,
                TOPIC,
                self._seq(),
                lines=((state, about, turn, words, to),),
            )
        )

    def agent_fill(
        self,
        state: str,
        about: str,
        span: tuple[int, int],
        model: str = "m-test",
        to: str | None = None,
    ) -> None:
        self.events.append(
            Event(
                "agent_fill",
                SESSION,
                PERSON,
                TOPIC,
                self._seq(),
                state=state,
                about=about,
                span=span,
                model=model,
                to=to,
            )
        )


def run(script: Script) -> SessionState:
    return fold(script.events, FakeRead(TABLE))


def test_a_confirmed_entry_stays_current_beside_another_reading_of_its_turn():
    """One turn gives two reasons; the first is confirmed: it stays current, though the second arrived after it. A
    reason from a later turn becomes current, as before."""
    script = held()
    turn = script.said(TWO_REASONS)
    script.listed("reason", "ethereum", A, turn)
    _ = script.reply("yes")
    state = run(script)
    current = state.current("reason", "ethereum")
    assert current is not None and (current.text, current.status) == (A, "confirmed")
    assert [f.text for f in state.entries("reason", "ethereum")] == [A, B]
    later = script.said(UNREAD)
    read = reader(
        {UNREAD: [read_of(UNREAD, effect("ground", "ethereum", WALLETS, UNREAD))]}
    )
    newer = fold(script.events, read).current("reason", "ethereum")
    assert newer is not None and (newer.text, newer.turn, newer.status) == (
        WALLETS,
        later,
        "proposed",
    )


def test_fold_ignores_closed():
    """A session's close changes no state, wherever it falls: after a recap, before the reply, and at the end."""
    script = Script()
    _ = script.said(MEANING)
    turn = script.said(HOLD)
    script.listed("position", "ethereum", "too slow", turn)
    _ = script.reply("yes")
    script.asked("reason", "ethereum")
    # room between the seqs for the closes, which the fold must step over
    events = [
        replace(e, seq=e.seq * 10, turn=None if e.turn is None else e.turn * 10)
        for e in script.events
    ]
    closes = [Event("closed", SESSION, PERSON, TOPIC, seq) for seq in (35, 55)]
    plain = fold(events, FakeRead(TABLE))
    assert fold([*events, *closes], FakeRead(TABLE)) == plain
    position = plain.current("position", "ethereum")
    assert position is not None and position.status == "confirmed"
    assert plain.status("reason", "ethereum") == "open"


def test_fold_ignores_graded():
    """A logged grade changes no state, wherever it falls: right after the reply it grades, and before the next turn."""
    script = Script()
    _ = script.said(MEANING)
    turn = script.said(HOLD)
    script.listed("position", "ethereum", "too slow", turn)
    _ = script.reply("yes")
    _ = script.said(GROUND)
    events = [
        replace(e, seq=e.seq * 10, turn=None if e.turn is None else e.turn * 10)
        for e in script.events
    ]
    grades = [
        Event(
            "graded",
            SESSION,
            PERSON,
            TOPIC,
            seq,
            grade="bare_yes",
            constructions=("cxn.test.hold",),
            grammar="g-test",
            turn=40,
        )
        for seq in (45, 47)
    ]
    plain = fold(events, FakeRead(TABLE))
    assert fold([*events, *grades], FakeRead(TABLE)) == plain
    position = plain.current("position", "ethereum")
    assert position is not None and position.status == "confirmed"


def failed(seq: int, turn: int | None) -> Event:
    return Event("failed", SESSION, PERSON, TOPIC, seq, turn=turn)


def test_a_failed_turn_answers_no_recap_line():
    """A "no" in a turn marked failed moves nothing (its record, written before the failure, is ignored) and leaves
    the recap pending; the same "no" given again in the next turn reopens the entry, once."""
    script = Script()
    _ = script.said(MEANING)
    turn = script.said(HOLD)
    script.listed("position", "ethereum", "too slow", turn)
    recap = script.last
    no = script.reply("no")
    unmarked = run(script).current("position", "ethereum")
    assert unmarked is not None and unmarked.status == "reopened"
    script.events.append(failed(script.last.seq + 1, no))
    marked = run(script).current("position", "ethereum")
    assert marked is not None
    assert (marked.status, marked.replied) == ("proposed", None)
    answers, pending = paired(script.events)
    assert answers[no] is None and pending == recap
    again = script.reply("no")
    entry = run(script).current("position", "ethereum")
    assert entry is not None and (entry.status, entry.replied) == ("reopened", again)
    assert paired(script.events) == (
        {1: None, 2: None, no: None, again: recap},
        None,
    )


def test_a_failed_turn_answers_no_question():
    """A turn marked failed is read with no ``asked``, declines nothing (no asked-empty mark) and leaves the question
    pending: the next turn is read with it."""
    script = Script()
    _ = script.said(MEANING)
    _ = script.said(HOLD)
    script.asked("reason", "ethereum")
    lost = script.said(UNREAD)
    script.events.append(failed(lost + 1, lost))
    read = FakeRead(TABLE)
    state = fold(script.events, read)
    assert state.asked_empty == set() and state.gaps == [(lost, None)]
    assert read.calls[-1] == (UNREAD, None)
    assert state.status("reason", "ethereum") == "open"
    _ = script.said(GROUND)
    read = FakeRead(TABLE)
    reason = fold(script.events, read).current("reason", "ethereum")
    assert reason is not None and reason.text == A
    assert read.calls[-1] == (GROUND, ("reason", "ethereum"))


def test_a_failed_turns_words_are_still_read_on_replay():
    """A failed turn says "no" and another position: the listed entry is not withdrawn or reopened (the turn answers
    nothing), and the other position is read from it as an ordinary proposed entry."""
    script = Script()
    _ = script.said(MEANING)
    turn = script.said(HOLD)
    script.listed("position", "ethereum", "too slow", turn)
    lost = script.said(CORRECTION)
    script.events.append(failed(lost + 1, lost))
    entries = run(script).entries("position", "ethereum")
    assert [(f.text, f.turn, f.status, f.replied, f.source) for f in entries] == [
        ("too slow", turn, "proposed", None, "construction"),
        ("too expensive", lost, "proposed", None, "construction"),
    ]


def test_a_failed_event_must_name_its_turn():
    script = Script()
    no = script.said("no")
    with pytest.raises(ValueError, match="carries no turn"):
        _ = fold([*script.events, failed(no + 1, None)], FakeRead(TABLE))


HOLD_TURN = 2  # the seq of HOLD in `held()`


def held() -> Script:
    """A session whose meaning and position on the topic are read."""
    script = Script()
    _ = script.said(MEANING)
    _ = script.said(HOLD)
    return script


def rows(fills: list[Fill]) -> list[tuple[str, Status, str]]:
    return [(fill.text, fill.status, fill.source) for fill in fills]


def every(state: SessionState) -> list[Fill]:
    """Every entry of a state, placed or waiting."""
    placed = [fill for fills in state.fills.values() for fill in fills]
    return [*placed, *state.unattached]


def the_one(
    state: SessionState,
    kind: str,
    about: str,
    turn: int,
    words: str,
    to: str | None = None,
) -> Fill:
    """The single entry with that identity; fails when there is none or more than one."""
    wanted = (kind, squash(about), turn, squash(words), squash(to) if to else None)
    found = [fill for fill in every(state) if identity(fill) == wanted]
    assert len(found) == 1, (wanted, found)
    return found[0]


# --- basics: opening, waiting, entries ---


def test_only_the_meaning_is_open_at_the_start_and_each_fill_opens_its_children() -> (
    None
):
    script = Script()
    start = fold([], FakeRead(TABLE), topic="Ethereum")
    assert start.open() == [("meaning", TOPIC)]
    assert start.status("position", TOPIC) == "not_asked"

    _ = script.said(MEANING)
    meant = run(script)
    assert meant.current("meaning", TOPIC) is not None
    assert meant.open() == [("position", TOPIC)]
    assert meant.status("reason", TOPIC) == "not_asked"

    _ = script.said(HOLD)
    state = run(script)
    assert state.open() == [
        ("reason", TOPIC),
        ("objection", TOPIC),
        ("condition", TOPIC),
        ("link", TOPIC),
    ]
    assert state.status("example", TOPIC) == "not_asked"

    _ = script.said(GROUND)
    grounded = run(script)
    assert grounded.status("example", TOPIC) == "open"
    assert grounded.open() == [
        ("objection", TOPIC),
        ("example", TOPIC),
        ("condition", TOPIC),
        ("link", TOPIC),
    ]


def test_a_fill_before_its_parent_waits_then_is_placed() -> None:
    script = Script()
    _ = script.said(MEANING)
    turn = script.said(GROUND)
    early = run(script)
    assert [(f.state, f.text, f.source, f.turn) for f in early.unattached] == [
        ("reason", A, "construction", turn)
    ]
    assert early.fills.get(("reason", TOPIC)) is None
    assert early.status("reason", TOPIC) == "not_asked"

    _ = script.said(HOLD)
    state = run(script)
    assert state.unattached == []
    reason = state.current("reason", TOPIC)
    assert reason is not None
    assert (reason.text, reason.status, reason.source, reason.turn) == (
        A,
        "proposed",
        "construction",
        turn,
    )
    assert reason.receipt is not None
    assert state.status("example", TOPIC) == "open"


def test_a_chain_of_reason_then_example_attaches_in_one_fold() -> None:
    script = Script()
    _ = script.said(MEANING)
    _ = script.said(EXAMPLE)
    _ = script.said(GROUND)
    early = run(script)
    assert [f.state for f in early.unattached] == ["example", "reason"]

    _ = script.said(HOLD)
    state = run(script)
    assert state.unattached == []
    example = state.current("example", TOPIC)
    assert example is not None and example.text == "the gas spike last spring"


def test_focus_is_the_key_the_person_last_filled_not_an_attached_child() -> None:
    script = Script()
    _ = script.said(MEANING)
    _ = script.said(GROUND)
    assert run(script).focus == ("meaning", TOPIC)
    _ = script.said(HOLD)
    state = run(script)
    assert state.current("reason", TOPIC) is not None
    assert state.focus == ("position", TOPIC)
    assert fold([], FakeRead(TABLE), topic=TOPIC).focus is None


def test_a_reply_entry_does_not_move_the_focus() -> None:
    script = held()
    _ = script.said(GROUND)
    script.listed("position", TOPIC, "too slow", HOLD_TURN)
    _ = script.reply("yes")
    for read in (reader(), reader(SLOW), reader(drop=(HOLD,))):
        assert fold(script.events, read).focus == ("reason", TOPIC)


def test_a_second_reason_is_a_second_entry_and_a_repeat_adds_nothing() -> None:
    script = held()
    _ = script.said(GROUND)
    _ = script.said(GROUND_OTHER)
    state = run(script)
    assert rows(state.fills[("reason", TOPIC)]) == [
        (A, "proposed", "construction"),
        (B, "proposed", "construction"),
    ]
    assert state.entries("reason", " Ethereum") == state.fills[("reason", TOPIC)]
    current = state.current("reason", TOPIC)
    assert current is not None and current.text == B
    assert state.status("reason", TOPIC) == "proposed"

    _ = script.said(GROUND_AGAIN)
    repeated = run(script)
    assert repeated.fills[("reason", TOPIC)] == state.fills[("reason", TOPIC)]
    assert repeated.focus == ("reason", TOPIC)


def test_texts_that_differ_are_different_entries_even_when_one_contains_the_other() -> (
    None
):
    script = held()
    turn = script.said(GROUND)
    script.agent_fill("reason", TOPIC, span_of(GROUND, "fees are high"))
    state = run(script)
    assert [
        (f.text, f.source, f.turn, f.also_agent) for f in state.fills[("reason", TOPIC)]
    ] == [
        (A, "construction", turn, False),
        ("fees are high", "agent", turn, False),
    ]


def test_a_link_keeps_its_target_read_by_a_construction_and_by_the_agent() -> None:
    script = held()
    _ = script.said(LINK)
    _ = script.said(AGENT_LINK_TURN)
    script.agent_fill(
        "link", TOPIC, span_of(AGENT_LINK_TURN, "the early web"), to="early web"
    )
    state = run(script)
    assert [(f.source, f.text, f.to) for f in state.entries("link", TOPIC)] == [
        ("construction", "like the early web", "the early web"),
        ("agent", "the early web", "early web"),
    ]


def test_a_reason_equal_to_one_under_another_position_carries_same_as() -> None:
    script = held()
    _ = script.said(GROUND)
    _ = script.said(HOLD_ROLLUPS)
    _ = script.said(GROUND_ROLLUPS)
    state = run(script)
    first = state.current("reason", TOPIC)
    second = state.current("reason", "Rollups")
    assert first is not None and second is not None
    assert first.same_as is None
    assert second.same_as == f"reason|{TOPIC}"
    assert second.text == "the  Fees are high"
    assert second.about == "rollups"


def test_asked_empty_needs_a_reachable_key_without_entries() -> None:
    script = Script()
    _ = script.said(MEANING)
    script.asked("reason", TOPIC)
    _ = script.said(UNREAD)
    early = fold(script.events, reader())
    assert early.status("reason", TOPIC) == "not_asked"
    assert early.open() == [("position", TOPIC)]

    # the mark is kept: once the position is live the reason is asked-and-empty
    _ = script.said(HOLD)
    later = run(script)
    assert later.status("reason", TOPIC) == "asked_empty"
    assert ("reason", TOPIC) in later.open()

    _ = script.said(GROUND)
    assert run(script).status("reason", TOPIC) == "proposed"


def test_an_answer_that_fills_another_key_leaves_the_asked_one_asked_empty() -> None:
    script = held()
    script.asked("reason", TOPIC)
    _ = script.said(LINK)
    state = run(script)
    assert state.status("reason", TOPIC) == "asked_empty"
    assert state.status("link", TOPIC) == "proposed"
    assert state.gaps == []


def test_an_unread_answer_is_a_gap_carrying_the_asked_state() -> None:
    script = held()
    script.asked("reason", " Ethereum")
    answer = script.said(UNREAD)
    read = FakeRead(TABLE)
    state = fold(script.events, read)
    assert read.calls[-1] == (UNREAD, ("reason", TOPIC))
    assert state.gaps == [(answer, "reason")]
    assert state.status("reason", TOPIC) == "asked_empty"
    assert ("reason", TOPIC) in state.open()

    unasked = script.said(UNREAD)
    later = run(script)
    assert later.gaps == [(answer, "reason"), (unasked, None)]


def test_a_question_about_no_known_state_is_no_question() -> None:
    script = held()
    script.asked("no-such-state", TOPIC)
    _ = script.said(UNREAD)
    read = FakeRead(TABLE)
    state = fold(script.events, read)
    assert read.calls[-1] == (UNREAD, None)
    assert state.gaps == [(4, None)]
    assert state.open() == run(held()).open()


# --- what raises ---


def test_an_effect_of_an_unknown_tool_raises() -> None:
    script = held()
    _ = script.said(UNKNOWN_TOOL)
    with pytest.raises(ValueError, match="decline"):
        _ = run(script)


def test_an_unknown_event_kind_raises() -> None:
    script = held()
    script.events.append(
        Event(
            cast(EventKind, cast(object, "noted")), SESSION, PERSON, TOPIC, 3, text="x"
        )
    )
    with pytest.raises(ValueError, match="noted"):
        _ = run(script)


def test_two_sessions_raise() -> None:
    script = held()
    script.events.append(Event("said", "s-other", PERSON, TOPIC, 3, text=HOLD))
    with pytest.raises(ValueError, match="one session"):
        _ = run(script)


def test_two_events_with_one_seq_raise() -> None:
    script = held()
    script.events.append(Event("said", SESSION, PERSON, TOPIC, 2, text=GROUND))
    with pytest.raises(ValueError, match="seq"):
        _ = run(script)


def test_the_fold_reads_no_check_of_an_older_version() -> None:
    """A ``reflected`` event is an older version's check: the log still parses it (so the harness can refuse the
    session), and the fold raises on it."""
    check = Event(
        "reflected",
        SESSION,
        PERSON,
        TOPIC,
        3,
        text="too slow",
        state="position",
        about=TOPIC,
        turn=HOLD_TURN,
    )
    with pytest.raises(ValueError, match="reflected"):
        _ = fold([*held().events, check], FakeRead(TABLE))


def test_fold_takes_the_topic_when_there_are_no_events() -> None:
    assert fold([], FakeRead(TABLE), topic="ethereum").open() == [("meaning", TOPIC)]
    assert fold([], FakeRead(TABLE)).open() == []
    with pytest.raises(ValueError, match="topic"):
        _ = fold(held().events, FakeRead(TABLE), topic="cosmolocalism")
    assert fold(held().events, FakeRead(TABLE), topic=" Ethereum").topic == TOPIC


# --- agent fills ---


def test_an_agent_fill_is_an_entry_with_its_model_and_the_span_text() -> None:
    script = held()
    turn = script.said(AGENT_TURN)
    script.agent_fill("reason", TOPIC, (4, 13), model="m-scripted")
    state = run(script)
    fill = state.current("reason", TOPIC)
    assert fill is not None
    assert fill.text == AGENT_TURN[4:13] == "gas costs"
    assert (fill.status, fill.source, fill.receipt, fill.model, fill.turn) == (
        "proposed",
        "agent",
        None,
        "m-scripted",
        turn,
    )
    assert (fill.also_agent, fill.replied, fill.to) == (False, None, None)
    assert state.focus == ("reason", TOPIC)


def test_an_agent_fill_with_a_bad_span_state_or_no_turn_is_skipped() -> None:
    script = held()
    _ = script.said(AGENT_TURN)
    before = run(script)
    end = len(AGENT_TURN)
    for span in ((0, end + 5), (-1, 3), (6, 6), (9, 4)):
        bad = Script()
        bad.events = list(script.events)
        bad.agent_fill("reason", TOPIC, span)
        assert run(bad) == before, span
    script.agent_fill("no-such-state", TOPIC, (4, 13))
    assert run(script) == before

    alone = Script()
    alone.agent_fill("meaning", TOPIC, (0, 3))
    folded = run(alone)
    assert folded.fills == {} and folded.unattached == []


def test_a_whitespace_span_is_refused_and_skipped() -> None:
    script = held()
    _ = script.said(AGENT_TURN)
    turn = script.last
    before = run(script)
    blank = span_of(AGENT_TURN, " ")
    assert admit_agent_fill(before, turn, "reason", TOPIC, blank) == Refused(
        "span_not_in_turn"
    )
    script.agent_fill("reason", TOPIC, blank)
    assert run(script) == before

    # a construction effect with no words is skipped the same way
    wordless = {
        AGENT_TURN: [read_of(AGENT_TURN, effect("ground", "ethereum", " ", AGENT_TURN))]
    }
    state = fold(script.events, reader(wordless))
    assert state.fills == before.fills and state.unattached == []
    assert state.gaps == []


def test_a_recap_line_with_blank_words_does_not_raise() -> None:
    script = held()
    turn = script.said(AGENT_TURN)
    script.agent_fill("reason", TOPIC, span_of(AGENT_TURN, " "))
    script.listed("reason", TOPIC, " ", turn)
    _ = script.said("yes")
    script.listed("no-such-state", TOPIC, "too slow", HOLD_TURN)
    _ = script.said("no")
    for read in (reader(), reader(SLOW), only(), reads_nothing):
        state = fold(script.events, read)
        assert all(squash(fill.text) for fill in every(state))
        assert all(fill.replied is None for fill in every(state))
    assert run(script).fills == run(held()).fills


def test_admit_agent_fill_gives_each_refusal_and_none() -> None:
    assert admit_agent_fill(
        fold([], FakeRead(TABLE), topic=TOPIC), None, "meaning", TOPIC, (0, 3)
    ) == Refused("no_turn")

    script = Script()
    _ = script.said(MEANING)
    _ = script.said(AGENT_TURN)
    turn = script.last
    state = run(script)
    end = len(AGENT_TURN)
    for span in ((0, end + 5), (-1, 3), (6, 6), (9, 4)):
        assert admit_agent_fill(state, turn, "position", TOPIC, span) == Refused(
            "span_not_in_turn"
        )
    for name in ("reason", "example", "no-such-state"):
        assert admit_agent_fill(state, turn, name, TOPIC, (4, 13)) == Refused(
            "state_not_open"
        ), name
    assert admit_agent_fill(state, turn, "position", TOPIC, (0, end)) is None
    # a reachable key that already has entries admits another: people give several reasons
    assert admit_agent_fill(state, turn, "meaning", TOPIC, (4, 13)) is None


def test_an_agent_fill_is_never_judged_against_a_status() -> None:
    script = Script()
    _ = script.said(MEANING)
    turn = script.said(AGENT_TURN)
    script.agent_fill("reason", TOPIC, (4, 13))
    script.agent_fill("meaning", TOPIC, (4, 13))
    state = run(script)
    assert [(f.state, f.text, f.source) for f in state.unattached] == [
        ("reason", "gas costs", "agent")
    ]
    assert rows(state.fills[("meaning", TOPIC)]) == [
        ("a shared computer", "proposed", "construction"),
        ("gas costs", "proposed", "agent"),
    ]

    _ = script.said(HOLD)
    attached = run(script)
    assert attached.unattached == []
    reason = attached.current("reason", TOPIC)
    assert reason is not None
    assert (reason.text, reason.source, reason.model, reason.turn) == (
        "gas costs",
        "agent",
        "m-test",
        turn,
    )


def test_an_agent_fill_survives_a_reader_that_reads_nothing() -> None:
    script = Script()
    _ = script.said(AGENT_MEANING_TURN)
    script.agent_fill("meaning", "it", (17, 33))
    _ = script.said(MEANING)
    turn = script.said(AGENT_TURN)
    script.agent_fill("reason", TOPIC, (4, 13))
    for read in (FakeRead(TABLE), reads_nothing):
        state = fold(script.events, read)
        first = state.fills[("meaning", TOPIC)][0]
        assert (first.text, first.source, first.receipt, first.about) == (
            "a world computer",
            "agent",
            None,
            TOPIC,
        )
        assert [(f.state, f.text, f.source, f.turn) for f in state.unattached] == [
            ("reason", "gas costs", "agent", turn)
        ]
    assert len(fold(script.events, FakeRead(TABLE)).fills[("meaning", TOPIC)]) == 2
    assert len(fold(script.events, reads_nothing).fills[("meaning", TOPIC)]) == 1


def test_a_construction_and_the_agent_reading_the_same_words_are_one_entry() -> None:
    script = held()
    turn = script.said(GROUND_AGAIN)
    script.agent_fill(
        "reason", TOPIC, span_of(GROUND_AGAIN, "THE fees are  high"), model="m-scripted"
    )
    same = {
        GROUND_AGAIN: [
            read_of(GROUND_AGAIN, effect("ground", "ethereum", A, GROUND_AGAIN))
        ]
    }
    state = fold(script.events, reader(same))
    reasons = state.fills[("reason", TOPIC)]
    assert [(f.text, f.source, f.also_agent, f.model, f.turn) for f in reasons] == [
        (A, "construction", True, "m-scripted", turn)
    ]
    assert reasons[0].receipt is not None

    # under a reader that does not read the turn, the agent's reading stands alone
    alone = fold(script.events, reader(drop=(GROUND_AGAIN,)))
    assert [
        (f.text, f.source, f.also_agent) for f in alone.fills[("reason", TOPIC)]
    ] == [("THE fees are  high", "agent", False)]


# --- readings by a construction on trial ---


def on_trial(tool: str, about: str, text: str, sentence: str) -> Effect:
    """An effect whose receipt names a construction on trial."""
    return Effect(tool, about, text, None, replace(receipt(tool, sentence), trial=True))


#: GROUND_AGAIN read by a construction on trial, to the words the agent reads below
TRIAL_GROUND = {
    GROUND_AGAIN: [
        read_of(GROUND_AGAIN, on_trial("ground", "ethereum", A, GROUND_AGAIN))
    ]
}


def test_a_receipt_is_not_on_trial_by_default() -> None:
    assert Receipt(("cxn.test.hold",), "g-test", (0, 1), None).trial is False


def test_a_reading_on_trial_is_provisional_unless_the_agent_read_it_too() -> None:
    script = held()
    turn = script.said(GROUND_AGAIN)
    state = fold(script.events, reader(TRIAL_GROUND))
    [reason] = state.fills[("reason", TOPIC)]
    assert (reason.source, reason.also_agent, reason.provisional) == (
        "construction",
        False,
        True,
    )
    assert reason.status == "proposed"  # placed like any other reading
    position = state.current("position", TOPIC)  # a reading not on trial
    assert position is not None and position.provisional is False

    # the agent read the same words from the same turn: that reading stands on its own and the entry counts
    script.agent_fill("reason", TOPIC, span_of(GROUND_AGAIN, "THE fees are  high"))
    both = fold(script.events, reader(TRIAL_GROUND))
    [reason] = both.fills[("reason", TOPIC)]
    assert (reason.source, reason.also_agent, reason.turn, reason.provisional) == (
        "construction",
        True,
        turn,
        False,
    )
    # the agent's reading alone is never provisional
    alone = fold(script.events, reader(drop=(GROUND_AGAIN,)))
    [agent] = alone.fills[("reason", TOPIC)]
    assert (agent.source, agent.provisional) == ("agent", False)


def test_a_reply_leaves_a_reading_on_trial_provisional_and_a_reply_entry_never_is() -> (
    None
):
    script = held()
    turn = script.said(GROUND_AGAIN)
    script.listed("reason", TOPIC, A, turn)
    _ = script.reply("yes")
    # replied to like any other: confirmed, and still provisional (what leaves it out is not the fold)
    [reason] = fold(script.events, reader(TRIAL_GROUND)).fills[("reason", TOPIC)]
    assert (reason.status, reason.source, reason.provisional) == (
        "confirmed",
        "construction",
        True,
    )
    # a reader that does not read the turn: the reply's words are a reply entry, never provisional
    [reason] = fold(script.events, reader(drop=(GROUND_AGAIN,))).fills[
        ("reason", TOPIC)
    ]
    assert (reason.status, reason.source, reason.provisional) == (
        "confirmed",
        "reply",
        False,
    )


def test_provisional_is_derived_and_not_part_of_the_entry() -> None:
    fill = Fill(
        state="reason",
        about=TOPIC,
        text=A,
        turn=3,
        status="proposed",
        source="construction",
        receipt=replace(receipt("ground", GROUND), trial=True),
    )
    assert fill.provisional is True
    for source in ("agent", "reply"):
        assert replace(fill, source=source).provisional is False, source
    assert replace(fill, receipt=None).provisional is False
    assert replace(fill, also_agent=True).provisional is False
    assert replace(fill, receipt=receipt("ground", GROUND)).provisional is False
    assert "provisional" not in {f.name for f in fields(Fill)}
    assert identity(fill) == identity(replace(fill, receipt=receipt("ground", GROUND)))
    with pytest.raises(AttributeError):
        setattr(fill, "provisional", False)


def test_identity_is_key_turn_and_squashed_words_and_target() -> None:
    script = held()
    turn = script.said(LINK)
    state = run(script)
    link = state.current("link", TOPIC)
    meaning = state.current("meaning", TOPIC)
    assert link is not None and meaning is not None
    assert identity(link) == (
        "link",
        TOPIC,
        turn,
        "like the early web",
        "the early web",
    )
    assert identity(meaning) == ("meaning", TOPIC, 1, "a shared computer", None)
    assert identity(
        replace(link, text=" Like  THE early web", to="The  early web")
    ) == (identity(link))


# --- the fold as a whole ---


def test_fold_is_pure_and_does_not_depend_on_the_order_of_the_list(
    tmp_path: Path,
) -> None:
    script = Script()
    _ = script.said(MEANING)
    _ = script.said(GROUND)
    _ = script.said(HOLD)
    script.listed("position", TOPIC, "too slow", 3)
    _ = script.reply("yes")
    script.listed("reason", TOPIC, A, 2)
    _ = script.reply(NO_WALLETS)
    _ = script.said(AGENT_TURN)
    script.agent_fill("objection", TOPIC, (4, 13))
    log = InputLog(tmp_path / "nested" / "input.jsonl")
    for event in script.events:
        log.append(event)
    log.append(Event("said", "s-other", PERSON, TOPIC, 1, text=HOLD))

    events = log.events(SESSION)
    assert events == script.events
    assert len(log.events()) == len(script.events) + 1
    assert events[-1].span == (4, 13)

    for table in (TABLE, {**TABLE, **SLOW}):
        first = fold(events, FakeRead(table))
        assert fold(events, FakeRead(table)) == first
        for seed in range(5):
            shuffled = list(events)
            random.Random(seed).shuffle(shuffled)
            assert fold(shuffled, FakeRead(table)) == first
        assert first.current("objection", TOPIC) is not None


# --- replies to a recap line: each under the session's reader and under others ---


def test_yes_confirms_exactly_the_listed_words() -> None:
    script = held()
    script.listed("position", TOPIC, "too slow", HOLD_TURN)
    answer = script.reply("yes")

    same = run(script)
    assert rows(same.fills[("position", TOPIC)]) == [
        ("too slow", "confirmed", "construction")
    ]
    assert same.fills[("position", TOPIC)][0].replied == answer
    assert same.status("position", TOPIC) == "confirmed"

    other = fold(script.events, reader(SLOW))
    positions = other.fills[("position", TOPIC)]
    assert rows(positions) == [
        ("slow", "proposed", "construction"),
        ("too slow", "confirmed", "reply"),
    ]
    agreed = positions[1]
    assert (agreed.receipt, agreed.turn, agreed.replied, agreed.model) == (
        None,
        HOLD_TURN,
        answer,
        None,
    )
    assert other.status("position", TOPIC) == "proposed"

    unread = fold(script.events, reader(drop=(HOLD,)))
    assert rows(unread.fills[("position", TOPIC)]) == [
        ("too slow", "confirmed", "reply")
    ]
    assert unread.status("position", TOPIC) == "confirmed"


def test_a_reply_never_lands_on_the_same_words_from_another_turn() -> None:
    script = held()
    later = script.said(SLOW_AGAIN)
    script.listed("position", TOPIC, "too slow", HOLD_TURN)
    _ = script.reply("yes")
    again = {
        SLOW_AGAIN: [
            read_of(SLOW_AGAIN, effect("hold", "ethereum", "too slow", SLOW_AGAIN))
        ]
    }

    # the session's reader: the later turn repeats the earlier words and adds nothing
    same = fold(script.events, reader(again))
    assert [(f.turn, f.status, f.source) for f in same.fills[("position", TOPIC)]] == [
        (HOLD_TURN, "confirmed", "construction")
    ]
    # a reader that reads only the later turn: the reply is not moved onto that turn's equal words; they repeat the
    # agreed words of the earlier turn and add nothing, as under the session's reader
    other = fold(script.events, reader(again, drop=(HOLD,)))
    assert [(f.turn, f.status, f.source) for f in other.fills[("position", TOPIC)]] == [
        (HOLD_TURN, "confirmed", "reply")
    ]
    assert later > HOLD_TURN
    assert other.status("position", TOPIC) == same.status("position", TOPIC)


def test_a_rejection_reopens_the_listed_words_under_every_reader() -> None:
    script = held()
    script.listed("position", TOPIC, "too slow", HOLD_TURN)
    answer = script.reply("no")
    for read in (reader(), reader(SLOW), reader(drop=(HOLD,))):
        state = fold(script.events, read)
        refused = the_one(state, "position", TOPIC, HOLD_TURN, "too slow")
        assert (refused.status, refused.replied) == ("reopened", answer)
        assert state.status("position", TOPIC) == "reopened"
        assert ("position", TOPIC) in state.open()
    assert rows(run(script).fills[("position", TOPIC)]) == [
        ("too slow", "reopened", "construction")
    ]
    assert rows(fold(script.events, reader(SLOW)).fills[("position", TOPIC)]) == [
        ("slow", "proposed", "construction"),
        ("too slow", "reopened", "reply"),
    ]


def recorded(script: Script, turn: int, reply: str | None, *answers: object) -> None:
    """Log the ``answered`` record of ``turn`` as given (not decided here)."""
    script.events.append(
        Event(
            "answered",
            SESSION,
            PERSON,
            TOPIC,
            script.last.seq + 1,
            turn=turn,
            reply=reply,
            answers=cast(tuple[tuple[int, str, tuple[str, ...]], ...], answers),
        )
    )


def test_a_reply_is_applied_from_its_record_and_from_nothing_else() -> None:
    """The fold never reads a turn to find whether it is a reply. A "no" whose record says it answered nothing (it
    was no reply under the grammar it was given under), and a "no" with no record (not the log's last turn), reopen
    nothing under any reader; a recorded rejection reopens the words though the turn also reads other words for the
    key (the fold does not make it a correction)."""
    readers = (reader(), reader(SLOW), reader(drop=(HOLD,)), FakeRead({}))
    for record in ("empty", "none"):
        script = held()
        script.listed("position", TOPIC, "too slow", HOLD_TURN)
        no = script.said("no")
        if record == "empty":
            recorded(script, no, None)
        _ = script.said(UNREAD)
        for read in readers:
            state = fold(script.events, read)
            assert all(f.replied is None for f in every(state)), record
    script = held()
    script.listed("position", TOPIC, "too slow", HOLD_TURN)
    no = script.said(CORRECTION)
    recorded(script, no, "no", (0, "rejection", ("cxn.test.hold",)))
    for read in readers:
        state = fold(script.events, read)
        refused = the_one(state, "position", TOPIC, HOLD_TURN, "too slow")
        assert (refused.status, refused.replied) == ("reopened", no)
    assert rows(run(script).fills[("position", TOPIC)]) == [
        ("too slow", "reopened", "construction"),
        ("too expensive", "proposed", "construction"),
    ]


def test_no_with_new_words_withdraws_the_listed_words() -> None:
    script = held()
    script.listed("position", TOPIC, "too slow", HOLD_TURN)
    answer = script.reply(CORRECTION)

    same = run(script)
    assert rows(same.fills[("position", TOPIC)]) == [
        ("too slow", "withdrawn", "construction"),
        ("too expensive", "proposed", "construction"),
    ]
    assert rows(same.entries("position", TOPIC)) == [
        ("too expensive", "proposed", "construction")
    ]
    assert same.status("position", TOPIC) == "proposed"
    assert same.fills[("position", TOPIC)][1].turn == answer

    # the refused words, added by the reply, come before what the correcting turn itself was read as
    other = fold(script.events, reader(SLOW))
    assert rows(other.fills[("position", TOPIC)]) == [
        ("slow", "proposed", "construction"),
        ("too slow", "withdrawn", "reply"),
        ("too expensive", "proposed", "construction"),
    ]
    current = other.current("position", TOPIC)
    assert current is not None and current.text == "too expensive"
    assert [f.text for f in other.entries("position", TOPIC)] == [
        "slow",
        "too expensive",
    ]

    unread = fold(script.events, reader(drop=(HOLD,)))
    assert rows(unread.fills[("position", TOPIC)]) == [
        ("too slow", "withdrawn", "reply"),
        ("too expensive", "proposed", "construction"),
    ]


def test_a_no_that_repeats_the_refused_words_reopens_them() -> None:
    script = held()
    _ = script.said(GROUND)
    script.listed("position", TOPIC, "too slow", HOLD_TURN)
    answer = script.reply(NO_SLOW)
    state = run(script)
    # a bare no: the refused words are reopened, the repeat adds nothing, the key stays live
    assert rows(state.fills[("position", TOPIC)]) == [
        ("too slow", "reopened", "construction")
    ]
    assert state.unattached == []
    assert state.status("reason", TOPIC) == "proposed"
    for read in (reader(), reader(SLOW), reader(drop=(HOLD,))):
        other = fold(script.events, read)
        refused = the_one(other, "position", TOPIC, HOLD_TURN, "too slow")
        assert (refused.status, refused.replied) == ("reopened", answer)
        assert other.status("position", TOPIC) == "reopened"
        assert ("position", TOPIC) in other.open()
        assert other.unattached == []


def test_a_no_to_a_link_with_the_same_words_and_another_target_withdraws_it() -> None:
    no_old_web = "No, like the old web."
    changes = {
        no_old_web: [
            no_with(
                no_old_web,
                effect(
                    "link", "ethereum", "like the early web", no_old_web, "the old web"
                ),
            )
        ]
    }
    script = held()
    turn = script.said(LINK)
    script.listed("link", TOPIC, "like the early web", turn, to="the early web")
    new = script.reply(no_old_web, reader(changes))
    for read in (reader(changes), reader(changes, drop=(LINK,))):
        state = fold(script.events, read)
        seen = the_one(
            state, "link", TOPIC, turn, "like the early web", "the early web"
        )
        assert seen.status == "withdrawn"
        assert [(f.to, f.turn, f.status) for f in state.entries("link", TOPIC)] == [
            ("the old web", new, "proposed")
        ]


def corrected_back(last: ReadFn | None = None) -> tuple[Script, int, int]:
    """A position, withdrawn for other words, which are then refused in a turn that says the first words again (its
    reply decided under ``last``, the session's reader by default); with the turns of the other words and of the
    refusal."""
    script = held()
    _ = script.said(GROUND)
    script.listed("position", TOPIC, "too slow", HOLD_TURN)
    expensive = script.reply(CORRECTION)
    script.listed("position", TOPIC, "too expensive", expensive)
    back = script.reply(NO_SLOW_AFTER_ALL, last)
    return script, expensive, back


def test_correcting_back_to_withdrawn_words_holds_them_again() -> None:
    script, expensive, back = corrected_back()
    for read in (reader(), reader(SLOW), reader(drop=(HOLD,))):
        state = fold(script.events, read)
        assert the_one(state, "position", TOPIC, HOLD_TURN, "too slow").status == (
            "withdrawn"
        )
        again = the_one(state, "position", TOPIC, back, "too slow")
        assert (again.status, again.source) == ("proposed", "construction")
        assert state.current("position", TOPIC) == again
        assert state.unattached == []
        assert state.status("reason", TOPIC) == "proposed"
    state = run(script)
    assert [(f.text, f.status, f.turn) for f in state.fills[("position", TOPIC)]] == [
        ("too slow", "withdrawn", HOLD_TURN),
        ("too expensive", "withdrawn", expensive),
        ("too slow", "proposed", back),
    ]
    assert state.status("position", TOPIC) == "proposed"


def test_an_agent_fill_of_withdrawn_words_holds_them_again() -> None:
    # the last turn is not read at all (so it was no reply: its record answers nothing); the agent reads the first
    # words from it
    unread_last = reader(drop=(NO_SLOW_AFTER_ALL,))
    script, expensive, back = corrected_back(unread_last)
    script.agent_fill("position", TOPIC, span_of(NO_SLOW_AFTER_ALL, "too slow"))
    state = fold(script.events, unread_last)
    assert [
        (f.text, f.status, f.turn, f.source) for f in state.fills[("position", TOPIC)]
    ] == [
        ("too slow", "withdrawn", HOLD_TURN, "construction"),
        ("too expensive", "proposed", expensive, "construction"),
        ("too slow", "proposed", back, "agent"),
    ]
    assert state.status("position", TOPIC) == "proposed"
    assert state.unattached == []
    assert state.status("reason", TOPIC) == "proposed"


def test_a_repeat_that_a_reply_names_is_kept() -> None:
    script = held()
    later = script.said(SLOW_AGAIN)
    script.listed("position", TOPIC, "too slow", later)
    answer = script.reply("no")
    again = {
        SLOW_AGAIN: [
            read_of(SLOW_AGAIN, effect("hold", "ethereum", "too slow", SLOW_AGAIN))
        ]
    }

    def positions(read: FakeRead) -> list[tuple[int, Status, str, int | None]]:
        state = fold(script.events, read)
        assert state.status("position", TOPIC) == "reopened"
        return [
            (f.turn, f.status, f.source, f.replied)
            for f in state.fills[("position", TOPIC)]
        ]

    # the session's reader did not read the earlier turn, so the later words were an entry and were listed
    assert positions(reader(again, drop=(HOLD,))) == [
        (later, "reopened", "construction", answer)
    ]
    # a reader that reads both turns: the later words repeat the earlier ones, but a reply names them
    assert positions(reader(again)) == [
        (HOLD_TURN, "proposed", "construction", None),
        (later, "reopened", "construction", answer),
    ]
    # a reader that reads only the earlier turn
    assert positions(reader()) == [
        (HOLD_TURN, "proposed", "construction", None),
        (later, "reopened", "reply", answer),
    ]


def test_a_later_reply_about_the_same_words_replaces_an_earlier_one() -> None:
    for answers, status in ((("yes", "no"), "reopened"), (("no", "yes"), "confirmed")):
        script = held()
        last = 0
        for answer in answers:
            script.listed("position", TOPIC, "too slow", HOLD_TURN)
            last = script.reply(answer)
        for read in (reader(), reader(SLOW), reader(drop=(HOLD,))):
            state = fold(script.events, read)
            replied = the_one(state, "position", TOPIC, HOLD_TURN, "too slow")
            assert (replied.status, replied.replied) == (status, last), answers
        assert run(script).status("position", TOPIC) == status


def test_the_first_yes_or_no_of_a_turn_counts() -> None:
    for answer, status in ((YES_THEN_NO, "confirmed"), (NO_THEN_YES, "reopened")):
        script = held()
        script.listed("position", TOPIC, "too slow", HOLD_TURN)
        _ = script.reply(answer)
        for read in (reader(), reader(SLOW)):
            state = fold(script.events, read)
            assert the_one(state, "position", TOPIC, HOLD_TURN, "too slow").status == (
                status
            )


def test_yes_with_a_new_fill_confirms_and_adds() -> None:
    script = held()
    script.listed("position", TOPIC, "too slow", HOLD_TURN)
    _ = script.reply(YES_BECAUSE)
    for read in (reader(), reader(SLOW)):
        state = fold(script.events, read)
        assert the_one(state, "position", TOPIC, HOLD_TURN, "too slow").status == (
            "confirmed"
        )
        reason = state.current("reason", TOPIC)
        assert reason is not None and (reason.text, reason.status) == (A, "proposed")


def test_a_link_reply_keeps_the_target_the_person_saw() -> None:
    for answer, status in (("yes", "confirmed"), ("no", "reopened")):
        script = held()
        turn = script.said(LINK)
        script.listed("link", TOPIC, "like the early web", turn, to="The early  web")
        _ = script.reply(answer)

        same = run(script)
        assert [(f.to, f.status, f.source) for f in same.fills[("link", TOPIC)]] == [
            ("the early web", status, "construction")
        ]

        other = fold(script.events, reader(OLD_WEB))
        assert [
            (f.text, f.to, f.status, f.source) for f in other.fills[("link", TOPIC)]
        ] == [
            ("like the early web", "the old web", "proposed", "construction"),
            ("like the early web", "The early  web", status, "reply"),
        ]
        if answer == "no":
            assert other.status("link", TOPIC) == "reopened"
            assert ("link", TOPIC) in other.open()


def test_a_no_to_an_agent_fill_stays_on_the_agent_words() -> None:
    script = held()
    turn = script.said(AGENT_TURN)
    script.agent_fill("reason", TOPIC, (4, 13))
    script.listed("reason", TOPIC, "gas costs", turn)
    _ = script.reply("no")
    newer = {
        AGENT_TURN: [
            read_of(
                AGENT_TURN, effect("ground", "ethereum", "the gas costs", AGENT_TURN)
            )
        ]
    }
    for read in (reader(), reader(newer)):
        state = fold(script.events, read)
        assert state.status("reason", TOPIC) == "reopened"
        assert ("reason", TOPIC) in state.open()
    assert rows(fold(script.events, reader(newer)).fills[("reason", TOPIC)]) == [
        ("the gas costs", "proposed", "construction"),
        ("gas costs", "reopened", "agent"),
    ]


def test_a_reply_about_words_whose_parent_is_not_live_waits_with_its_status() -> None:
    for answer, status in (("yes", "confirmed"), ("no", "reopened")):
        script = held()
        script.listed("position", TOPIC, "too slow", HOLD_TURN)
        answered = script.reply(answer)

        nothing = fold(script.events, only())
        assert nothing.fills == {}
        assert [
            (f.state, f.text, f.source, f.status, f.turn, f.replied)
            for f in nothing.unattached
        ] == [("position", "too slow", "reply", status, HOLD_TURN, answered)]
        assert nothing.status("position", TOPIC) == "not_asked"

        # the parent becomes live later in the log: the waiting reply is placed with its status
        _ = script.said(AGENT_MEANING_TURN)
        meant = read_of(
            AGENT_MEANING_TURN,
            effect("mean", "it", "a world computer", AGENT_MEANING_TURN),
        )
        late = fold(
            script.events, FakeRead({**only().table, AGENT_MEANING_TURN: [meant]})
        )
        assert late.unattached == []
        assert [
            (f.text, f.source, f.status, f.turn)
            for f in late.fills[("position", TOPIC)]
        ] == [("too slow", "reply", status, HOLD_TURN)]
        assert late.status("position", TOPIC) == status
        # the reply entry does not hold the focus
        assert late.focus == ("meaning", TOPIC)


def test_a_reply_lands_the_same_whenever_the_parent_is_filled() -> None:
    # the same log read two ways: the position read at turn 3 (the reason is placed before the reply) or only at
    # turn 6 (the reason is still waiting when the reply comes)
    def reading(position_turn: str, reason: str) -> FakeRead:
        return FakeRead(
            {
                MEANING: TABLE[MEANING],
                GROUND: [read_of(GROUND, effect("ground", "ethereum", reason, GROUND))],
                position_turn: [
                    read_of(
                        position_turn,
                        effect("hold", "ethereum", "too slow", position_turn),
                    )
                ],
                "yes": TABLE["yes"],
            }
        )

    script = Script()
    _ = script.said(MEANING)
    turn = script.said(GROUND)
    _ = script.said(HOLD)
    script.listed("reason", TOPIC, A, turn)
    _ = script.reply("yes")
    _ = script.said(SLOW_AGAIN)
    for reason in (A, "high fees"):
        early = fold(script.events, reading(HOLD, reason))
        late = fold(script.events, reading(SLOW_AGAIN, reason))
        assert early.fills[("reason", TOPIC)] == late.fills[("reason", TOPIC)]
        assert early.unattached == late.unattached == []
        assert the_one(early, "reason", TOPIC, turn, A).status == "confirmed"


def two_reasons() -> tuple[Script, int]:
    script = held()
    turn = script.said(TWO_REASONS)
    return script, turn


THREE_READERS = (None, ONLY_A, ONLY_B)


def test_second_reviewer_p1_no_to_b_then_yes_to_a() -> None:
    script, turn = two_reasons()
    script.listed("reason", TOPIC, B, turn)
    _ = script.reply("no")
    script.listed("reason", TOPIC, A, turn)
    _ = script.reply("yes")
    for changes in THREE_READERS:
        state = fold(script.events, reader(changes))
        assert state.status("reason", TOPIC) == "reopened"
        assert ("reason", TOPIC) in state.open()
        assert the_one(state, "reason", TOPIC, turn, A).status == "confirmed"
        assert the_one(state, "reason", TOPIC, turn, B).status == "reopened"
        assert len(state.fills[("reason", TOPIC)]) == 2


def test_second_reviewer_p2_no_to_b_then_no_to_a_with_a_new_reason() -> None:
    script, turn = two_reasons()
    script.listed("reason", TOPIC, B, turn)
    _ = script.reply("no")
    script.listed("reason", TOPIC, A, turn)
    new = script.reply(NO_WALLETS)
    for changes in THREE_READERS:
        state = fold(script.events, reader(changes))
        assert state.status("reason", TOPIC) == "reopened"
        assert the_one(state, "reason", TOPIC, turn, A).status == "withdrawn"
        assert the_one(state, "reason", TOPIC, turn, B).status == "reopened"
        assert the_one(state, "reason", TOPIC, new, WALLETS).status == "proposed"
        assert sorted(f.text for f in state.entries("reason", TOPIC)) == [B, WALLETS]


def test_second_reviewer_p3_no_to_a_with_a_new_reason_then_no_to_b() -> None:
    script, turn = two_reasons()
    script.listed("reason", TOPIC, A, turn)
    new = script.reply(NO_WALLETS)
    script.listed("reason", TOPIC, B, turn)
    _ = script.reply("no")
    for changes in THREE_READERS:
        state = fold(script.events, reader(changes))
        assert state.status("reason", TOPIC) == "reopened"
        assert the_one(state, "reason", TOPIC, turn, A).status == "withdrawn"
        assert the_one(state, "reason", TOPIC, turn, B).status == "reopened"
        assert the_one(state, "reason", TOPIC, new, WALLETS).status == "proposed"
        assert sorted(f.text for f in state.entries("reason", TOPIC)) == [B, WALLETS]


def test_first_reviewer_a_no_to_a_waiting_reason_in_the_turn_that_places_its_parent() -> (
    None
):
    # meaning, a reason (turn 2), maybe a second waiting reason on another target, a position, a reflection of the
    # turn-2 reason, then "no" carrying a position effect
    for reads_position, second in ((True, False), (False, False), (False, True)):
        script = Script()
        _ = script.said(MEANING)
        turn = script.said(GROUND)
        if second:
            _ = script.said(GROUND_ROLLUPS)
        _ = script.said(HOLD)
        script.listed("reason", TOPIC, A, turn)
        _ = script.reply(NO_SLOW)
        texts = [MEANING, GROUND, GROUND_ROLLUPS, *([HOLD] if reads_position else [])]
        state = fold(script.events, only(*texts))
        case = (reads_position, second)
        assert [
            (f.text, f.status, f.turn, f.source) for f in state.fills[("reason", TOPIC)]
        ] == [(A, "reopened", turn, "construction")], case
        assert state.status("reason", TOPIC) == "reopened", case
        assert state.status("position", TOPIC) == "proposed", case
        if second:
            assert [
                (f.about, f.status, f.text, f.replied) for f in state.unattached
            ] == [("rollups", "proposed", "the  Fees are high", None)], case
        else:
            assert state.unattached == [], case


# what a log's replies imply: (state, about, turn, words, to, status)
Expected = tuple[str, str, int, str, str | None, Status]


def test_every_reply_has_exactly_one_entry_with_its_words_turn_and_status() -> None:
    def log_one() -> tuple[Script, list[Expected]]:
        script = held()
        script.listed("position", TOPIC, "too slow", HOLD_TURN)
        _ = script.reply("yes")
        turn = script.said(GROUND)
        script.listed("reason", TOPIC, A, turn)
        _ = script.reply("no")
        return script, [
            ("position", TOPIC, HOLD_TURN, "too slow", None, "confirmed"),
            ("reason", TOPIC, turn, A, None, "reopened"),
        ]

    def log_two() -> tuple[Script, list[Expected]]:
        script = held()
        script.listed("position", TOPIC, "too slow", HOLD_TURN)
        _ = script.reply("no")
        script.listed("position", TOPIC, "too slow", HOLD_TURN)
        _ = script.reply("yes")
        turn = script.said(LINK)
        script.listed("link", TOPIC, "like the early web", turn, to="the early web")
        _ = script.reply("no")
        return script, [
            ("position", TOPIC, HOLD_TURN, "too slow", None, "confirmed"),
            ("link", TOPIC, turn, "like the early web", "the early web", "reopened"),
        ]

    def log_three() -> tuple[Script, list[Expected]]:
        script = Script()
        _ = script.said(MEANING)
        turn = script.said(GROUND)
        position = script.said(HOLD)
        script.listed("reason", TOPIC, A, turn)
        _ = script.reply(NO_WALLETS)
        script.listed("position", TOPIC, "too slow", position)
        _ = script.reply(CORRECTION)
        script.listed("meaning", TOPIC, "a shared computer", 1)
        _ = script.reply("yes")
        return script, [
            ("reason", TOPIC, turn, A, None, "withdrawn"),
            ("position", TOPIC, position, "too slow", None, "withdrawn"),
            ("meaning", TOPIC, 1, "a shared computer", None, "confirmed"),
        ]

    def log_four() -> tuple[Script, list[Expected]]:
        script, turn = two_reasons()
        script.listed("reason", TOPIC, B, turn)
        _ = script.reply("no")
        script.listed("reason", TOPIC, A, turn)
        _ = script.reply("yes")
        script.listed("reason", TOPIC, B, turn)
        _ = script.reply(NO_WALLETS)
        return script, [
            ("reason", TOPIC, turn, A, None, "confirmed"),
            ("reason", TOPIC, turn, B, None, "withdrawn"),
        ]

    readers = (
        reader(),
        reader({**SLOW, **OLD_WEB, **ONLY_A}),
        reader(ONLY_B, drop=(GROUND, LINK)),
        reader(drop=(HOLD,)),
        reader(drop=(MEANING,)),
        only(),
    )
    for build in (log_one, log_two, log_three, log_four):
        script, expected = build()
        for number, read in enumerate(readers):
            state = fold(script.events, read)
            for kind, about, turn, words, to, status in expected:
                found = the_one(state, kind, about, turn, words, to)
                assert found.status == status, (build.__name__, number, words)
            # no entry carries a reply the log does not hold
            replied = [fill for fill in every(state) if fill.replied is not None]
            assert len(replied) == len(expected), (build.__name__, number)
            assert all(
                fill.status == "proposed"
                for fill in every(state)
                if fill.replied is None
            )


# --- the input log ---


def test_input_log_skips_a_torn_last_line(tmp_path: Path) -> None:
    path = tmp_path / "input.jsonl"
    log = InputLog(path)
    script = held()
    for event in script.events:
        log.append(event)
    with path.open("a", encoding="utf-8") as handle:
        _ = handle.write('{"kind": "said", "sess')
    assert log.events() == script.events

    _ = script.said(GROUND)
    log.append(script.last)
    assert log.events() == script.events


def test_input_log_skips_a_tear_inside_a_multibyte_character(tmp_path: Path) -> None:
    path = tmp_path / "input.jsonl"
    log = InputLog(path)
    script = held()
    for event in script.events:
        log.append(event)
    line = json.dumps(
        asdict(Event("said", SESSION, PERSON, TOPIC, 3, text="it\u2019s too slow")),
        ensure_ascii=False,
    ).encode("utf-8")
    tear = line.index("\u2019".encode("utf-8")) + 1
    with path.open("ab") as handle:
        _ = handle.write(line[:tear])
    assert log.events() == script.events

    _ = script.said(GROUND)
    log.append(script.last)
    assert log.events() == script.events


def test_input_log_events_agree_before_and_after_an_append(tmp_path: Path) -> None:
    path = tmp_path / "input.jsonl"
    log = InputLog(path)
    script = held()
    for event in script.events:
        log.append(event)
    unterminated = json.dumps(
        asdict(Event("said", SESSION, PERSON, TOPIC, 3, text=GROUND))
    )
    with path.open("a", encoding="utf-8") as handle:
        _ = handle.write(unterminated)
    before = log.events()
    assert before == script.events

    added = Event("said", SESSION, PERSON, TOPIC, 4, text=GROUND_OTHER)
    log.append(added)
    assert log.events() == [*before, added]


def test_input_log_raises_on_a_malformed_line_that_ends_in_a_newline(
    tmp_path: Path,
) -> None:
    path = tmp_path / "input.jsonl"
    log = InputLog(path)
    script = held()
    log.append(script.events[0])
    with path.open("a", encoding="utf-8") as handle:
        _ = handle.write("not json\n")
    log.append(script.events[1])
    with pytest.raises(ValueError):
        _ = log.events()

    # valid JSON whose bytes are not UTF-8: decoded strictly, it raises
    last = InputLog(tmp_path / "last.jsonl")
    last.append(script.events[0])
    good = json.dumps(asdict(Event("said", SESSION, PERSON, TOPIC, 2, text="abc")))
    with last.path.open("ab") as handle:
        _ = handle.write(good.encode("utf-8").replace(b"abc", b"a\xffc") + b"\n")
    with pytest.raises(UnicodeDecodeError):
        _ = last.events()
