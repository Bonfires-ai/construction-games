"""Kernel behaviour the interview's grammar depends on, pinned as it is on the pinned kernel (2.0.2); each test's
docstring states the finding (``docs/findings/07-kernel-ledger.md``).

K2, the clause slot. On 2.0.1 a clause slot never completed: the kernel shipped no filler of the clause kind, and a slot
is filled only by a filler of its own kind. Kernel 2.0.2 generates one when it loads a grammar with a clause slot, which
keeps the clause as written, so the mined row ``CLAUSE_ROOT`` (``{X} is too slow because {Y}`` with Y a clause slot,
meaning one ``ground(?x, ?y)`` step) reads completely. The rule the seed follows (the ledger's "Reasons that are
sentences"): the taught form ``{X} is too slow because {Y:clause}``, whose last slot is the reason, taught with
``replace`` over the np rule ``{X} is too slow because {Y}``; and the answer form ``because {Y}`` for a short answer.
Its limits, and which form wins a sentence two forms read, are pinned here too.

K1, the one-word filler: a filler whose word alone is tagged a verb applies since 2.0.2
(``test_a_filler_whose_word_alone_is_a_verb_applies``)."""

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
from memory_kernel.runtime.store import generated_fillers
from memory_kernel.runtime.teach import TeachRequest, confirm, teach

from construction_games.interview.kernel_shims import engine_held
from construction_games.interview.reader import AnswerForm, Reader, teach_answer_forms
from construction_games.interview.state import Read
from tests.interview.conftest import CATALOGUE, CHAT, TEACHER, term_filler

GRAMMAR = "grammar-hash-for-tests"
X_SLOT = {"slot": "x", "fills": "np"}
Y_CLAUSE = {"slot": "y", "fills": "clause"}
#: the spike's mined row: a clause slot after "because", meaning one ``ground`` step about X with Y as its text
CLAUSE_ROOT = CxnSpec(
    id="mined.too-slow-because",
    kind="mined",
    unit="root",
    status="live",
    form=[X_SLOT, "is too slow because", Y_CLAUSE],
    meaning=[
        ["procedure", "?p", "too-slow-because"],
        ["seq", "?p", "1", "?s1"],
        ["ground", "?s1", "?x", "?y"],
    ],
)
#: the rule's form: a taught form whose last slot is the reason, a clause slot (kernel 2.0.2)
BECAUSE_CLAUSE = "{X} is too slow because {Y:clause}"
#: the np rule it replaces (the rule's form until 2.0.2): the same, with an np slot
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
#: a reason whose normalised text is longer than the clause filler's ``CONSUME`` takes (200 characters)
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


def _teach(runtime: Any, form: str, replace: bool = False) -> list[str]:
    """Teach ``form`` with the rule's body on ``runtime`` and confirm it; the kernel's problems when it refuses."""
    request = TeachRequest([form], BECAUSE_BODY, {}, TEACHER, CHAT, replace=replace)
    draft = teach(runtime.store, runtime.engine, request, registry=runtime.registry)
    if draft.problems:
        return draft.problems
    _ = confirm(runtime.store, runtime.engine, draft.draft_id, by=TEACHER)
    return []


def _rules(runtime: Any) -> list[list[object]]:
    """The forms of the live rows whose literal is "is too slow because"."""
    return [s.form for s in runtime.store.live() if "is too slow because" in s.form]


def _taught(make_runtime: Any) -> Any:
    """A runtime taught ``{X} is too slow`` (``make_runtime``), then the np rule, then the rule's form with
    ``replace`` over it: only the clause form is live."""
    runtime = make_runtime(CATALOGUE)
    assert _teach(runtime, BECAUSE) == []
    assert _teach(runtime, BECAUSE_CLAUSE, replace=True) == []
    assert _rules(runtime) == [[X_SLOT, "is too slow because", Y_CLAUSE]]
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


# -- K2: the clause slot completes through the generated filler -------------------------------------------------------


