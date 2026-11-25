"""One finding record, and the helpers the kinds (``analysis.findings``) build its slots and cells with.

A ``Finding`` holds:

* ``text_slots``: category ids and labels, topic and state names, work ids, row ids and counts, never a person's
  words;
* ``cells``: the (row, column) of every cell its statement rests on;
* ``contributions``: their number;
* ``constructions``: the opaque ids of the constructions on those cells' receipts (the forms);
* ``argument_constructions``: apart, the opaque ids of the argument rows read inside those forms' slots (spec 2b);
* ``bound``: set by the group agent's harness (``agent.harness.bounded``), never by a kind, on a divide whose counts are
  bounds. It needs the sessions, which the table does not keep, so ``recheck`` does not compare it.

A construction's name can embed a slug of a form's first literal, and a batch form is mined from people's words. So
a finding never holds a name: each is ``construction_id(name)``, the first 12 hex digits of the sha256 of the name,
stable across runs. ``construction_names(table)`` maps the ids back to the names. That map is for the checker alone:
it is never shown to a model, put in a record, or logged.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from construction_games.analysis.literature import Literature
from construction_games.analysis.table import At, Column, Table

__all__ = ["Finding", "Slots", "construction_id", "construction_names"]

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
    bound: bool = False
    argument_constructions: tuple[str, ...] = ()


def construction_id(name: str) -> str:
    """The opaque id a finding holds for the construction ``name``."""
    return "cx-" + hashlib.sha256(name.encode("utf-8")).hexdigest()[:12]


def construction_names(table: Table) -> dict[str, str]:
    """The checker's map from each construction id to its name, over every name behind a cell of ``table``, by id.
    ``ValueError`` (a fixed sentence) when two names give one id: an id must name one construction."""
    out: dict[str, str] = {}
    for name in sorted({n for found in table.constructions.values() for n in found}):
        cid = construction_id(name)
        if out.setdefault(cid, name) != name:
            raise ValueError("two construction names share one id")
    return dict(sorted(out.items()))


def make(
    kind: str,
    topic: str,
    key: Sequence[str],
    slots: Slots,
    table: Table,
    cells: Iterable[At],
) -> Finding:
    """A finding with id ``kind:<key...>`` resting on ``cells`` (sorted, each once), with their constructions' ids and,
    apart, their argument rows' ids."""
    rest = tuple(sorted(set(cells)))
    ids = {construction_id(n) for at in rest for n in table.constructions.get(at, ())}
    argued = {
        construction_id(n)
        for at in rest
        for n in table.argument_constructions.get(at, ())
    }
    return Finding(
        ":".join((kind, *key)),
        kind,
        topic,
        slots,
        tuple(sorted(ids)),
        len(rest),
        rest,
        argument_constructions=tuple(sorted(argued)),
    )


def about(lit: Literature, column: Column) -> Slots:
    """A column's topic, state, category and label."""
    return {
        "topic": column[0],
        "state": column[1],
        "category": column[2],
        "label": lit.known(column[2]).label,
    }


def listed(prefix: str, counts: Counter[str], lit: Literature | None) -> Slots:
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


def shape(
    table: Table, column: Column, holders: Sequence[str], suffix: str = ""
) -> Slots:
    """The depth and breadth of a position column over its holders (the most any holder's cell has), when it is a
    position."""
    if column[1] != "position" or not holders:
        return {}
    shapes = [table.shapes[(row, column)] for row in holders]
    return {
        f"depth{suffix}": max(s.depth for s in shapes),
        f"breadth{suffix}": max(s.breadth for s in shapes),
    }


def children(table: Table, column: Column, rows: Sequence[str], state: str) -> list[At]:
    """The cells of state ``state`` under ``column``'s cells of ``rows``, by the graph's edges."""
    return [
        (e.row, e.child)
        for e in table.edges
        if e.parent == column and e.row in rows and e.child[1] == state
    ]


def parents(table: Table, column: Column, rows: Sequence[str]) -> list[At]:
    """The cells ``column``'s cells of ``rows`` sit under, by the graph's edges."""
    return [
        (e.row, e.parent) for e in table.edges if e.child == column and e.row in rows
    ]


def rows_per(cells: Iterable[At]) -> Counter[str]:
    """How many distinct rows hold each category among ``cells``."""
    return Counter(category for _, (_, _, category) in set(cells))


def columns_of(table: Table, state: str) -> list[Column]:
    return [column for column in table.columns if column[1] == state]
