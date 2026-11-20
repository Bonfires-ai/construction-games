"""The seed as data: its problems, its JSON and which problems stop a build. Works, quotations and sentences are
invented; ``TEXTS`` stands in for the bibliography's texts."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest

from construction_games.interview.reader import ASKED_ABOUT, UNKNOWN_SLOT_KIND
from construction_games.seed.model import (
    Category,
    Form,
    Seed,
    Source,
    Step,
    Term,
    dump_seed,
    literal_problems,
    load_seed,
    slots,
    step_slot,
    structural_problems,
)
from construction_games.seed.texts import SeedError, squash

WORK = "w-garden"
TEXT = (
    "The gardeners agreed that every bed should be tended by whoever passed it.\n"
    "A path, they said, is a promise kept by many feet."
)
OTHER_WORK = "w-orchard"
OTHER_TEXT = "In the orchard the pickers shared every ladder and every basket they had made together that spring."
TEXTS = {WORK: TEXT, OTHER_WORK: OTHER_TEXT}
QUOTE = "every bed should be tended by whoever passed it"
#: the work's first sentence, twelve words and more: as a label or claim it copies the work
COPIED = "The gardeners agreed that every bed should be tended by whoever passed it."
OTHER_QUOTE = "a promise kept by many feet"
ORCHARD_QUOTE = "the pickers shared every ladder and every basket"
#: the second work's words: thirteen of them in a row as written (its last word keeps a full stop there)
ORCHARD_COPIED = "the pickers shared every ladder and every basket they had made together that spring"


def sha(quote: str) -> str:
    return hashlib.sha256(squash(quote).encode("utf-8")).hexdigest()


def source(quote: str = QUOTE, work: str = WORK) -> Source:
    return Source(
        work=work, passage="the first page", quote=quote, quote_sha256=sha(quote)
    )


def category(
    id: str, state: str, quote: str = QUOTE, topic: str = "decentralization"
) -> Category:
    return Category(
        id=id,
        topic=topic,
        state=state,
        label=f"label of {id}",
        claim=f"the claim of {id}",
        sources=(source(quote),),
    )


MEANING = category("c-tended", "meaning")
POSITION = category("c-many-feet", "position", OTHER_QUOTE)
REASON = replace(category("c-passers-by", "reason"), under="c-many-feet")
OPPOSED = replace(
    category("c-one-gardener", "position"),
    opposes=("c-many-feet",),
    opposition="inferred",
)
LINK = replace(
    category("c-to-the-chain", "link"), under="c-many-feet", other_topic="ethereum"
)

HOLD = Step("hold", {"about": "{X}", "text": "tended by many"}, "c-many-feet")
TENDED = Form("{X} is tended by many", (HOLD,))
TWO_STEPS = Form(
    "{X} is too slow because of {Y}",
    (
        Step("hold", {"about": "{X}", "text": "too slow"}, "c-many-feet"),
        Step("ground", {"about": "{X}", "text": "{Y}"}, "c-passers-by"),
    ),
)
ANSWER = Form(
    "because of {Y}",
    (Step("ground", {"about": ASKED_ABOUT, "text": "{Y}"}),),
    answers="reason",
)
TERM = Term("stigmergy", "decentralization", ("c-tended",))

GOOD = Seed(
    categories=(MEANING, POSITION, REASON, OPPOSED, LINK),
    forms=(TENDED, TWO_STEPS, ANSWER),
    terms=(TERM,),
)


def with_category(index: int, **changes: object) -> Seed:
    categories = list(GOOD.categories)
    categories[index] = replace(categories[index], **changes)
    return replace(GOOD, categories=tuple(categories))


def with_source(index: int, **changes: object) -> Seed:
    """``GOOD`` with the first source of its ``index``-th category changed."""
    first, *rest = GOOD.categories[index].sources
    return with_category(index, sources=(replace(first, **changes), *rest))


def with_second_source(index: int, second: Source) -> Seed:
    """``GOOD`` with a second source added to its ``index``-th category."""
    return with_category(index, sources=(*GOOD.categories[index].sources, second))


def with_form(index: int, form: Form) -> Seed:
    forms = list(GOOD.forms)
    forms[index] = form
    return replace(GOOD, forms=tuple(forms))


def with_step(**changes: object) -> Seed:
    """``GOOD`` with the first form's one step changed."""
    return with_form(0, replace(TENDED, steps=(replace(HOLD, **changes),)))


