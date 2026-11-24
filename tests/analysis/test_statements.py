"""Which readings of a turn are one statement (``analysis.statements``), through the real fold with a scripted reader:
turns built to break the three guarantees the table gives.

* One confirmed statement never puts a person on both sides of a divide.
* An entry that does not count (one the person rejected or corrected) never removes, moves or merges a counted cell.
* Where the data cannot say which of two things happened, the table undercounts: one cell.

Every sentence here is invented."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace
from itertools import permutations
from typing import Literal

import pytest

from construction_games.analysis import statements as statements_module
from construction_games.analysis.findings import divides, grounded_or_bare
from construction_games.analysis.statements import spans, standing, statements
from construction_games.analysis.table import Edge, Session, Shape, Table, build_table
from construction_games.interview.log import Event
from construction_games.interview.state import Effect, Read, ReadFn, Receipt, fold
from tests.analysis.test_findings import CATEGORIES, SEED
from tests.analysis.test_table import E, by_words, entry, said, state

#: one effect of a scripted sentence: (tool, about, words), then True when its form is on trial
Scripted = tuple[str, str, str] | tuple[str, str, str, bool]
#: one sentence of a scripted turn: its span, its effects, then the reply word it holds
Sentence = (
    tuple[tuple[int, int], list[Scripted]]
    | tuple[tuple[int, int], list[Scripted], Literal["yes", "no"]]
)
Script = Mapping[str, list[Sentence]]

AB = "the base layer"
GOV = "governance"
MEANS = "a shared computer"
FAIR = "it is fair"


def whole(text: str, *effects: Scripted) -> list[Sentence]:
    """A turn of one sentence, the whole text, with ``effects``."""
    return [((0, len(text)), list(effects))]


#: the turns every session here may open with, and the two reply words
OPENING: dict[str, list[Sentence]] = {
    MEANS: whole(MEANS, ("mean", E, MEANS)),
    FAIR: whole(FAIR, ("hold", "fees", FAIR)),
    "yes": [((0, 3), [], "yes")],
    "no": [((0, 2), [], "no")],
}


def reader(script: Script) -> ReadFn:
    """A scripted ``ReadFn``: a turn's text gives its sentences, each with its span, its effects (one receipt per
    effect, on trial when the effect says so) and the reply word it holds; any other text is unread."""

    def read(text: str, asked: tuple[str, str] | None) -> list[Read]:
        del asked
        found = script.get(text)
        if found is None:
            return [Read(text, (), None, True)]
        reads: list[Read] = []
        for (start, end), effects, *reply in found:
            made = tuple(
                Effect(
                    effect[0],
                    effect[1],
                    effect[2],
                    None,
                    Receipt(
                        (f"cxn.{effect[0]}",),
                        "g-test",
                        (start, end),
                        None,
                        len(effect) == 4 and effect[3],
                    ),
                )
                for effect in effects
            )
            reads.append(
                Read(
                    text[start:end],
                    made,
                    reply[0] if reply else None,
                    not made and not reply,
                )
            )
        return reads

    return read


def session(events: list[Event], script: Script) -> Session:
    """p1's session: ``events`` folded with the scripted reader, the events kept beside the state."""
    return Session(
        "p1", fold(events, reader({**OPENING, **script})), events=tuple(events)
    )


def event(kind: Literal["asked"], seq: int, state_: str, about: str,
          text: str | None = None, turn: int | None = None) -> Event:  # fmt: skip
    return Event(kind, "s-1", "p1", E, seq, state=state_, about=about, text=text, turn=turn)  # fmt: skip


def listed(seq: int, state_: str, about: str, text: str, turn: int) -> Event:
    """A recap that lists one line: the words ``text`` of ``turn``, put to the person at the member check."""
    return Event("recap", "s-1", "p1", E, seq, lines=((state_, about, turn, text, None),))  # fmt: skip


