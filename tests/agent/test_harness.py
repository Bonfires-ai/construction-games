"""The group agent's harness: which findings a question triggers (read symbolically, through question forms built from
the finding kinds), and the check every sentence of an answer passes before it is shown.

The fixture is the findings tests' (``tests/analysis/test_findings.py``): six invented people and one work, every word,
label, quotation and work invented. Its sessions are built by hand with no events, so no reading's words can be found
in their sentence and every divide between two categories is bounds (``bounded``). Each bad sentence below breaks one
rule only: every other number, label and quotation in it is its finding's."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

import pytest

from construction_games.agent.harness import (
    BOUND,
    CONTRIBUTOR,
    LABEL,
    NOT_RECHECKED,
    NOT_TRIGGERED,
    NUMBER,
    OPPOSES,
    PENDING,
    PERSON,
    QUANTIFIER,
    QUESTION_FORMS,
    QUOTATION,
    REPEATED,
    SILENCE,
    SILENCE_N_OF_M,
    Ground,
    Quotation,
    bounded,
    check,
    contributor_texts,
    ground_of,
    question_forms,
    seed_quotations,
    triggered,
)
from construction_games.analysis.findings import KINDS, Finding, all_findings
from construction_games.analysis.table import Session, build_table
from construction_games.analysis.words import words
from construction_games.interview.log import Event
from construction_games.interview.state import squash
from construction_games.seed.build import Grammar
from construction_games.seed.model import Term
from tests.analysis.test_findings import CATEGORIES, SEED, SIX, TABLE
from tests.analysis.test_table import E, built, by_words, entry, state

FOUND = all_findings(TABLE, SEED, CATEGORIES)
GROUND = ground_of(SIX.sessions, TABLE, SEED, CATEGORIES)

#: n 6, m 6, confirmed 1, pending 0
PLAIN = "consensus:decentralization:meaning:dm-plain"
#: n 5, m 6, other_1 c-local ("only if run locally"), other_1_n 1, opposed 0
LONE = "lone_dissent:ethereum:condition:c-scale"
#: n 3, m 6, grounded 2, bare 1, depth 3, breadth 4
GROUNDED = "grounded_or_bare:ethereum:p-neutral"
#: silent 1, spoke 4
SILENT = "silences:ethereum:reason"
#: n_a 2, n_b 3, both 0, m 6
SPLIT = "divides:seed:ethereum:position:p-captured:p-neutral"
#: n 3, m 6, grounded 0, bare 3
YES_BARE = "grounded_or_bare:decentralization:dp-yes"
#: a work nobody takes up: n 0, m 6, categories 1, held 0
UNTAKEN = "uptake_per_work:w-four"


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


def verdict(
    sentence: str, id: str, records: Sequence[Finding], ground: Ground = GROUND
) -> str | None:
    """None when ``check`` keeps the sentence, else the reason it was dropped for."""
    kept, dropped = check([(sentence, id)], records, ground)
    if kept:
        assert kept == [sentence] and dropped == []
        return None
    ((said, reason),) = dropped
    assert said == sentence
    return reason


# -- the brief's tests -----------------------------------------------------------------------------------------------


def test_sentence_with_a_wrong_count_is_dropped():
    records = [record(PLAIN)]
    assert (
        verdict("6 of the 6 who spoke here hold label of dm-plain.", PLAIN, records)
        is None
    )
    assert (
        verdict("5 of the 6 who spoke here hold label of dm-plain.", PLAIN, records)
        == NUMBER
    )
    assert (
        verdict(
            "6 of the 6 who spoke here hold label of dm-plain, 2.5 each.",
            PLAIN,
            records,
        )
        == NUMBER
    )


def test_sentence_with_no_record_is_dropped():
    """A finding the table holds that the question did not trigger, an id no finding has, and a triggered finding
    that no longer rechecks against the table (step b)."""
    records = [record(PLAIN)]
    other = "consensus:ethereum:objection:o-fees"
    assert other in {f.id for f in FOUND}
    assert (
        verdict("2 of the 2 who spoke here hold label of o-fees.", other, records)
        == NOT_TRIGGERED
    )
    assert (
        verdict(
            "6 of the 6 who spoke here hold label of dm-plain.",
            "consensus:made-up",
            records,
        )
        == NOT_TRIGGERED
    )
    tampered = replace(record(PLAIN), text_slots={**record(PLAIN).text_slots, "n": 5})
    assert (
        verdict("5 of the 6 who spoke here hold label of dm-plain.", PLAIN, [tampered])
        == NOT_RECHECKED
    )


def test_quote_must_be_in_the_record():
    """A quotation of a work cited by a category the finding does not name, and one changed by a word, are dropped."""
    records = [record(PLAIN)]
    head = "6 of the 6 who spoke here hold label of dm-plain; a work says"
    assert (
        verdict(f"{head} “an invented passage for r-open”.", PLAIN, records)
        == QUOTATION
    )
    assert (
        verdict(f"{head} “an invented passage for dm-plain indeed”.", PLAIN, records)
        == QUOTATION
    )
    assert (
        verdict(f"{head} “an invented passage for dm-plain.", PLAIN, records)
        == QUOTATION
    )  # unbalanced


COMMONS = "consensus:ethereum:meaning:m-commons"
COMMONS_FILLS = (
    "a commons held in trust",
    "the shared ground of builders",
    "open rails",
)


def commons() -> tuple[dict[str, Session], list[Finding], Ground]:
    """Three people hold m-commons in their own words (n 3, m 3); two of the fills are four words or longer."""
    sessions = {
        f"s-{n}": built(f"p{n}", state(E, entry("meaning", text)))
        for n, text in enumerate(COMMONS_FILLS, start=1)
    }
    table = build_table(sessions, by_words(dict.fromkeys(COMMONS_FILLS, "m-commons")))
    found = all_findings(table, SEED, CATEGORIES)
    return (
        sessions,
        [record(COMMONS, found)],
        ground_of(sessions, table, SEED, CATEGORIES),
    )


def test_contributor_text_never_appears():
    """A sentence holding a fill of four words or more, whatever its case, spacing or commas, is dropped. A fill of
    fewer than four words cannot be told from ordinary words and is let through (a stated limit)."""
    sessions, records, ground = commons()
    head = "3 of the 3 who spoke here hold label of m-commons"
    said = [
        (f"{head}.", None),
        (f"{head}, a commons held in trust.", CONTRIBUTOR),
        (f"{head}: THE shared   ground of builders.", CONTRIBUTOR),
        (f"{head}, a commons, held in trust.", CONTRIBUTOR),
        (f"{head}, on open rails.", None),
    ]
    assert [verdict(s, COMMONS, records, ground) for s, _ in said] == [
        why for _, why in said
    ]
    kept = [s for s, why in said if why is None]
    long = [t for t in contributor_texts(sessions) if len(words(t)) >= 4]
    assert len(long) == 2
    for sentence in kept:
        assert not any(squash(t) in squash(sentence) for t in long)


def test_a_work_quotation_is_exempt_only_inside_quotation_marks():
    """A work that says the very words a person said: quoted, and passing the quotation rule, the sentence stands;
    the same words bare are a contributor's; quoted where no work of the finding's categories says them, dropped."""
    _, records, ground = commons()

    def says_it(categories: Sequence[str]) -> tuple[Quotation, ...]:
        return tuple(
            Quotation(c, "w-two", "chapter one", "a commons held in trust")
            for c in categories
            if c == "m-commons"
        )

    quoting = replace(ground, quotations=says_it)
    head = "3 of the 3 who spoke here hold label of m-commons; a work says"
    assert (
        verdict(f"{head} “a commons held in trust”.", COMMONS, records, quoting) is None
    )
    assert (
        verdict(f"{head} a commons held in trust.", COMMONS, records, quoting)
        == CONTRIBUTOR
    )
    assert (
        verdict(f"{head} “a commons held in trust”.", COMMONS, records, ground)
        == QUOTATION
    )


def test_work_quote_is_allowed():
    """A verbatim quotation of a work its finding's category cites, with the work and passage (whose words and numbers
    are the citation's, not counts)."""
    records = [record(PLAIN)]
    sentence = "6 of the 6 who spoke here hold label of dm-plain; a work says “an invented passage for dm-plain” (w-two, chapter one)."
    assert verdict(sentence, PLAIN, records) is None


