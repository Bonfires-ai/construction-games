"""Building a grammar from a seed: the hash, the structural refusal, and (``needs_fcg``) what the built grammar reads
and which categories its receipts lead to. Works, categories and sentences are invented."""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from typing import Any

import pytest

from construction_games import argument
from construction_games.argument import table
from construction_games.growth.versions import root
from construction_games.interview.kernel_shims import StaleGrammar
from construction_games.interview.memory_store import InProcessWriter
from construction_games.interview.reader import ASKED_ABOUT
from construction_games.interview.schema import TOOL_STATE
from construction_games.interview.state import Effect, Fill, Read, Receipt
from construction_games.seed.build import Grammar, build_grammar, grammar_hash, terms_in
from construction_games.seed.model import (
    SEED_FILE,
    Category,
    Form,
    Seed,
    Source,
    Step,
    Term,
    load_seed,
    structural_problems,
)
from construction_games.seed.texts import SeedError, squash
from tests.argument.conftest import FIXTURES, Walked, walk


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
    # gated off, not asked or another state asked: unread, though the answer form's root read it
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
    # the answer form's root read it, gated off: unread
    assert read(grammar, sentence) == [Read(sentence, (), None, True)]
    assert read(grammar, sentence, ("position", "onboarding")) == [
        Read(sentence, (), None, True)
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
    # argument=None: a fake engine cannot read the argument file's examples; this test is about teach's faults
    grammar = build_grammar(seed(SLOW, BECAUSE, MEANS, ANSWER), object(), argument=None)  # pyright: ignore[reportArgumentType]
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
    # argument=None: a fake engine cannot read the argument file's examples; this test is about teach's faults
    return build_grammar(seed(SLOW, ANSWER), object(), argument=None)  # pyright: ignore[reportArgumentType]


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
        Read(short, (), None, True)
    ]
    [found] = read_asked(runtime, short, ("reason", "onboarding"), answer_specs)
    assert [(e.tool, e.about, e.text) for e in found.effects] == [
        ("ground", "onboarding", "handoffs")
    ]


# -- the argument grammar, installed at every build -------------------------------------------------------------------

SHIPPED = load_seed(SEED_FILE)
#: the shipped seed's grammar hash and its root version's hash before the argument grammar existed (commit 22727e5):
#: neither depends on the argument file
KNOWN_HASH = "cc12b03b472ad5893730eebbabebb223ab7575c84301332ddf57c241c30b44e1"
ROOT_HASH = "862688d3b6803bb0259acd0c011a5d79844ba2fc021365e96ad1557c167c76c0"
#: the connective rows of a "…because…, but…" statement
BUT_ROW, BECAUSE_ROW = "cx.objection.mid.comma-but", "cx.reason.mid.because"


def test_the_hashes_do_not_depend_on_the_argument_file():
    assert grammar_hash(SHIPPED) == KNOWN_HASH
    assert root(SHIPPED).hash == ROOT_HASH


def test_build_version_passes_the_argument_file_through(
    monkeypatch: pytest.MonkeyPatch,
):
    from construction_games.growth import versions
    from construction_games.seed import build

    given: list[object] = []

    def built(
        seed: Seed, engine: Any, trial: Any = (), *, argument: Any = build.DEFAULT
    ) -> Grammar:
        given.append(argument)
        return grammar_citing({}, ())

    monkeypatch.setattr(versions, "build_grammar", built)
    v = root(SHIPPED)
    flat = _flat()
    for passed in ((), (None,), (flat,)):
        kwargs = {"argument": passed[0]} if passed else {}
        _ = versions.build_version(SHIPPED, v, object(), **kwargs)  # pyright: ignore[reportArgumentType]
    assert given == [build.DEFAULT, None, flat]