def with_answer_step(**changes: object) -> Seed:
    step = replace(ANSWER.steps[0], **changes)
    return with_form(2, replace(ANSWER, steps=(step,)))


def with_term(term: Term) -> Seed:
    return replace(GOOD, terms=(term,))


def test_a_correct_seed_has_no_problems():
    assert GOOD.problems(TEXTS) == []
    assert structural_problems(GOOD) == []


def test_the_tree_takes_each_state_under_its_parent():
    """The accepted directions the ``PROBLEMS`` rows refuse the other way round: an example under a reason, and a
    position under a meaning of its topic (as under nothing)."""
    seed = replace(
        GOOD,
        categories=(
            *GOOD.categories,
            replace(category("c-the-north-bed", "example"), under="c-passers-by"),
            replace(category("c-every-bed", "position", OTHER_QUOTE), under="c-tended"),
        ),
    )
    assert seed.problems(TEXTS) == []


def test_a_category_citing_two_works_checks_each_quotation():
    """Two sources, one per work: each quotation is checked against its own work, and both pass; a bad second one is
    reported as the second source's (the ``PROBLEMS`` rows ``second_source_*``)."""
    seed = with_second_source(0, source(ORCHARD_QUOTE, OTHER_WORK))
    assert seed.problems(TEXTS) == []
    assert [s.work for s in seed.categories[0].sources] == [WORK, OTHER_WORK]


def test_a_passage_is_a_locator_and_may_be_a_long_title():
    """A passage names where the quotation is (a post or essay title can be twelve words of the work and more), so it
    is never checked for copying, only capped; a label or claim of the same words is refused (``PROBLEMS``)."""
    assert with_source(0, passage=COPIED).problems(TEXTS) == []
    assert len(COPIED) <= 120
    copied = with_category(0, claim=COPIED).problems(TEXTS)
    assert len(copied) == 1 and "claim copies" in copied[0], copied


