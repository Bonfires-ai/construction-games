"""Replaying the input log against a built grammar: the derived log recomputed, session by session, as the batch
(``growth.batch``) needs it.

* ``sessions(log)``: each session's events in ``seq`` order, the sessions in the order they first appear in the log.
* ``cached(read)``: ``read`` (a ``Reader.read``) that reads each ``(text, asked)`` once, as the harness does; a read that
  raises is not cached. One cached read per grammar serves every fold below.
* ``replay(events, read)``: one session folded whole (``state.fold``) with each turn's reads, every turn read with the
  ``asked`` the fold gives it (``harness.pending_asked``).
* ``open_states(events, turn, read)``: the states open just after the turn ``turn`` was read, before any agent fill of
  it: the fold of the session's events up to that ``said`` event.
* ``recompute_standing(sessions, read, standing)``: every reply to a reflection graded with the harness's own rule
  (``harness.reply_grade``) and recorded in ``standing``, so standing is recomputed from the logs alone.
* ``changed_readings(before, after, skip)``: the units a construction read in one replay that another replay reads
  otherwise, unit by unit (session, turn, place among the turn's reads; the reader's split does not depend on the
  grammar), with the construction names the other replay gives each.

Nothing here writes but ``recompute_standing``, into the ledger it is given, and nothing logs.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass

from memory_kernel.runtime.constructions import spec_id

from construction_games.interview.grade import Standing
from construction_games.interview.harness import pending_asked, reply_grade
from construction_games.interview.log import Event, InputLog
from construction_games.interview.state import (
    Fill,
    Read,
    ReadFn,
    SessionState,
    fold,
)

Key = tuple[str, str]


def sessions(log: InputLog) -> dict[str, tuple[Event, ...]]:
    """Each session of ``log`` by its id: its events in ``seq`` order; the sessions in order of first appearance."""
    found: dict[str, list[Event]] = {}
    for event in log.events():
        found.setdefault(event.session, []).append(event)
    return {
        session: tuple(sorted(events, key=lambda event: event.seq))
        for session, events in found.items()
    }


def cached(read: ReadFn) -> ReadFn:
    """``read`` reading each ``(text, asked)`` once; a read that raises is not cached. Each call gets a new list."""
    held: dict[tuple[str, Key | None], list[Read]] = {}

    def reading(text: str, asked: Key | None) -> list[Read]:
        found = held.get((text, asked))
        if found is None:
            found = read(text, asked)
            held[(text, asked)] = found
        return list(found)

    return reading


@dataclass(frozen=True)
class TurnRead:
    """One turn (a ``said`` event), the ``asked`` it was read with and its reads."""

    said: Event
    asked: Key | None
    reads: tuple[Read, ...]


@dataclass(frozen=True)
class Replayed:
    """One session replayed: its events in ``seq`` order, its state graph and each turn's reads, in order."""

    events: tuple[Event, ...]
    state: SessionState
    turns: tuple[TurnRead, ...]

    def entries(self) -> list[Fill]:
        """Every entry of the state graph: the placed ones by key, then the unattached ones."""
        placed = [fill for fills in self.state.fills.values() for fill in fills]
        return [*placed, *self.state.unattached]


def replay(events: Sequence[Event], read: ReadFn) -> Replayed:
    """The session ``events`` (one session's, in any order) folded whole with ``read``, with each turn's reads."""
    ordered = tuple(sorted(events, key=lambda event: event.seq))
    topic = ordered[0].topic if ordered else None
    turns: list[TurnRead] = []
    for index, event in enumerate(ordered):
        if event.kind != "said":
            continue
        asked = pending_asked(ordered[:index], event.topic)
        turns.append(TurnRead(event, asked, tuple(read(event.text or "", asked))))
    return Replayed(ordered, fold(ordered, read, topic), tuple(turns))


def open_states(events: Sequence[Event], turn: int, read: ReadFn) -> tuple[str, ...]:
    """The states open (``SessionState.open``) once the turn ``turn`` was read: the fold of the session's events up to
    and including that ``said`` event, each state once, in ``open()`` order."""
    ordered = sorted(events, key=lambda event: event.seq)
    upto = [event for event in ordered if event.seq <= turn]
    if not upto:
        return ()
    state = fold(upto, read, upto[0].topic)
    return tuple(dict.fromkeys(key[0] for key in state.open()))


def recompute_standing(
    replays: Iterable[Sequence[Event]], read: ReadFn, standing: Standing
) -> None:
    """Grade every turn that answers a reflection in each session of ``replays`` (each a session's events) with
    ``harness.reply_grade``, as the harness grades it live, and record the grade in ``standing`` for the turn's
    person."""
    for events in replays:
        ordered = sorted(events, key=lambda event: event.seq)
        for index, event in enumerate(ordered):
            if event.kind != "said":
                continue
            found = reply_grade(ordered[:index], event.text or "", read, event.topic)
            if found is not None:
                constructions, verdict = found
                standing.record(constructions, verdict, event.person)


#: a unit's reading as ``changed_readings`` compares it: its effects (tool, about, text, to) and the construction
#: names on their receipts (a receipt's grammar hash and trial mark are left out: they differ between any two versions)
Reading = tuple[
    tuple[tuple[str, str, str, str | None], ...], tuple[tuple[str, ...], ...]
]


def reading_of(found: Read) -> Reading:
    """``found``'s effects and the construction names on their receipts."""
    return (
        tuple((e.tool, e.about, e.text, e.to) for e in found.effects),
        tuple(e.receipt.constructions for e in found.effects),
    )


def changed_readings(
    before: Mapping[str, Replayed],
    after: Mapping[str, Replayed],
    skip: AbstractSet[str],
) -> list[tuple[str, ...]]:
    """For each unit a construction read in ``before`` (a sentence of a turn, or the rest of one after a reply token,
    found by session, turn ``seq`` and place among the turn's reads) that ``after`` reads otherwise (other effects,
    other construction names on their receipts, or unread), the construction names ``after``'s receipts give it, each
    once (none when unread), in log order. A unit ``before`` read through a construction whose spec id is in ``skip``
    is not compared, nor a session or turn ``after`` does not hold."""
    out: list[tuple[str, ...]] = []
    for sid, was in before.items():
        now = after.get(sid)
        if now is None:
            continue
        turns = {turn.said.seq: turn for turn in now.turns}
        for turn in was.turns:
            other = turns.get(turn.said.seq)
            if other is None:
                continue
            for index, unit in enumerate(turn.reads):
                if not unit.effects:
                    continue
                names = [n for e in unit.effects for n in e.receipt.constructions]
                if any(spec_id(name) in skip for name in names):
                    continue
                then = other.reads[index] if index < len(other.reads) else None
                if then is not None and reading_of(then) == reading_of(unit):
                    continue
                given = (
                    [n for e in then.effects for n in e.receipt.constructions]
                    if then
                    else []
                )
                out.append(tuple(dict.fromkeys(given)))
    return out