# -- the rulings' tests ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("sentence", "expected"),
    [
        ("six of the six who spoke here hold label of dm-plain.", None),
        ("Six of the 6 who spoke here hold label of dm-plain.", None),
        ("five of the six who spoke here hold label of dm-plain.", NUMBER),
        ("twenty-one of the six who spoke here hold label of dm-plain.", NUMBER),
        (
            "6 of the 6 who spoke here hold label of dm-plain; one reading is confirmed.",
            None,
        ),
        (
            "6 of the 6 who spoke here hold label of dm-plain; two readings are confirmed.",
            NUMBER,
        ),
    ],
)
def test_a_number_word_is_checked_like_a_digit(sentence: str, expected: str | None):
    assert verdict(sentence, PLAIN, [record(PLAIN)]) == expected


@pytest.mark.parametrize(
    ("id", "sentence", "expected"),
    [
        (LONE, "All 5 of the 6 who spoke here hold label of c-scale.", QUANTIFIER),
        (LONE, "5 of the 6 who spoke here hold label of c-scale.", None),
        (PLAIN, "All 6 who spoke here hold label of dm-plain.", None),
        (PLAIN, "Everyone of the 6 who spoke here holds label of dm-plain.", None),
        (LONE, "Most of the 6 who spoke here hold label of c-scale.", None),
        (LONE, "Half of the 6 who spoke here hold label of c-scale.", QUANTIFIER),
        (LONE, "Nobody of the 6 who spoke here holds label of c-scale.", QUANTIFIER),
        # "all" and "none" speak of the m who spoke here: both 0 on a divide, bare equal to n, never license them
        (
            SPLIT,
            "Nobody of the 6 who spoke here holds label of p-captured.",
            QUANTIFIER,
        ),
        (YES_BARE, "All of the 6 who spoke here hold label of dp-yes.", QUANTIFIER),
        (UNTAKEN, "Nobody of the 6 who spoke here holds a category of w-four.", None),
        (LONE, "Many of the 6 who spoke here hold label of c-scale.", QUANTIFIER),
        (
            GROUNDED,
            "A third of the 3 who hold label of p-neutral give no reason.",
            None,
        ),
        (
            GROUNDED,
            "Two thirds of the 3 who hold label of p-neutral give a reason.",
            None,
        ),
        (
            GROUNDED,
            "A quarter of the 3 who hold label of p-neutral give a reason.",
            QUANTIFIER,
        ),
        (
            PLAIN,
            "6 of the 6 who spoke here hold label of dm-plain, a share of 6 percent.",
            QUANTIFIER,
        ),
    ],
)
def test_a_quantity_word_must_hold_for_its_finding(
    id: str, sentence: str, expected: str | None
):
    """ "all" with n < m is dropped; each proportion or quantifier word holds only when a count and its total in the
    finding make it true; a vague one ("many") or a share ("percent") never does."""
    assert verdict(sentence, id, [record(id)]) == expected


