"""Kernel behaviour the interview's grammar depends on, pinned as it is on the pinned kernel (2.0.1); each test's
docstring states the finding (``docs/findings/07-kernel-ledger.md``).

K2, the clause slot that does not complete. The mined row ``CLAUSE_ROOT`` (``{X} is too slow because {Y}`` with Y a
clause slot, meaning one ``ground(?x, ?y)`` step) never reads completely: the kernel ships no filler of the clause kind,
and a slot is filled only by a filler of its own kind, so the clause's text stays in the root. Given a clause filler of
its own (``CLAUSE_FILLER``) the row reads. The rule the seed follows instead (the ledger's "Reasons that are sentences"):
a taught form whose last slot is the reason, and the answer form ``because {Y}`` for a short answer. Its limits, and
which form wins a sentence two forms read, are pinned here too.

K1, the one-word filler that does not apply: a filler whose word alone is tagged a verb compiles to the verb-marked
pattern and never applies in a sentence (``test_a_filler_whose_word_alone_is_a_verb_never_applies``)."""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Callable, Iterator
from dataclasses import replace
from typing import Any

import pytest
from memory_kernel.runtime.base import base_specs
from memory_kernel.runtime.constructions import (
    CONSUME,
    CxnSpec,
    Standing,
    compile_spec,
    precedence,
    spec_id,
)
from memory_kernel.runtime.executor import Turn
from memory_kernel.runtime.normalise import normalise
from memory_kernel.runtime.teach import TeachRequest, confirm, teach

from construction_games.interview.kernel_shims import engine_held
from construction_games.interview.reader import AnswerForm, Reader, teach_answer_forms
from construction_games.interview.state import Read
from tests.interview.conftest import CATALOGUE, CHAT, TEACHER, term_filler

GRAMMAR = "grammar-hash-for-tests"
X_SLOT = {"slot": "x", "fills": "np"}
#: the spike's mined row: a clause slot after "because", meaning one ``ground`` step about X with Y as its text
CLAUSE_ROOT = CxnSpec(
    id="mined.too-slow-because",
    kind="mined",
    unit="root",
    status="live",
    form=[X_SLOT, "is too slow because", {"slot": "y", "fills": "clause"}],
    meaning=[
        ["procedure", "?p", "too-slow-because"],
        ["seq", "?p", "1", "?s1"],
        ["ground", "?s1", "?x", "?y"],
    ],
)
#: a filler of the clause kind (none ships): it consumes its whole span and names it, as ``np-bare`` does for an np
CLAUSE_FILLER = CxnSpec(
    id="hand.clause",
    kind="hand",
    unit="filler",
    fills="clause",
    status="live",
    form=[CONSUME],
    meaning=[["name-span", "?x", "?l", "?r"]],
)
#: the rule's form: a taught form whose last slot is the reason
BECAUSE = "{X} is too slow because {Y}"
BECAUSE_BODY: list[str | dict[str, Any]] = [
    {"call": "ground", "args": {"about": "{X}", "text": "{Y}"}}
]
OPENING = "the onboarding is too slow because "
#: the probe reasons, as written and as the engine reads them (normalised)
PROBES = {
    "nobody owns it": "nobody ⟪own⟫ it",  # a pronoun object
    "the team is small": "the team be small",
    "Ana left": "ana ⟪leave⟫",  # a name
    "who owns it?": "who ⟪own⟫ it ?",  # a clause the base grammar reads on its own
    "it breaks": "it ⟪break⟫",  # a pronoun subject
    "politics": "politics",  # one word
}
#: a reason whose normalised text is longer than ``CONSUME`` takes (200 characters)
LONG_REASON = " ".join(["nobody owns it and the docs are old"] * 6)
_SLOT_UNIT = re.compile(r"slot-(.+)-\d+")


def _turn(text: str) -> Turn:
    return Turn(text, "person", None, ("person",), "interview", None)


def _plan(runtime: Any, text: str) -> Any:
    with engine_held(runtime):
        return asyncio.run(runtime.plan(_turn(text), window=0))


def _reading(
    runtime: Any, text: str
) -> tuple[bool, tuple[str, ...], dict[str, str], tuple[str, ...]]:
    """What the engine returns for ``text``: ``complete``, the applied spec ids, each slot's normalised text (by slot
    name) and the text ``left`` in the root."""
    norm = normalise(text).text
    with engine_held(runtime):
        reading = runtime.engine.comprehend(norm)
    assert reading is not None
    slots: dict[str, str] = {}
    for _, unit, left, right in reading.slots:
        match = _SLOT_UNIT.fullmatch(unit)
        assert match is not None, unit
        slots[match.group(1)] = norm[left:right]
    applied = tuple(spec_id(name) for name in reading.applied)
    return reading.complete, applied, slots, reading.left


