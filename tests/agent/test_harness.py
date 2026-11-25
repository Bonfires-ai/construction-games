"""The group agent's harness: which findings a question triggers (read symbolically, through question forms built from
the finding kinds), the one sentence it renders for each from a fixed template of its kind, the readings it gives the
answerer under each record, and the checks of the paragraphs an answerer writes over them.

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
    NO_RECORD,
    PSEUDONYM,
    QUESTION_FORMS,
    Draft,
    Ground,
    Quotation,
    Reading,
    Said,
    argument_row,
    bounded,
    brief,
    check,
    ground_of,
    quotations_for,
    rechecks,
    render,
    seed_quotations,
    triggered,
)
from construction_games.analysis.categories import quotation_mark_in
from construction_games.analysis.findings import KINDS, Finding, all_findings
from construction_games.analysis.snapshot import readings
from construction_games.analysis.table import Session, build_table
from construction_games.analysis.words import words
from construction_games.argument.outline import Clause, Mark, Relation, bare
from construction_games.argument.outline import render as render_outline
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

#: breadth 4, depth 3: breadth is the most reasons, objections, conditions and links one holder has under the position
#: (table.py ``_shape``), and depth 3 a reason with an example under its key
SHAPE = (
    "4 is the largest number of reasons, objections, conditions and links a holder has under it, and a holder has an "
    + "example under a reason"
)
#: breadth 1, depth 2
SHAPE_2_1 = "1 is the largest number of reasons, objections, conditions and links a holder has under it"
RENDERED = {
    PLAIN: "On decentralization, 6 of the 6 here hold the meaning label of dm-plain; 1 of them holds it by a reading "
    + "they confirmed.",
    "consensus:ethereum:objection:o-fees": "On ethereum, 2 of the 2 here hold the objection label of o-fees.",
    RAISED: "On ethereum, 3 of the 6 here hold the position label of p-neutral; 2 of them also hold the "
    + f"objection label of o-fees to it; 1 of them holds the reason label of r-open for it; {SHAPE}.",
    SPLIT: "On ethereum, the group splits on the position between label of p-captured and label of p-neutral, which "
    + "the works cite as opposed: up to 2 of the 6 here hold label of p-captured, up to 3 hold label "
    + "of p-neutral and up to 0 hold both; behind label of p-captured, up to 2 hold the reason it costs too much; "
    + "behind label of p-neutral, up to 1 holds the reason label of r-open.",
    "divides:seed:decentralization:position:dp-no:dp-yes": "On decentralization, the group splits on the position "
    + "between label of dp-no and label of dp-yes, which are inferred from the works to be opposed: up to "
    + "3 of the 6 here hold label of dp-no, up to 3 hold label of dp-yes and up to 0 hold both.",
    "viewpoints:p1,p2,p3": "3 of the 6 people with a view form a viewpoint: they hold 4 categories in common (label of "
    + "dm-plain; label of dp-yes; label of c-scale; label of p-neutral), and 2 of these are not held outside it (label "
    + "of dp-yes; label of p-neutral).",
    "same_position_different_meaning:ethereum:p-neutral": "On ethereum, 3 of the 6 here hold the position "
    + "label of p-neutral; by the word ethereum, 2 of them hold the meaning label of m-tool and 1 holds the meaning "
    + f"label of m-commons; {SHAPE}.",
    "grounded_or_bare:ethereum:p-neutral": "On ethereum, 3 of the 6 here hold the position label of "
    + f"p-neutral; 2 of them have a reason for it and 1 does not; {SHAPE}.",
    "grounded_or_bare:ethereum:b-local": "On ethereum, 1 of the 6 here holds the position local first; 0 "
    + f"of them have a reason for it and 1 does not; {SHAPE_2_1}.",
    "grounded_or_bare:decentralization:dp-no": "On decentralization, 3 of the 6 here hold the position "
    + "label of dp-no; 0 of them have a reason for it and 3 do not.",
    "outside_literature:ethereum:position:b-local": "On ethereum, 1 of the 6 here holds the position local "
    + f"first, a category grown from the interviews and outside the literature; {SHAPE_2_1}.",
    "conditions:ethereum:c-scale": "On ethereum, 5 of the 6 here hold the condition label of c-scale; it "
    + "sits under the position label of p-neutral for 3 of them and under label of p-captured for 2.",
    "links:ethereum:l-dec": "On ethereum, 1 of the 2 here holds the link label of l-dec; it links ethereum "
    + "to decentralization for 1 of them.",
    "silences:ethereum:reason": "On ethereum, 1 person asked about the reason has no reading there, where 4 have "
    + "one.",
    "unanticipated:ethereum:example": "On ethereum, 1 reading on the example is not read by the categories "
    + "yet; it is held by 1 of the 3 here.",
    "lone_dissent:ethereum:condition:c-scale": "On ethereum, 1 of the 6 here holds the condition only if "
    + "run locally where the other 5 hold the condition label of c-scale.",
    "uptake_per_work:w-one": "Of the 6 categories the work w-one has in the seed, 6 are held; 5 of the 6 people "
    + "with a view where they sit hold a category of that work.",
    "uptake_per_work:w-four": "Of the 1 category the work w-four has in the seed, 0 are held; 0 of the 6 people "
    + "with a view where it sits hold a category of that work.",
    "outside_literature:ethereum:reason:b-cost": "On ethereum, 2 of the 4 here hold the reason it costs "
    + "too much, a category grown from the interviews and outside the literature.",
}


@pytest.mark.parametrize("id", sorted(RENDERED))
def test_each_kind_renders_one_sentence_from_its_slots(id: str):
    """Digits only, labels bare, and only readings that stand: "n of the m here" at a place, "the m people with a view" where the
    sentence names no one place; never what people said, made, gave or spoke. A silence says who has no reading where
    how many have one, a consensus "k of them hold it by a reading they confirmed" (holders, as the slot counts), an
    objection divide "n hold P; k of them also hold the objection O to it; c of them hold the reason R for it", a lone
    dissent "holds X where the other n hold c", a bounds divide "up to" on every count, and an uptake how many
    categories are held and, apart, how many people hold a category of the work. Under a position: the most reasons,
    objections, conditions and links one holder has, and nothing where that is 0."""
    (found,) = [f for f in marked(FOUND, GROUND) if f.id == id]
    assert render(found) == RENDERED[id]


def test_one_holder_with_two_confirmed_readings_is_one_holder_by_a_confirmed_reading():
    """p1 holds p-neutral by two confirmed readings from two turns, p2 by one proposed reading: the slot counts
    holders whose cell is confirmed (1), not confirmed readings (2), and the clause speaks of holders."""
    sessions = {
        "s-1": built(
            "p1",
            state(
                E,
                entry("position", "p1 holds", status="confirmed"),
                entry("position", "p1 holds again", status="confirmed"),
            ),
        ),
        "s-2": built("p2", state(E, entry("position", "p2 holds"))),
    }
    found: dict[str, str] = dict.fromkeys(
        ("p1 holds", "p1 holds again", "p2 holds"), "p-neutral"
    )
    table = build_table(sessions, by_words(found))
    held = record(
        "consensus:ethereum:position:p-neutral", all_findings(table, SEED, CATEGORIES)
    )
    assert held.text_slots["confirmed"] == 1
    assert render(held).endswith("; 1 of them holds it by a reading they confirmed.")
    assert "; 2 of them hold it by a reading they confirmed" in render(
        replace(held, text_slots={**held.text_slots, "confirmed": 2})
    )


def test_a_consensus_nobody_has_confirmed_yet_says_nothing_of_confirming():
    """Until someone has done a member check, "0 of them hold it by a reading they confirmed" reads as if people
    declined to confirm: with the count at 0 the clause is left out."""
    (consensus,) = [f for f in marked(FOUND, GROUND) if f.kind == "consensus"][:1]
    nobody = replace(consensus, text_slots={**consensus.text_slots, "confirmed": 0})
    assert "confirmed" not in render(nobody)
    assert render(nobody).startswith(f"On {consensus.text_slots['topic']}, ")


def test_a_holder_whose_confirmed_reading_is_a_trial_forms_holds_it_by_a_reading_they_confirmed():
    """The edge fix round 4 recorded: p1 holds p-neutral by a proposed reading and by a second reading, confirmed, that
    a form on trial read. A form on trial's reading counts like any other, so p1's cell is confirmed and p1 is one of
    the k."""
    sessions = {
        "s-1": built(
            "p1",
            state(
                E,
                entry("position", "p1 holds"),
                entry("position", "p1 holds again", status="confirmed", trial=True),
            ),
        ),
        "s-2": built("p2", state(E, entry("position", "p2 holds"))),
    }
    found: dict[str, str] = dict.fromkeys(
        ("p1 holds", "p1 holds again", "p2 holds"), "p-neutral"
    )
    table = build_table(sessions, by_words(found))
    held = record(
        "consensus:ethereum:position:p-neutral", all_findings(table, SEED, CATEGORIES)
    )
    assert render(held) == (
        "On ethereum, 2 of the 2 here hold the position label of p-neutral; 1 of them holds it by a reading they "
        "confirmed."
    )


def test_a_verb_follows_its_number():
    """One raiser of an objection "also holds" it; 1 pair "shares"; 1 category "is held" and 1 person "holds"."""
    sessions = {
        "s-1": built(
            "p1",
            state(E, entry("position", "p1 holds"), entry("objection", "p1 objects")),
        ),
        "s-2": built("p2", state(E, entry("position", "p2 holds"))),
    }
    found = {"p1 holds": "p-neutral", "p2 holds": "p-neutral", "p1 objects": "o-fees"}
    table = build_table(sessions, by_words(found))
    raised = record(RAISED, all_findings(table, SEED, CATEGORIES))
    assert render(raised).startswith(
        "On ethereum, 2 of the 2 here hold the position label of p-neutral; 1 of them also holds the "
        "objection label of o-fees to it; "
    )
    sparse = Finding(
        "viewpoints_not_separable",
        "viewpoints_not_separable",
        "",
        {"pairs": 3, "sparse": 1, "people": 3},
        (),
        0,
    )
    assert render(sparse) == (
        "Viewpoints cannot be separated among the 3 people with a view: 1 of the 3 pairs of them does not have a "
        "view on enough of the same things to be compared."
    )
    one_pair = replace(sparse, text_slots={"pairs": 1, "sparse": 1, "people": 2})
    assert render(one_pair) == (
        "Viewpoints cannot be separated among the 2 people with a view: 1 of the 1 pair of them does not have a "
        "view on enough of the same things to be compared."
    )
    assert render(slots_of("uptake_per_work:w-four", held=1, n=1)) == (
        "Of the 1 category the work w-four has in the seed, 1 is held; 1 of the 6 people with a view where it sits "
        "holds a category of that work."
    )


def test_an_objection_divides_reason_is_counted_for_the_position_it_sits_under():
    """p1 and p2 hold p-neutral, and p1 the objection to it. Both hold the reason r-open, p2 under p-neutral and p1
    under another position (p-captured, about the fees): the clause counts the holders who have it for p-neutral, 1,
    and says "for it", so it does not deny that p1 holds the reason elsewhere."""
    sessions = {
        "s-1": built(
            "p1",
            state(
                E,
                entry("position", "p1 holds"),
                entry("objection", "p1 objects"),
                entry("position", "p1 holds another", about="the fees"),
                entry("reason", "p1 reason", about="the fees"),
            ),
        ),
        "s-2": built(
            "p2",
            state(E, entry("position", "p2 holds"), entry("reason", "p2 reason")),
        ),
    }
    found = {
        "p1 holds": "p-neutral",
        "p2 holds": "p-neutral",
        "p1 objects": "o-fees",
        "p1 holds another": "p-captured",
        "p1 reason": "r-open",
        "p2 reason": "r-open",
    }
    table = build_table(sessions, by_words(found))
    assert table.holders((E, "reason", "r-open")) == ["p1", "p2"]
    raised = record(RAISED, all_findings(table, SEED, CATEGORIES))
    assert render(raised) == (
        "On ethereum, 2 of the 2 here hold the position label of p-neutral; 1 of them also holds the objection label "
        "of o-fees to it; 1 of them holds the reason label of r-open for it; 1 is the largest number of reasons, "
        "objections, conditions and links a holder has under it."
    )


def slots_of(id: str, **changed: str | int) -> Finding:
    found = record(id)
    return replace(found, text_slots={**found.text_slots, **changed})


def test_a_lone_dissent_says_opposes_only_when_its_categories_are_opposed():
    lone = "lone_dissent:ethereum:condition:c-scale"
    assert "oppos" not in render(record(lone))
    assert render(slots_of(lone, opposed=1)) == (
        "On ethereum, 1 of the 6 here holds the condition only if run locally where the other 5 hold the "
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
        "On ethereum, 1 of the 6 here holds the conditions only if run locally and label of c-two where the "
        "other 5 hold the condition label of c-scale."
    )
    assert render(replace(lone, text_slots={**lone.text_slots, "opposed": 1})).endswith(
        "; among these, a view opposes label of c-scale."
    )


def test_a_silence_says_how_many_have_a_reading_there_and_never_n_of_m():
    assert render(slots_of("silences:ethereum:reason", silent=2, spoke=0)) == (
        "On ethereum, 2 people asked about the reason have no reading there, where 0 have one."
    )
    assert render(slots_of("silences:ethereum:reason", silent=2, spoke=1)) == (
        "On ethereum, 2 people asked about the reason have no reading there, where 1 has one."
    )


def test_a_person_whose_only_reading_was_rejected_or_is_unattached_has_no_reading_there():
    """p1 was asked about a reason and gave nothing. p2 was asked too, and p2's only reason was rejected; p3's only
    reason is unattached (about a subject p3 holds no position on) and p3 was asked. None of the three has a reading
    that stands at the reason place, and nobody else has one: the silence counts the three, where 0 have one."""
    asked = (("reason", squash(E)),)
    sessions = {
        "s-1": built("p1", state(E, entry("position", "p1 holds"), asked=asked)),
        "s-2": built(
            "p2",
            state(
                E,
                entry("position", "p2 holds"),
                entry("reason", "p2 took it back", status="reopened"),
                asked=asked,
            ),
        ),
        "s-3": built(
            "p3",
            state(
                E,
                entry("position", "p3 holds"),
                asked=asked,
                unattached=(entry("reason", "p3 strays", about="the merge"),),
            ),
        ),
    }
    held: dict[str, str] = dict.fromkeys(
        ("p1 holds", "p2 holds", "p3 holds"), "p-neutral"
    )
    table = build_table(sessions, by_words(held))
    silent = record("silences:ethereum:reason", all_findings(table, SEED, CATEGORIES))
    assert render(silent) == (
        "On ethereum, 3 people asked about the reason have no reading there, where 0 have one."
    )


def test_an_unflagged_divide_counts_plainly():
    assert render(record(SPLIT)).count("up to") == 0
    assert (
        "2 of the 6 here hold label of p-captured, 3 hold label of p-neutral and 0 hold both"
        in render(record(SPLIT))
    )


def test_an_empty_table_says_no_reading_stands():
    """No sessions: one not-separable viewpoint finding and one uptake finding per work, each a fixed sentence, never
    "of the 0"."""
    empty = build_table({}, by_words({}))
    rendered = [render(f) for f in all_findings(empty, SEED, CATEGORIES)]
    assert rendered[0] == "No reading stands, so viewpoints cannot be separated."
    assert "No reading stands where the categories of the work w-one sit." in rendered
    assert not any("of the 0" in sentence for sentence in rendered)


#: how p3's reason under the position was read and where it stands: (read by, status)
READ_BY = ("form", "trial form", "agent")
STANDS = [(by, status) for by in READ_BY for status in ("proposed", "confirmed")]
GONE = [(by, status) for by in READ_BY for status in ("reopened", "withdrawn")]


def reading_states(by: str, status: Status, unattached: bool = False) -> list[Finding]:
    """p1, p2 and p3 hold p-neutral. p1 has a reason a seed form read (r-open); p2 was asked for one and gave nothing;
    p3's reason (r-open) was read by ``by`` and has ``status``, or is ``unattached`` (about a subject p3 holds no
    position on)."""
    reason = entry(
        "reason",
        "p3 reason",
        about="the merge" if unattached else E,
        status=status,
        agent=by == "agent",
        trial=by == "trial form",
    )
    placed = () if unattached else (reason,)
    sessions = {
        "s-1": built(
            "p1",
            state(E, entry("position", "p1 holds"), entry("reason", "p1 reason")),
        ),
        "s-2": built(
            "p2",
            state(E, entry("position", "p2 holds"), asked=(("reason", squash(E)),)),
        ),
        "s-3": built(
            "p3",
            state(
                E,
                entry("position", "p3 holds"),
                *placed,
                unattached=(reason,) if unattached else (),
            ),
        ),
    }
    held: dict[str, str] = dict.fromkeys(
        ("p1 holds", "p2 holds", "p3 holds"), "p-neutral"
    )
    held |= dict.fromkeys(("p1 reason", "p3 reason"), "r-open")
    return all_findings(build_table(sessions, by_words(held)), SEED, CATEGORIES)


#: every sentence of ``reading_states`` that speaks of the reason, by finding id: where p3's reason stands, then where
#: it does not (rejected, corrected or unattached). The reason place has a consensus only with two people at it.
P_NEUTRAL = "On ethereum, 3 of the 3 here hold the position label of p-neutral"
REASON_STANDS = {
    "consensus:ethereum:reason:r-open": "On ethereum, 2 of the 2 here hold the reason label of r-open.",
    "grounded_or_bare:ethereum:p-neutral": f"{P_NEUTRAL}; 2 of them have a reason for it and 1 does not; {SHAPE_2_1}.",
    "silences:ethereum:reason": "On ethereum, 1 person asked about the reason has no reading there, where 2 have one.",
    "uptake_per_work:w-one": "Of the 6 categories the work w-one has in the seed, 2 are held; 3 of the 3 people "
    + "with a view where they sit hold a category of that work.",
}
REASON_GONE = {
    "grounded_or_bare:ethereum:p-neutral": f"{P_NEUTRAL}; 1 of them has a reason for it and 2 do not; {SHAPE_2_1}.",
    "silences:ethereum:reason": "On ethereum, 1 person asked about the reason has no reading there, where 1 has one.",
    "uptake_per_work:w-one": REASON_STANDS["uptake_per_work:w-one"],
}


def about_the_reason(found: Sequence[Finding]) -> dict[str, str]:
    """The sentences of ``found`` whose finding is about the reason place, or counts what is under the position."""
    return {f.id: render(f) for f in found if f.id in REASON_STANDS}


@pytest.mark.parametrize(("by", "status"), STANDS)
def test_a_reading_that_stands_is_counted_in_every_sentence_whoever_read_it(
    by: str, status: Status
):
    """A reason read by a seed form, a form on trial or the agent, proposed or confirmed: p3 is counted at the reason
    place and has a reason for the position, in every sentence that speaks of it. Confirmed, p3 holds it by a reading
    they confirmed; nothing else differs."""
    rendered = about_the_reason(reading_states(by, status))
    expected = dict(REASON_STANDS)
    if status == "confirmed":
        consensus = "consensus:ethereum:reason:r-open"
        expected[consensus] = expected[consensus].replace(
            "r-open.", "r-open; 1 of them holds it by a reading they confirmed."
        )
    assert rendered == expected


@pytest.mark.parametrize(("by", "status"), [*GONE, ("form", "unattached")])
def test_a_reading_rejected_corrected_or_unattached_is_in_no_sentence(
    by: str, status: str
):
    """The same reason rejected (reopened), corrected (withdrawn) or unattached: p3 is not at the reason place and has
    no reason for the position; the sentences count p1 alone there and deny nothing else of p3."""
    found = (
        reading_states(by, "proposed", unattached=True)
        if status == "unattached"
        else reading_states(by, status)  # pyright: ignore[reportArgumentType]
    )
    assert about_the_reason(found) == REASON_GONE


def six_with_p2(by: str, status: str) -> dict[str, str]:
    """Every sentence of the six-person fixture (all twelve kinds, both sorts of divide), by finding id, with each of
    p2's entries (the one p2 rejected in the fixture aside) read by ``by`` with the status ``status``; with
    ``unattached``, none of them placed; with ``absent``, none of them there at all."""
    sessions: dict[str, Session] = {}
    for sid, session in SIX.sessions.items():
        if session.row != "p2":
            sessions[sid] = session
            continue
        graph = session.state
        said = [f for fs in graph.fills.values() for f in fs if f.status != "reopened"]
        if status in ("unattached", "absent"):
            loose = tuple(said) if status == "unattached" else ()
            sessions[sid] = built("p2", state(graph.topic, unattached=loose))
            continue
        read = [
            entry(
                f.state,
                f.text,
                about=f.about,
                status=status,  # pyright: ignore[reportArgumentType]
                turn=f.turn,
                agent=by == "agent",
                trial=by == "trial form",
                to=f.to,
            )
            for f in said
        ]
        sessions[sid] = built("p2", state(graph.topic, *read))
    table = build_table(sessions, by_words(SIX.found))
    return {f.id: render(f) for f in all_findings(table, SEED, CATEGORIES)}


#: the one clause that tells a confirmed reading from a proposed one
CONFIRMED = re.compile(r"; \d+ of them holds? it by a reading they confirmed")


@pytest.mark.parametrize("by", ["trial form", "agent"])
def test_every_template_says_the_same_whoever_read_a_reading_that_stands(by: str):
    """Over every finding of the six-person fixture: p2's readings read by a form on trial or by the agent render
    exactly as when a seed form read them, proposed or confirmed; and confirming them changes only how many holders
    hold a consensus by a reading they confirmed."""
    for status in ("proposed", "confirmed"):
        rendered = six_with_p2(by, status)
        assert len(rendered) > 20 and rendered == six_with_p2("form", status)
    proposed, confirmed = six_with_p2(by, "proposed"), six_with_p2(by, "confirmed")
    assert proposed != confirmed
    assert {i: CONFIRMED.sub("", s) for i, s in proposed.items()} == {
        i: CONFIRMED.sub("", s) for i, s in confirmed.items()
    }


@pytest.mark.parametrize(("by", "status"), [*GONE, ("form", "unattached")])
def test_every_template_says_what_it_would_without_a_reading_that_does_not_stand(
    by: str, status: str
):
    """Over every finding of the six-person fixture: with p2's readings rejected, corrected or unattached, each
    sentence is the one the table gives when p2 has no such reading at all. No sentence counts, places or denies
    them."""
    assert six_with_p2(by, status) == six_with_p2("form", "absent")
    assert six_with_p2(by, status) != six_with_p2(by, "proposed")


def example_under_a_reason(reason: Status) -> dict[str, str]:
    """p1 and p2 hold p-neutral; p1 has a reason with ``reason`` as its status and an example under that reason's key
    that stands. Every sentence, by finding id."""
    sessions = {
        "s-1": built(
            "p1",
            state(
                E,
                entry("position", "p1 holds"),
                entry("reason", "p1 reason", status=reason),
                entry("example", "p1 example"),
            ),
        ),
        "s-2": built("p2", state(E, entry("position", "p2 holds"))),
    }
    held = {"p1 holds": "p-neutral", "p2 holds": "p-neutral", "p1 reason": "r-open"}
    table = build_table(sessions, by_words(held))
    return {f.id: render(f) for f in all_findings(table, SEED, CATEGORIES)}


def test_an_example_under_a_reason_is_neither_denied_nor_misplaced():
    """Finding Q2 of the third re-review. With the reason standing, a holder has an example under a reason. With the
    reason rejected the example still stands (its key is live): the sentence about the position says only that 0 of
    its holders have a reason for it, with no clause about what is under it, and the example is counted where it
    sits."""
    two = "On ethereum, 2 of the 2 here hold the position label of p-neutral"
    stands = example_under_a_reason("proposed")
    assert stands["grounded_or_bare:ethereum:p-neutral"] == (
        f"{two}; 1 of them has a reason for it and 1 does not; {SHAPE_2_1}, and a holder has an example under a "
        "reason."
    )
    rejected = example_under_a_reason("reopened")
    assert rejected["grounded_or_bare:ethereum:p-neutral"] == (
        f"{two}; 0 of them have a reason for it and 2 do not."
    )
    assert rejected["consensus:ethereum:position:p-neutral"] == f"{two}."
    for found in (stands, rejected):
        assert found["unanticipated:ethereum:example"] == (
            "On ethereum, 1 reading on the example is not read by the categories yet; it is held by 1 of the 1 here."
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
        "Viewpoints cannot be separated among the 3 people with a view: 3 of the 3 pairs of them do not have a "
        "view on enough of the same things to be compared."
    )


def rejected_children() -> tuple[dict[str, Session], list[Finding]]:
    """p1 and p2 hold p-neutral; p1's only reason is an agent reading p1 rejected. p3 holds p-captured with one reason
    that stands, a second reason the agent read (it stands too) and a rejected example."""
    sessions = {
        "s-1": built(
            "p1",
            state(
                E,
                entry("position", "p1 holds"),
                entry("reason", "p1 reason gone", agent=True, status="reopened"),
            ),
        ),
        "s-2": built("p2", state(E, entry("position", "p2 holds"))),
        "s-3": built(
            "p3",
            state(
                E,
                entry("position", "p3 holds"),
                entry("reason", "p3 reason stands"),
                entry("reason", "p3 reason read by the agent", agent=True),
                entry("example", "p3 example gone", agent=True, status="reopened"),
            ),
        ),
    }
    found = {"p1 holds": "p-neutral", "p2 holds": "p-neutral", "p3 holds": "p-captured"}
    table = build_table(sessions, by_words(found))
    return sessions, all_findings(table, SEED, CATEGORIES)


def test_a_rejected_reason_or_example_is_in_no_count_and_an_agent_reading_is():
    """What is under a position, and whether its holders have a reason, count the readings that stand: p1's rejected
    reason is none, p3's two reasons (a form's and the agent's) are two, and p3's rejected example adds nothing."""
    _, found = rejected_children()
    by_id = {f.id: render(f) for f in found}
    assert by_id["grounded_or_bare:ethereum:p-neutral"] == (
        "On ethereum, 2 of the 3 here hold the position label of p-neutral; 0 of them have a reason for it and 2 do "
        "not."
    )
    assert by_id["grounded_or_bare:ethereum:p-captured"] == (
        "On ethereum, 1 of the 3 here holds the position label of p-captured; 1 of them has a reason for it and 0 do "
        "not; 2 is the largest number of reasons, objections, conditions and links a holder has under it."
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


#: verbs of saying or doing that no template may use: a slot counts readings that stand, never what a person said,
#: made, gave, set, raised or spoke
SAYING = {
    *"spoke spoken speak speaks said say says made make makes gave give gives given raised raise raises".split(),
    *"told tell tells set sets draw draws drew silent silence mean means meant".split(),
}


def rejected_silent() -> tuple[dict[str, Session], list[Finding]]:
    """p1 was asked about a reason and has no reading there; p2's only reason is one p2 rejected."""
    sessions = {
        "s-1": built(
            "p1",
            state(E, entry("position", "p1 holds"), asked=(("reason", squash(E)),)),
        ),
        "s-2": built(
            "p2",
            state(
                E,
                entry("position", "p2 holds"),
                entry("reason", "p2 took it back", agent=True, status="reopened"),
            ),
        ),
    }
    table = build_table(
        sessions, by_words({"p1 holds": "p-neutral", "p2 holds": "p-neutral"})
    )
    return sessions, all_findings(table, SEED, CATEGORIES)


