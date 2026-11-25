"""The argument grammar: what the interview's one grammar reads inside a statement's words (spec 2a).

``grammar.json`` beside this module is a ``kernel-grammar/v1`` file named ``argument``, written by ``table`` from a short
table (``python -m construction_games.argument.table`` rewrites it). Every build of the interview's grammar installs it
into the fresh store through the kernel's door before any form is taught (``seed.build.build_grammar``).

Its rows call three tools of their own, in the interview's catalogue beside the seven state-change tools:
``statement(text)`` (the root), ``relation(kind, word, whole, head, text)`` (a connective) and ``mark(kind, word,
clause, scope, rest)`` (an operator). No argument row calls a state-change tool and no form calls one of these three, so
a form's steps and an argument's steps can never be taken for each other.

* ``STATEMENT_ROOT`` is the id of the file's one root, the statement root (``{s:clause}``, the lowest score in the
  file, so any form with a literal of its own is preferred to it). There is no root for a statement before a final
  mark: the kernel reads a text again without its final marks when no root reads it with them, and there a form is
  preferred to the statement root (spec 2a, amended 2026-11-25). So a statement ending in a mark is read twice.
* A connective is a clause filler with a head slot ``h`` and a dependent slot ``d``; an operator a clause filler with
  the slots ``a`` (before its word) and ``b`` (after it). Every filler refers to its own whole span, so a slot holds the
  same words whoever fills it. A missing piece is written ``-``.

``families(rows)`` gives each row's family, its kind and its word (spec 2d: the rows of one connective or one operator
in each of their shapes and positions are one family), read from the file's own rows, so any file works alike.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import cast

from memory_kernel.runtime.grammar import GrammarFile, parse_grammar

#: the argument grammar's tools (none of them changes a state)
ARGUMENT_TOOLS = frozenset({"statement", "relation", "mark"})
#: what a ``relation`` step's ``kind`` names
RELATIONS = ("reason", "condition", "objection", "example")
#: what a ``mark`` step's ``kind`` names
MARKS = ("negation", "modal", "hedge")
#: the one root every argument read goes through
STATEMENT_ROOT = "arg.statement"
#: the file every build installs
GRAMMAR_FILE = Path(__file__).with_name("grammar.json")
#: a row's family: its kind and its word, lowercased (``families``)
Family = tuple[str, str]


def load() -> GrammarFile:
    """The shipped argument grammar, parsed by the kernel (``GrammarError`` when the file is not ``kernel-grammar/v1``;
    its rows are checked by ``install``)."""
    return parse_grammar(GRAMMAR_FILE.read_bytes(), "argument/grammar.json")


def families(rows: Iterable[Mapping[str, object]]) -> dict[str, Family]:
    """The family of each row of an argument grammar file (``GrammarFile.rows``, as written) whose meaning calls
    ``relation`` or ``mark``: its id -> (kind, word), the constants the meaning binds that call's kind and word to
    (``["const", "?k", "reason"]``, ``["const", "?w", "because"]``), lowercased. A row that makes no such call (the
    statement root), or does not bind both to a constant, has none."""
    found: dict[str, Family] = {}
    for row in rows:
        ident, meaning = row.get("id"), row.get("meaning")
        if not isinstance(ident, str) or not isinstance(meaning, list):
            continue
        preds = [
            cast(list[object], p)
            for p in cast(list[object], meaning)
            if isinstance(p, list)
        ]
        bound: dict[object, str] = {}
        for p in preds:
            if len(p) == 3 and p[0] == "const" and isinstance(p[2], str):
                bound[p[1]] = p[2]
        call = next((p for p in preds if len(p) >= 4 and p[0] in ("relation", "mark")), None)  # fmt: skip
        if call is None:
            continue
        kind, word = bound.get(call[2]), bound.get(call[3])
        if kind is not None and word is not None:
            found[ident] = (kind.lower(), word.lower())
    return found


__all__ = [
    "ARGUMENT_TOOLS",
    "GRAMMAR_FILE",
    "MARKS",
    "RELATIONS",
    "STATEMENT_ROOT",
    "Family",
    "families",
    "load",
]
