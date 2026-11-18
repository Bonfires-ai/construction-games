"""What the interviewer may say next, as pure functions over a session's state: which open state to ask about
(``next_probe``), the exact reflection of a person's words (``reflection``) and the two fixed lines.

A probe is one of ``state.open()``. A key whose parent is the state's focus (the key of the last placed reading or agent
fill) comes first, so the interview follows what the person just said; otherwise the shallowest key, the fewest hops
from the topic's meaning, in the order of ``open()`` among equals. A key already asked ``MAX_ASKS`` times is never
asked again, and once ``budget`` questions were asked on the topic nothing is.
"""

from __future__ import annotations

from collections.abc import Mapping

from construction_games.interview.schema import PARENT
from construction_games.interview.state import SessionState

Key = tuple[str, str]

#: what the interviewer says when a turn was logged but could not be read
FAILED_LINE = "Something went wrong on our side. Please send that again."
#: what the interviewer says when there is nothing left to reflect or ask
CLOSING_LINE = "Thank you. That is everything I wanted to ask about this."
#: what the interviewer says after several turns in a row could not be read
UNAVAILABLE_LINE = "We cannot continue right now. What you have said so far is saved."
#: a key asked this many times is never asked again
MAX_ASKS = 2


def reflection(span: str) -> str:
    """The person's own words said back: exactly ``You said “{span}”. Is that right?``."""
    return f"You said “{span}”. Is that right?"


def next_probe(
    state: SessionState, asked_counts: Mapping[Key, int], budget: int = 4
) -> Key | None:
    """The open key to ask about next, or None (see the module docstring). ``asked_counts`` counts the questions
    already asked per key (``(state, about_key)``, the meaning keyed by the topic); their total is held against
    ``budget``."""
    if sum(asked_counts.values()) >= budget:
        return None
    candidates = [key for key in state.open() if asked_counts.get(key, 0) < MAX_ASKS]
    if state.focus is not None:
        for key in candidates:
            if parent_key(state.topic, key) == state.focus:
                return key
    return min(candidates, key=lambda key: depth(key[0]), default=None)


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