def fixture_of(name: str) -> tuple[Mapping[str, Session], list[Finding], Ground]:
    if name == "six":
        private = six(words="the fees run far too high")
        sessions, table = private.sessions, private.table()
        ground = ground_of(sessions, table, SEED, CATEGORIES)
        return sessions, marked(all_findings(table, SEED, CATEGORIES), ground), ground
    if name == "commons":
        return commons()
    sessions, found = (
        rejected_children() if name == "rejected children" else rejected_silent()
    )
    table = build_table(
        sessions,
        by_words(
            {"p1 holds": "p-neutral", "p2 holds": "p-neutral", "p3 holds": "p-captured"}
        ),
    )
    ground = ground_of(sessions, table, SEED, CATEGORIES)
    return sessions, marked(found, ground), ground


@pytest.mark.parametrize(
    "fixture", ["six", "commons", "rejected children", "rejected silent"]
)
def test_no_rendered_sentence_says_what_was_said_or_holds_a_fill_a_person_or_a_quotation(
    fixture: str,
):
    """Over every finding of four fixtures, two of them with a person whose reading was rejected (a reason under a held
    position; a reason at a place where another person asked has no reading):

    * no verb of saying or doing (``SAYING``), so no sentence asserts or denies a statement a person made;
    * every count of people is "n of the m here" or "n of the m people with a view";
    * no fill text of four words or more, no person or row id, no quotation mark (``categories.quotation_mark_in``: an
      apostrophe between two letters, as in a contraction or possessive, is none; a chosen quotation travels beside
      the sentence), and no quantity word.

    Four words, not three: a short label naming a category will use words people said (a single short text may be its
    own label); the renderer writes labels as they are.
    """
    sessions, found, ground = fixture_of(fixture)
    texts = [
        " ".join(t.casefold().split())
        for t in fill_texts(sessions)
        if len(words(t)) >= 4
    ]
    rows = ground.table.rows
    assert found
    for f in found:
        sentence = render(f)
        flat = " ".join(sentence.casefold().split())
        assert not set(words(sentence)) & SAYING, f.kind
        for count in re.finditer(r"\bof the \d+ (\w+)", sentence, re.IGNORECASE):
            assert count.group(1) in {
                "here",
                "people",
                "pairs",
                "pair",
                "categories",
                "category",
            }, f.kind
        assert not any(t in flat for t in texts)
        assert not any(
            re.search(rf"(?<![^\W_]){re.escape(r)}(?![^\W_])", sentence) for r in rows
        )
        assert not quotation_mark_in(sentence)
        assert not set(words(sentence)) & FORBIDDEN


