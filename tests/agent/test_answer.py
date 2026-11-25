"""The group agent's answer: the records a question triggers (each rechecked, given an opaque reference and rendered
by the harness), and an account over them written by an answerer (faked here: no model, no network) as paragraphs,
each naming the records it rests on and choosing offered quotations by number; the harness keeps a paragraph only
where its checks pass; and the activation record beside the records.

The fixture is the findings tests' six invented people (``tests/analysis/test_findings.py``)."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterator, Sequence
from dataclasses import asdict, fields, replace
from typing import cast

import pytest

from construction_games.agent.answer import (
    ANSWERER_PROMPT,
    COUNTED,
    AccountFailed,
    Answerer,
    Paragraph,
    activation,
    answer,
)
from construction_games.agent.harness import (
    BRIEF_READINGS,
    FAULT,
    NO_RECORD,
    PSEUDONYM,
    Brief,
    Claim,
    Draft,
    MenuEntry,
    Numbered,
    Offer,
    Quotation,
    Reading,
    RecheckFault,
    argument_row,
    brief,
    ground_of,
    menu_of,
    readings_of,
    render,
)
from construction_games.argument.outline import bare
from construction_games.analysis import findings
from construction_games.analysis.categories import CategorySet
from construction_games.analysis.findings import (
    Finding,
    all_findings,
    construction_names,
)
from construction_games.analysis.snapshot import readings
from construction_games.analysis.table import Table
from construction_games.seed.model import Seed
from tests.agent.test_harness import (
    GROUND,
    RAISED,
    RENDERED,
    SPLIT,
    TRUST,
    TRUSTED,
    fill_texts,
    grammar,
)
from tests.analysis.test_findings import CATEGORIES, SEED, SIX, TABLE, six
from tests.analysis.test_table import by_words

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
    said = Scripted(Draft("A paragraph.", ("r1",)))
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
    assert [f.name for f in fields(Offer)] == [
        "reference",
        "kind",
        "sentence",
        "readings",
        "more",
    ]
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
    assert found.dropped == 2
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
    assert found.dropped == 0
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
        "One person has “typed words” for it.",
        'One person has "typed words" for it.',
        "One person has «typed words» for it.",
        "One person has „typed words“ for it.",
    ],
)
def test_a_paragraph_may_quote_a_persons_words_in_double_quotation_marks(text: str):
    """Replaces "a double quotation mark drops the paragraph" (the operator's decision of 2026-11-20): the agent may
    quote what a person said, in double quotation marks, attributed as one person or another."""
    said = Scripted(Draft(text, ("r1",)), Draft("The one meaning stands.", ("r1",)))
    found = answer(DECENTRALIZATION_CONSENSUS, FOUND, grammar(), said, GROUND)
    assert [p.text for p in found.account] == [text, "The one meaning stands."]
    assert found.dropped == 0


def test_a_paragraph_quoting_four_words_of_a_person_is_kept_and_one_naming_a_pseudonym_is_dropped():
    """Replaces "four words in a row of a contributor's text drop the paragraph": the agent may quote a person exactly.
    A paragraph that names a person by the brief's pseudonym (``P`` and digits as a word) is dropped instead."""
    private = six(words="the fees run far too high")
    table = private.table()
    ground = ground_of(private.sessions, table, SEED, CATEGORIES)
    said = Scripted(
        Draft(
            'One person says "the fees run far too high", and another agrees.', ("r1",)
        ),
        Draft("P2 says the fees run far too high.", ("r1",)),
    )
    found = answer(
        ETHEREUM_SPLIT, all_findings(table, SEED, CATEGORIES), grammar(), said, ground
    )
    assert [p.text for p in found.account] == [
        'One person says "the fees run far too high", and another agrees.'
    ]
    assert found.dropped == 1


def test_the_answer_carries_under_each_record_its_readings_with_no_pseudonym_or_id():
    """The page shows, under a record, the readings it counts: the kind of the reading's place (its state), the
    person's words and the sentiment, no pseudonym, no row and no person id; the writer is given the same readings
    under each record, with the pseudonyms. A record can rest on several places, so each reading carries its own."""
    counted = readings(
        SIX.sessions, by_words(SIX.found), lambda fill, topic: "critical"
    )
    place = {r.words: r.state for r in counted}
    ground = replace(GROUND, readings=counted)
    said = Scripted(Draft("A paragraph.", ("r1",)))
    found = answer(DECENTRALIZATION_CONSENSUS, FOUND, grammar(), said, ground)
    assert len(found.readings) == len(found.references) == len(said.given[0].records)
    for offer, shown in zip(said.given[0].records, found.readings, strict=True):
        assert offer.readings
        assert shown == [
            {"state": place[r.words], "words": r.words, "sentiment": r.sentiment}
            for r in offer.readings
        ]
    out = json.dumps(asdict(found)["readings"])
    assert not re.search(r"\bP\d+\b", out)
    assert not any(_whole(row, out) for row in TABLE.rows)


def test_a_reading_under_a_record_carries_its_argument_for_the_page_and_a_bare_one_carries_none():
    """A reading whose argument was kept is shown with it (``argument_row``: its marks and its relations, in the
    person's own words, no id, no score, no key); one with none kept, or a bare one, is exactly as before."""
    record = next(f for f in FOUND if f.cells)
    row, (topic, state, category) = record.cells[0]
    argued = Reading(row, "P1", topic, state, category, "neutral", TRUST, TRUSTED)
    plain = Reading(row, "P2", topic, state, category, None, "it is plain")
    whole = Reading(
        row, "P3", topic, state, category, None, "kept whole", bare("kept whole")
    )
    ground = replace(GROUND, readings=(argued, plain, whole))
    said = Scripted(Draft("A paragraph.", ("r1",)))
    found = answer("anything", [record], grammar(), said, ground)
    assert found.readings == [
        [
            {
                "state": state,
                "words": TRUST,
                "sentiment": "neutral",
                "argument": argument_row(TRUSTED),
            },  # fmt: skip
            {"state": state, "words": "it is plain", "sentiment": None},
            {"state": state, "words": "kept whole", "sentiment": None},
        ]
    ]
    out = json.dumps(asdict(found)["readings"])
    assert not re.search(r"\bP\d+\b", out) and row not in out and "cx" not in out
    # the writer is given the same reading with its argument as text
    assert said.given[0].records[0].readings[0].argument.startswith(f"“{TRUST}”")


def test_each_reading_under_a_record_resting_on_several_places_carries_its_own():
    """A record can rest on cells of several places (a viewpoint: a meaning and a position): each reading under it
    carries the state of the place it was read at, not one kind for the whole record."""
    counted = readings(SIX.sessions, by_words(SIX.found), lambda fill, topic: None)
    ground = replace(GROUND, readings=counted)
    record = next(f for f in FOUND if len({cell[1][1] for cell in f.cells}) > 1)
    said = Scripted(Draft("A paragraph.", ("r1",)))
    found = answer("anything", [record], grammar(), said, ground)
    assert found.readings == [
        [
            {"state": r.state, "words": r.words, "sentiment": r.sentiment}
            for r in readings_of(record, ground)
        ]
    ]
    assert len({r["state"] for r in found.readings[0]}) > 1


def test_the_writer_is_given_at_most_eight_readings_a_record_and_the_page_shows_them_all():
    """The brief carries at most ``BRIEF_READINGS`` (eight) readings under a record, then how many more it counts
    (``Offer.more``: "and n more readings", a count); the page shows every reading the record counts."""
    record = next(f for f in FOUND if f.cells)
    row, (topic, state, category) = record.cells[0]
    many = tuple(
        Reading(row, "P1", topic, state, category, "neutral", f"invented words {n}")
        for n in range(10)
    )
    ground = replace(GROUND, readings=many)
    [offer] = brief("anything", {"r1": record}, ground, COUNTED).records
    assert BRIEF_READINGS == 8
    assert [s.words for s in offer.readings] == [r.words for r in many[:8]]
    assert offer.more == 2
    said = Scripted(Draft("A paragraph.", ("r1",)))
    found = answer("anything", [record], grammar(), said, ground)
    assert said.given[0].records[0].more == 2
    assert [shown["words"] for shown in found.readings[0]] == [r.words for r in many]


def test_a_failing_answerer_gives_no_account_and_no_records(
    caplog: pytest.LogCaptureFixture,
):
    """The model fails, returns nothing, returns only paragraphs that are dropped, or returns drafts of the wrong shape
    (no text, quotations that are no list, no list at all): ``AccountFailed`` (the server says try again), no records.
    A failure is logged by its type alone."""
    caplog.set_level(logging.WARNING)
    no_text = Scripted(Draft(cast(str, cast(object, None)), ("r1",)))
    no_list = Scripted(
        Draft("zqx kept text", ("r1",), cast(tuple[int, ...], cast(object, 3)))
    )
    not_drafts = Scripted()
    not_drafts.written = cast(list[Draft], [None])
    writers = (
        Failing(),
        Scripted(),
        Scripted(Draft("x", ("r9",))),
        no_text,
        no_list,
        not_drafts,
    )
    for writer in writers:
        with pytest.raises(AccountFailed):
            _ = answer(ETHEREUM_SPLIT, FOUND, grammar(), writer, GROUND)
    assert "RuntimeError" in caplog.text and "TypeError" in caplog.text
    assert "1 dropped" in caplog.text
    assert "zqx" not in caplog.text


def test_the_reasons_paragraphs_were_dropped_are_logged_with_their_counts(
    caplog: pytest.LogCaptureFixture,
):
    """Each fixed reason with how many paragraphs it dropped, never their text: what tunes the prompt once a model is
    wired."""
    caplog.set_level(logging.INFO)
    said = Scripted(
        Draft("zqx one", ()),
        Draft("zqx two", ("r9",)),
        Draft("zqx P3 three", ("r1",)),
        Draft("Kept.", ("r1",)),
    )
    found = answer(ETHEREUM_SPLIT, FOUND, grammar(), said, GROUND)
    assert found.dropped == 3
    logged = [r.getMessage() for r in caplog.records]
    assert any("2" in m and NO_RECORD in m for m in logged)
    assert any("1" in m and PSEUDONYM in m for m in logged)
    assert "zqx" not in caplog.text


def test_no_findings_at_all_is_the_plain_line_and_no_call():
    """Replaces "an unmatched question makes no call": only an analysis with no findings makes none."""
    silent = Silent()
    found = answer("what is the weather like", [], grammar(), silent, GROUND)
    assert silent.asked == 0
    assert (found.sentences, found.account) == ([], [])


def test_a_question_no_form_reads_and_naming_nothing_gets_every_finding_and_one_call():
    said = Scripted(Draft("The group is varied.", ("r1",)))
    found = answer("what is the weather like", FOUND, grammar(), said, GROUND)
    assert len(said.given) == 1
    assert len(found.sentences) == len(FOUND) == len(said.given[0].records)
    assert found.account == [Paragraph("The group is varied.", ["r1"], [])]


def test_an_overview_answers_with_each_finding_of_the_topic_once():
    """A question naming a topic gets that topic's findings only, each rendered once."""
    said = Scripted(Draft("The group reads it plainly.", ("r1",)))
    found = answer(
        "how does the group understand decentralization", FOUND, grammar(), said, GROUND
    )
    topic = [f for f in FOUND if f.topic == "decentralization"]
    assert len(found.sentences) == len(topic) == len(set(found.sentences))
    assert found.references == [f"r{n}" for n in range(1, len(topic) + 1)]
    assert found.account == [Paragraph("The group reads it plainly.", ["r1"], [])]


class Choosing(Scripted):
    """A writer that also chooses: it picks the menu numbers it was given to pick, and keeps what it was offered."""

    def __init__(self, picks: object, *written: Draft):
        super().__init__(*written)
        self.picks: object = picks
        self.offered: list[tuple[str, list[MenuEntry]]] = []

    def choose(self, question: str, menu: Sequence[MenuEntry]) -> list[int]:
        self.offered.append((question, list(menu)))
        if isinstance(self.picks, Exception):
            raise self.picks
        return cast(list[int], self.picks)


def test_a_choice_of_two_entries_gives_exactly_their_findings_to_the_writer(
    caplog: pytest.LogCaptureFixture,
):
    caplog.set_level(logging.INFO)
    menu = menu_of(FOUND)
    two = list(menu)[:2]
    wanted = {f.id for e in two for f in menu[e]}
    writer = Choosing([two[0].number, two[1].number], Draft("Both.", ("r1",)))
    found = answer("anything at all", FOUND, grammar(), writer, GROUND)
    expected = [f.id for f in FOUND if f.id in wanted]
    assert len(found.sentences) == len(expected)
    assert [r.reference for r in writer.given[0].records] == [
        f"r{n}" for n in range(1, len(expected) + 1)
    ]
    assert (
        f"{len(menu)} entries offered, 2 chosen, {len(expected)} records" in caplog.text
    )


def test_a_choice_reads_every_entry_on_a_topic_the_question_names(
    caplog: pytest.LogCaptureFixture,
):
    """The entries read are those chosen plus every entry on a topic the question names: one entry of another topic
    chosen for a question about decentralization as a whole still reads every decentralization entry. The log line's
    "chosen" counts the entries read."""
    caplog.set_level(logging.INFO)
    menu = menu_of(FOUND)
    other = next(e for e in menu if e.topic == "ethereum")
    read = [e for e in menu if e.topic == "decentralization" or e == other]
    writer = Choosing([other.number], Draft("All of it.", ("r1",)))
    question = "what is missing from what people said about decentralization"
    found = answer(question, FOUND, grammar(), writer, GROUND)
    wanted = {f.id for e in read for f in menu[e]}
    assert len(found.sentences) == len([f for f in FOUND if f.id in wanted])
    assert f"{len(menu)} entries offered, {len(read)} chosen" in caplog.text


@pytest.mark.parametrize(
    "picks", [[], [0, 999, -1], [True], RuntimeError("zqx private")], ids=str
)
def test_an_unusable_choice_falls_back_and_the_log_says_so(
    picks: object, caplog: pytest.LogCaptureFixture
):
    caplog.set_level(logging.INFO)
    named = Choosing(picks, Draft("x", ("r1",)))
    found = answer(
        "how does the group understand decentralization",
        FOUND,
        grammar(),
        named,
        GROUND,
    )
    topic = [f for f in FOUND if f.topic == "decentralization"]
    assert len(found.sentences) == len(topic)
    assert "fallback chosen" in caplog.text and "zqx" not in caplog.text
    nothing = Choosing(picks, Draft("x", ("r1",)))
    found = answer("what is the weather like", FOUND, grammar(), nothing, GROUND)
    assert len(found.sentences) == len(FOUND)


def test_the_menu_is_one_entry_per_kind_and_topic_with_findings_and_no_record_text():
    menu = menu_of(FOUND)
    assert len({(e.kind, e.topic) for e in menu}) == len(menu)
    assert {(f.kind and _kind(f.kind), f.topic) for f in FOUND} == {
        (e.kind, e.topic) for e in menu
    }
    assert [e.number for e in menu] == list(range(1, len(menu) + 1))
    assert sum(e.count for e in menu) == len(FOUND)
    text = json.dumps([asdict(e) for e in menu])
    assert not any(render(f) in text for f in FOUND)
    assert not any(f.id in text for f in FOUND)


def _kind(kind: str) -> str:
    return "viewpoints" if kind == "viewpoints_not_separable" else kind


def test_a_choice_that_fails_with_findings_present_still_writes_the_account():
    found = answer(
        "anything",
        FOUND,
        grammar(),
        Choosing(RuntimeError("x"), Draft("A.", ("r1",))),
        GROUND,
    )
    assert [p.text for p in found.account] == ["A."]


def test_the_prompt_says_to_answer_the_question_and_to_say_when_the_records_do_not():
    assert "Answer the question that was asked from these records." in ANSWERER_PROMPT
    assert "say so in one sentence and say what the records do cover" in ANSWERER_PROMPT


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
    unmatched = answer(
        "what is the weather like",
        FOUND,
        grammar(),
        Scripted(Draft("x", ("r1",))),
        GROUND,
    )
    assert {a.counted for a in (shown, unmatched)} == {COUNTED}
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
    ids, counts and the grammar hash; no finding id, row id, construction name or fill text; and the answer holds no
    finding id, row id or construction name either (a reading's words, under its record, come from the snapshot's
    readings, which this ground does not hold)."""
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
    assert set(record) == {
        "grammar",
        "constructions",
        "argument_constructions",
        "contributions",
        "records",
    }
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


def test_nothing_given_to_the_answerer_holds_a_person_a_row_or_a_finding_id():
    """Replaces "… or a contributor's words": the answerer is given people's words now (the operator's decision of
    2026-11-20), each under its pseudonym; still no person id, row id, finding id or construction name."""
    private = six(words="zqx private words", name="qzv-slug-of-words")
    table = private.table()
    found = all_findings(table, SEED, CATEGORIES)
    counted = readings(private.sessions, by_words(private.found), lambda f, t: None)
    ground = replace(
        ground_of(private.sessions, table, SEED, CATEGORIES), readings=counted
    )
    for question in (VIEWPOINTS, ETHEREUM_SPLIT, DECENTRALIZATION_CONSENSUS):
        said = Scripted(Draft("A paragraph.", ("r1",)))
        _ = answer(question, found, grammar(), said, ground)
        (given,) = said.given
        shown = repr(given)
        assert given.records
        assert "zqx" in shown and "qzv" not in shown
        assert not any(_whole(row, shown) for row in table.rows)
        assert not any(f.id in shown for f in found)


def test_the_offer_of_a_bounds_divide_says_up_to():
    said = Scripted(Draft("A paragraph.", ("r1",)))
    _ = answer(ETHEREUM_SPLIT, FOUND, grammar(), said, GROUND)
    by_ref = {o.reference: o.sentence for o in said.given[0].records}
    assert by_ref["r2"] == RENDERED[SPLIT] and "up to 2 of the 6" in by_ref["r2"]


def test_the_activation_record_of_nothing_stated():
    assert activation("g-test", {}) == {
        "grammar": "g-test",
        "constructions": [],
        "argument_constructions": [],
        "contributions": 0,
        "records": [],
    }


def test_the_activation_record_names_the_argument_rows_apart_from_the_forms():
    """Spec 2b: a record's ``constructions`` are its forms' ids, as before the argument grammar; the ids of the argument
    rows read inside their slots are its ``argument_constructions`` (none for a record that rests on none), and the
    record as a whole holds both, each sorted and once."""
    from construction_games.analysis.finding import Finding

    first = Finding("k:a", "k", "t", {}, ("cx-f1",), 1, (), False, ("cx-a2", "cx-a1"))
    second = Finding("k:b", "k", "t", {}, ("cx-f1", "cx-f2"), 1, (), False, ())
    assert activation("g-test", {"r1": first, "r2": second}) == {
        "grammar": "g-test",
        "constructions": ["cx-f1", "cx-f2"],
        "argument_constructions": ["cx-a1", "cx-a2"],
        "contributions": 0,
        "records": [
            {
                "reference": "r1",
                "constructions": ["cx-f1"],
                "argument_constructions": ["cx-a2", "cx-a1"],
                "contributions": 1,
            },  # fmt: skip
            {
                "reference": "r2",
                "constructions": ["cx-f1", "cx-f2"],
                "argument_constructions": [],
                "contributions": 1,
            },  # fmt: skip
        ],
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
        # the people's words (the operator's decision of 2026-11-20 replaces "Write no quotation marks at all")
        "the readings it counts, each a person's pseudonym, their sentiment and their words",
        "The readings are the people's own words",
        "describe what they think and how each reasons from them",
        "You may quote a person's words exactly, in double quotation marks",
        'attributed only as "one person" or "another", never by the pseudonym',
        "Do not invent words for anyone",
        # a reading's argument (spec 2f): what the indented lines under a quotation are
        "the indented lines under its quotation are the grammar's reading of it",
        "negations, modals and hedges",
        "the reasons, conditions, objections and examples inside it",
        "Put no quotation marks around a label",
        # the shape of the reply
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
