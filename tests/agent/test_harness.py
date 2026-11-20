"""The group agent's harness: which findings a question triggers (read symbolically, through question forms built from
the finding kinds), the one sentence it renders for each from a fixed template of its kind, and the check of what the
answerer chose (a record reference and at most one allowed quotation, no text).

The fixture is the findings tests' (``tests/analysis/test_findings.py``): six invented people and one work, every word,
label, quotation and work invented. Its sessions are built by hand with no events, so no reading's words can be found
in its sentence, and every divide between two categories (each side read by a counted construction reading) is
bounds."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import replace

import pytest

from construction_games.agent import harness
from construction_games.agent.harness import (
    NOT_RECHECKED,
    NOT_TRIGGERED,
    QUESTION_FORMS,
    QUOTATION,
    REPEATED,
    Ground,
    Item,
    Quotation,
    bounded,
    check,
    ground_of,
    question_forms,
    quotations_for,
    render,
    seed_quotations,
    triggered,
)
from construction_games.analysis.findings import KINDS, Finding, all_findings
from construction_games.analysis.table import Session, build_table
from construction_games.analysis.words import words
from construction_games.interview.log import Event
from construction_games.interview.schema import Status
from construction_games.interview.state import squash
from construction_games.seed.build import Grammar
from construction_games.seed.model import Term
from tests.analysis.test_findings import CATEGORIES, SEED, SIX, TABLE, six
from tests.analysis.test_table import E, built, by_words, entry, state

FOUND = all_findings(TABLE, SEED, CATEGORIES)
GROUND = ground_of(SIX.sessions, TABLE, SEED, CATEGORIES)

PLAIN = "consensus:decentralization:meaning:dm-plain"
SPLIT = "divides:seed:ethereum:position:p-captured:p-neutral"
RAISED = "divides:objection:ethereum:position:p-neutral:o-fees"


def grammar(*terms: Term) -> Grammar:
    """A grammar for reading questions alone (no runtime is touched)."""
    return Grammar(
        hash="g-test",
        runtime=None,  # pyright: ignore[reportArgumentType]
        cited={},
        refused=[],
        terms=terms,
        categories={c.id: c for c in SEED.categories},
    )


def record(id: str, found: Sequence[Finding] = FOUND) -> Finding:
    return next(f for f in found if f.id == id)


def marked(found: Sequence[Finding], ground: Ground) -> list[Finding]:
    """The findings as the answer hands them on: each with ``bound`` set."""
    return [replace(f, bound=bounded(f, ground)) for f in found]


# -- the templates ---------------------------------------------------------------------------------------------------

#: depth 3, breadth 4: the table's depth counts the position itself (table.py ``_shape``), and breadth counts its
#: reasons, objections, conditions and links
SHAPE = (
    "statements under it go 2 levels down at the deepest (an example under a reason), and 4 is the largest number "
    + "of reasons, objections, conditions and links a holder makes under it"
)
#: depth 2, breadth 1
SHAPE_2_1 = (
    "statements under it go 1 level down at the deepest (a reason, objection, condition or link), and 1 is the "
    + "largest number of reasons, objections, conditions and links a holder makes under it"
)
RENDERED = {
    PLAIN: "On decentralization, 6 of the 6 who spoke here hold the meaning label of dm-plain; 1 of them has "
    + "confirmed it.",
    "consensus:ethereum:objection:o-fees": "On ethereum, 2 of the 2 who spoke here raise the objection label of o-fees.",
    RAISED: "On ethereum, 3 of the 6 who spoke here hold the position label of p-neutral; 2 of them raised the "
    + f"objection label of o-fees against it; 1 of them gives the reason label of r-open; {SHAPE}.",
    SPLIT: "On ethereum, the group splits on the position between label of p-captured and label of p-neutral, which "
    + "the works cite as opposed: up to 2 of the 6 who spoke here hold label of p-captured, up to 3 hold label "
    + "of p-neutral and up to 0 hold both; behind label of p-captured, up to 2 give the reason it costs too much; "
    + "behind label of p-neutral, up to 1 gives the reason label of r-open.",
    "divides:seed:decentralization:position:dp-no:dp-yes": "On decentralization, the group splits on the position "
    + "between label of dp-no and label of dp-yes, which are inferred from the works to be opposed: up to "
    + "3 of the 6 who spoke here hold label of dp-no, up to 3 hold label of dp-yes and up to 0 hold both.",
    "viewpoints:p1,p2,p3": "3 of the 6 who spoke here form a viewpoint: they hold 4 categories in common (label of "
    + "dm-plain; label of dp-yes; label of c-scale; label of p-neutral), and 2 of these are not held outside it (label "
    + "of dp-yes; label of p-neutral).",
    "same_position_different_meaning:ethereum:p-neutral": "On ethereum, 3 of the 6 who spoke here hold the position "
    + "label of p-neutral; by the word ethereum, 2 of them mean label of m-tool and 1 means label of m-commons; "
    + f"{SHAPE}.",
    "grounded_or_bare:ethereum:p-neutral": "On ethereum, 3 of the 6 who spoke here hold the position label of "
    + f"p-neutral; 2 of them give a reason for it and 1 does not; {SHAPE}.",
    "grounded_or_bare:ethereum:b-local": "On ethereum, 1 of the 6 who spoke here holds the position local first; 0 "
    + f"of them give a reason for it and 1 does not; {SHAPE_2_1}.",
    "grounded_or_bare:decentralization:dp-no": "On decentralization, 3 of the 6 who spoke here hold the position "
    + "label of dp-no; 0 of them give a reason for it and 3 do not; 0 statements are made under it.",
    "outside_literature:ethereum:position:b-local": "On ethereum, 1 of the 6 who spoke here holds the position local "
    + f"first, a category grown from the interviews and outside the literature; {SHAPE_2_1}.",
    "conditions:ethereum:c-scale": "On ethereum, 5 of the 6 who spoke here set the condition label of c-scale; it "
    + "sits under the position label of p-neutral for 3 of them and under label of p-captured for 2.",
    "links:ethereum:l-dec": "On ethereum, 1 of the 2 who spoke here draws the link label of l-dec; it links ethereum "
    + "to decentralization for 1 of them.",
    "silences:ethereum:reason": "On ethereum, 1 person asked about the reason was silent, where 4 spoke.",
    "unanticipated:ethereum:example": "On ethereum, 1 of the 3 who spoke here about the example said things the "
    + "categories do not read yet, in 1 fill.",
    "lone_dissent:ethereum:condition:c-scale": "On ethereum, 1 of the 6 who spoke here sets the condition only if "
    + "run locally where the other 5 set the condition label of c-scale.",
    "uptake_per_work:w-one": "Of the 6 categories the work w-one has in the seed, 6 are held, by 5 of the 6 who "
    + "spoke where they sit.",
    "uptake_per_work:w-four": "Of the 1 category the work w-four has in the seed, 0 are held, by 0 of the 6 who "
    + "spoke where it sits.",
    "outside_literature:ethereum:reason:b-cost": "On ethereum, 2 of the 4 who spoke here give the reason it costs "
    + "too much, a category grown from the interviews and outside the literature.",
}


@pytest.mark.parametrize("id", sorted(RENDERED))
def test_each_kind_renders_one_sentence_from_its_slots(id: str):
    """Digits only, labels bare, the wording rules of each kind: a silence says silent and spoke, an objection divide
    "n hold P; k raised O against it", a lone dissent "holds X where the others hold c", a bounds divide "up to" on
    every count."""
    (found,) = [f for f in marked(FOUND, GROUND) if f.id == id]
    assert render(found) == RENDERED[id]


def slots_of(id: str, **changed: str | int) -> Finding:
    found = record(id)
    return replace(found, text_slots={**found.text_slots, **changed})


def test_a_lone_dissent_says_opposes_only_when_its_categories_are_opposed():
    lone = "lone_dissent:ethereum:condition:c-scale"
    assert "oppos" not in render(record(lone))
    assert render(slots_of(lone, opposed=1)) == (
        "On ethereum, 1 of the 6 who spoke here sets the condition only if run locally where the other 5 set the "
        "condition label of c-scale; it opposes label of c-scale."
    )


def test_a_lone_dissent_of_several_categories_names_them_in_the_plural():
    lone = slots_of(
        "lone_dissent:ethereum:condition:c-scale",
        other_2="c-two",
        other_2_label="label of c-two",
        other_2_n=1,
    )
    assert render(lone) == (
        "On ethereum, 1 of the 6 who spoke here sets the conditions only if run locally and label of c-two where the "
        "other 5 set the condition label of c-scale."
    )
    assert render(replace(lone, text_slots={**lone.text_slots, "opposed": 1})).endswith(
        "; among these, a view opposes label of c-scale."
    )


def test_a_silence_where_no_reading_counts_says_only_that_and_never_n_of_m():
    assert render(slots_of("silences:ethereum:reason", silent=2, spoke=0)) == (
        "On ethereum, 2 people asked about the reason were silent; no reading here counts yet."
    )


def test_a_place_where_only_a_pending_person_spoke_says_no_reading_counts_yet():
    """p1 was asked about a reason and gave nothing; p2's reason is an agent reading not yet confirmed (pending: p2
    spoke). Then a lone p3, whose only position waits for confirmation: no reading counts anywhere. Never "nobody has
    spoken" where a pending person has spoken."""
    asked = (("reason", squash(E)),)
    sessions = {
        "s-1": built("p1", state(E, entry("position", "p1 holds"), asked=asked)),
        "s-2": built(
            "p2",
            state(
                E,
                entry("position", "p2 holds"),
                entry("reason", "p2 waits", agent=True),
            ),
        ),
    }
    table = build_table(
        sessions, by_words({"p1 holds": "p-neutral", "p2 holds": "p-neutral"})
    )
    assert table.pending[(E, "reason")] == ("p2",)
    silent = record("silences:ethereum:reason", all_findings(table, SEED, CATEGORIES))
    assert (
        render(silent)
        == "On ethereum, 1 person asked about the reason was silent; no reading here counts yet."
    )
    alone = {"s-3": built("p3", state(E, entry("position", "p3 waits", agent=True)))}
    waiting = build_table(alone, by_words({}))
    assert waiting.pending[(E, "position")] == ("p3",)
    rendered = [render(f) for f in all_findings(waiting, SEED, CATEGORIES)]
    assert rendered[0] == "No reading counts yet, so viewpoints cannot be told apart."
    assert (
        "No reading counts yet where the categories of the work w-four sit." in rendered
    )
    assert not any("nobody" in s.casefold() or "spoken" in s for s in rendered)


