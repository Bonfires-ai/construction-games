"""The group agent's answer: the findings a question triggers, worded by an answerer, every sentence checked by the
harness (``agent.harness``) before it is shown, and the activation record beside it.

``answer(question, findings, grammar, answerer, ground)``:

1. ``triggered`` reads the question symbolically. When it triggers nothing, no answerer is asked: the answer has no
   sentences, and ``forms`` lists the questions that can be asked (``question_forms``).
2. Each triggered finding is marked ``bound`` where its divide counts are bounds (``bounded``), and the answerer words
   them: ``Answerer.word(question, records)`` gives ``(sentence, finding id)`` pairs. The real answerer is a model given
   ``ANSWERER_PROMPT``, wired in a later task; here it is a Protocol, faked in the tests. No model is called here.
3. ``verdicts`` checks every sentence. The kept ones, in order, are the answer's ``sentences``, each with its finding id
   at the same place in ``findings``; ``dropped`` counts the rest. A recheck fault raises ``RecheckFault``: no answer.

The activation record (``activation``) holds the grammar hash, the opaque ids of the constructions behind the findings
the kept sentences state, the number of contributions (distinct cells) they rest on, and, per finding, its id, its
construction ids and its contributions (``len(cells)``). It holds no construction name, no label, no source and no
text, and it is plain JSON: lists, never tuples.

Stated limit: a paraphrase that keeps the labels and numbers but drifts in meaning passes the check. Nothing here can
detect it; it is why each contributor reads the agent's account of their own view.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Protocol

from construction_games.agent.harness import (
    Ground,
    bounded,
    question_forms,
    triggered,
    verdicts,
)
from construction_games.analysis.finding import Finding
from construction_games.seed.build import Grammar

__all__ = ["ANSWERER_PROMPT", "Answer", "Answerer", "activation", "answer"]

#: what the answerer (a model, wired in a later task) is told, with the records of the findings the question triggered
ANSWERER_PROMPT = """\
You answer a question about a group of people from the findings you are given, and from nothing else. Each finding is \
a record: its id, its kind, its topic, its slots (category ids and labels, topic and state names, work ids and counts) \
and, for a divide, whether it is bound.

Write one sentence per finding, and give each sentence with the id of the finding it states. You may order the \
sentences, connect them and smooth their wording. A sentence that names no finding, or a finding you were not given, \
is dropped, and so is a sentence that breaks any rule below.

Every number in a sentence must be a count in its finding's slots. Write counts as digits. Use "all" only when n \
equals m, and "none" or "nobody" only for a count of 0 of the m who spoke here (write "0 hold both", never "nobody \
holds both"). Do not write "most", "half", "a third", "a majority", "many", \
"few", "several" or a percentage unless the counts make it exactly true; prefer the numbers.

Every category label in a sentence must be one of its finding's labels. Write labels bare, never inside quotation \
marks: a label inside quotation marks is taken as a quotation, and dropped unless a work says exactly that.

Nobody is named. Speak of the group, as in "3 of the 10 who spoke here hold X". Never attribute a view to a person, \
never write a row id, and never quote or paraphrase a contributor's words.

You may quote a written work, and only like this: a sentence that states a finding may carry one quotation of a work \
attached to one of that finding's categories, copied verbatim inside quotation marks, with its work and passage. A \
sentence about a work stays apart from a sentence about the group: every sentence states a finding, and a sentence \
that does not is dropped.

Wording by kind:
- A count is "n of the m who spoke here", never a share of a wider population.
- A silence says how many were silent and how many spoke, never "n of m".
- An objection divide says "n hold P; k raised O against it", never that the k hold a rival view.
- A lone dissent says one "holds X where the others hold c"; say "opposes" only when the finding's opposed is 1.
- Pending is not silence: of the people whose reading is pending, say only that their reading is not yet confirmed. \
They are in no m and in no silence.
- A reason does not imply a counted position above it.
- When a divide is bound, its counts are bounds: write "up to" before the number who hold both.
"""


class Answerer(Protocol):
    """Words the records of the triggered findings: ``(sentence, finding id)`` pairs, one sentence per record."""

    def word(
        self, question: str, records: Sequence[Finding]
    ) -> list[tuple[str, str]]: ...


@dataclass(frozen=True)
class Answer:
    """An answer: the kept sentences, how many were dropped, the activation record, each kept sentence's finding id
    (same order), and, when the question triggered nothing, the questions that can be asked."""

    sentences: list[str]
    dropped: int
    activation: dict[str, object]
    findings: list[str] = field(default_factory=list)
    forms: list[str] = field(default_factory=list)


def activation(grammar_hash: str, records: Sequence[Finding]) -> dict[str, object]:
    """The activation record of ``records`` under the grammar ``grammar_hash`` (the module docstring)."""
    return {
        "grammar": grammar_hash,
        "constructions": sorted({c for r in records for c in r.constructions}),
        "contributions": len({at for r in records for at in r.cells}),
        "findings": [
            {
                "finding": r.id,
                "constructions": list(r.constructions),
                "contributions": r.contributions,
            }
            for r in records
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
            [], 0, activation(grammar.hash, []), forms=question_forms(findings)
        )
    records = [replace(f, bound=bounded(f, ground)) for f in hits]
    found = verdicts(answerer.word(question, records), records, ground)
    kept = [(text, fid) for text, fid, reason in found if reason is None]
    by_id = {r.id: r for r in records}
    stated = [by_id[fid] for fid in dict.fromkeys(fid for _, fid in kept)]
    return Answer(
        [text for text, _ in kept],
        len(found) - len(kept),
        activation(grammar.hash, stated),
        findings=[fid for _, fid in kept],
    )