def test_a_quoted_label_is_dropped_unless_a_work_says_it():
    """A label may be written bare. Inside quotation marks it is a quoted span, kept only when a work attached to the
    finding's categories says exactly that: here a lookup (the seam a literature memory plugs into) that has one."""
    records = [record(PLAIN)]
    assert (
        verdict("6 of the 6 who spoke here hold label of dm-plain.", PLAIN, records)
        is None
    )
    quoted = "6 of the 6 who spoke here hold “label of dm-plain”."
    assert verdict(quoted, PLAIN, records) == QUOTATION

    def says_the_label(categories: Sequence[str]) -> tuple[Quotation, ...]:
        return tuple(
            Quotation(c, "w-two", "chapter one", "label of dm-plain")
            for c in categories
            if c == "dm-plain"
        )

    assert (
        verdict(quoted, PLAIN, records, replace(GROUND, quotations=says_the_label))
        is None
    )


def test_a_label_not_in_the_finding_is_dropped():
    records = [record(PLAIN)]
    sentence = "6 of the 6 who spoke here hold label of dm-plain, not label of dp-yes."
    assert verdict(sentence, PLAIN, records) == LABEL


def test_a_pending_person_appears_in_no_count():
    """Two hold m-tool; a third's meaning is an agent reading not yet confirmed (pending: n 2, m 2, pending 1). The
    pending one is in no m and in no silence: of them a sentence says only that their reading is not yet confirmed."""
    sessions = {
        "s-1": built("p1", state(E, entry("meaning", "p1 means it"))),
        "s-2": built("p2", state(E, entry("meaning", "p2 means it"))),
        "s-3": built("p3", state(E, entry("meaning", "p3 waits", agent=True))),
    }
    table = build_table(
        sessions, by_words({"p1 means it": "m-tool", "p2 means it": "m-tool"})
    )
    found = all_findings(table, SEED, CATEGORIES)
    tool = "consensus:ethereum:meaning:m-tool"
    assert (
        record(tool, found).text_slots["m"],
        record(tool, found).text_slots["pending"],
    ) == (2, 1)
    records = [record(tool, found)]
    ground = ground_of(sessions, table, SEED, CATEGORIES)
    head = "2 of the 2 who spoke here hold label of m-tool"
    assert (
        verdict(f"{head}; 1 more reading is not yet confirmed.", tool, records, ground)
        is None
    )
    assert (
        verdict(f"{head}, and 1 more holds it too.", tool, records, ground) == PENDING
    )
    assert verdict(f"{head}; 1 more said nothing.", tool, records, ground) == PENDING
    assert verdict(f"{head}; 1 more was silent.", tool, records, ground) == SILENCE
    # confirmed 0 (no reading here is confirmed) is not a count of people who hold it
    nobody = "Nobody of the 2 who spoke here holds label of m-tool."
    assert verdict(nobody, tool, records, ground) == QUANTIFIER
    assert (
        verdict(
            "2 of the 3 who spoke here hold label of m-tool.", tool, records, ground
        )
        == NUMBER
    )