def test_choices_are_counted_in_a_store_that_lives_in_this_process():
    """``InProcessWriter`` keeps nothing, so the store counts a choice in its own memory, as it counts a use."""
    from memory_kernel.runtime.constructions import CxnSpec, entrenched
    from memory_kernel.runtime.store import ConstructionStore

    def row(id: str) -> CxnSpec:
        return CxnSpec(
            id=id,
            kind="hand",
            unit="filler",
            fills="clause",
            form=[id.rsplit(".", 1)[-1], {"slot": "d", "fills": "clause"}],
            meaning=[["clause-span", "?x", "?l", "?r"]],
            status="live",
            score=0.65,
        )

    store = ConstructionStore(InProcessWriter())
    store.update(puts=[row("cx.test.won"), row("cx.test.lost")])
    assert InProcessWriter().add_choices({"cx.test.won": (1, 0)}) == {}
    _ = store.record_choices([("cx.test.won", "cx.test.lost")] * 5)
    won, lost = store.get("cx.test.won"), store.get("cx.test.lost")
    assert won is not None and lost is not None
    assert (won.standing.won, won.standing.lost) == (5, 0)
    assert (lost.standing.won, lost.standing.lost) == (0, 5)
    assert entrenched(won) > 0.65 > entrenched(lost)


# -- entrench, without the engine: one claim, one load, and a failed load spoils the grammar ----------------------


WON, LOST = "cx.test.won", "cx.test.lost"


def _entrenching() -> tuple[Grammar, Any]:
    """A grammar over a stub runtime (``tests/interview/test_reader.py``: a fake engine that counts its loads) whose
    store lives in this process and holds two rows, its store claimed for its engine once."""
    from memory_kernel.runtime.constructions import CxnSpec
    from memory_kernel.runtime.store import ConstructionStore

    from construction_games.interview.kernel_shims import claim_engine
    from tests.interview.test_reader import StubRuntime

    def row(
        id: str,
    ) -> (
        CxnSpec
    ):  # a one-word filler that compiles (``tests/interview/conftest.term_filler``)
        return CxnSpec(
            id=id,
            kind="mined",
            unit="filler",
            fills="np",
            form=[id.rsplit(".", 1)[-1]],
            meaning=[["name-span", "?x", "?l", "?r"]],
            status="live",
        )

    stub = StubRuntime()
    stub.store = ConstructionStore(InProcessWriter())
    stub.store.update(puts=[row(WON), row(LOST)])
    with claim_engine(stub):  # pyright: ignore[reportArgumentType]
        pass
    grammar = Grammar("v-test", stub, {}, [], (), {})  # pyright: ignore[reportArgumentType]
    return grammar, stub


def _won(stub: Any) -> int:
    held = stub.store.get(WON)
    assert held is not None
    return held.standing.won


def test_entrench_counts_under_the_engines_lock_and_loads_once():
    """Outside any block: one claim of the engine, the choices counted while its lock is held (no other thread can
    claim or read between the count and the load), one load; the grammar reads afterwards."""
    import threading

    from construction_games.interview import kernel_shims

    grammar, stub = _entrenching()
    assert stub.engine.loads == 1  # the claim that made it
    taken: list[bool] = []
    record = stub.store.record_choices

    def counting(pairs: Any) -> Any:
        lock = kernel_shims._engine_lock(stub.engine)  # pyright: ignore[reportPrivateUsage]
        found: list[bool] = []

        def probe() -> (
            None
        ):  # from another thread: is the engine's lock free while the choices are counted?
            got = lock.acquire(timeout=0.05)
            if got:  # free: the count is outside the lock (a regression); give it back, so the test fails, not hangs
                lock.release()
            found.append(got)

        prober = threading.Thread(target=probe)
        prober.start()
        prober.join(timeout=5)
        assert not prober.is_alive() and len(found) == 1
        taken.append(not found[0])
        return record(pairs)

    stub.store.record_choices = counting
    grammar.entrench([(WON, LOST)] * 3)
    assert taken == [True] and stub.engine.loads == 2 and _won(stub) == 3
    grammar.reader().close()  # the engine holds the grammar


