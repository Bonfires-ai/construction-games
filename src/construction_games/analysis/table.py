"""The table: one row per person (or written work), one column per topic, state and category, and what the findings
(``analysis.findings``) query beside it.

Two words are kept apart. A **column** is ``(topic, state, category id)``; a **place** is ``(topic, state)``, the part
of a person's view a column belongs to. "The m who spoke here" is the people who filled a place.

Rows. A row is a person (an opaque id) or a work (``kind="work"``: a written source read like a person, unbuilt so
far). ``build_table`` takes each session with its row (``Session``), so a row gathers every session of its person, and
a categorise callable ``(fill, the session's topic) -> category id or None``, so the table never touches an engine: a
caller categorises ``cell_entries`` one category grammar at a time (``categories.categorise``) and hands the table a
lookup.

Which entries count. A key's live entries (``SessionState.entries``: placed, not withdrawn) are taken turn by turn.

* **Where an entry's words are.** Every entry has the character span of its words in its turn's text, found in the
  session's events (``Session.events``):
  - a construction reading: where its words sit in the sentence its receipt spans (case aside; of several
    occurrences, the first not already taken by another entry of that sentence), else the sentence's span;
  - an agent reading: the span its ``agent_fill`` event gives, else where its words sit in the turn;
  - a reply entry (confirmed words the current grammar no longer gives): where they sit in the turn they were read
    from (the first occurrence), else no span.

  A hand-built state with no events gives a construction reading its sentence's span and the others no span.
* **Rival readings.** Two entries of one key and one turn are rivals, readings of one statement, when their word
  spans overlap. An entry with no span is a rival only of an entry of exactly the same words (``words``). Rivals of
  rivals are rivals too.
  - So a confirmed agent reading and a grown form's reread of its sentence are one statement when their words overlap,
    even if each runs past the other at one end ("honestly it is neutral" against "it is neutral though miners
    capture it").
  - Two sentences of one answer never overlap, whoever read them.
  - One reading's words inside another's in the same sentence are one statement (an undercount of a person who meant
    two things).
* **Only entries that could count decide.** Rivals are decided among the entries that count. An entry that does not
  count (an unconfirmed agent reading, a provisional or a rejected one) takes no part: it never displaces a counted
  entry and never joins two groups. It stands, uncounted, only where no counted entry of its turn is its rival, and
  then it feeds ``pending`` and the category proposer.
* **Which rival stands.** Of each group of rivals one stands: the last confirmed, else the last (the latest).
* **Separate contributions.** Entries of one key whose spans do not overlap are separate, whether they come from one
  sentence, from two sentences of one answer, or from two turns. Each is a cell in its own category's column and keeps
  its edge.
* **Nothing hides an earlier entry.** A provisional entry never hides an earlier counted one. A correction withdraws
  the entry it corrects, so it is gone.

``standing(graph, events)`` gives these entries. It is the one definition of a session's contributions: the table
counts those that count, and the category proposer is offered all of them.

An entry *counts* when it is:

* not provisional (``Fill.provisional``: read through a form on trial);
* proposed or confirmed (a reopened entry, which the person answered with a bare "no", does not count);
* confirmed, when the agent read it (an agent-read fill counts only once the person confirmed it).

An unattached entry is never one. A counted entry *fills* its place and is categorised: with a category it makes a
cell; without one it makes no column and is counted in ``uncategorised``.

Cells, for a row and a column ``(t, s, c)``:

* ``confirmed``: a counted entry of the row on ``t``, of state ``s`` (not an objection), categorised ``c``, is
  confirmed;
* ``holds``: such an entry is there, and none of them is confirmed;
* ``objects``: ``s`` is ``objection`` and a counted objection of the row on ``t`` is categorised ``c``, whatever its
  status;
* no cell (``Table.cell`` gives None): the row spoke at the place ``(t, s)`` (a live entry there), but holds nothing
  in this column: it filled the place with other categories or none, or what it said there does not count yet
  (``pending``);
* ``asked_empty``: the row has no live entry at ``(t, s)``, and a question named a key of state ``s`` on ``t`` and got
  nothing (the fold's ``asked_empty`` mark);
* ``not_asked``: the row has no live entry at ``(t, s)`` and was never asked there (a row with no session on ``t``
  included).

When two entries of one row land in one column (two turns, two keys, or two sessions on one topic), one cell stands,
the more settled: confirmed over holds.

What else is kept. Every place-level count comes with the rows behind it:

* ``spoke``: the rows that filled each place;
* ``pending``: the rows with a live entry there of which none counts yet (an unconfirmed agent reading, a rejected
  reading, a provisional one). They spoke, so they are never silent;
* ``silent``: the rows asked there that have no live entry there;
* ``uncategorised``: per place and row, the counted entries with no category.

Beyond the counts:

* ``constructions``: the construction names on the receipts behind each held cell. An agent's or a reply's entry has
  none. A name can embed a slug of a person's words: it is private, like the table, and never put in a finding as it
  is (``findings`` gives opaque ids).
* ``shapes``: each position cell's depth and breadth, categorised children or not.
  - Depth is the longest filled chain under it: the position, a reason, the reason's example.
  - Breadth is the number of independent branches: the counted entries of its children (reasons, objections,
    conditions, links).
  - When two keys share a cell, the larger depth stands and their branches add up.
* ``targets``: each link cell's targets, kept only when they are one of the topics. Any other target is a person's
  words.

The group graph (``edges``). Each row's edges from a held cell of a key to the held cell of each counted entry of a
child key:

* meaning to position;
* position to reason, objection, condition and link;
* reason to example.

Every edge is kept: an edge one row alone has, the same edge of two rows, and the same edge twice in one row. Edges
follow the state tree, so the graph has no cycle, and a link's target topic is not an edge for this reason.
Disagreement is not in the graph: it is a relation over category nodes (``literature.oppositions``). An entry with no
category is no node, so there is no edge to it.

Order. ``rows`` are sorted by id, ``columns`` and every tuple of rows are sorted, and ``edges`` by (row, parent,
child). The same sessions in any order give an equal table. The table holds row ids, topic, state and category names
and construction names, and never a person's words in any other field.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from construction_games.analysis.words import words
from construction_games.interview.log import Event
from construction_games.interview.schema import PARENT, STATES, TOPICS
from construction_games.interview.state import Fill, Key, SessionState, squash

if TYPE_CHECKING:
    from construction_games.growth.replay import Replayed

__all__ = [
    "At",
    "Categorise",
    "Cell",
    "Column",
    "Edge",
    "Place",
    "RowKind",
    "Session",
    "Shape",
    "Table",
    "build_table",
    "cell_entries",
    "sessions_of",
    "standing",
]

Cell = Literal["holds", "confirmed", "objects", "asked_empty", "not_asked"]
RowKind = Literal["person", "work"]
#: (topic, state, category id)
Column = tuple[str, str, str]
#: (topic, state)
Place = tuple[str, str]
#: a cell's address: (row, column)
At = tuple[str, Column]
#: a span of characters in a turn's text: (start, end)
Span = tuple[int, int]
#: a fill's category id, given the fill and its session's topic, or None
Categorise = Callable[[Fill, str], "str | None"]

#: the cells that hold a category
HELD: frozenset[Cell] = frozenset({"holds", "confirmed", "objects"})
_RANK: dict[Cell, int] = {"holds": 0, "objects": 0, "confirmed": 1}
#: a position's children, in ``STATES`` order
_CHILDREN = tuple(state for state in STATES if PARENT.get(state) == "position")


@dataclass(frozen=True)
class Session:
    """One session's state graph, the row it belongs to, and the events it was folded from (where each entry's words
    are found: none for a hand-built state)."""

    row: str
    state: SessionState
    kind: RowKind = "person"
    events: tuple[Event, ...] = ()


@dataclass(frozen=True, order=True)
class Edge:
    """One row's edge in the group graph, from a parent key's cell to a child entry's cell."""

    row: str
    parent: Column
    child: Column


