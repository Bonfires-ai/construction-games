"""What a grammar that lives in this process only runs on: a store writer that persists nothing and the memory reader of
an empty graph.

The kernel's ``ConstructionStore`` keeps its rows in its own memory and calls the writer only to persist live rows, so
over ``InProcessWriter`` the store is in memory and nothing is written to disk."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


class InProcessWriter:
    """A store writer (the kernel's ``NarrowWriter``) that keeps nothing: the store opens empty and its rows live in
    this process's store only."""

    def phrases(self) -> list[Any]:
        return []

    def update(self, *, puts: Any = (), removes: Any = (), confirmed: Any = ()) -> None:
        pass

    def add_uses(self, deltas: Mapping[str, tuple[int, int, int]]) -> dict[str, Any]:
        return {}


class NoGraph:
    """The memory reader of an empty graph: every query answers no rows."""

    async def rows(
        self, cypher: str, params: Mapping[str, Any]
    ) -> list[dict[str, Any]]:
        return []
