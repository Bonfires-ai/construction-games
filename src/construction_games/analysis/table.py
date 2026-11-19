"""The table: one row per person (or written work), one column per topic, state and category, and what the findings
(``analysis.findings``) query beside it.

Two words are kept apart. A **column** is ``(topic, state, category id)``; a **place** is ``(topic, state)``, the part
of a person's view a column belongs to. "The m who spoke here" is the people who filled a place.

Rows. A row is a person (an opaque id) or a work (``kind="work"``: a written source read like a person, unbuilt so
far). ``build_table`` takes each session with its row (``Session``), so a row gathers every session of its person, and
a categorise callable ``(fill, the session's topic) -> category id or None``, so the table never touches an engine: a
caller categorises ``cell_entries`` one category grammar at a time (``categories.categorise``) and hands the table a
lookup.

Which entries count. For each key of a session, its current entry (``SessionState.current``: a confirmed entry is kept
over another reading of its turn, so a confirmed entry with a proposed sibling counts as confirmed). It is left out
when it is provisional (``Fill.provisional``: read through a form on trial), withdrawn, or reopened (the person said a
bare "no" to it: treated as withdrawn); an unattached entry is never one. Each key gives at most one entry, so several
reasons a person gave under one key count once, as the last. An entry that counts *fills* its place, and is
categorised: with a category it makes a cell; without one it makes no column and is counted in ``uncategorised``.

Cells, for a row and a column ``(t, s, c)``:

* ``confirmed``: a counted entry of the row on ``t``, of state ``s`` (not an objection), categorised ``c``, is
  confirmed;
* ``holds``: such an entry is there, and none of them is confirmed;
* ``objects``: ``s`` is ``objection`` and a counted objection of the row on ``t`` is categorised ``c``, whatever its
  status;
* no cell (``Table.cell`` gives None): the row filled the place ``(t, s)``, but with other categories, or none;
* ``asked_empty``: the row filled nothing at ``(t, s)``, and a key of state ``s`` on ``t`` was asked and got nothing
  (the fold's ``asked_empty`` mark) or holds a rejected reading (a reopened current entry: the state was put to the
  person, and the fold marks no key a turn read);
* ``not_asked``: the row filled nothing at ``(t, s)`` and was never asked there (a row with no session on ``t``
  included).

When two entries of one row land in one column (two keys, or two sessions on one topic), the more settled one stands:
confirmed over holds.

What else is kept. Every place-level count comes with the rows behind it:

* ``spoke``: the rows that filled each place;
* ``silent``: the rows asked there that filled nothing;
* ``uncategorised``: per place and row, the counted entries with no category.

Beyond the counts:

* ``constructions``: the construction names on the receipts behind each held cell. An agent's or a reply's entry has
  none.
* ``shapes``: each position cell's depth (the longest filled chain under it: the position, a reason, the reason's
  example) and breadth (how many of its children are filled: reason, objection, condition, link), categorised or not.
  When two keys share a cell, the larger depth and breadth stand.
* ``targets``: each link cell's targets, kept only when they are one of the topics. Any other target is a person's
  words.

The group graph (``edges``). Each row's edges from a held cell to the held cell of a child key: meaning to position,
position to reason, objection, condition and link, and reason to example. Every edge is kept: an edge one row alone
has, the same edge of two rows, and the same edge twice in one row. Edges follow the state tree, so the graph has no
cycle. A link's target topic is not an edge for this reason. Disagreement is not in the graph: it is a relation over
category nodes built by ``findings.oppositions``. An entry with no category is no node, so there is no edge to it.

Order. ``rows`` are sorted by id, ``columns`` and every tuple of rows are sorted, and ``edges`` by (row, parent,
child). The same sessions in any order give an equal table. The table holds row ids, topic, state and category names
and construction names, and never a person's words.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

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

Cell = Literal["holds", "confirmed", "objects", "asked_empty", "not_asked"]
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
    """One session's state graph and the row it belongs to."""

    row: str
    state: SessionState
    kind: RowKind = "person"


@dataclass(frozen=True, order=True)
class Edge:
    """One row's edge in the group graph, from a parent key's cell to a child key's cell."""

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
    filled the column's place with other categories."""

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

    def people(self) -> list[str]:
        """The rows that are persons, sorted."""
        return [row for row in self.rows if self.kind[row] == "person"]

    def cell(self, row: str, column: Column) -> Cell | None:
        """The cell of ``row`` in ``column``, or None when the row filled its place with other categories."""
        return self.cells.get((row, column))

    def holders(self, column: Column) -> list[str]:
        """The persons whose cell in ``column`` holds its category (holds, confirmed or objects), sorted."""
        return [row for row in self.people() if self.cells.get((row, column)) in HELD]

    def spoke_here(self, place: Place) -> list[str]:
        """The persons who filled ``place``, sorted: the m of "n of the m who spoke here"."""
        return [row for row in self.spoke.get(place, ()) if self.kind[row] == "person"]


def _counts(fill: Fill) -> bool:
    """Whether a current entry counts: not provisional, withdrawn or reopened."""
    return not fill.provisional and fill.status not in ("withdrawn", "reopened")


def _counted(graph: SessionState) -> dict[Key, Fill]:
    """The counted current entry of each placed key of ``graph``, in key order."""
    out: dict[Key, Fill] = {}
    for key in graph.fills:
        current = graph.current(*key)
        if current is not None and _counts(current):
            out[key] = current
    return out


def _parent(topic: str, key: Key) -> Key | None:
    parent = PARENT.get(key[0])
    if parent is None:
        return None
    return (parent, topic) if parent == "meaning" else (parent, key[1])