@dataclass(frozen=True)
class Shape:
    """A position cell's depth, breadth and filled children (in ``STATES`` order)."""

    depth: int
    breadth: int
    children: tuple[str, ...]


@dataclass(frozen=True)
class Table:
    """The table (see the module docstring). ``cells`` maps every (row, column) to its cell, except where the row
    spoke at the column's place without holding its category."""

    rows: list[str]
    columns: list[Column]
    cells: dict[At, Cell]
    kind: dict[str, RowKind]
    spoke: dict[Place, tuple[str, ...]]
    pending: dict[Place, tuple[str, ...]]
    silent: dict[Place, tuple[str, ...]]
    uncategorised: dict[Place, dict[str, int]]
    constructions: dict[At, tuple[str, ...]]
    edges: tuple[Edge, ...]
    shapes: dict[At, Shape]
    targets: dict[At, tuple[str, ...]]

    def people(self) -> list[str]:
        """The rows that are persons, sorted."""
        return [row for row in self.rows if self.kind[row] == "person"]

    def cell(self, row: str, column: Column) -> Cell | None:
        """The cell of ``row`` in ``column``, or None when the row spoke at its place without holding it."""
        return self.cells.get((row, column))

    def holders(self, column: Column) -> list[str]:
        """The persons whose cell in ``column`` holds its category (holds, confirmed or objects), sorted."""
        return [row for row in self.people() if self.cells.get((row, column)) in HELD]

    def spoke_here(self, place: Place) -> list[str]:
        """The persons who filled ``place``, sorted: the m of "n of the m who spoke here"."""
        return [row for row in self.spoke.get(place, ()) if self.kind[row] == "person"]


