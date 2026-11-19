"""Which readings of a turn are one statement: where each entry's words are, which entries are rivals, and which
rival stands. ``table`` counts the statements that count; the category proposer (``categories``) is offered every one.

Three things hold, and the rules below are there for them:

1. One confirmed statement is one cell. It never puts a person in two categories of a place, so never on both sides
   of a divide.
2. An entry that does not count never removes, moves or merges a counted statement. It does not count when it is the
   agent's and unconfirmed, on trial (provisional), reopened or withdrawn.
3. Where the data cannot say which of two things happened, the two are taken as one statement: an undercount, never
   a double count.

**Where an entry's words are** (``spans``). Each placed entry has one or more spans of characters in its turn's text.
They depend on that entry and on the session's events alone: never on another entry, and so never on the order in
which entries arrived.

* A construction reading: every place its words occur (case aside) in the sentence its receipt spans. A receipt does
  not say which occurrence was read, so the reading has them all. When the words do not occur there as written (a
  form's literal text), or the turn's text is not known, it has the sentence's span.
* An agent reading: the span its ``agent_fill`` event gives. Of two such events with one identity it is the first,
  the one whose entry the fold keeps. A construction reading the agent also made has that span as well.
* A reply entry (confirmed or refused words the current grammar no longer gives): every place its words occur in
  the turn they were read from. A reflection names a turn, not a place in it.
* An agent or reply entry whose words cannot be found in its turn, or whose turn's text is not known (a state built
  by hand, with no events), has the whole turn.

**Rivals.** Two live entries of one state and one turn are rivals, readings of one statement, when any span of the
one overlaps any span of the other. Their keys may differ: "the base layer" and "base layer" are two keys, and one
sentence read under both is still one statement. Rivals of rivals are rivals. Entries of two turns, of two states or of
two sessions never are.

**Which entries decide.** Rivals are grouped among the entries that count (``counts``), and no other entry takes
part. Each group is one statement:

* the entry that stands for it is its last confirmed one, else its last. Within a key "last" is the order of arrival.
  Between keys the fold keeps no order, so it is: construction readings, then agent readings, then reply entries;
  then by key.
* its ``keys`` are the keys of all its entries, so the children of each of those keys are its children.

An entry that does not count is judged alone against the counted ones: it stands, uncounted, only when no counted
entry of its state and turn is its rival. The uncounted entries left are grouped in the same way and the last of each
group stands. They feed ``pending`` and the proposer, and nothing else.

**What this undercounts**, knowingly (rule 3). In each case two things a person may have meant are one statement:

* a reading whose words lie inside another reading of its sentence;
* a reading whose words also occur elsewhere in its sentence, inside another reading ("nobody owns it" read once,
  beside "if nobody owns it nobody fixes it");
* a reading whose words are not found in its sentence, with every reading of that state in the sentence;
* a reply entry whose words occur in two sentences of its turn, with the readings of both;
* an agent's confirmed span that crosses a sentence boundary, with the readings of both sentences;
* the same or overlapping words read under two keys of one state in one turn (also two links of the same words to
  two targets: the standing one's target is kept);
* three readings where the first and the last overlap only the middle one;
* in a state built by hand with no events, an agent or reply entry with every reading of its state and turn.
"""

from __future__ import annotations

import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from construction_games.interview.log import Event
from construction_games.interview.state import Fill, Key, SessionState, squash

__all__ = ["Span", "Statement", "counts", "spans", "standing", "statements"]

#: a span of characters in a turn's text: (start, end)
Span = tuple[int, int]
#: the span of an entry whose words cannot be placed in its turn: the whole turn
_TURN: Span = (0, sys.maxsize)
#: the order of arrival of a turn's entries by source: a turn's readings, then the agent's, then the replies'
_SOURCES = ("construction", "agent", "reply")


@dataclass(frozen=True)
class Statement:
    """One statement of a session: the entry that stands for a group of rival readings, the keys of the group's
    entries (sorted), and whether it counts."""

    fill: Fill
    keys: tuple[Key, ...]
    counts: bool


def counts(fill: Fill) -> bool:
    """Whether an entry counts: not provisional, proposed or confirmed, and confirmed when the agent read it."""
    if fill.provisional or fill.status not in ("proposed", "confirmed"):
        return False
    return fill.source != "agent" or fill.status == "confirmed"


def _occurrences(words: str, text: str, offset: int) -> tuple[Span, ...]:
    """Every place ``words`` occur in ``text`` (case aside), as spans offset by ``offset``."""
    for needle, hay in ((words.lower(), text.lower()), (words, text)):
        if not needle or len(hay) != len(text) or len(needle) != len(words):
            continue  # lower-casing changed a length: compare as written
        found: list[Span] = []
        at = hay.find(needle)
        while at >= 0:
            found.append((offset + at, offset + at + len(needle)))
            at = hay.find(needle, at + 1)
        if found:
            return tuple(found)
    return ()


