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
* ``changed_readings(before, after, skip)``: the units one replay read (a construction's reading or a reply) that
  another replay reads otherwise, unit by unit (session, turn, place among the turn's reads; the reader's split does
  not depend on the grammar), with the construction names the other replay gives each.
* ``changed_entries(before, after, skip)``: the entries a construction read in one replay that another replay does
  not hold alike (identity, status, receipt names, provisional flag), which the fold's merge rule (the first of two
  equal construction readings keeps its receipt) and repeat rule (a later turn's equal words are dropped) can change
  though no unit read before changed, with the construction names of the entry that took its place.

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
    Effect,
    Fill,
    Read,
    ReadFn,
    SessionState,
    fold,
    identity,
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


def _effect(e: Effect) -> tuple[str, str, str, str | None, tuple[str, ...]]:
    return (e.tool, e.about, e.text, e.to, e.receipt.constructions)


def _skipped(e: Effect, skip: AbstractSet[str]) -> bool:
    return any(spec_id(name) in skip for name in e.receipt.constructions)


def _names(found: Read | None) -> tuple[str, ...]:
    """The construction names on ``found``'s receipts, each once (none for no unit, an unread one or a reply)."""
    if found is None:
        return ()
    return tuple(
        dict.fromkeys(n for e in found.effects for n in e.receipt.constructions)
    )


def changed_readings(
    before: Mapping[str, Replayed],
    after: Mapping[str, Replayed],
    skip: AbstractSet[str],
) -> list[tuple[str, ...]]:
    """For each unit ``before`` read (a construction's reading, or a reply; a unit is a sentence of a turn or the rest
    of one after a reply token, found by session, turn ``seq`` and place among the turn's reads) that ``after`` reads
    otherwise (another reply, other effects, other construction names on their receipts, or unread), the construction
    names ``after``'s receipts give it, each once (none when it is unread or a reply), in log order. An effect
    ``before`` read through a construction whose spec id is in ``skip`` is exempt, that effect alone: the unit's other
    effects must still be among ``after``'s. A session or turn ``after`` does not hold is not compared."""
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
                if unit.unread:
                    continue  # nothing read it: a new form may
                then = other.reads[index] if index < len(other.reads) else None
                kept = [e for e in unit.effects if not _skipped(e, skip)]
                if len(kept) < len(unit.effects):
                    given = {_effect(e) for e in (then.effects if then else ())}
                    if all(_effect(e) in given for e in kept):
                        continue
                elif then is not None and (
                    then.reply,
                    then.unread,
                    reading_of(then),
                ) == (
                    unit.reply,
                    unit.unread,
                    reading_of(unit),
                ):
                    continue
                out.append(_names(then))
    return out


def changed_entries(
    before: Mapping[str, Replayed],
    after: Mapping[str, Replayed],
    skip: AbstractSet[str],
) -> list[tuple[str, ...]]:
    """For each entry a construction read in ``before`` (a receipt on it) that ``after`` does not hold alike, the
    construction names of what took its place, in log order. Alike: an entry of the same identity (``state.identity``)
    with the same status, the same construction names on its receipt and the same provisional flag, except that the flag
    may fall with the names unchanged (only a promotion, trial to live, does that). What took its place: the entry of
    that identity, when it has a receipt; else the earlier turn's entry with its key and words, which made it a repeat;
    else ``after``'s reading of its sentence (by the receipt's span, in its turn); else nothing. An entry whose receipt
    names a construction whose spec id is in ``skip`` is exempt. A session ``after`` does not hold is not compared."""
    out: list[tuple[str, ...]] = []
    for sid, was in before.items():
        now = after.get(sid)
        if now is None:
            continue
        entries = now.entries()
        held = {identity(fill): fill for fill in entries}
        turns = {turn.said.seq: turn for turn in now.turns}
        for fill in was.entries():
            receipt = fill.receipt
            if receipt is None or any(
                spec_id(n) in skip for n in receipt.constructions
            ):
                continue
            other = held.get(identity(fill))
            if other is not None and other.receipt is not None:
                same = (other.status, other.receipt.constructions) == (
                    fill.status,
                    receipt.constructions,
                )
                if same and (other.provisional == fill.provisional or fill.provisional):
                    continue
                out.append(tuple(dict.fromkeys(other.receipt.constructions)))
                continue
            key, words = identity(fill)[:2], identity(fill)[3:]
            displacing = next(
                (
                    e
                    for e in entries
                    if e.receipt is not None
                    and e.turn < fill.turn
                    and (identity(e)[:2], identity(e)[3:]) == (key, words)
                ),
                None,
            )
            if displacing is not None and displacing.receipt is not None:
                out.append(tuple(dict.fromkeys(displacing.receipt.constructions)))
                continue
            turn = turns.get(fill.turn)
            read = next(
                (
                    r
                    for r in (turn.reads if turn else ())
                    if any(e.receipt.span == receipt.span for e in r.effects)
                ),
                None,
            )
            out.append(_names(read))
    return out