def test_a_sentence_may_carry_an_apostrophe_inside_a_word_and_no_other_mark():
    """A label's contraction or possessive stays in the sentence and is no quotation mark; the templates add none."""
    for label in ("the people's commons", "the people’s commons", "it’s a commons"):
        sentence = render(slots_of(PLAIN, label=label))
        assert label in sentence and not quotation_mark_in(sentence)
    assert quotation_mark_in(render(slots_of(PLAIN, label="the peoples' commons")))


# -- the check of the account ----------------------------------------------------------------------------------------


def test_the_check_keeps_paragraphs_on_offered_records_and_drops_the_rest_with_fixed_reasons():
    """Each paragraph is dropped at the first rule it fails: it names a record, and only records offered; its text
    names no person by a pseudonym (``P`` and digits as a word). A person's words quoted in double quotation marks, or
    four of them in a row, drop nothing (the operator's decision of 2026-11-20 replaces the two checks that did).
    Nothing else of the text is read (numbers, quantity words, an apostrophe or a single quote), and the quotation
    numbers are not the check's: one not offered is left out where the answer is built."""
    records = {"r1": record(PLAIN), "r2": record("consensus:ethereum:objection:o-fees")}
    given = brief("a question", records, GROUND, "what is counted")
    kept_drafts = [
        Draft("All six hold it, which is most of the group.", ("r1",)),
        Draft("The holders' view and the sides’ view.", ("r2", "r1"), (1,)),
        Draft("A quotation number past the end.", ("r1",), (9,)),
        Draft(
            'One person calls it "a commons held in common", another «plain».', ("r1",)
        ),
        Draft("Peer to peer (P2P) tools and MP3 files are no pseudonym.", ("r1",)),
    ]
    bad = [
        (Draft("No record.", ()), NO_RECORD),
        (Draft("A record not offered.", ("r1", "r9")), NO_RECORD),
        (Draft("P1 holds it plain.", ("r1",)), PSEUDONYM),
        (Draft("As P12's words show, it is plain.", ("r1",)), PSEUDONYM),
        (Draft("P1 holds it, on nothing offered.", ("r9",)), NO_RECORD),
    ]
    kept, dropped = check([*kept_drafts, *(d for d, _ in bad)], given)
    assert kept == kept_drafts
    assert dropped == bad


