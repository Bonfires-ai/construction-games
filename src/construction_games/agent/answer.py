"""The group agent's answer, in two layers: the records a question triggers, each a sentence the harness renders
(``agent.harness``), with the activation record beside them; and over them an account written by an answerer, a few
paragraphs on how the group understands the topics, each naming the records it rests on.

``answer(question, findings, grammar, answerer, ground)``:

1. The agent chooses what to read: an answerer that is a ``Chooser`` is given the question and the menu of what the
   findings hold (``menu_of``: one entry per kind and topic, with a count, no record text) and names entries by number;
   the entries read are those it names plus every entry on a topic the question names (``topics_named``), so a
   question about a topic as a whole is never narrowed to one entry of it. When it is not one, fails, or names no
   entry on the menu, the fallback selects (``triggered``: what the question names, else every finding). Each
   selected finding is rechecked against the table (``rechecks``); one that does not recheck is left out. The first ``MOST_RECORDS`` go on (the log says how many were left out, as counts). One log
   line of counts per question: entries offered, entries chosen or "fallback", records given, records left out. With
   no findings, or none left, no writer is asked: the answer has no sentences.
2. Each record gets an opaque reference, its index in this answer ("r1", "r2", …, in ``findings`` order), and is marked
   ``bound`` where its divide counts are bounds (``bounded``). An index, not a digest of the finding id: a viewpoint's
   finding id is its members' row ids, and a digest of row ids can be matched by anyone who can guess them, while an
   index says nothing beyond its place in this answer, which is all the page needs to pair a paragraph with its records
   and a record with its activation entry.
3. The records are the answer's ``sentences`` (``render``), each with its reference at the same place in
   ``references``: every record, whatever the answerer writes; and under each, at the same place in ``readings``, the
   readings it counts (``harness.readings_of``), each the kind of its place (``state``: a record can rest on several
   places), the person's words and the sentiment, and its argument when one was kept that is not bare
   (``harness.argument_row``, spec 2f; no field otherwise), no pseudonym and no id; and at the same place in ``nodes``
   the sorted ids of the group graph's nodes it counts (``_nodes_of``: its cells' columns, ``analysis.graph.node_id``,
   and the ``other`` entry of each place where it counts a reading with no category), so the page can light them.
   Every record given to the writer is listed; the page shows, and lights, those the account's paragraphs cite.
4. The answerer is given a ``Brief`` (``brief``: the question, each record's reference, kind, sentence and readings,
   each reading as its person's pseudonym, its sentiment, the person's words and their argument as text
   (``harness.argument_text``), at most ``BRIEF_READINGS`` of them
   and then how many more, so the brief stays bounded as the study grows; the seed categories the records name
   with label and claim, their quotations each with its number, and ``COUNTED``) and returns ``Draft``s: paragraphs,
   each a text, the references it rests on, and the numbers of the quotations it chooses. The real answerer is a model
   given ``ANSWERER_PROMPT`` (``roles.ModelAnswerer``); here it is a Protocol, faked in the tests. No model is called
   here.
5. ``check`` keeps a paragraph only where its rules pass; each reason a paragraph was dropped is logged with its count,
   never with text. The kept ones, in the order written, are the ``account``: each a ``Paragraph`` with its text, the
   references it named (each once, in the answer's order) and its chosen quotations, set apart from the text. A
   quotation number that is not one of the brief's is left out (logged as a count) and the paragraph stays.
   ``dropped`` counts the paragraphs dropped.
6. When the answerer raises, returns nothing, returns only paragraphs that are dropped, or returns what is not drafts
   of the declared shape (a text that is no string, quotations that are no sequence), ``AccountFailed`` is raised (the
   server says to try again); a failure is logged by the error's type alone, the dropped counts as counts. A recheck
   fault raises ``RecheckFault``: no answer.

The activation record (``activation``) holds the grammar hash, the opaque ids of the constructions behind the records
the answer shows (the forms) and, apart, of the argument rows read inside their slots (spec 2b), the number of
contributions (distinct cells) they rest on, and per record its reference, its construction ids, its argument rows' ids
and its contributions (``len(cells)``). It holds no finding id, no row id, no construction name, no
label and no text. The activation record and the answer are plain JSON (``dataclasses.asdict``): lists, never tuples.

Stated limit: a paragraph is the model's paraphrase of its records and can drift from them (spec, "Amendment,
2026-11-20", "The account of the group", 3). The harness checks only what it can check for certain, never what a
paragraph says; the records under each paragraph are how a reader checks it.
"""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Protocol, runtime_checkable

