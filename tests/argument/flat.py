"""The flat argument grammar, ``fixtures/flat-grammar.json``: the shipped table's rows with every connective at one
score (``FLAT_SCORE``), so no score orders "because" and the comma-led "but", and the table's examples but those the
flat order reads otherwise (``LEFT_OUT``). ``tests/seed/test_build.py``'s entrench test builds with it: before any
choice "because" is read outermost, after five choices of the comma-led "but" over it "but" is.

``python -m tests.argument.flat`` rewrites the fixture from ``construction_games.argument.table``;
``tests/argument/test_grammar.py`` checks that the fixture is what ``document()`` writes. Every sentence is made up."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from construction_games.argument import table

#: the fixture this module writes
FLAT_FILE = Path(__file__).with_name("fixtures") / "flat-grammar.json"
#: the one score of every connective (``cx.*``) row: the bottom of the table's connective range
FLAT_SCORE = 0.65
#: the table's examples the flat order does not read as the table states: with "because" and the comma-led "but" at
#: one score, "because" is read outermost (the install door named this one, and only this one, when every example was
#: tried under the flat scores)
LEFT_OUT = ("I trust it because the code is open, but the fees are too high.",)


def document() -> dict[str, Any]:
    """The flat grammar: ``table.document()`` with every ``cx.*`` row at ``FLAT_SCORE`` and the ``LEFT_OUT``
    examples dropped, everything else as the table writes it."""
    doc = table.document()
    return {
        **doc,
        "rows": [
            {**row, "score": FLAT_SCORE} if row["id"].startswith("cx.") else row
            for row in doc["rows"]
        ],
        "examples": [e for e in doc["examples"] if e["text"] not in LEFT_OUT],
    }


def write(path: Path = FLAT_FILE) -> None:
    """Write the flat grammar to ``path`` in the table's own format (``table.text``), UTF-8."""
    path.write_text(table.text(document()), encoding="utf-8")


if __name__ == "__main__":
    write()