def test_an_unflagged_divide_counts_plainly():
    assert render(record(SPLIT)).count("up to") == 0
    assert (
        "2 of the 6 who spoke here hold label of p-captured, 3 hold label of p-neutral and 0 hold both"
        in render(record(SPLIT))
    )


def test_an_empty_table_says_no_reading_counts_yet():
    """No sessions: one not-separable viewpoint finding and one uptake finding per work, each a fixed sentence, never
    "of the 0"."""
    empty = build_table({}, by_words({}))
    rendered = [render(f) for f in all_findings(empty, SEED, CATEGORIES)]
    assert rendered[0] == "No reading counts yet, so viewpoints cannot be told apart."
    assert (
        "No reading counts yet where the categories of the work w-one sit." in rendered
    )
    assert not any("of the 0" in sentence for sentence in rendered)


def test_pending_people_are_said_only_to_wait_and_are_in_no_count():
    """p1 confirmed m-tool, p2 holds it, p3's meaning is an agent reading not yet confirmed: n 2, m 2, confirmed 1 and
    pending 1, the same value. Pending is its own clause, from the pending slot, and in no count."""
    sessions = {
        "s-1": built(
            "p1", state(E, entry("meaning", "p1 means it", status="confirmed"))
        ),
        "s-2": built("p2", state(E, entry("meaning", "p2 means it"))),
        "s-3": built("p3", state(E, entry("meaning", "p3 waits", agent=True))),
    }
    table = build_table(
        sessions, by_words({"p1 means it": "m-tool", "p2 means it": "m-tool"})
    )
    tool = record(
        "consensus:ethereum:meaning:m-tool", all_findings(table, SEED, CATEGORIES)
    )
    assert [tool.text_slots[k] for k in ("n", "m", "confirmed", "pending")] == [
        2,
        2,
        1,
        1,
    ]
    assert render(tool) == (
        "On ethereum, 2 of the 2 who spoke here hold the meaning label of m-tool; 1 of them has confirmed it; the "
        "reading of 1 other person here is not yet confirmed."
    )
    assert render(slots_of(PLAIN, pending=2)).endswith(
        "; the readings of 2 other people here are not yet confirmed."
    )


