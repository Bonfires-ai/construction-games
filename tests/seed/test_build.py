"""Building a grammar from a seed: the hash, the structural refusal, and (``needs_fcg``) what the built grammar reads
and which categories its receipts lead to. Works, categories and sentences are invented."""

from __future__ import annotations

import hashlib
from dataclasses import replace
from typing import Any

import pytest

from construction_games.interview.reader import ASKED_ABOUT
from construction_games.interview.state import Read
from construction_games.seed.build import Grammar, build_grammar, grammar_hash
from construction_games.seed.model import Category, Form, Seed, Step, Term
from construction_games.seed.texts import SeedError, squash


def category(id: str, state: str, topic: str = "decentralization") -> Category:
    quote = f"an invented passage for {id}"
    return Category(
        id=id,
        topic=topic,
        state=state,
        label=f"label of {id}",
        claim=f"the claim of {id}",
        work="w-invented",
        passage="chapter one",
        quote=quote,
        quote_sha256=hashlib.sha256(squash(quote).encode("utf-8")).hexdigest(),
    )


SWARM_A = category("c-swarm-a", "meaning")
SWARM_B = category("c-swarm-b", "meaning")
CHAIN = category("c-chain", "meaning", topic="ethereum")
SLOW_VIEW = category("c-slow", "position")
HANDOFFS = category("c-handoffs", "reason")
CATEGORIES = (SWARM_A, SWARM_B, CHAIN, SLOW_VIEW, HANDOFFS)

SLOW = Form("{X} is too slow", (Step("hold", {"about": "{X}", "text": "too slow"}),))
SLOW_CITED = Form(
    "{X} is too slow", (Step("hold", {"about": "{X}", "text": "too slow"}, "c-slow"),)
)
BECAUSE = Form(
    "{X} is too slow because of {Y}",
    (
        Step("hold", {"about": "{X}", "text": "too slow"}, "c-slow"),
        Step("ground", {"about": "{X}", "text": "{Y}"}, "c-handoffs"),
    ),
)
MEANS = Form("{X} means {Y}", (Step("mean", {"about": "{X}", "text": "{Y}"}),))
ANSWER = Form(
    "because of {Y}",
    (Step("ground", {"about": ASKED_ABOUT, "text": "{Y}"}, "c-handoffs"),),
    answers="reason",
)
STIGMERGY = Term("stigmergy", "decentralization", ("c-swarm-a",))
ETHEREUM = Term("ethereum", "ethereum", ("c-chain",))


def seed(*forms: Form, terms: tuple[Term, ...] = ()) -> Seed:
    return Seed(categories=CATEGORIES, forms=forms, terms=terms)


# -- without the engine -------------------------------------------------------------------------------------------


def test_hash_ignores_order_and_changes_with_a_form():
    base = seed(SLOW_CITED, MEANS, ANSWER, terms=(STIGMERGY, ETHEREUM))
    shuffled = Seed(
        categories=tuple(reversed(CATEGORIES)),
        forms=(ANSWER, MEANS, SLOW_CITED),
        terms=(ETHEREUM, STIGMERGY),
    )
    h = grammar_hash(base)
    assert len(h) == 64 and int(h, 16) >= 0
    assert grammar_hash(shuffled) == h
    # a form added, removed or changed
    assert grammar_hash(replace(base, forms=(*base.forms, BECAUSE))) != h
    assert grammar_hash(replace(base, forms=base.forms[1:])) != h
    assert (
        grammar_hash(replace(base, forms=(SLOW, MEANS, ANSWER))) != h
    )  # a step's category
    assert (
        grammar_hash(
            replace(base, forms=(SLOW_CITED, MEANS, replace(ANSWER, answers=None)))
        )
        != h
    )
    # a term added or changed
    assert grammar_hash(replace(base, terms=(STIGMERGY,))) != h
    assert (
        grammar_hash(
            replace(base, terms=(STIGMERGY, replace(ETHEREUM, topic="cosmolocalism")))
        )
        != h
    )
    # a category id added
    extra = category("c-extra", "meaning")
    assert grammar_hash(replace(base, categories=(*CATEGORIES, extra))) != h
    # but not a category's other fields
    edited = replace(SWARM_A, claim="a different claim")
    assert grammar_hash(replace(base, categories=(edited, *CATEGORIES[1:]))) == h
    # a trial form counts, in any order, and an iterator is read once
    with_trial = grammar_hash(base, [BECAUSE])
    assert with_trial != h
    assert grammar_hash(base, iter([BECAUSE])) == with_trial
    assert (
        grammar_hash(
            seed(SLOW_CITED, MEANS, ANSWER, BECAUSE, terms=(STIGMERGY, ETHEREUM))
        )
        == with_trial
    )


class UntouchableEngine:
    """An engine any use of which fails the test."""

    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"the engine was touched ({name})")


