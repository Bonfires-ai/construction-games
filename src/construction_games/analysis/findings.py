"""Findings: each a deterministic query over the table (``analysis.table``), checkable down to the cells it rests on.

Every kind is one function of one shape, ``(table, seed, categories) -> list[Finding]``: the table, the seed (for the
works its categories cite and the oppositions it declares) and the category set the fills were categorised against
(for labels and sources). ``all_findings`` runs them all, in ``KINDS`` order. Each kind's list is sorted by id, and
two runs give equal lists.

A ``Finding`` (``analysis.finding``):

* ``text_slots`` holds only category ids and labels, topic and state names, work ids, row ids and counts. It never
  holds a person's words. Labels of batch categories are model-written from people's words, so a finding is private
  data like the category store: nothing here logs one or puts a label in a message. The category proposer refuses a
  label that copies four words of its texts (``categories.COPIES_TEXT``).
* ``cells`` holds the (row, column) of every cell its statement rests on, and ``contributions`` is their number:
  each side's categories and the reason, condition, meaning, position or objection cells it counts.
* ``constructions`` holds opaque construction ids, never names (``finding.construction_names`` is the checker's map).
* **Place-level findings** (``silences``, ``unanticipated``) rest on no cell: their rows are in ``Table.silent`` and
  ``Table.uncategorised``.
* **Rechecking.** ``recheck(finding, table, seed, categories)`` re-runs the finding's kind on the table and is True
  only when it gives that finding again, field for field. This covers the numbers the cells alone do not give: an m, a
  viewpoint's distinguishing columns, the side a reason sits on. It is how a claim is checked.

Counts. Every count of people is of persons only, never of work rows. A count is "n of the m who spoke here", and it
carries both numbers (``n``, ``m``), m being the persons who filled that place (``Table.spoke_here``).

* ``silences`` counts ``silent`` (asked there, with no live entry there) beside ``spoke`` (who filled it). The silent
  are not among those who spoke.
* ``uptake_per_work``'s ``m`` is the persons who filled any place where one of the work's categories sits.
* ``viewpoints``' ``m`` is the persons who filled any place, the people the clustering compares.
* Findings over every topic have ``topic`` "".

Depth and breadth (``table.Shape``, the most any holder's cell has) are reported on the findings about one position
category: ``consensus`` and ``lone_dissent`` (when the column is a position), ``divides`` (each side, on a position),
``same_position_different_meaning``, ``grounded_or_bare`` and ``outside_literature`` (on a position).

The seed and the category set are read through ``analysis.literature``, as is the opposition relation, kept outside
the group graph. It holds seed pairs, people's objection pairs and the empty model seam. Objection pairs and seed pairs
that cross states sit on different places, so they never count as a disagreement in the viewpoint similarity and never
set ``opposed``: until the seam is filled, only same-place seed pairs do.

Not built. The spec's comparisons of the group with written sources need work rows, which nothing makes yet. These are
a canonical position held for another reason, what the group says that no text says, and literature positions nobody
in the group holds (only ``uptake_per_work``'s zeros cover the last).

The kinds:

* ``consensus``: a category held by everyone who filled its place, when two people or more did. ``pending`` says how
  many more spoke there whose readings do not count yet, so a consensus is never shown without them.
* ``divides``:
  - **seed** or **model**: two paired categories of one place, each held by someone who does not hold the other:
    "n_a hold a, n_b hold b, of the m who spoke here", with each side's reasons.
  - **objection**: "n hold P; k raised O against it". It is an objection the k know of, not a rival position, so the
    k are counted among P's holders.
* ``viewpoints``: the clusters of two people or more (``analysis.viewpoints``), with the columns every member holds
  (``held``: it can be 0, a cluster aligned on no common column) and, of those, the ones no one outside holds. When
  the people are too sparse or too few to separate, one ``viewpoints_not_separable`` finding instead.
* ``same_position_different_meaning``: a position two of whose holders mean different things by the topic: their
  meaning categories have none in common. This is the conservative reading: holders whose meanings overlap pairwise
  but share nothing all together ({A, B}, {B, C}, {C, A}) give no finding. A person who restated the meaning counts
  under each of their meanings, so the per-meaning counts can add up past n.
* ``grounded_or_bare``: each position: how many holders gave it a counted reason (categorised or not), and how many
  none.
* ``conditions``: each condition category, with the positions it sits under.
* ``links``: each link category, with the topics it links to.
* ``silences``: a place where people were asked and have no live entry. Someone whose reading there is pending
  (unconfirmed, rejected or provisional) spoke and is not silent.
* ``unanticipated``: a place where people filled with words no category reads (ruling 4's reading of "grouped gaps").
  It leaves out the sentences nothing read at all (``SessionState.gaps``): they never reach the table, and the batch
  grows forms from them.
* ``lone_dissent``: of the m (three or more) who spoke at a place, m − 1 hold a category and the one holds a category
  none of them holds. It never fires because someone merely lacks a category the others hold. ``opposed`` says whether
  the opposition relation pairs the two (description, not a condition).
* ``uptake_per_work``: each work the seed's categories cite: how many of its categories people hold, by how many
  people, on how many cells. A work whose constructions never fire has zeros. A category citing several works
  (``literature.Literature.works``) counts for each of them, so one fill can count toward several works and the works'
  counts do not add up to the categories held.
* ``outside_literature``: each batch category people hold, of any state. A batch category is outside the literature
  by definition.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from typing import cast

from construction_games.analysis.categories import CategorySet
from construction_games.analysis.finding import (
    Finding,
    Slots,
    about,
    children,
    columns_of,
    construction_names,
    listed,
    make,
    parents,
    rows_per,
    shape,
)
from construction_games.analysis.literature import (
    Literature,
    Opposition,
    UnknownCategory,
    literature,
    oppositions,
    paired,
)
from construction_games.analysis.table import HELD, Table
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
    "construction_names",
    "divides",
    "grounded_or_bare",
    "links",
    "lone_dissent",
    "outside_literature",
    "recheck",
    "same_position_different_meaning",
    "silences",
    "unanticipated",
    "uptake_per_work",
    "viewpoints",
]

#: the fewest people who filled a place for a consensus there, and who spoke at a place for a lone dissent
MIN_CONSENSUS = 2
MIN_LONE = 3


def consensus(table: Table, seed: Seed, categories: CategorySet) -> list[Finding]:
    lit = literature(seed, categories)
    out: list[Finding] = []
    for column in table.columns:
        spoke = table.spoke_here((column[0], column[1]))
        holders = table.holders(column)
        if len(spoke) < MIN_CONSENSUS or len(holders) != len(spoke):
            continue
        slots = {**about(lit, column), "n": len(holders), "m": len(spoke)}
        if column[1] != "objection":  # an objects cell has no confirmed kind
            slots["confirmed"] = sum(
                1 for row in holders if table.cells[(row, column)] == "confirmed"
            )
        pending = table.pending.get((column[0], column[1]), ())
        slots["pending"] = sum(1 for row in pending if table.kind[row] == "person")
        slots |= shape(table, column, holders)
        cells = ((r, column) for r in holders)
        out.append(make("consensus", column[0], column, slots, table, cells))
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
    reasons_a = children(table, ca, side_a, "reason")
    reasons_b = children(table, cb, side_b, "reason")
    slots |= listed("reason_a", rows_per(reasons_a), lit)
    slots |= listed("reason_b", rows_per(reasons_b), lit)
    slots |= shape(table, ca, side_a, "_a") | shape(table, cb, side_b, "_b")
    cells = [
        *((r, ca) for r in side_a),
        *((r, cb) for r in side_b),
        *reasons_a,
        *reasons_b,
    ]
    key = (o.source, a.topic, a.state, a.id, b.id)
    return make("divides", a.topic, key, slots, table, cells)


def _raised(table: Table, lit: Literature, o: Opposition) -> Finding | None:
    objection, position = lit.known(o.a), lit.known(o.b)
    cp = (position.topic, position.state, position.id)
    co = (objection.topic, objection.state, objection.id)
    raisers = [row for row in o.rows if table.kind.get(row) == "person"]
    if not raisers:
        return None
    holders = table.holders(cp)
    spoke = table.spoke_here((position.topic, position.state))
    reasons = children(table, cp, holders, "reason")
    raised = [at for at in children(table, cp, raisers, "objection") if at[1] == co]
    slots: Slots = {"source": "objection", **about(lit, cp), "n": len(holders)}
    slots |= {"objection": objection.id, "objection_label": objection.label}
    slots |= {"k": len(raisers), "m": len(spoke)}
    slots |= listed("reason", rows_per(reasons), lit)
    slots |= shape(table, cp, holders)
    cells = [*((r, cp) for r in holders), *raised, *reasons]
    key = ("objection", position.topic, position.state, position.id, objection.id)
    return make("divides", position.topic, key, slots, table, cells)


def divides(table: Table, seed: Seed, categories: CategorySet) -> list[Finding]:
    lit = literature(seed, categories)
    out: list[Finding] = []
    for o in oppositions(table, seed, categories):
        if o.source == "objection":
            found = _raised(table, lit, o)
        else:
            found = _between_people(table, lit, o)
        if found is not None:
            out.append(found)
    return sorted(out, key=lambda f: f.id)


def viewpoints(table: Table, seed: Seed, categories: CategorySet) -> list[Finding]:
    lit = literature(seed, categories)
    found = pairs(table, paired(oppositions(table, seed, categories)))
    everyone = people(table)
    if len(everyone) < 2 or not separable(found):
        sparse = sum(1 for pair in found if pair.shared < MIN_SHARED)
        slots: Slots = {"pairs": len(found), "sparse": sparse, "people": len(everyone)}
        kind = "viewpoints_not_separable"
        return [Finding(kind, kind, "", slots, (), 0, ())]
    out: list[Finding] = []
    for group in clusters(found):
        if len(group) < 2:
            continue
        held = [
            c
            for c in table.columns
            if all(table.cells.get((r, c)) in HELD for r in group)
        ]
        outside = [r for r in table.people() if r not in group]
        distinct = [
            c for c in held if not any(table.cells.get((r, c)) in HELD for r in outside)
        ]
        slots = {"n": len(group), "m": len(everyone)}
        slots |= {f"row_{i}": row for i, row in enumerate(group, start=1)}
        slots["held"] = len(held)
        for i, column in enumerate(held, start=1):
            slots[f"held_{i}"] = column[2]
            slots[f"held_{i}_label"] = lit.known(column[2]).label
        slots["distinct"] = len(distinct)
        slots |= {
            f"distinct_{i}": column[2] for i, column in enumerate(distinct, start=1)
        }
        cells = [(r, c) for r in group for c in held]
        out.append(make("viewpoints", "", (",".join(group),), slots, table, cells))
    return sorted(out, key=lambda f: f.id)


def same_position_different_meaning(
    table: Table, seed: Seed, categories: CategorySet
) -> list[Finding]:
    lit = literature(seed, categories)
    out: list[Finding] = []
    for column in columns_of(table, "position"):
        holders = table.holders(column)
        under = parents(table, column, holders)
        meanings = rows_per(under)
        by_row: dict[str, set[str]] = {}
        for row, (_, _, meaning) in under:
            by_row.setdefault(row, set()).add(meaning)
        held = list(by_row.values())
        if not any(a.isdisjoint(b) for i, a in enumerate(held) for b in held[i + 1 :]):
            continue  # no two holders mean different things (a restated meaning counts under each)
        spoke = table.spoke_here((column[0], column[1]))
        slots = {**about(lit, column), "n": len(holders), "m": len(spoke)}
        slots |= listed("meaning", meanings, lit)
        slots |= shape(table, column, holders)
        cells = [*((r, column) for r in holders), *under]
        key = (column[0], column[2])
        out.append(
            make("same_position_different_meaning", column[0], key, slots, table, cells)
        )
    return sorted(out, key=lambda f: f.id)


def grounded_or_bare(
    table: Table, seed: Seed, categories: CategorySet
) -> list[Finding]:
    lit = literature(seed, categories)
    out: list[Finding] = []
    for column in columns_of(table, "position"):
        holders = table.holders(column)
        if not holders:
            continue
        grounded = sum(
            1 for r in holders if "reason" in table.shapes[(r, column)].children
        )
        spoke = table.spoke_here((column[0], column[1]))
        slots = {**about(lit, column), "n": len(holders), "m": len(spoke)}
        slots |= {"grounded": grounded, "bare": len(holders) - grounded}
        slots |= shape(table, column, holders)
        cells = [
            *((r, column) for r in holders),
            *children(table, column, holders, "reason"),
        ]
        key = (column[0], column[2])
        out.append(make("grounded_or_bare", column[0], key, slots, table, cells))
    return sorted(out, key=lambda f: f.id)


def conditions(table: Table, seed: Seed, categories: CategorySet) -> list[Finding]:
    lit = literature(seed, categories)
    out: list[Finding] = []
    for column in columns_of(table, "condition"):
        holders = table.holders(column)
        if not holders:
            continue
        under = parents(table, column, holders)
        spoke = table.spoke_here((column[0], column[1]))
        slots = {**about(lit, column), "n": len(holders), "m": len(spoke)}
        slots |= listed("position", rows_per(under), lit)
        cells = [*((r, column) for r in holders), *under]
        out.append(
            make("conditions", column[0], (column[0], column[2]), slots, table, cells)
        )
    return sorted(out, key=lambda f: f.id)


def links(table: Table, seed: Seed, categories: CategorySet) -> list[Finding]:
    lit = literature(seed, categories)
    out: list[Finding] = []
    for column in columns_of(table, "link"):
        holders = table.holders(column)
        if not holders:
            continue
        targets = Counter(
            t for r in holders for t in table.targets.get((r, column), ())
        )
        spoke = table.spoke_here((column[0], column[1]))
        slots = {**about(lit, column), "n": len(holders), "m": len(spoke)}
        slots |= listed("to", targets, None)
        cells = ((r, column) for r in holders)
        out.append(
            make("links", column[0], (column[0], column[2]), slots, table, cells)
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
            "silent": len(silent),
            "spoke": len(spoke),
        }
        out.append(make("silences", topic, (topic, state), slots, table, ()))
    return sorted(out, key=lambda f: f.id)


def unanticipated(table: Table, seed: Seed, categories: CategorySet) -> list[Finding]:
    """Fills no category reads, per place. Sentences nothing read at all (``SessionState.gaps``) never reach the table
    and are not here."""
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
        out.append(make("unanticipated", topic, (topic, state), slots, table, ()))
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
            and table.cells.get((lone, c)) in HELD
            and not any(table.cells.get((r, c)) in HELD for r in holders)
        ]
        if not others:
            continue
        opposed = any(frozenset((column[2], c[2])) in opposed_pairs for c in others)
        slots = {**about(lit, column), "n": len(holders), "m": len(spoke)}
        slots |= listed("other", Counter(c[2] for c in others), lit)
        slots["opposed"] = int(opposed)
        slots |= shape(table, column, holders)
        cells = [*((r, column) for r in holders), *((lone, c) for c in others)]
        out.append(make("lone_dissent", column[0], column, slots, table, cells))
    return sorted(out, key=lambda f: f.id)


def uptake_per_work(table: Table, seed: Seed, categories: CategorySet) -> list[Finding]:
    lit = literature(seed, categories)
    works = sorted({w for k in lit.categories.values() for w in lit.works(k.id)})
    out: list[Finding] = []
    for work in works:
        cited = [k for k in lit.categories.values() if work in lit.works(k.id)]
        ids = {k.id for k in cited}
        places = {(k.topic, k.state) for k in cited}
        spoke = {r for place in places for r in table.spoke_here(place)}
        cells = [(r, c) for c in table.columns if c[2] in ids for r in table.holders(c)]
        slots: Slots = {
            "work": work,
            "categories": len(ids),
            "held": len({c[2] for _, c in cells}),
        }
        slots |= {"n": len({r for r, _ in cells}), "m": len(spoke)}
        out.append(make("uptake_per_work", "", (work,), slots, table, cells))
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
        slots = {**about(lit, column), "source": known.source}
        slots |= {"n": len(holders), "m": len(spoke)}
        slots |= shape(table, column, holders)
        cells = ((r, column) for r in holders)
        out.append(make("outside_literature", column[0], column, slots, table, cells))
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
_BY_KIND: dict[str, Kind] = {kind.__name__: kind for kind in KINDS} | {
    "viewpoints_not_separable": viewpoints
}


def all_findings(table: Table, seed: Seed, categories: CategorySet) -> list[Finding]:
    """Every kind's findings, in ``KINDS`` order."""
    return [found for kind in KINDS for found in kind(table, seed, categories)]