def answered(seq: int, turn: int, grade: str) -> Event:
    """The record the harness logs right after the reply at ``turn`` to a recap of one line: its one answer, ``grade``
    (no construction names: the fold applies the grade alone)."""
    reply = "yes" if grade.endswith("_yes") else "no"
    return Event("answered", "s-1", "p1", E, seq, turn=turn, reply=reply, answers=((0, grade, ()),))  # fmt: skip


def agent(seq: int, state_: str, about: str, span: tuple[int, int]) -> Event:
    return Event("agent_fill", "s-1", "p1", E, seq, state=state_, about=about, span=span, model="m-test")  # fmt: skip


def confirmed_by_agent(seq: int, turn: str, words: str, about: str = AB) -> list[Event]:
    """The agent reads ``words`` of ``turn`` (said at 3) as a position, the recap lists it, and the person says yes (four
    events, the last the yes's record)."""
    start = turn.index(words)
    return [
        agent(seq, "position", about, (start, start + len(words))),
        listed(seq + 1, "position", about, words, 3),
        said("s-1", seq + 2, "yes"),
        answered(seq + 3, seq + 2, "bare_yes"),
    ]


def position_turn(turn: str) -> list[Event]:
    """The meaning, a question about the base layer, and ``turn`` said at 3."""
    return [
        said("s-1", 1, MEANS),
        event("asked", 2, "position", AB),
        said("s-1", 3, turn),
    ]


def reason_turn(turn: str) -> list[Event]:
    """The meaning, a position about the fees, and ``turn`` said at 3."""
    return [said("s-1", 1, MEANS), said("s-1", 2, FAIR), said("s-1", 3, turn)]


#: two people on each side of the seed's divide, beside p1
SIDES = {
    "it is neutral, plain": "p-neutral",
    "it is captured, plain": "p-captured",
}


def with_sides(p1: Session, found: Mapping[str, str]) -> Table:
    """The table of p1 and two others, one holding p-neutral and one p-captured (set against each other in the seed)."""
    others = {
        f"s-{n}": Session(f"p{n}", state(E, entry("position", text)), events=())
        for n, text in enumerate(SIDES, start=2)
    }
    return build_table(
        {"s-1": p1, **others}, by_words({MEANS: "m-tool", **SIDES, **found})
    )


def held(table: Table, state_: str, row: str = "p1") -> dict[str, str]:
    """The categories ``row`` holds at the place of ``state_``, with their cells."""
    return {
        column[2]: cell
        for (r, column), cell in table.cells.items()
        if r == row and column[1] == state_ and cell not in ("asked_empty", "no_view")
    }


def divide(table: Table) -> tuple[object, object, object]:
    """The seed's divide of p-captured against p-neutral: (holders of the one, of the other, of both)."""
    (found,) = [
        f for f in divides(table, SEED, CATEGORIES) if f.text_slots["source"] == "seed"
    ]
    return found.text_slots["n_a"], found.text_slots["n_b"], found.text_slots["both"]


# -- adversarial turns: one confirmed statement, one cell, nobody on both sides ----------------------------------------

NEUTRAL = "honestly it is neutral though miners capture it"
CAPTURE = "miners capture it"
REPEATED = f"they say {CAPTURE}; {NEUTRAL}"
TWICE = f"{NEUTRAL}, and {CAPTURE} often"
NESTED = "It is neutral. Honestly it is neutral though miners capture it."
ACROSS = "It is neutral. Miners capture it."


def repeated_words() -> tuple[Session, dict[str, str]]:
    """The confirmed words are the second clause; the form's reread, "miners capture it", also occurs in the first."""
    events = [*position_turn(REPEATED), *confirmed_by_agent(4, REPEATED, NEUTRAL)]
    script = {REPEATED: whole(REPEATED, ("hold", AB, CAPTURE))}
    return session(events, script), {NEUTRAL: "p-neutral", CAPTURE: "p-captured"}


