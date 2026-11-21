"""What the interviewer may say next, as pure functions over a session's state: which open places it may ask about
(``probes``), how far the person has gone in each state (``coverage``), and the fixed lines.

A probe is one of ``state.open()``. They are ranked: a key whose parent is the state's focus (the key of the last
placed reading or agent fill) comes first, so the interview follows what the person just said; then the shallowest
key, the fewest hops from the topic's meaning; in the order of ``open()`` among equals. The agent chooses among the
first ``MAX_PLACES``; the first is asked when it chooses nothing. A key already asked ``MAX_ASKS`` times (once) is
never asked again, even when its answer was not read; the meaning alone may be asked a second time, since with nothing
else open a session would close after its first question. Once ``budget`` questions were asked on the topic nothing
is.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Literal

from construction_games.interview.schema import PARENT, STATES
from construction_games.interview.state import SessionState

Key = tuple[str, str]
#: how far a person has gone in a state: entries that stand, a position with nothing under it, or nothing
Coverage = Literal["filled", "thin", "untouched"]

#: what the interviewer says when a turn was logged but could not be read
FAILED_LINE = "Something went wrong on our side. Please send that again."
#: what the interviewer says when there is nothing left to ask
CLOSING_LINE = "Thank you. That is everything I wanted to ask about this."
#: what the interviewer says after several turns in a row could not be read
UNAVAILABLE_LINE = "We cannot continue right now. What you have said so far is saved."
#: a key asked this many times is never asked again (the meaning: once more)
MAX_ASKS = 1
#: the agent is offered at most this many open places to choose the next question from
MAX_PLACES = 3


def probes(
    state: SessionState, asked_counts: Mapping[Key, int], budget: int = 4
) -> list[Key]:
    """The open keys the next question may be about, best first, at most ``MAX_PLACES`` (see the module docstring);
    [] when there is none. ``asked_counts`` counts the questions already asked per key (``(state, about_key)``, the
    meaning keyed by the topic); their total is held against ``budget``."""
    if sum(asked_counts.values()) >= budget:
        return []
    candidates = [
        key
        for key in state.open()
        if asked_counts.get(key, 0) < MAX_ASKS + (key[0] == "meaning")
    ]
    ranked = sorted(  # stable: the order of open() among equals
        candidates,
        key=lambda key: (
            state.focus is None or parent_key(state.topic, key) != state.focus,
            depth(key[0]),
        ),
    )
    return ranked[:MAX_PLACES]


def coverage(state: SessionState) -> dict[str, Coverage]:
    """How far the person has gone in each state (``STATES`` order), from the placed entries that stand (proposed or
    confirmed; a rejected or withdrawn entry fills nothing): ``filled``; ``thin`` for the position when a position
    the person holds has nothing standing under it (no reason, objection, condition or link on its subject); else
    ``untouched``."""
    standing = {
        key
        for key, fills in state.fills.items()
        if any(fill.status in ("proposed", "confirmed") for fill in fills)
    }
    found: dict[str, Coverage] = {
        name: "filled" if any(key[0] == name for key in standing) else "untouched"
        for name in STATES
    }
    under = {key[1] for key in standing if PARENT[key[0]] == "position"}
    if any(key[0] == "position" and key[1] not in under for key in standing):
        found["position"] = "thin"
    return found


def parent_key(topic: str, key: Key) -> Key | None:
    """The key ``key`` hangs under: the topic's meaning for a position, the same ``about``'s parent state otherwise,
    None for the meaning."""
    parent = PARENT[key[0]]
    if parent is None:
        return None
    return (parent, topic) if parent == "meaning" else (parent, key[1])


def depth(state: str) -> int:
    """How many hops ``state`` is from the meaning (0 for the meaning itself)."""
    hops = 0
    parent = PARENT[state]
    while parent is not None:
        hops += 1
        parent = PARENT[parent]
    return hops
