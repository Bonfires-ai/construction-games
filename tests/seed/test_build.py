"""Building a grammar from a seed: the hash, the structural refusal, and (``needs_fcg``) what the built grammar reads
and which categories its receipts lead to. Works, categories and sentences are invented."""

from __future__ import annotations

import hashlib
from dataclasses import replace
from typing import Any

import pytest

from construction_games.interview.kernel_shims import StaleGrammar
from construction_games.interview.reader import ASKED_ABOUT
from construction_games.interview.schema import TOOL_STATE
from construction_games.interview.state import Effect, Fill, Read, Receipt
from construction_games.seed.build import Grammar, build_grammar, grammar_hash, terms_in
from construction_games.seed.model import (
    Category,
    Form,
    Seed,
    Source,
    Step,
    Term,
    structural_problems,
)
from construction_games.seed.texts import SeedError, squash


def category(id: str, state: str, topic: str = "decentralization") -> Category:
    quote = f"an invented passage for {id}"
    return Category(
        id=id,
        topic=topic,
        state=state,
        label=f"label of {id}",
        claim=f"the claim of {id}",
        sources=(
            Source(
                work="w-invented",
                passage="chapter one",
                quote=quote,
                quote_sha256=hashlib.sha256(squash(quote).encode("utf-8")).hexdigest(),
            ),
        ),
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


# -- terms, found by lookup ------------------------------------------------------------------------------------------


def term(text: str) -> Term:
    return Term(text, "decentralization", ("c-swarm-a",))


#: declared in this order; found in order of first occurrence in the text
LOOKUP_TERMS = tuple(
    term(text) for text in ("fork", "re-use", "stigmergy", "peer-to-peer", "café")
)


@pytest.mark.parametrize(
    "text, found",
    [
        ("re-use is too slow", ("re-use",)),
        ("Re-use is too slow", ("re-use",)),
        ("RE-USE IS TOO SLOW", ("re-use",)),
        ("re use is too slow", ("re-use",)),
        ("re\u2013use is too slow", ("re-use",)),
        ("fork the project", ("fork",)),
        ("they fork the project", ("fork",)),
        ("they chose to fork", ("fork",)),
        ("a pitchfork and a forklift", ()),
        ("two forks", ()),
        ("the fork's history", ("fork",)),
        ("stigmergy needs re-use, then a fork", ("stigmergy", "re-use", "fork")),
        ("fork, fork and fork again", ("fork",)),
        ("Peer to peer, PEER-TO-PEER and peer-to-peer", ("peer-to-peer",)),
        ("Café commons", ("café",)),
        ("cafés", ()),
    ],
    ids=[
        "exact",
        "capitalised",
        "all-caps",
        "hyphen-versus-space",
        "en-dash",
        "at-the-start",
        "in-the-middle",
        "at-the-end",
        "inside-a-longer-word",
        "plural",
        "possessive",
        "two-terms-in-order-of-occurrence",
        "a-term-twice",
        "three-part-hyphenated",
        "non-ascii-letters",
        "non-ascii-plural",
    ],
)
def test_terms_in(text: str, found: tuple[str, ...]):
    assert tuple(t.text for t in terms_in(text, LOOKUP_TERMS)) == found


def grammar_citing(
    cited: dict[str, tuple[Category, ...]], terms: tuple[Term, ...]
) -> Grammar:
    """A grammar for ``cite`` alone (no runtime is touched)."""
    return Grammar(
        hash="g-test",
        runtime=None,  # pyright: ignore[reportArgumentType]
        cited=cited,
        refused=[],
        terms=terms,
        categories={c.id: c for c in CATEGORIES},
    )


def test_cite_gives_the_forms_categories_then_its_terms():
    grammar = grammar_citing(
        {"is-too-slow.t1.0": (SLOW_VIEW, SWARM_A)}, (STIGMERGY, CO_CREATE, RE_USE)
    )
    receipt = Receipt(("is-too-slow.t1.0#v1", "np-bare"), "g-test", (0, 30), None)
    read = Fill(
        state="position",
        about="Stigmergy",  # its category is the form's too: given once
        text="too slow for co-create",
        turn=1,
        status="proposed",
        source="construction",
        receipt=receipt,
    )
    assert grammar.cite(read) == (SLOW_VIEW, SWARM_A, SWARM_B)
    # an agent-read entry has no receipt: its terms only, the about's before the text's
    agent = replace(
        read, about="co-create", text="mostly stigmergy", source="agent", receipt=None
    )
    assert grammar.cite(agent) == (SWARM_B, SWARM_A)
    # a term with two meaning categories cites both
    assert grammar.cite(replace(agent, about="trust", text="re-use")) == (
        SWARM_A,
        SWARM_B,
    )
    assert grammar.cite(replace(agent, about="trust", text="nothing")) == ()
    # categories_for stays about forms only
    assert grammar.categories_for(receipt) == (SLOW_VIEW, SWARM_A)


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
    assert (grammar.refused, grammar.answer_specs, grammar.cited) == (
        [],
        frozenset(),
        {},
    )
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
    assert grammar.refused == []
    # one runtime holds both forms; the answer form's spec ids are what the reader gates on
    assert grammar.answer_specs == frozenset(grammar.forms[ANSWER.text]) != frozenset()
    assert grammar.answer_specs <= {s.id for s in grammar.runtime.store.live()}
    short = "because of the handoffs"
    # gated off, not asked or another state asked: unread, though the answer form's root read it (rooted)
    assert read(grammar, short) == [Read(short, (), None, True, True)]
    assert read(grammar, short, ("position", "onboarding")) == [
        Read(short, (), None, True, True)
    ]
    [found] = read(grammar, short, ("reason", "onboarding"))
    [effect] = found.effects
    assert (effect.tool, effect.about, effect.text) == (
        "ground",
        "onboarding",
        "handoffs",
    )
    assert grammar.categories_for(effect.receipt) == (HANDOFFS,)


#: the terms of the citation tests: a word, and two hyphenated ones (``re-use`` holds both meaning categories)
CO_CREATE = Term("co-create", "cosmolocalism", ("c-swarm-b",))
RE_USE = Term("re-use", "cosmolocalism", ("c-swarm-a", "c-swarm-b"))


def fill_of(effect: Effect, turn: int = 1) -> Fill:
    """The entry a construction-read effect becomes, built from the effect (state from its tool, receipt kept)."""
    return Fill(
        state=TOOL_STATE[effect.tool],
        about=effect.about,
        text=effect.text,
        turn=turn,
        status="proposed",
        source="construction",
        receipt=effect.receipt,
    )


@pytest.mark.needs_fcg
def test_a_term_is_cited_whatever_its_case_or_position(interview_engine: Any):
    grammar = build_grammar(
        seed(SLOW_CITED, terms=(STIGMERGY, CO_CREATE, RE_USE)), interview_engine
    )
    assert grammar.refused == [] and grammar.terms == (STIGMERGY, CO_CREATE, RE_USE)
    assert all(not s.id.startswith("concept.") for s in grammar.runtime.store.all())
    expected = {
        "Co-create is too slow.": ("Co-create", (SLOW_VIEW, SWARM_B)),
        "I think re-use is too slow": ("I think re-use", (SLOW_VIEW, SWARM_A, SWARM_B)),
        "STIGMERGY is too slow": ("STIGMERGY", (SLOW_VIEW, SWARM_A)),
    }
    for sentence, (about, categories) in expected.items():
        [found] = read(grammar, sentence)
        [effect] = found.effects
        assert effect.about == about, sentence
        assert grammar.cite(fill_of(effect)) == categories, sentence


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


#: an answer form with more literal characters than ``SLOW`` ("because the team" against "is too slow"), so in one
#: runtime it loads later and wins a sentence both read (the diagnosis's residual difference)
TEAM_ANSWER = Form(
    "because the team {Y}",
    (Step("ground", {"about": ASKED_ABOUT, "text": "{Y}"}, "c-handoffs"),),
    answers="reason",
)


@pytest.mark.needs_fcg
def test_a_longer_answer_form_wins_a_sentence_a_main_form_also_reads(
    interview_engine: Any,
):
    """The one known difference of one runtime (``docs/findings/09-kernel-diagnosis.md``, "Residual difference"): a
    sentence that starts with an answer form's literal and that a main form also reads goes to the answer form when it
    has more literal characters. With nothing asked, or another state asked, the sentence is then unread, where the
    main form alone reads it as a position; with the answer form's state asked it reads as that answer (a reason about
    the asked key) instead. A documented limit: the build and ``structural_problems`` report nothing for it."""
    sentence = "because the team is too slow"
    alone = build_grammar(seed(SLOW), interview_engine)
    [found] = read(alone, sentence)
    assert [(e.tool, e.about, e.text) for e in found.effects] == [
        ("hold", "because the team", "too slow")
    ]
    both = seed(SLOW, TEAM_ANSWER)
    assert structural_problems(both) == []
    grammar = build_grammar(both, interview_engine)
    assert grammar.refused == []
    # the answer form's root read it, gated off: unread, and rooted
    assert read(grammar, sentence) == [Read(sentence, (), None, True, True)]
    assert read(grammar, sentence, ("position", "onboarding")) == [
        Read(sentence, (), None, True, True)
    ]
    [found] = read(grammar, sentence, ("reason", "onboarding"))
    assert [(e.tool, e.about, e.text) for e in found.effects] == [
        ("ground", "onboarding", "is too slow")
    ]


@pytest.mark.needs_fcg
def test_a_grammar_is_valid_until_another_is_built_on_its_engine(
    interview_engine: Any,
):
    """One engine holds one grammar: building a second grammar on it makes the first one stale. Its ``reader()``, and a
    reader made from it before, raise instead of reading with the other grammar; nothing reloads it silently."""
    first = build_grammar(seed(BECAUSE), interview_engine)
    early = first.reader()
    try:
        [found] = early.read("onboarding is too slow because of the docs")
        assert len(found.effects) == 2
        second = build_grammar(seed(SLOW), interview_engine)
        with pytest.raises(StaleGrammar):
            _ = early.read("onboarding is too slow because of the docs")
        with pytest.raises(StaleGrammar):
            _ = first.reader()
    finally:
        early.close()
    [found] = read(second, "onboarding is too slow")
    assert [e.tool for e in found.effects] == ["hold"]


@pytest.mark.needs_fcg
def test_a_main_and_an_answer_form_of_one_skeleton_compete_in_one_runtime(
    interview_engine: Any,
):
    """In one runtime every form competes with every other at teach time: a main form and an answer form that are one
    form to the kernel cannot both be taught, and the answer form, taught second, is refused (``structural_problems``
    compares within a kind only, so the build reports it as a refusal, not a structural problem)."""
    main = Form("because of {X}", (Step("hold", {"about": "{X}", "text": "a reason"}),))
    pair = seed(main, ANSWER)
    assert structural_problems(pair) == []
    grammar = build_grammar(pair, interview_engine)
    assert [text for text, _ in grammar.refused] == [ANSWER.text]
    assert (list(grammar.forms), grammar.answer_specs) == ([main.text], frozenset())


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


# -- a failure of the kernel on one form ------------------------------------------------------------------------------


class _Draft:
    problems: list[str] = []
    draft_id: str = "draft"


def test_a_form_whose_teaching_raises_is_refused_and_the_build_goes_on(
    monkeypatch: pytest.MonkeyPatch,
):
    """An error the kernel raises (not a problem it reports) while teaching or confirming one form refuses that form
    with a fixed reason naming the error's type, and the other forms are still taught."""
    from contextlib import nullcontext

    from construction_games.seed import build

    taught: list[str] = []

    def teach(store: Any, engine: Any, request: Any, registry: Any) -> _Draft:
        [text] = request.forms
        if text == BECAUSE.text:
            raise RuntimeError("the engine went away while teaching an invented form")
        taught.append(text)
        return _Draft()

    def confirm(store: Any, engine: Any, draft_id: str, by: str) -> list[Any]:
        if taught[-1] == MEANS.text:
            raise TimeoutError("slow")
        return []

    def teach_answers(runtime: Any, forms: Any) -> None:
        raise KeyError("an invented answer form")

    monkeypatch.setattr(build, "claim_engine", lambda runtime: nullcontext())
    monkeypatch.setattr(build, "teach", teach)
    monkeypatch.setattr(build, "confirm", confirm)
    monkeypatch.setattr(build, "teach_answer_forms", teach_answers)
    grammar = build_grammar(seed(SLOW, BECAUSE, MEANS, ANSWER), object())  # pyright: ignore[reportArgumentType]
    assert taught == [
        SLOW.text,
        MEANS.text,
    ]  # the build went on after the form that raised
    assert grammar.refused == [
        (BECAUSE.text, "the kernel raised RuntimeError"),
        (MEANS.text, "the kernel raised TimeoutError"),
        (ANSWER.text, "the kernel raised KeyError"),
    ]


#: the row an answer form's teach leaves live before the kernel raises (confirm wrote it, then its load failed)
ORPHAN = "because-of.t9.0"


def _build_with_an_orphan_answer_row(monkeypatch: pytest.MonkeyPatch) -> Grammar:
    """``build_grammar`` of ``SLOW`` and ``ANSWER`` where the answer form's teach puts its row live in the store and
    then raises, as the kernel's ``confirm`` does when the load after its write fails."""
    from contextlib import nullcontext

    from memory_kernel.runtime.constructions import CxnSpec

    from construction_games.seed import build

    def teach(store: Any, engine: Any, request: Any, registry: Any) -> _Draft:
        return _Draft()

    def confirm(store: Any, engine: Any, draft_id: str, by: str) -> list[Any]:
        return []

    def teach_answers(runtime: Any, forms: Any) -> None:
        row = CxnSpec(
            id=ORPHAN,
            kind="taught",
            unit="root",
            form=["because of", {"slot": "y", "fills": "np"}],
            meaning=[["answer", "?_"]],
            status="live",
        )
        runtime.store.put(row)
        raise TimeoutError("the load after the write timed out")

    monkeypatch.setattr(build, "claim_engine", lambda runtime: nullcontext())
    monkeypatch.setattr(build, "teach", teach)
    monkeypatch.setattr(build, "confirm", confirm)
    monkeypatch.setattr(build, "teach_answer_forms", teach_answers)
    return build_grammar(seed(SLOW, ANSWER), object())  # pyright: ignore[reportArgumentType]


def test_a_row_an_answer_forms_teach_left_live_is_gated_though_the_form_was_refused(
    monkeypatch: pytest.MonkeyPatch,
):
    """Fail closed: every row an answer form's teach left in the store is an answer spec, whether or not the teach
    returned. The form is still refused as a kernel fault, and is not in ``forms``."""
    grammar = _build_with_an_orphan_answer_row(monkeypatch)
    assert grammar.refused == [(ANSWER.text, "the kernel raised TimeoutError")]
    assert ANSWER.text not in grammar.forms
    assert ORPHAN in {s.id for s in grammar.runtime.store.live()}
    assert grammar.answer_specs == frozenset({ORPHAN})


def test_a_reading_through_an_orphan_answer_row_is_unread_unless_asked(
    monkeypatch: pytest.MonkeyPatch,
):
    from tests.interview.test_reader import GROUND_ASKED, StubRuntime, Walk, read_asked

    answer_specs = _build_with_an_orphan_answer_row(monkeypatch).answer_specs
    runtime = StubRuntime(walk=Walk(GROUND_ASKED, applied=(ORPHAN, "np-the")))
    short = "because of the handoffs"
    assert read_asked(runtime, short, None, answer_specs) == [
        Read(short, (), None, True, True)
    ]
    [found] = read_asked(runtime, short, ("reason", "onboarding"), answer_specs)
    assert [(e.tool, e.about, e.text) for e in found.effects] == [
        ("ground", "onboarding", "handoffs")
    ]
