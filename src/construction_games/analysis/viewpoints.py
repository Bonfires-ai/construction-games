"""Viewpoints by this plan's rule: people compared over the places both filled, grouped by average linkage, or reported
as not separable when too few places are shared.

The comparison counts places (``table``'s word for a (topic, state)), not columns, as the spec reads "agree on a
column" (agreeing means holding the same category there). For two people and a place both filled:

* an **agreement** when they hold a common category there;
* a **disagreement** when one holds a category and the other one that the opposition relation pairs with it
  (``findings.oppositions``: data, never inferred here);
* both, or neither, are possible in one place.

``similarity = (agreements - disagreements) / shared``, where ``shared`` is the number of places both filled (0 when
they share none), as an exact fraction. "Hold" means a held cell (``table.HELD``), so an objection raised is held.

* **Separable** unless more than half the pairs share fewer than ``MIN_SHARED`` places.
* **Clustering.** Each person starts as a cluster. The two clusters with the highest average similarity over their
  members' pairs merge, while that average is at least ``CUT``: a cut below 0.34.
* **Ties.** Every cluster is a sorted tuple of row ids, and the pair of clusters that sorts first wins, so ties
  break by sorted row id. The result is the same whatever order the rows come in.
"""

from __future__ import annotations

from collections.abc import Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from fractions import Fraction

from construction_games.analysis.table import HELD, Place, Table

__all__ = ["CUT", "MIN_SHARED", "Pair", "clusters", "pairs", "people", "separable"]

#: clusters merge while their average similarity is at least this
CUT = Fraction(34, 100)
#: a pair sharing fewer places than this is sparse
MIN_SHARED = 5


@dataclass(frozen=True)
class Pair:
    """Two people (``a`` < ``b``), the places both filled, and how many of those they agree and disagree on."""

    a: str
    b: str
    shared: int
    agree: int
    disagree: int

    @property
    def similarity(self) -> Fraction:
        if not self.shared:
            return Fraction(0)
        return Fraction(self.agree - self.disagree, self.shared)


def _held(table: Table) -> dict[str, dict[Place, frozenset[str]]]:
    """For each person, each place they filled and the categories they hold there (possibly none)."""
    out: dict[str, dict[Place, set[str]]] = {row: {} for row in table.people()}
    for place, rows in table.spoke.items():
        for row in rows:
            if row in out:
                out[row][place] = set()
    for (row, (topic, state, category)), cell in table.cells.items():
        if row in out and cell in HELD:
            out[row][(topic, state)].add(category)
    return {
        row: {place: frozenset(held) for place, held in places.items()}
        for row, places in out.items()
    }


def people(table: Table) -> list[str]:
    """The persons who filled at least one place, sorted: the people viewpoints are made of."""
    return [row for row, places in _held(table).items() if places]


def pairs(table: Table, opposed: AbstractSet[frozenset[str]]) -> list[Pair]:
    """Every pair of ``people(table)``, sorted, with its places shared, agreements and disagreements (``opposed``: the
    pairs of category ids the opposition relation holds)."""
    held = _held(table)
    rows = [row for row in sorted(held) if held[row]]
    out: list[Pair] = []
    for i, a in enumerate(rows):
        for b in rows[i + 1 :]:
            shared = sorted(set(held[a]) & set(held[b]))
            agree = sum(1 for place in shared if held[a][place] & held[b][place])
            disagree = sum(
                1
                for place in shared
                if any(
                    frozenset((x, y)) in opposed
                    for x in held[a][place]
                    for y in held[b][place]
                )
            )
            out.append(Pair(a, b, len(shared), agree, disagree))
    return out


def separable(found: Sequence[Pair]) -> bool:
    """False when more than half of the pairs share fewer than ``MIN_SHARED`` places."""
    sparse = sum(1 for pair in found if pair.shared < MIN_SHARED)
    return not 2 * sparse > len(found)


def clusters(found: Sequence[Pair]) -> list[tuple[str, ...]]:
    """The clusters of the people in ``found`` (see the module docstring), each a sorted tuple of row ids, sorted."""
    similarity: dict[frozenset[str], Fraction] = {
        frozenset((pair.a, pair.b)): pair.similarity for pair in found
    }
    groups: list[tuple[str, ...]] = sorted(
        {(row,) for pair in found for row in (pair.a, pair.b)}
    )
    while len(groups) > 1:
        best: tuple[Fraction, tuple[str, ...], tuple[str, ...]] | None = None
        for i, x in enumerate(groups):
            for y in groups[i + 1 :]:
                total = sum(
                    (similarity[frozenset((a, b))] for a in x for b in y), Fraction(0)
                )
                link = total / (len(x) * len(y))
                if best is None or (-link, x, y) < (-best[0], best[1], best[2]):
                    best = (link, x, y)
        assert best is not None  # two groups or more
        link, x, y = best
        if link < CUT:
            break
        groups = sorted([g for g in groups if g not in (x, y)] + [tuple(sorted(x + y))])
    return groups