def nested_words() -> tuple[Session, dict[str, str]]:
    """A confirmed reply entry, "it is neutral", whose words the current grammar reads only inside a longer reading
    of the next sentence: they occur in both sentences."""
    form = "it is neutral though miners capture it"
    events = [
        *position_turn(NESTED),
        listed(4, "position", AB, "it is neutral", 3),
        said("s-1", 5, "yes"),
        answered(6, 5, "bare_yes"),
    ]
    script: Script = {
        NESTED: [((0, 14), []), ((15, len(NESTED)), [("hold", AB, form)])]
    }
    return session(events, script), {"it is neutral": "p-neutral", form: "p-captured"}


def across_a_sentence_boundary() -> tuple[Session, dict[str, str]]:
    """A form reads each sentence; the agent's confirmed span runs from the first into the second."""
    words = "neutral. Miners capture"
    events = [*position_turn(ACROSS), *confirmed_by_agent(4, ACROSS, words)]
    script: Script = {
        ACROSS: [
            ((0, 14), [("hold", AB, "It is neutral")]),
            ((15, len(ACROSS)), [("hold", AB, "Miners capture it")]),
        ]
    }
    found = {
        words: "p-neutral",
        "It is neutral": "p-neutral",
        "Miners capture it": "p-captured",
    }
    return session(events, script), found


def reopened_beside_confirmed() -> tuple[Session, dict[str, str]]:
    """The reread's words occur inside the confirmed words and once more after them, and a meaning reading of the
    same words, read first, was answered with a bare "no" (reopened: it does not count)."""
    events = [
        *position_turn(TWICE),
        *confirmed_by_agent(4, TWICE, NEUTRAL),
        listed(8, "meaning", E, CAPTURE, 3),
        said("s-1", 9, "no"),
        answered(10, 9, "rejection"),
    ]
    script = {TWICE: whole(TWICE, ("mean", E, CAPTURE), ("hold", AB, CAPTURE))}
    return session(events, script), {NEUTRAL: "p-neutral", CAPTURE: "p-captured"}


SHORT, LONG = "it is neutral", "it is neutral though miners capture it"


def one_reading_of_two_sentences() -> tuple[Session, dict[str, str]]:
    """One form reads the same words in both sentences; the fold keeps one entry, with the first sentence's receipt.
    The person confirms those words, and a longer reading of the second sentence holds them."""
    turn = f"They say {SHORT}. Honestly {LONG}."
    second = (len(f"They say {SHORT}.") + 1, len(turn))
    events = [
        *position_turn(turn),
        listed(4, "position", AB, SHORT, 3),
        said("s-1", 5, "yes"),
        answered(6, 5, "bare_yes"),
    ]
    script: Script = {
        turn: [
            ((0, second[0] - 1), [("hold", AB, SHORT)]),
            (second, [("hold", AB, SHORT), ("hold", AB, LONG)]),
        ]
    }
    return session(events, script), {SHORT: "p-neutral", LONG: "p-captured"}


def agent_read_twice() -> tuple[Session, dict[str, str]]:
    """The agent reads the same words at both places they occur; the person confirms; a form's reading overlaps only
    the second place."""
    turn = f"{SHORT}, and {LONG}"
    at = turn.index(SHORT, 1)
    events = [
        *position_turn(turn),
        agent(4, "position", AB, (0, len(SHORT))),
        agent(5, "position", AB, (at, at + len(SHORT))),
        listed(6, "position", AB, SHORT, 3),
        said("s-1", 7, "yes"),
        answered(8, 7, "bare_yes"),
    ]
    script = {turn: whole(turn, ("hold", AB, LONG))}
    return session(events, script), {SHORT: "p-neutral", LONG: "p-captured"}