@pytest.mark.parametrize(
    "broken",
    [
        seed(
            Form(
                "{X} is too slow",
                (Step("plant", {"about": "{X}", "text": "too slow"}),),
            )
        ),
        seed(Form("{X} is too slow", (Step("hold", {"about": "{X}"}),))),
        seed(Form("{X} is too slow", ())),
        Seed(categories=(*CATEGORIES, SWARM_A), forms=(SLOW,), terms=()),
        Seed(categories=(replace(SWARM_A, state="mood"),), forms=(SLOW,), terms=()),
        seed(SLOW, terms=(replace(STIGMERGY, topic="gardening"),)),
        seed(SLOW, terms=(STIGMERGY, replace(STIGMERGY, text="Stigmergy"))),
        seed(
            replace(
                SLOW_CITED, steps=(replace(SLOW_CITED.steps[0], category="c-nowhere"),)
            )
        ),
        seed(SLOW, replace(SLOW_CITED, text="{Y} is too slow")),
        seed(SLOW, SLOW),
        seed(
            SLOW,
            replace(
                ANSWER,
                steps=(replace(ANSWER.steps[0], args={"about": "it", "text": "{Y}"}),),
            ),
        ),
        seed(
            SLOW,
            replace(
                ANSWER,
                steps=(
                    replace(ANSWER.steps[0], args={"about": ASKED_ABOUT, "text": "x"}),
                ),
            ),
        ),
        seed(
            SLOW,
            Form(
                "towards {Y}",
                (
                    Step(
                        "link", {"about": ASKED_ABOUT, "text": "{Y}", "to": "the goal"}
                    ),
                ),
                answers="link",
            ),
        ),
        seed(
            SLOW,
            Form("because of {Y}", (Step("ground", {"about": "x", "text": "{Y}"}),)),
            ANSWER,
        ),
    ],
    ids=[
        "unknown-tool",
        "args",
        "no-steps",
        "duplicate-id",
        "unknown-state",
        "term-topic",
        "term-id-collision",
        "unknown-category",
        "texts-equal-once-slots-renamed",
        "same-text-twice",
        "answer-about-not-asked",
        "answer-step-not-using-its-slot",
        "answer-tool-with-more-parameters",
        "main-and-answer-form-share-a-text",
    ],
)
def test_a_structurally_broken_seed_raises_before_the_engine(broken: Seed):
    with pytest.raises(SeedError, match="cannot be built"):
        _ = build_grammar(broken, UntouchableEngine())  # pyright: ignore[reportArgumentType]


def test_a_broken_trial_form_raises_too():
    trial = [
        Form("{X} is too slow", (Step("plant", {"about": "{X}", "text": "too slow"}),))
    ]
    with pytest.raises(SeedError, match="plant"):
        _ = build_grammar(seed(SLOW), UntouchableEngine(), trial)  # pyright: ignore[reportArgumentType]


# -- on the engine --------------------------------------------------------------------------------------------------


def read(
    grammar: Grammar, text: str, asked: tuple[str, str] | None = None
) -> list[Read]:
    reader = grammar.reader()
    try:
        return reader.read(text, asked)
    finally:
        reader.close()


@pytest.mark.needs_fcg
def test_built_grammar_reads_a_seed_form(interview_engine: Any):
    grammar = build_grammar(seed(SLOW), interview_engine)
    assert (grammar.refused, grammar.answers, grammar.cited) == ([], None, {})
    assert grammar.hash == grammar_hash(seed(SLOW))
    [found] = read(grammar, "onboarding is too slow.")
    [effect] = found.effects
    assert (effect.tool, effect.about, effect.text) == (
        "hold",
        "onboarding",
        "too slow",
    )
    assert effect.receipt.grammar == grammar.hash


@pytest.mark.needs_fcg
def test_receipt_leads_to_the_cited_category(interview_engine: Any):
    grammar = build_grammar(seed(SLOW_CITED), interview_engine)
    [found] = read(grammar, "onboarding is too slow")
    [effect] = found.effects
    assert grammar.categories_for(effect.receipt) == (SLOW_VIEW,)
    [spec] = [s for s in grammar.runtime.store.live() if s.kind == "taught"]
    assert grammar.cited == {spec.id: (SLOW_VIEW,)}


@pytest.mark.needs_fcg
def test_a_two_step_form_gives_two_effects_and_both_citations(interview_engine: Any):
    grammar = build_grammar(seed(BECAUSE), interview_engine)
    assert grammar.refused == []
    [found] = read(grammar, "onboarding is too slow because of the docs")
    assert [(e.tool, e.about, e.text) for e in found.effects] == [
        ("hold", "onboarding", "too slow"),
        ("ground", "onboarding", "docs"),
    ]
    for effect in found.effects:
        assert grammar.categories_for(effect.receipt) == (SLOW_VIEW, HANDOFFS)


