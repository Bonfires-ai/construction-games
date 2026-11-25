"""A statement's argument as an outline: the statement, its marks and its relations, nested, in the person's own words
(spec 2b at analysis, 2c, 2f). Nothing here touches an engine.

``outline(words, steps)`` builds one from a reading's argument steps (``Reader.argument``): ``statement(text)``,
``relation(kind, word, whole, head, text)`` and ``mark(kind, word, clause, scope, rest)``, a missing piece written
``-`` (``MISSING``). Every argument filler refers to its own whole span (spec 2a), so the steps name the spans the
outline nests by, as written:

* the statement is ``words``, as given; the ``statement`` step's text (the kernel's, without the final marks) stands
  for it too;
* a relation hangs under the clause its ``whole`` stands for: its head stays that clause (the head's words stand for
  it from then on) and its ``text`` is a new clause, the relation's own;
* a mark belongs to the clause its ``clause`` stands for, and its scope and rest stand for that clause too (an
  operator opens no clause);
* a span that stands for no clause belongs to the smallest clause one of whose spans holds it (as text), else to the
  statement.

The fillers are placed widest first (a filler's whole is always wider than the slot of it another filler fills), so a
span is known before what is inside it. ``Clause.marks`` is sorted by (kind, word) and ``Clause.relations`` by where
their clause stands in the statement, so two readings that differ only in which operator sits inside which, or in
whether an operator sits inside a connective's head or outside the connective, are equal outlines. A relation's
clause is kept without the commas, semicolons and colons at its edges (a connective whose literal holds the comma and
one that does not read the same clause). A known limit: when the same words stand for two clauses ("it is open
because it is open"), the later one is taken.

``bare(words)`` is the statement with no mark and no relation ("keep the statement whole"). ``render`` is the short
indented text a picker is shown: the statement's words, then one line per relation, each with its clause's marks,
each mark and connective by the person's own word and its kind; no construction id, no score, no slot name.
``to_json`` and ``from_json`` are its plain data (``from_json`` raises ``ValueError`` on anything else).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

__all__ = [
    "MISSING",
    "Clause",
    "Mark",
    "Relation",
    "bare",
    "from_json",
    "outline",
    "render",
    "to_json",
]

#: how a step writes a missing piece (an operator at a clause's edge, a connective with no head)
MISSING = "-"
#: what a relation's clause is stripped of at its edges
_EDGES = " \t\n,;:"
#: one indent of ``render``
_INDENT = "  "


@dataclass(frozen=True)
class Mark:
    """A negation, modal or hedge: its kind and the person's word as the step gives it."""

    kind: str
    word: str


@dataclass(frozen=True)
class Relation:
    """A reason, condition, objection or example: its kind, the person's connective word, and the clause it brings."""

    kind: str
    word: str
    clause: Clause


@dataclass(frozen=True)
class Clause:
    """A clause's words, its marks sorted by (kind, word), and the relations that hang under it."""

    words: str
    marks: tuple[Mark, ...]
    relations: tuple[Relation, ...]


@dataclass
class _Open:
    """A clause while an outline is built: its words, the spans that stand for it, its marks and relations."""

    words: str
    spans: list[str] = field(default_factory=list)
    marks: list[Mark] = field(default_factory=list)
    relations: list[tuple[str, str, _Open]] = field(default_factory=list)


def bare(words: str) -> Clause:
    """The statement ``words`` with no mark and no relation."""
    return Clause(words, (), ())


def outline(words: str, steps: Sequence[tuple[str, Mapping[str, str]]]) -> Clause:
    """The outline of the statement ``words`` that a reading's ``steps`` give (see the module docstring); steps of any
    other tool are not read."""
    root = _Open(words)
    opened: list[_Open] = [root]
    standing: dict[str, list[_Open]] = {}

    def stand(text: str, clause: _Open) -> None:
        if text and text.strip() and text != MISSING:
            clause.spans.append(text)
            standing.setdefault(text, []).append(clause)

    stand(words, root)
    stand(words.strip(), root)
    fillers: list[tuple[str, str, Mapping[str, str]]] = []
    for tool, args in steps:
        if tool == "statement":
            stand(args.get("text", MISSING), root)
        elif tool == "relation":
            fillers.append((args.get("whole", MISSING), tool, args))
        elif tool == "mark":
            fillers.append((args.get("clause", MISSING), tool, args))
    # widest first: a filler's whole is wider than the slot of it any other filler fills (sorted is stable)
    for whole, tool, args in sorted(fillers, key=lambda filler: -len(filler[0])):
        owner = _owner(whole, standing, opened, root)
        kind, word = args.get("kind", MISSING), args.get("word", MISSING)
        if tool == "relation":
            stand(args.get("head", MISSING), owner)
            text = args.get("text", MISSING)
            clause = _Open(text.strip(_EDGES) or text)
            stand(text, clause)
            opened.append(clause)
            owner.relations.append((kind, word, clause))
        else:
            owner.marks.append(Mark(kind, word))
            stand(args.get("scope", MISSING), owner)
            stand(args.get("rest", MISSING), owner)
    return _closed(root, words)