def reply_on_an_agent_entry_elsewhere() -> tuple[Session, dict[str, str]]:
    """The confirmation lands on the agent's entry at the second place the words occur; a form's reading overlaps
    only the first."""
    turn = f"{LONG}, they say {SHORT}"
    at = turn.index(SHORT, 1)
    events = [
        *position_turn(turn),
        agent(4, "position", AB, (at, at + len(SHORT))),
        listed(5, "position", AB, SHORT, 3),
        said("s-1", 6, "yes"),
        answered(7, 6, "bare_yes"),
    ]
    script = {turn: whole(turn, ("hold", AB, LONG))}
    return session(events, script), {SHORT: "p-neutral", LONG: "p-captured"}


def two_keys() -> tuple[Session, dict[str, str]]:
    """The reread comes under another key of the same place: the noun-phrase cut dropped the determiner."""
    form = "it is neutral though miners capture it"
    words = "honestly it is neutral"
    events = [*position_turn(NEUTRAL), *confirmed_by_agent(4, NEUTRAL, words)]
    script = {NEUTRAL: whole(NEUTRAL, ("hold", "base layer", form))}
    return session(events, script), {words: "p-neutral", form: "p-captured"}


@pytest.mark.parametrize(
    "case",
    [
        repeated_words,
        nested_words,
        across_a_sentence_boundary,
        one_reading_of_two_sentences,
        agent_read_twice,
        reply_on_an_agent_entry_elsewhere,
        reopened_beside_confirmed,
        two_keys,
    ],
)
def test_one_confirmed_statement_is_one_cell_and_nobody_is_on_both_sides(
    case: Callable[[], tuple[Session, dict[str, str]]],
):
    """Turns built to split one confirmed statement in two: repeated words, nested words, a confirmed span across a
    sentence boundary, one reading the fold made of two sentences, the agent reading the same words twice, a reply
    landing on an agent entry at another place, a reopened reading beside the confirmed one, and the same words under
    two keys. Each gives p1 one position cell, the confirmed one, and the divide has nobody on both sides."""
    p1, found = case()
    table = with_sides(p1, found)
    assert held(table, "position") == {"p-neutral": "confirmed"}
    assert divide(table) == (1, 2, 0)


def test_a_session_with_no_events_undercounts_and_never_double_counts():
    """A state built by hand has no turn text. The agent's confirmed reading cannot be placed, so it is one statement
    with every reading of its place and turn: one cell, nobody on both sides. And ``Session`` takes its events: leaving
    them out is an error, not a silent fallback."""
    p1, found = two_keys()
    with pytest.raises(TypeError):
        _ = Session("p1", p1.state)  # pyright: ignore[reportCallIssue]
    table = with_sides(Session("p1", p1.state, events=()), found)
    assert held(table, "position") == {"p-neutral": "confirmed"}
    assert divide(table) == (1, 2, 0)


# -- an entry that does not count changes nothing counted ------------------------------------------------------------

OWNS, FIXES = "nobody owns it", "if nobody owns it nobody fixes it"
#: the words of ``OWNS`` occur twice, once inside ``FIXES``
BOTH = f"{OWNS}, and {FIXES}"
REASONS = {
    FAIR: "p-fair",
    OWNS: "r-owner",
    FIXES: "r-fix",
    "fees are high": "r-high",
}
#: the opening position under two keys, so reasons about the fees and about the governance are placed
TWO_ABOUT = {FAIR: whole(FAIR, ("hold", "fees", FAIR), ("hold", GOV, FAIR))}
GOVERNANCE: list[Scripted] = [("ground", GOV, OWNS), ("ground", GOV, FIXES)]
CORRECTION = "no. fees are high"