def test_the_brief_carries_under_each_record_the_readings_it_counts():
    """A record counts the readings of its cells (a row's reading in a column it rests on) or, for readings no category
    reads, the uncategorised readings of its place. Each goes to the answerer as its person's pseudonym, its sentiment
    and the person's words: never its row."""
    counted = readings(SIX.sessions, by_words(SIX.found), lambda fill, topic: "mixed")
    ground = replace(GROUND, readings=counted)
    plain = record(PLAIN)
    given = brief("a question", {"r1": plain}, ground, "what is counted")
    under = [
        r
        for r in counted
        if (r.row, (r.topic, r.state, r.category or "")) in plain.cells
    ]
    assert under and given.records[0].readings == tuple(
        Said(r.person, "mixed", r.words) for r in under
    )
    assert not any(row in repr(given) for row in TABLE.rows)
    unread = Reading("p1", "P1", E, "reason", None, "neutral", "it is cheap to run")
    held = Reading("p2", "P2", E, "reason", "r-open", "critical", "it is open")
    other = Reading("p3", "P3", E, "condition", None, None, "only when it is small")
    found = Finding(
        f"unanticipated:{E}:reason",
        "unanticipated",
        E,
        {"topic": E, "state": "reason", "n": 1, "m": 2, "fills": 1},
        (),
        0,
    )
    alone = replace(GROUND, readings=(unread, held, other))
    assert harness.readings_of(found, alone) == (unread,)
    assert brief("q", {"r1": found}, alone, "c").records[0].readings == (
        Said("P1", "neutral", "it is cheap to run"),
    )


