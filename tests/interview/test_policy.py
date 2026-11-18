"""What the interviewer may say next: which open state it asks about, and its fixed lines. No engine: states are
folded from invented turns with a reader made from a dict."""

from __future__ import annotations

from construction_games.interview.log import Event
from construction_games.interview.policy import (
    CLOSING_LINE,
    FAILED_LINE,
    next_probe,
    reflection,
)
from construction_games.interview.state import (
    Effect,
    Read,
    Receipt,
    SessionState,
    fold,
)

SESSION = "s-policy"
PERSON = "p-00000000"
TOPIC = "decentralization"

MEANING = "Decentralization means nobody owns it."
HOLD_TOPIC = "Decentralization is too slow."
HOLD_X = "Rollups are the way forward."
HOLD_Y = "Validators are too few."


def _read(sentence: str, tool: str, about: str, text: str) -> list[Read]:
    receipt = Receipt((f"cxn.test.{tool}",), "g-test", (0, len(sentence)), None)
    return [Read(sentence, (Effect(tool, about, text, None, receipt),), None, False)]


TABLE: dict[str, list[Read]] = {
    MEANING: _read(MEANING, "mean", "it", "nobody owns it"),
    HOLD_TOPIC: _read(HOLD_TOPIC, "hold", "decentralization", "too slow"),
    HOLD_X: _read(HOLD_X, "hold", "rollups", "the way forward"),
    HOLD_Y: _read(HOLD_Y, "hold", "validators", "too few"),
}


def read(text: str, _asked: tuple[str, str] | None) -> list[Read]:
    return list(TABLE.get(text, [Read(text, (), None, True)]))


def state_after(*turns: str) -> SessionState:
    events = [
        Event("said", SESSION, PERSON, TOPIC, seq, text=text)
        for seq, text in enumerate(turns, start=1)
    ]
    return fold(events, read, TOPIC)


def test_reflection_and_the_fixed_lines():
    assert reflection("nobody owns it") == "You said “nobody owns it”. Is that right?"
    assert FAILED_LINE == "Something went wrong on our side. Please send that again."
    assert CLOSING_LINE == "Thank you. That is everything I wanted to ask about this."


def test_first_probe_is_the_meaning():
    assert next_probe(state_after(), {}) == ("meaning", TOPIC)


def test_probe_prefers_child_of_focus():
    state = state_after(MEANING, HOLD_X, HOLD_Y)
    assert state.focus == ("position", "validators")
    open_keys = state.open()
    # shallower and earlier keys are open, yet a child of the focus is asked
    assert open_keys.index(("position", TOPIC)) < open_keys.index(("reason", "rollups"))
    assert open_keys.index(("reason", "rollups")) < open_keys.index(
        ("reason", "validators")
    )
    assert next_probe(state, {}) == ("reason", "validators")
    # the focus's first child asked twice: its next child
    assert next_probe(state, {("reason", "validators"): 2}) == (
        "objection",
        "validators",
    )


def test_without_a_child_of_the_focus_the_shallowest_is_asked():
    state = state_after(MEANING, HOLD_X, HOLD_Y)
    asked_out = {
        key: 2
        for key in state.open()
        if key[1] == "validators" and key[0] != "position"
    }
    # every child of the focus is asked out (2 each): the shallowest open key, the topic's position
    assert next_probe(state, asked_out, budget=100) == ("position", TOPIC)
    # ties between equally deep keys go by the order of open()
    asked_out[("position", TOPIC)] = 2
    assert next_probe(state, asked_out, budget=100) == ("reason", "rollups")


def test_budget_ends_topic():
    state = state_after(MEANING, HOLD_TOPIC)
    assert next_probe(state, {("meaning", TOPIC): 1, ("position", TOPIC): 2}) == (
        "reason",
        TOPIC,
    )
    spent = {("meaning", TOPIC): 1, ("position", TOPIC): 1, ("x", "y"): 2}
    assert next_probe(state, spent) is None
    assert next_probe(state, spent, budget=5) == ("reason", TOPIC)
    assert next_probe(state, {}, budget=0) is None


def test_never_asks_a_closed_state():
    # the meaning holds an entry (proposed): it is not open, so its child is asked
    filled = state_after(MEANING)
    assert ("meaning", TOPIC) not in filled.open()
    assert next_probe(filled, {}) == ("position", TOPIC)
    # a key asked twice is never asked again; with nothing else open there is no probe
    empty = state_after()
    assert next_probe(empty, {("meaning", TOPIC): 2}, budget=10) is None
    # whatever was asked, every probe is a key of open()
    state = state_after(MEANING, HOLD_X, HOLD_Y)
    counts: dict[tuple[str, str], int] = {}
    seen: list[tuple[str, str]] = []
    while (key := next_probe(state, counts, budget=1000)) is not None:
        assert key in state.open()
        counts[key] = counts.get(key, 0) + 1
        seen.append(key)
    assert all(counts[key] == 2 for key in state.open())
    assert len(seen) == 2 * len(state.open())
