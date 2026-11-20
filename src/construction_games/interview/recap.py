"""A person's view of a session: the lines a page shows them, in their own words, and how their member check grades
each line. Pure. The harness logs the lines as shown (a ``recap`` event) and what the person answered (the ``answered``
record) when the member check is given (``Harness.member_check``); the fold and the batch read that record and never
this module's rule again.

The lines (``lines``). Every placed entry of the session whose status is ``proposed`` or ``confirmed`` (not a rejected,
``reopened``, one, not a withdrawn one, and not an unattached one), once, as its identity's parts ``(state, about,
turn, text, to)`` (``log.Line``), grouped the way the tree reads: the topic's meaning, then each position key, in the
order its first entry arrived, with what hangs under it (its reasons, then its objections, conditions and links), each
key's entries in order of arrival. An example is keyed by its subject, which every reason on that subject shares, so
the model ties it to no one reason: its own reason is taken to be the latest reason on its subject (whatever that
reason's status) given in or before the example's turn (the first one when there is none), and it is listed right
after it. A line whose parent is not listed is an orphan: a subtree whose position or reason has no listed line (all
rejected or withdrawn, the key still live) comes after every other line, and an example whose own reason is not listed
comes last; each at the top level, so no other line's children follow it. A provisional entry (a form on trial read
it), an agent's and a reply entry are listed like any other.

The depths (``layout``): a line sits one level under the line it hangs under (an example under its own reason alone),
and at the top level when that line is not listed, never under another line. A page shows the words, the person's own
(the bound span), with no paraphrase and no link target (the agent gives a link's target without quoting the turn).

The member check (``checked``). The person saw every line and said which are not quite theirs, by place. A line they
left as it is is confirmed. A rejected line is a ``correction`` when the forms read what they would say instead, at the
line's place, as other words for the line's key (or, for a link, another target), else a ``rejection``.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence

from construction_games.interview.grade import CONFIRMED, Grade
from construction_games.interview.log import Line
from construction_games.interview.schema import PARENT, STATES, TOOL_STATE
from construction_games.interview.state import (
    Fill,
    Identity,
    Key,
    Read,
    SessionState,
    squash,
)

__all__ = ["checked", "identity_of", "layout", "line_of", "lines"]


def line_of(fill: Fill) -> Line:
    """``fill``'s identity parts, as a view lists it."""
    return (fill.state, fill.about, fill.turn, fill.text, fill.to)


def _key(topic: str, state: str, about: str) -> Key:
    """As the fold keys it: the meaning by the topic (squashed), any other state by its squashed ``about``."""
    return (state, squash(topic)) if state == "meaning" else (state, squash(about))


def identity_of(line: Line, topic: str) -> Identity:
    """The identity (``state.identity``) of the entry ``line`` names, in a session on ``topic``."""
    state, about, turn, words, to = line
    target = to if state == "link" else None
    return (
        *_key(topic, state, about),
        turn,
        squash(words),
        squash(target or "") or None,
    )


def _listed(state: SessionState, key: Key) -> list[Fill]:
    """The placed entries of ``key`` a view lists: proposed or confirmed, in order of arrival."""
    return [
        fill
        for fill in state.fills.get(key, [])
        if fill.status in ("proposed", "confirmed")
    ]


def lines(state: SessionState) -> tuple[Line, ...]:
    """The lines of the view of ``state`` (see the module docstring)."""
    main: list[Line] = []
    orphans: list[
        Line
    ] = []  # subtrees whose parent has no line listed: at the top level, after the rest
    loose: list[
        Line
    ] = []  # examples whose own reason is not listed: at the top level, last

    def walk(key: Key, sink: list[Line]) -> None:
        if key[0] == "reason":
            every = state.fills.get(key, [])
            shown = _listed(state, key)
            examples = _listed(state, ("example", key[1]))
            for reason in shown:
                sink.append(line_of(reason))
                sink.extend(
                    line_of(e) for e in examples if _own_reason(e, every) is reason
                )
            loose.extend(
                line_of(e)
                for e in examples
                if all(_own_reason(e, every) is not reason for reason in shown)
            )
            return
        own = _listed(state, key)
        sink.extend(line_of(fill) for fill in own)
        if key[0] == "meaning":
            children = [found for found in state.fills if found[0] == "position"]
        else:
            children = [
                (child, key[1])
                for child in STATES
                if PARENT[child] == key[0] and (child, key[1]) in state.fills
            ]
        for child in children:
            walk(child, sink if own else orphans)

    if state.topic:
        walk(("meaning", state.topic), main)
    return (*main, *orphans, *loose)