def other_key(what: str) -> Session:
    """The governance key reads ``OWNS`` and ``FIXES`` from ``BOTH``. ``what`` adds a reading of ``OWNS`` under the
    fees key, read first, that does not count: answered with a bare "no", or corrected."""
    effects: list[Scripted] = list(GOVERNANCE)
    events = reason_turn(BOTH)
    script: dict[str, list[Sentence]] = dict(TWO_ABOUT)
    if what != "alone":
        effects.insert(0, ("ground", "fees", OWNS))
        events.append(listed(4, "reason", "fees", OWNS, 3))
        events.append(said("s-1", 5, "no" if what == "reopened" else CORRECTION))
        events.append(
            answered(6, 5, "rejection" if what == "reopened" else "correction")
        )
        script[CORRECTION] = [
            ((0, 3), [], "no"),
            ((4, len(CORRECTION)), [("ground", "fees", "fees are high")]),
        ]
    script[BOTH] = whole(BOTH, *effects)
    return session(events, script)


@pytest.mark.parametrize("what", ["reopened", "withdrawn"])
def test_an_entry_of_another_key_that_does_not_count_changes_no_counted_cell(what: str):
    """A reading under another key that is reopened or withdrawn takes no part in where a counted reading's
    words are: the governance key's cells and edges are what they are without it."""
    alone = build_table({"s": other_key("alone")}, by_words(REASONS))
    table = build_table({"s": other_key(what)}, by_words(REASONS))
    high = (E, "reason", "r-high")  # the correction's own reading, a later turn
    assert {at: c for at, c in table.cells.items() if at[1] != high} == alone.cells
    assert [e for e in table.edges if e.child != high] == list(alone.edges)
    assert table.uncategorised == alone.uncategorised


@pytest.mark.parametrize("what", ["absent", "provisional", "reopened", "counted"])
def test_a_reading_of_another_place_never_moves_a_reread_out_of_the_confirmed_words(what: str):  # fmt: skip
    """The reread's words sit inside the confirmed words and once more after them. A meaning reading of the same
    words, read first, whatever its standing, leaves p1 with the confirmed cell alone."""
    events = [*position_turn(TWICE), *confirmed_by_agent(4, TWICE, NEUTRAL)]
    effects: list[Scripted] = [("hold", AB, CAPTURE)]
    if what != "absent":
        effects.insert(0, ("mean", E, CAPTURE, what == "provisional"))
    if what == "reopened":
        events += [listed(8, "meaning", E, CAPTURE, 3), said("s-1", 9, "no"), answered(10, 9, "rejection")]  # fmt: skip
    p1 = session(events, {TWICE: whole(TWICE, *effects)})
    table = with_sides(p1, {NEUTRAL: "p-neutral", CAPTURE: "p-captured"})
    assert held(table, "position") == {"p-neutral": "confirmed"}
    assert divide(table) == (1, 2, 0)


# -- every arrival order gives one result ----------------------------------------------------------------------------


def test_where_words_are_and_which_are_one_statement_hold_for_every_arrival_order():
    """Every order in which one sentence's readings arrive (three keys, two of them reading the same words, one
    reading reopened) gives each entry the same spans and the same statements: the same keys together, the same
    number of cells."""
    effects: list[Scripted] = [("ground", "fees", OWNS), ("mean", E, OWNS), *GOVERNANCE]
    seen: set[tuple[object, ...]] = set()
    for order in permutations(effects):
        events = [
            *reason_turn(BOTH),
            listed(4, "meaning", E, OWNS, 3),
            said("s-1", 5, "no"),
            answered(6, 5, "rejection"),
        ]
        p1 = session(events, {**TWO_ABOUT, BOTH: whole(BOTH, *order)})
        where = spans(p1.state, p1.events)
        found = statements(p1.state, p1.events)
        table = build_table({"s": p1}, by_words(REASONS))
        seen.add(
            (
                frozenset((f.state, f.about, f.text, at) for f, at in where.items()),
                frozenset((s.keys, s.counts) for s in found if s.fill.turn == 3),
                len(held(table, "reason")),
                table.shapes[("p1", (E, "position", "p-fair"))],
            )
        )
    assert len(seen) == 1
    (_, together, cells, shape) = next(iter(seen))
    assert together == {
        ((("reason", "fees"), ("reason", GOV)), True),
        ((("meaning", E),), False),
    }
    assert (cells, shape) == (1, Shape(2, 1, ("reason",)))


