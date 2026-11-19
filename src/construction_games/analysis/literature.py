"""What the findings know of the seed and the category set, and the opposition relation built from it.

``literature(seed, categories)`` is the only place that reads the seed's shape, so a seed change touches this one
function. Of each category it reads only the id, topic, state, source, label and the works it cites (a seed category
cites its ``work``, a batch category none), and of the seed which pairs it declares opposed.

Opposition is data, never inferred, and is kept as a relation over category nodes outside the group graph
(``table.Table.edges``), so the graph stays acyclic. Three sources:

1. **seed**: the pairs the seed declares. A pair is cited when either side declares it cited, else inferred.
2. **objection**: a person's objection fill categorised O, under their position categorised P. It gives (O, P),
   with the persons who raised it, read from the graph's position-to-objection edges (a work row's are left out).
3. **model**: pairs a model proposes for batch categories, marked as model-proposed. None exist yet (Task 11 stores
   no oppositions), so ``model_proposed`` is the single seam for them.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from construction_games.analysis.categories import CategorySet
from construction_games.analysis.category_grammar import Source
from construction_games.analysis.table import Table
from construction_games.seed.model import Seed

__all__ = [
    "Known",
    "Literature",
    "Opposition",
    "OppositionSource",
    "UnknownCategory",
    "literature",
    "model_proposed",
    "oppositions",
    "paired",
]

OppositionSource = Literal["seed", "objection", "model"]


@dataclass(frozen=True)
class Known:
    """A category as the findings know it."""

    id: str
    topic: str
    state: str
    source: Source
    label: str
    works: tuple[str, ...]


@dataclass(frozen=True)
class Literature:
    """The categories by id, and the opposed pairs the seed declares (each a sorted pair of ids) with their mark."""

    categories: dict[str, Known]
    declared: dict[tuple[str, str], str]

    def known(self, category: str) -> Known:
        """The category ``category``. ``UnknownCategory`` when the category set does not hold it."""
        found = self.categories.get(category)
        if found is None:
            raise UnknownCategory(
                f"a cell's category {category} is not in the category set"
            )
        return found


class UnknownCategory(ValueError):
    """A cell's category is not in the category set the findings were given: the table and the set do not match."""


def literature(seed: Seed, categories: CategorySet) -> Literature:
    """What the findings read of ``seed`` and ``categories`` (see the module docstring)."""
    works = {c.id: (c.work,) for c in seed.categories}
    known = {
        c.id: Known(c.id, c.topic, c.state, c.source, c.label, works.get(c.id, ()))
        for c in categories.categories
    }
    declared: dict[tuple[str, str], str] = {}
    for c in seed.categories:
        for other in c.opposes:
            a, b = sorted((c.id, other))
            if declared.get((a, b)) != "cited":
                declared[(a, b)] = c.opposition or "inferred"
    return Literature(known, dict(sorted(declared.items())))


@dataclass(frozen=True)
class Opposition:
    """Two categories set against each other.

    For ``seed`` and ``model`` pairs, ``a`` < ``b``. For ``objection``, ``a`` is the objection raised against the
    position ``b``, and ``rows`` are the rows that raised it. ``mark`` is cited or inferred (seed), ``model-proposed``
    (model), or empty (objection)."""

    a: str
    b: str
    source: OppositionSource
    mark: str
    rows: tuple[str, ...] = ()


def model_proposed(categories: CategorySet) -> list[Opposition]:
    """The seam for the third source: pairs a model proposes for batch categories, each marked ``model-proposed``.
    None are stored yet."""
    del categories
    return []


def oppositions(table: Table, seed: Seed, categories: CategorySet) -> list[Opposition]:
    """The opposition relation: the seed's pairs, then the objection pairs, then the model's, each part sorted."""
    lit = literature(seed, categories)
    out = [Opposition(a, b, "seed", mark) for (a, b), mark in lit.declared.items()]
    raised: dict[tuple[str, str], set[str]] = {}
    for edge in table.edges:
        if edge.child[1] == "objection" and table.kind.get(edge.row) == "person":
            raised.setdefault((edge.child[2], edge.parent[2]), set()).add(edge.row)
    out += [
        Opposition(o, p, "objection", "", tuple(sorted(rows)))
        for (o, p), rows in sorted(raised.items())
    ]
    return out + sorted(model_proposed(categories), key=lambda o: (o.a, o.b))


def paired(relation: Iterable[Opposition]) -> set[frozenset[str]]:
    """The relation's pairs of category ids, unordered."""
    return {frozenset((o.a, o.b)) for o in relation}
