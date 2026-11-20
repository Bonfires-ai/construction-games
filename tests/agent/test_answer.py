"""The group agent's answer: the records a question triggers (each rechecked, given an opaque reference and rendered
by the harness), and an account over them written by an answerer (faked here: no model, no network) as paragraphs,
each naming the records it rests on and choosing offered quotations by number; the harness keeps a paragraph only
where its four checks pass; and the activation record beside the records.

The fixture is the findings tests' six invented people (``tests/analysis/test_findings.py``)."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterator
from dataclasses import asdict, fields, replace
from typing import cast

import pytest

from construction_games.agent.answer import (
    ANSWERER_PROMPT,
    COUNTED,
    NO_ACCOUNT,
    Answer,
    Answerer,
    Paragraph,
    activation,
    answer,
)
from construction_games.agent.harness import (
    FAULT,
    NO_RECORD,
    QUOTE_MARK,
    Brief,
    Claim,
    Draft,
    Numbered,
    Offer,
    Quotation,
    RecheckFault,
    ground_of,
    question_forms,
)
from construction_games.analysis import findings
from construction_games.analysis.categories import CategorySet
from construction_games.analysis.findings import (
    Finding,
    all_findings,
    construction_names,
)
from construction_games.analysis.table import Table
from construction_games.seed.model import Seed
from tests.agent.test_harness import (
    GROUND,
    RAISED,
    RENDERED,
    SPLIT,
    fill_texts,
    grammar,
)
from tests.analysis.test_findings import CATEGORIES, SEED, TABLE, six

FOUND = all_findings(TABLE, SEED, CATEGORIES)
DECENTRALIZATION_CONSENSUS = "what does the group agree on about decentralization"
ETHEREUM_SPLIT = "where does the group split on ethereum"
VIEWPOINTS = "which viewpoints does the group hold"


def quoted(id: str, work: str) -> Quotation:
    """The fixture's one quotation of the seed category ``id``, marked with its label."""
    return Quotation(
        work, "chapter one", f"an invented passage for {id}", on=f"label of {id}"
    )


class Scripted:
    """An answerer that writes the paragraphs it was given to write, and keeps what it was given."""

    def __init__(self, *written: Draft):
        self.written: list[Draft] = list(written)
        self.given: list[Brief] = []

    def write(self, brief: Brief) -> list[Draft]:
        self.given.append(brief)
        return list(self.written)


class Silent:
    """An answerer that counts the times it is asked."""

    def __init__(self) -> None:
        self.asked: int = 0

    def write(self, brief: Brief) -> list[Draft]:
        del brief
        self.asked += 1
        return []


class Failing:
    """An answerer whose model fails, with private words in its error."""

    def write(self, brief: Brief) -> list[Draft]:
        del brief
        raise RuntimeError("zqx private words")


def test_scripted_answerers_are_answerers():
    answerers: list[Answerer] = [Scripted(), Silent(), Failing()]
    assert len(answerers) == 3


def test_the_answerer_is_given_the_question_records_claims_quotations_and_what_is_counted():
    """Ruling 2: the question; per record its reference, kind and rendered sentence; the seed categories the records
    name, each once in the order the records name them, with label and claim; their quotations in one list, each sent
    with its number (from 0) and the label it is for, its work and passage; and the fixed line of what a count covers.
    Nothing else."""
    said = Scripted()
    _ = answer(ETHEREUM_SPLIT, FOUND, grammar(), said, GROUND)
    (given,) = said.given
    assert given == Brief(
        question=ETHEREUM_SPLIT,
        records=(
            Offer("r1", "divides", RENDERED[RAISED]),
            Offer("r2", "divides", RENDERED[SPLIT]),
        ),
        claims=tuple(
            Claim(f"label of {id}", f"the claim of {id}")
            for id in ("o-fees", "p-neutral", "r-open", "p-captured")
        ),
        quotations=(
            Numbered(0, quoted("o-fees", "w-two")),
            Numbered(1, quoted("p-neutral", "w-one")),
            Numbered(2, quoted("r-open", "w-one")),
            Numbered(3, quoted("p-captured", "w-two")),
        ),
        counted=COUNTED,
    )
    assert [f.name for f in fields(Brief)] == [
        "question",
        "records",
        "claims",
        "quotations",
        "counted",
    ]
    assert [f.name for f in fields(Offer)] == ["reference", "kind", "sentence"]
    assert [f.name for f in fields(Claim)] == ["label", "text"]
    assert [f.name for f in fields(Numbered)] == ["number", "quotation"]
    assert asdict(given)["quotations"][3] == {
        "number": 3,
        "quotation": {
            "work": "w-two",
            "passage": "chapter one",
            "text": "an invented passage for p-captured",
            "on": "label of p-captured",
        },
    }