#: the spec's example (2f), invented: "not" and "would" on the statement, a condition inside it with its own "could"
TRUST = "I would not trust it if one company could change the rules"
TRUSTED = Clause(
    TRUST,
    (Mark("modal", "would"), Mark("negation", "not")),
    (
        Relation(
            "condition",
            "if",
            Clause("one company could change the rules", (Mark("modal", "could"),), ()),
        ),
    ),
)


def test_a_reading_with_an_argument_is_given_with_its_lines_and_a_bare_one_with_none():
    """Beside a reading's words the answerer is given its argument as ``outline.render`` writes it (the words in
    quotation marks with the statement's marks, then an indented line per inner relation): its lines, and no id, no
    score, no construction. A reading with no argument kept, or a bare one, is given none (``""``)."""
    record_ = record(PLAIN)
    row, (topic, state, category) = record_.cells[0]
    argued = Reading(row, "P1", topic, state, category, "neutral", TRUST, TRUSTED)
    plain = Reading(row, "P2", topic, state, category, None, "it is plain")
    whole = Reading(
        row, "P3", topic, state, category, None, "kept whole", bare("kept whole")
    )
    ground = replace(GROUND, readings=(argued, plain, whole))
    [offer] = brief("a question", {"r1": record_}, ground, "what is counted").records
    assert offer.readings == (
        Said("P1", "neutral", TRUST, render_outline(TRUSTED)),
        Said("P2", None, "it is plain"),
        Said("P3", None, "kept whole"),
    )
    assert offer.readings[0].argument.split("\n") == [
        f"“{TRUST}” · would (modal) · not (negation)",
        "  if (condition): “one company could change the rules” · could (modal)",
    ]
    assert offer.readings[1].argument == offer.readings[2].argument == ""
    assert "cx" not in repr(offer) and row not in repr(offer)