def test_the_table_is_the_same_for_every_arrival_order_of_a_confirmed_turns_readings():
    """A confirmed agent reading, and one sentence read under three keys in every order: the table is the same."""
    effects: list[Scripted] = [
        ("mean", E, CAPTURE),
        ("hold", AB, CAPTURE),
        ("hold", "base layer", CAPTURE),
    ]
    tables: list[Table] = []
    for order in permutations(effects):
        events = [*position_turn(TWICE), *confirmed_by_agent(4, TWICE, NEUTRAL)]
        p1 = session(events, {TWICE: whole(TWICE, *order)})
        tables.append(with_sides(p1, {NEUTRAL: "p-neutral", CAPTURE: "p-captured"}))
    assert all(table == tables[0] for table in tables)
    assert held(tables[0], "position") == {"p-neutral": "confirmed"}


def test_a_statement_holds_every_entry_of_its_group():
    """Two readings of one state in one turn whose words overlap are one statement: it holds both entries, in order of
    arrival, and the one that stands is one of them. A reading of other words in the same turn is a statement of its
    own."""
    turn = "honestly nobody owns the base layer, and it is cheap"
    inner, whole_words, other = (
        "the base layer",
        "nobody owns the base layer",
        "it is cheap",
    )
    events = position_turn(turn)
    script = {turn: whole(turn, ("hold", AB, inner), ("hold", AB, whole_words), ("hold", AB, other))}  # fmt: skip
    p1 = session(events, script)
    by_text = {fill.text: fill for fill in p1.state.entries("position", AB)}
    found = [s for s in statements(p1.state, p1.events) if s.counts and s.fill.state == "position"]  # fmt: skip
    only, alone = found
    assert set(only.fills) == {by_text[whole_words], by_text[inner]} and only.fill in only.fills  # fmt: skip
    assert only.fills == (by_text[inner], by_text[whole_words])  # in order of arrival
    assert alone.fills == (by_text[other],) and alone.fill == by_text[other]


# -- one statement under two keys keeps both keys' edges -------------------------------------------------------------


def test_one_statement_under_two_keys_is_one_cell_and_keeps_each_keys_children():
    """One sentence read as a position about the fees and about the governance is one statement: one cell, one edge
    from the meaning. A reason about each, from later turns, are two statements: each keeps its edge to that cell, and
    the cell's breadth is two."""
    low = "the fees are low"
    events = [*reason_turn(OWNS), said("s-1", 4, low)]
    script = {
        **TWO_ABOUT,
        OWNS: whole(OWNS, ("ground", "fees", OWNS)),
        low: whole(low, ("ground", GOV, low)),
    }
    table = build_table(
        {"s": session(events, script)},
        by_words({MEANS: "m1", **REASONS, low: "r-low"}),
    )
    m, p = (E, "meaning", "m1"), (E, "position", "p-fair")
    assert table.edges == (
        Edge("p1", m, p),
        Edge("p1", p, (E, "reason", "r-low")),
        Edge("p1", p, (E, "reason", "r-owner")),
    )
    assert table.shapes[("p1", p)] == Shape(2, 2, ("reason",))
    assert table.uncategorised == {}


# -- the undercounts, as they are ------------------------------------------------------------------------------------

RUN = "It is cheap to run. Nobody says it is cheap."
FORK = "It is cheap. It is cheap to fork."
CHEAP = {
    FAIR: "p-fair",
    "it is cheap": "r-cheap",
    "it is cheap to run": "r-run",
    "it is cheap to fork": "r-fork",
    "is cheap": "r-agent",
}
FORK_READ: Script = {
    FORK: [
        ((0, 12), [("ground", "fees", "it is cheap")]),
        ((13, len(FORK)), [("ground", "fees", "it is cheap to fork")]),
    ]
}