def said_event(row: str, seq: int, text: str) -> Event:
    return Event("said", f"s-{row}", row, E, seq, text=text)


def two_sided(found_in_sentence: bool) -> dict[str, Session]:
    """p1 holds p-neutral and p2 p-captured; p3 holds both, in two turns. p3's p-neutral reading is confirmed, read by
    a form whose words are in its sentence, or (``found_in_sentence`` False) are not: a form's literal text."""
    first = (
        "the base is neutral." if found_in_sentence else "the base layer stays fair."
    )
    return {
        "s-1": Session("p1", state(E, entry("position", "it should stay neutral", status="confirmed", turn=1, span=(0, 23))),
                       events=(said_event("p1", 1, "it should stay neutral."),)),
        "s-2": Session("p2", state(E, entry("position", "it is captured already", turn=1, span=(0, 23))),
                       events=(said_event("p2", 1, "it is captured already."),)),
        "s-3": Session("p3", state(E, entry("position", "the base is neutral", status="confirmed", turn=1, span=(0, len(first))),
                                   entry("position", "it is captured now", turn=2, span=(0, 19))),
                       events=(said_event("p3", 1, first), said_event("p3", 2, "it is captured now."))),
    }  # fmt: skip


TWO_SIDED_FOUND = {
    "it should stay neutral": "p-neutral",
    "it is captured already": "p-captured",
    "the base is neutral": "p-neutral",
    "it is captured now": "p-captured",
}