def test_the_brief_stays_bounded_when_its_readings_carry_arguments():
    """The bound on what the answerer is given holds with arguments: at most ``BRIEF_READINGS`` readings under a
    record, each with its own argument, then how many more."""
    record_ = record(PLAIN)
    row, (topic, state, category) = record_.cells[0]
    many = tuple(
        Reading(row, f"P{n}", topic, state, category, None, TRUST, TRUSTED)
        for n in range(1, 12)
    )
    [offer] = brief("q", {"r1": record_}, replace(GROUND, readings=many), "c").records
    assert len(offer.readings) == harness.BRIEF_READINGS == 8
    assert offer.more == 3
    assert all(said.argument == render_outline(TRUSTED) for said in offer.readings)


def test_a_page_is_sent_an_argument_in_the_persons_own_words_and_nothing_for_a_bare_one():
    """What a page is sent of a reading's argument (``argument_row``): its marks, each its kind and the person's own
    writing of its word (``not`` for any negation), negations first, then modals, then hedges; its relations, each its
    kind, the connective as the person wrote it, its clause's words, marks and relations. No id, no score, no key, no
    construction, no slot. None when no argument was kept or it is bare."""
    assert argument_row(None) is None
    assert argument_row(bare(TRUST)) is None
    assert argument_row(TRUSTED) == {
        "marks": [
            {"kind": "negation", "word": "not"},
            {"kind": "modal", "word": "would"},
        ],
        "relations": [
            {
                "kind": "condition",
                "word": "if",
                "words": "one company could change the rules",
                "marks": [{"kind": "modal", "word": "could"}],
                "relations": [],
            }
        ],
    }
    said = "I think it Won’t last, Because nobody Could check it, For instance the fees"
    reason = "nobody Could check it, For instance the fees"
    nested = Clause(
        said,
        (Mark("hedge", "i think"), Mark("negation", "n’t")),
        (
            Relation(
                "reason",
                "because",
                Clause(
                    reason,
                    (Mark("modal", "could"), Mark("negation", "nobody")),
                    (Relation("example", "for instance", Clause("the fees", (), ())),),
                ),
            ),
        ),
    )
    shown = argument_row(nested)
    assert shown == {
        "marks": [
            {"kind": "negation", "word": "not"},
            {"kind": "hedge", "word": "I think"},
        ],
        "relations": [
            {
                "kind": "reason",
                "word": "Because",
                "words": reason,
                "marks": [
                    {"kind": "negation", "word": "not"},
                    {"kind": "modal", "word": "Could"},
                ],
                "relations": [
                    {
                        "kind": "example",
                        "word": "For instance",
                        "words": "the fees",
                        "marks": [],
                        "relations": [],
                    }
                ],
            }
        ],
    }
    assert argument_row(Clause("only a mark", (Mark("modal", "may"),), ())) == {
        "marks": [{"kind": "modal", "word": "may"}],
        "relations": [],
    }


