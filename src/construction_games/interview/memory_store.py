"""What a grammar that lives in this process only runs on: a store writer that persists nothing and the memory reader of
an empty graph.

The kernel's ``ConstructionStore`` keeps its rows in its own memory and calls the writer only to persist live rows, so
over ``InProcessWriter`` the store is in memory and nothing is written to disk."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from memory_kernel.runtime.constructions import Standing


class InProcessWriter:
    """A store writer (the kernel's ``NarrowWriter``) that keeps nothing: the store opens empty and its rows live in
    this process's store only. Its counter calls (``add_uses``, ``add_choices``) store nothing and return no standing,
    so the store adds the counts to its own rows in memory (a row with no choices keeps no ``won`` or ``lost``)."""

    def phrases(self) -> list[Any]:
        return []

    def update(self, *, puts: Any = (), removes: Any = (), confirmed: Any = ()) -> None:
        pass

    def add_uses(self, deltas: Mapping[str, tuple[int, int, int]]) -> dict[str, Any]:
        return {}

    def add_choices(self, deltas: Mapping[str, tuple[int, int]]) -> dict[str, Standing]:
        """The writer protocol's choice counters (``ConstructionStore.record_choices``): nothing is stored, and the
        empty answer leaves the counting to the store, as for ``add_uses``."""
        return {}


class NoGraph:
    """The memory reader of an empty graph: every query answers no rows."""

    async def rows(
        self, cypher: str, params: Mapping[str, Any]
    ) -> list[dict[str, Any]]:
        return []
