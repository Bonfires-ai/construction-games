"""The table: one row per person (or written work), one column per topic, state and category, and what the findings
(``analysis.findings``) query beside it.

Two words are kept apart. A **column** is ``(topic, state, category id)``; a **place** is ``(topic, state)``, the part
of a person's view a column belongs to. "The m here" is the people who filled a place: those with a counted entry
there.

Rows. A row is a person (an opaque id) or a work (``kind="work"``: a written source read like a person, unbuilt so
far). ``build_table`` takes each session with its row (``Session``), so a row gathers every session of its person, and
a categorise callable ``(fill, the session's topic) -> category id or None``, so the table never touches an engine: a
caller categorises ``cell_entries`` one category grammar at a time (``categories.categorise``) and hands the table a
lookup.

Which entries count. A session's live entries (placed, not withdrawn) are taken as statements
(``statements.statements``, which says where an entry's words are, which entries are rival readings of one statement,
which rival stands, and what that undercounts). In short:

* **One statement, one cell.** Two entries of one place and one turn whose words overlap in the turn's text are one
  statement, whatever their keys. Of its entries the last confirmed stands, else the last. Where an entry's words
  could be in more than one place of its turn, it is taken to be in all of them, so the table undercounts cells. The
  one shape known to give two cells for one confirmed statement is named in ``statements`` (a form's literal text,
  not in the turn, read from two sentences).
* **A statement keeps every key its entries were read under.** Its parents are the statements of those keys' parent
  keys, and its children the statements of their child keys.
* **Only entries that count decide.** An entry that does not count (one the person rejected or corrected: reopened
  or withdrawn) never removes, moves or merges a counted statement.
* **Separate contributions.** Entries whose words do not overlap are separate statements, whether they come from one
  sentence, from two sentences of one answer, or from two turns. Each is a cell in its own category's column and keeps
  its edge.

The table needs each session's events (``Session.events``) to find the words: ``sessions_of`` keeps them. A state
built by hand passes ``events=()`` and is undercounted: with no turn text, an agent or reply entry is one statement
with every reading of its place and turn.

``statements.standing(graph, events)`` gives the entry that stands for each statement. It is the one definition of a
session's contributions: the table counts those that count, and the category proposer is offered all of them.

An entry *counts* (``statements.counts``) when it is live, proposed or confirmed, whoever read it: a seed or live
form, a form on trial, or the agent. A reading stands on the person's words from the moment it is read; ``confirmed``
only says the person left it as it is at their member check. A reopened entry (the person said it is not quite their
view) and a withdrawn one (the person corrected it) do not count.

An unattached entry is never one. A counted statement *fills* its place and its standing entry is categorised: with
a category it makes a cell; without one it makes no column and is counted in ``uncategorised``.

Cells, for a row and a column ``(t, s, c)``:

* ``confirmed``: a counted entry of the row on ``t``, of state ``s`` (not an objection), categorised ``c``, is
  confirmed;
* ``holds``: such an entry is there, and none of them is confirmed;
* ``objects``: ``s`` is ``objection`` and a counted objection of the row on ``t`` is categorised ``c``, whatever its
  status;
* no cell (``Table.cell`` gives None): the row filled the place ``(t, s)`` (a counted entry there), but holds nothing
  in this column: it filled the place with other categories or none;
* ``asked_empty``: the row has no counted entry at ``(t, s)``, and a question named a key of state ``s`` on ``t`` and
  got nothing (the fold's ``asked_empty`` mark);
* ``no_view``: the row has no counted entry at ``(t, s)`` and no question there went unanswered. It says nothing
  about whether the row was asked: a row with no session on ``t`` has it, and so does a row that was asked, answered,
  and then rejected the one reading made there, or whose only reading there is unattached.

When two entries of one row land in one column (two turns, two keys, or two sessions on one topic), one cell stands,
the more settled: confirmed over holds.

What else is kept. Every place-level count comes with the rows behind it:

* ``spoke``: the rows that filled each place;
* ``silent``: the rows asked there that filled nothing there (no counted entry: a row whose reading there was
  rejected, or is unattached, and who was asked there, is among them);
* ``uncategorised``: per place and row, the counted entries with no category.

Beyond the counts:

* ``constructions``: the construction names on the receipts behind each held cell: the forms (``Receipt.constructions``),
  as before the argument grammar. An agent's or a reply's entry has none. A name can embed a slug of a person's words:
  it is private, like the table, and never put in a finding as it is (``findings`` gives opaque ids).
* ``argument_constructions``: apart, the argument grammar's rows that applied inside a form's slot on those receipts
  (``Receipt.argument_constructions``, spec 2b), each held cell's (none for most).
* ``shapes``: each position cell's depth and breadth, categorised children or not.
  - Depth is the longest filled chain under it: the position, a reason, the reason's example.
  - Breadth is the number of independent branches: the distinct counted statements of its children (reasons,
    objections, conditions, links) under any key of any position statement the session has in the cell. A child
    statement is one branch however often its position was stated.
  - When two sessions of one row share a cell, the larger depth stands and their branches add up.
* ``targets``: each link cell's targets, kept only when they are one of the topics. Any other target is a person's
  words.

The group graph (``edges``). Each row's edges to the held cell of each counted statement, from the held cells of its
parents (one edge per parent category):

* meaning to position;
* position to reason, objection, condition and link;
* reason to example.

Every edge is kept: an edge one row alone has, the same edge of two rows, and the same edge twice in one row (two
statements). One statement read under two keys is one cell and gives each edge once. Edges follow the state tree, so
the graph has no cycle, and a link's target topic is not an edge for this reason.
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

from construction_games.analysis.statements import Statement, statements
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
]

Cell = Literal["holds", "confirmed", "objects", "asked_empty", "no_view"]
RowKind = Literal["person", "work"]
#: (topic, state, category id)
Column = tuple[str, str, str]
#: (topic, state)
Place = tuple[str, str]
#: a cell's address: (row, column)
At = tuple[str, Column]
#: a fill's category id, given the fill and its session's topic, or None
Categorise = Callable[[Fill, str], "str | None"]

#: the cells that hold a category
HELD: frozenset[Cell] = frozenset({"holds", "confirmed", "objects"})
_RANK: dict[Cell, int] = {"holds": 0, "objects": 0, "confirmed": 1}
#: a position's children, in ``STATES`` order
_CHILDREN = tuple(state for state in STATES if PARENT.get(state) == "position")


@dataclass(frozen=True)
class Session:
    """One session's state graph, the row it belongs to, and the events it was folded from, where each entry's words
    are found. ``events`` is required: a state built by hand passes ``()`` and is undercounted (the module
    docstring)."""

    row: str
    state: SessionState
    kind: RowKind = "person"
    events: tuple[Event, ...] = field(kw_only=True)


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
    filled the column's place without holding its category."""

    rows: list[str]
    columns: list[Column]
    cells: dict[At, Cell]
    kind: dict[str, RowKind]
    spoke: dict[Place, tuple[str, ...]]
    silent: dict[Place, tuple[str, ...]]
    uncategorised: dict[Place, dict[str, int]]
    constructions: dict[At, tuple[str, ...]]
    edges: tuple[Edge, ...]
    shapes: dict[At, Shape]
    targets: dict[At, tuple[str, ...]]
    argument_constructions: dict[At, tuple[str, ...]] = field(
        default_factory=dict[At, tuple[str, ...]]
    )

    def people(self) -> list[str]:
        """The rows that are persons, sorted."""
        return [row for row in self.rows if self.kind[row] == "person"]

    def cell(self, row: str, column: Column) -> Cell | None:
        """The cell of ``row`` in ``column``, or None when the row filled its place without holding it."""
        return self.cells.get((row, column))

    def holders(self, column: Column) -> list[str]:
        """The persons whose cell in ``column`` holds its category (holds, confirmed or objects), sorted."""
        return [row for row in self.people() if self.cells.get((row, column)) in HELD]

    def spoke_here(self, place: Place) -> list[str]:
        """The persons who filled ``place`` (a counted entry there), sorted: the m of "n of the m here"."""
        return [row for row in self.spoke.get(place, ()) if self.kind[row] == "person"]