def _agent_spans(
    topic: str, ordered: Sequence[Event]
) -> dict[tuple[str, str, int, str], Span]:
    """The span of each sound ``agent_fill`` event, by the identity of the entry the fold makes of it (state, about
    key, turn, squashed words): the first event's when two have one identity."""
    found: dict[tuple[str, str, int, str], Span] = {}
    last: Event | None = None
    for event in ordered:
        if event.kind == "said":
            last = event
        elif event.kind == "agent_fill" and last and event.span and event.state:
            start, end = event.span
            text = last.text or ""
            words = squash(text[start:end])
            if not (0 <= start < end <= len(text) and words):
                continue  # the fold skips it
            about = topic if event.state == "meaning" else squash(event.about or "")
            _ = found.setdefault((event.state, about, last.seq, words), (start, end))
    return found


def spans(graph: SessionState, events: Sequence[Event]) -> dict[Fill, tuple[Span, ...]]:
    """The spans of each placed entry's words in its turn's text (see the module docstring): at least one each."""
    ordered = sorted(events, key=lambda event: event.seq)
    turns = {e.seq: e.text or "" for e in ordered if e.kind == "said"}
    agent = _agent_spans(graph.topic, ordered)
    out: dict[Fill, tuple[Span, ...]] = {}
    for key, entries in graph.fills.items():
        for fill in entries:
            text = turns.get(fill.turn)
            read = agent.get((key[0], key[1], fill.turn, squash(fill.text)))
            if fill.receipt is not None:
                start, end = fill.receipt.span
                found = (
                    _occurrences(fill.text, text[start:end], start)
                    if text is not None
                    else ()
                ) or ((start, end),)
                out[fill] = (*found, read) if fill.also_agent and read else found
            elif fill.source == "agent" and read is not None:
                out[fill] = (read,)
            else:
                found = _occurrences(fill.text, text, 0) if text is not None else ()
                out[fill] = found or (_TURN,)
    return out


def _rivals(a: Fill, b: Fill, where: Mapping[Fill, tuple[Span, ...]]) -> bool:
    """Whether two entries of one state and turn read one statement: a span of the one overlaps a span of the other."""
    return any(x[0] < y[1] and y[0] < x[1] for x in where[a] for y in where[b])


def _groups(
    fills: Sequence[Fill], where: Mapping[Fill, tuple[Span, ...]]
) -> list[list[Fill]]:
    """``fills`` in groups of rivals, rivals of rivals included: the same groups in whatever order they are given."""
    groups: list[list[Fill]] = []
    for fill in fills:
        joined = [g for g in groups if any(_rivals(fill, other, where) for other in g)]
        groups = [g for g in groups if g not in joined]
        groups.append([e for g in joined for e in g] + [fill])
    return groups


def statements(graph: SessionState, events: Sequence[Event]) -> list[Statement]:
    """The statements of one session (see the module docstring), ``events`` being the events it was folded from: by the
    key of the entry that stands (in the order of ``graph.fills``), then its turn, then its arrival under that key."""
    where = spans(graph, events)
    key_of: dict[Fill, Key] = {}
    arrived: dict[Fill, tuple[int, Key, int]] = {}
    listed: dict[Fill, tuple[int, int, int]] = {}
    by_turn: dict[tuple[str, int], list[Fill]] = {}
    for rank, (key, placed) in enumerate(graph.fills.items()):
        for index, fill in enumerate(placed):
            if fill.status == "withdrawn":
                continue
            key_of[fill] = key
            arrived[fill] = (_SOURCES.index(fill.source), key, index)
            listed[fill] = (rank, fill.turn, index)
            by_turn.setdefault((key[0], fill.turn), []).append(fill)

    def stated(group: list[Fill], counted: bool) -> Statement:
        group = sorted(group, key=arrived.__getitem__)
        confirmed = [fill for fill in group if fill.status == "confirmed"]
        stands = (confirmed if counted and confirmed else group)[-1]
        return Statement(stands, tuple(sorted({key_of[f] for f in group})), counted)

    out: list[Statement] = []
    for fills in by_turn.values():
        counted = [fill for fill in fills if counts(fill)]
        free = [
            fill
            for fill in fills
            if not counts(fill)
            and not any(_rivals(fill, other, where) for other in counted)
        ]
        out.extend(stated(group, True) for group in _groups(counted, where))
        out.extend(stated(group, False) for group in _groups(free, where))
    return sorted(out, key=lambda statement: listed[statement.fill])


def standing(graph: SessionState, events: Sequence[Event]) -> dict[Key, list[Fill]]:
    """The entry that stands for each statement of ``graph``, counted or not, under its own key (keys where nothing
    stands left out), in key order: what the category proposer is offered."""
    out: dict[Key, list[Fill]] = {}
    for statement in statements(graph, events):
        fill = statement.fill
        key = (
            fill.state,
            graph.topic if fill.state == "meaning" else squash(fill.about),
        )
        out.setdefault(key, []).append(fill)
    return out
