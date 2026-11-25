"""The argument grammar as a short table, and the script that writes it: ``python -m construction_games.argument.table``
rewrites ``grammar.json`` from ``rows()`` and ``examples()``. Nothing here touches an engine.

The rows (spec 2a; the package docstring gives the tools and the slot names):

* the statement root (``ROOTS``: one, ``{s:clause}``), which calls ``statement(s)``. Score ``STATEMENT_SCORE``, the
  lowest in the file. No root reads a statement before a final mark: the kernel's own second read without the mark
  does that, and there a form is preferred to the statement root.
* the connectives (``CONNECTIVES``: word, kind, shape, score), clause fillers that call ``relation(kind, word, whole,
  head, text)``: ``whole`` is the filler's own span, ``head`` the clause the connective attaches to (``h``) and
  ``text`` its dependent clause (``d``). The shapes: ``mid`` "{h} because {d}", ``front`` "because {d}, {h}",
  ``left`` "{d}, so {h}" (the clause before "so" is the dependent) and ``bare`` "because {d}" (no head: ``-``). The
  ``word`` a step names is the row's literal without its commas.
* the operators (``OPERATORS``: word, kind), clause fillers that call ``mark(kind, word, clause, scope, rest)`` in three
  positions each: ``mid`` "{a} not {b}" (scope ``b``, rest ``a``), ``initial`` "not {b}" (scope ``b``, rest ``-``)
  and ``final`` "{a} not" (scope ``a``, rest ``-``). ``clause`` is the filler's own span. The ``word`` a step names
  is the row's word lowercased ("i think"): the engine reads a meaning's text in lowercase, so the file states it so.

The scores state the order the spike found: the comma-led "but" highest, then the other connectives, then the
operators, all above the generated clause filler's neutral 0.5 (a filler above it is tried before leaving a clause
whole); the statement root far below every form. The install door stores every row as one kind, so among rows of
one score the one with more literal characters loads later and wins.

The examples (``EXAMPLES``) are made-up sentences and the steps their FIRST reading gives under the file's own scores,
on the file alone: the spike's 24 controls and the nesting sentences this order reads right at first sight. They were
recorded from the engine once and reviewed by hand against the controls' annotations; a sentence that needs a pick (the
same two connectives nested the other way, one connective used twice) is not an example.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from construction_games.argument import GRAMMAR_FILE, STATEMENT_ROOT

SCHEMA = "kernel-grammar/v1"
NAME = "argument"

STATEMENT_SCORE = 0.2
COMMA_BUT_SCORE = 0.75
CONNECTIVE_SCORE = 0.7
OPERATOR_SCORE = 0.6

#: the statement roots' ids: one, ``STATEMENT_ROOT``
ROOTS: tuple[str, ...] = (STATEMENT_ROOT,)

#: the connectives: (the word as the form writes it, the relation kind, the shape, the score)
CONNECTIVES: tuple[tuple[str, str, str, float], ...] = (
    ("because", "reason", "mid", CONNECTIVE_SCORE),
    ("because", "reason", "front", CONNECTIVE_SCORE),
    ("because", "reason", "bare", CONNECTIVE_SCORE),
    ("since", "reason", "mid", CONNECTIVE_SCORE),
    ("since", "reason", "front", CONNECTIVE_SCORE),
    (", so", "reason", "left", CONNECTIVE_SCORE),
    ("the reason is", "reason", "bare", CONNECTIVE_SCORE),
    ("if", "condition", "mid", CONNECTIVE_SCORE),
    ("if", "condition", "front", CONNECTIVE_SCORE),
    ("if", "condition", "bare", CONNECTIVE_SCORE),
    ("unless", "condition", "mid", CONNECTIVE_SCORE),
    ("unless", "condition", "front", CONNECTIVE_SCORE),
    ("unless", "condition", "bare", CONNECTIVE_SCORE),
    ("only if", "condition", "mid", CONNECTIVE_SCORE),
    ("only if", "condition", "bare", CONNECTIVE_SCORE),
    ("as long as", "condition", "mid", CONNECTIVE_SCORE),
    ("as long as", "condition", "front", CONNECTIVE_SCORE),
    ("as long as", "condition", "bare", CONNECTIVE_SCORE),
    ("when", "condition", "mid", CONNECTIVE_SCORE),
    ("when", "condition", "front", CONNECTIVE_SCORE),
    ("until", "condition", "mid", CONNECTIVE_SCORE),
    ("it depends on whether", "condition", "bare", CONNECTIVE_SCORE),
    (", but", "objection", "mid", COMMA_BUT_SCORE),
    ("but", "objection", "mid", CONNECTIVE_SCORE),
    ("but", "objection", "bare", CONNECTIVE_SCORE),
    (", although", "objection", "mid", CONNECTIVE_SCORE),
    ("although", "objection", "mid", CONNECTIVE_SCORE),
    ("although", "objection", "front", CONNECTIVE_SCORE),
    ("for example", "example", "bare", CONNECTIVE_SCORE),
    ("for example,", "example", "bare", CONNECTIVE_SCORE),
    ("for instance", "example", "bare", CONNECTIVE_SCORE),
    ("for instance,", "example", "bare", CONNECTIVE_SCORE),
    ("an example is", "example", "bare", CONNECTIVE_SCORE),
)

#: the operators: (the word, the mark kind); each is a filler in every one of ``POSITIONS``
OPERATORS: tuple[tuple[str, str], ...] = (
    ("not", "negation"),
    ("n't", "negation"),
    ("n’t", "negation"),
    ("never", "negation"),
    ("no", "negation"),
    ("nobody", "negation"),
    ("nothing", "negation"),
    ("none", "negation"),
    ("can", "modal"),
    ("could", "modal"),
    ("may", "modal"),
    ("might", "modal"),
    ("must", "modal"),
    ("should", "modal"),
    ("would", "modal"),
    ("I think", "hedge"),
    ("I believe", "hedge"),
    ("I guess", "hedge"),
    ("maybe", "hedge"),
    ("perhaps", "hedge"),
    ("probably", "hedge"),
    ("in practice", "hedge"),
    ("sort of", "hedge"),
    ("kind of", "hedge"),
)
POSITIONS = ("mid", "initial", "final")

#: the file's examples: (a made-up sentence, its first reading's steps as (tool, args), in order)
EXAMPLES: tuple[tuple[str, tuple[tuple[str, dict[str, str]], ...]], ...] = (
    (
        "I support it because local communities know their own needs.",
        (
            (
                "statement",
                {"text": "I support it because local communities know their own needs"},
            ),
            (
                "relation",
                {
                    "kind": "reason",
                    "word": "because",
                    "whole": "I support it because local communities know their own needs",
                    "head": "I support it",
                    "text": "local communities know their own needs",
                },
            ),
        ),
    ),
    (
        "It only works if ordinary people can run the software themselves.",
        (
            (
                "statement",
                {
                    "text": "It only works if ordinary people can run the software themselves"
                },
            ),
            (
                "relation",
                {
                    "kind": "condition",
                    "word": "if",
                    "whole": "It only works if ordinary people can run the software themselves",
                    "head": "It only works",
                    "text": "ordinary people can run the software themselves",
                },
            ),
            (
                "mark",
                {
                    "kind": "modal",
                    "word": "can",
                    "clause": "ordinary people can run the software themselves",
                    "scope": "run the software themselves",
                    "rest": "ordinary people",
                },
            ),
        ),
    ),
    (
        "I don't think it is decentralized.",
        (
            ("statement", {"text": "I don't think it is decentralized"}),
            (
                "mark",
                {
                    "kind": "negation",
                    "word": "n't",
                    "clause": "I don't think it is decentralized",
                    "scope": "think it is decentralized",
                    "rest": "I do",
                },
            ),
        ),
    ),
    (
        "It could be useful for small groups.",
        (
            ("statement", {"text": "It could be useful for small groups"}),
            (
                "mark",
                {
                    "kind": "modal",
                    "word": "could",
                    "clause": "It could be useful for small groups",
                    "scope": "be useful for small groups",
                    "rest": "It",
                },
            ),
        ),
    ),
    (
        "The fees are too high for ordinary people.",
        (("statement", {"text": "The fees are too high for ordinary people"}),),
    ),
    (
        "It is not decentralized in practice.",
        (
            ("statement", {"text": "It is not decentralized in practice"}),
            (
                "mark",
                {
                    "kind": "hedge",
                    "word": "in practice",
                    "clause": "It is not decentralized in practice",
                    "scope": "It is not decentralized",
                    "rest": "-",
                },
            ),
            (
                "mark",
                {
                    "kind": "negation",
                    "word": "not",
                    "clause": "It is not decentralized",
                    "scope": "decentralized",
                    "rest": "It is",
                },
            ),
        ),
    ),
    (
        "Nobody should be able to shut it down alone.",
        (
            ("statement", {"text": "Nobody should be able to shut it down alone"}),
            (
                "mark",
                {
                    "kind": "negation",
                    "word": "nobody",
                    "clause": "Nobody should be able to shut it down alone",
                    "scope": "should be able to shut it down alone",
                    "rest": "-",
                },
            ),
            (
                "mark",
                {
                    "kind": "modal",
                    "word": "should",
                    "clause": "should be able to shut it down alone",
                    "scope": "be able to shut it down alone",
                    "rest": "-",
                },
            ),
        ),
    ),
    (
        "Most people still rely on a few large providers, so it is thinner than it looks.",
        (
            (
                "statement",
                {
                    "text": "Most people still rely on a few large providers, so it is thinner than it looks"
                },
            ),
            (
                "relation",
                {
                    "kind": "reason",
                    "word": "so",
                    "whole": "Most people still rely on a few large providers, so it is thinner than it looks",
                    "head": "it is thinner than it looks",
                    "text": "Most people still rely on a few large providers",
                },
            ),
        ),
    ),
    (
        "I'm in favour of it, but the fees shut ordinary people out.",
        (
            (
                "statement",
                {"text": "I'm in favour of it, but the fees shut ordinary people out"},
            ),
            (
                "relation",
                {
                    "kind": "objection",
                    "word": "but",
                    "whole": "I'm in favour of it, but the fees shut ordinary people out",
                    "head": "I'm in favour of it",
                    "text": "the fees shut ordinary people out",
                },
            ),
        ),
    ),
    (
        "As long as the base layer stays neutral, I can live with it.",
        (
            (
                "statement",
                {"text": "As long as the base layer stays neutral, I can live with it"},
            ),
            (
                "relation",
                {
                    "kind": "condition",
                    "word": "as long as",
                    "whole": "As long as the base layer stays neutral, I can live with it",
                    "head": "I can live with it",
                    "text": "the base layer stays neutral",
                },
            ),
            (
                "mark",
                {
                    "kind": "modal",
                    "word": "can",
                    "clause": "I can live with it",
                    "scope": "live with it",
                    "rest": "I",
                },
            ),
        ),
    ),
    (
        "It never worked for me because the wallets are confusing.",
        (
            (
                "statement",
                {"text": "It never worked for me because the wallets are confusing"},
            ),
            (
                "mark",
                {
                    "kind": "negation",
                    "word": "never",
                    "clause": "It never worked for me",
                    "scope": "worked for me",
                    "rest": "It",
                },
            ),
            (
                "relation",
                {
                    "kind": "reason",
                    "word": "because",
                    "whole": "It never worked for me because the wallets are confusing",
                    "head": "It never worked for me",
                    "text": "the wallets are confusing",
                },
            ),
        ),
    ),
    (
        "For example, anyone should be able to run a node at home.",
        (
            (
                "statement",
                {"text": "For example, anyone should be able to run a node at home"},
            ),
            (
                "relation",
                {
                    "kind": "example",
                    "word": "for example",
                    "whole": "For example, anyone should be able to run a node at home",
                    "head": "-",
                    "text": "anyone should be able to run a node at home",
                },
            ),
            (
                "mark",
                {
                    "kind": "modal",
                    "word": "should",
                    "clause": "anyone should be able to run a node at home",
                    "scope": "be able to run a node at home",
                    "rest": "anyone",
                },
            ),
        ),
    ),
    (
        "It might help unless a few companies capture it.",
        (
            ("statement", {"text": "It might help unless a few companies capture it"}),
            (
                "mark",
                {
                    "kind": "modal",
                    "word": "might",
                    "clause": "It might help",
                    "scope": "help",
                    "rest": "It",
                },
            ),
            (
                "relation",
                {
                    "kind": "condition",
                    "word": "unless",
                    "whole": "It might help unless a few companies capture it",
                    "head": "It might help",
                    "text": "a few companies capture it",
                },
            ),
        ),
    ),
    (
        "I would not trust it if one company could change the rules.",
        (
            (
                "statement",
                {"text": "I would not trust it if one company could change the rules"},
            ),
            (
                "mark",
                {
                    "kind": "modal",
                    "word": "would",
                    "clause": "I would not trust it",
                    "scope": "not trust it",
                    "rest": "I",
                },
            ),
            (
                "mark",
                {
                    "kind": "negation",
                    "word": "not",
                    "clause": "not trust it",
                    "scope": "trust it",
                    "rest": "-",
                },
            ),
            (
                "relation",
                {
                    "kind": "condition",
                    "word": "if",
                    "whole": "I would not trust it if one company could change the rules",
                    "head": "I would not trust it",
                    "text": "one company could change the rules",
                },
            ),
            (
                "mark",
                {
                    "kind": "modal",
                    "word": "could",
                    "clause": "one company could change the rules",
                    "scope": "change the rules",
                    "rest": "one company",
                },
            ),
        ),
    ),
    (
        "I support it because it only works if people run their own nodes.",
        (
            (
                "statement",
                {
                    "text": "I support it because it only works if people run their own nodes"
                },
            ),
            (
                "relation",
                {
                    "kind": "reason",
                    "word": "because",
                    "whole": "I support it because it only works if people run their own nodes",
                    "head": "I support it",
                    "text": "it only works if people run their own nodes",
                },
            ),
            (
                "relation",
                {
                    "kind": "condition",
                    "word": "if",
                    "whole": "it only works if people run their own nodes",
                    "head": "it only works",
                    "text": "people run their own nodes",
                },
            ),
        ),
    ),
    (
        "Since nobody owns it, no company can switch it off.",
        (
            (
                "statement",
                {"text": "Since nobody owns it, no company can switch it off"},
            ),
            (
                "relation",
                {
                    "kind": "reason",
                    "word": "since",
                    "whole": "Since nobody owns it, no company can switch it off",
                    "head": "no company can switch it off",
                    "text": "nobody owns it",
                },
            ),
            (
                "mark",
                {
                    "kind": "negation",
                    "word": "nobody",
                    "clause": "nobody owns it",
                    "scope": "owns it",
                    "rest": "-",
                },
            ),
            (
                "mark",
                {
                    "kind": "negation",
                    "word": "no",
                    "clause": "no company",
                    "scope": "company",
                    "rest": "-",
                },
            ),
            (
                "mark",
                {
                    "kind": "modal",
                    "word": "can",
                    "clause": "no company can switch it off",
                    "scope": "switch it off",
                    "rest": "no company",
                },
            ),
        ),
    ),
    (
        "It is sort of a shared computer.",
        (
            ("statement", {"text": "It is sort of a shared computer"}),
            (
                "mark",
                {
                    "kind": "hedge",
                    "word": "sort of",
                    "clause": "It is sort of a shared computer",
                    "scope": "a shared computer",
                    "rest": "It is",
                },
            ),
        ),
    ),
    (
        "I think that matters more than how many nodes there are.",
        (
            (
                "statement",
                {"text": "I think that matters more than how many nodes there are"},
            ),
            (
                "mark",
                {
                    "kind": "hedge",
                    "word": "i think",
                    "clause": "I think that matters more than how many nodes there are",
                    "scope": "that matters more than how many nodes there are",
                    "rest": "-",
                },
            ),
        ),
    ),
    (
        "Decisions must be made by the people they affect.",
        (
            ("statement", {"text": "Decisions must be made by the people they affect"}),
            (
                "mark",
                {
                    "kind": "modal",
                    "word": "must",
                    "clause": "Decisions must be made by the people they affect",
                    "scope": "be made by the people they affect",
                    "rest": "Decisions",
                },
            ),
        ),
    ),
    (
        "It isn't about servers, it is about governance.",
        (
            ("statement", {"text": "It isn't about servers, it is about governance"}),
            (
                "mark",
                {
                    "kind": "negation",
                    "word": "n't",
                    "clause": "It isn't about servers, it is about governance",
                    "scope": "about servers, it is about governance",
                    "rest": "It is",
                },
            ),
        ),
    ),
    (
        "I can't see it replacing banks, although it helps with remittances.",
        (
            (
                "statement",
                {
                    "text": "I can't see it replacing banks, although it helps with remittances"
                },
            ),
            (
                "mark",
                {
                    "kind": "negation",
                    "word": "n't",
                    "clause": "I can't see it replacing banks",
                    "scope": "see it replacing banks",
                    "rest": "I ca",
                },
            ),
            (
                "mark",
                {
                    "kind": "modal",
                    "word": "can",
                    "clause": "I ca",
                    "scope": "I",
                    "rest": "-",
                },
            ),
            (
                "relation",
                {
                    "kind": "objection",
                    "word": "although",
                    "whole": "I can't see it replacing banks, although it helps with remittances",
                    "head": "I can't see it replacing banks",
                    "text": "it helps with remittances",
                },
            ),
        ),
    ),
    (
        "It works.",
        (("statement", {"text": "It works"}),),
    ),
    (
        "Because power that sits in one place gets abused.",
        (
            ("statement", {"text": "Because power that sits in one place gets abused"}),
            (
                "relation",
                {
                    "kind": "reason",
                    "word": "because",
                    "whole": "Because power that sits in one place gets abused",
                    "head": "-",
                    "text": "power that sits in one place gets abused",
                },
            ),
        ),
    ),
    (
        "No one should own it.",
        (
            ("statement", {"text": "No one should own it"}),
            (
                "mark",
                {
                    "kind": "negation",
                    "word": "no",
                    "clause": "No one",
                    "scope": "one",
                    "rest": "-",
                },
            ),
            (
                "mark",
                {
                    "kind": "modal",
                    "word": "should",
                    "clause": "No one should own it",
                    "scope": "own it",
                    "rest": "No one",
                },
            ),
        ),
    ),
    (
        "It fails if fees rise, but it works if fees stay low.",
        (
            (
                "statement",
                {"text": "It fails if fees rise, but it works if fees stay low"},
            ),
            (
                "relation",
                {
                    "kind": "condition",
                    "word": "if",
                    "whole": "It fails if fees rise",
                    "head": "It fails",
                    "text": "fees rise",
                },
            ),
            (
                "relation",
                {
                    "kind": "objection",
                    "word": "but",
                    "whole": "It fails if fees rise, but it works if fees stay low",
                    "head": "It fails if fees rise",
                    "text": "it works if fees stay low",
                },
            ),
            (
                "relation",
                {
                    "kind": "condition",
                    "word": "if",
                    "whole": "it works if fees stay low",
                    "head": "it works",
                    "text": "fees stay low",
                },
            ),
        ),
    ),
    (
        "I trust it because the code is open, but the fees are too high.",
        (
            (
                "statement",
                {
                    "text": "I trust it because the code is open, but the fees are too high"
                },
            ),
            (
                "relation",
                {
                    "kind": "reason",
                    "word": "because",
                    "whole": "I trust it because the code is open",
                    "head": "I trust it",
                    "text": "the code is open",
                },
            ),
            (
                "relation",
                {
                    "kind": "objection",
                    "word": "but",
                    "whole": "I trust it because the code is open, but the fees are too high",
                    "head": "I trust it because the code is open",
                    "text": "the fees are too high",
                },
            ),
        ),
    ),
)

#: a piece the form does not have
MISSING = "-"
_STATEMENT_MEANING = [
    ["procedure", "?p", "say"],
    ["seq", "?p", "1", "?st"],
    ["statement", "?st", "?s"],
]
_SPAN = ["clause-span", "?x", "?l", "?r"]


def slot(name: str) -> dict[str, str]:
    return {"slot": name, "fills": "clause"}


def slug(word: str) -> str:
    """The part of a row id a word gives: lowercase, a run of anything else one ``-``, a leading comma ``comma-``, a
    trailing one ``-comma``, a curly apostrophe ``-curly`` ("n’t" is ``nt-curly``, "n't" is ``nt``)."""
    core = word.strip(" ,").lower().replace("'", "").replace("’", "")
    out = re.sub(r"[^a-z0-9]+", "-", core).strip("-")
    if "’" in word:
        out += "-curly"
    if word.strip().startswith(","):
        out = f"comma-{out}"
    if word.strip().endswith(","):
        out = f"{out}-comma"
    return out


def _statement_rows() -> list[dict[str, Any]]:
    return [
        {
            "id": row_id,
            "unit": "root",
            "form": [slot("s")],
            "meaning": _STATEMENT_MEANING,
            "score": STATEMENT_SCORE,
        }
        for row_id in ROOTS
    ]


def _connective_row(word: str, kind: str, shape: str, score: float) -> dict[str, Any]:
    forms: dict[str, list[Any]] = {
        "mid": [slot("h"), word, slot("d")],
        "front": [word, slot("d"), ",", slot("h")],
        "left": [slot("d"), word, slot("h")],
        "bare": [word, slot("d")],
    }
    meaning: list[list[str]] = [
        _SPAN,
        ["const", "?k", kind],
        ["const", "?w", word.strip(" ,")],
        ["relation", "?g", "?k", "?w", "?x", "?h", "?d"],
    ]
    if shape == "bare":
        meaning.append(["const", "?h", MISSING])
    return {
        "id": f"cx.{kind}.{shape}.{slug(word)}",
        "unit": "filler",
        "fills": "clause",
        "form": forms[shape],
        "meaning": meaning,
        "score": score,
    }


def _operator_row(word: str, kind: str, position: str) -> dict[str, Any]:
    forms: dict[str, list[Any]] = {
        "mid": [slot("a"), word, slot("b")],
        "initial": [word, slot("b")],
        "final": [slot("a"), word],
    }
    scope, rest = {"mid": ("?b", "?a"), "initial": ("?b", "?z"), "final": ("?a", "?z")}[
        position
    ]
    meaning: list[list[str]] = [
        _SPAN,
        ["const", "?k", kind],
        ["const", "?w", word.lower()],
        ["mark", "?m", "?k", "?w", "?x", scope, rest],
    ]
    if rest == "?z":
        meaning.append(["const", "?z", MISSING])
    return {
        "id": f"op.{kind}.{slug(word)}.{position}",
        "unit": "filler",
        "fills": "clause",
        "form": forms[position],
        "meaning": meaning,
        "score": OPERATOR_SCORE,
    }


def rows() -> list[dict[str, Any]]:
    """The file's rows: the statement root, the connectives, then each operator in its three positions."""
    out = _statement_rows()
    out += [_connective_row(*c) for c in CONNECTIVES]
    out += [_operator_row(w, k, p) for w, k in OPERATORS for p in POSITIONS]
    return out