#: (a seed with one problem, a fragment of the one sentence that reports it)
PROBLEMS: dict[str, tuple[Callable[[], Seed], str]] = {
    # categories
    "work_not_in_texts": (lambda: with_source(0, work="w-elsewhere"), "not among"),
    "quote_not_found": (
        lambda: with_source(
            0,
            quote="every bed must be tended",
            quote_sha256=sha("every bed must be tended"),
        ),
        "not found",
    ),
    "quote_too_long": (
        lambda: with_source(0, quote="x" * 301, quote_sha256=sha("x" * 301)),
        "longer than 300",
    ),
    "quote_sha256_mismatch": (
        lambda: with_source(0, quote_sha256="0" * 64),
        "quote_sha256",
    ),
    "second_source_quote_too_long": (
        lambda: with_second_source(
            0,
            replace(
                source(ORCHARD_QUOTE, OTHER_WORK),
                quote="x" * 301,
                quote_sha256=sha("x" * 301),
            ),
        ),
        "source 2: the quotation is longer than 300",
    ),
    "second_source_quote_sha256_mismatch": (
        lambda: with_second_source(
            0, replace(source(ORCHARD_QUOTE, OTHER_WORK), quote_sha256="0" * 64)
        ),
        "source 2: quote_sha256",
    ),
    "second_source_quote_not_in_its_work": (
        lambda: with_second_source(0, source(ORCHARD_QUOTE, WORK)),
        "source 2: the quotation is not found in the work 'w-garden'",
    ),
    "no_source": (lambda: with_category(0, sources=()), "cites no source"),
    "reason_under_nothing": (
        lambda: with_category(2, under=""),
        "a reason hangs under a position",
    ),
    "under_an_unknown_id": (
        lambda: with_category(2, under="c-nowhere"),
        "which is not a category",
    ),
    "under_a_category_of_the_wrong_state": (
        lambda: with_category(2, under="c-tended"),
        "a meaning category; a reason hangs under a position",
    ),
    "under_a_category_of_another_topic": (
        lambda: replace(
            GOOD,
            categories=(
                *GOOD.categories[:2],
                replace(REASON, under="c-chain-view"),
                *GOOD.categories[3:],
                category("c-chain-view", "position", topic="ethereum"),
            ),
        ),
        "another topic",
    ),
    "a_meaning_under_a_category": (
        lambda: with_category(0, under="c-many-feet"),
        "a meaning hangs under nothing",
    ),
    "a_position_under_a_reason": (
        lambda: with_category(1, under="c-passers-by"),
        "a position hangs under a meaning or nothing",
    ),
    "an_example_under_a_position": (
        lambda: replace(
            GOOD,
            categories=(
                *GOOD.categories,
                replace(category("c-the-north-bed", "example"), under="c-many-feet"),
            ),
        ),
        "hangs under 'c-many-feet', a position category; an example hangs under a reason",
    ),
    "an_example_under_nothing": (
        lambda: replace(
            GOOD, categories=(*GOOD.categories, category("c-the-north-bed", "example"))
        ),
        "hangs under nothing; an example hangs under a reason",
    ),
    "link_without_its_other_topic": (
        lambda: with_category(4, other_topic=""),
        "a link names its other topic",
    ),
    "link_to_its_own_topic": (
        lambda: with_category(4, other_topic="decentralization"),
        "a link names its other topic",
    ),
    "other_topic_on_a_category_not_a_link": (
        lambda: with_category(1, other_topic="ethereum"),
        "only a link names an other topic",
    ),
    "claim_copies_a_second_work": (
        lambda: with_category(
            0,
            sources=(source(), source(ORCHARD_QUOTE, OTHER_WORK)),
            claim=ORCHARD_COPIED,
        ),
        "claim copies 12 or more consecutive words of the work 'w-orchard'",
    ),
    "unknown_category_topic": (
        lambda: with_category(3, topic="gardening"),
        "unknown topic",
    ),
    "unknown_category_state": (lambda: with_category(3, state="mood"), "unknown state"),
    "duplicate_category_id": (
        lambda: replace(GOOD, categories=(*GOOD.categories, MEANING)),
        "declared 2 times",
    ),
    "opposes_an_unknown_id": (
        lambda: with_category(3, opposes=("c-nowhere",)),
        "not a category",
    ),
    "opposes_itself": (lambda: with_category(3, opposes=("c-one-gardener",)), "itself"),
    "opposes_without_opposition": (
        lambda: with_category(3, opposition=None),
        "no opposition",
    ),
    "opposition_without_opposes": (
        lambda: with_category(0, opposition="cited"),
        "opposes nothing",
    ),
    "label_too_long": (
        lambda: with_category(0, label="l" * 81),
        "label is longer than 80",
    ),
    "passage_too_long": (
        lambda: with_source(0, passage="p" * 121),
        "passage is longer than 120",
    ),
    "claim_too_long": (
        lambda: with_category(0, claim="claim " * 67),
        "claim is longer than 400",
    ),
    "claim_copies_the_work": (lambda: with_category(0, claim=COPIED), "claim copies"),
    "label_copies_the_work": (lambda: with_category(0, label=COPIED), "label copies"),
    "claim_copies_behind_a_format_character": (
        lambda: with_category(0, claim=COPIED.replace("gardeners", "gar\u2063deners")),
        "claim copies",
    ),
    "claim_copies_behind_a_made_up_hyphenated_break": (
        lambda: with_category(0, claim=COPIED.replace("gardeners", "gar-\ndeners")),
        "claim copies",
    ),
    "quote_too_short": (
        lambda: with_source(
            0, quote="every bed should", quote_sha256=sha("every bed should")
        ),
        "too short or cuts a word",
    ),
    "quote_cuts_a_word": (
        lambda: with_source(
            0,
            quote="very bed should be tended by",
            quote_sha256=sha("very bed should be tended by"),
        ),
        "too short or cuts a word",
    ),
    # forms and their steps
    "form_without_steps": (lambda: with_form(0, replace(TENDED, steps=())), "no steps"),
    "form_text_too_long": (
        lambda: with_form(
            0, replace(TENDED, text="{X} is tended by " + "many, " * 20 + "many")
        ),
        "longer than 120",
    ),
    "literal_argument_too_long": (
        lambda: with_step(args={"about": "{X}", "text": "t" * 81}),
        "a literal argument is longer than 80",
    ),
    "form_with_four_steps": (
        lambda: with_form(1, replace(TWO_STEPS, steps=TWO_STEPS.steps * 2)),
        "a form has at most 3",
    ),
    "unknown_tool": (lambda: with_step(tool="plant"), "unknown tool"),
    "args_not_the_tools_parameters": (
        lambda: with_step(args={"about": "{X}"}),
        "takes",
    ),
    "step_uses_a_slot_the_text_lacks": (
        lambda: with_step(args={"about": "{X}", "text": "{Z}"}),
        "does not have",
    ),
    "text_slot_used_by_no_step": (
        lambda: with_form(
            0, replace(TENDED, text="{X} is tended by {Y}", steps=(HOLD,))
        ),
        "no step uses",
    ),
    "slot_of_an_unknown_kind": (
        lambda: with_form(
            1, replace(TWO_STEPS, text="{X} is too slow because of {Y:verb}")
        ),
        UNKNOWN_SLOT_KIND,
    ),
    "answer_form_slot_of_an_unknown_kind": (
        lambda: with_form(2, replace(ANSWER, text="because of {Y:bogus}")),
        UNKNOWN_SLOT_KIND,
    ),
    "step_writes_a_kind_in_a_slot": (
        lambda: with_form(
            1,
            replace(
                TWO_STEPS,
                text="{X} is too slow because of {Y:clause}",
                steps=(
                    TWO_STEPS.steps[0],
                    replace(
                        TWO_STEPS.steps[1], args={"about": "{X}", "text": "{Y:clause}"}
                    ),
                ),
            ),
        ),
        "step 2: the args write a kind in the slot {Y:clause}; a step writes the slot as {Y}",
    ),
    "unknown_step_category": (
        lambda: with_step(category="c-nowhere"),
        "unknown category",
    ),
    "step_category_of_another_state": (
        lambda: with_step(category="c-passers-by"),
        "a reason category",
    ),
    "answer_form_with_two_steps": (
        lambda: with_form(2, replace(ANSWER, steps=ANSWER.steps * 2)),
        "exactly one step",
    ),
    "answer_form_whose_tool_does_not_answer": (
        lambda: with_answer_step(tool="hold"),
        "does not answer",
    ),
    "answer_form_without_one_slot": (
        lambda: with_form(
            2,
            replace(
                ANSWER,
                text="because of the docs",
                steps=(Step("ground", {"about": ASKED_ABOUT, "text": "docs"}),),
            ),
        ),
        "one slot",
    ),
    "answer_form_about_not_asked": (
        lambda: with_answer_step(args={"about": "the docs", "text": "{Y}"}),
        repr(ASKED_ABOUT),
    ),
    "duplicate_form_text": (
        lambda: replace(GOOD, forms=(*GOOD.forms, TENDED)),
        "declared 2 times",
    ),
    "form_texts_equal_once_slots_renamed": (
        lambda: replace(
            GOOD,
            forms=(
                *GOOD.forms,
                Form(
                    "{Y} is tended by many",
                    (Step("hold", {"about": "{Y}", "text": "tended by many"}),),
                ),
            ),
        ),
        "one form to the kernel",
    ),
    "answer_step_text_not_its_slot": (
        lambda: with_answer_step(args={"about": ASKED_ABOUT, "text": "the docs"}),
        "text argument",
    ),
    "answer_tool_with_more_parameters": (
        lambda: with_form(
            2,
            Form(
                "towards {Y}",
                (Step("link", {"about": ASKED_ABOUT, "text": "{Y}", "to": "a goal"}),),
                answers="link",
            ),
        ),
        "only about and text",
    ),
    "main_and_answer_form_share_a_text": (
        lambda: replace(
            GOOD,
            forms=(
                *GOOD.forms,
                Form(
                    "because of {Y}",
                    (Step("ground", {"about": "the docs", "text": "{Y}"}),),
                ),
            ),
        ),
        "share the text",
    ),
    "a_problem_in_the_second_step": (
        lambda: with_form(
            1,
            replace(
                TWO_STEPS,
                steps=(
                    TWO_STEPS.steps[0],
                    replace(TWO_STEPS.steps[1], category="c-many-feet"),
                ),
            ),
        ),
        "step 2",
    ),
    # terms
    "term_not_one_word": (
        lambda: with_term(replace(TERM, text="stig mergy")),
        "one word",
    ),
    "term_too_long": (
        lambda: with_term(replace(TERM, text="s" * 41)),
        "longer than 40",
    ),
    "term_unknown_topic": (
        lambda: with_term(replace(TERM, topic="gardening")),
        "unknown topic",
    ),
    "term_unknown_category": (
        lambda: with_term(replace(TERM, categories=("c-nowhere",))),
        "unknown category",
    ),
    "term_category_not_a_meaning": (
        lambda: with_term(replace(TERM, categories=("c-many-feet",))),
        "not a meaning",
    ),
    "duplicate_term_text": (
        lambda: replace(GOOD, terms=(TERM, TERM)),
        "declared 2 times",
    ),
    "two_terms_are_one_term_to_the_lookup": (
        lambda: replace(GOOD, terms=(TERM, replace(TERM, text="Stigmergy"))),
        "the same term to the lookup",
    ),
}


