"""The group agent's answer: the findings a question triggers, offered to an answerer (faked here: no model, no
network) as opaque references with the sentence each would render; the answerer chooses and orders references, with
at most one allowed quotation each; the harness renders the sentences shown; and the activation record beside them.

The fixture is the findings tests' six invented people (``tests/analysis/test_findings.py``)."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Sequence
from typing import cast

import pytest

from construction_games.agent.answer import (
    ANSWERER_PROMPT,
    COUNTED,
    NOTHING_CHOSEN,
    NOTHING_SHOWN,
    Answer,
    Answerer,
    activation,
    answer,
)
from construction_games.agent.harness import (
    FAULT,
    Item,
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
    PLAIN,
    RENDERED,
    SPLIT,
    fill_texts,
    grammar,
)
from tests.analysis.test_findings import CATEGORIES, SEED, TABLE, six

FOUND = all_findings(TABLE, SEED, CATEGORIES)
DECENTRALIZATION_CONSENSUS = "what does the group agree on about decentralization"
VIEWPOINTS = "which viewpoints does the group hold"


class Scripted:
    """An answerer that chooses what it was given to choose, and keeps what it was shown."""

    def __init__(self, *chosen: Item):
        self.chosen: list[Item] = list(chosen)
        self.shown: list[list[Offer]] = []

    def word(self, question: str, offers: Sequence[Offer]) -> list[Item]:
        del question
        self.shown.append(list(offers))
        return list(self.chosen)


class Silent:
    """An answerer that must not be asked."""

    def word(self, question: str, offers: Sequence[Offer]) -> list[Item]:
        del question, offers
        raise AssertionError("the answerer was asked")


def test_scripted_answerers_are_answerers():
    answerers: list[Answerer] = [Scripted(), Silent()]
    assert len(answerers) == 2


def test_the_answerer_is_shown_references_kinds_sentences_and_quotations():
    said = Scripted()
    _ = answer(DECENTRALIZATION_CONSENSUS, FOUND, grammar(), said, GROUND)
    ((offer,),) = said.shown
    assert (offer.reference, offer.kind, offer.sentence) == (
        "r1",
        "consensus",
        RENDERED[PLAIN],
    )
    assert [(q.on, q.work, q.passage) for q in offer.quotations] == [
        ("label of dm-plain", "w-two", "chapter one")
    ]


def test_an_answer_renders_the_chosen_records_in_order():
    """The answerer chose the bounds divide (with its first quotation), a reference it was not given, the divide again
    and an objection divide: two sentences, rendered by the harness, two dropped."""
    said = Scripted(Item("r2", 0), Item("r7"), Item("r2"), Item("r1"))
    found = answer(
        "where does the group split on ethereum", FOUND, grammar(), said, GROUND
    )
    assert found.sentences == [
        RENDERED[SPLIT],
        RENDERED["divides:objection:ethereum:position:p-neutral:o-fees"],
    ]
    # the chosen quotation travels beside its sentence, with its category's label, work and passage
    assert found.quotations == [
        Quotation(
            "w-two",
            "chapter one",
            "an invented passage for p-captured",
            on="label of p-captured",
        ),
        None,
    ]
    assert (found.references, found.dropped, found.forms, found.note) == (
        ["r2", "r1"],
        2,
        [],
        "",
    )
    assert [
        r["reference"]
        for r in cast(list[dict[str, object]], found.activation["records"])
    ] == ["r2", "r1"]


def test_unmatched_question_says_what_can_be_asked():
    """Nothing triggered: no answerer is asked, and the answer lists the questions the findings can answer."""
    found = answer("what is the weather like", FOUND, grammar(), Silent(), GROUND)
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
        quotations=[],
        forms=question_forms(FOUND),
        note="",
    )
    assert "where does the group split on ethereum" in found.forms


def test_every_answer_carries_what_counted_means_beside_its_sentences():
    """One fixed line, its own field, in every answer: what "counted" means (the table's ``counts``) and that a reading
    waiting for confirmation is in no count. It is never inside a sentence."""
    assert COUNTED == (
        "Counted means the table counts the reading: it is proposed or confirmed and not read through a form on trial, "
        "and a reading the agent made counts only once the person has confirmed it. A reading of the agent's that "
        "waits for confirmation, a reading on trial, and a reading declined, withdrawn or answered with a no are in no "
        "count, and a person whose only readings at a place are of these kinds is not counted there."
    )
    question = "where does the group split on ethereum"
    shown = answer(question, FOUND, grammar(), Scripted(Item("r1")), GROUND)
    unmatched = answer("what is the weather like", FOUND, grammar(), Silent(), GROUND)
    nothing = answer(question, FOUND, grammar(), Scripted(), GROUND)
    assert {a.counted for a in (shown, unmatched, nothing)} == {COUNTED}
    assert not any(COUNTED in s for s in shown.sentences)


def test_an_answerer_that_chooses_nothing_gives_a_fixed_line_and_the_forms():
    """Chose nothing: a fixed line says so, beside the questions that can be asked. Chose only what is dropped: a fixed
    line says the chosen findings could not be shown."""
    question = "where does the group split on ethereum"
    nothing = answer(question, FOUND, grammar(), Scripted(), GROUND)
    assert (nothing.sentences, nothing.note, nothing.forms) == (
        [],
        NOTHING_CHOSEN,
        question_forms(FOUND),
    )
    dropped = answer(question, FOUND, grammar(), Scripted(Item("r9")), GROUND)
    assert (dropped.sentences, dropped.dropped, dropped.note, dropped.forms) == (
        [],
        1,
        NOTHING_SHOWN,
        question_forms(FOUND),
    )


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
        VIEWPOINTS, found, grammar(), Scripted(Item("r1"), Item("r2")), ground
    )
    assert len(asked.sentences) == 2 and asked.references == ["r1", "r2"]
    record = asked.activation
    assert json.loads(json.dumps(record)) == record
    assert set(record) == {"grammar", "constructions", "contributions", "records"}
    names = set(construction_names(table).values())
    texts = set(fill_texts(private.sessions))
    out = json.dumps([record, asked.references, asked.sentences])
    assert not any(s in names or s in texts for s in _strings(record))
    assert "zqx" not in out and "qzv" not in out and "viewpoints:" not in out
    assert not any(_whole(row, out) for row in table.rows)
    assert not any(f.id in out for f in found)
    constructions = record["constructions"]
    assert isinstance(constructions, list) and constructions
    assert all(str(c).startswith("cx-") for c in cast(list[object], constructions))


def test_nothing_shown_to_the_answerer_holds_a_person_a_row_a_finding_id_or_a_fill():
    private = six(words="zqx private words", name="qzv-slug-of-words")
    table = private.table()
    found = all_findings(table, SEED, CATEGORIES)
    ground = ground_of(private.sessions, table, SEED, CATEGORIES)
    for question in (
        VIEWPOINTS,
        "where does the group split on ethereum",
        DECENTRALIZATION_CONSENSUS,
    ):
        said = Scripted()
        _ = answer(question, found, grammar(), said, ground)
        shown = repr(said.shown)
        assert said.shown[0]
        assert "zqx" not in shown and "qzv" not in shown
        assert not any(_whole(row, shown) for row in table.rows)
        assert not any(f.id in shown for f in found)


def test_the_offer_of_a_bounds_divide_says_up_to():
    said = Scripted()
    _ = answer("where does the group split on ethereum", FOUND, grammar(), said, GROUND)
    by_ref = {o.reference: o.sentence for o in said.shown[0]}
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
            DECENTRALIZATION_CONSENSUS, FOUND, grammar(), Scripted(Item("r1")), GROUND
        )
    assert str(fault.value) == FAULT
    assert fault.value.__cause__ is None and fault.value.__context__ is None


@pytest.mark.parametrize(
    "rule",
    [
        "Choose the records that answer the question",
        "order them",
        "at most one quotation",
        "Return references only",
        "Write no text of your own",
    ],
)
def test_the_answerers_prompt_says_how_to_choose(rule: str):
    assert rule in ANSWERER_PROMPT
