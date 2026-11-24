"""Which readings of a turn are one statement: where each entry's words are, which entries are rivals, and which
rival stands. ``table`` counts the statements that count; the category proposer (``categories``) is offered every one.

Three things hold, and the rules below are there for them:

1. One statement is one cell. It never puts a person in two categories of a place, so never on both sides of a
   divide. (One shape is left open: see the end of "Where an entry's words are".)
2. A reading stands on its words (``counts``): an entry counts while it is live, proposed or confirmed, whoever read
   it (a form, a form on trial, the agent). An entry the person rejected (reopened) or corrected (withdrawn) does not
   count, and never removes, moves or merges a counted statement.
3. Where the data cannot say which of two things happened, the two are taken as one statement: an undercount, never
   a double count.

**Where an entry's words are** (``spans``). Each placed entry has one or more spans of characters in its turn's text.
They depend on that entry and on the session's events alone: never on another entry, and so never on the order in
which entries arrived. Words are found as whole words ("fair" is not in "Unfair"), case and spacing aside, as the fold
compares them.

* **Words said more than once in the turn: every place they occur in the turn**, whatever kind of entry it is. An
  entry is one identity (key, turn, words), and the fold makes one entry of the same words read at two places: two
  sentences read by one form, the agent reading them twice, or a reply landing on the entry at one of them. Nothing
  says which place the person confirmed, so the entry is at all of them.
* A construction reading, besides: where its words occur in the sentence its receipt spans. When they do not occur
  there (a form's literal text), or the turn's text is not known, the sentence's span.
* An agent reading, besides: the span of each ``agent_fill`` event that gave it. A construction reading the agent
  also made has those spans as well.
* A reply entry (confirmed or refused words the current grammar no longer gives): every place its words occur in
  the turn they were read from. A line of a member check names a turn, not a place in it.
* An agent or reply entry whose words cannot be found in its turn, or whose turn's text is not known (a state built
  by hand, with no events), has the whole turn.

The shape left open under rule 1: a form's literal text that occurs nowhere in the turn, read from two sentences of
it. The fold keeps one entry with the first sentence's receipt, so it has the first sentence's span alone, and a
reading of the second sentence is a separate statement.

**Rivals.** Two live entries of one state and one turn are rivals, readings of one statement, when any span of the
one overlaps any span of the other. Their keys may differ: "the base layer" and "base layer" are two keys, and one
sentence read under both is still one statement. Rivals of rivals are rivals. Entries of two turns, of two states or of
two sessions never are.

**Which entries decide.** Rivals are grouped among the entries that count (``counts``), and no other entry takes
part. Each group is one statement:

* the entry that stands for it is its last confirmed one, else its last. Within a key "last" is the order of arrival.
  Between keys the fold keeps no order, so it is: construction readings, then agent readings, then reply entries;
  then by key.
* its ``keys`` are the keys of all its entries, so the children of each of those keys are its children;
* its ``fills`` are all its entries, in that order. A person's view lists the entry that stands (``recap.lines``),
  and a "not quite" on it rejects every one of them (``recap.member_check``).

An entry that does not count (a rejected one: reopened) is judged alone against the counted ones: it stands,
uncounted, only when no counted entry of its state and turn is its rival. The uncounted entries left are grouped in
the same way and the last of each group stands. They are offered to the category proposer, and feed nothing else.

**What this undercounts**, knowingly (rule 3). In each case two things a person may have meant are one statement:

* a reading whose words lie inside another reading of its sentence;
* a reading whose words also occur elsewhere in its sentence, inside another reading ("nobody owns it" read once,
  beside "if nobody owns it nobody fixes it");
* a reading whose words are not found in its sentence, with every reading of that state in the sentence;
* any entry whose words occur in two sentences of its turn, with the readings of both that overlap them ("It is
  cheap. It is cheap to fork.": the first sentence's reading is one statement with the second's);
* an agent's span that crosses a sentence boundary, with the readings of both sentences (confirmed or not: the
  agent's reading counts as it is read);
* a form on trial's reading with a seed or live form's reading of overlapping words (which of them stands is decided
  as above, so the trial form's words can be the ones categorised);
* the same or overlapping words read under two keys of one state in one turn (also two links of the same words to
  two targets: the standing one's target is kept);
* three readings where the first and the last overlap only the middle one;
* in a state built by hand with no events, an agent or reply entry with every reading of its state and turn.
"""

