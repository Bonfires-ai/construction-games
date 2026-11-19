"""Words as the analysis compares them: the lower-cased runs of letters and digits of a text, in order.

Anything else separates words or vanishes: spacing, a full stop, a comma, a hyphen ("takes-forever-to-ship" is four
words), an apostrophe ("agent's" is "agent" and "s"). Words are compared whole, so "his" never matches inside "this".

Two uses share this one rule:

* ``table`` takes two readings of one turn as rivals when one's words hold the other's (``within``);
* ``categories`` refuses a batch label that shares ``LABEL_RUN`` consecutive words with a text it was proposed from
  (``shares_run``).
"""

from __future__ import annotations

import re
from collections.abc import Sequence

__all__ = ["shares_run", "within", "words"]

_WORD = re.compile(r"[^\W_]+")


def words(text: str) -> tuple[str, ...]:
    """The lower-cased runs of letters and digits of ``text``, in order."""
    return tuple(_WORD.findall(text.lower()))


def _windows(found: Sequence[str], n: int) -> set[tuple[str, ...]]:
    return {tuple(found[at : at + n]) for at in range(len(found) - n + 1)}


def shares_run(a: Sequence[str], b: Sequence[str], n: int) -> bool:
    """Whether the word sequences ``a`` and ``b`` share a run of ``n`` (at least one) consecutive words."""
    if n < 1 or len(a) < n or len(b) < n:
        return False
    return not _windows(a, n).isdisjoint(_windows(b, n))


def within(a: Sequence[str], b: Sequence[str]) -> bool:
    """Whether the shorter of two word sequences (not empty) is a run of the longer, whole words in order."""
    short, long = (a, b) if len(a) <= len(b) else (b, a)
    return bool(short) and tuple(short) in _windows(long, len(short))
