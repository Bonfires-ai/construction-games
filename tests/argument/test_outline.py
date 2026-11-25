"""A statement's argument as an outline (``argument.outline``): nested from the steps' spans, equal across operator
orders, rendered with the person's words alone, and kept as plain data. No engine. Every sentence is made up."""

from __future__ import annotations

import json

import pytest

from construction_games.argument import table
from construction_games.argument.outline import (
    Clause,
    Mark,
    Relation,
    bare,
    from_json,
    outline,
    render,
    to_json,
)

CARD = "I would not trust it if one company could change the rules."
CARD_STEPS: list[tuple[str, dict[str, str]]] = [
    ("statement", {"text": CARD[:-1]}),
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
            "whole": CARD[:-1],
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
]


def test_the_card_example():
    assert outline(CARD, CARD_STEPS) == Clause(
        CARD,
        (Mark("modal", "would"), Mark("negation", "not")),
        (
            Relation(
                "condition",
                "if",
                Clause(
                    "one company could change the rules", (Mark("modal", "could"),), ()
                ),
            ),
        ),
    )


def test_two_operator_orders_give_equal_outlines():
    text = "I would not trust it"
    would_outside = [
        ("statement", {"text": text}),
        (
            "mark",
            {
                "kind": "modal",
                "word": "would",
                "clause": text,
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
    ]
    not_outside = [
        ("statement", {"text": text}),
        (
            "mark",
            {
                "kind": "negation",
                "word": "not",
                "clause": text,
                "scope": "trust it",
                "rest": "I would",
            },
        ),
        (
            "mark",
            {
                "kind": "modal",
                "word": "would",
                "clause": "I would",
                "scope": "I",
                "rest": "-",
            },
        ),
    ]
    assert outline(text + ".", would_outside) == outline(text + ".", not_outside)
    assert outline(text, would_outside).marks == (
        Mark("modal", "would"),
        Mark("negation", "not"),
    )
    # an operator outside a connective or inside its head is one outline too
    words = "it would work because it is open"
    outside = [
        ("statement", {"text": words}),
        (
            "mark",
            {
                "kind": "modal",
                "word": "would",
                "clause": words,
                "scope": "work because it is open",
                "rest": "it",
            },
        ),
        (
            "relation",
            {
                "kind": "reason",
                "word": "because",
                "whole": "work because it is open",
                "head": "work",
                "text": "it is open",
            },
        ),
    ]
    inside = [
        ("statement", {"text": words}),
        (
            "relation",
            {
                "kind": "reason",
                "word": "because",
                "whole": words,
                "head": "it would work",
                "text": "it is open",
            },
        ),
        (
            "mark",
            {
                "kind": "modal",
                "word": "would",
                "clause": "it would work",
                "scope": "work",
                "rest": "it",
            },
        ),
    ]
    assert outline(words, outside) == outline(words, inside)


def test_a_relation_inside_a_relation_s_clause_nests_under_it():
    [example] = [
        e
        for e in table.examples()
        if e["text"]
        == "I support it because it only works if people run their own nodes."
    ]
    steps = [(step["tool"], step["args"]) for step in example["steps"]]
    found = outline(example["text"], steps)
    [because] = found.relations
    assert (because.kind, because.word, because.clause.words) == (
        "reason",
        "because",
        "it only works if people run their own nodes",
    )
    [condition] = because.clause.relations
    assert (condition.kind, condition.word, condition.clause) == (
        "condition",
        "if",
        bare("people run their own nodes"),
    )


def test_render_holds_the_person_s_words_and_no_construction_id():
    shown = render(outline(CARD, CARD_STEPS))
    assert shown == (
        f"“{CARD}” · would (modal) · not (negation)\n"
        "  if (condition): “one company could change the rules” · could (modal)"
    )
    for row in table.rows():
        assert row["id"] not in shown
    assert not any(part in shown for part in ("arg.", "cx.", "op.", "0."))
    assert render(bare("it is open")) == "“it is open”"


def test_an_outline_round_trips_through_json():
    found = outline(CARD, CARD_STEPS)
    assert from_json(json.loads(json.dumps(to_json(found)))) == found
    assert from_json(to_json(bare("it works"))) == bare("it works")
    for torn in ({}, {"words": "x", "marks": [{"kind": 1}], "relations": []}, []):
        with pytest.raises(ValueError):
            _ = from_json(torn)  # pyright: ignore[reportArgumentType]