def test_the_records_are_every_triggered_record_and_the_account_its_kept_paragraphs():
    """Two layers: every triggered record's sentence, rendered by the harness and in reference order, whatever the
    answerer wrote; and the account, the paragraphs that rest on offered records, in the order written. A paragraph
    with no reference, or with one not offered, is dropped and the rest are kept."""
    said = Scripted(
        Draft("The group divides on what the tool is for.", ("r2",)),
        Draft("A paragraph that rests on nothing.", ()),
        Draft("A paragraph that rests on a record not offered.", ("r1", "r9")),
        Draft("Those who hold it neutral give a reason.", ("r1",), (1,)),
    )
    found = answer(ETHEREUM_SPLIT, FOUND, grammar(), said, GROUND)
    assert (found.sentences, found.references) == (
        [RENDERED[RAISED], RENDERED[SPLIT]],
        ["r1", "r2"],
    )
    assert found.account == [
        Paragraph("The group divides on what the tool is for.", ["r2"], []),
        Paragraph(
            "Those who hold it neutral give a reason.",
            ["r1"],
            [quoted("p-neutral", "w-one")],
        ),
    ]
    assert (found.dropped, found.note, found.forms) == (2, "", [])
    assert [
        r["reference"]
        for r in cast(list[dict[str, object]], found.activation["records"])
    ] == ["r1", "r2"]


def test_a_quotation_number_not_offered_is_left_out_and_the_paragraph_kept(
    caplog: pytest.LogCaptureFixture,
):
    """A paragraph chooses quotations by their number in the brief's one list (0 to 3 here). A number that is not one
    of them (past the end, negative, a bool) leaves out only that quotation, and is logged as a count; the paragraph
    stays, its other choices in the order chosen, each once."""
    caplog.set_level(logging.INFO)
    # True hashes as 1: the bool is left out and the 1 after it is still chosen
    said = Scripted(
        Draft(
            "Two quotations kept, three slips left out.",
            ("r1",),
            (3, 9, -1, True, 1, 3),
        )
    )
    found = answer(ETHEREUM_SPLIT, FOUND, grammar(), said, GROUND)
    assert found.account == [
        Paragraph(
            "Two quotations kept, three slips left out.",
            ["r1"],
            [quoted("p-captured", "w-two"), quoted("p-neutral", "w-one")],
        )
    ]
    assert (found.dropped, found.note) == (0, "")
    assert "3 quotation number" in caplog.text
    assert "slips" not in caplog.text


def test_a_paragraphs_records_are_exactly_the_ones_it_named_in_the_answers_order():
    said = Scripted(
        Draft("Both records, named backwards and twice.", ("r2", "r1", "r2"))
    )
    found = answer(ETHEREUM_SPLIT, FOUND, grammar(), said, GROUND)
    assert [p.references for p in found.account] == [["r1", "r2"]]


@pytest.mark.parametrize(
    "text",
    [
        "The group has “typed words” for it.",
        'The group has "typed words" for it.',
        "The group has «typed words» for it.",
        "The group has „typed words“ for it.",
        "The group has 「typed words」 for it.",
        "The group has 『typed words』 for it.",
    ],
)
def test_a_double_quotation_mark_in_the_text_drops_the_paragraph(text: str):
    """Quoting is done by choosing an offered quotation, shown set apart: a double quotation mark (or a corner bracket)
    in the text drops the paragraph."""
    said = Scripted(Draft(text, ("r1",)), Draft("The one meaning stands.", ("r1",)))
    found = answer(DECENTRALIZATION_CONSENSUS, FOUND, grammar(), said, GROUND)
    assert [p.text for p in found.account] == ["The one meaning stands."]
    assert found.dropped == 1


def test_an_apostrophe_or_a_single_quote_never_drops_the_paragraph():
    """Prose about a group reaches for possessives: the holders', the sides’, the group's. A single quote or an
    apostrophe, at a word's edge or inside it, drops nothing."""
    texts = [
        "The holders' reasons differ: one side sees a neutral tool.",
        "Both sides’ reasons rest on cost.",
        "The group's view of it is one meaning.",
        "Some call it 'plain' and leave it there.",
        "Some call it ‘plain’ and leave it there.",
    ]
    said = Scripted(*(Draft(text, ("r1",)) for text in texts))
    found = answer(DECENTRALIZATION_CONSENSUS, FOUND, grammar(), said, GROUND)
    assert [p.text for p in found.account] == texts
    assert found.dropped == 0


