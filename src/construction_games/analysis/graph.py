"""The group graph: what the group page draws, read from a snapshot alone (``analysis.snapshot``), as plain JSON.

* ``nodes``: one per column of the table (topic, state, category), with an opaque ``id`` (``node_id``: a hash of the
  column, never the category's own id, which can embed words), its ``topic``, its ``kind`` (the column's state), the
  category's ``label``, ``holders`` (how many people hold it) and ``said``: the readings it counts, each as a record
  shows one (``harness.shown``: the kind, the person's words, the sentiment and the argument when it has one), in the
  snapshot's order. Sorted by topic (``TOPICS``'s order), kind (``STATES``'s), label, id.
* ``edges``: one per distinct (parent column, child column) of the table's edges that at least one person holds,
  with ``holders``, the number of distinct people (rows of kind "person") who have that child under that parent; an
  edge only a written work holds is no edge; sorted by (parent id, child id). Both ends are ids of ``nodes``.
* ``other``: for each place with counted statements that have no category, an ``id`` (``node_id`` of the place and
  ``OTHER``), ``count`` (how many readings it lists) and those readings (``said``), in (topic, state) order.
* ``spoke``: for each topic, how many distinct people filled any of its places (the "of m" a node's count is read
  against); ``thick``: ``THICK``.

Every COUNT here is of people (``holders`` of nodes and of edges, ``spoke``); every reading the snapshot has for a
column or place is LISTED in ``said``, as a record's "What people said" lists them, so the readings a record shows
always sit under its nodes.

No row, pseudonym, person id, session id, token, codes key or category id is in it. A column whose category the set
does not hold (it cannot happen for a snapshot an analysis made) takes the label ``UNLABELLED``, never its id.
"""

from __future__ import annotations

import hashlib
from collections import defaultdict

from construction_games.agent.harness import shown
from construction_games.analysis.snapshot import THICK, Snapshot
from construction_games.analysis.table import Column
from construction_games.interview.schema import STATES, TOPICS

__all__ = ["OTHER", "UNLABELLED", "group_graph", "node_id"]

#: the "category" part of an ``other`` entry's node id. A category id is a seed file's id or ``cat-`` and hex, so
#: never empty and never a control character: a lone NUL can equal none.
OTHER = "\x00"
#: the label of a column whose category the snapshot's set does not hold
UNLABELLED = "(unlabelled)"


def node_id(column: Column) -> str:
    """The opaque id of the node of ``column``: ``n-`` and the first 12 hex characters of the sha256 of its three parts
    joined by the unit separator."""
    return "n-" + hashlib.sha256("\x1f".join(column).encode("utf-8")).hexdigest()[:12]


def _order(topic: str, state: str) -> tuple[int, int]:
    return TOPICS.index(topic), STATES.index(state)


def group_graph(snapshot: Snapshot) -> dict[str, object]:
    """The graph of ``snapshot`` (the module docstring)."""
    table = snapshot.table
    labels = {c.id: c.label for c in snapshot.categories.categories}
    said: dict[Column, list[dict[str, object]]] = defaultdict(list)
    unsaid: dict[tuple[str, str], list[dict[str, object]]] = defaultdict(list)
    for reading in snapshot.readings:
        if reading.category is None:
            unsaid[(reading.topic, reading.state)].append(shown(reading))
        else:
            column = (reading.topic, reading.state, reading.category)
            said[column].append(shown(reading))
    nodes = [
        {
            "id": node_id(column),
            "topic": column[0],
            "kind": column[1],
            "label": labels.get(column[2], UNLABELLED),
            "holders": len(table.holders(column)),
            "said": said.get(column, []),
        }
        for column in table.columns
    ]
    nodes.sort(
        key=lambda n: (
            *_order(str(n["topic"]), str(n["kind"])),
            str(n["label"]),
            str(n["id"]),
        )  # fmt: skip
    )
    rows: dict[tuple[str, str], set[str]] = defaultdict(set)
    for edge in table.edges:
        if table.kind[edge.row] == "person":
            rows[(node_id(edge.parent), node_id(edge.child))].add(edge.row)
    edges = [
        {"parent": parent, "child": child, "holders": len(held)}
        for (parent, child), held in sorted(rows.items())
    ]
    other = [
        {
            "id": node_id((*place, OTHER)),
            "topic": place[0],
            "kind": place[1],
            "count": len(readings),
            "said": readings,
        }
        for place, readings in sorted(unsaid.items(), key=lambda t: _order(*t[0]))
    ]
    spoke = {
        topic: len(
            {row for state in STATES for row in table.spoke_here((topic, state))}
        )  # fmt: skip
        for topic in TOPICS
    }
    return {
        "topics": list(TOPICS),
        "states": list(STATES),
        "nodes": nodes,
        "edges": edges,
        "other": other,
        "spoke": spoke,
        "thick": THICK,
    }