def _own_reason(example: Fill, reasons: Sequence[Fill]) -> Fill | None:
    """The reason an example belongs to, among every reason on its subject (``reasons``, whatever their status): the
    latest given in or before its turn, else the first; None when there is none."""
    given = [reason for reason in reasons if reason.turn <= example.turn]
    return given[-1] if given else (reasons[0] if reasons else None)


def layout(state: SessionState, listed: Sequence[Line]) -> tuple[int, ...]:
    """Each line's depth in the view ``listed`` (``lines``) of a session whose state is ``state``: one more than the
    line it hangs under when that line is listed before it, else 0 (the top level). A position hangs under a meaning
    line, a reason, objection, condition or link under a position line on its subject, and an example under its own
    reason (``_own_reason``, among every reason on its subject in ``state``), never under another reason."""
    at_line: dict[Line, int] = {}
    depths: list[int] = []
    for at, line in enumerate(listed):
        _ = at_line.setdefault(line, at)
        parent: int | None
        if line[0] == "example":
            every = state.fills.get(("reason", squash(line[1])), [])
            example = next(
                (
                    f
                    for f in state.fills.get(("example", squash(line[1])), [])
                    if line_of(f) == line
                ),
                None,
            )
            own = _own_reason(example, every) if example is not None else None
            parent = at_line.get(line_of(own)) if own is not None else None
        else:
            parent = _parent_at(listed, at)
        depths.append(0 if parent is None or parent >= at else depths[parent] + 1)
    return tuple(depths)


def _parent_at(listed: Sequence[Line], at: int) -> int | None:
    """The place in ``listed`` of the line the line at ``at`` hangs under, when one is listed before it: for a
    position, a meaning line; for any other state, a line of its parent key (the parent state, the same ``about``)."""
    state, about = listed[at][0], squash(listed[at][1])
    parent = PARENT.get(state)
    if parent is None:
        return None
    for before in range(at - 1, -1, -1):
        other = listed[before]
        if other[0] == parent and (parent == "meaning" or squash(other[1]) == about):
            return before
    return None


def checked(
    listed: Sequence[Line],
    rejected: Collection[int],
    corrections: Mapping[int, Sequence[Read]],
    topic: str,
) -> tuple[Grade, ...]:
    """How a member check grades the view ``listed``, one grade per line, in order: a line whose place is not in
    ``rejected`` is confirmed (``grade.CONFIRMED``); a rejected one is a ``correction`` when the reads of the person's
    correction for it (``corrections``, by place, read at the line's place) hold a reading with the line's key and
    other words (or, for a link, another target), else a ``rejection``."""
    return tuple(
        CONFIRMED
        if at not in rejected
        else "correction"
        if _fills_otherwise(topic, corrections.get(at, ()), line)
        else "rejection"
        for at, line in enumerate(listed)
    )


def _fills_otherwise(topic: str, reads: Sequence[Read], line: Line) -> bool:
    """Whether one of the effects of ``reads`` (one with words) has ``line``'s key and other words, or for a link
    another target, than ``line``."""
    key = _key(topic, line[0], line[1])
    said = (squash(line[3]), squash(line[4] or "") or None)
    for effect in (effect for read in reads for effect in read.effects):
        state = TOOL_STATE.get(effect.tool)
        if state is None or not squash(effect.text):
            continue
        if _key(topic, state, effect.about) != key:
            continue
        target = (squash(effect.to or "") or None) if state == "link" else None
        if (squash(effect.text), target) != said:
            return True
    return False