def test_a_quotation_on_a_record_of_several_categories_says_which_it_is_for():
    """A divide holds two sides and their reasons: each quotation carries the label of the category it is attached
    through, its work and passage, and its words verbatim. It is never part of the rendered sentence."""
    split = record(SPLIT)
    assert quotations_for(split, GROUND) == (
        Quotation(
            "w-two",
            "chapter one",
            "an invented passage for p-captured",
            on="label of p-captured",
        ),
        Quotation(
            "w-one",
            "chapter one",
            "an invented passage for p-neutral",
            on="label of p-neutral",
        ),
        Quotation(
            "w-one",
            "chapter one",
            "an invented passage for r-open",
            on="label of r-open",
        ),
    )


def test_every_kind_has_a_template():
    assert set(harness._TEMPLATES) | {"divides"} == {  # pyright: ignore[reportPrivateUsage]
        *(kind.__name__ for kind in KINDS),
        "viewpoints_not_separable",
    }


def test_people_too_sparse_to_separate_are_said_so():
    """Three people who each filled two places: every pair shares too few places (findings tests' sparse table)."""
    rows = [
        built(
            row,
            state(
                E, entry("meaning", f"{row} means"), entry("position", f"{row} holds")
            ),
        )
        for row in ("p1", "p2", "p3")
    ]
    found = {f"{s.row} means": "m-tool" for s in rows} | {
        f"{s.row} holds": "p-neutral" for s in rows
    }
    table = build_table({f"s-{n}": s for n, s in enumerate(rows)}, by_words(found))
    (sparse,) = [
        f
        for f in all_findings(table, SEED, CATEGORIES)
        if f.kind == "viewpoints_not_separable"
    ]
    assert render(sparse) == (
        "Viewpoints cannot be told apart among the 3 who spoke here: 3 of the 3 pairs of them share too little of "
        "what they said to be compared."
    )