def _effects(
    reader: Reader, text: str, asked: tuple[str, str] | None = None
) -> list[tuple[str, str, str]]:
    """Every effect of the turn as ``(tool, about, text)``; [] when nothing is read."""
    return [
        (e.tool, e.about, e.text) for r in reader.read(text, asked) for e in r.effects
    ]


def _taught(make_runtime: Any) -> Any:
    """A runtime taught ``{X} is too slow`` (``make_runtime``) and then the rule's form."""
    runtime = make_runtime(CATALOGUE)
    request = TeachRequest([BECAUSE], BECAUSE_BODY, {}, TEACHER, CHAT)
    draft = teach(runtime.store, runtime.engine, request, registry=runtime.registry)
    assert not draft.problems, draft.problems
    _ = confirm(runtime.store, runtime.engine, draft.draft_id, by=TEACHER)
    return runtime


def _live(runtime: Any, form: list[object]) -> CxnSpec:
    [spec] = [s for s in runtime.store.live() if s.form == form]
    return spec


@pytest.fixture
def reader_for() -> Iterator[Callable[..., Reader]]:
    """``make(runtime, answer_specs=frozenset())``: a ``Reader``, closed at teardown."""
    made: list[Reader] = []

    def make(runtime: Any, answer_specs: frozenset[str] = frozenset()) -> Reader:
        reader = Reader(runtime, GRAMMAR, answer_specs)
        made.append(reader)
        return reader

    yield make
    for reader in made:
        reader.close()


# -- K2: why the clause slot does not complete ------------------------------------------------------------------------


def test_no_filler_of_the_clause_kind_ships():
    """K2's cause. The compiler accepts five slot kinds (``constructions.Fills``: np, name, clause, time, verb), but
    the base grammar ships fillers of three (np, time, verb); and a filler matches only a slot of its own kind (its
    lock is ``slot <fills>``, ``constructions._filler_poles``). So nothing the kernel ships fills a clause slot. When
    the first assert fails a kernel release ships a clause filler: run K2 again."""
    kinds = {spec.fills for spec in base_specs() if spec.unit == "filler"}
    assert "clause" not in kinds, "the kernel now ships a clause filler: run K2 again"
    assert kinds == {"np", "time", "verb"}, (
        f"the shipped filler kinds changed to {sorted(kinds)}: update K2's finding"
    )


@pytest.mark.needs_fcg
@pytest.mark.parametrize("reason", PROBES)
def test_a_clause_slot_without_a_clause_filler_never_completes(
    make_runtime: Any, reason: str
):
    """Every probe turn returns the same shape. ``Reading.slots`` lists both slots, x and y, because the root
    contributes both slot units with their boundaries whether or not a filler fills them: that is what the spike took
    for "both roles bound". Only x is filled (``np-the``, with its ``name-span``). Nothing applies to y, whose text is
    the one piece left in the root, so the reading is incomplete and the plan is a repair. The clause's words make no
    difference: with "it" or without, a name, one word, or a clause the base grammar reads on its own (the next test).
    So no filler reads that text because no clause filler exists. A filler does not leave text behind (none applied
    to y), and "it" is not short of a window (np-it fills np slots only)."""
    runtime = make_runtime(CATALOGUE, CLAUSE_ROOT)
    norm = PROBES[reason]
    assert _reading(runtime, OPENING + reason) == (
        False,
        ("mined.too-slow-because", "np-the"),
        {"x": "the onboarding", "y": norm},
        (norm,),
    )
    plan = _plan(runtime, OPENING + reason)
    assert (plan.status, list(plan.diagnostics)) == (
        "repair",
        [
            "no construction read the whole turn (mined.too-slow-because read part of it)"
        ],
    )


@pytest.mark.needs_fcg
def test_the_base_grammar_reads_the_question_clause_on_its_own(make_runtime: Any):
    """The control for the probe "who owns it?": alone it reads completely through the base grammar. Inside the clause
    slot it does not, because a base root spans the whole text, sentinel to sentinel, and only a filler can read a
    slot's text."""
    runtime = make_runtime(CATALOGUE, CLAUSE_ROOT)
    assert _reading(runtime, "who owns it?") == (
        True,
        ("who-v-y", "np-it", "verb"),
        {"y": "it", "v": "own"},
        (),
    )


