"""Demo-side workarounds for defects in the memory-kernel runtime (pinned at 2.0.1).

Every shim here answers one row of ``docs/findings/07-kernel-ledger.md`` and has a ``*_still_needed`` test that fails
once the kernel no longer has the defect; a shim is deleted in the commit that moves the pin past its fix.
"""

from __future__ import annotations

import json

import pyfcg

#: shim name -> the ledger row it works around
SHIMS: dict[str, str] = {"unmark_term_filler": "K1"}


def unmark_term_filler(cxn: pyfcg.Construction, term: str) -> pyfcg.Construction:
    """K1: the kernel compiles a one-word filler as the verb-marked form ``⟪term⟫``, which never matches a word in a
    sentence. Rewrite the filler's one ``#form`` sequence pattern to the lowercased term, quoted, and return the
    construction (changed in place; its name is kept)."""
    pattern = json.dumps(term.lower(), ensure_ascii=False)
    rewritten = 0
    for unit in cxn.conditional_pole:
        for element in unit:
            sequences = element.get("#form") if isinstance(element, dict) else None
            for sequence in sequences or []:
                if sequence and sequence[0] == "sequence":
                    sequence[1] = pattern
                    rewritten += 1
    if rewritten != 1:
        raise ValueError(
            f"expected one #form sequence in the filler for {term!r}, found {rewritten}"
        )
    return cxn
