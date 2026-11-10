#!/usr/bin/env python3
"""Find result numbers typed by hand in the paper instead of coming from a macro in ``paper/numbers.tex``.

    python scripts/check_numbers.py [--paper paper] [--strict]

Scans ``main.tex`` and every ``.tex`` file under ``sections/`` in the paper directory. Report mode (default) prints
``file:line: text`` for each hit, then a count, and exits 0. ``--strict`` prints the same and exits 1 if there is any hit.

The rule, exactly:

1. LaTeX comments are removed first: from the first ``%`` not preceded by an odd number of backslashes to the end of
   the line (so ``\\%`` is an escaped percent sign, not a comment).
2. A percentage hit is a digit sequence, with optional ``.`` or ``,`` groups of digits (``86``, ``84.03``, ``1,294``),
   immediately followed by ``\\%`` (optionally with ``\\,`` or ``~`` between them).
3. A dollar hit is ``\\$`` or ``USD`` followed by optional spaces, ``~`` or ``\\,`` and then a digit sequence as in rule 2.
4. Everything else is ignored. Numbers produced by a macro never match, because a macro name has no digits and the
   value lives in ``numbers.tex``, which is not scanned.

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
NUM = r"\d+(?:[.,]\d+)*"
HAND_TYPED = re.compile(rf"{NUM}(?:\\,|~)?\\%|(?:\\\$|USD)(?:\s|~|\\,)*{NUM}")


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