from __future__ import annotations

import re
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
#: where an entry's words are found, they stand as whole words: no letter or digit right before them, none right after
#: (the after-boundary sits inside the lookahead, after the words, ``_occurrences``)
_BEFORE = r"(?<![^\W_])"
_AFTER = r"(?![^\W_])"


@dataclass(frozen=True)
class Statement:
    """One statement of a session: the entry that stands for a group of rival readings, the keys of the group's
    entries (sorted), whether it counts, and every entry of the group (``fills``, in order of arrival as "Which
    entries decide" orders them; ``fill`` is one of them)."""

    fill: Fill
    keys: tuple[Key, ...]
    counts: bool
    fills: tuple[Fill, ...]


def counts(fill: Fill) -> bool:
    """Whether an entry counts: it is live, proposed or confirmed, whoever read it (a form, a form on trial, the
    agent). A rejected (reopened) or corrected (withdrawn) entry does not."""
    return fill.status in ("proposed", "confirmed")


def _occurrences(words: str, text: str) -> tuple[Span, ...]:
    """Every place ``words`` occur in ``text`` as whole words (``_BEFORE``, ``_AFTER``: "fair" is not in "Unfair"),
    case and spacing aside (as the fold compares words: ``squash``), overlapping places included."""
    parts = words.split()
    if not parts:
        return ()
    run = r"\s+".join(re.escape(part) for part in parts)
    pattern = f"{_BEFORE}(?=({run}){_AFTER})"
    return tuple(m.span(1) for m in re.finditer(pattern, text, re.IGNORECASE))


def _agent_spans(
    topic: str, ordered: Sequence[Event]
) -> dict[tuple[str, str, int, str], tuple[Span, ...]]:
    """The spans of the sound ``agent_fill`` events, by the identity of the entry the fold makes of them (state,
    about key, turn, squashed words): one entry, and every place the agent read it. A fill reads the turn before it,
    or the one its ``turn`` names (an analysis's note of a correction), as the fold reads it."""
    found: dict[tuple[str, str, int, str], tuple[Span, ...]] = {}
    last: Event | None = None
    said: dict[int, Event] = {}
    for event in ordered:
        if event.kind == "said":
            last = said[event.seq] = event
            continue
        read = last if event.turn is None else said.get(event.turn)
        if event.kind == "agent_fill" and read and event.span and event.state:
            start, end = event.span
            text = read.text or ""
            words = squash(text[start:end])
            if not (0 <= start < end <= len(text) and words):
                continue  # the fold skips it
            about = topic if event.state == "meaning" else squash(event.about or "")
            same = (event.state, about, read.seq, words)
            found[same] = (*found.get(same, ()), (start, end))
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
            found = _occurrences(fill.text, text) if text is not None else ()
            read = agent.get((key[0], key[1], fill.turn, squash(fill.text)), ())
            if fill.receipt is not None:
                start, end = fill.receipt.span
                inside = tuple(s for s in found if start <= s[0] and s[1] <= end)
                base = inside or ((start, end),)
                if fill.also_agent:
                    base += read
            elif fill.source == "agent" and read:
                base = read
            else:
                base = found or (_TURN,)
            # words said more than once in the turn: the entry is at every place they occur
            out[fill] = tuple(sorted({*base, *(found if len(found) > 1 else ())}))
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
        keys = tuple(sorted({key_of[f] for f in group}))
        return Statement(stands, keys, counted, tuple(group))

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