@pytest.mark.parametrize("kind", sorted(PROBLEMS))
def test_each_problem_is_reported_in_one_sentence(kind: str):
    make, fragment = PROBLEMS[kind]
    problems = make().problems(TEXTS)
    assert len(problems) == 1, problems
    assert fragment in problems[0], problems


#: the problems that make a build meaningless (``build_grammar`` raises for them)
STRUCTURAL = (
    "form_without_steps",
    "unknown_tool",
    "args_not_the_tools_parameters",
    "unknown_category_topic",
    "unknown_category_state",
    "duplicate_category_id",
    "unknown_step_category",
    "answer_form_with_two_steps",
    "answer_form_whose_tool_does_not_answer",
    "answer_form_without_one_slot",
    "answer_form_about_not_asked",
    "answer_step_text_not_its_slot",
    "answer_tool_with_more_parameters",
    "duplicate_form_text",
    "form_texts_equal_once_slots_renamed",
    "main_and_answer_form_share_a_text",
    "term_unknown_topic",
    "term_unknown_category",
    "duplicate_term_text",
    "two_terms_are_one_term_to_the_lookup",
)


@pytest.mark.parametrize("kind", sorted(PROBLEMS))
def test_only_the_structural_problems_stop_a_build(kind: str):
    make, fragment = PROBLEMS[kind]
    found = structural_problems(make())
    if kind in STRUCTURAL:
        assert len(found) == 1 and fragment in found[0], found
    else:
        assert found == []