def test_a_reply_entry_whose_words_occur_in_two_sentences_is_one_statement_with_both():
    """The confirmed words "it is cheap" occur in both sentences of the turn, and the reply does not say which was
    meant: one statement with the form's reading of the first sentence, the confirmed one."""
    events = [
        *reason_turn(RUN),
        listed(4, "reason", "fees", "it is cheap", 3),
        said("s-1", 5, "yes"),
        answered(6, 5, "bare_yes"),
    ]
    script: Script = {
        RUN: [
            ((0, 19), [("ground", "fees", "it is cheap to run")]),
            ((20, len(RUN)), []),
        ]  # fmt: skip
    }
    table = build_table({"s": session(events, script)}, by_words(CHEAP))
    assert held(table, "reason") == {"r-cheap": "confirmed"}
    assert table.shapes[("p1", (E, "position", "p-fair"))].breadth == 1


def test_an_agent_reading_made_twice_is_one_statement_with_both_places():
    """The agent read "is cheap" in the first sentence, then the same words in the second. The fold keeps one entry,
    and the person's yes does not say which place was meant: the entry is at both, so it is one statement with the
    reading of each sentence."""
    events = [
        *reason_turn(FORK),
        agent(4, "reason", "fees", (3, 11)),
        agent(5, "reason", "fees", (16, 24)),
        listed(6, "reason", "fees", "is cheap", 3),
        said("s-1", 7, "yes"),
        answered(8, 7, "bare_yes"),
    ]
    p1 = session(events, FORK_READ)
    (entry_,) = [f for f in p1.state.entries("reason", "fees") if f.source == "agent"]
    assert spans(p1.state, p1.events)[entry_] == ((3, 11), (16, 24))
    table = build_table({"s": p1}, by_words(CHEAP))
    assert held(table, "reason") == {"r-agent": "confirmed"}


def test_a_note_that_names_its_turn_is_found_in_that_turn():
    """An analysis notes the analyst's reading of a member check's correction after the check, naming the turn
    (``turn``), and a check can hold several corrections: the note's place is in the turn it names, as the fold and
    the batch read it, not in the last turn."""
    first, second = "It is fair enough now.", "The waiting is the problem."
    events = [
        *reason_turn(FORK),
        said("s-1", 4, first),
        said("s-1", 5, second),
        replace(agent(6, "reason", "fees", (6, 17)), turn=4),
        agent(7, "reason", "fees", (4, 11)),
    ]
    found = statements_module._agent_spans(E, events)  # pyright: ignore[reportPrivateUsage]
    assert found == {
        ("reason", "fees", 4, "fair enough"): ((6, 17),),
        ("reason", "fees", 5, "waiting"): ((4, 11),),
    }


def test_words_that_recur_in_a_turn_are_found_whatever_their_case_and_spacing():
    """The fold makes one entry of two readings whose words differ only in case and spacing. The table finds both
    places, though the entry keeps the first reading's words."""
    turn = "Nobody owns it. Really,  NOBODY  owns it now."
    script: Script = {
        turn: [
            ((0, 15), [("ground", "fees", "Nobody owns it")]),
            ((16, len(turn)), [("ground", "fees", "NOBODY  owns it")]),
        ]
    }
    p1 = session(reason_turn(turn), script)
    (entry_,) = p1.state.entries("reason", "fees")
    assert spans(p1.state, p1.events)[entry_] == ((0, 14), (25, 40))


def test_words_are_found_where_they_stand_as_whole_words():
    """An entry's words are found only as whole words: "fair" is not in "Unfair", nor "own" in "owns"; overlapping
    places are still found, case aside."""
    occurrences = statements_module._occurrences  # pyright: ignore[reportPrivateUsage]
    assert occurrences("fair", "Unfair rules. It is fair.") == ((20, 24),)
    assert occurrences("own", "Nobody owns it.") == ()
    assert occurrences("no NO", "No no no") == ((0, 5), (3, 8))