def test_four_words_in_a_row_of_a_contributors_text_drop_the_paragraph():
    """Every fill of this fixture reads "the fees run far too high n.k": four of its words in a row drop a paragraph,
    whatever their case and punctuation; three are let through."""
    private = six(words="the fees run far too high")
    table = private.table()
    ground = ground_of(private.sessions, table, SEED, CATEGORIES)
    said = Scripted(
        Draft("The Fees, run far apart here.", ("r1",)),
        Draft("Here the fees run high, and the group divides.", ("r1",)),
    )
    found = answer(
        ETHEREUM_SPLIT, all_findings(table, SEED, CATEGORIES), grammar(), said, ground
    )
    assert [p.text for p in found.account] == [
        "Here the fees run high, and the group divides."
    ]
    assert found.dropped == 1


@pytest.mark.parametrize(
    ("said", "restated", "echoed"),
    [
        # a run of a record's sentence (r1 renders "label of p-neutral")
        (
            "i would say label of p-neutral fits me",
            "Three hold label of p-neutral, and two of them object to fees.",
            "Some would say label of p-neutral fits them.",
        ),
        # a run of a claim's text
        (
            "i hold the claim of p-neutral",
            "Their view is the claim of p-neutral.",
            "They hold the claim of p-neutral.",
        ),
    ],
)
def test_a_run_the_brief_itself_holds_is_no_contributors_run(
    said: str, restated: str, echoed: str
):
    """Every fill of the fixture echoes words the brief also gives the model. A paragraph that restates them, words
    the reader sees anyway in the records or the literature, is kept; one that carries a run of the person's own words
    the brief does not hold is still dropped (the review's p7)."""
    private = six(words=said)
    table = private.table()
    ground = ground_of(private.sessions, table, SEED, CATEGORIES)
    writer = Scripted(Draft(restated, ("r1",)), Draft(echoed, ("r1",)))
    found = answer(
        ETHEREUM_SPLIT, all_findings(table, SEED, CATEGORIES), grammar(), writer, ground
    )
    assert [p.text for p in found.account] == [restated]
    assert found.dropped == 1


def test_a_failing_answerer_gives_the_records_and_the_note(
    caplog: pytest.LogCaptureFixture,
):
    """The model fails, returns nothing, returns only paragraphs that are dropped, or returns drafts of the wrong shape
    (no text, quotations that are no list, no list at all): the answer is the records alone, with the fixed note, and
    no forms. A failure is logged by its type alone."""
    caplog.set_level(logging.WARNING)
    failed = answer(ETHEREUM_SPLIT, FOUND, grammar(), Failing(), GROUND)
    nothing = answer(ETHEREUM_SPLIT, FOUND, grammar(), Scripted(), GROUND)
    dropped = answer(
        ETHEREUM_SPLIT, FOUND, grammar(), Scripted(Draft("x", ("r9",))), GROUND
    )
    no_text = Scripted(Draft(cast(str, cast(object, None)), ("r1",)))
    no_list = Scripted(
        Draft("zqx kept text", ("r1",), cast(tuple[int, ...], cast(object, 3)))
    )
    not_drafts = Scripted()
    not_drafts.written = cast(list[Draft], [None])
    malformed = [
        answer(ETHEREUM_SPLIT, FOUND, grammar(), writer, GROUND)
        for writer in (no_text, no_list, not_drafts)
    ]
    for alone in (failed, nothing, dropped, *malformed):
        assert (alone.sentences, alone.references) == (
            [RENDERED[RAISED], RENDERED[SPLIT]],
            ["r1", "r2"],
        )
        assert (alone.account, alone.note, alone.forms) == ([], NO_ACCOUNT, [])
    assert (failed.dropped, nothing.dropped, dropped.dropped) == (0, 0, 1)
    assert [a.dropped for a in malformed] == [0, 0, 0]
    assert "RuntimeError" in caplog.text and "TypeError" in caplog.text
    assert "zqx" not in caplog.text
    assert "zqx" not in json.dumps(asdict(failed))


def test_the_reasons_paragraphs_were_dropped_are_logged_with_their_counts(
    caplog: pytest.LogCaptureFixture,
):
    """Each fixed reason with how many paragraphs it dropped, never their text: what tunes the prompt once a model is
    wired."""
    caplog.set_level(logging.INFO)
    said = Scripted(
        Draft("zqx one", ()),
        Draft("zqx two", ("r9",)),
        Draft("zqx “three”", ("r1",)),
        Draft("Kept.", ("r1",)),
    )
    found = answer(ETHEREUM_SPLIT, FOUND, grammar(), said, GROUND)
    assert found.dropped == 3
    logged = [r.getMessage() for r in caplog.records]
    assert any("2" in m and NO_RECORD in m for m in logged)
    assert any("1" in m and QUOTE_MARK in m for m in logged)
    assert "zqx" not in caplog.text


