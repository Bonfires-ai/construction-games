"""Words as the analysis compares them: the runs of letters and digits of a text, in order, after NFKC normalisation
and case folding (so a fullwidth letter, a ligature, an accent written as a combining mark, or "ß" against "ss",
compare as the plain form).

Anything else separates words or vanishes: spacing, a full stop, a comma, a hyphen ("takes-forever-to-ship" is four
words), an apostrophe ("agent's" is "agent" and "s"; so a contraction counts as two words, and a three-word label
holding one can be refused as four, which errs on the side of privacy). Words are compared whole, so "his" never
matches inside "this".

Use: ``categories`` refuses a batch label that shares ``LABEL_RUN`` consecutive words with a text it was proposed
from (``shares_run``).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence

__all__ = ["shares_run", "words"]

_WORD = re.compile(r"[^\W_]+")


def words(text: str) -> tuple[str, ...]:
    """The runs of letters and digits of ``text``, NFKC-normalised and case-folded first, in order."""
    return tuple(_WORD.findall(unicodedata.normalize("NFKC", text).casefold()))


def _windows(found: Sequence[str], n: int) -> set[tuple[str, ...]]:
    return {tuple(found[at : at + n]) for at in range(len(found) - n + 1)}


def shares_run(a: Sequence[str], b: Sequence[str], n: int) -> bool:
    """Whether the word sequences ``a`` and ``b`` share a run of ``n`` (at least one) consecutive words."""
    if n < 1 or len(a) < n or len(b) < n:
        return False
    return not _windows(a, n).isdisjoint(_windows(b, n))
