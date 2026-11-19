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
    Step,
    Term,
    dump_seed,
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
TEXTS = {WORK: TEXT}
QUOTE = "every bed should be tended by whoever passed it"
#: the work's first sentence, twelve words and more: as a label, claim or passage it copies the work
COPIED = "The gardeners agreed that every bed should be tended by whoever passed it."
OTHER_QUOTE = "a promise kept by many feet"


def sha(quote: str) -> str:
    return hashlib.sha256(squash(quote).encode("utf-8")).hexdigest()


def category(
    id: str, state: str, quote: str = QUOTE, topic: str = "decentralization"
) -> Category:
    return Category(
        id=id,
        topic=topic,
        state=state,
        label=f"label of {id}",
        claim=f"the claim of {id}",
        work=WORK,
        passage="the first page",
        quote=quote,
        quote_sha256=sha(quote),
    )


MEANING = category("c-tended", "meaning")
POSITION = category("c-many-feet", "position", OTHER_QUOTE)
REASON = category("c-passers-by", "reason")
OPPOSED = replace(
    category("c-one-gardener", "position"),
    opposes=("c-many-feet",),
    opposition="inferred",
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
    categories=(MEANING, POSITION, REASON, OPPOSED),
    forms=(TENDED, TWO_STEPS, ANSWER),
    terms=(TERM,),
)


def with_category(index: int, **changes: object) -> Seed:
    categories = list(GOOD.categories)
    categories[index] = replace(categories[index], **changes)
    return replace(GOOD, categories=tuple(categories))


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


#: (a seed with one problem, a fragment of the one sentence that reports it)
PROBLEMS: dict[str, tuple[Callable[[], Seed], str]] = {
    # categories
    "work_not_in_texts": (lambda: with_category(0, work="w-elsewhere"), "not among"),
    "quote_not_found": (
        lambda: with_category(
            0,
            quote="every bed must be tended",
            quote_sha256=sha("every bed must be tended"),
        ),
        "not found",
    ),
    "quote_too_long": (
        lambda: with_category(0, quote="x" * 301, quote_sha256=sha("x" * 301)),
        "longer than 300",
    ),
    "quote_sha256_mismatch": (
        lambda: with_category(0, quote_sha256="0" * 64),
        "quote_sha256",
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
        lambda: with_category(0, passage="p" * 121),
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
    "passage_copies_the_work": (
        lambda: with_category(0, passage=COPIED),
        "passage copies",
    ),
    "quote_too_short": (
        lambda: with_category(
            0, quote="every bed should", quote_sha256=sha("every bed should")
        ),
        "too short or cuts a word",
    ),
    "quote_cuts_a_word": (
        lambda: with_category(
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
    dump_seed(GOOD, path)
    assert load_seed(path) == GOOD
    raw = path.read_text(encoding="utf-8")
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
        del row["opposes"], row["opposition"]
    for row in data["forms"]:
        del row["answers"]
        for step in row["steps"]:  # pyright: ignore[reportGeneralTypeIssues]
            del step["category"]
    seed = load_seed(_write(tmp_path, data))
    assert all(c.opposes == () and c.opposition is None for c in seed.categories)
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
    del data["categories"][0]["quote"]
    with pytest.raises(SeedError, match="quote"):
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
        lambda d: d["forms"][0].update(steps={"tool": "hold"}),
        lambda d: d["forms"][0]["steps"][0].update(args={"about": 3, "text": "x"}),
        lambda d: d["terms"][0].update(categories=[1]),
        lambda d: d.update(forms={}),
    ],
    ids=["opposes", "opposition", "steps", "args", "term-categories", "forms"],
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