def test_a_record_that_no_longer_rechecks_does_not_stand():
    tampered = replace(record(PLAIN), text_slots={**record(PLAIN).text_slots, "n": 5})
    assert rechecks(record(PLAIN), GROUND) and not rechecks(tampered, GROUND)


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
        f"works cite as opposed: {up}2 of the 3 here hold label of p-captured, {up}2 hold label of "
        f"p-neutral and {up}1 holds both."
    )


def test_the_ground_keeps_what_the_checks_need_of_the_sessions_and_no_words_or_person_of_them():
    """The ground is plain data an analysis can keep: of the sessions ``ground_of`` keeps only where a row has a
    session and a literal reading (``bounded``); no session, event or entry, and no word of a turn. The readings
    (people's words, for the brief) are the snapshot's to give (``Snapshot.ground``): none here."""
    sessions = two_sided(False, "proposed")
    table = build_table(sessions, by_words(TWO_SIDED_FOUND))
    ground = ground_of(sessions, table, SEED, CATEGORIES)
    assert not hasattr(ground, "sessions") and not hasattr(ground, "said")
    assert ground.topics == {("p1", E), ("p2", E), ("p3", E)}
    assert ground.literal == {("p3", E, "position")}
    assert ground.readings == ()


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
    # a term the grammar does not hold names nothing: the fallback, every finding
    assert ids(triggered(question, FOUND, grammar())) == ids(FOUND)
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