FORBIDDEN = {
    *"most all none majority minority half halves third thirds quarter quarters every everyone everybody each".split(),
    *"many few several whole unanimous unanimously percent nobody".split(),
}


def fill_texts(sessions: Mapping[str, Session]) -> list[str]:
    """Every entry's words in ``sessions``: text, about and link target."""
    out: list[str] = []
    for session in sessions.values():
        graph = session.state
        for fill in [
            *(f for fs in graph.fills.values() for f in fs),
            *graph.unattached,
        ]:
            out += [t for t in (fill.text, fill.about, fill.to or "") if t.strip()]
    return out


COMMONS = (
    "a commons held in trust",
    "the shared ground of builders",
    "three plain words",
)


def commons() -> tuple[dict[str, Session], list[Finding], Ground]:
    """Three people hold m-commons in their own words, three to five words each."""
    sessions = {
        f"s-{n}": built(f"p{n}", state(E, entry("meaning", t)))
        for n, t in enumerate(COMMONS, start=1)
    }
    table = build_table(sessions, by_words(dict.fromkeys(COMMONS, "m-commons")))
    ground = ground_of(sessions, table, SEED, CATEGORIES)
    return sessions, marked(all_findings(table, SEED, CATEGORIES), ground), ground


@pytest.mark.parametrize("fixture", ["six", "commons"])
def test_no_rendered_sentence_holds_a_fill_a_person_or_a_quotation(fixture: str):
    """Over every finding: no fill text of four words or more, no person or row id, no quotation mark (a chosen
    quotation travels beside the sentence, never in it), and no quantity word.

    Four words, not three: a short label naming a category will use words people said, and a label equal to a whole
    fill is refused where categories are made (``categories.LABEL_IS_TEXT``); the renderer writes labels as they are.
    """
    if fixture == "six":
        private = six(words="the fees run far too high")
        sessions, table = private.sessions, private.table()
        ground = ground_of(sessions, table, SEED, CATEGORIES)
        found = marked(all_findings(table, SEED, CATEGORIES), ground)
    else:
        sessions, found, ground = commons()
    texts = [
        " ".join(t.casefold().split())
        for t in fill_texts(sessions)
        if len(words(t)) >= 4
    ]
    assert texts
    rows = ground.table.rows
    for f in found:
        sentence = render(f)
        flat = " ".join(sentence.casefold().split())
        assert not any(t in flat for t in texts)
        assert not any(
            re.search(rf"(?<![^\W_]){re.escape(r)}(?![^\W_])", sentence) for r in rows
        )
        assert not re.search(r"[“”\"«»‘’]", sentence)
        assert not set(words(sentence)) & FORBIDDEN