def _value(fill: Fill) -> Cell:
    if fill.state == "objection":
        return "objects"
    return "confirmed" if fill.status == "confirmed" else "holds"


def _shape(about: str, counted: Mapping[Key, Fill]) -> Shape:
    children = tuple(state for state in _CHILDREN if (state, about) in counted)
    if "reason" in children and ("example", about) in counted:
        depth = 3
    else:
        depth = 2 if children else 1
    return Shape(depth, len(children), children)


def _merged(held: Shape | None, new: Shape) -> Shape:
    if held is None:
        return new
    children = tuple(s for s in _CHILDREN if s in held.children or s in new.children)
    return Shape(max(held.depth, new.depth), max(held.breadth, new.breadth), children)


def _target(fill: Fill) -> tuple[str, ...]:
    """A link's target when it is one of the topics; else nothing (it is a person's words)."""
    name = squash(fill.to or "")
    return (name,) if name in TOPICS else ()


def cell_entries(sessions: Mapping[str, Session]) -> dict[Place, list[Fill]]:
    """The entries ``build_table`` categorises: the counted current entry of each key of every session, by place (in
    sorted order), each place's in the order of ``sessions`` and their keys."""
    out: dict[Place, list[Fill]] = {}
    for session in sessions.values():
        topic = session.state.topic
        if not topic:
            continue
        for fill in _counted(session.state).values():
            out.setdefault((topic, fill.state), []).append(fill)
    return {place: out[place] for place in sorted(out)}


def sessions_of(replays: Mapping[str, Replayed]) -> dict[str, Session]:
    """Each replayed session as its person's (the person its events name), by session id; a session with no events
    is left out."""
    return {
        sid: Session(found.events[0].person, found.state)
        for sid, found in replays.items()
        if found.events
    }


@dataclass
class _Building:
    held: dict[At, Cell]
    names: dict[At, set[str]]
    spoke: dict[Place, set[str]]
    asked: dict[Place, set[str]]
    uncategorised: dict[Place, Counter[str]]
    edges: list[Edge]
    shapes: dict[At, Shape]
    targets: dict[At, set[str]]


def _add(b: _Building, session: Session, categorise: Categorise) -> None:
    """Add one session's cells, counts, edges, shapes and targets to ``b``."""
    graph, row = session.state, session.row
    topic = graph.topic
    if not topic:
        return
    counted = _counted(graph)
    category = {key: categorise(fill, topic) for key, fill in counted.items()}
    for key, fill in counted.items():
        place = (topic, fill.state)
        b.spoke.setdefault(place, set()).add(row)
        found = category[key]
        if found is None:
            b.uncategorised.setdefault(place, Counter())[row] += 1
            continue
        at = (row, (topic, fill.state, found))
        value = _value(fill)
        if at not in b.held or _RANK[value] > _RANK[b.held[at]]:
            b.held[at] = value
        b.names.setdefault(at, set()).update(
            fill.receipt.constructions if fill.receipt else ()
        )
        parent = _parent(topic, key)
        above = category.get(parent) if parent is not None else None
        if parent is not None and above is not None:
            b.edges.append(Edge(row, (topic, parent[0], above), at[1]))
        if fill.state == "position":
            b.shapes[at] = _merged(b.shapes.get(at), _shape(key[1], counted))
        if fill.state == "link":
            b.targets.setdefault(at, set()).update(_target(fill))
    for state, _ in graph.asked_empty:
        b.asked.setdefault((topic, state), set()).add(row)
    for key in graph.fills:  # a rejected reading: its state was put to the person
        current = graph.current(*key)
        if current is not None and current.status == "reopened":
            b.asked.setdefault((topic, key[0]), set()).add(row)


def build_table(sessions: Mapping[str, Session], categorise: Categorise) -> Table:
    """The table of ``sessions`` (by session id), each fill categorised by ``categorise`` (see the module docstring).
    ``ValueError`` when one row is given two kinds."""
    kind: dict[str, RowKind] = {}
    for session in sessions.values():
        if kind.setdefault(session.row, session.kind) != session.kind:
            raise ValueError("a row is given two kinds")
    b = _Building({}, {}, {}, {}, {}, [], {}, {})
    for session in sessions.values():
        _add(b, session, categorise)
    rows = sorted(kind)
    columns = sorted({column for _, column in b.held})
    silent = {
        place: tuple(sorted(asked - b.spoke.get(place, set())))
        for place, asked in sorted(b.asked.items())
        if asked - b.spoke.get(place, set())
    }
    cells: dict[At, Cell] = {}
    for row in rows:
        for column in columns:
            place = (column[0], column[1])
            if (row, column) in b.held:
                cells[(row, column)] = b.held[(row, column)]
            elif row in b.spoke.get(place, ()):
                continue
            elif row in silent.get(place, ()):
                cells[(row, column)] = "asked_empty"
            else:
                cells[(row, column)] = "not_asked"
    return Table(
        rows=rows,
        columns=columns,
        cells=cells,
        kind={row: kind[row] for row in rows},
        spoke={place: tuple(sorted(found)) for place, found in sorted(b.spoke.items())},
        silent=silent,
        uncategorised={
            place: dict(sorted(tally.items()))
            for place, tally in sorted(b.uncategorised.items())
        },
        constructions={at: tuple(sorted(b.names[at])) for at in sorted(b.held)},
        edges=tuple(sorted(b.edges)),
        shapes={at: b.shapes[at] for at in sorted(b.shapes)},
        targets={at: tuple(sorted(b.targets[at])) for at in sorted(b.targets)},
    )
