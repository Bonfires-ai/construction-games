"""Codes: the analysis's choices about each reading, each made by a picker among given options (``Picker``: the chat
model's, ``roles.ModelPicker``, or Jev's, ``roles.JevPicker``, by ``study analyse --picker``)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

__all__ = ["Picker"]


class Picker(Protocol):
    """Chooses one of ``options`` for ``text`` as ``question`` asks: the index chosen, or None when nothing was chosen
    or the call failed. It never raises a model's failure (``usage.CostLimit``, no failure of the model's, goes up)."""

    def pick(self, text: str, question: str, options: Sequence[str]) -> int | None: ...