@pytest.mark.parametrize(
    "variant",
    ["{X} Is too slow", "{X}  is too  slow", "{X} are too slow", "{Y} is too slow"],
)
def test_forms_one_to_the_kernel_are_duplicates(variant: str):
    def slow(text: str) -> Form:
        slot = "{" + text[1] + "}"
        return Form(text, (Step("hold", {"about": slot, "text": "too slow"}),))

    seed = replace(GOOD, forms=(*GOOD.forms, slow("{X} is too slow"), slow(variant)))
    problems = seed.problems(TEXTS)
    assert len(problems) == 1 and "one form to the kernel" in problems[0], problems
    assert structural_problems(seed) == problems


def test_a_slot_may_write_its_kind():
    """A slot is ``{Name}`` or ``{Name:kind}``, the kind ``np`` or ``clause`` (kernel 2.0.2; spaces around either part
    allowed): its name is read without the kind, and a step's argument names it ``{Name}`` (the kernel's body writes no
    kind). A kind is no part of a form's skeleton, so a clause slot and its np twin are one form to the kernel."""
    because = Step("ground", {"about": "{X}", "text": "{Y}"}, "c-passers-by")
    clause = Form("{X} is too slow because {Y:clause}", (because,))
    seed = replace(GOOD, forms=(*GOOD.forms, clause))
    assert seed.problems(TEXTS) == []
    assert slots(clause.text) == ["X", "Y"]
    assert slots("{X:np} is { Y : clause }") == ["X", "Y"]
    assert (step_slot("{Y}"), step_slot("{Y:clause}")) == ("Y", None)
    twin = Form("{X} is too slow because {Y}", (because,))
    problems = replace(seed, forms=(*seed.forms, twin)).problems(TEXTS)
    assert len(problems) == 1 and "one form to the kernel" in problems[0], problems