def _counted(session: Session) -> list[Statement]:
    """The statements of ``session`` that count, in ``statements`` order."""
    found = statements(session.state, session.events)
    return [statement for statement in found if statement.counts]


def _under(counted: Sequence[Statement]) -> dict[Key, list[int]]:
    """The statements (their places in ``counted``) under each key: a statement is under every one of its keys."""
    under: dict[Key, list[int]] = {}
    for at, statement in enumerate(counted):
        for key in statement.keys:
            under.setdefault(key, []).append(at)
    return under


def _parents(topic: str, statement: Statement) -> set[Key]:
    """The parent keys of a statement's keys (none for a meaning)."""
    parent = PARENT.get(statement.fill.state)
    if parent is None:
        return set()
    if parent == "meaning":
        return {(parent, topic)}
    return {(parent, about) for _, about in statement.keys}


def _value(fill: Fill) -> Cell:
    if fill.state == "objection":
        return "objects"
    return "confirmed" if fill.status == "confirmed" else "holds"


def _shape(abouts: Iterable[str], under: Mapping[Key, list[int]]) -> Shape:
    """One session's shape of a position cell whose statements have the about keys ``abouts``: the child statements
    under any of them, each counted once however many of the cell's statements it sits under."""
    abouts = sorted(set(abouts))
    branches = {
        state: {at for about in abouts for at in under.get((state, about), ())}
        for state in _CHILDREN
    }
    children = tuple(state for state in _CHILDREN if branches[state])
    exampled = any(
        ("reason", about) in under and ("example", about) in under for about in abouts
    )
    depth = 3 if exampled else 2 if children else 1
    return Shape(depth, sum(len(found) for found in branches.values()), children)