from construction_games.agent.harness import (
    Brief,
    Draft,
    Ground,
    MenuEntry,
    Quotation,
    bounded,
    brief,
    check,
    menu_of,
    readings_of,
    rechecks,
    render,
    shown,
    topics_named,
    triggered,
)
from construction_games.analysis.finding import Finding
from construction_games.analysis.graph import OTHER, node_id
from construction_games.seed.build import Grammar

__all__ = [
    "ANSWERER_PROMPT",
    "COUNTED",
    "Answer",
    "Answerer",
    "Chooser",
    "AccountFailed",
    "Paragraph",
    "activation",
    "answer",
]

_log = logging.getLogger(__name__)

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

#: the most records one question gives the answerer and shows: the first of them, in the findings' order
MOST_RECORDS = 60

#: what the answerer (a model, wired in a later task) is told, with the ``Brief`` of the question
ANSWERER_PROMPT = """\
You answer a team's question about how a group of people understand a set of topics. You are given the question; the \
records it matched, each with its reference (r1, r2, …), its kind, its sentence and the readings it counts, each a \
person's pseudonym, their sentiment and their words; the categories of the literature those records name, each with \
its label and the claim the works hold; the quotations of the works you may choose, each with its number, the label \
it is for, its work and its passage; and a line saying what every number in the records counts.

Answer the question that was asked from these records. If they do not answer it, say so in one sentence and say what \
the records do cover.

Write for a colleague who wants to understand the group: the viewpoints present and how each reasons, where they \
agree and where they pull apart, how they sit against what the literature holds, and what is thin or missing, as the \
records show it. Say it plainly, in a few short paragraphs. The records are shown to the reader under each paragraph, \
so do not restate them: say what they add up to. Reasons, objections, conditions and links are labels in the records, \
and each claim says what its label holds; a label with no claim came from what the group said, not from the works.

The readings are the people's own words: describe what they think and how each reasons from them. You may quote a \
person's words exactly, in double quotation marks, attributed only as "one person" or "another", never by the \
pseudonym. Do not invent words for anyone. Where a reading carries an argument, the indented lines under its quotation \
are the grammar's reading of it, as are the marks after the quotation: the negations, modals and hedges it found, and \
the reasons, conditions, objections and examples inside it.

Rest every paragraph on records and name them: put the references of the records it rests on in its reference field, \
never in its text. Use numbers only as the records give them, keep the words up to wherever a record has them, and \
prefer describing to tallying: this is a small group. Quote a work only by choosing one of the offered quotations by \
its number, where a work's words show what a viewpoint follows or departs from: it is shown set apart, not typed into \
the text. Put no quotation marks around a label. Say nothing the records do not support, and say so when the records \
are too thin to answer, in a paragraph that still names the records you looked at.

Return an ordered list of paragraphs, each with its text, its references and the numbers of the quotations it \
chooses, if any. A paragraph that names no record, or one you were not given, is not shown.
"""


class AccountFailed(RuntimeError):
    """The writing step gave no account: it failed, wrote nothing, or wrote only paragraphs that were dropped. The
    server says "try again" (the reason is logged, as counts)."""


