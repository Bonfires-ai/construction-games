"""Findings: each a deterministic query over the table (``analysis.table``), checkable down to the cells it rests on.

Every kind is one function of one shape, ``(table, seed, categories) -> list[Finding]``: the table, the seed (for the
works its categories cite and the oppositions it declares) and the category set the fills were categorised against
(for labels and sources). ``all_findings`` runs them all, in ``KINDS`` order. Each kind's list is sorted by id, and
two runs give equal lists.

A ``Finding``:

* ``text_slots`` holds only category ids and labels, topic and state names, work ids, row ids and counts. It never
  holds a person's words. Labels of batch categories are model-written from people's words, so a finding is private
  data like the category store: nothing here logs one or puts a label in a message.
* ``cells`` holds the (row, column) of every cell the finding rests on, and ``contributions`` is their number.
* ``constructions`` holds the names on the receipts behind those cells.
* **Place-level findings** (``silences``, ``unanticipated``) rest on no cell: their rows are in ``Table.silent`` and
  ``Table.uncategorised``.

Counts. Every count of people is of persons only, never of work rows. A count is "n of the m who spoke here", and it
carries both numbers (``n``, ``m``), m being the persons who filled that place (``Table.spoke_here``).

* A silence's ``n`` are people who did not fill the place, so they are not among its ``m``.
* ``uptake_per_work`` and ``viewpoints`` span every place: there ``m`` is the persons who filled any place.
* Findings over every topic have ``topic`` "".

Depth and breadth (``table.Shape``, the most any holder's cell has) are reported on the findings about one position
category: ``consensus`` and ``lone_dissent`` (when the column is a position), ``divides`` (each side, on a position),
``same_position_different_meaning``, ``grounded_or_bare`` and ``outside_literature`` (on a position).

The seed and the category set are read through ``analysis.literature``, as is the opposition relation: seed pairs,
objection pairs and the empty model seam, kept outside the group graph.

The kinds:

* ``consensus``: a category held by everyone who filled its place, when two people or more did.
* ``divides``:
  - **seed** or **model**: two paired categories of one place, each held by someone who does not hold the other:
    "n_a hold a, n_b hold b, of the m who spoke here", with each side's reasons.
  - **objection**: "n hold P; k raised O against it". It is an objection the k know of, not a rival position, so the
    k are counted among P's holders.
* ``viewpoints``: the clusters of two people or more (``analysis.viewpoints``), with the columns every member holds
  and, of those, the ones no one outside holds. When the people are too sparse to separate, one
  ``viewpoints_not_separable`` finding instead.
* ``same_position_different_meaning``: a position whose holders hold it under two meaning categories or more.
* ``grounded_or_bare``: each position: how many holders gave it a reason (categorised or not), and how many none.
* ``conditions``: each condition category, with the positions it sits under.
* ``links``: each link category, with the topics it links to.
* ``silences``: a place where people were asked and filled nothing.
* ``unanticipated``: a place where people filled with words no category reads.
* ``lone_dissent``: a category held by all but one of the m (three or more) who spoke at its place, where that one
  holds another category there; ``opposed`` says whether the relation pairs one of them with it.
* ``uptake_per_work``: each work the seed's categories cite: how many of its categories people hold, by how many
  people, on how many cells. A work whose constructions never fire has zeros.
* ``outside_literature``: each batch category people hold, of any state. A batch category is outside the literature
  by definition.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass

from construction_games.analysis.categories import CategorySet
from construction_games.analysis.literature import (
    Literature,
    Opposition,
    literature,
    oppositions,
    paired,
)
from construction_games.analysis.table import HELD, At, Column, Table
from construction_games.analysis.viewpoints import (
    MIN_SHARED,
    clusters,
    pairs,
    people,
    separable,
)
from construction_games.seed.model import Seed

__all__ = [
    "KINDS",
    "Finding",
    "all_findings",
    "conditions",
    "consensus",
    "divides",
    "grounded_or_bare",
    "links",
    "lone_dissent",
    "outside_literature",
    "same_position_different_meaning",
    "silences",
    "unanticipated",
    "uptake_per_work",
    "viewpoints",
]

#: the fewest people who filled a place for a consensus there, and who spoke at a place for a lone dissent
MIN_CONSENSUS = 2
MIN_LONE = 3
Slots = dict[str, str | int]


@dataclass(frozen=True)
class Finding:
    """One finding (see the module docstring); ``contributions == len(cells)``."""

    id: str
    kind: str
    topic: str
    text_slots: Slots
    constructions: tuple[str, ...]
    contributions: int
    cells: tuple[At, ...] = ()


# -- shared helpers ----------------------------------------------------------------------------------------------


def _finding(
    kind: str,
    topic: str,
    key: Sequence[str],
    slots: Slots,
    table: Table,
    cells: Iterable[At],
) -> Finding:
    rest = tuple(sorted(set(cells)))
    names = sorted({name for at in rest for name in table.constructions.get(at, ())})
    return Finding(
        ":".join((kind, *key)), kind, topic, slots, tuple(names), len(rest), rest
    )


def _about(lit: Literature, column: Column) -> Slots:
    return {
        "topic": column[0],
        "state": column[1],
        "category": column[2],
        "label": lit.known(column[2]).label,
    }


def _listed(prefix: str, counts: Counter[str], lit: Literature | None) -> Slots:
    """``<prefix>_<i>``, its ``_label`` (when the names are categories of ``lit``) and its ``_n``, the most first, then
    by name."""
    out: Slots = {}
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    for i, (name, n) in enumerate(ranked, start=1):
        out[f"{prefix}_{i}"] = name
        if lit is not None:
            out[f"{prefix}_{i}_label"] = lit.known(name).label
        out[f"{prefix}_{i}_n"] = n
    return out


def _shape(
    table: Table, column: Column, holders: Sequence[str], suffix: str = ""
) -> Slots:
    """The depth and breadth of a position column over its holders, when it is a position."""
    if column[1] != "position" or not holders:
        return {}
    shapes = [table.shapes[(row, column)] for row in holders]
    return {
        f"depth{suffix}": max(s.depth for s in shapes),
        f"breadth{suffix}": max(s.breadth for s in shapes),
    }


def _children(
    table: Table, column: Column, rows: Sequence[str], state: str
) -> list[At]:
    """The cells of state ``state`` under ``column``'s cells of ``rows``, by the graph's edges."""
    return [
        (e.row, e.child)
        for e in table.edges
        if e.parent == column and e.row in rows and e.child[1] == state
    ]


def _rows_per(cells: Iterable[At]) -> Counter[str]:
    """How many distinct rows hold each category among ``cells``."""
    return Counter(category for _, (_, _, category) in set(cells))


def _columns_of(table: Table, state: str) -> list[Column]:
    return [column for column in table.columns if column[1] == state]


# -- the kinds ---------------------------------------------------------------------------------------------------


def consensus(table: Table, seed: Seed, categories: CategorySet) -> list[Finding]:
    lit = literature(seed, categories)
    out: list[Finding] = []
    for column in table.columns:
        spoke = table.spoke_here((column[0], column[1]))
        holders = table.holders(column)
        if len(spoke) < MIN_CONSENSUS or len(holders) != len(spoke):
            continue
        confirmed = sum(
            1 for row in holders if table.cells[(row, column)] == "confirmed"
        )
        slots = {
            **_about(lit, column),
            "n": len(holders),
            "m": len(spoke),
            "confirmed": confirmed,
        }
        slots |= _shape(table, column, holders)
        out.append(
            _finding(
                "consensus",
                column[0],
                column,
                slots,
                table,
                ((r, column) for r in holders),
            )
        )
    return sorted(out, key=lambda f: f.id)


def _between_people(table: Table, lit: Literature, o: Opposition) -> Finding | None:
    a, b = lit.known(o.a), lit.known(o.b)
    if (a.topic, a.state) != (b.topic, b.state):
        return None
    ca, cb = (a.topic, a.state, a.id), (b.topic, b.state, b.id)
    side_a, side_b = table.holders(ca), table.holders(cb)
    if not set(side_a) - set(side_b) or not set(side_b) - set(side_a):
        return None
    spoke = table.spoke_here((a.topic, a.state))
    slots: Slots = {
        "source": o.source,
        "mark": o.mark,
        "topic": a.topic,
        "state": a.state,
    }
    slots |= {"category_a": a.id, "label_a": a.label, "n_a": len(side_a)}
    slots |= {"category_b": b.id, "label_b": b.label, "n_b": len(side_b)}
    slots |= {"m": len(spoke), "both": len(set(side_a) & set(side_b))}
    reasons_a, reasons_b = (
        _children(table, ca, side_a, "reason"),
        _children(table, cb, side_b, "reason"),
    )
    slots |= _listed("reason_a", _rows_per(reasons_a), lit)
    slots |= _listed("reason_b", _rows_per(reasons_b), lit)
    slots |= _shape(table, ca, side_a, "_a") | _shape(table, cb, side_b, "_b")
    cells = [
        *((r, ca) for r in side_a),
        *((r, cb) for r in side_b),
        *reasons_a,
        *reasons_b,
    ]
    key = (o.source, a.topic, a.state, a.id, b.id)
    return _finding("divides", a.topic, key, slots, table, cells)


def _raised(table: Table, lit: Literature, o: Opposition) -> Finding | None:
    objection, position = lit.known(o.a), lit.known(o.b)
    cp = (position.topic, position.state, position.id)
    co = (objection.topic, objection.state, objection.id)
    raisers = [row for row in o.rows if table.kind.get(row) == "person"]
    if not raisers:
        return None
    holders = table.holders(cp)
    spoke = table.spoke_here((position.topic, position.state))
    reasons = _children(table, cp, holders, "reason")
    slots: Slots = {"source": "objection", **_about(lit, cp), "n": len(holders)}
    slots |= {
        "objection": objection.id,
        "objection_label": objection.label,
        "k": len(raisers),
    }
    slots |= {"m": len(spoke)}
    slots |= _listed("reason", _rows_per(reasons), lit)
    slots |= _shape(table, cp, holders)
    cells = [*((r, cp) for r in holders), *((r, co) for r in raisers), *reasons]
    key = ("objection", position.topic, position.state, position.id, objection.id)
    return _finding("divides", position.topic, key, slots, table, cells)


def divides(table: Table, seed: Seed, categories: CategorySet) -> list[Finding]:
    lit = literature(seed, categories)
    out: list[Finding] = []
    for o in oppositions(table, seed, categories):
        found = (
            _raised(table, lit, o)
            if o.source == "objection"
            else _between_people(table, lit, o)
        )
        if found is not None:
            out.append(found)
    return sorted(out, key=lambda f: f.id)


def viewpoints(table: Table, seed: Seed, categories: CategorySet) -> list[Finding]:
    lit = literature(seed, categories)
    found = pairs(table, paired(oppositions(table, seed, categories)))
    everyone = people(table)
    if not separable(found):
        sparse = sum(1 for pair in found if pair.shared < MIN_SHARED)
        slots: Slots = {"pairs": len(found), "sparse": sparse, "people": len(everyone)}
        kind = "viewpoints_not_separable"
        return [Finding(kind, kind, "", slots, (), 0, ())]
    out: list[Finding] = []
    for group in clusters(found):
        if len(group) < 2:
            continue
        shape = [
            c
            for c in table.columns
            if all(table.cells.get((r, c)) in HELD for r in group)
        ]
        outside = [r for r in table.people() if r not in group]
        distinct = [
            c
            for c in shape
            if not any(table.cells.get((r, c)) in HELD for r in outside)
        ]
        slots = {"n": len(group), "m": len(everyone)}
        slots |= {f"row_{i}": row for i, row in enumerate(group, start=1)}
        slots["held"] = len(shape)
        for i, column in enumerate(shape, start=1):
            slots[f"held_{i}"] = column[2]
            slots[f"held_{i}_label"] = lit.known(column[2]).label
        slots["distinct"] = len(distinct)
        slots |= {
            f"distinct_{i}": column[2] for i, column in enumerate(distinct, start=1)
        }
        cells = [(r, c) for r in group for c in shape]
        out.append(_finding("viewpoints", "", (",".join(group),), slots, table, cells))
    return sorted(out, key=lambda f: f.id)


def same_position_different_meaning(
    table: Table, seed: Seed, categories: CategorySet
) -> list[Finding]:
    lit = literature(seed, categories)
    out: list[Finding] = []
    for column in _columns_of(table, "position"):
        holders = table.holders(column)
        under = [
            (e.row, e.parent)
            for e in table.edges
            if e.child == column and e.row in holders
        ]
        meanings = _rows_per(under)
        if len(meanings) < 2:
            continue
        spoke = table.spoke_here((column[0], column[1]))
        slots = {**_about(lit, column), "n": len(holders), "m": len(spoke)}
        slots |= _listed("meaning", meanings, lit)
        slots |= _shape(table, column, holders)
        cells = [*((r, column) for r in holders), *under]
        out.append(
            _finding(
                "same_position_different_meaning",
                column[0],
                (column[0], column[2]),
                slots,
                table,
                cells,
            )
        )
    return sorted(out, key=lambda f: f.id)


def grounded_or_bare(
    table: Table, seed: Seed, categories: CategorySet
) -> list[Finding]:
    lit = literature(seed, categories)
    out: list[Finding] = []
    for column in _columns_of(table, "position"):
        holders = table.holders(column)
        if not holders:
            continue
        grounded = sum(
            1 for r in holders if "reason" in table.shapes[(r, column)].children
        )
        spoke = table.spoke_here((column[0], column[1]))
        slots = {**_about(lit, column), "n": len(holders), "m": len(spoke)}
        slots |= {"grounded": grounded, "bare": len(holders) - grounded}
        slots |= _shape(table, column, holders)
        cells = ((r, column) for r in holders)
        out.append(
            _finding(
                "grounded_or_bare",
                column[0],
                (column[0], column[2]),
                slots,
                table,
                cells,
            )
        )
    return sorted(out, key=lambda f: f.id)


def conditions(table: Table, seed: Seed, categories: CategorySet) -> list[Finding]:
    lit = literature(seed, categories)
    out: list[Finding] = []
    for column in _columns_of(table, "condition"):
        holders = table.holders(column)
        if not holders:
            continue
        under = [
            (e.row, e.parent)
            for e in table.edges
            if e.child == column and e.row in holders
        ]
        spoke = table.spoke_here((column[0], column[1]))
        slots = {**_about(lit, column), "n": len(holders), "m": len(spoke)}
        slots |= _listed("position", _rows_per(under), lit)
        cells = [*((r, column) for r in holders), *under]
        out.append(
            _finding(
                "conditions", column[0], (column[0], column[2]), slots, table, cells
            )
        )
    return sorted(out, key=lambda f: f.id)


def links(table: Table, seed: Seed, categories: CategorySet) -> list[Finding]:
    lit = literature(seed, categories)
    out: list[Finding] = []
    for column in _columns_of(table, "link"):
        holders = table.holders(column)
        if not holders:
            continue
        targets = Counter(
            t for r in holders for t in table.targets.get((r, column), ())
        )
        spoke = table.spoke_here((column[0], column[1]))
        slots = {**_about(lit, column), "n": len(holders), "m": len(spoke)}
        slots |= _listed("to", targets, None)
        cells = ((r, column) for r in holders)
        out.append(
            _finding("links", column[0], (column[0], column[2]), slots, table, cells)
        )
    return sorted(out, key=lambda f: f.id)


def silences(table: Table, seed: Seed, categories: CategorySet) -> list[Finding]:
    del seed, categories
    out: list[Finding] = []
    for (topic, state), rows in table.silent.items():
        silent = [r for r in rows if table.kind[r] == "person"]
        if not silent:
            continue
        spoke = table.spoke_here((topic, state))
        slots: Slots = {
            "topic": topic,
            "state": state,
            "n": len(silent),
            "m": len(spoke),
        }
        out.append(_finding("silences", topic, (topic, state), slots, table, ()))
    return sorted(out, key=lambda f: f.id)


def unanticipated(table: Table, seed: Seed, categories: CategorySet) -> list[Finding]:
    del seed, categories
    out: list[Finding] = []
    for (topic, state), tally in table.uncategorised.items():
        counts = {r: n for r, n in tally.items() if table.kind[r] == "person"}
        if not counts:
            continue
        spoke = table.spoke_here((topic, state))
        slots: Slots = {
            "topic": topic,
            "state": state,
            "n": len(counts),
            "m": len(spoke),
        }
        slots["fills"] = sum(counts.values())
        out.append(_finding("unanticipated", topic, (topic, state), slots, table, ()))
    return sorted(out, key=lambda f: f.id)


def lone_dissent(table: Table, seed: Seed, categories: CategorySet) -> list[Finding]:
    lit = literature(seed, categories)
    opposed_pairs = paired(oppositions(table, seed, categories))
    out: list[Finding] = []
    for column in table.columns:
        place = (column[0], column[1])
        spoke = table.spoke_here(place)
        holders = table.holders(column)
        if len(spoke) < MIN_LONE or len(holders) != len(spoke) - 1:
            continue
        (lone,) = set(spoke) - set(holders)
        others = [
            c
            for c in table.columns
            if (c[0], c[1]) == place
            and c != column
            and table.cells.get((lone, c)) in HELD
        ]
        if not others:
            continue
        opposed = any(frozenset((column[2], c[2])) in opposed_pairs for c in others)
        slots = {**_about(lit, column), "n": len(holders), "m": len(spoke)}
        slots |= _listed("other", Counter(c[2] for c in others), lit)
        slots["opposed"] = int(opposed)
        slots |= _shape(table, column, holders)
        cells = [*((r, column) for r in holders), *((lone, c) for c in others)]
        out.append(_finding("lone_dissent", column[0], column, slots, table, cells))
    return sorted(out, key=lambda f: f.id)


def uptake_per_work(table: Table, seed: Seed, categories: CategorySet) -> list[Finding]:
    lit = literature(seed, categories)
    everyone = people(table)
    works = sorted({w for k in lit.categories.values() for w in k.works})
    out: list[Finding] = []
    for work in works:
        ids = {k.id for k in lit.categories.values() if work in k.works}
        cells = [(r, c) for c in table.columns if c[2] in ids for r in table.holders(c)]
        held = len({c[2] for _, c in cells})
        slots: Slots = {"work": work, "categories": len(ids), "held": held}
        slots |= {"n": len({r for r, _ in cells}), "m": len(everyone)}
        out.append(_finding("uptake_per_work", "", (work,), slots, table, cells))
    return sorted(out, key=lambda f: f.id)


def outside_literature(
    table: Table, seed: Seed, categories: CategorySet
) -> list[Finding]:
    lit = literature(seed, categories)
    out: list[Finding] = []
    for column in table.columns:
        known = lit.known(column[2])
        holders = table.holders(column)
        if known.source != "batch" or not holders:
            continue
        spoke = table.spoke_here((column[0], column[1]))
        slots = {
            **_about(lit, column),
            "source": known.source,
            "n": len(holders),
            "m": len(spoke),
        }
        slots |= _shape(table, column, holders)
        out.append(
            _finding(
                "outside_literature",
                column[0],
                column,
                slots,
                table,
                ((r, column) for r in holders),
            )
        )
    return sorted(out, key=lambda f: f.id)


Kind = Callable[[Table, Seed, CategorySet], list[Finding]]
KINDS: tuple[Kind, ...] = (
    consensus,
    divides,
    viewpoints,
    same_position_different_meaning,
    grounded_or_bare,
    conditions,
    links,
    silences,
    unanticipated,
    lone_dissent,
    uptake_per_work,
    outside_literature,
)


def all_findings(table: Table, seed: Seed, categories: CategorySet) -> list[Finding]:
    """Every kind's findings, in ``KINDS`` order."""
    return [found for kind in KINDS for found in kind(table, seed, categories)]
