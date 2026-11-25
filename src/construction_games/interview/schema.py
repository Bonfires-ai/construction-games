"""The states a person's view on a topic can have, which state opens which, and the catalogue of the seven
state-change tools that constructions call.

``catalogue.json`` also holds the argument grammar's three tools (``statement``, ``relation``, ``mark``: they change no
state, and no form calls them). ``load_catalogue`` gives the seven, what a form may call; ``load_runtime_catalogue`` gives
the whole file, what a runtime registers."""

from __future__ import annotations

from dataclasses import replace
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


def load_runtime_catalogue() -> Catalogue:
    """Every tool of ``catalogue.json`` beside this module, parsed by the kernel: the seven state-change tools and the
    argument grammar's three. The interview's runtime registers them all (``seed.build``)."""
    return _load(Path(__file__).with_name("catalogue.json"))


def load_catalogue() -> Catalogue:
    """The seven state-change tools of ``catalogue.json`` (the tools of ``TOOL_STATE``): what a form's steps may call.
    The argument grammar's tools are left out; the file's hash is the whole file's."""
    whole = load_runtime_catalogue()
    return replace(whole, tools=tuple(t for t in whole.tools if t.name in TOOL_STATE))
