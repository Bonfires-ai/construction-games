"""The group agent's answer: the findings a question triggers, worded by an answerer (faked here: no model, no
network), every sentence checked, and the activation record beside it.

The fixture is the findings tests' six invented people (``tests/analysis/test_findings.py``)."""

from __future__ import annotations

import json
from collections.abc import Iterator, Sequence
from typing import cast

import pytest

from construction_games.agent.answer import ANSWERER_PROMPT, Answer, Answerer, answer
from construction_games.agent.harness import (
    FAULT,
    RecheckFault,
    contributor_texts,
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
from tests.agent.test_harness import GROUND, PLAIN, grammar
from tests.analysis.test_findings import CATEGORIES, SEED, TABLE, six

FOUND = all_findings(TABLE, SEED, CATEGORIES)
DECENTRALIZATION_CONSENSUS = "what does the group agree on about decentralization"
GOOD = "6 of the 6 who spoke here hold label of dm-plain."


class Scripted:
    """An answerer that says what it was given to say, and keeps what it was shown."""

    def __init__(self, *said: tuple[str, str]):
        self.said: list[tuple[str, str]] = list(said)
        self.shown: list[list[Finding]] = []

    def word(self, question: str, records: Sequence[Finding]) -> list[tuple[str, str]]:
        del question
        self.shown.append(list(records))
        return list(self.said)


class Silent:
    """An answerer that must not be asked."""

    def word(self, question: str, records: Sequence[Finding]) -> list[tuple[str, str]]:
        del question, records
        raise AssertionError("the answerer was asked")


def test_scripted_answerers_are_answerers():
    answerers: list[Answerer] = [Scripted(), Silent()]
    assert len(answerers) == 2


def test_an_answer_keeps_its_checked_sentences_each_with_its_finding():
    said = Scripted(
        (GOOD, PLAIN),
        ("5 of the 6 who spoke here hold label of dm-plain.", PLAIN),
        (
            "2 of the 2 who spoke here hold label of o-fees.",
            "consensus:ethereum:objection:o-fees",
        ),
    )
    found = answer(DECENTRALIZATION_CONSENSUS, FOUND, grammar(), said, GROUND)
    assert found == Answer(
        sentences=[GOOD],
        dropped=2,
        activation=found.activation,
        findings=[PLAIN],
        forms=[],
    )
    assert [f.id for f in said.shown[0]] == [PLAIN]
    plain = next(f for f in FOUND if f.id == PLAIN)
    assert found.activation == {
        "grammar": "g-test",
        "constructions": list(plain.constructions),
        "contributions": plain.contributions,
        "findings": [
            {
                "finding": PLAIN,
                "constructions": list(plain.constructions),
                "contributions": plain.contributions,
            }
        ],
    }


def test_unmatched_question_says_what_can_be_asked():
    """Nothing triggered: no answerer is asked, and the answer lists the questions the findings can answer."""
    found = answer("what is the weather like", FOUND, grammar(), Silent(), GROUND)
    assert found.sentences == [] and found.findings == [] and found.dropped == 0
    assert found.forms == question_forms(FOUND)
    assert "where does the group split on ethereum" in found.forms
    assert found.activation == {
        "grammar": "g-test",
        "constructions": [],
        "contributions": 0,
        "findings": [],
    }


def test_the_answerer_is_shown_whether_a_divide_is_bounds():
    said = Scripted()
    _ = answer("where does the group split on ethereum", FOUND, grammar(), said, GROUND)
    assert {f.id: f.bound for f in said.shown[0]} == {
        "divides:objection:ethereum:position:p-neutral:o-fees": False,
        "divides:seed:ethereum:position:p-captured:p-neutral": True,
    }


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


def test_activation_has_no_text_fields():
    """With distinctive words in every fill and every construction name, the activation record round-trips through
    JSON unchanged and holds no construction name and no fill text: only opaque ids, counts and the grammar hash."""
    private = six(words="zqx private words", name="qzv-slug-of-words")
    table = private.table()
    found = all_findings(table, SEED, CATEGORIES)
    ground = ground_of(private.sessions, table, SEED, CATEGORIES)
    said = Scripted(
        (GOOD, PLAIN),
        (
            "1 holds only if run locally where the others hold label of c-scale.",
            "lone_dissent:ethereum:condition:c-scale",
        ),
    )
    asked = answer(DECENTRALIZATION_CONSENSUS, found, grammar(), said, ground)
    assert asked.sentences == [GOOD]
    activation = asked.activation
    assert json.loads(json.dumps(activation)) == activation
    assert set(activation) == {"grammar", "constructions", "contributions", "findings"}
    names = set(construction_names(table).values())
    texts = set(contributor_texts(private.sessions))
    assert names and texts
    strings = list(_strings(activation))
    assert not any(s in names or s in texts for s in strings)
    assert "zqx" not in json.dumps(activation) and "qzv" not in json.dumps(activation)
    constructions = activation["constructions"]
    assert isinstance(constructions, list) and constructions
    assert all(str(c).startswith("cx-") for c in cast(list[object], constructions))


def test_a_recheck_fault_fails_the_whole_answer(monkeypatch: pytest.MonkeyPatch):
    """A finding kind that fails for a reason of its own is a fault: the answer is withheld with a fixed message that
    carries nothing of the fault's own message."""

    def broken(table: Table, seed: Seed, categories: CategorySet) -> list[Finding]:
        del table, seed, categories
        raise RuntimeError("zqx private words")

    monkeypatch.setitem(findings._BY_KIND, "consensus", broken)  # pyright: ignore[reportPrivateUsage]
    with pytest.raises(RecheckFault) as fault:
        _ = answer(
            DECENTRALIZATION_CONSENSUS,
            FOUND,
            grammar(),
            Scripted((GOOD, PLAIN)),
            GROUND,
        )
    assert str(fault.value) == FAULT
    assert "zqx" not in str(fault.value)


@pytest.mark.parametrize(
    "rule",
    [
        "one sentence per finding",
        "the id of the finding it states",
        "Every number in a sentence must be a count in its finding",
        '"all" only when n equals m',
        '"none" or "nobody" only for a count of 0',
        "Write labels bare, never inside quotation marks",
        "Never attribute a view to a person",
        "never quote or paraphrase a contributor",
        "copied verbatim inside quotation marks, with its work and passage",
        "A sentence about a work stays apart from a sentence about the group",
        '"n of the m who spoke here", never a share of a wider population',
        'how many were silent and how many spoke, never "n of m"',
        '"n hold P; k raised O against it", never that the k hold a rival view',
        '"holds X where the others hold c"',
        'say "opposes" only when the finding\'s opposed is 1',
        "Pending is not silence",
        "their reading is not yet confirmed",
        "in no m and in no silence",
        "A reason does not imply a counted position above it",
        'write "up to" before the number who hold both',
    ],
)
def test_the_answerers_prompt_carries_every_wording_rule(rule: str):
    assert rule in ANSWERER_PROMPT