# -- the check of the answerer's choice ------------------------------------------------------------------------------


def test_the_check_keeps_valid_choices_and_drops_the_rest_with_fixed_reasons():
    records = {"r1": record(PLAIN), "r2": record("consensus:ethereum:objection:o-fees")}
    items = [
        Item("r1", 0),
        Item("r9"),
        Item(
            "r2", 0
        ),  # the objection category cites w-two once: index 0 is its quotation
        Item("r2", 1),
        Item("r1"),
        Item("r2", -1),
    ]
    kept, dropped = check(items, records, GROUND)
    assert kept == [Item("r1", 0), Item("r2", 0)]
    assert dropped == [
        (Item("r9"), NOT_TRIGGERED),
        (Item("r2", 1), REPEATED),
        (Item("r1"), REPEATED),
        (Item("r2", -1), REPEATED),
    ]
    kept, dropped = check([Item("r2", 1), Item("r2", True)], records, GROUND)
    assert kept == [] and [why for _, why in dropped] == [QUOTATION, QUOTATION]


def test_a_record_that_no_longer_rechecks_is_dropped():
    tampered = replace(record(PLAIN), text_slots={**record(PLAIN).text_slots, "n": 5})
    kept, dropped = check([Item("r1")], {"r1": tampered}, GROUND)
    assert (kept, dropped) == ([], [(Item("r1"), NOT_RECHECKED)])


# -- bounds ----------------------------------------------------------------------------------------------------------


def said_event(row: str, seq: int, text: str) -> Event:
    return Event("said", f"s-{row}", row, E, seq, text=text)


def two_sided(found_in_sentence: bool, status: Status) -> dict[str, Session]:
    """p1 holds p-neutral and p2 p-captured; p3 holds both, in two turns. p3's p-neutral reading counts (``status``:
    proposed or confirmed) and was read by a form whose words are in its sentence, or (``found_in_sentence`` False)
    are not: a form's literal text."""
    first = (
        "the base is neutral." if found_in_sentence else "the base layer stays fair."
    )
    return {
        "s-1": Session("p1", state(E, entry("position", "it should stay neutral", status="confirmed", turn=1, span=(0, 23))),
                       events=(said_event("p1", 1, "it should stay neutral."),)),
        "s-2": Session("p2", state(E, entry("position", "it is captured already", turn=1, span=(0, 23))),
                       events=(said_event("p2", 1, "it is captured already."),)),
        "s-3": Session("p3", state(E, entry("position", "the base is neutral", status=status, turn=1, span=(0, len(first))),
                                   entry("position", "it is captured now", turn=2, span=(0, 19))),
                       events=(said_event("p3", 1, first), said_event("p3", 2, "it is captured now."))),
    }  # fmt: skip


TWO_SIDED_FOUND = {
    "it should stay neutral": "p-neutral",
    "it is captured already": "p-captured",
    "the base is neutral": "p-neutral",
    "it is captured now": "p-captured",
}