@pytest.mark.parametrize(
    "slot", ["{Y:verb}", "{Y:}", "{Y:Clause}", "{Y:name}", "{Y:clause:np}"]
)
def test_a_slot_of_another_kind_is_refused(slot: str):
    """Any kind but ``np`` and ``clause`` (an empty one, another case, the compiler's other kinds, a second colon) is
    refused with one fixed sentence; the kernel's teach would refuse the form."""
    form = replace(TWO_STEPS, text="{X} is too slow because of " + slot)
    assert with_form(1, form).problems(TEXTS) == [
        f"form {form.text!r}: {UNKNOWN_SLOT_KIND}"
    ]


def test_a_literal_argument_must_be_words_of_the_forms_text():
    """A step's literal argument (not a slot, not the reader's ``ASKED_ABOUT``) must occur in the form's text outside
    its slots, as whole words, case and spacing aside: else the words a reading records are words nobody said."""

    def hold(text: str, literal: str) -> Form:
        return Form(text, (Step("hold", {"about": "{X}", "text": literal}),))

    assert literal_problems(hold("{X} is too slow", "too slow")) == []
    assert literal_problems(hold("{X} is Too  Slow", "too slow")) == []
    assert literal_problems(ANSWER) == []
    assert literal_problems(TWO_STEPS) == []
    for form in (
        hold("{X}!", "fine"),
        hold("{X} is too slowly", "slow"),
        hold("{X} is too {Y} slow", "too slow"),
    ):
        assert literal_problems(form) == [
            f"form {form.text!r}, step 1: the literal {form.steps[0].args['text']!r} is not words of the form's text"
        ]
    link = Form(
        "{X} is tied to {Y}",
        (Step("link", {"about": "{X}", "text": "{Y}", "to": "ethereum"}),),
    )
    assert literal_problems(link) == [
        f"form {link.text!r}, step 1: the literal 'ethereum' is not words of the form's text"
    ]


def test_a_term_of_non_ascii_letters_and_hyphens_has_no_problem():
    seed = replace(
        GOOD,
        terms=(TERM, replace(TERM, text="λόγος"), replace(TERM, text="peer-to-peer")),
    )
    assert seed.problems(TEXTS) == []


def test_problems_never_raise_on_an_empty_texts_mapping():
    problems = GOOD.problems({})
    assert len(problems) == len(GOOD.categories)
    assert all("not among" in p for p in problems)


# -- the JSON -------------------------------------------------------------------------------------------------------


def test_dump_and_load_round_trip(tmp_path: Path):
    path = tmp_path / "seed.json"
    seed = with_category(
        0,
        sources=(source(), source(ORCHARD_QUOTE, OTHER_WORK)),
        says=("nobody tends it alone", "every bed is everyone's"),
    )
    dump_seed(seed, path)
    assert load_seed(path) == seed
    raw = path.read_text(encoding="utf-8")
    assert json.loads(raw)["categories"][0]["sources"][1] == {
        "work": OTHER_WORK,
        "passage": "the first page",
        "quote": ORCHARD_QUOTE,
        "quote_sha256": sha(ORCHARD_QUOTE),
    }
    assert json.loads(raw)["categories"][4]["other_topic"] == "ethereum"
    assert raw.endswith("}\n")
    assert (
        raw
        == json.dumps(json.loads(raw), indent=2, sort_keys=True, ensure_ascii=False)
        + "\n"
    )
    form = json.loads(raw)["forms"][1]
    assert form == {
        "text": "{X} is too slow because of {Y}",
        "steps": [
            {
                "tool": "hold",
                "args": {"about": "{X}", "text": "too slow"},
                "category": "c-many-feet",
            },
            {
                "tool": "ground",
                "args": {"about": "{X}", "text": "{Y}"},
                "category": "c-passers-by",
            },
        ],
        "answers": None,
    }


def _raw(tmp_path: Path) -> dict[str, list[dict[str, object]]]:
    path = tmp_path / "seed.json"
    dump_seed(GOOD, path)
    return json.loads(path.read_text(encoding="utf-8"))