def test_entrench_inside_a_block_this_thread_holds_loads_once():
    from construction_games.interview.kernel_shims import claim_engine, engine_held

    grammar, stub = _entrenching()
    with claim_engine(stub):  # pyright: ignore[reportArgumentType]
        before = stub.engine.loads
        grammar.entrench([(WON, LOST)])
        assert stub.engine.loads == before + 1
        with engine_held(stub):  # pyright: ignore[reportArgumentType]
            pass
    assert _won(stub) == 1


def test_entrench_with_no_pairs_counts_nothing_and_touches_no_engine():
    grammar, stub = _entrenching()

    def never(pairs: Any) -> Any:
        raise AssertionError("counted")

    stub.store.record_choices = never
    grammar.entrench([])
    grammar.entrench(pair for pair in ())
    assert stub.engine.loads == 1


def test_a_count_that_raises_leaves_the_engine_and_the_grammar_as_they_were():
    """The store's write is all or nothing: a count that raises counted nothing, so the engine still holds the grammar
    and entrenching again is safe."""
    grammar, stub = _entrenching()

    def refused(pairs: Any) -> Any:
        raise ValueError("refused")

    real = stub.store.record_choices
    stub.store.record_choices = refused
    with pytest.raises(ValueError, match="refused"):
        grammar.entrench([(WON, LOST)])
    assert stub.engine.loads == 1
    grammar.reader().close()
    stub.store.record_choices = real
    grammar.entrench([(WON, LOST)])
    assert _won(stub) == 1


@pytest.mark.parametrize("inside", [False, True])
def test_a_load_that_fails_after_the_count_spoils_the_grammar(inside: bool):
    """The kernel cannot take a choice back: after a load that fails, the engine is nobody's (a read raises, also
    inside a block this thread holds for the store; a claim there loads again) and the grammar is spoiled: entrenching
    again would count the choices twice, so it raises, and so does ``reader``. A retry is a build from the file and
    the kept picks."""
    from memory_kernel.runtime.engine import RuntimeEngineError

    from construction_games.interview.kernel_shims import (
        check_engine,
        claim_engine,
        engine_held,
    )
    from construction_games.seed.build import SPOILED

    grammar, stub = _entrenching()
    if inside:
        with claim_engine(stub):  # pyright: ignore[reportArgumentType]
            stub.engine.error = RuntimeEngineError("runtime engine is not running")
            with pytest.raises(RuntimeEngineError):
                grammar.entrench([(WON, LOST)])
            with pytest.raises(StaleGrammar):
                with engine_held(stub):  # pyright: ignore[reportArgumentType]
                    pass
            stub.engine.error = None
            with claim_engine(stub):  # pyright: ignore[reportArgumentType]
                pass  # loads again: the engine holds the store's grammar once more
            with engine_held(stub):  # pyright: ignore[reportArgumentType]
                pass
    else:
        stub.engine.error = RuntimeEngineError("runtime engine is not running")
        with pytest.raises(RuntimeEngineError):
            grammar.entrench([(WON, LOST)])
        with pytest.raises(StaleGrammar):
            check_engine(stub)  # pyright: ignore[reportArgumentType]
        stub.engine.error = None
    assert _won(stub) == 1  # counted once
    with pytest.raises(StaleGrammar, match=SPOILED):
        grammar.entrench([(WON, LOST)])
    with pytest.raises(StaleGrammar, match=SPOILED):
        _ = grammar.reader()
    assert _won(stub) == 1


def test_a_reload_inside_a_block_for_another_store_changes_nothing():
    from construction_games.interview.kernel_shims import claim_engine
    from tests.interview.test_reader import StubRuntime

    grammar, stub = _entrenching()
    other = StubRuntime()
    other.engine = stub.engine
    with claim_engine(other):  # pyright: ignore[reportArgumentType]
        with pytest.raises(RuntimeError, match="another grammar"):
            grammar.entrench([(WON, LOST)])
    assert _won(stub) == 0


def _flat() -> Any:
    from memory_kernel.runtime.grammar import parse_grammar

    path = FIXTURES / "flat-grammar.json"
    return parse_grammar(path.read_bytes(), path.name)


