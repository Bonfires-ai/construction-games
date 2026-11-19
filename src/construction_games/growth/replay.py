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

Nothing here writes but ``recompute_standing``, into the ledger it is given, and nothing logs.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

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