@pytest.mark.parametrize("found_in_sentence", [True, False])
def test_a_flagged_divide_without_up_to_is_dropped(found_in_sentence: bool):
    """n_a 2, n_b 2, both 1 of the 3 who spoke. With p3's confirmed reading a literal text not in its sentence, p3 may
    be counted on both sides (the table's known limit): the divide is bounds, and a sentence giving how many hold both
    must say "up to". The sides need no "at least"."""
    sessions = two_sided(found_in_sentence)
    table = build_table(sessions, by_words(TWO_SIDED_FOUND))
    found = all_findings(table, SEED, CATEGORIES)
    divide = record("divides:seed:ethereum:position:p-captured:p-neutral", found)
    assert [divide.text_slots[k] for k in ("n_a", "n_b", "both", "m")] == [2, 2, 1, 3]
    ground = ground_of(sessions, table, SEED, CATEGORIES)
    assert bounded(divide, ground) is not found_in_sentence
    sides = "2 of the 3 who spoke here hold label of p-captured and 2 hold label of p-neutral"
    plain = verdict(f"{sides}; 1 holds both.", divide.id, [divide], ground)
    assert plain == (None if found_in_sentence else BOUND)
    assert verdict(f"{sides}; up to 1 holds both.", divide.id, [divide], ground) is None
    assert verdict(f"{sides}.", divide.id, [divide], ground) is None


def test_divides_of_the_hand_built_fixture_are_bounds_and_an_objection_divide_never_is():
    """No events: the words behind a confirmed reading cannot be found, so the divide is bounds (the safe side). An
    objection divide has no ``both``."""
    assert bounded(
        record("divides:seed:ethereum:position:p-captured:p-neutral"), GROUND
    )
    assert not bounded(
        record("divides:objection:ethereum:position:p-neutral:o-fees"), GROUND
    )
    assert not bounded(record(PLAIN), GROUND)


@pytest.mark.parametrize(
    ("id", "sentence", "expected"),
    [
        (SILENT, "1 was silent on the reasons where 4 spoke.", None),
        (
            SILENT,
            "1 of the 4 who spoke here was silent on the reasons.",
            SILENCE_N_OF_M,
        ),
        (
            LONE,
            "1 holds only if run locally where the others hold label of c-scale.",
            None,
        ),
        (LONE, "1 opposes label of c-scale with only if run locally.", OPPOSES),
        (
            PLAIN,
            "6 of the 6 who spoke here hold label of dm-plain, p1 among them.",
            PERSON,
        ),
        (
            PLAIN,
            "6 of the 6 who spoke here hold label of dm-plain; nobody here is silent.",
            QUANTIFIER,
        ),
    ],
)
def test_wording_rules_by_kind(id: str, sentence: str, expected: str | None):
    """Silences say silent and spoke, never n of m; a lone dissent opposes only when the finding says opposed; nobody
    is named."""
    assert verdict(sentence, id, [record(id)]) == expected


def test_one_sentence_per_finding():
    records = [record(PLAIN)]
    first = "6 of the 6 who spoke here hold label of dm-plain."
    again = "label of dm-plain is held by 6 of the 6 who spoke here."
    kept, dropped = check([(first, PLAIN), (again, PLAIN)], records, GROUND)
    assert (kept, dropped) == ([first], [(again, REPEATED)])


# -- triggering ------------------------------------------------------------------------------------------------------


def ids(found: Sequence[Finding]) -> list[str]:
    return [f.id for f in found]


def test_a_question_form_triggers_its_kind_on_the_topic_it_names():
    assert ids(
        triggered("So, where does the group split on Ethereum?", FOUND, grammar())
    ) == [
        "divides:objection:ethereum:position:p-neutral:o-fees",
        "divides:seed:ethereum:position:p-captured:p-neutral",
    ]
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
    assert lookup(["dm-plain", "b-local", "no-such-category"]) == (
        Quotation(
            "dm-plain", "w-two", "chapter one", "an invented passage for dm-plain"
        ),
    )