@pytest.mark.needs_fcg
def test_a_build_installs_the_argument_file_before_the_forms(
    interview_engine: Any, monkeypatch: pytest.MonkeyPatch
):
    from construction_games.seed import build

    rows_at_install: list[int] = []
    door = build.install

    def install(store: Any, engine: Any, grammar: Any, **kwargs: Any) -> Any:
        rows_at_install.append(len(store.all()))
        return door(store, engine, grammar, **kwargs)

    monkeypatch.setattr(build, "install", install)
    grammar = build_grammar(SHIPPED, interview_engine)
    assert grammar.argument == argument.load().sha256 and grammar.refused == []
    assert rows_at_install == [0]  # into the fresh store, before any form
    installed = {
        s.id
        for s in grammar.runtime.store.all()
        if s.provenance.get("grammar") == "argument"
    }
    assert installed == {row["id"] for row in table.rows()}
    assert sorted(grammar.forms) == sorted(form.text for form in SHIPPED.forms)
    bare = build_grammar(SHIPPED, interview_engine, argument=None)
    assert bare.argument is None and bare.refused == []
    assert rows_at_install == [0]
    assert not any(s.provenance.get("grammar") for s in bare.runtime.store.all())
    # the forms are taught as the same constructions either way
    assert (bare.forms, bare.answer_specs) == (grammar.forms, grammar.answer_specs)


#: answers whose clause holds a connective or an operator (made up), one or more per shipped form
SAME_WORDS = (
    "because it only works if people run their own nodes",
    "because nobody owns it.",
    "the reason is that nobody can audit it, but the code is open.",
    "the problem is that people can't leave unless they sell everything.",
    "only if the rules never change because one company wants it.",
    "as long as nobody can switch it off, but that may change.",
    "for example my neighbour could not pay because the network was down.",
    "for example, nobody could pay when the network was down.",
    "for instance people might share tools if the app is free.",
    "for instance, it does not work unless everyone joins.",
    "it means nobody can shut it down because the code runs on many machines.",
)


@pytest.mark.needs_fcg
def test_a_slot_holds_the_same_words_whoever_fills_it(interview_engine: Any):
    """Every argument filler refers to its own whole span, so a form's slot records the same words whether the
    generated clause filler or an argument filler fills it: the plan's state-change steps are the same with the file
    and without it, through the same root. Read on the plan itself, whatever the reader makes of argument steps."""
    composed = build_grammar(SHIPPED, interview_engine)
    with_file = {text: walk(composed.runtime, text) for text in SAME_WORDS}
    plain = build_grammar(SHIPPED, interview_engine, argument=None)
    without = {text: walk(plain.runtime, text) for text in SAME_WORDS}
    for text in SAME_WORDS:
        assert with_file[text].root == without[text].root, text
        assert with_file[text].of(*TOOL_STATE) == without[text].of(*TOOL_STATE), text
        assert without[text].of(*TOOL_STATE) and without[text].status == "answered"
        assert with_file[text].of("relation", "mark"), (
            text
        )  # an argument filler filled the slot


def outermost(walked: Walked) -> str:
    """The kind of the relation that spans the whole statement."""
    [(_, statement)] = walked.of("statement")
    [kind] = [
        args["kind"]
        for _, args in walked.of("relation")
        if args["whole"] == statement["text"]
    ]
    return kind


#: "…because…, but…" statements (made up): read right, the objection holds the whole statement
BUT_SENTENCES = (
    "I trust it because the code is open, but the fees are too high.",
    "People use it because it is cheap, but the wallets are confusing.",
)


