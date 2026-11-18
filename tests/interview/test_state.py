"""The input log and the fold of a session's events into its state graph. No engine: the reader is a fake built from a
dict of text to reads, and every sentence here is invented."""

from __future__ import annotations

import json
import random
from dataclasses import asdict, replace
from pathlib import Path

import pytest

from construction_games.interview.log import Event, InputLog
from construction_games.interview.state import (
    Effect,
    Read,
    Receipt,
    Refused,
    SessionState,
    admit_agent_fill,
    fold,
)

SESSION = "s-test"
PERSON = "p-00000000"
TOPIC = "ethereum"

MEANING = "To me it is a shared computer."
HOLD = "Ethereum is too slow."
GROUND = "Because the fees are high."
GROUND_AGAIN = "Because THE fees are  high."
GROUND_OTHER = "Also nobody runs a node."
GROUND_THIRD = "And the wallets are confusing."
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


def span_of(turn: str, words: str) -> tuple[int, int]:
    start = turn.index(words)
    return (start, start + len(words))


TABLE: dict[str, list[Read]] = {
    # the `about` of a `mean` is ignored: meaning is keyed by the session topic
    MEANING: [read_of(MEANING, effect("mean", "it", "a shared computer", MEANING))],
    HOLD: [read_of(HOLD, effect("hold", "ethereum", "too slow", HOLD))],
    GROUND: [
        read_of(GROUND, effect("ground", "ethereum", "the fees are high", GROUND))
    ],
    GROUND_AGAIN: [
        read_of(
            GROUND_AGAIN,
            effect("ground", " Ethereum", "THE fees are  high", GROUND_AGAIN),
        )
    ],
    GROUND_OTHER: [
        read_of(
            GROUND_OTHER,
            effect("ground", "ethereum", "nobody runs a node", GROUND_OTHER),
        )
    ],
    GROUND_THIRD: [
        read_of(
            GROUND_THIRD,
            effect("ground", "ethereum", "the wallets are confusing", GROUND_THIRD),
        )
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
    YES_BECAUSE: [
        Read(
            YES_BECAUSE,
            (effect("ground", "ethereum", "the fees are high", YES_BECAUSE),),
            "yes",
            False,
        )
    ],
    "yes": [reply("yes")],
    "no": [reply("no")],
    CORRECTION: [
        Read(
            CORRECTION,
            (effect("hold", "ethereum", "too expensive", CORRECTION),),
            "no",
            False,
        ),
    ],
    UNKNOWN_TOOL: [
        read_of(
            UNKNOWN_TOOL, effect("decline", "ethereum", "rather not say", UNKNOWN_TOOL)
        )
    ],
}


class FakeRead:
    """A reader from a dict: a text it knows gives its reads, any other text one unread sentence. Records each call."""

    def __init__(self, table: dict[str, list[Read]]) -> None:
        self.table: dict[str, list[Read]] = table
        self.calls: list[tuple[str, tuple[str, str] | None]] = []

    def __call__(self, text: str, asked: tuple[str, str] | None) -> list[Read]:
        self.calls.append((text, asked))
        return list(self.table.get(text, [Read(text, (), None, True)]))


def reads_nothing(text: str, _asked: tuple[str, str] | None) -> list[Read]:
    return [Read(text, (), None, True)]


def reads_only_replies(text: str, _asked: tuple[str, str] | None) -> list[Read]:
    """A reader with no constructions: it still hears a bare yes or no."""
    return [reply(text)] if text in ("yes", "no") else [Read(text, (), None, True)]


class Script:
    """Events of one session, numbered in the order they are added; ``last`` is the latest."""

    def __init__(self) -> None:
        self.events: list[Event] = []

    @property
    def last(self) -> Event:
        return self.events[-1]

    def _seq(self) -> int:
        return len(self.events) + 1

    def said(self, text: str) -> None:
        self.events.append(
            Event("said", SESSION, PERSON, TOPIC, self._seq(), text=text)
        )

    def asked(self, state: str, about: str) -> None:
        self.events.append(
            Event(
                "asked", SESSION, PERSON, TOPIC, self._seq(), state=state, about=about
            )
        )

    def reflected(
        self,
        state: str,
        about: str,
        words: str,
        turn: int | None = None,
        to: str | None = None,
    ) -> None:
        self.events.append(
            Event(
                "reflected",
                SESSION,
                PERSON,
                TOPIC,
                self._seq(),
                text=words,
                state=state,
                about=about,
                turn=turn,
                to=to,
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


HOLD_TURN = 2  # the seq of HOLD in `held()`


def held() -> Script:
    """A session whose meaning and position on the topic are read."""
    script = Script()
    script.said(MEANING)
    script.said(HOLD)
    return script


# --- opening and attaching ---


def test_fill_opens_children() -> None:
    script = Script()
    script.said(MEANING)
    before = run(script)
    assert before.current("meaning", TOPIC) is not None
    assert before.open() == [("position", TOPIC)]
    assert before.status("reason", TOPIC) == "not_asked"

    script.said(HOLD)
    state = run(script)
    children = [(name, TOPIC) for name in ("reason", "objection", "condition", "link")]
    for name, about in children:
        assert state.status(name, about) == "open"
    assert sorted(state.open()) == sorted(children)
    assert state.status("example", TOPIC) == "not_asked"
    assert state.focus == ("position", TOPIC)


def test_fill_before_parent_is_unattached_then_attached() -> None:
    script = Script()
    script.said(MEANING)
    script.said(GROUND)
    early = run(script)
    assert [
        (f.state, f.text, f.source, f.slot, f.version) for f in early.unattached
    ] == [("reason", "the fees are high", "construction", 0, 0)]
    assert early.current("reason", TOPIC) is None
    assert early.status("reason", TOPIC) == "not_asked"

    script.said(HOLD)
    state = run(script)
    assert state.unattached == []
    reason = state.current("reason", TOPIC)
    assert reason is not None
    assert (
        reason.text,
        reason.slot,
        reason.version,
        reason.status,
        reason.source,
        reason.turn,
    ) == (
        "the fees are high",
        1,
        1,
        "proposed",
        "construction",
        2,
    )
    assert state.status("example", TOPIC) == "open"


def test_focus_is_the_key_just_filled_not_the_attached_child() -> None:
    script = Script()
    script.said(MEANING)
    script.said(GROUND)
    script.said(HOLD)
    state = run(script)
    assert state.current("reason", TOPIC) is not None
    assert state.focus == ("position", TOPIC)


def test_attach_chain_reason_then_example() -> None:
    script = Script()
    script.said(MEANING)
    script.said(EXAMPLE)
    script.said(GROUND)
    early = run(script)
    assert [f.state for f in early.unattached] == ["example", "reason"]

    script.said(HOLD)
    state = run(script)
    assert state.unattached == []
    example = state.current("example", TOPIC)
    assert example is not None and example.text == "the gas spike last spring"
    assert state.focus == ("position", TOPIC)


def test_asked_empty_needs_a_filled_parent() -> None:
    script = Script()
    script.said(MEANING)
    script.asked("reason", TOPIC)
    script.said(UNREAD)
    turn = script.last
    state = fold(script.events, reads_nothing)
    assert state.open() == [("meaning", TOPIC)]
    assert state.status("reason", TOPIC) == "not_asked"
    assert admit_agent_fill(state, turn, "reason", TOPIC, (0, 8)) == Refused(
        "state_not_open"
    )


# --- slots and versions ---


def test_second_reason_is_a_second_slot_not_a_correction() -> None:
    script = held()
    script.said(GROUND)
    script.said(GROUND_OTHER)
    state = run(script)
    reasons = state.fills[("reason", TOPIC)]
    assert [(f.slot, f.version, f.text) for f in reasons] == [
        (1, 1, "the fees are high"),
        (2, 1, "nobody runs a node"),
    ]
    assert [f.text for f in state.currents("reason", TOPIC)] == [
        "the fees are high",
        "nobody runs a node",
    ]
    current = state.current("reason", TOPIC)
    assert current is not None and current.slot == 2


def test_repeating_the_same_words_adds_nothing() -> None:
    script = held()
    script.said(GROUND)
    script.said(GROUND_AGAIN)
    state = run(script)
    assert [(f.slot, f.text) for f in state.fills[("reason", TOPIC)]] == [
        (1, "the fees are high")
    ]


def test_correction_after_no_is_a_new_version_of_that_slot() -> None:
    script = held()
    script.reflected("position", TOPIC, "too slow", turn=HOLD_TURN)
    script.said(CORRECTION)
    state = run(script)
    positions = state.fills[("position", TOPIC)]
    assert [(f.slot, f.version, f.text, f.status) for f in positions] == [
        (1, 1, "too slow", "proposed"),
        (1, 2, "too expensive", "proposed"),
    ]
    assert [f.text for f in state.currents("position", "Ethereum")] == ["too expensive"]
    assert state.status("position", TOPIC) == "proposed"


def test_agent_and_construction_reading_of_one_turn_share_a_slot() -> None:
    script = held()
    script.said(GROUND)
    script.agent_fill("reason", TOPIC, span_of(GROUND, "fees are high"))
    state = run(script)
    reasons = state.fills[("reason", TOPIC)]
    assert [(f.slot, f.version, f.source, f.text) for f in reasons] == [
        (1, 1, "construction", "the fees are high"),
        (1, 1, "agent", "fees are high"),
    ]
    currents = state.currents("reason", TOPIC)
    assert [(f.source, f.text) for f in currents] == [
        ("construction", "the fees are high")
    ]


def test_reason_under_two_positions_is_two_nodes() -> None:
    script = held()
    script.said(GROUND)
    script.said(HOLD_ROLLUPS)
    script.said(GROUND_ROLLUPS)
    state = run(script)
    first = state.current("reason", TOPIC)
    second = state.current("reason", "rollups")
    assert first is not None and second is not None
    assert first.same_as is None
    assert second.same_as == f"reason|{TOPIC}"
    assert second.text == "the  Fees are high"


def test_link_keeps_its_target() -> None:
    script = held()
    script.said(LINK)
    script.said(AGENT_LINK_TURN)
    script.agent_fill(
        "link", TOPIC, span_of(AGENT_LINK_TURN, "the early web"), to="early web"
    )
    state = run(script)
    assert [(f.source, f.text, f.to) for f in state.currents("link", TOPIC)] == [
        ("construction", "like the early web", "the early web"),
        ("agent", "the early web", "early web"),
    ]


# --- replies to a reflection ---


def test_yes_confirms_only_that_version() -> None:
    script = held()
    script.reflected("position", TOPIC, "too slow", turn=HOLD_TURN)
    script.said("yes")
    confirmed = run(script)
    assert confirmed.status("position", TOPIC) == "confirmed"

    script.reflected("position", TOPIC, "too slow", turn=HOLD_TURN)
    script.said(CORRECTION)
    state = run(script)
    assert [(f.version, f.status) for f in state.fills[("position", TOPIC)]] == [
        (1, "confirmed"),
        (2, "proposed"),
    ]
    assert state.status("position", TOPIC) == "proposed"


def test_yes_confirms_only_the_words_that_were_reflected() -> None:
    script = held()
    script.reflected("position", TOPIC, "too slow", turn=HOLD_TURN)
    script.said("yes")
    turn = script.events[1].seq
    first = run(script)
    assert [(f.text, f.status, f.source) for f in first.fills[("position", TOPIC)]] == [
        ("too slow", "confirmed", "construction")
    ]

    newer = dict(TABLE)
    newer[HOLD] = [read_of(HOLD, effect("hold", "ethereum", "slow", HOLD))]
    second = fold(script.events, FakeRead(newer))
    positions = second.fills[("position", TOPIC)]
    assert [
        (f.text, f.status, f.source, f.slot, f.version, f.turn) for f in positions
    ] == [
        ("slow", "proposed", "construction", 1, 1, turn),
        ("too slow", "confirmed", "reply", 1, 1, turn),
    ]
    assert positions[1].receipt is None
    current = second.current("position", TOPIC)
    assert current is not None and (current.text, current.status) == (
        "too slow",
        "confirmed",
    )

    refused = held()
    refused.reflected("position", TOPIC, "too slow", turn=HOLD_TURN)
    refused.said("no")
    differing = fold(refused.events, FakeRead(newer))
    assert [
        (f.text, f.status, f.source) for f in differing.fills[("position", TOPIC)]
    ] == [
        ("slow", "proposed", "construction"),
        ("too slow", "reopened", "reply"),
    ]


def test_reflected_names_its_fill_by_turn() -> None:
    # three reasons from three turns; the middle one is reflected, so neither the first nor the newest slot is it
    script = held()
    script.said(GROUND)
    script.said(GROUND_OTHER)
    middle = script.last.seq
    script.said(GROUND_THIRD)
    script.reflected("reason", TOPIC, "nobody runs a node", turn=middle)
    script.said("yes")
    state = run(script)
    assert [(f.slot, f.status) for f in state.currents("reason", TOPIC)] == [
        (1, "proposed"),
        (2, "confirmed"),
        (3, "proposed"),
    ]

    # a newer reading of that turn: the agreement sits in that turn's slot, beside the new reading
    newer = dict(TABLE)
    newer[GROUND_OTHER] = [
        read_of(
            GROUND_OTHER,
            effect("ground", "ethereum", "no one runs nodes", GROUND_OTHER),
        )
    ]
    replayed = fold(script.events, FakeRead(newer))
    assert [
        (f.slot, f.text, f.source, f.status, f.turn)
        for f in replayed.currents("reason", TOPIC)
    ] == [
        (1, "the fees are high", "construction", "proposed", middle - 1),
        (2, "nobody runs a node", "reply", "confirmed", middle),
        (3, "the wallets are confusing", "construction", "proposed", middle + 1),
    ]
    assert [f.text for f in replayed.fills[("reason", TOPIC)] if f.slot == 2] == [
        "no one runs nodes",
        "nobody runs a node",
    ]

    # an older log without the turn falls back to the newest slot when no text matches
    untimed = [replace(event, turn=None) for event in script.events]
    fallback = fold(untimed, FakeRead(newer))
    assert [(f.slot, f.text, f.status) for f in fallback.currents("reason", TOPIC)] == [
        (1, "the fees are high", "proposed"),
        (2, "no one runs nodes", "proposed"),
        (3, "nobody runs a node", "confirmed"),
    ]


def test_yes_is_kept_when_this_fold_has_no_fill_for_that_turn() -> None:
    script = held()
    script.reflected("position", TOPIC, "too slow", turn=HOLD_TURN)
    script.said("yes")

    nothing = fold(script.events, reads_only_replies)
    assert nothing.fills == {}
    assert [
        (f.state, f.text, f.source, f.status, f.turn) for f in nothing.unattached
    ] == [("position", "too slow", "reply", "confirmed", HOLD_TURN)]

    meaning_only = FakeRead({MEANING: TABLE[MEANING], "yes": TABLE["yes"]})
    placed = fold(script.events, meaning_only)
    assert placed.unattached == []
    assert [
        (f.slot, f.version, f.text, f.source, f.status, f.turn)
        for f in placed.fills[("position", TOPIC)]
    ] == [(1, 1, "too slow", "reply", "confirmed", HOLD_TURN)]
    assert placed.status("position", TOPIC) == "confirmed"

    # the agreed words are kept even when another turn already gave the same words
    again = held()
    again.said(SLOW_AGAIN)
    again.reflected("position", TOPIC, "too slow", turn=HOLD_TURN)
    again.said("yes")
    other_turn = FakeRead(
        {
            MEANING: TABLE[MEANING],
            "yes": TABLE["yes"],
            SLOW_AGAIN: [
                read_of(SLOW_AGAIN, effect("hold", "ethereum", "too slow", SLOW_AGAIN))
            ],
        }
    )
    kept = fold(again.events, other_turn)
    assert [(f.slot, f.source, f.turn) for f in kept.fills[("position", TOPIC)]] == [
        (1, "construction", HOLD_TURN + 1),
        (2, "reply", HOLD_TURN),
    ]


def test_a_no_survives_replay_under_a_reader_that_reads_the_turn_differently() -> None:
    script = held()
    script.reflected("position", TOPIC, "too slow", turn=HOLD_TURN)
    script.said("yes")
    script.reflected("position", TOPIC, "too slow", turn=HOLD_TURN)
    script.said("no")
    newer = dict(TABLE)
    newer[HOLD] = [read_of(HOLD, effect("hold", "ethereum", "slow", HOLD))]
    for reader in (FakeRead(TABLE), FakeRead(newer)):
        state = fold(script.events, reader)
        assert state.status("position", TOPIC) == "reopened"
        assert ("position", TOPIC) in state.open()


def test_a_no_to_an_agent_fill_survives_a_later_construction_reading() -> None:
    script = held()
    script.said(AGENT_TURN)
    turn = script.last.seq
    script.agent_fill("reason", TOPIC, (4, 13))
    script.reflected("reason", TOPIC, "gas costs", turn=turn)
    script.said("no")
    newer = dict(TABLE)
    newer[AGENT_TURN] = [
        read_of(AGENT_TURN, effect("ground", "ethereum", "the gas costs", AGENT_TURN))
    ]
    for reader in (FakeRead(TABLE), FakeRead(newer)):
        state = fold(script.events, reader)
        assert state.status("reason", TOPIC) == "reopened"
        assert ("reason", TOPIC) in state.open()
    replayed = fold(script.events, FakeRead(newer))
    assert [(f.source, f.status) for f in replayed.fills[("reason", TOPIC)]] == [
        ("construction", "proposed"),
        ("agent", "reopened"),
    ]


def test_between_two_replies_in_a_slot_the_later_wins() -> None:
    script = held()
    script.said(AGENT_TURN)
    turn = script.last.seq
    script.agent_fill("reason", TOPIC, (4, 13))
    script.reflected("reason", TOPIC, "the gas costs", turn=turn)
    script.said("yes")
    script.reflected("reason", TOPIC, "gas costs", turn=turn)
    script.said("no")
    both = dict(TABLE)
    both[AGENT_TURN] = [
        read_of(AGENT_TURN, effect("ground", "ethereum", "the gas costs", AGENT_TURN))
    ]
    state = fold(script.events, FakeRead(both))
    assert [(f.source, f.status) for f in state.fills[("reason", TOPIC)]] == [
        ("construction", "confirmed"),
        ("agent", "reopened"),
    ]
    assert state.status("reason", TOPIC) == "reopened"


def test_agreement_lands_in_the_same_slot_whenever_the_parent_is_filled() -> None:
    # the same log read two ways: the position read at turn 3 (the reason is placed before the reply) or only at
    # turn 6 (the reason is still waiting when the reply comes)
    def reader(position_turn: str) -> FakeRead:
        return FakeRead(
            {
                MEANING: TABLE[MEANING],
                GROUND: [
                    read_of(GROUND, effect("ground", "ethereum", "high fees", GROUND))
                ],
                position_turn: [
                    read_of(
                        position_turn,
                        effect("hold", "ethereum", "too slow", position_turn),
                    )
                ],
                "yes": TABLE["yes"],
            }
        )

    for words in ("the fees are high", "high fees"):
        script = Script()
        script.said(MEANING)
        script.said(GROUND)
        reading = script.last.seq
        script.said(HOLD)
        script.reflected("reason", TOPIC, words, turn=reading)
        script.said("yes")
        script.said(SLOW_AGAIN)
        early = fold(script.events, reader(HOLD))
        late = fold(script.events, reader(SLOW_AGAIN))
        shape = [
            [
                (f.slot, f.version, f.text, f.source, f.status, f.turn)
                for f in s.fills[("reason", TOPIC)]
            ]
            for s in (early, late)
        ]
        assert shape[0] == shape[1], words
        assert [f.slot for f in early.fills[("reason", TOPIC)]] == [1] * len(shape[0])
        assert early.status("reason", TOPIC) == "confirmed"


def test_a_link_reflection_keeps_the_target_the_person_saw() -> None:
    script = held()
    script.said(LINK)
    turn = script.last.seq
    script.reflected(
        "link", TOPIC, "like the early web", turn=turn, to="The early  web"
    )
    script.said("yes")
    same = run(script)
    assert [(f.to, f.status, f.source) for f in same.fills[("link", TOPIC)]] == [
        ("the early web", "confirmed", "construction")
    ]

    newer = dict(TABLE)
    newer[LINK] = [
        read_of(
            LINK,
            effect("link", "ethereum", "like the early web", LINK, to="the old web"),
        )
    ]
    state = fold(script.events, FakeRead(newer))
    assert [
        (f.text, f.to, f.status, f.source) for f in state.fills[("link", TOPIC)]
    ] == [
        ("like the early web", "the old web", "proposed", "construction"),
        ("like the early web", "The early  web", "confirmed", "reply"),
    ]
    current = state.current("link", TOPIC)
    assert current is not None and current.to == "The early  web"


def test_several_fills_from_the_reflected_turn_name_the_lowest_slot() -> None:
    script = held()
    script.said(TWO_REASONS)
    turn = script.last.seq
    script.reflected("reason", TOPIC, "fees are too high", turn=turn)
    script.said("yes")
    table = dict(TABLE)
    table[TWO_REASONS] = [
        read_of(
            TWO_REASONS,
            effect("ground", "ethereum", "the fees are high", TWO_REASONS),
            effect("ground", "ethereum", "nobody runs a node", TWO_REASONS),
        )
    ]
    state = fold(script.events, FakeRead(table))
    assert [(f.slot, f.text, f.status) for f in state.currents("reason", TOPIC)] == [
        (1, "fees are too high", "confirmed"),
        (2, "nobody runs a node", "proposed"),
    ]


def test_a_bare_no_to_words_read_differently_is_kept() -> None:
    script = held()
    script.reflected("position", TOPIC, "too slow", turn=HOLD_TURN)
    script.said("no")
    newer = dict(TABLE)
    newer[HOLD] = [read_of(HOLD, effect("hold", "ethereum", "slow", HOLD))]
    state = fold(script.events, FakeRead(newer))
    assert state.status("position", TOPIC) == "reopened"
    assert ("position", TOPIC) in state.open()


def test_a_no_to_a_link_keeps_the_target_the_person_saw() -> None:
    script = held()
    script.said(LINK)
    turn = script.last.seq
    script.reflected("link", TOPIC, "like the early web", turn=turn, to="the early web")
    script.said("no")
    newer = dict(TABLE)
    newer[LINK] = [
        read_of(
            LINK,
            effect("link", "ethereum", "like the early web", LINK, to="the old web"),
        )
    ]
    state = fold(script.events, FakeRead(newer))
    assert state.status("link", TOPIC) == "reopened"
    assert ("link", TOPIC) in state.open()
    assert [(f.to, f.status, f.source) for f in state.fills[("link", TOPIC)]] == [
        ("the old web", "proposed", "construction"),
        ("the early web", "reopened", "reply"),
    ]


def test_a_no_to_a_waiting_reading_survives_the_turn_that_places_it() -> None:
    # meaning, a reason (turn 2), maybe a second waiting reason on another target, a position, a reflection of the
    # turn-2 reason, then "no" carrying a position effect
    def reader(reads_position: bool) -> FakeRead:
        table: dict[str, list[Read]] = {
            MEANING: TABLE[MEANING],
            GROUND: TABLE[GROUND],
            GROUND_ROLLUPS: TABLE[GROUND_ROLLUPS],
            NO_SLOW: [
                Read(
                    NO_SLOW,
                    (effect("hold", "ethereum", "too slow", NO_SLOW),),
                    "no",
                    False,
                )
            ],
        }
        if reads_position:
            table[HOLD] = TABLE[HOLD]
        return FakeRead(table)

    for reads_position, second in ((True, False), (False, False), (False, True)):
        script = Script()
        script.said(MEANING)
        script.said(GROUND)
        reading = script.last.seq
        if second:
            script.said(GROUND_ROLLUPS)
        script.said(HOLD)
        script.reflected("reason", TOPIC, "the fees are high", turn=reading)
        script.said(NO_SLOW)
        state = fold(script.events, reader(reads_position))
        case = (reads_position, second)
        reasons = state.fills[("reason", TOPIC)]
        assert [(f.text, f.status, f.turn) for f in reasons] == [
            ("the fees are high", "reopened", reading)
        ], case
        assert state.status("reason", TOPIC) == "reopened", case
        if second:
            assert [(f.about, f.status, f.text) for f in state.unattached] == [
                ("rollups", "proposed", "the  Fees are high")
            ], case


def test_a_no_on_a_lower_slot_shows_in_status() -> None:
    script = held()
    script.said(TWO_REASONS)
    turn = script.last.seq
    script.reflected("reason", TOPIC, "the fees are high", turn=turn)
    script.said("no")
    one = dict(TABLE)
    one[TWO_REASONS] = [
        read_of(
            TWO_REASONS, effect("ground", "ethereum", "the fees are high", TWO_REASONS)
        )
    ]
    two = dict(TABLE)
    two[TWO_REASONS] = [
        read_of(
            TWO_REASONS,
            effect("ground", "ethereum", "the fees are high", TWO_REASONS),
            effect("ground", "ethereum", "nobody runs a node", TWO_REASONS),
        )
    ]
    for table in (one, two):
        state = fold(script.events, FakeRead(table))
        assert state.status("reason", TOPIC) == "reopened"
        assert ("reason", TOPIC) in state.open()
    both = fold(script.events, FakeRead(two))
    current = both.current("reason", TOPIC)
    assert current is not None and (current.slot, current.status) == (2, "proposed")


def test_yes_with_a_new_fill_confirms_and_adds() -> None:
    script = held()
    script.reflected("position", TOPIC, "too slow", turn=HOLD_TURN)
    script.said(YES_BECAUSE)
    state = run(script)
    assert state.status("position", TOPIC) == "confirmed"
    reason = state.current("reason", TOPIC)
    assert reason is not None and (reason.text, reason.status) == (
        "the fees are high",
        "proposed",
    )


def test_bare_no_reopens() -> None:
    script = held()
    script.reflected("position", TOPIC, "too slow", turn=HOLD_TURN)
    script.said("no")
    state = run(script)
    assert state.status("position", TOPIC) == "reopened"
    assert ("position", TOPIC) in state.open()
    assert len(state.fills[("position", TOPIC)]) == 1


def test_unread_answer_is_a_gap_with_the_asked_state() -> None:
    script = held()
    script.asked("reason", TOPIC)
    script.said(UNREAD)
    answer = script.last
    reader = FakeRead(TABLE)
    state = fold(script.events, reader)
    assert reader.calls[-1] == (UNREAD, ("reason", TOPIC))
    assert state.gaps == [(answer.seq, "reason")]
    assert state.status("reason", TOPIC) == "asked_empty"
    assert ("reason", TOPIC) in state.open()

    script.said(UNREAD)
    unasked = script.last
    later = run(script)
    assert later.gaps == [(answer.seq, "reason"), (unasked.seq, None)]


# --- the fold as a whole ---


def test_fold_is_pure(tmp_path: Path) -> None:
    script = Script()
    script.said(MEANING)
    script.said(GROUND)
    script.said(HOLD)
    script.reflected("position", TOPIC, "too slow", turn=3)
    script.said("yes")
    script.said(AGENT_TURN)
    script.agent_fill("objection", TOPIC, (4, 13))
    log = InputLog(tmp_path / "nested" / "input.jsonl")
    for event in script.events:
        log.append(event)
    log.append(Event("said", "s-other", PERSON, TOPIC, 1, text=HOLD))

    events = log.events(SESSION)
    assert events == script.events
    assert len(log.events()) == len(script.events) + 1
    assert events[-1].span == (4, 13)

    first = fold(events, FakeRead(TABLE))
    second = fold(events, FakeRead(TABLE))
    assert first == second
    shuffled = list(events)
    random.Random(7).shuffle(shuffled)
    assert fold(shuffled, FakeRead(TABLE)) == first
    assert first.current("objection", TOPIC) is not None


def test_fold_takes_the_topic_when_there_are_no_events() -> None:
    assert fold([], FakeRead(TABLE), topic="Ethereum").open() == [("meaning", TOPIC)]
    assert fold([], FakeRead(TABLE)).open() == []
    with pytest.raises(ValueError, match="topic"):
        _ = fold(held().events, FakeRead(TABLE), topic="cosmolocalism")


def test_an_effect_of_an_unknown_tool_raises() -> None:
    script = held()
    script.said(UNKNOWN_TOOL)
    with pytest.raises(ValueError, match="decline"):
        _ = run(script)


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

    script.said(GROUND)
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

    script.said(GROUND)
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


# --- agent fills ---


def test_agent_fill_is_proposed_and_marked() -> None:
    script = held()
    script.said(AGENT_TURN)
    turn = script.last
    script.agent_fill("reason", TOPIC, (4, 13), model="m-scripted")
    state = run(script)
    fill = state.current("reason", TOPIC)
    assert fill is not None
    assert fill.text == AGENT_TURN[4:13] == "gas costs"
    assert (
        fill.status,
        fill.source,
        fill.receipt,
        fill.model,
        fill.version,
        fill.slot,
        fill.turn,
    ) == (
        "proposed",
        "agent",
        None,
        "m-scripted",
        1,
        1,
        turn.seq,
    )
    assert state.focus == ("reason", TOPIC)


def test_admit_agent_fill_accepts_asked_empty_and_reopened() -> None:
    script = held()
    script.asked("reason", TOPIC)
    script.said(UNREAD)
    turn = script.last
    empty = run(script)
    assert empty.status("reason", TOPIC) == "asked_empty"
    assert admit_agent_fill(empty, turn, "reason", TOPIC, (0, 8)) is None

    script.reflected("position", TOPIC, "too slow", turn=HOLD_TURN)
    script.said("no")
    turn = script.last
    reopened = run(script)
    assert reopened.status("position", TOPIC) == "reopened"
    assert admit_agent_fill(reopened, turn, "position", TOPIC, (0, 2)) is None


def test_agent_fill_on_a_closed_state_is_refused_by_admit_but_kept_by_the_fold() -> (
    None
):
    script = Script()
    script.said(MEANING)
    script.said(AGENT_TURN)
    turn = script.last
    before = run(script)
    for name in ("reason", "meaning", "no-such-state"):
        refused = admit_agent_fill(before, turn, name, TOPIC, (4, 13))
        assert refused == Refused("state_not_open"), name

    # in the log anyway: an input, applied without re-judging the status
    script.agent_fill("reason", TOPIC, (4, 13))
    script.agent_fill("meaning", TOPIC, (4, 13))
    script.agent_fill("no-such-state", TOPIC, (4, 13))
    state = run(script)
    assert state.current("reason", TOPIC) is None
    assert [(f.state, f.text, f.source) for f in state.unattached] == [
        ("reason", "gas costs", "agent")
    ]
    meaning = state.fills[("meaning", TOPIC)]
    assert [(f.slot, f.version, f.source) for f in meaning] == [
        (1, 1, "construction"),
        (2, 1, "agent"),
    ]

    script.said(HOLD)
    attached = run(script)
    assert attached.unattached == []
    reason = attached.current("reason", TOPIC)
    assert reason is not None
    assert (
        reason.text,
        reason.version,
        reason.status,
        reason.source,
        reason.model,
        reason.turn,
    ) == (
        "gas costs",
        1,
        "proposed",
        "agent",
        "m-test",
        turn.seq,
    )


def test_agent_fill_span_outside_the_turn_is_refused() -> None:
    script = held()
    script.said(AGENT_TURN)
    turn = script.last
    before = run(script)
    end = len(AGENT_TURN)
    for span in ((0, end + 5), (-1, 3), (6, 6), (9, 4)):
        assert admit_agent_fill(before, turn, "reason", TOPIC, span) == Refused(
            "span_not_in_turn"
        )
    assert admit_agent_fill(before, turn, "reason", TOPIC, (0, end)) is None

    script.agent_fill("reason", TOPIC, (0, end + 5))
    assert run(script) == before


def test_agent_fill_without_a_turn_is_refused() -> None:
    state = fold([], FakeRead(TABLE))
    assert admit_agent_fill(state, None, "meaning", TOPIC, (0, 3)) == Refused("no_turn")

    script = Script()
    script.agent_fill("meaning", TOPIC, (0, 3))
    folded = run(script)
    assert folded.current("meaning", TOPIC) is None


def test_agent_fill_survives_replay_under_another_reader() -> None:
    script = Script()
    script.said(AGENT_MEANING_TURN)
    script.agent_fill("meaning", "it", (17, 33))
    script.said(MEANING)

    for reader in (FakeRead(TABLE), reads_nothing):
        state = fold(script.events, reader)
        first = state.fills[("meaning", TOPIC)][0]
        assert (first.text, first.source, first.receipt) == (
            "a world computer",
            "agent",
            None,
        )
    assert len(fold(script.events, FakeRead(TABLE)).fills[("meaning", TOPIC)]) == 2
    assert len(fold(script.events, reads_nothing).fills[("meaning", TOPIC)]) == 1


def test_agent_fill_on_a_child_state_survives_replay_under_a_reader_that_reads_nothing() -> (
    None
):
    script = held()
    script.said(AGENT_TURN)
    script.agent_fill("reason", TOPIC, (4, 13))

    read = run(script)
    filled = read.current("reason", TOPIC)
    assert filled is not None and filled.source == "agent"

    replayed = fold(script.events, reads_nothing)
    assert replayed.fills == {}
    assert [
        (f.state, f.about, f.text, f.source, f.receipt, f.model, f.turn)
        for f in replayed.unattached
    ] == [("reason", TOPIC, filled.text, "agent", None, "m-test", filled.turn)]
