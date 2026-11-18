"""The input log and the fold of a session's events into its state graph. No engine: the reader is a fake built from a
dict of text to reads, and every sentence here is invented."""

from __future__ import annotations

import random
from pathlib import Path

from construction_games.interview.log import Event, InputLog
from construction_games.interview.state import (
    Effect,
    Fill,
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
HOLD_AGAIN = "Actually ethereum is too expensive."
GROUND = "Because the fees are high."
HOLD_ROLLUPS = "Rollups are the way forward."
GROUND_ROLLUPS = "Rollups help because the  Fees are high."
UNREAD = "Honestly the docs are a mess."
CORRECTION = "No, it is too expensive."
AGENT_TURN = "The gas costs hurt small users."
AGENT_MEANING_TURN = "I think of it as a world computer."


def receipt(tool: str, sentence: str) -> Receipt:
    return Receipt((f"cxn.test.{tool}",), "g-test", (0, len(sentence)), None)


def effect(tool: str, about: str, text: str, sentence: str) -> Effect:
    return Effect(tool, about, text, None, receipt(tool, sentence))


def read_of(sentence: str, *effects: Effect) -> Read:
    return Read(sentence, effects, None, False)


def reply(word: str) -> Read:
    assert word in ("yes", "no")
    return Read(word, (), "yes" if word == "yes" else "no", False)


TABLE: dict[str, list[Read]] = {
    # the `about` of a `mean` is ignored: meaning is keyed by the session topic
    MEANING: [read_of(MEANING, effect("mean", "it", "a shared computer", MEANING))],
    HOLD: [read_of(HOLD, effect("hold", "ethereum", "too slow", HOLD))],
    HOLD_AGAIN: [
        read_of(HOLD_AGAIN, effect("hold", " Ethereum ", "too expensive", HOLD_AGAIN))
    ],
    GROUND: [
        read_of(GROUND, effect("ground", "ethereum", "the fees are high", GROUND))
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
}


class FakeRead:
    """A reader from a dict: a text it knows gives its reads, any other text one unread sentence. Records each call."""

    def __init__(self, table: dict[str, list[Read]]) -> None:
        self.table: dict[str, list[Read]] = table
        self.calls: list[tuple[str, tuple[str, str] | None]] = []

    def __call__(self, text: str, asked: tuple[str, str] | None) -> list[Read]:
        self.calls.append((text, asked))
        return list(self.table.get(text, [Read(text, (), None, True)]))


class Script:
    """Events of one session, numbered in the order they are added; ``last`` is the latest."""

    def __init__(self) -> None:
        self.events: list[Event] = []

    @property
    def last(self) -> Event:
        return self.events[-1]

    def said(self, text: str) -> None:
        seq = len(self.events) + 1
        self.events.append(Event("said", SESSION, PERSON, TOPIC, seq, text=text))

    def asked(self, state: str, about: str, *, reflect: bool = False) -> None:
        seq, text = len(self.events) + 1, "reflect" if reflect else None
        self.events.append(
            Event(
                "asked",
                SESSION,
                PERSON,
                TOPIC,
                seq,
                text=text,
                state=state,
                about=about,
            )
        )

    def agent_fill(
        self, state: str, about: str, span: tuple[int, int], model: str = "m-test"
    ) -> None:
        seq = len(self.events) + 1
        self.events.append(
            Event(
                "agent_fill",
                SESSION,
                PERSON,
                TOPIC,
                seq,
                state=state,
                about=about,
                span=span,
                model=model,
            )
        )


def run(script: Script) -> SessionState:
    return fold(script.events, FakeRead(TABLE))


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
    assert early.unattached == list(TABLE[GROUND][0].effects)
    assert early.current("reason", TOPIC) is None
    assert early.status("reason", TOPIC) == "not_asked"

    script.said(HOLD)
    state = run(script)
    assert state.unattached == []
    reason = state.current("reason", TOPIC)
    assert reason is not None
    assert (reason.text, reason.version, reason.status, reason.source) == (
        "the fees are high",
        1,
        "proposed",
        "construction",
    )
    assert state.status("example", TOPIC) == "open"


def test_correction_adds_a_version() -> None:
    script = Script()
    script.said(MEANING)
    script.said(HOLD)
    script.said(HOLD_AGAIN)
    state = run(script)
    versions = state.fills[("position", TOPIC)]
    assert [(f.version, f.text) for f in versions] == [
        (1, "too slow"),
        (2, "too expensive"),
    ]
    current = state.current("position", "Ethereum")
    assert current is not None and current.version == 2


def test_yes_confirms_only_that_version() -> None:
    script = Script()
    script.said(MEANING)
    script.said(HOLD)
    script.asked("position", TOPIC, reflect=True)
    script.said("yes")
    confirmed = run(script)
    assert confirmed.status("position", TOPIC) == "confirmed"

    script.said(HOLD_AGAIN)
    state = run(script)
    assert [f.status for f in state.fills[("position", TOPIC)]] == [
        "confirmed",
        "proposed",
    ]
    assert state.status("position", TOPIC) == "proposed"


def test_bare_no_reopens() -> None:
    script = Script()
    script.said(MEANING)
    script.said(HOLD)
    script.asked("position", TOPIC, reflect=True)
    script.said("no")
    state = run(script)
    assert state.status("position", TOPIC) == "reopened"
    assert ("position", TOPIC) in state.open()
    assert len(state.fills[("position", TOPIC)]) == 1


def test_no_with_a_fill_for_that_state_adds_a_version() -> None:
    script = Script()
    script.said(MEANING)
    script.said(HOLD)
    script.asked("position", TOPIC, reflect=True)
    script.said(CORRECTION)
    state = run(script)
    versions = state.fills[("position", TOPIC)]
    assert [(f.version, f.text, f.status) for f in versions] == [
        (1, "too slow", "proposed"),
        (2, "too expensive", "proposed"),
    ]
    assert state.status("position", TOPIC) == "proposed"


def test_reason_under_two_positions_is_two_nodes() -> None:
    script = Script()
    script.said(MEANING)
    script.said(HOLD)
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


def test_unread_answer_is_a_gap_with_the_asked_state() -> None:
    script = Script()
    script.said(MEANING)
    script.said(HOLD)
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


def test_fold_is_pure(tmp_path: Path) -> None:
    script = Script()
    script.said(MEANING)
    script.said(GROUND)
    script.said(HOLD)
    script.asked("position", TOPIC, reflect=True)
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


def test_agent_fill_is_proposed_and_marked() -> None:
    script = Script()
    script.said(MEANING)
    script.said(HOLD)
    script.said(AGENT_TURN)
    script.agent_fill("reason", TOPIC, (4, 13), model="m-scripted")
    state = run(script)
    fill = state.current("reason", TOPIC)
    assert fill is not None
    assert fill.text == AGENT_TURN[4:13] == "gas costs"
    assert (fill.status, fill.source, fill.receipt, fill.model, fill.version) == (
        "proposed",
        "agent",
        None,
        "m-scripted",
        1,
    )
    assert state.focus == ("reason", TOPIC)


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
    assert len(state.unattached) == 1
    waiting = state.unattached[0]
    assert isinstance(waiting, Fill)
    assert (waiting.state, waiting.text, waiting.source) == (
        "reason",
        "gas costs",
        "agent",
    )
    meaning = state.fills[("meaning", TOPIC)]
    assert [(f.version, f.source) for f in meaning] == [
        (1, "construction"),
        (2, "agent"),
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
    ) == (
        "gas costs",
        1,
        "proposed",
        "agent",
        "m-test",
    )


def test_agent_fill_span_outside_the_turn_is_refused() -> None:
    script = Script()
    script.said(MEANING)
    script.said(HOLD)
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

    def reads_nothing(text: str, _asked: tuple[str, str] | None) -> list[Read]:
        return [Read(text, (), None, True)]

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
    script = Script()
    script.said(MEANING)
    script.said(HOLD)
    script.said(AGENT_TURN)
    script.agent_fill("reason", TOPIC, (4, 13))

    read = run(script)
    filled = read.current("reason", TOPIC)
    assert filled is not None and filled.source == "agent"

    def reads_nothing(text: str, _asked: tuple[str, str] | None) -> list[Read]:
        return [Read(text, (), None, True)]

    replayed = fold(script.events, reads_nothing)
    assert replayed.fills == {}
    assert len(replayed.unattached) == 1
    kept = replayed.unattached[0]
    assert isinstance(kept, Fill)
    assert (
        kept.state,
        kept.about,
        kept.text,
        kept.source,
        kept.receipt,
        kept.model,
    ) == (
        "reason",
        TOPIC,
        filled.text,
        "agent",
        None,
        "m-test",
    )