def test_an_uncounted_reading_is_offered_unless_a_counted_reading_overlaps_it():
    """Each uncounted reading is judged alone against the counted ones: the agent's reading of the second sentence,
    which the person rejected, overlaps none, so it stands for the proposer, though another rejected reading runs from
    the first sentence into it."""
    turn = "It is cheap. Nobody can fork it."
    lines = (
        ("reason", "fees", 3, "Nobody can fork it", None),
        ("reason", "fees", 3, "cheap. Nobody", None),
    )
    no = ((0, "rejection", ()), (1, "rejection", ()))
    events = [
        *reason_turn(turn),
        agent(4, "reason", "fees", (13, len(turn) - 1)),
        agent(5, "reason", "fees", (6, 19)),
        Event("recap", "s-1", "p1", E, 6, lines=lines),
        said("s-1", 7, "no"),
        Event("answered", "s-1", "p1", E, 8, turn=7, reply="no", answers=no),
    ]
    script: Script = {
        turn: [((0, 12), [("ground", "fees", "it is cheap")]), ((13, len(turn)), [])]
    }
    p1 = session(events, script)
    offered = standing(p1.state, p1.events)[("reason", "fees")]
    assert [fill.text for fill in offered] == ["it is cheap", "Nobody can fork it"]


# -- breadth: a child statement is one branch, however often its position was stated ---------------------------------

ENOUGH = "honestly, it is fair enough"
USERS = "It is fair. Users are treated well."
LOW = "the fees are low"
NEUTRAL_HELD = {
    MEANS: "m-tool",
    FAIR: "p-neutral",
    "it is fair enough": "p-neutral",
    "It is fair": "p-neutral",
    "Users are treated well": "p-neutral",
    OWNS: "r-open",
    LOW: "r-open",
}
RESTATED: Script = {
    OWNS: whole(OWNS, ("ground", "fees", OWNS)),
    LOW: whole(LOW, ("ground", "fees", LOW)),
    ENOUGH: whole(ENOUGH, ("hold", "fees", "it is fair enough")),
    USERS: [
        ((0, 11), [("hold", "fees", "It is fair")]),
        ((12, len(USERS)), [("hold", "fees", "Users are treated well")]),
    ],
}


def restated(*turns: str) -> Table:
    """p1 says the meaning, then ``turns``, read by ``RESTATED``; every position is p-neutral, every reason r-open."""
    events = [said("s-1", n, turn) for n, turn in enumerate((MEANS, *turns), start=1)]
    return build_table({"s": session(events, RESTATED)}, by_words(NEUTRAL_HELD))


@pytest.mark.parametrize(
    ("turns", "breadth"),
    [
        ((FAIR, OWNS, ENOUGH), 1),  # the position restated in a later turn
        ((USERS, OWNS), 1),  # two sentences of one answer, the same position
        ((FAIR, OWNS, ENOUGH, LOW), 2),  # restated, two reasons
    ],
)
def test_a_restated_position_counts_each_child_statement_once(
    turns: tuple[str, ...], breadth: int
):
    """One key, one category, the position stated twice: two position statements share the cell and the children.
    Breadth is the number of distinct child statements, not that number once per position statement."""
    table = restated(*turns)
    position = (E, "position", "p-neutral")
    assert table.shapes[("p1", position)] == Shape(2, breadth, ("reason",))
    assert len([e for e in table.edges if e.parent == position]) == breadth


def test_the_grounded_finding_carries_the_breadth_of_distinct_child_statements():
    table = restated(FAIR, OWNS, ENOUGH, LOW)
    (found,) = [
        f
        for f in grounded_or_bare(table, SEED, CATEGORIES)
        if f.id == "grounded_or_bare:ethereum:p-neutral"
    ]
    assert found.text_slots["breadth"] == 2
