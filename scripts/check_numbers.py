#!/usr/bin/env python3
"""Find result numbers typed by hand in the paper instead of coming from a macro in ``paper/numbers.tex``.

    python scripts/check_numbers.py [--paper paper] [--strict]

Scans ``main.tex`` and every ``.tex`` file under ``sections/`` in the paper directory. Report mode (default) prints
``file:line: text`` for each hit, then a count, and exits 0. ``--strict`` prints the same and exits 1 if there is any hit.

The rule, exactly:

1. LaTeX comments are removed first: from the first ``%`` not preceded by an odd number of backslashes to the end of
   the line (so ``\\%`` is an escaped percent sign, not a comment).
2. A number is a digit sequence with optional ``.`` or ``,`` groups of digits (``86``, ``84.03``, ``1,294``,
   ``1,294.50``), always taken whole.
3. A percentage hit is a number followed by ``\\%``, either at once or after one ``\\,``, ``~``, ``\\ `` or run of
   spaces (``86\\%``, ``86 \\%``, ``86\\ \\%``). A range written ``A--B``, ``A-B`` or ``A–B`` before the ``\\%``
   (``85.5--86.5\\%``) is one hit holding both numbers, so the first number is flagged too.
4. A dollar hit is ``\\$`` or ``USD`` followed by optional spaces, ``~`` or ``\\,`` and then a number. Further numbers
   joined to it by ``--``, ``-``, ``–``, `` and ``, `` to `` or `` or `` (each optionally with its own ``\\$`` or
   ``USD``) belong to the same hit (``USD 0.88 and 1.77``, ``\\$5--\\$7``), unless such a number is itself followed by
   ``\\%``: then the dollar hit stops before the joiner and the percentage is its own hit (rule 3). A joined number
   that is not an amount (``USD 5 and 3 runs``) is flagged with it: a false positive, never a missed number.
5. Everything else is ignored. Numbers produced by a macro never match, because a macro name has no digits and the
   value lives in ``numbers.tex``, which is not scanned.

The count is of hits: a range or a joined list of amounts is one hit, listed with all of its numbers.

There is no allow-list: a percentage or amount that is not a result (a threshold, a price quoted from a source) is
flagged too. A false positive costs nothing in report mode; in strict mode, turn it into a macro in a results file.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
#: a number, matched atomically so that no rule can take part of one (rule 2)
NUM = r"(?>\d+(?:[.,]\d+)*)"
#: what may stand between a number and its percent sign (rule 3)
PCT_GAP = r"(?:\\,|~|\\ | +)?"
#: a range's dash, with optional spaces around it (rules 3 and 4)
DASH = r"\s*(?:--|–|-)\s*"
PERCENT = rf"{NUM}(?:{DASH}{NUM})?{PCT_GAP}\\%"
CURRENCY = r"(?:\\\$|USD)(?:\s|~|\\,)*"
#: a further amount joined to a dollar hit (rule 4), not taken when it is a percentage
JOINED = rf"(?:{DASH}|\s+(?:and|to|or)\s+)(?:{CURRENCY})?{NUM}(?!{PCT_GAP}\\%)"
HAND_TYPED = re.compile(rf"{PERCENT}|{CURRENCY}{NUM}(?:{JOINED})*")


@dataclass(frozen=True)
class Hit:
    path: Path
    line: int
    text: str


def strip_comment(line: str) -> str:
    for i, ch in enumerate(line):
        if ch == "%":
            slashes = len(line[:i]) - len(line[:i].rstrip("\\"))
            if slashes % 2 == 0:
                return line[:i]
    return line


def find_hand_typed(paper: Path) -> list[Hit]:
    files = [paper / "main.tex", *sorted((paper / "sections").glob("**/*.tex"))]
    hits = []
    for file in files:
        if not file.is_file():
            continue
        for n, line in enumerate(file.read_text().splitlines(), start=1):
            hits += [Hit(file, n, m.group(0)) for m in HAND_TYPED.finditer(strip_comment(line))]
    return hits


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--paper", type=Path, default=REPO_ROOT / "paper")
    ap.add_argument("--strict", action="store_true", help="exit 1 if any hand-typed number is found")
    args = ap.parse_args(argv)
    hits = find_hand_typed(args.paper)
    for h in hits:
        print(f"{h.path.relative_to(args.paper) if h.path.is_relative_to(args.paper) else h.path}:{h.line}: {h.text}")
    print(f"{len(hits)} hand-typed number(s)")
    return 1 if (args.strict and hits) else 0


if __name__ == "__main__":
    sys.exit(main())
