"""The state schema and the seven-tool catalogue every later interview task imports."""

from __future__ import annotations

from construction_games.interview.schema import (
    PARENT,
    STATES,
    TOOL_STATE,
    load_catalogue,
)


def test_catalogue_loads() -> None:
    catalogue = load_catalogue()
    assert len(catalogue.tools) == 7
    assert {tool.name for tool in catalogue.tools} == set(TOOL_STATE)


def test_every_state_reaches_a_root() -> None:
    for state in STATES:
        node = state
        hops = 0
        while (parent := PARENT[node]) is not None:
            node = parent
            hops += 1
            assert hops <= 3, state


def test_tool_state_covers_states() -> None:
    assert set(TOOL_STATE.values()) == set(STATES)
    assert set(PARENT) == set(STATES)