def _write(tmp_path: Path, data: object) -> Path:
    path = tmp_path / "edited.json"
    _ = path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_fields_with_a_default_may_be_absent(tmp_path: Path):
    data = _raw(tmp_path)
    for row in data["categories"]:
        del row["opposes"], row["opposition"], row["says"], row["under"]
        del row["other_topic"]
    for row in data["forms"]:
        del row["answers"]
        for step in row["steps"]:  # pyright: ignore[reportGeneralTypeIssues]
            del step["category"]
    seed = load_seed(_write(tmp_path, data))
    assert all(c.opposes == () and c.opposition is None for c in seed.categories)
    assert all(
        (c.says, c.under, c.other_topic) == ((), "", "") for c in seed.categories
    )
    assert all(f.answers is None for f in seed.forms)
    assert all(s.category is None for f in seed.forms for s in f.steps)


def test_malformed_json_raises(tmp_path: Path):
    path = tmp_path / "seed.json"
    _ = path.write_text('{"categories": [', encoding="utf-8")
    with pytest.raises(SeedError, match="JSON"):
        _ = load_seed(path)


def test_a_missing_file_raises(tmp_path: Path):
    with pytest.raises(SeedError):
        _ = load_seed(tmp_path / "absent.json")


def test_a_missing_field_raises(tmp_path: Path):
    data = _raw(tmp_path)
    del data["categories"][0]["sources"][0]["quote"]  # pyright: ignore[reportArgumentType, reportIndexIssue]
    with pytest.raises(SeedError, match="quote"):
        _ = load_seed(_write(tmp_path, data))
    data = _raw(tmp_path)
    del data["categories"][0]["sources"]
    with pytest.raises(SeedError, match="sources"):
        _ = load_seed(_write(tmp_path, data))
    data = _raw(tmp_path)
    del data["terms"]
    with pytest.raises(SeedError, match="terms"):
        _ = load_seed(_write(tmp_path, data))


@pytest.mark.parametrize(
    "edit",
    [
        lambda d: d["categories"][0].update(opposes="c-many-feet"),
        lambda d: d["categories"][0].update(opposition="maybe"),
        lambda d: d["categories"][0].update(sources={"work": WORK}),
        lambda d: d["categories"][0]["sources"][0].update(quote=3),
        lambda d: d["categories"][0].update(says="nobody tends it alone"),
        lambda d: d["categories"][0].update(under=None),
        lambda d: d["forms"][0].update(steps={"tool": "hold"}),
        lambda d: d["forms"][0]["steps"][0].update(args={"about": 3, "text": "x"}),
        lambda d: d["terms"][0].update(categories=[1]),
        lambda d: d.update(forms={}),
    ],
    ids=[
        "opposes",
        "opposition",
        "sources",
        "source-quote",
        "says",
        "under",
        "steps",
        "args",
        "term-categories",
        "forms",
    ],
)
def test_a_mistyped_field_raises(
    tmp_path: Path, edit: Callable[[dict[str, object]], None]
):
    data = _raw(tmp_path)
    edit(data)  # pyright: ignore[reportArgumentType]
    with pytest.raises(SeedError):
        _ = load_seed(_write(tmp_path, data))


def test_an_unknown_key_raises(tmp_path: Path):
    data = _raw(tmp_path)
    step = data["forms"][0]["steps"][0]  # pyright: ignore[reportIndexIssue]
    step["categroy"] = step.pop("category")
    with pytest.raises(SeedError, match="categroy"):
        _ = load_seed(_write(tmp_path, data))


def test_skeleton_never_hands_the_kernel_a_text_over_the_form_cap(
    monkeypatch: pytest.MonkeyPatch,
):
    from construction_games.seed import model

    def refuse(*_: object, **__: object) -> object:
        raise AssertionError("an over-cap text reached the kernel's normaliser")

    monkeypatch.setattr(model, "normalised_form", refuse)
    model.skeleton.cache_clear()
    long = "{X} is " + "very " * 30 + "slow"
    assert len(long) > model.MAX_FORM_TEXT
    assert model.skeleton(long) == ("{} is " + "very " * 30 + "slow",)
    model.skeleton.cache_clear()