@runtime_checkable
class Chooser(Protocol):
    """Chooses what to read for a question: the numbers of the menu entries (``harness.menu_of``) it wants. An
    answerer that is a ``Chooser`` is asked first; one that is not leaves the choice to the fallback."""

    def choose(self, question: str, menu: Sequence[MenuEntry]) -> list[int]: ...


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
    sentence's opaque reference (same order), the account (the paragraphs kept), the fixed line of what every number
    counts (``COUNTED``), to show under the answer, and under each record (same order) the readings it counts, each
    as the kind of its place (``state``), the person's words, the sentiment and its argument when it has one
    (``harness.shown``; no pseudonym, no id), and under each record (same order) the sorted ids of the graph's nodes
    (``analysis.graph.node_id``) it counts: the columns of its cells."""

    sentences: list[str]
    dropped: int
    activation: dict[str, object]
    references: list[str] = field(default_factory=list)
    account: list[Paragraph] = field(default_factory=list)
    counted: str = COUNTED
    readings: list[list[dict[str, object]]] = field(default_factory=list)
    nodes: list[list[str]] = field(default_factory=list)


def activation(grammar_hash: str, stated: Mapping[str, Finding]) -> dict[str, object]:
    """The activation record of the records ``stated`` (by reference, in order) under the grammar ``grammar_hash``
    (the module docstring)."""
    records = list(stated.values())
    return {
        "grammar": grammar_hash,
        "constructions": sorted({c for r in records for c in r.constructions}),
        "argument_constructions": sorted(
            {c for r in records for c in r.argument_constructions}
        ),
        "contributions": len({at for r in records for at in r.cells}),
        "records": [
            {
                "reference": reference,
                "constructions": list(r.constructions),
                "argument_constructions": list(r.argument_constructions),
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
    if not findings:
        return Answer([], 0, activation(grammar.hash, {}))
    selected, offered, chosen = _chosen(question, findings, grammar, answerer)
    standing = [f for f in selected if rechecks(f, ground)]
    if not standing:
        return Answer([], 0, activation(grammar.hash, {}))
    over = max(0, len(standing) - MOST_RECORDS)
    standing = standing[:MOST_RECORDS]
    records = {
        f"r{at}": replace(f, bound=bounded(f, ground))
        for at, f in enumerate(standing, start=1)
    }
    given = brief(question, records, ground, COUNTED)
    _log.info(
        "answer: %d entries offered, %s chosen, %d records given to the writer, %d left out",
        offered,
        "fallback" if chosen is None else chosen,
        len(records),
        over,
    )
    try:  # the model, or the shape of what it wrote, may fail: there is then no account
        kept, dropped = check(answerer.write(given), given)
        account = [_paragraph(d, records, given) for d in kept]
        left_out = sum(
            1 for d in kept for at in d.quotations if not _offered(at, given)
        )
    except Exception as error:
        _log.warning("answer: no account (the writer failed: %s)", type(error).__name__)
        raise AccountFailed() from error
    for reason, n in Counter(why for _, why in dropped).items():
        _log.info("answer: %d paragraph(s) dropped: %s", n, reason)
    if left_out:
        _log.info("answer: %d quotation number(s) not offered left out", left_out)
    if not account:
        _log.warning(
            "answer: no account (the writer gave %d paragraph(s), %d dropped)",
            len(kept) + len(dropped),
            len(dropped),
        )
        raise AccountFailed()
    return Answer(
        [render(r) for r in records.values()],
        len(dropped),
        activation(grammar.hash, records),
        references=list(records),
        account=account,
        readings=[  # every reading a record counts, though the writer was given at most BRIEF_READINGS of them
            [shown(x) for x in readings_of(r, ground)] for r in records.values()
        ],
        nodes=[_nodes_of(r, ground) for r in records.values()],
    )


def _nodes_of(record: Finding, ground: Ground) -> list[str]:
    """The sorted ids of the graph's nodes ``record`` counts: its cells' columns, and the ``other`` entry of each place
    where it counts uncategorised readings (``readings_of`` selects them: a reading with no category at the place)."""
    ids = {node_id(column) for _, column in record.cells}
    for reading in readings_of(record, ground):
        if reading.category is None:
            ids.add(node_id((reading.topic, reading.state, OTHER)))
    return sorted(ids)


def _chosen(
    question: str,
    findings: Sequence[Finding],
    grammar: Grammar,
    answerer: object,
) -> tuple[list[Finding], int, int | None]:
    """The findings to read for ``question``, how many menu entries were offered, and how many were read (None for
    the fallback). The agent chooses among the menu
    (``menu_of``) when ``answerer`` can (``Chooser``); its numbers are read leniently (a number not on the menu is
    ignored). The entries read are those it chose plus every entry on a topic the question names (``topics_named``),
    and their findings are returned in ``findings`` order. When it cannot, fails, or names no entry on the menu, the
    fallback (``triggered``: what the question names, else every finding); the first element is then the fallback's
    findings and the log line says fallback."""
    menu = menu_of(findings)
    if isinstance(answerer, Chooser):
        try:
            numbers = answerer.choose(question, list(menu))
            wanted = {n for n in numbers if type(n) is int}
        except Exception as error:
            _log.warning("answer: the choice failed (%s)", type(error).__name__)
            wanted = set()
        if any(e.number in wanted for e in menu):
            named = topics_named(question)
            entries = [
                fs for e, fs in menu.items() if e.number in wanted or e.topic in named
            ]
            picked = {id(f) for fs in entries for f in fs}
            return [f for f in findings if id(f) in picked], len(menu), len(entries)
    return triggered(question, findings, grammar), len(menu), None


def _offered(at: object, given: Brief) -> bool:
    """Whether ``at`` is the number of one of the brief's quotations: an int (never a bool) within the list."""
    return type(at) is int and 0 <= at < len(given.quotations)


def _paragraph(draft: Draft, records: Mapping[str, Finding], given: Brief) -> Paragraph:
    """``draft`` as shown: its references each once in the answer's order, its offered quotations each once in the
    order chosen."""
    named = set(draft.references)
    chosen = dict.fromkeys(at for at in draft.quotations if _offered(at, given))
    return Paragraph(
        draft.text,
        [reference for reference in records if reference in named],
        [given.quotations[at].quotation for at in chosen],
    )
