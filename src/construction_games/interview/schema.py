"""The states a person's view on a topic can have, which state opens which, and the catalogue of the seven
state-change tools that constructions call."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from memory_kernel.runtime.catalogue import Catalogue, load_catalogue as _load

TOPICS = ("ethereum", "decentralization", "cosmolocalism")
STATES = ("meaning", "position", "reason", "objection", "example", "condition", "link")
PARENT: dict[str, str | None] = {
    "meaning": None,
    "position": "meaning",
    "reason": "position",
    "objection": "position",
    "condition": "position",
    "link": "position",
    "example": "reason",
}
TOOL_STATE = {
    "mean": "meaning",
    "hold": "position",
    "ground": "reason",
    "object": "objection",
    "exemplify": "example",
    "qualify": "condition",
    "link": "link",
}
Status = Literal[
    "not_asked",
    "open",
    "asked_empty",
    "proposed",
    "confirmed",
    "declined",
    "withdrawn",
    "reopened",
]


def load_catalogue() -> Catalogue:
    """The seven tools, parsed by the kernel from ``catalogue.json`` beside this module."""
    return _load(Path(__file__).with_name("catalogue.json"))