def recheck(
    finding: Finding, table: Table, seed: Seed, categories: CategorySet
) -> bool:
    """Whether running ``finding``'s kind on ``table`` gives ``finding`` again, field for field and type for type
    (every slot, cell, construction id and count: ``2.0`` is not ``2``, ``False`` is not ``0``). False for an unknown
    kind, and for a table holding a category the set does not (``UnknownCategory``). Any other error of the kind is
    raised: it is a fault, not a mismatch. ``bound`` is not compared: no kind sets it (``finding.Finding``)."""
    kind = _BY_KIND.get(finding.kind)
    if kind is None:
        return False
    try:
        again = kind(table, seed, categories)
    except UnknownCategory:  # the finding cannot have come from this table and set
        return False
    return any(_same(finding, made) for made in again)


def _strict(a: object, b: object) -> bool:
    """Equal and of one type, all the way down tuples."""
    if type(a) is not type(b):
        return False
    if isinstance(a, tuple) and isinstance(b, tuple):
        xs, ys = cast(tuple[object, ...], a), cast(tuple[object, ...], b)
        return len(xs) == len(ys) and all(_strict(x, y) for x, y in zip(xs, ys))
    return a == b


def _same(a: Finding, b: Finding) -> bool:
    slots = a.text_slots.keys() == b.text_slots.keys() and all(
        _strict(value, b.text_slots[key]) for key, value in a.text_slots.items()
    )
    fields = (a.id, a.kind, a.topic, a.constructions, a.contributions, a.cells)
    return slots and _strict(
        fields, (b.id, b.kind, b.topic, b.constructions, b.contributions, b.cells)
    )