@pytest.mark.needs_fcg
def test_entrench_moves_a_first_reading(interview_engine: Any):
    """With every connective at one score (``flat-grammar.json``) "because" is read outermost; after five choices of
    the comma-led "but" over it, "but" is, in both statements. Nothing is taught or installed again."""
    flat = _flat()
    grammar = build_grammar(SHIPPED, interview_engine, argument=flat)
    assert grammar.argument == flat.sha256 and grammar.refused == []
    rows = {s.id for s in grammar.runtime.store.all()}
    assert [outermost(walk(grammar.runtime, t)) for t in BUT_SENTENCES] == [
        "reason",
        "reason",
    ]
    grammar.entrench([(BUT_ROW, BECAUSE_ROW)] * 5)
    but, because = (
        grammar.runtime.store.get(BUT_ROW),
        grammar.runtime.store.get(BECAUSE_ROW),
    )
    assert but is not None and because is not None
    assert (but.standing.won, because.standing.lost) == (5, 5)
    assert [outermost(walk(grammar.runtime, t)) for t in BUT_SENTENCES] == [
        "objection",
        "objection",
    ]
    assert {s.id for s in grammar.runtime.store.all()} == rows


# -- what the argument file's install raises -------------------------------------------------------------------------


def _refused_file(case: str) -> tuple[Any, str]:
    """The shipped argument file made one the door refuses, and a word its problems name: ``"example"``, an example
    whose stated steps its sentence does not read as; ``"tool"``, a row (one no example applies) calling a tool the
    catalogue does not have."""
    from memory_kernel.runtime.grammar import parse_grammar

    doc = table.document()
    if case == "example":
        first = doc["examples"][0]
        first["steps"][0]["args"]["text"] = "a statement the sentence does not hold"
        named = first["text"]
    else:
        [row] = [r for r in doc["rows"] if r["id"] == "op.hedge.kind-of.final"]
        row["meaning"] = [
            ["nonesuch", *step[1:]] if step[0] == "mark" else step
            for step in row["meaning"]
        ]
        named = "nonesuch"
    return parse_grammar(json.dumps(doc).encode(), f"refused-{case}.json"), named


@pytest.mark.needs_fcg
@pytest.mark.parametrize("case", ["example", "tool"])
def test_a_refused_argument_file_raises_and_no_grammar_comes_back(
    interview_engine: Any, monkeypatch: pytest.MonkeyPatch, case: str
):
    """A file the door refuses is a ``GrammarError`` out of ``build_grammar``: no grammar comes back, and no form is
    taught after it, so the build never goes on without the argument grammar (spec proof 3, on the demo's side)."""
    from memory_kernel.runtime.grammar import GrammarError

    from construction_games.seed import build

    refused, named = _refused_file(case)
    taught: list[object] = []
    monkeypatch.setattr(build, "_teach_forms", lambda *args: taught.append(args))
    built: Grammar | None = None
    with pytest.raises(GrammarError) as raised:
        built = build_grammar(SHIPPED, interview_engine, argument=refused)
    assert built is None and taught == []
    assert any(named in problem for problem in raised.value.problems)


def test_an_engine_fault_during_the_install_reaches_the_caller_as_the_engines_error(
    monkeypatch: pytest.MonkeyPatch,
):
    """An engine fault while the door reads the file's examples (the kernel lets it out as the engine raised it) is
    the kernel's ``RuntimeEngineError`` out of ``build_grammar``, as from any other engine call of the build, never a
    ``GrammarError``; no form is taught after it."""
    from contextlib import nullcontext

    from memory_kernel.runtime.engine import RuntimeEngineError
    from memory_kernel.runtime.grammar import GrammarError

    from construction_games.seed import build

    def install(*args: object, **kwargs: object) -> None:
        raise RuntimeEngineError("the engine timed out reading an example")

    taught: list[object] = []
    monkeypatch.setattr(build, "claim_engine", lambda runtime: nullcontext())
    monkeypatch.setattr(build, "install", install)
    monkeypatch.setattr(build, "_teach_forms", lambda *args: taught.append(args))
    with pytest.raises(RuntimeEngineError) as raised:
        _ = build_grammar(seed(SLOW), object())  # pyright: ignore[reportArgumentType]
    assert not isinstance(raised.value, GrammarError) and taught == []