@pytest.mark.parametrize("status", ["proposed", "confirmed"])
@pytest.mark.parametrize("found_in_sentence", [True, False])
def test_a_divide_with_a_literal_reading_on_a_side_is_bounds(
    found_in_sentence: bool, status: Status
):
    """n_a 2, n_b 2, both 1 of the 3 who spoke. With p3's counted reading a literal text not in its sentence, proposed
    or confirmed, p3 may be counted on both sides: the divide is bounds, and every count of it says "up to"."""
    sessions = two_sided(found_in_sentence, status)
    table = build_table(sessions, by_words(TWO_SIDED_FOUND))
    divide = record(SPLIT, all_findings(table, SEED, CATEGORIES))
    assert [divide.text_slots[k] for k in ("n_a", "n_b", "both", "m")] == [2, 2, 1, 3]
    ground = ground_of(sessions, table, SEED, CATEGORIES)
    flagged = not found_in_sentence
    assert bounded(divide, ground) is flagged
    up = "up to " if flagged else ""
    assert render(replace(divide, bound=flagged)) == (
        "On ethereum, the group splits on the position between label of p-captured and label of p-neutral, which the "
        f"works cite as opposed: {up}2 of the 3 who spoke here hold label of p-captured, {up}2 hold label of "
        f"p-neutral and {up}1 holds both."
    )


def test_divides_of_the_hand_built_fixture_are_bounds_and_an_objection_divide_never_is():
    """No events: the words behind a counted reading cannot be found, so both seed divides are bounds (the safe side;
    the decentralization one's readings are proposed). An objection divide has no ``both``."""
    assert bounded(record(SPLIT), GROUND)
    assert bounded(
        record("divides:seed:decentralization:position:dp-no:dp-yes"), GROUND
    )
    assert not bounded(record(RAISED), GROUND)
    assert not bounded(record(PLAIN), GROUND)


# -- triggering ------------------------------------------------------------------------------------------------------


def ids(found: Sequence[Finding]) -> list[str]:
    return [f.id for f in found]


def test_a_question_form_triggers_its_kind_on_the_topic_it_names():
    assert ids(
        triggered("So, where does the group split on Ethereum?", FOUND, grammar())
    ) == [RAISED, SPLIT]
    assert ids(
        triggered(
            "what does the group agree on about decentralization", FOUND, grammar()
        )
    ) == [PLAIN]


def test_a_question_form_triggers_on_a_category_label_or_term_it_names():
    assert ids(
        triggered("where does the group split on label of dp-yes?", FOUND, grammar())
    ) == ["divides:seed:decentralization:position:dp-no:dp-yes"]
    stigmergy = Term("stigmergy", E, ("m-tool",))
    question = "where do people mean different things by stigmergy?"
    assert ids(triggered(question, FOUND, grammar())) == []
    assert ids(triggered(question, FOUND, grammar(stigmergy))) == [
        "same_position_different_meaning:ethereum:p-neutral"
    ]


def test_a_form_without_a_topic_triggers_every_finding_of_its_kind():
    assert ids(
        triggered("Which viewpoints does the group hold?", FOUND, grammar())
    ) == [
        "viewpoints:p1,p2,p3",
        "viewpoints:p4,p5,p6",
    ]


def test_a_question_no_form_reads_or_naming_nothing_known_triggers_nothing():
    assert triggered("what is the weather like", FOUND, grammar()) == []
    assert triggered("where does the group split on pizza", FOUND, grammar()) == []


def test_question_forms_are_built_from_the_kinds_present():
    """Every kind has a form; the forms offered are those of the kinds present, one per topic they hold, and each
    offered question triggers something."""
    assert set(QUESTION_FORMS) == {kind.__name__ for kind in KINDS}
    offered = question_forms(FOUND)
    assert "where does the group split on ethereum" in offered
    assert "which viewpoints does the group hold" in offered
    assert all(triggered(q, FOUND, grammar()) for q in offered)
    assert question_forms([record(PLAIN)]) == [
        "what does the group agree on about decentralization"
    ]
    assert question_forms([]) == []


# -- the quotations lookup -------------------------------------------------------------------------------------------


def test_the_quotations_lookup_gives_each_quotation_with_its_work_and_passage():
    lookup = seed_quotations(SEED, CATEGORIES)
    quoted = Quotation("w-two", "chapter one", "an invented passage for dm-plain")
    assert lookup(["dm-plain", "b-local", "no-such-category"]) == (quoted,)
    assert quotations_for(record(PLAIN), GROUND) == (
        replace(quoted, on="label of dm-plain"),
    )