def _counts(fill: Fill) -> bool:
    """Whether an entry counts: not provisional, proposed or confirmed, and confirmed when the agent read it."""
    if fill.provisional or fill.status not in ("proposed", "confirmed"):
        return False
    return fill.source != "agent" or fill.status == "confirmed"


def _found(words_: str, text: str, offset: int, taken: set[Span]) -> Span | None:
    """Where ``words_`` sit in ``text`` (case aside), as a span offset by ``offset``: the first occurrence not in
    ``taken``, else the first; None when they do not occur."""
    for needle, hay in ((words_.lower(), text.lower()), (words_, text)):
        if not needle or len(hay) != len(text) or len(needle) != len(words_):
            continue  # lower-casing changed a length: compare as written
        spans: list[Span] = []
        at = hay.find(needle)
        while at >= 0:
            spans.append((offset + at, offset + at + len(needle)))
            at = hay.find(needle, at + 1)
        if spans:
            return next((s for s in spans if s not in taken), spans[0])
    return None


def _word_spans(
    graph: SessionState, events: Sequence[Event]
) -> dict[Fill, Span | None]:
    """The span of each placed entry's words in its turn's text (see the module docstring), or None."""
    ordered = sorted(events, key=lambda event: event.seq)
    turns = {e.seq: e.text or "" for e in ordered if e.kind == "said"}
    agent: dict[tuple[str, str, int, str], Span] = {}
    last: Event | None = None
    for event in ordered:
        if event.kind == "said":
            last = event
        elif (
            event.kind == "agent_fill"
            and last is not None
            and event.span
            and event.state
        ):
            start, end = event.span
            about = (
                graph.topic if event.state == "meaning" else squash(event.about or "")
            )
            agent[
                (event.state, about, last.seq, squash((last.text or "")[start:end]))
            ] = (start, end)
    taken: dict[tuple[int, Span], set[Span]] = {}
    out: dict[Fill, Span | None] = {}
    for key, entries in graph.fills.items():
        for fill in entries:
            text = turns.get(fill.turn)
            if fill.receipt is not None:
                sentence = fill.receipt.span
                held = taken.setdefault((fill.turn, sentence), set())
                inside = text[sentence[0] : sentence[1]] if text is not None else None
                found = (
                    None
                    if inside is None
                    else _found(fill.text, inside, sentence[0], held)
                )
                span = found or sentence
                out[fill] = span
                held.add(span)
            elif fill.source == "agent":
                exact = agent.get((key[0], key[1], fill.turn, squash(fill.text)))
                out[fill] = exact or (
                    None if text is None else _found(fill.text, text, 0, set())
                )
            else:
                out[fill] = None if text is None else _found(fill.text, text, 0, set())
    return out


def _rivals(a: Fill, b: Fill, spans: Mapping[Fill, Span | None]) -> bool:
    """Whether two entries of one key and turn read one statement: their word spans overlap. An entry with no span is
    the rival of an entry of the same words only (``words``)."""
    sa, sb = spans.get(a), spans.get(b)
    if sa is None or sb is None:
        return bool(words(a.text)) and words(a.text) == words(b.text)
    return sa[0] < sb[1] and sb[0] < sa[1]


def _groups(fills: list[Fill], spans: Mapping[Fill, Span | None]) -> list[list[Fill]]:
    """``fills`` (one key's, one turn's) in groups of rivals (rivals of rivals included), each in order of arrival."""
    groups: list[list[Fill]] = []
    for fill in fills:
        joined = [g for g in groups if any(_rivals(fill, other, spans) for other in g)]
        merged = [e for g in joined for e in g] + [fill]
        groups = [g for g in groups if g not in joined]
        groups.append(sorted(merged, key=fills.index))
    return groups