def _merged(parts: Iterable[Shape]) -> Shape:
    """One cell's shape from its shape in each session of the row: the largest depth, the branches added up (two
    sessions share no statement)."""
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
    """The entries ``build_table`` categorises: the entry that stands for each counted statement of every session, by
    place (in sorted order), each place's in the order of ``sessions``, their keys and turns."""
    out: dict[Place, list[Fill]] = {}
    for session in sessions.values():
        topic = session.state.topic
        if not topic:
            continue
        for statement in _counted(session):
            fill = statement.fill
            out.setdefault((topic, fill.state), []).append(fill)
    return {place: out[place] for place in sorted(out)}


def sessions_of(replays: Mapping[str, Replayed]) -> dict[str, Session]:
    """Each replayed session as its person's (the person its events name), its events kept, by session id; a session
    with no events is left out."""
    return {
        sid: Session(found.events[0].person, found.state, events=found.events)
        for sid, found in replays.items()
        if found.events
    }


@dataclass
class _Building:
    held: dict[At, Cell] = field(default_factory=dict)
    names: dict[At, set[str]] = field(default_factory=dict)
    argued: dict[At, set[str]] = field(default_factory=dict)
    spoke: dict[Place, set[str]] = field(default_factory=dict)
    asked: dict[Place, set[str]] = field(default_factory=dict)
    uncategorised: dict[Place, Counter[str]] = field(default_factory=dict)
    edges: list[Edge] = field(default_factory=list)
    shapes: dict[At, dict[str, Shape]] = field(default_factory=dict)
    targets: dict[At, set[str]] = field(default_factory=dict)


def _add(b: _Building, sid: str, session: Session, categorise: Categorise) -> None:
    """Add one session's cells, counts, edges, shapes and targets to ``b``."""
    graph, row = session.state, session.row
    topic = graph.topic
    if not topic:
        return
    counted = _counted(session)
    under = _under(counted)
    category = [categorise(statement.fill, topic) for statement in counted]
    positions: dict[At, list[str]] = {}
    for n, statement in enumerate(counted):
        fill, state = statement.fill, statement.fill.state
        place = (topic, state)
        b.spoke.setdefault(place, set()).add(row)
        found = category[n]
        if found is None:
            b.uncategorised.setdefault(place, Counter())[row] += 1
            continue
        at = (row, (topic, state, found))
        value = _value(fill)
        if at not in b.held or _RANK[value] > _RANK[b.held[at]]:
            b.held[at] = value
        b.names.setdefault(at, set()).update(
            fill.receipt.constructions if fill.receipt else ()
        )
        b.argued.setdefault(at, set()).update(
            fill.receipt.argument_constructions if fill.receipt else ()
        )
        above = {
            category[parent]
            for key in _parents(topic, statement)
            for parent in under.get(key, ())
        }
        for cat in sorted(c for c in above if c is not None):
            b.edges.append(Edge(row, (topic, PARENT[state] or "", cat), at[1]))
        if state == "position":
            positions.setdefault(at, []).extend(about for _, about in statement.keys)
        if state == "link":
            b.targets.setdefault(at, set()).update(_target(fill))
    for at, abouts in positions.items():
        b.shapes.setdefault(at, {})[sid] = _shape(abouts, under)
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
    silent = {p: asked - b.spoke.get(p, nothing) for p, asked in b.asked.items()}
    cells: dict[At, Cell] = {}
    for row in rows:
        for column in columns:
            place = (column[0], column[1])
            if (row, column) in b.held:
                cells[(row, column)] = b.held[(row, column)]
            elif row in b.spoke.get(place, nothing):
                continue
            elif row in silent.get(place, nothing):
                cells[(row, column)] = "asked_empty"
            else:
                cells[(row, column)] = "no_view"
    return Table(
        rows=rows,
        columns=columns,
        cells=cells,
        kind={row: kind[row] for row in rows},
        spoke=_rows(b.spoke),
        silent=_rows(silent),
        uncategorised={
            place: dict(sorted(tally.items()))
            for place, tally in sorted(b.uncategorised.items())
        },
        constructions={at: tuple(sorted(b.names[at])) for at in sorted(b.held)},
        edges=tuple(sorted(b.edges)),
        shapes={at: _merged(b.shapes[at].values()) for at in sorted(b.shapes)},
        targets={at: tuple(sorted(b.targets[at])) for at in sorted(b.targets)},
        argument_constructions={
            at: tuple(sorted(b.argued[at])) for at in sorted(b.held)
        },
    )
