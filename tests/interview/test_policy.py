"""What the interviewer may say next: which open state it asks about, and its fixed lines. No engine: states are
folded from invented turns with a reader made from a dict."""

from __future__ import annotations

from construction_games.interview.log import Event
from construction_games.interview.policy import (
    CLOSING_LINE,
    FAILED_LINE,
    MAX_PLACES,
    coverage,
    probes,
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
WHY = "Decentralization is slow because of the handoffs."


def _read(sentence: str, tool: str, about: str, text: str) -> list[Read]:
    receipt = Receipt((f"cxn.test.{tool}",), "g-test", (0, len(sentence)), None)
    return [Read(sentence, (Effect(tool, about, text, None, receipt),), None, False)]


TABLE: dict[str, list[Read]] = {
    MEANING: _read(MEANING, "mean", "it", "nobody owns it"),
    HOLD_TOPIC: _read(HOLD_TOPIC, "hold", "decentralization", "too slow"),
    HOLD_X: _read(HOLD_X, "hold", "rollups", "the way forward"),
    HOLD_Y: _read(HOLD_Y, "hold", "validators", "too few"),
    WHY: _read(WHY, "ground", "decentralization", "the handoffs"),
}


def read(text: str, _asked: tuple[str, str] | None) -> list[Read]:
    return list(TABLE.get(text, [Read(text, (), None, True)]))


def state_after(*turns: str) -> SessionState:
    events = [
        Event("said", SESSION, PERSON, TOPIC, seq, text=text)
        for seq, text in enumerate(turns, start=1)
    ]
    return fold(events, read, TOPIC)


def next_probe(
    state: SessionState, asked_counts: dict[tuple[str, str], int], budget: int = 4
) -> tuple[str, str] | None:
    """The first of ``probes``: the place asked about when the agent chooses nothing (the template agent's)."""
    return next(iter(probes(state, asked_counts, budget)), None)


def test_the_places_offered_are_ranked_and_at_most_three():
    """Children of the focus first, in the order of ``open()``, then the shallowest; never more than ``MAX_PLACES``,
    never a key asked out, and nothing once the budget is spent."""
    state = state_after(MEANING, HOLD_X, HOLD_Y)
    assert MAX_PLACES == 3
    assert probes(state, {}) == [
        ("reason", "validators"),
        ("objection", "validators"),
        ("condition", "validators"),
    ]
    asked_out = {
        key: 2
        for key in state.open()
        if key[1] == "validators" and key[0] != "position"
    }
    assert probes(state, asked_out, budget=100) == [
        ("position", TOPIC),
        ("reason", "rollups"),
        ("objection", "rollups"),
    ]
    assert probes(state_after(), {}) == [("meaning", TOPIC)]
    assert probes(state, {}, budget=0) == []


def test_coverage_says_how_far_the_person_has_gone_in_each_state():
    """Filled, thin (a position with nothing under it) or untouched, per state; a rejected entry fills nothing."""
    untouched = dict.fromkeys(
        ("reason", "objection", "example", "condition", "link"), "untouched"
    )
    assert coverage(state_after()) == {
        "meaning": "untouched",
        "position": "untouched",
        **untouched,
    }
    assert coverage(state_after(MEANING, HOLD_TOPIC)) == {
        "meaning": "filled",
        "position": "thin",
        **untouched,
    }
    grounded = [
        Event("said", SESSION, PERSON, TOPIC, 1, text=MEANING),
        Event("said", SESSION, PERSON, TOPIC, 2, text=HOLD_TOPIC),
        Event("said", SESSION, PERSON, TOPIC, 3, text=WHY),
    ]
    assert coverage(fold(grounded, read, TOPIC)) == {
        "meaning": "filled",
        "position": "filled",
        **untouched,
        "reason": "filled",
    }
    # a second position with nothing under it: thin again; and the reason rejected at a recap fills nothing
    assert coverage(fold([*grounded, Event("said", SESSION, PERSON, TOPIC, 4, text=HOLD_X)], read, TOPIC))["position"] == "thin"  # fmt: skip
    rejected = [
        *grounded,
        Event("recap", SESSION, PERSON, TOPIC, 4, lines=(("reason", TOPIC, 3, "the handoffs", None),)),
        Event("said", SESSION, PERSON, TOPIC, 5, text="no"),
        Event("answered", SESSION, PERSON, TOPIC, 6, turn=5, reply="no", answers=((0, "rejection", ()),)),
    ]  # fmt: skip
    gone = coverage(fold(rejected, read, TOPIC))
    assert (gone["position"], gone["reason"]) == ("thin", "untouched")


def test_the_fixed_lines():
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


def test_a_place_is_asked_once_and_the_meaning_at_most_twice():
    """A place whose answer was not read stays open, but it is not asked again; only the meaning may be asked a second
    time (with nothing else open, a session would otherwise close after its first question)."""
    state = state_after(MEANING, HOLD_X, HOLD_Y)
    assert next_probe(state, {("reason", "validators"): 1}) == (
        "objection",
        "validators",
    )
    empty = state_after()
    assert next_probe(empty, {("meaning", TOPIC): 1}, budget=10) == ("meaning", TOPIC)
    assert next_probe(empty, {("meaning", TOPIC): 2}, budget=10) is None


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
    # the meaning asked twice is never asked again; with nothing else open there is no probe
    empty = state_after()
    assert next_probe(empty, {("meaning", TOPIC): 2}, budget=10) is None
    # whatever was asked, every probe is a key of open(), each asked once
    state = state_after(MEANING, HOLD_X, HOLD_Y)
    counts: dict[tuple[str, str], int] = {}
    seen: list[tuple[str, str]] = []
    while (key := next_probe(state, counts, budget=1000)) is not None:
        assert key in state.open()
        counts[key] = counts.get(key, 0) + 1
        seen.append(key)
    assert all(counts[key] == 1 for key in state.open())
    assert len(seen) == len(state.open())