def _stands(entries: list[Fill], spans: Mapping[Fill, Span | None]) -> list[Fill]:
    """Of a key's live entries, the ones that stand, by turn, in order of arrival. Rivals are decided among the
    entries that count: of each group, the last confirmed, else the last. An entry that does not count takes no part:
    it stands, uncounted, only where no counted entry of its turn is its rival (its own rivals grouped likewise)."""
    by_turn: dict[int, list[Fill]] = {}
    for fill in entries:
        by_turn.setdefault(fill.turn, []).append(fill)
    out: list[Fill] = []
    for _, fills in sorted(by_turn.items()):
        counted = [fill for fill in fills if _counts(fill)]
        others = [fill for fill in fills if not _counts(fill)]
        stand: list[Fill] = []
        for group in _groups(counted, spans):
            confirmed = [fill for fill in group if fill.status == "confirmed"]
            stand.append((confirmed or group)[-1])
        for group in _groups(others, spans):
            if not any(_rivals(a, b, spans) for a in group for b in counted):
                stand.append(group[-1])
        out.extend(sorted(stand, key=fills.index))
    return out


def standing(
    graph: SessionState, events: Sequence[Event] = ()
) -> dict[Key, list[Fill]]:
    """The entries that stand under each placed key of ``graph`` (keys with no live entry left out), in key order,
    their words found in ``events`` (the session's, as folded): the one definition of a session's contributions,
    shared by the table (which counts those that ``count``) and the category proposer (``categories``, which is offered
    every one of them, as Task 11 offers every fill not withdrawn)."""
    spans = _word_spans(graph, events)
    out: dict[Key, list[Fill]] = {}
    for key in graph.fills:
        found = graph.entries(*key)
        if found:
            out[key] = _stands(found, spans)
    return out


def _read(
    graph: SessionState, events: Sequence[Event]
) -> tuple[dict[Key, list[Fill]], set[str]]:
    """The counted entries that stand under each placed key of ``graph`` (keys with none left out), in key order, and
    the states that have a live entry."""
    counted: dict[Key, list[Fill]] = {}
    live: set[str] = set()
    for key, stands in standing(graph, events).items():
        live.add(key[0])
        kept = [fill for fill in stands if _counts(fill)]
        if kept:
            counted[key] = kept
    return counted, live


def _parent(topic: str, key: Key) -> Key | None:
    parent = PARENT.get(key[0])
    if parent is None:
        return None
    return (parent, topic) if parent == "meaning" else (parent, key[1])


def _value(fill: Fill) -> Cell:
    if fill.state == "objection":
        return "objects"
    return "confirmed" if fill.status == "confirmed" else "holds"


def _shape(about: str, counted: Mapping[Key, list[Fill]]) -> Shape:
    children = tuple(state for state in _CHILDREN if (state, about) in counted)
    if "reason" in children and ("example", about) in counted:
        depth = 3
    else:
        depth = 2 if children else 1
    breadth = sum(len(counted[(state, about)]) for state in children)
    return Shape(depth, breadth, children)


def _merged(parts: Iterable[Shape]) -> Shape:
    """One cell's shape from the shapes of the keys it holds: the largest depth, the branches added up."""
    shapes = list(parts)
    children = tuple(
        s for s in _CHILDREN if any(s in shape.children for shape in shapes)
    )
    return Shape(
        max(shape.depth for shape in shapes),
        sum(shape.breadth for shape in shapes),
        children,
    )


def _target(fill: Fill) -> tuple[str, ...]:
    """A link's target when it is one of the topics; else nothing (it is a person's words)."""
    name = squash(fill.to or "")
    return (name,) if name in TOPICS else ()


def cell_entries(sessions: Mapping[str, Session]) -> dict[Place, list[Fill]]:
    """The entries ``build_table`` categorises: the counted entries that stand under each key of every session (one per
    group of rival readings of a turn), by place (in sorted order), each place's in the order of ``sessions``, their
    keys and turns."""
    out: dict[Place, list[Fill]] = {}
    for session in sessions.values():
        topic = session.state.topic
        if not topic:
            continue
        counted, _ = _read(session.state, session.events)
        for fills in counted.values():
            for fill in fills:
                out.setdefault((topic, fill.state), []).append(fill)
    return {place: out[place] for place in sorted(out)}


def sessions_of(replays: Mapping[str, Replayed]) -> dict[str, Session]:
    """Each replayed session as its person's (the person its events name), by session id; a session with no events
    is left out."""
    return {
        sid: Session(found.events[0].person, found.state, events=found.events)
        for sid, found in replays.items()
        if found.events
    }


