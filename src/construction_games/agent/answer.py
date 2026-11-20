"""The group agent's answer, in two layers: the records a question triggers, each a sentence the harness renders
(``agent.harness``), with the activation record beside them; and over them an account written by an answerer, a few
paragraphs on how the group understands the topics, each naming the records it rests on.

``answer(question, findings, grammar, answerer, ground)``:

1. ``triggered`` reads the question symbolically, and each finding it triggers is rechecked against the table
   (``rechecks``); one that does not recheck is left out. When none is left, no answerer is asked: the answer has no
   sentences, and ``forms`` lists the questions that can be asked (``question_forms``).
2. Each record gets an opaque reference, its index in this answer ("r1", "r2", …, in ``findings`` order), and is marked
   ``bound`` where its divide counts are bounds (``bounded``). An index, not a digest of the finding id: a viewpoint's
   finding id is its members' row ids, and a digest of row ids can be matched by anyone who can guess them, while an
   index says nothing beyond its place in this answer, which is all the page needs to pair a paragraph with its records
   and a record with its activation entry.
3. The records are the answer's ``sentences`` (``render``), each with its reference at the same place in
   ``references``: every record, whatever the answerer writes.
4. The answerer is given a ``Brief`` (``brief``: the question, each record's reference, kind and sentence, the seed
   categories the records name with label and claim, their quotations numbered from 0, and ``COUNTED``) and returns
   ``Draft``s: paragraphs, each a text, the references it rests on, and the numbers of the quotations it chooses. The
   real answerer is a model given ``ANSWERER_PROMPT``, wired in a later task; here it is a Protocol, faked in the tests.
   No model is called here.
5. ``check`` keeps a paragraph only where its four rules pass. The kept ones, in the order written, are the
   ``account``: each a ``Paragraph`` with its text, the references it named (each once, in the answer's order) and its
   chosen quotations, set apart from the text. ``dropped`` counts the paragraphs dropped.
6. When the answerer raises (logged by the error's type alone), returns nothing, or returns only paragraphs that are
   dropped, the answer is the records alone, with the fixed line ``NO_ACCOUNT`` in ``note`` and no forms. A recheck
   fault raises ``RecheckFault``: no answer.

The activation record (``activation``) holds the grammar hash, the opaque ids of the constructions behind the records
the answer shows, the number of contributions (distinct cells) they rest on, and per record its reference, its
construction ids and its contributions (``len(cells)``). It holds no finding id, no row id, no construction name, no
label and no text. The activation record and the answer are plain JSON (``dataclasses.asdict``): lists, never tuples.

Stated limit: a paragraph is the model's paraphrase of its records and can drift from them (spec, "Amendment,
2026-11-20", "The account of the group", 3). The harness checks only what it can check for certain, never what a
paragraph says; the records under each paragraph are how a reader checks it.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Protocol

from construction_games.agent.harness import (
    Brief,
    Draft,
    Ground,
    Quotation,
    bounded,
    brief,
    check,
    question_forms,
    rechecks,
    render,
    triggered,
)
from construction_games.analysis.finding import Finding
from construction_games.seed.build import Grammar

__all__ = [
    "ANSWERER_PROMPT",
    "COUNTED",
    "NO_ACCOUNT",
    "Answer",
    "Answerer",
    "Paragraph",
    "activation",
    "answer",
]

_log = logging.getLogger(__name__)

#: the fixed line of an answer with no account: the answerer failed, wrote nothing, or wrote only what was dropped
NO_ACCOUNT = "No account could be given for this question: the records are shown alone."
#: what every number in a sentence counts, carried by every answer for the page to show under it. It is the table's
#: rule: ``statements.counts`` (analysis/statements.py:100-103) takes an entry whose status is proposed or confirmed,
#: whoever read it, so not one the person rejected (reopened) or corrected (withdrawn); and only placed entries are
#: taken as statements (``statements.statements`` walks ``graph.fills``, analysis/statements.py:189-192), so not an
#: unattached one ("what does not connect to the rest of their view": an entry whose parent key holds nothing). A
#: person is counted at a place through such an entry (``Table.spoke_here``). The line is written for a team member:
#: it uses no word of the code.
COUNTED = (
    "Every number counts what people said, read from their own words, leaving out what a person rejected or "
    "corrected and what does not connect to the rest of their view."
)

#: what the answerer (a model, wired in a later task) is told, with the ``Brief`` of the question
ANSWERER_PROMPT = """\
You answer a team's question about how a group of people understand a set of topics. You are given the question; the \
records it matched, each with its reference (r1, r2, …), its kind and its sentence; the categories of the literature \
those records name, each with its label and the claim the works hold; the quotations of the works you may choose, \
numbered from 0, each with the label it is for, its work and its passage; and a line saying what every number in the \
records counts.