def test_unmatched_question_says_what_can_be_asked():
    """Nothing triggered: no answerer is asked, and the answer lists the questions the findings can answer."""
    silent = Silent()
    found = answer("what is the weather like", FOUND, grammar(), silent, GROUND)
    assert silent.asked == 0
    assert found == Answer(
        sentences=[],
        dropped=0,
        activation={
            "grammar": "g-test",
            "constructions": [],
            "contributions": 0,
            "records": [],
        },
        references=[],
        account=[],
        forms=question_forms(FOUND),
        note="",
    )
    assert ETHEREUM_SPLIT in found.forms


def test_a_record_that_no_longer_rechecks_is_neither_offered_nor_shown():
    """A triggered record that does not recheck against the table is left out before anything is offered: the rest
    are numbered from r1."""
    tampered = replace(
        record_of(RAISED), text_slots={**record_of(RAISED).text_slots, "n": 5}
    )
    stale = [tampered if f.id == RAISED else f for f in FOUND]
    said = Scripted(Draft("The group divides.", ("r1",)))
    found = answer(ETHEREUM_SPLIT, stale, grammar(), said, GROUND)
    assert said.given[0].records == (Offer("r1", "divides", RENDERED[SPLIT]),)
    assert (found.sentences, found.references) == ([RENDERED[SPLIT]], ["r1"])


def record_of(id: str) -> Finding:
    return next(f for f in FOUND if f.id == id)


def test_every_answer_carries_what_is_counted_beside_its_sentences():
    """One fixed line, its own field, in every answer, in words a team member reads without a glossary: what every
    number counts (the table's ``counts``: what a person said stands until they reject or correct it; what could not
    be placed in their view is left out). It is never inside a sentence."""
    assert COUNTED == (
        "Every number counts what people said, read from their own words, leaving out what a person rejected or "
        "corrected and what does not connect to the rest of their view."
    )
    shown = answer(
        ETHEREUM_SPLIT, FOUND, grammar(), Scripted(Draft("x", ("r1",))), GROUND
    )
    unmatched = answer("what is the weather like", FOUND, grammar(), Silent(), GROUND)
    nothing = answer(ETHEREUM_SPLIT, FOUND, grammar(), Scripted(), GROUND)
    assert {a.counted for a in (shown, unmatched, nothing)} == {COUNTED}
    assert not any(COUNTED in s for s in shown.sentences)


def test_the_answer_round_trips_through_json():
    """The answer is plain JSON: lists, never tuples, all the way down, its account's quotations included."""
    said = Scripted(Draft("Two records and one quotation.", ("r1", "r2"), (3,)))
    found = answer(ETHEREUM_SPLIT, FOUND, grammar(), said, GROUND)
    plain = asdict(found)
    assert json.loads(json.dumps(plain)) == plain
    assert plain["account"] == [
        {
            "text": "Two records and one quotation.",
            "references": ["r1", "r2"],
            "quotations": [
                {
                    "work": "w-two",
                    "passage": "chapter one",
                    "text": "an invented passage for p-captured",
                    "on": "label of p-captured",
                }
            ],
        }
    ]