def _owner(
    whole: str,
    standing: Mapping[str, list[_Open]],
    opened: Sequence[_Open],
    root: _Open,
) -> _Open:
    """The clause ``whole`` stands for (the latest when several), else the smallest clause one of whose spans holds
    it (of two equally small, the later), else the statement."""
    exact = standing.get(whole)
    if exact:
        return exact[-1]
    best: tuple[int, int, _Open] | None = None
    for at, clause in enumerate(opened):
        sizes = [len(span) for span in clause.spans if whole in span]
        if sizes and (best is None or (min(sizes), -at) < best[:2]):
            best = (min(sizes), -at, clause)
    return root if best is None else best[2]


def _closed(clause: _Open, statement: str) -> Clause:
    relations = [
        Relation(kind, word, _closed(inner, statement))
        for kind, word, inner in clause.relations
    ]
    relations.sort(
        key=lambda r: (
            _place(statement, r.clause.words),
            r.kind,
            r.word,
            r.clause.words,
        )
    )
    marks = sorted(clause.marks, key=lambda m: (m.kind, m.word))
    return Clause(clause.words, tuple(marks), tuple(relations))


def _place(statement: str, words: str) -> int:
    """Where ``words`` first stands in ``statement`` (past its end when it is not there)."""
    at = statement.find(words)
    return len(statement) + 1 if at < 0 else at


def render(clause: Clause) -> str:
    """``clause`` as a picker is shown it: the statement's words in quotes with its marks after them, then one indented
    line per relation (deeper ones deeper), each its word and kind, its clause's words and its clause's marks. Every
    word is the person's as the steps give it; no construction id, no score, no slot name."""
    lines = [_line(f"“{clause.words}”", clause.marks)]
    _relations(clause, 1, lines)
    return "\n".join(lines)


def _relations(clause: Clause, depth: int, lines: list[str]) -> None:
    for relation in clause.relations:
        head = f"{_INDENT * depth}{relation.word} ({relation.kind}): “{relation.clause.words}”"
        lines.append(_line(head, relation.clause.marks))
        _relations(relation.clause, depth + 1, lines)


def _line(head: str, marks: Sequence[Mark]) -> str:
    return head + "".join(f" · {mark.word} ({mark.kind})" for mark in marks)


def to_json(clause: Clause) -> dict[str, Any]:
    """``clause`` as plain data: its words, its marks and its relations, each relation's clause nested."""
    return {
        "words": clause.words,
        "marks": [{"kind": m.kind, "word": m.word} for m in clause.marks],
        "relations": [
            {"kind": r.kind, "word": r.word, "clause": to_json(r.clause)}
            for r in clause.relations
        ],
    }


def from_json(raw: Mapping[str, Any]) -> Clause:
    """The clause ``to_json`` wrote; ``ValueError`` for anything else."""
    if not isinstance(raw, Mapping):
        raise ValueError("a clause is an object")
    marks, relations = raw.get("marks"), raw.get("relations")
    if not isinstance(marks, list) or not isinstance(relations, list):
        raise ValueError("a clause holds a list of marks and a list of relations")
    return Clause(
        _text(raw, "words"),
        tuple(Mark(_text(m, "kind"), _text(m, "word")) for m in marks),  # pyright: ignore[reportUnknownVariableType]
        tuple(
            Relation(_text(r, "kind"), _text(r, "word"), from_json(r.get("clause")))
            for r in relations  # pyright: ignore[reportUnknownVariableType]
        ),
    )


def _text(raw: object, name: str) -> str:
    if not isinstance(raw, Mapping):
        raise ValueError(f"an object holding {name!r} was expected")
    value = raw.get(name)  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    if not isinstance(value, str):
        raise ValueError(f"{name!r} is a string")
    return value