def test_a_question_no_form_reads_or_naming_nothing_known_selects_every_finding():
    """Replaces "triggers nothing": the forms gate nothing now; only no findings gives nothing."""
    assert ids(triggered("what is the weather like", FOUND, grammar())) == ids(FOUND)
    assert ids(
        triggered("where does the group split on pizza", FOUND, grammar())
    ) == ids(FOUND)
    assert triggered("what is the weather like", [], grammar()) == []


def test_every_kind_has_a_question_form():
    assert set(QUESTION_FORMS) == {kind.__name__ for kind in KINDS}


@pytest.mark.parametrize(
    "question",
    [
        "how does the group understand decentralization",
        "How does the group understand decentralization?",
        "what does the group think about decentralization",
    ],
)
def test_a_question_on_a_topic_no_form_reads_triggers_every_finding_of_that_topic(
    question: str,
):
    found = triggered(question, FOUND, grammar())
    assert ids(found) == [f.id for f in FOUND if f.topic == "decentralization"]
    assert len({f.kind for f in found}) > 1


def test_an_overview_of_two_topics_triggers_both_and_no_other():
    found = triggered(
        "how do ethereum and decentralization fit together", FOUND, grammar()
    )
    assert ids(found) == [
        f.id for f in FOUND if f.topic in ("ethereum", "decentralization")
    ]


def test_a_narrower_form_keeps_its_meaning_when_the_question_names_a_topic():
    found = triggered(
        "what does the group agree on about decentralization", FOUND, grammar()
    )
    assert ids(found) == [PLAIN]


def test_a_question_naming_no_topic_selects_every_finding():
    """Replaces "naming no topic triggers nothing and offers the forms"."""
    assert ids(
        triggered("how does the group understand pizza", FOUND, grammar())
    ) == ids(FOUND)
    assert ids(triggered("how does the group work", FOUND, grammar())) == ids(FOUND)


# -- the quotations lookup -------------------------------------------------------------------------------------------


def test_the_quotations_lookup_gives_each_quotation_with_its_work_and_passage():
    lookup = seed_quotations(SEED, CATEGORIES)
    quoted = Quotation("w-two", "chapter one", "an invented passage for dm-plain")
    assert lookup(["dm-plain", "b-local", "no-such-category"]) == (quoted,)
    assert quotations_for(record(PLAIN), GROUND) == (
        replace(quoted, on="label of dm-plain"),
    )
