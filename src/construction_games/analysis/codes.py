"""Codes: the analysis's choices about each reading the table tallies (``table.cell_entries``: the reading that stands
for each counted statement), each made by a picker among given options (``Picker``: the chat model's,
``roles.ModelPicker``, or Jev's, ``roles.JevPicker``, by ``study analyse --picker``).

``code`` makes one reading's code. When no category reads it (``categories.categorise``), its category is picked among
the categories of its topic and state (``options``: a seed category offered as its label and claim, a grown one as its
label) and "none of these" (``NONE_OF_THESE``), the last. A pick of a category is the reading's category from then on
(``categorise``'s last step); "none of these" leaves it to the category proposer. Then, for every reading, its
sentiment: the person's stance toward the topic in that statement, picked among exactly ``SENTIMENTS``. Every option
list goes in one pick, however long. A failed pick keeps no code, so the next analysis picks for that reading again
(``study analyse`` counts it as work).

Where a code lives: ``codes.json`` (``CODES``) under the private data directory, written whole and atomically
(``save_codes``), keyed by what identifies a reading across runs (``key``: its session, the turn it reads, its state
and a digest of its words) -> its category id (null when none was picked: "none of these", or a category already read
it) and its sentiment. A reading already coded is never sent again; a reading that no longer stands is simply not
looked up. Nothing is logged to a session.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, cast

from construction_games.analysis.categories import CategorySet
from construction_games.growth.versions import write_atomically
from construction_games.interview.state import Fill
from construction_games.seed.model import Seed

__all__ = [
    "CODES",
    "NONE_OF_THESE",
    "SENTIMENTS",
    "Code",
    "Coded",
    "Picker",
    "code",
    "key",
    "load_codes",
    "options",
    "save_codes",
]

#: the codes' file under the data directory
CODES = "codes.json"
#: the sentiments a reading is coded with: the person's stance toward the topic in that statement
SENTIMENTS = ("in favour", "critical", "mixed", "neutral")
#: the last option of every category pick
NONE_OF_THESE = "none of these"
#: what each pick asks
CATEGORY_QUESTION = "This text is a {state} a person stated about {topic}. Which category holds what it says?"
SENTIMENT_QUESTION = "What is the person's stance toward {topic} in this statement?"


class Picker(Protocol):
    """Chooses one of ``options`` for ``text`` as ``question`` asks: the index chosen, or None when nothing was chosen
    or the call failed. It never raises a model's failure (``usage.CostLimit``, no failure of the model's, goes up)."""

    def pick(self, text: str, question: str, options: Sequence[str]) -> int | None: ...


@dataclass(frozen=True)
class Code:
    """One reading's code: the category picked for it (None: "none of these", or none was asked) and its sentiment."""

    category: str | None
    sentiment: str


@dataclass
class Coded:
    """What one analysis coded, as counts: readings picked into a seed category, a grown one and "none of these",
    picks that failed, and the sentiments chosen."""

    seed: int = 0
    grown: int = 0
    none: int = 0
    failed: int = 0
    sentiments: Counter[str] = field(default_factory=Counter[str])


def key(session: str, fill: Fill) -> str:
    """What identifies the reading ``fill`` of ``session`` across runs: the session, the turn it reads, its state and
    the first 16 hex digits of the sha256 of its words."""
    digest = hashlib.sha256(fill.text.encode("utf-8")).hexdigest()[:16]
    return f"{session}|{fill.turn}|{fill.state}|{digest}"


def options(
    categories: CategorySet, seed: Seed, topic: str, state: str
) -> list[tuple[str | None, str]]:
    """The category pick's options for a reading of ``state`` on ``topic``, each with the id it stands for: the set's
    categories of that topic and state in order (a seed one as "label: claim", a grown one as its label), then
    "none of these" (no id)."""
    claims = {c.id: c.claim for c in seed.categories}
    held = [
        (c.id, f"{c.label}: {claims[c.id]}" if c.id in claims else c.label)
        for c in categories.categories
        if (c.topic, c.state) == (topic, state)
    ]
    return [*held, (None, NONE_OF_THESE)]


def code(
    text: str,
    topic: str,
    state: str,
    choices: Sequence[tuple[str | None, str]] | None,
    picker: Picker,
) -> Code | None:
    """The code of a reading whose words are ``text``: its category picked among ``choices`` (``options``; None when a
    category already reads it: no category pick), then its sentiment among ``SENTIMENTS``; None at the first pick that
    fails or names no option."""
    category: str | None = None
    if choices is not None:
        question = CATEGORY_QUESTION.format(state=state, topic=topic)
        at = picker.pick(text, question, [option for _, option in choices])
        if at is None or not 0 <= at < len(choices):
            return None
        category = choices[at][0]
    at = picker.pick(text, SENTIMENT_QUESTION.format(topic=topic), list(SENTIMENTS))
    if at is None or not 0 <= at < len(SENTIMENTS):
        return None
    return Code(category, SENTIMENTS[at])


def load_codes(data_dir: Path) -> dict[str, Code]:
    """The codes under ``data_dir`` (none when it holds no ``CODES``)."""
    path = Path(data_dir) / CODES
    if not path.exists():
        return {}
    raw = cast(dict[str, dict[str, Any]], json.loads(path.read_text(encoding="utf-8")))
    return {at: Code(c["category"], c["sentiment"]) for at, c in raw.items()}


def save_codes(data_dir: Path, codes: dict[str, Code]) -> None:
    """Write ``codes`` as ``data_dir/codes.json``, whole and atomically."""
    path = Path(data_dir) / CODES
    path.parent.mkdir(parents=True, exist_ok=True)
    held = {
        at: {"category": c.category, "sentiment": c.sentiment}
        for at, c in sorted(codes.items())
    }
    write_atomically(path, json.dumps(held, ensure_ascii=False, indent=1) + "\n")