@pytest.mark.needs_fcg
def test_a_clause_filler_completes_the_clause_slot(
    make_runtime: Any, reader_for: Callable[..., Reader]
):
    """Candidate (b) works. With a clause filler of the project's own (``CLAUSE_FILLER``), the mined row reads
    completely. Its text goes through the kernel's noun-phrase cut, as every slot's does, so a leading "the" is
    dropped. The clause filler is the only filler of its kind, so a reason that starts with "my", holds a possessive
    or is one pronoun reads whole, which the taught form (a) repairs. Pinned limit: a quantified reason (next test)."""
    runtime = make_runtime(CATALOGUE, CLAUSE_ROOT, CLAUSE_FILLER)
    complete, applied, slots, left = _reading(runtime, OPENING + "nobody owns it")
    assert (complete, applied, left) == (
        True,
        ("mined.too-slow-because", "hand.clause", "np-the"),
        (),
    )
    assert slots == {"x": "the onboarding", "y": "nobody ⟪own⟫ it"}
    reader = reader_for(runtime)
    for reason, text in {
        "nobody owns it": "nobody owns it",
        "the team is small": "team is small",
        "Ana left": "Ana left",
        "it breaks": "it breaks",
        "politics": "politics",
        "my manager left": "my manager left",
        "Ana's team left": "Ana's team left",
        "it": "it",
    }.items():
        assert _effects(reader, OPENING + reason) == [("ground", "onboarding", text)], (
            reason
        )


@pytest.mark.needs_fcg
def test_a_quantified_reason_is_a_repair_whatever_fills_it(make_runtime: Any):
    """Every slot's text is read by ``name-span``, the kernel's noun-phrase cut: a leading determiner is dropped, and
    a quantifying one ("no", "every") is refused at planning. A clause filler cannot avoid this. A text that keeps the
    clause as written would need another span operation in the kernel."""
    runtime = make_runtime(CATALOGUE, CLAUSE_ROOT, CLAUSE_FILLER)
    for reason, norm in {
        "no one owns it": "no one ⟪own⟫ it",
        "every team is busy": "every team be busy",
    }.items():
        plan = _plan(runtime, OPENING + reason)
        assert (plan.status, list(plan.diagnostics)) == (
            "repair",
            [f"'{norm}' is quantified: no keyword applies the quantifier yet"],
        ), reason


# -- the rule: reasons that are sentences -----------------------------------------------------------------------------


@pytest.mark.needs_fcg
def test_a_taught_form_ending_in_the_reason_reads_a_sentence(
    make_runtime: Any, reader_for: Callable[..., Reader]
):
    """Candidate (a), the seed's rule. ``{X} is too slow because {Y}`` is taught with the body ``ground(about={X},
    text={Y})``. ``{Y}`` is an np slot at the form's end, so a noun-phrase filler takes the rest of the sentence,
    verbs and all: ``np-bare`` for most reasons, ``np-the`` for one that starts with "the". The text is the reason as
    written, without a leading determiner ("team is small"). A final "." or "!" never reaches it: the kernel reads the
    sentence without it (K3, kernel 2.0.2)."""
    runtime = _taught(make_runtime)
    complete, applied, slots, left = _reading(runtime, OPENING + "nobody owns it")
    assert (complete, applied[1:], left) == (True, ("np-the", "np-bare"), ())
    assert slots == {"x": "the onboarding", "y": "nobody ⟪own⟫ it"}
    reader = reader_for(runtime)
    for reason, text in {
        "nobody owns it": "nobody owns it",
        "the team is small": "team is small",
        "Ana left": "Ana left",
        "it breaks": "it breaks",
        "it's broken": "it's broken",
        "politics": "politics",
        "nobody owns it.": "nobody owns it",
        "nobody owns it!": "nobody owns it",
    }.items():
        assert _effects(reader, OPENING + reason) == [("ground", "onboarding", text)], (
            reason
        )