def test_the_clause_filler_is_generated_at_load_never_shipped():
    """K2's cause on 2.0.1, and what 2.0.2 does instead. The base grammar ships fillers of three kinds (np, time,
    verb), and a filler matches only a slot of its own kind (its lock is ``slot <fills>``), so nothing shipped fills a
    clause slot. Kernel 2.0.2 generates one clause filler when it loads a grammar with a clause slot
    (``store.generated_fillers``): it takes up to 200 normalised characters and keeps them as written
    (``clause-span``). A grammar with no clause slot loads none, and the demo carries no clause filler of its own."""
    kinds = {spec.fills for spec in base_specs() if spec.unit == "filler"}
    assert kinds == {"np", "time", "verb"}, (
        f"the shipped filler kinds changed to {sorted(map(str, kinds))}: update K2's finding"
    )
    assert generated_fillers(base_specs()) == []
    [filler] = generated_fillers([*base_specs(), CLAUSE_ROOT])
    assert (filler.id, filler.unit, filler.fills, filler.form, filler.meaning) == (
        "clause",
        "filler",
        "clause",
        [CONSUME],
        [["clause-span", "?x", "?l", "?r"]],
    )


@pytest.mark.needs_fcg
@pytest.mark.parametrize("reason", PROBES)
def test_a_clause_slot_completes_through_the_generated_filler(
    make_runtime: Any, reason: str
):
    """K2, closed by kernel 2.0.2. Every probe turn reads completely through the mined row: x through ``np-the``, y
    through the generated ``clause`` filler, nothing left in the root. The plan's text is the reason as written, a
    leading "the" included. The one exception is a reason that ends in a written "?": the engine reads it, but a
    question mark in the turn's final run of marks never fills a slot, so the plan is unread with no step (a "?" before
    a closing bracket or quote is not in that run: ``test_a_typed_question_mark_after_the_reason_stays_unread``)."""
    runtime = make_runtime(CATALOGUE, CLAUSE_ROOT)
    assert _reading(runtime, OPENING + reason) == (
        True,
        ("mined.too-slow-because", "np-the", "clause"),
        {"x": "the onboarding", "y": PROBES[reason]},
        (),
    )
    plan = _plan(runtime, OPENING + reason)
    steps = [step["args"] for step in plan.tool_steps]
    if reason.endswith("?"):
        assert (plan.status, steps) == ("unread", [])
    else:
        assert (plan.status, steps) == (
            "needs_tools",
            [{"about": "onboarding", "text": reason}],
        )


@pytest.mark.needs_fcg
def test_the_base_grammar_reads_the_question_clause_on_its_own(make_runtime: Any):
    """The control for the probe "who owns it?": alone it reads completely through the base grammar. Inside the clause
    slot only a filler can read its text (a base root spans the whole text, sentinel to sentinel): the generated
    clause filler reads it, and its written "?" keeps the plan unread (the previous test)."""
    runtime = make_runtime(CATALOGUE, CLAUSE_ROOT)
    assert _reading(runtime, "who owns it?") == (
        True,
        ("who-v-y", "np-it", "verb"),
        {"y": "it", "v": "own"},
        (),
    )


@pytest.mark.needs_fcg
def test_the_generated_filler_reads_each_reason_whole_and_as_written(
    make_runtime: Any, reader_for: Callable[..., Reader]
):
    """The generated clause filler is the only filler of its kind, so no np filler competes for the clause slot: a
    reason that starts with "my", holds a possessive or is one pronoun reads whole, and the text is the reason as
    written (``clause-span``), a leading "the" kept."""
    reader = reader_for(make_runtime(CATALOGUE, CLAUSE_ROOT))
    for reason in (
        "nobody owns it",
        "the team is small",
        "Ana left",
        "it breaks",
        "politics",
        "my manager left",
        "Ana's team left",
        "it",
    ):
        assert _effects(reader, OPENING + reason) == [
            ("ground", "onboarding", reason)
        ], reason