def _strings(value: object) -> Iterator[str]:
    """Every string in a JSON value, keys included."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, inner in cast(dict[object, object], value).items():
            yield str(key)
            yield from _strings(inner)
    elif isinstance(value, list):
        for inner in cast(list[object], value):
            yield from _strings(inner)


def _whole(word: str, text: str) -> bool:
    return re.search(rf"(?<![^\W_]){re.escape(word)}(?![^\W_])", text) is not None


def test_activation_has_no_text_fields():
    """A viewpoint (whose finding id is its members' row ids) and a consensus, with distinctive words in every fill and
    every construction name: the activation record round-trips through JSON and holds opaque references, construction
    ids, counts and the grammar hash; no finding id, row id, construction name or fill text; and so does the answer."""
    private = six(words="zqx private words", name="qzv-slug-of-words")
    table = private.table()
    found = all_findings(table, SEED, CATEGORIES)
    ground = ground_of(private.sessions, table, SEED, CATEGORIES)
    asked = answer(
        VIEWPOINTS, found, grammar(), Scripted(Draft("x", ("r1", "r2"))), ground
    )
    assert len(asked.sentences) == 2 and asked.references == ["r1", "r2"]
    record = asked.activation
    assert json.loads(json.dumps(record)) == record
    assert set(record) == {"grammar", "constructions", "contributions", "records"}
    names = set(construction_names(table).values())
    texts = set(fill_texts(private.sessions))
    out = json.dumps(asdict(asked))
    assert not any(s in names or s in texts for s in _strings(record))
    assert "zqx" not in out and "qzv" not in out and "viewpoints:" not in out
    assert not any(_whole(row, out) for row in table.rows)
    assert not any(f.id in out for f in found)
    constructions = record["constructions"]
    assert isinstance(constructions, list) and constructions
    assert all(str(c).startswith("cx-") for c in cast(list[object], constructions))


def test_nothing_given_to_the_answerer_holds_a_person_a_row_a_finding_id_or_a_contributors_words():
    private = six(words="zqx private words", name="qzv-slug-of-words")
    table = private.table()
    found = all_findings(table, SEED, CATEGORIES)
    ground = ground_of(private.sessions, table, SEED, CATEGORIES)
    for question in (VIEWPOINTS, ETHEREUM_SPLIT, DECENTRALIZATION_CONSENSUS):
        said = Scripted()
        _ = answer(question, found, grammar(), said, ground)
        (given,) = said.given
        shown = repr(given)
        assert given.records
        assert "zqx" not in shown and "qzv" not in shown
        assert not any(_whole(row, shown) for row in table.rows)
        assert not any(f.id in shown for f in found)


def test_the_offer_of_a_bounds_divide_says_up_to():
    said = Scripted()
    _ = answer(ETHEREUM_SPLIT, FOUND, grammar(), said, GROUND)
    by_ref = {o.reference: o.sentence for o in said.given[0].records}
    assert by_ref["r2"] == RENDERED[SPLIT] and "up to 2 of the 6" in by_ref["r2"]


def test_the_activation_record_of_nothing_stated():
    assert activation("g-test", {}) == {
        "grammar": "g-test",
        "constructions": [],
        "contributions": 0,
        "records": [],
    }


def test_a_recheck_fault_fails_the_whole_answer(monkeypatch: pytest.MonkeyPatch):
    """A finding kind that fails for a reason of its own is a fault: the answer is withheld with a fixed message, and
    no original exception travels with it (neither as cause nor as context)."""

    def broken(table: Table, seed: Seed, categories: CategorySet) -> list[Finding]:
        del table, seed, categories
        raise RuntimeError("zqx private words")

    monkeypatch.setitem(findings._BY_KIND, "consensus", broken)  # pyright: ignore[reportPrivateUsage]
    with pytest.raises(RecheckFault) as fault:
        _ = answer(
            DECENTRALIZATION_CONSENSUS,
            FOUND,
            grammar(),
            Scripted(Draft("x", ("r1",))),
            GROUND,
        )
    assert str(fault.value) == FAULT
    assert fault.value.__cause__ is None and fault.value.__context__ is None


@pytest.mark.parametrize(
    "rule",
    [
        # ruling 3, in its order
        "Write for a colleague who wants to understand the group",
        "the viewpoints present and how each reasons",
        "where they agree and where they pull apart",
        "how they sit against what the literature holds",
        "what is thin or missing",
        "Say it plainly, in a few short paragraphs",
        "Rest every paragraph on records and name them",
        "Use numbers only as the records give them",
        "prefer describing to tallying",
        "this is a small group",
        "Quote a work only by choosing one of the offered quotations",
        "it is shown set apart, not typed into the text",
        "Say nothing the records do not support",
        "say so when the records are too thin to answer",
        # fix round 1: the records are shown under each paragraph; references stay out of the text; a thin answer
        # still names its records
        "records are shown to the reader under each paragraph, so do not restate them: say what they add up to",
        "in its reference field, never in its text",
        "in a paragraph that still names the records you looked at",
        # the review's proposed lines kept
        "a label with no claim came from what the group said, not from the works",
        "keep the words up to wherever a record has them",
        "where a work's words show what a viewpoint follows or departs from",
        # what the harness checks, and the shape of the reply
        "Write no quotation marks at all",
        "Return an ordered list of paragraphs",
    ],
)
def test_the_answerers_prompt_says_each_instruction(rule: str):
    assert rule in ANSWERER_PROMPT


@pytest.mark.parametrize(
    "removed", ["apostrophe", "possessive", "whose label is in the records"]
)
def test_the_answerers_prompt_says_nothing_of_possessives_or_of_scoped_quotations(
    removed: str,
):
    assert removed not in ANSWERER_PROMPT