@pytest.mark.needs_fcg
def test_a_reason_of_marks_alone_is_unread(
    make_runtime: Any, reader_for: Callable[..., Reader]
):
    """K3b, closed by kernel 2.0.2 for the sentence's final marks. A sentence that stops at "because" draws no root;
    the kernel's retry with " ?" appended is refused when the mark would only fill the trailing slot, and a written
    final mark never fills it (``test_kernel_shims.test_the_retry_mark_never_fills_a_slot``). So neither records the
    reason "?" or ".", and no root read either: unread, and not rooted."""
    reader = reader_for(_taught(make_runtime))
    for sentence in (
        "onboarding is too slow because",
        "onboarding is too slow because.",
    ):
        assert reader.read(sentence) == [Read(sentence, (), None, True, False)], (
            sentence
        )
    # the control: with a reason the same form reads
    assert _effects(reader, "onboarding is too slow because nobody owns it") == [
        ("ground", "onboarding", "nobody owns it")
    ]


@pytest.mark.needs_fcg
def test_the_rules_limits(make_runtime: Any, reader_for: Callable[..., Reader]):
    """The rule's known limits, each as the kernel and the reader behave on 2.0.1.

    - A more specific np filler loads after ``np-bare`` and wins the reason slot when it matches the whole reason, and
      the turn is a repair: a reason that starts with "my" (``np-my``: its owner op is never applied), one that holds
      a possessive (``np-possessive``: the same), one that is a bare "it" (``np-it``: no turn window), and one that
      starts with a quantifier (the noun-phrase cut refuses it).
    - The trailing slot is greedy: a second clause or an afterthought goes into the reason.
    - A reason longer than ``CONSUME`` takes (200 normalised characters) is unread.
    - The reader splits a sentence after any ".", "!" or "?" followed by whitespace, so an abbreviation splits the
      reason ("Mr. Smith left" gives the reason "Mr")."""
    runtime = _taught(make_runtime)
    reader = reader_for(runtime)
    for reason, filler, diagnostic in (
        ("my manager left", "np-my", "?owner (deixis) is never applied"),
        ("Ana's team left", "np-possessive", "?owner (find-entity) is never applied"),
        ("it", "np-it", "the chat's turn window holds 0"),
        ("no one owns it", "np-bare", "'no one ⟪own⟫ it' is quantified"),
    ):
        complete, applied, _, _ = _reading(runtime, OPENING + reason)
        assert complete and filler in applied, (reason, applied)
        plan = _plan(runtime, OPENING + reason)
        assert plan.status == "repair", reason
        assert any(diagnostic in d for d in plan.diagnostics), plan.diagnostics
        assert _effects(reader, OPENING + reason) == [], reason
    for reason in (
        "nobody owns it and the docs are old",
        "nobody owns it, honestly",
    ):
        assert _effects(reader, OPENING + reason) == [("ground", "onboarding", reason)]
    assert len(normalise(LONG_REASON).text) > 200
    complete, _, _, left = _reading(runtime, OPENING + LONG_REASON)
    assert not complete and left, left
    assert _effects(reader, OPENING + LONG_REASON) == []
    reads = reader.read(OPENING + "Mr. Smith left")
    assert [r.sentence for r in reads] == [OPENING + "Mr.", "Smith left"]
    # the slot's text is the kernel's: the abbreviation keeps its "." (one token with it, so no final mark)
    assert _effects(reader, OPENING + "Mr. Smith left") == [
        ("ground", "onboarding", "Mr.")
    ]


@pytest.mark.needs_fcg
def test_a_short_reason_reads_through_the_answer_form(
    make_runtime: Any, reader_for: Callable[..., Reader]
):
    """Candidate (c) works for the short-answer path. The answer form ``because {Y}`` (a ``ground`` answer for
    ``reason``) reads a reason sentence that names no topic when ``reason`` was asked. The topic comes from the asked
    state, and the text is cut as in (a). Not asked, the same sentence is unread. The answer form is taught in the
    same runtime as ``{X} is too slow`` and the reader knows it by its spec id."""
    runtime = make_runtime(CATALOGUE)
    form = AnswerForm("because {Y}", "ground", "reason")
    teach_answer_forms(runtime, [form])
    answer = frozenset(
        s.id for s in runtime.store.live() if s.provenance.get("form") == form.text
    )
    assert answer
    reader = reader_for(runtime, answer)
    asked = ("reason", "onboarding")
    for sentence, text in {
        "because nobody owns it": "nobody owns it",
        "because the team is small": "team is small",
        "Because Ana left.": "Ana left",
    }.items():
        assert _effects(reader, sentence, asked) == [("ground", "onboarding", text)], (
            sentence
        )
    unasked = "because nobody owns it"
    # the answer form's root read it, gated off: unread, and rooted
    assert reader.read(unasked) == [Read(unasked, (), None, True, True)]