@dataclass
class _Building:
    held: dict[At, Cell] = field(default_factory=dict)
    names: dict[At, set[str]] = field(default_factory=dict)
    spoke: dict[Place, set[str]] = field(default_factory=dict)
    live: dict[Place, set[str]] = field(default_factory=dict)
    asked: dict[Place, set[str]] = field(default_factory=dict)
    uncategorised: dict[Place, Counter[str]] = field(default_factory=dict)
    edges: list[Edge] = field(default_factory=list)
    shapes: dict[At, dict[tuple[str, Key], Shape]] = field(default_factory=dict)
    targets: dict[At, set[str]] = field(default_factory=dict)


def _add(b: _Building, sid: str, session: Session, categorise: Categorise) -> None:
    """Add one session's cells, counts, edges, shapes and targets to ``b``."""
    graph, row = session.state, session.row
    topic = graph.topic
    if not topic:
        return
    counted, live = _read(graph, session.events)
    category = {
        fill: categorise(fill, topic) for fills in counted.values() for fill in fills
    }
    for state in live:
        b.live.setdefault((topic, state), set()).add(row)
    for key, fills in counted.items():
        place = (topic, key[0])
        b.spoke.setdefault(place, set()).add(row)
        parent = _parent(topic, key)
        above = (
            [category[f] for f in counted.get(parent, [])] if parent is not None else []
        )
        for fill in fills:
            found = category[fill]
            if found is None:
                b.uncategorised.setdefault(place, Counter())[row] += 1
                continue
            at = (row, (topic, key[0], found))
            value = _value(fill)
            if at not in b.held or _RANK[value] > _RANK[b.held[at]]:
                b.held[at] = value
            b.names.setdefault(at, set()).update(
                fill.receipt.constructions if fill.receipt else ()
            )
            if parent is not None:
                for cat in dict.fromkeys(c for c in above if c is not None):
                    b.edges.append(Edge(row, (topic, parent[0], cat), at[1]))
            if key[0] == "position":
                b.shapes.setdefault(at, {})[(sid, key)] = _shape(key[1], counted)
            if key[0] == "link":
                b.targets.setdefault(at, set()).update(_target(fill))
    for state, _ in graph.asked_empty:
        b.asked.setdefault((topic, state), set()).add(row)


def _rows(found: Mapping[Place, set[str]]) -> dict[Place, tuple[str, ...]]:
    return {place: tuple(sorted(rows)) for place, rows in sorted(found.items()) if rows}


def build_table(sessions: Mapping[str, Session], categorise: Categorise) -> Table:
    """The table of ``sessions`` (by session id), each counted entry categorised by ``categorise`` (see the module
    docstring). ``ValueError`` when one row is given two kinds."""
    kind: dict[str, RowKind] = {}
    for session in sessions.values():
        if kind.setdefault(session.row, session.kind) != session.kind:
            raise ValueError("a row is given two kinds")
    b = _Building()
    for sid, session in sessions.items():
        _add(b, sid, session, categorise)
    rows = sorted(kind)
    columns = sorted({column for _, column in b.held})
    nothing: set[str] = set()
    pending = {p: live - b.spoke.get(p, nothing) for p, live in b.live.items()}
    silent = {p: asked - b.live.get(p, nothing) for p, asked in b.asked.items()}
    cells: dict[At, Cell] = {}
    for row in rows:
        for column in columns:
            place = (column[0], column[1])
            if (row, column) in b.held:
                cells[(row, column)] = b.held[(row, column)]
            elif row in b.live.get(place, nothing):
                continue
            elif row in silent.get(place, nothing):
                cells[(row, column)] = "asked_empty"
            else:
                cells[(row, column)] = "not_asked"
    return Table(
        rows=rows,
        columns=columns,
        cells=cells,
        kind={row: kind[row] for row in rows},
        spoke=_rows(b.spoke),
        pending=_rows(pending),
        silent=_rows(silent),
        uncategorised={
            place: dict(sorted(tally.items()))
            for place, tally in sorted(b.uncategorised.items())
        },
        constructions={at: tuple(sorted(b.names[at])) for at in sorted(b.held)},
        edges=tuple(sorted(b.edges)),
        shapes={at: _merged(b.shapes[at].values()) for at in sorted(b.shapes)},
        targets={at: tuple(sorted(b.targets[at])) for at in sorted(b.targets)},
    )