def examples() -> list[dict[str, Any]]:
    """The file's examples, as the file writes them."""
    return [
        {
            "text": text,
            "steps": [{"tool": tool, "args": dict(args)} for tool, args in steps],
        }
        for text, steps in EXAMPLES
    ]


def document() -> dict[str, Any]:
    return {"schema": SCHEMA, "name": NAME, "rows": rows(), "examples": examples()}


def _lines(items: Sequence[Mapping[str, Any]]) -> str:
    return ",\n".join(f"  {json.dumps(item, ensure_ascii=False)}" for item in items)


def text(doc: Mapping[str, Any]) -> str:
    """A grammar document (``document()``, or one derived from it) as this module writes it: one row and one example
    per line, a final newline."""
    return (
        "{\n"
        f' "schema": {json.dumps(doc["schema"])},\n'
        f' "name": {json.dumps(doc["name"])},\n'
        f' "rows": [\n{_lines(doc["rows"])}\n ],\n'
        f' "examples": [\n{_lines(doc["examples"])}\n ]\n'
        "}\n"
    )


def write(path: Path = GRAMMAR_FILE) -> None:
    """Write the grammar file to ``path`` (``text(document())``), UTF-8."""
    path.write_text(text(document()), encoding="utf-8")


if __name__ == "__main__":
    write(Path(sys.argv[1]) if len(sys.argv) > 1 else GRAMMAR_FILE)
