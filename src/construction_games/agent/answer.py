"""The group agent's answer: the findings a question triggers, offered to an answerer that chooses and orders them,
and the sentences the harness renders for the chosen ones (``agent.harness``), with the activation record beside them.

``answer(question, findings, grammar, answerer, ground)``:

1. ``triggered`` reads the question symbolically. When it triggers nothing, no answerer is asked: the answer has no
   sentences, and ``forms`` lists the questions that can be asked (``question_forms``).
2. Each triggered record gets an opaque reference, its index in this answer ("r1", "r2", …, in ``findings`` order),
   and is marked ``bound`` where its divide counts are bounds (``bounded``). An index, not a digest of the finding id:
   a viewpoint's finding id is its members' row ids, and a digest of row ids can be matched by anyone who can guess
   them, while an index says nothing beyond its place in this answer, which is all the page needs to pair a sentence
   with its activation entry.
3. The answerer is shown one ``Offer`` per record (reference, kind, the sentence that would be shown, the quotations
   it may carry) and returns ``Item``s: references in the order it chose, each with at most one quotation index, and
   no text. The real answerer is a model given ``ANSWERER_PROMPT``, wired in a later task; here it is a Protocol, faked
   in the tests. No model is called here.
4. ``check`` keeps the valid items; the harness renders one sentence for each (``render``). These are the answer's
   ``sentences``, each with, at the same place, its reference in ``references`` and its chosen quotation (or None) in
   ``quotations``: a quotation is never part of a sentence, so the page can set it apart. ``dropped`` counts the items
   dropped. When nothing is kept, ``note`` is a fixed line (``NOTHING_CHOSEN`` when the answerer chose nothing,
   ``NOTHING_SHOWN`` when everything it chose was dropped) and ``forms`` lists the questions that can be asked. A
   recheck fault raises ``RecheckFault``: no answer.

The activation record (``activation``) holds the grammar hash, the opaque ids of the constructions behind the records
the answer states, the number of contributions (distinct cells) they rest on, and per record its reference, its
construction ids and its contributions (``len(cells)``). It holds no finding id, no row id, no construction name, no
label and no text, and it is plain JSON: lists, never tuples.

Stated limit: nothing the model writes is shown, so it cannot misstate a finding; it can mislead only by what it
leaves out and the order it picks.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Protocol

from construction_games.agent.harness import (
    Ground,
    Item,
    Offer,
    Quotation,
    bounded,
    check,
    offer,
    question_forms,
    quotations_for,
    render,
    triggered,
)
from construction_games.analysis.finding import Finding
from construction_games.seed.build import Grammar

__all__ = [
    "ANSWERER_PROMPT",
    "COUNTED",
    "NOTHING_CHOSEN",
    "NOTHING_SHOWN",
    "Answer",
    "Answerer",
    "activation",
    "answer",
]

#: the fixed line of an answer that shows no finding: the answerer chose none, or everything it chose was dropped
NOTHING_CHOSEN = "Nothing was chosen from the findings this question matched."
NOTHING_SHOWN = "The findings chosen for this question could not be shown."
#: what "counted" means in every sentence, carried by every answer for the page to show under it. It is the table's
#: definition (analysis/table.py:38-42, ``statements.counts`` at analysis/statements.py:96-100): an entry counts when it
#: is not provisional (read through a form on trial), its status is proposed or confirmed, and, when the agent read it,
#: it is confirmed. A person counts at a place only through such an entry (``Table.spoke_here``, table.py:214-216); a
#: person whose live entries there all fail it is ``pending`` (table.py:68-69), in no count.
COUNTED = (
    "Counted means the table counts the reading: it is proposed or confirmed and not read through a form on trial, "
    "and a reading the agent made counts only once the person has confirmed it. A reading of the agent's that waits "
    "for confirmation, a reading on trial, and a reading declined, withdrawn or answered with a no are in no count, "
    "and a person whose only readings at a place are of these kinds is not counted there."
)

#: what the answerer (a model, wired in a later task) is told, with the offers of the records the question triggered
ANSWERER_PROMPT = """\
You choose which findings about a group of people answer a question. For each finding the question triggered you are \
given its reference, its kind, the sentence that will be shown for it, and the quotations of written works it may \
carry, each with its work and passage, numbered from 0.

Choose the records that answer the question and order them as the answer should run. To a record you may attach at \
most one quotation, by its number. Return references only: an ordered list of items, each a reference and optionally \
a quotation number. Write no text of your own: the sentences shown are the ones given, and nothing you write is shown.

A reference you were not given, or a quotation number not listed for its record, is dropped. A record chosen twice \
is shown once.
"""


class Answerer(Protocol):
    """Chooses and orders the records that answer ``question``, from what it is shown of them: references with at most
    one quotation index each, no text."""

    def word(self, question: str, offers: Sequence[Offer]) -> list[Item]: ...


@dataclass(frozen=True)
class Answer:
    """An answer: the rendered sentences, how many chosen items were dropped, the activation record, each sentence's
    opaque reference and chosen quotation or None (same order), the questions that can be asked when no sentence is
    shown, a fixed line when the question matched but nothing is shown, and the fixed line of what "counted" means
    (``COUNTED``), to show under the answer."""

    sentences: list[str]
    dropped: int
    activation: dict[str, object]
    references: list[str] = field(default_factory=list)
    quotations: list[Quotation | None] = field(default_factory=list)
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
    hits = triggered(question, findings, grammar)
    if not hits:
        return Answer(
            [], 0, activation(grammar.hash, {}), forms=question_forms(findings)
        )
    records = {
        f"r{at}": replace(f, bound=bounded(f, ground))
        for at, f in enumerate(hits, start=1)
    }
    offers = [offer(reference, r, ground) for reference, r in records.items()]
    items = answerer.word(question, offers)
    kept, dropped = check(items, records, ground)
    if not kept:
        return Answer(
            [],
            len(dropped),
            activation(grammar.hash, {}),
            forms=question_forms(findings),
            note=NOTHING_SHOWN if items else NOTHING_CHOSEN,
        )
    quotations: list[Quotation | None] = []
    for item in kept:
        allowed = quotations_for(records[item.reference], ground)
        quotations.append(None if item.quotation is None else allowed[item.quotation])
    stated = {item.reference: records[item.reference] for item in kept}
    return Answer(
        [render(records[item.reference]) for item in kept],
        len(dropped),
        activation(grammar.hash, stated),
        references=[item.reference for item in kept],
        quotations=quotations,
    )