@pytest.mark.needs_fcg
def test_a_quantified_reason_reads_through_a_clause_slot(make_runtime: Any):
    """K8, closed by kernel 2.0.2. An np slot's text is read by ``name-span``, the noun-phrase cut, which refuses a
    quantifying determiner ("no", "every") at planning. A clause slot's is read by ``clause-span``, which keeps the
    clause as written, so a quantified reason is no repair."""
    runtime = make_runtime(CATALOGUE, CLAUSE_ROOT)
    for reason in ("no one owns it", "every team is busy"):
        plan = _plan(runtime, OPENING + reason)
        assert (
            plan.status,
            list(plan.diagnostics),
            [step["args"] for step in plan.tool_steps],
        ) == (
            "needs_tools",
            [],
            [{"about": "onboarding", "text": reason}],
        ), reason


# -- the rule: reasons that are sentences -----------------------------------------------------------------------------


@pytest.mark.needs_fcg
def test_a_taught_form_ending_in_the_reason_reads_a_sentence(
    make_runtime: Any, reader_for: Callable[..., Reader]
):
    """The seed's rule. ``{X} is too slow because {Y:clause}`` is taught with the body ``ground(about={X},
    text={Y})``, with ``replace`` over the np rule (``_taught``). ``{Y}`` is a clause slot at the form's end, so the
    generated clause filler takes the rest of the sentence, verbs and all, and the text is the reason as written, a
    leading determiner kept ("the team is small"). A final "." or "!" never reaches it: the kernel reads the sentence
    without it (K3, kernel 2.0.2)."""
    runtime = _taught(make_runtime)
    complete, applied, slots, left = _reading(runtime, OPENING + "nobody owns it")
    assert (complete, applied[1:], left) == (True, ("np-the", "clause"), ())
    assert slots == {"x": "the onboarding", "y": "nobody ⟪own⟫ it"}
    reader = reader_for(runtime)
    for reason, text in {
        "nobody owns it": "nobody owns it",
        "the team is small": "the team is small",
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
def test_the_rules_form_replaces_the_np_rule(make_runtime: Any):
    """A clause slot and an np slot with the same literals and body are one form to the kernel's teach: taught over
    the live np rule, the clause form is refused as competing, and with ``replace`` it takes the np rule's place."""
    runtime = make_runtime(CATALOGUE)
    assert _teach(runtime, BECAUSE) == []
    problems = _teach(runtime, BECAUSE_CLAUSE)
    assert len(problems) == 1 and "teach it with replace" in problems[0], problems
    assert _rules(runtime) == [
        [X_SLOT, "is too slow because", {"slot": "y", "fills": "np"}]
    ]
    assert _teach(runtime, BECAUSE_CLAUSE, replace=True) == []
    assert _rules(runtime) == [[X_SLOT, "is too slow because", Y_CLAUSE]]


@pytest.mark.needs_fcg
def test_the_rules_limits(make_runtime: Any, reader_for: Callable[..., Reader]):
    """The rule's known limits, each as the kernel and the reader behave on 2.0.2.

    - Gone with the clause slot (on 2.0.1 a more specific np filler won the reason slot, or the noun-phrase cut
      refused it, and the turn was a repair): a reason that starts with "my", holds a possessive, is a bare "it" or
      starts with a quantifier reads whole, as written, and is no repair; nor is a leading "the" dropped.
    - The trailing slot is greedy: a second clause or an afterthought goes into the reason.
    - A reason longer than the clause filler takes (200 normalised characters) is unread: the plan is a repair.
    - The reader splits a sentence after any ".", "!" or "?" followed by whitespace, so an abbreviation splits the
      reason ("Mr. Smith left" gives the reason "Mr.": the kernel keeps the dot the tagger reads as part of the word).
    - A typed "?" after the reason: ``test_a_typed_question_mark_after_the_reason_stays_unread``."""
    runtime = _taught(make_runtime)
    reader = reader_for(runtime)
    for reason in (
        "my manager left",
        "Ana's team left",
        "it",
        "no one owns it",
        "every team is busy",
        "the team is small",
    ):
        complete, applied, _, _ = _reading(runtime, OPENING + reason)
        assert complete and applied[1:] == ("np-the", "clause"), (reason, applied)
        plan = _plan(runtime, OPENING + reason)
        assert (plan.status, list(plan.diagnostics)) == ("needs_tools", []), reason
        assert _effects(reader, OPENING + reason) == [
            ("ground", "onboarding", reason)
        ], reason
    for reason in (
        "nobody owns it and the docs are old",
        "nobody owns it, honestly",
    ):
        assert _effects(reader, OPENING + reason) == [("ground", "onboarding", reason)]
    assert len(normalise(LONG_REASON).text) > 200
    complete, _, _, left = _reading(runtime, OPENING + LONG_REASON)
    assert not complete and left, left
    assert _plan(runtime, OPENING + LONG_REASON).status == "repair"
    assert _effects(reader, OPENING + LONG_REASON) == []
    reads = reader.read(OPENING + "Mr. Smith left")
    assert [r.sentence for r in reads] == [OPENING + "Mr.", "Smith left"]
    assert _effects(reader, OPENING + "Mr. Smith left") == [
        ("ground", "onboarding", "Mr.")
    ]


@pytest.mark.needs_fcg
def test_a_typed_question_mark_after_the_reason_stays_unread(
    make_runtime: Any, reader_for: Callable[..., Reader]
):
    """A limit the operator accepted (the agent reads the turn): a reason typed with a final "?" stays unread. Kernel
    2.0.2 never lets a question mark in the turn's final run of marks fill a slot, so the plan is unread with no step
    and no frame; the reader never plans a sentence that ends in "?" in the first place.

    Not covered (ledger K13, open): a "?" before a closing bracket or quote is not in that run, since the closer stays
    with its opener. The sentence does not end in "?", so the reader plans it, and the question is read into the reason
    with its closer."""
    runtime = _taught(make_runtime)
    reader = reader_for(runtime)
    for reason in ("nobody owns it?", "no one owns it?"):
        plan = _plan(runtime, OPENING + reason)
        assert (plan.status, list(plan.tool_steps), list(plan.frames)) == (
            "unread",
            [],
            [],
        ), reason
        assert reader.read(OPENING + reason) == [
            Read(OPENING + reason, (), None, True)
        ], reason
    for reason in ("nobody owns it?)", '"who owns it?"'):
        assert _effects(reader, OPENING + reason) == [
            ("ground", "onboarding", reason)
        ], reason


@pytest.mark.needs_fcg
def test_a_short_reason_reads_through_the_answer_form(
    make_runtime: Any, reader_for: Callable[..., Reader]
):
    """The short-answer path. The answer form ``because {Y}`` (a ``ground`` answer for ``reason``) reads a reason
    sentence that names no topic when ``reason`` was asked. The topic comes from the asked state; ``{Y}`` is an np
    slot, so the text is the noun-phrase cut ("team is small"). Not asked, the same sentence is unread. The answer form
    is taught in the same runtime as ``{X} is too slow`` and the reader knows it by its spec id."""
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
        form=[X_SLOT, "is too slow because", Y_CLAUSE],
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
    before ``{X} is too slow`` is taught and carries 20 failed uses. The mined clause row loses the same sentence,
    though it completes on 2.0.2: it loads below the taught ``{X} is too slow``, whose greedy slot then takes
    "onboarding is too slow because the handoffs" as the topic."""
    text = OPENING + "the handoffs are too slow"
    expected = [("ground", "onboarding", "the handoffs are too slow")]
    runtime = _taught(make_runtime)
    assert _effects(reader_for(runtime), text) == expected
    because = _live(runtime, [X_SLOT, "is too slow because", Y_CLAUSE])
    worse = replace(because, standing=Standing(confirmed=1, uses_failed=20))
    stored_first = make_runtime(CATALOGUE, worse)
    assert _effects(reader_for(stored_first), text) == expected
    mined = make_runtime(CATALOGUE, CLAUSE_ROOT)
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