# -- greedy slots: which form wins a sentence two forms read ----------------------------------------------------------


def test_precedence_puts_the_longer_taught_form_last_whatever_its_standing():
    """The kernel loads constructions in ascending ``precedence``, and the engine's recency tie-break lets the last
    loaded win. The order is kind first (base < mined < hand < taught), then literal characters, then standing. So
    the rule's form ("is too slow because", 16 characters) loads after ``{X} is too slow`` (9) however the two have
    been used. A mined or hand clause root loads below every taught form, however long its literals."""
    short = CxnSpec(
        id="short",
        kind="taught",
        unit="root",
        form=[X_SLOT, "is too slow"],
        meaning=[["hold", "?s", "?x", "?t"]],
        standing=Standing(confirmed=5, uses_ok=50),
    )
    because = CxnSpec(
        id="because",
        kind="taught",
        unit="root",
        form=[X_SLOT, "is too slow because", {"slot": "y", "fills": "np"}],
        meaning=[["ground", "?s", "?x", "?y"]],
        standing=Standing(uses_failed=50),
    )
    assert precedence(short) < precedence(because)
    assert precedence(CLAUSE_ROOT) < precedence(short)
    hand_root = replace(CLAUSE_ROOT, id="hand.too-slow-because", kind="hand")
    assert precedence(hand_root) < precedence(short)


@pytest.mark.needs_fcg
def test_the_longer_taught_form_wins_a_sentence_both_forms_read(
    make_runtime: Any, reader_for: Callable[..., Reader]
):
    """A sentence both forms read completely: "… is too slow because the handoffs are too slow". The rule's form wins:
    one ``ground`` about "onboarding". The outcome is deterministic. It is the same when the rule's form is stored
    before ``{X} is too slow`` is taught and carries 20 failed uses. Candidate (b) loses the same sentence: its mined
    root loads below the taught ``{X} is too slow``, whose greedy slot then takes "onboarding is too slow because the
    handoffs" as the topic."""
    text = OPENING + "the handoffs are too slow"
    expected = [("ground", "onboarding", "handoffs are too slow")]
    runtime = _taught(make_runtime)
    assert _effects(reader_for(runtime), text) == expected
    because = _live(
        runtime, [X_SLOT, "is too slow because", {"slot": "y", "fills": "np"}]
    )
    worse = replace(because, standing=Standing(confirmed=1, uses_failed=20))
    stored_first = make_runtime(CATALOGUE, worse)
    assert _effects(reader_for(stored_first), text) == expected
    mined = make_runtime(CATALOGUE, CLAUSE_ROOT, CLAUSE_FILLER)
    assert _effects(reader_for(mined), text) == [
        ("hold", "onboarding is too slow because the handoffs", "too slow")
    ]


# -- K1: a one-word filler whose word alone is tagged a verb --------------------------------------------------------


@pytest.mark.needs_fcg
def test_a_filler_whose_word_alone_is_a_verb_applies(make_runtime: Any):
    """K1, closed by kernel 2.0.2. The kernel compiles a filler from its literal alone, so a word the tagger reads as
    a verb on its own ("stigmergy") compiles to the verb-marked pattern ``⟪stigmergy⟫``, which never matches the word
    in a sentence ("stigmergy is too slow" is ``⟦ stigmergy be too slow ⟧``). The released fix also compiles the
    plain word as an alternate: ``concept.stigmergy#v0`` (marked) and ``#v1`` (plain), which applies, and ``spec_id``
    maps it back. The demo still builds no term fillers and cites terms by lookup (``seed.build.terms_in``; K9)."""
    spec = term_filler("stigmergy")
    marked, plain = compile_spec(spec).cxns
    assert (marked.name, plain.name) == ("concept.stigmergy#v0", "concept.stigmergy#v1")
    assert "⟪stigmergy⟫" in json.dumps(marked.conditional_pole, ensure_ascii=False)
    plain_pole = json.dumps(plain.conditional_pole, ensure_ascii=False)
    assert "stigmergy" in plain_pole and "⟪" not in plain_pole
    runtime = make_runtime(
        CATALOGUE, spec
    )  # "{X} is too slow" and the filler, stored as a live row
    complete, applied, slots, _ = _reading(runtime, "stigmergy is too slow")
    assert complete and slots == {"x": "stigmergy"}
    assert "concept.stigmergy" in applied