Write for a colleague who wants to understand the group: the viewpoints present and how each reasons, where they \
agree and where they pull apart, how they sit against what the literature holds, and what is thin or missing. Say it \
plainly, in a few short paragraphs.

Rest every paragraph on records and name them: give each paragraph the references of the records it rests on. Use \
numbers only as the records give them, and prefer describing to tallying: this is a small group. Quote a work only by \
choosing one of the offered quotations by its number: it is shown set apart, not typed into the text. A paragraph may \
choose only a quotation whose label is in the records it rests on. Write no quotation marks at all, not even around a \
label. Say nothing the records do not support, and say so when the records are too thin to answer.

Return an ordered list of paragraphs, each with its text, the references of the records it rests on, and the numbers \
of the quotations it chooses, if any. A paragraph that names no record, names one you were not given, chooses a \
quotation that is not for its records or holds a quotation mark is not shown.
"""


class Answerer(Protocol):
    """Writes the account of a question from what it is given (``Brief``): paragraphs, each naming the records it rests
    on and the numbers of the quotations it chooses."""

    def write(self, brief: Brief) -> list[Draft]: ...


@dataclass(frozen=True)
class Paragraph:
    """A paragraph of the account as shown: the answerer's text, the references of the records it rests on (each once,
    in the answer's order), and the quotations it chose, set apart from the text."""

    text: str
    references: list[str]
    quotations: list[Quotation] = field(default_factory=list)


@dataclass(frozen=True)
class Answer:
    """An answer: every record's rendered sentence, how many paragraphs were dropped, the activation record, each
    sentence's opaque reference (same order), the account (the paragraphs kept), the questions that can be asked when
    no record is shown, a fixed line when the records are shown with no account (``NO_ACCOUNT``), and the fixed line of
    what every number counts (``COUNTED``), to show under the answer."""

    sentences: list[str]
    dropped: int
    activation: dict[str, object]
    references: list[str] = field(default_factory=list)
    account: list[Paragraph] = field(default_factory=list)
    forms: list[str] = field(default_factory=list)
    note: str = ""
    counted: str = COUNTED


def activation(grammar_hash: str, stated: Mapping[str, Finding]) -> dict[str, object]:
    """The activation record of the records ``stated`` (by reference, in order) under the grammar ``grammar_hash``
    (the module docstring)."""
    records = list(stated.values())
    return {
        "grammar": grammar_hash,
        "constructions": sorted({c for r in records for c in r.constructions}),
        "contributions": len({at for r in records for at in r.cells}),
        "records": [
            {
                "reference": reference,
                "constructions": list(r.constructions),
                "contributions": r.contributions,
            }
            for reference, r in stated.items()
        ],
    }


def answer(
    question: str,
    findings: Sequence[Finding],
    grammar: Grammar,
    answerer: Answerer,
    ground: Ground,
) -> Answer:
    """The answer to ``question`` from ``findings`` (the module docstring); ``grammar`` reads the question and its hash
    goes into the activation record. ``RecheckFault`` when a finding's recheck raises."""
    standing = [
        f for f in triggered(question, findings, grammar) if rechecks(f, ground)
    ]
    if not standing:
        return Answer(
            [], 0, activation(grammar.hash, {}), forms=question_forms(findings)
        )
    records = {
        f"r{at}": replace(f, bound=bounded(f, ground))
        for at, f in enumerate(standing, start=1)
    }
    given = brief(question, records, ground, COUNTED)
    try:
        drafts = answerer.write(given)
    except Exception as error:  # the model failed: the records are shown alone
        _log.warning(
            "answer: the answerer failed (%s); the records are shown alone",
            type(error).__name__,
        )
        drafts = []
    kept, dropped = check(drafts, given, records, ground)
    return Answer(
        [render(r) for r in records.values()],
        len(dropped),
        activation(grammar.hash, records),
        references=list(records),
        account=[_paragraph(d, records, given) for d in kept],
        note="" if kept else NO_ACCOUNT,
    )


def _paragraph(draft: Draft, records: Mapping[str, Finding], given: Brief) -> Paragraph:
    """``draft`` as shown: its references each once in the answer's order, its quotation numbers resolved."""
    named = set(draft.references)
    return Paragraph(
        draft.text,
        [reference for reference in records if reference in named],
        [given.quotations[at] for at in dict.fromkeys(draft.quotations)],
    )