@pytest.mark.needs_fcg
def test_an_answer_form_reads_only_when_its_state_was_asked(interview_engine: Any):
    grammar = build_grammar(seed(SLOW, ANSWER), interview_engine)
    assert grammar.refused == [] and grammar.answers is not None
    short = "because of the handoffs"
    assert read(grammar, short) == [Read(short, (), None, True)]
    assert read(grammar, short, ("position", "onboarding")) == [
        Read(short, (), None, True)
    ]
    [found] = read(grammar, short, ("reason", "onboarding"))
    [effect] = found.effects
    assert (effect.tool, effect.about, effect.text) == (
        "ground",
        "onboarding",
        "handoffs",
    )
    assert grammar.categories_for(effect.receipt) == (HANDOFFS,)


@pytest.mark.needs_fcg
def test_term_filler_fires_through_the_shim(interview_engine: Any):
    grammar = build_grammar(seed(SLOW, terms=(STIGMERGY,)), interview_engine)
    assert grammar.refused == []
    assert grammar.runtime.store.get("concept.stigmergy") is None  # shimmed, not stored
    for _ in range(2):  # two reads: the store is loaded again for the second
        [found] = read(grammar, "stigmergy is too slow")
        [effect] = found.effects
        assert "concept.stigmergy" in effect.receipt.constructions
        assert grammar.categories_for(effect.receipt) == (SWARM_A,)


#: hyphenated terms: compiled as they occur ("co-create"), or shimmed to their run in a sentence (the other two)
HYPHENATED = ("co-create", "cross-pollinate", "re-use")


@pytest.mark.needs_fcg
def test_hyphenated_terms_fire(interview_engine: Any):
    terms = tuple(Term(text, "cosmolocalism", ("c-swarm-a",)) for text in HYPHENATED)
    grammar = build_grammar(seed(SLOW, terms=terms), interview_engine)
    refused = {text for text, _ in grammar.refused}
    for text in HYPHENATED:
        if (
            text in refused
        ):  # a term that cannot fire must be refused, never built silently
            assert f"concept.{text}" not in grammar.cited
            continue
        [found] = read(grammar, f"{text} is too slow")
        [effect] = found.effects
        assert f"concept.{text}" in effect.receipt.constructions, text
        assert grammar.categories_for(effect.receipt) == (SWARM_A,)
    # on en_core_web_sm every one of them fires
    assert refused == set()


@pytest.mark.needs_fcg
def test_a_term_that_compiles_plain_needs_no_shim(interview_engine: Any):
    grammar = build_grammar(seed(SLOW, terms=(ETHEREUM,)), interview_engine)
    row = grammar.runtime.store.get("concept.ethereum")
    assert row is not None and row.status == "live"
    [found] = read(grammar, "ethereum is too slow")
    [effect] = found.effects
    assert "concept.ethereum" in effect.receipt.constructions
    assert grammar.categories_for(effect.receipt) == (CHAIN,)


@pytest.mark.needs_fcg
def test_refused_form_is_reported_not_raised(interview_engine: Any):
    no_word = Form("{X}!", (Step("hold", {"about": "{X}", "text": "fine"}, "c-slow"),))
    # an answer form with no literal word either: the kernel refuses it through teach_answer_forms
    no_word_answer = Form(
        "{Y}!",
        (Step("ground", {"about": ASKED_ABOUT, "text": "{Y}"}, "c-handoffs"),),
        answers="reason",
    )
    grammar = build_grammar(seed(no_word, SLOW, no_word_answer), interview_engine)
    assert [text for text, _ in grammar.refused] == ["{X}!", "{Y}!"]
    assert all("no literal" in reason for _, reason in grammar.refused)
    assert grammar.cited == {}  # the refused form's category is attached to nothing
    [found] = read(grammar, "onboarding is too slow")
    assert [e.tool for e in found.effects] == ["hold"]


@pytest.mark.needs_fcg
def test_trial_forms_are_taught_too(interview_engine: Any):
    grammar = build_grammar(seed(SLOW), interview_engine, iter([MEANS]))
    assert grammar.hash == grammar_hash(seed(SLOW), [MEANS]) != grammar_hash(seed(SLOW))
    [found] = read(grammar, "decentralization means nobody owns it")
    [effect] = found.effects
    assert (effect.tool, effect.about, effect.text) == (
        "mean",
        "decentralization",
        "nobody owns it",
    )


@pytest.mark.needs_fcg
def test_two_definitions_of_one_term_are_both_cited(interview_engine: Any):
    two = replace(STIGMERGY, categories=("c-swarm-a", "c-swarm-b"))
    grammar = build_grammar(seed(SLOW_CITED, terms=(two,)), interview_engine)
    [found] = read(grammar, "stigmergy is too slow")
    [effect] = found.effects
    # the form's category and the term's two, in the order the receipt names their constructions (root, then filler)
    assert "concept.stigmergy" in effect.receipt.constructions
    assert grammar.categories_for(effect.receipt) == (SLOW_VIEW, SWARM_A, SWARM_B)
    assert grammar.cited["concept.stigmergy"] == (SWARM_A, SWARM_B)
