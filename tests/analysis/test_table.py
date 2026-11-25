"""The table: one row per person (or work), one column per (topic, state, category), each cell derived from the
current entry of a key; the place-level tallies beside it (who filled a place, who was asked there and filled nothing,
the uncategorised fills); the group graph of every row's edges; and each position cell's depth and breadth.

Every session here is built by hand (``state``) from invented words, and the categorise callable maps a fill's words
to a category id (``by_words``), so no grammar and no engine is used."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace

import pytest

from construction_games.analysis.table import (
    Edge,
    RowKind,
    Session,
    Shape,
    Table,
    build_table,
    cell_entries,
    sessions_of,
)
from construction_games.growth.replay import Replayed
from construction_games.interview.log import Event
from construction_games.interview.schema import Status
from construction_games.interview.state import (
    Effect,
    Fill,
    Key,
    Read,
    ReadFn,
    Receipt,
    SessionState,
    fold,
    squash,
)

E = "ethereum"
D = "decentralization"

_turns = iter(range(1, 1_000_000))


def entry(
    state: str,
    text: str,
    *,
    about: str = E,
    status: Status = "proposed",
    turn: int | None = None,
    names: tuple[str, ...] | None = None,
    agent: bool = False,
    trial: bool = False,
    to: str | None = None,
    span: tuple[int, int] = (0, 1),
) -> Fill:
    """An entry under ``(state, about)`` (a meaning is about the session's topic: pass it as ``about``): a
    construction's with a receipt naming ``names`` (one invented name by default) and the sentence ``span``, or the
    agent's (no receipt, so no span)."""
    receipt = (
        None
        if agent
        else Receipt(
            constructions=names if names is not None else (f"cxn.{squash(text)}",),
            grammar="g-test",
            span=span,
            asked=None,
            trial=trial,
        )
    )
    return Fill(
        state=state,
        about=about,
        text=text,
        turn=turn if turn is not None else next(_turns),
        status=status,
        source="agent" if agent else "construction",
        receipt=receipt,
        to=to,
        model="m-test" if agent else None,
    )


def state(
    topic: str,
    *fills: Fill,
    asked: tuple[Key, ...] = (),
    unattached: tuple[Fill, ...] = (),
) -> SessionState:
    """A session's state graph by hand: each fill placed under its key, in the order given."""
    placed: dict[Key, list[Fill]] = {}
    for fill in fills:
        key = (fill.state, topic if fill.state == "meaning" else squash(fill.about))
        placed.setdefault(key, []).append(fill)
    return SessionState(
        topic=topic,
        fills=placed,
        unattached=list(unattached),
        asked_empty=set(asked),
    )


def built(row: str, graph: SessionState, kind: RowKind = "person") -> Session:
    """A session of a state built by hand: it has no events, so no turn text (``Session`` asks for them by name)."""
    return Session(row, graph, kind, events=())


def by_words(found: Mapping[str, str]) -> Callable[[Fill, str], str | None]:
    """A categorise callable: a fill's category is the one its words map to, else none."""

    def categorise(fill: Fill, topic: str) -> str | None:
        del topic
        return found.get(fill.text)

    return categorise


def table_of(sessions: Mapping[str, Session], found: Mapping[str, str]) -> Table:
    return build_table(sessions, by_words(found))


# -- cells ---------------------------------------------------------------------------------------------------------


def test_a_confirmed_entry_with_a_proposed_sibling_is_confirmed():
    """A reread confirmed key: the confirmed entry and a proposed reading of the same words (the same sentence, its
    span overlapping) in the same turn are rivals. ``status()`` reports the least settled (proposed); the one cell is
    the confirmed entry's, as ``current()`` gives it."""
    held = entry(
        "position", "it is a fair base", status="confirmed", turn=3, span=(0, 18)
    )
    sibling = entry("position", "a fair base", turn=3, span=(6, 18))
    graph = state(E, entry("meaning", "a shared computer"), held, sibling)
    assert graph.status("position", E) == "proposed"
    assert graph.current("position", E) == held

    table = table_of(
        {"s-1": built("p1", graph)},
        {"a shared computer": "m1", "it is a fair base": "p1", "a fair base": "p2"},
    )

    assert table.cells[("p1", (E, "position", "p1"))] == "confirmed"
    assert (E, "position", "p2") not in table.columns


def test_a_cell_names_its_forms_and_the_argument_rows_read_inside_them_apart():
    """Spec 2b (the operator's decision of 2026-11-25): a cell's ``constructions`` are the names its receipts give the
    forms, as before the argument grammar; the argument rows that applied inside a form's slot are the cell's
    ``argument_constructions``, sorted; a cell whose receipts name none has ()."""
    argued = replace(
        entry("position", "it is open"),
        receipt=Receipt(
            ("form.p",),
            "g-test",
            (0, 1),
            None,
            argument_constructions=("op.not.mid", "cx.because"),
        ),  # fmt: skip
    )
    plain = entry("meaning", "a shared computer", names=("form.m",))
    table = table_of(
        {"s-1": built("p1", state(E, plain, argued))},
        {"it is open": "p-open", "a shared computer": "m-shared"},
    )
    position, meaning = ("p1", (E, "position", "p-open")), ("p1", (E, "meaning", "m-shared"))  # fmt: skip
    assert table.constructions == {meaning: ("form.m",), position: ("form.p",)}
    assert table.argument_constructions == {meaning: (), position: ("cx.because", "op.not.mid")}  # fmt: skip


def test_two_reasons_in_one_answer_are_two_cells():
    """One multi-sentence answer gives two reasons under one position: they read different words (their sentences'
    spans do not overlap), so each is a cell and keeps its edge. Confirming one of them later leaves the other
    standing: one cell confirmed, one holds."""
    # the answer: "nobody owns it. The fees are high." (two sentences, one turn)
    owners = entry("reason", "nobody owns it", turn=7, span=(0, 15))
    fees = entry("reason", "the fees are high", turn=7, span=(16, 34))
    graph = state(E, entry("position", "it is fair"), owners, fees)
    found = {
        "it is fair": "p-fair",
        "nobody owns it": "r-owner",
        "the fees are high": "r-fees",
    }
    p, owner, fee = (
        (E, "position", "p-fair"),
        (E, "reason", "r-owner"),
        (E, "reason", "r-fees"),
    )
    table = table_of({"s-1": built("p1", graph)}, found)
    assert (table.cells[("p1", owner)], table.cells[("p1", fee)]) == ("holds", "holds")
    assert table.edges == (Edge("p1", p, fee), Edge("p1", p, owner))

    confirmed = replace(owners, status="confirmed", replied=8)
    later = state(E, entry("position", "it is fair"), confirmed, fees)
    table = table_of({"s-1": built("p1", later)}, found)
    assert table.cells[("p1", owner)] == "confirmed"
    assert table.cells[("p1", fee)] == "holds"
    assert len(table.edges) == 2


#: one sentence of a scripted turn: its span in the turn and the effects (tool, about, words) read from it
Sentence = tuple[tuple[int, int], list[tuple[str, str, str]]]


def reader(script: Mapping[str, str | list[Sentence]]) -> ReadFn:
    """A scripted ``ReadFn`` for the real fold: a turn's text gives a reply word ("yes" or "no"), or its sentences,
    each with its span and effects (receipts naming one invented construction per tool); any other text is unread."""

    def read(text: str, asked: tuple[str, str] | None) -> list[Read]:
        del asked
        spec = script.get(text)
        if spec is None:
            return [Read(text, (), None, True)]
        if isinstance(spec, str):
            return [Read(text, (), "yes" if spec == "yes" else "no", False)]
        return [
            Read(
                text[start:end],
                tuple(
                    Effect(
                        tool,
                        about,
                        words,
                        None,
                        Receipt((f"cxn.{tool}",), "g-test", (start, end), None),
                    )
                    for tool, about, words in effects
                ),
                None,
                not effects,
            )
            for (start, end), effects in spec
        ]

    return read


def one(text: str, *effects: tuple[str, str, str]) -> list[Sentence]:
    """A turn of one sentence, the whole text, with ``effects``."""
    return [((0, len(text)), list(effects))]


def said(sid: str, seq: int, text: str) -> Event:
    return Event("said", sid, "p1", E, seq, text=text)


#: the opening turns of the fold tests: the meaning, then a position about the fees
OPENING = {
    "a shared computer": one("a shared computer", ("mean", E, "a shared computer")),
    "it is fair": one("it is fair", ("hold", "fees", "it is fair")),
    "yes": "yes",
}


def folded(events: list[Event], script: Mapping[str, str | list[Sentence]]) -> Session:
    """p1's session: ``events`` folded with the scripted reader, the events kept beside the state (the table finds
    each entry's words in them)."""
    return Session("p1", fold(events, reader(script)), events=tuple(events))


def agent_fill(seq: int, text: str, words: str, about: str = "fees") -> Event:
    """The agent's reason about ``about``, the span of ``words`` in the turn ``text`` just said."""
    start = text.index(words)
    return Event("agent_fill", "s-1", "p1", E, seq, state="reason", about=about,
                 span=(start, start + len(words)), model="m-test")  # fmt: skip


def listed(seq: int, words: str, turn: int, about: str = "fees") -> Event:
    """A recap that lists one line: the reason ``words`` of ``turn``, put to the person at the member check."""
    return Event("recap", "s-1", "p1", E, seq, lines=(("reason", about, turn, words, None),))  # fmt: skip


def yes_recorded(seq: int, turn: int) -> Event:
    """The record the harness logs right after a yes to a recap of one line, at ``turn``: the line confirmed."""
    return Event("answered", "s-1", "p1", E, seq, turn=turn, reply="yes", answers=((0, "bare_yes", ()),))  # fmt: skip


def test_a_confirmed_agent_reading_and_a_live_forms_reread_of_its_sentence_are_one_cell():
    """The agent read "fees are too high" and the person confirmed it. After a batch, a live form reads the whole
    sentence as "the fees are too high for me": the two readings' words overlap in the turn, so they are rivals, one
    statement, and the confirmed one alone is a cell."""
    words = "honestly the fees are too high for me"
    events = [
        said("s-1", 1, "a shared computer"),
        said("s-1", 2, "it is fair"),
        said("s-1", 3, words),
        Event("agent_fill", "s-1", "p1", E, 4, state="reason", about="fees",
              span=(words.index("fees"), words.index(" for")), model="m-test"),
        listed(5, "fees are too high", 3),
        said("s-1", 6, "yes"),
        yes_recorded(7, 6),
    ]  # fmt: skip
    grown = {
        **OPENING,
        words: one(words, ("ground", "fees", "the fees are too high for me")),
    }
    session = folded(events, grown)
    assert [(f.source, f.status) for f in session.state.entries("reason", "fees")] == [
        ("construction", "proposed"),
        ("agent", "confirmed"),
    ]
    table = table_of(
        {"s-1": session},
        {
            "a shared computer": "m1",
            "it is fair": "p-fair",
            "fees are too high": "r-fees",
            "the fees are too high for me": "r-cost",
        },
    )
    assert table.cells[("p1", (E, "reason", "r-fees"))] == "confirmed"
    assert (E, "reason", "r-cost") not in table.columns
    assert table.shapes[("p1", (E, "position", "p-fair"))].breadth == 1


def test_a_confirmed_reply_entry_and_a_later_reading_inside_its_words_are_one_cell():
    """Under the first grammar a form read "nobody owns it really" and the person confirmed it. Under a later one the
    sentence reads as "nobody owns it": the fold re-creates the confirmed words as a reply entry (no receipt; its words
    are found in the turn they were read from), and the new reading's words overlap them. One statement, one cell: the
    confirmed one."""
    words = "nobody owns it really"
    events = [
        said("s-1", 1, "a shared computer"),
        said("s-1", 2, "it is fair"),
        said("s-1", 3, words),
        listed(4, words, 3),
        said("s-1", 5, "yes"),
        yes_recorded(6, 5),
    ]
    later = {**OPENING, words: one(words, ("ground", "fees", "nobody owns it"))}
    session = folded(events, later)
    assert [(f.source, f.status) for f in session.state.entries("reason", "fees")] == [
        ("construction", "proposed"),
        ("reply", "confirmed"),
    ]
    table = table_of(
        {"s-1": session},
        {
            "a shared computer": "m1",
            "it is fair": "p-fair",
            words: "r-really",
            "nobody owns it": "r-owner",
        },
    )
    assert table.cells[("p1", (E, "reason", "r-really"))] == "confirmed"
    assert (E, "reason", "r-owner") not in table.columns


def test_two_reasons_of_one_answer_are_two_cells_through_the_fold():
    """Two reasons read from one sentence whose words do not overlap, and two reasons from two sentences of one
    answer: each is a cell with its edge. When the first sentence's words are said again inside the second's reading
    ("It is cheap. It is cheap to fork."), nothing says which place a later yes would mean: one statement, the last
    reading (an undercount)."""
    sentence = "it is fair because nobody owns it and the fees are low"
    answer = "Nobody owns it. The fees are low."
    again = "It is cheap. It is cheap to fork."
    both = {
        again: [
            ((0, 12), [("ground", "fees", "it is cheap")]),
            ((13, len(again)), [("ground", "fees", "it is cheap to fork")]),
        ],
        **OPENING,
        sentence: one(
            sentence,
            ("hold", "fees", "it is fair"),
            ("ground", "fees", "nobody owns it"),
            ("ground", "fees", "the fees are low"),
        ),
        answer: [
            ((0, 15), [("ground", "fees", "nobody owns it")]),
            ((16, len(answer)), [("ground", "fees", "the fees are low")]),
        ],
    }
    in_one = folded(
        [said("s-1", 1, "a shared computer"), said("s-1", 2, sentence)], both
    )
    in_two = folded(
        [
            said("s-2", 1, "a shared computer"),
            said("s-2", 2, "it is fair"),
            said("s-2", 3, answer),
        ],
        both,
    )
    found = {
        "a shared computer": "m1",
        "it is fair": "p-fair",
        "nobody owns it": "r-owner",
        "the fees are low": "r-low",
    }
    for session in (in_one, in_two):
        table = table_of({"s": session}, found)
        p, owner, low = (
            (E, "position", "p-fair"),
            (E, "reason", "r-owner"),
            (E, "reason", "r-low"),
        )
        assert (table.cells[("p1", owner)], table.cells[("p1", low)]) == (
            "holds",
            "holds",
        )
        assert [e for e in table.edges if e.parent == p] == [
            Edge("p1", p, low),
            Edge("p1", p, owner),
        ]
    in_two_sentences = folded(
        [
            said("s-3", 1, "a shared computer"),
            said("s-3", 2, "it is fair"),
            said("s-3", 3, again),
        ],
        both,
    )
    table = table_of(
        {"s": in_two_sentences},
        {
            "a shared computer": "m1",
            "it is fair": "p-fair",
            "it is cheap": "r-cheap",
            "it is cheap to fork": "r-fork",
        },
    )
    assert table.cells[("p1", (E, "reason", "r-fork"))] == "holds"
    assert (E, "reason", "r-cheap") not in table.columns


CHEAP_FOUND = {
    "a shared computer": "m1",
    "it is fair": "p-fair",
    "It is cheap": "r-cheap",
    "it is cheap": "r-cheap",
    "nobody says it is cheap to run": "r-run",
    "nobody says the fees are low to run": "r-run",
}


def test_two_sentences_of_one_answer_are_two_cells_when_one_is_the_agents_or_a_reply():
    """One answer, two sentences: the agent read the first ("It is cheap"), confirmed, and a form the second. In
    another session a reply entry holds the first sentence's confirmed words, which the current grammar no longer
    reads. The second sentence does not say those words again, so they do not overlap the form's: two cells and two
    edges each. (An entry whose words the other sentence repeats is one statement with it: ``test_statements``.)"""
    plain = "It is cheap. Nobody says the fees are low to run."
    opening = [
        said("s-1", 1, "a shared computer"),
        said("s-1", 2, "it is fair"),
        said("s-1", 3, plain),
    ]
    read: dict[str, str | list[Sentence]] = {
        **OPENING,
        plain: [
            ((0, 12), []),
            ((13, len(plain)), [("ground", "fees", "nobody says the fees are low to run")]),
        ],
    }  # fmt: skip
    by_agent = folded(
        [
            *opening,
            agent_fill(4, plain, "It is cheap"),
            listed(5, "It is cheap", 3),
            said("s-1", 6, "yes"),
            yes_recorded(7, 6),
        ],
        read,
    )
    by_reply = folded(
        [
            *opening,
            listed(4, "it is cheap", 3),
            said("s-1", 5, "yes"),
            yes_recorded(6, 5),
        ],
        read,
    )
    assert [f.source for f in by_reply.state.entries("reason", "fees")] == [
        "construction",
        "reply",
    ]
    for session in (by_agent, by_reply):
        table = table_of({"s-1": session}, CHEAP_FOUND)
        assert table.cells[("p1", (E, "reason", "r-cheap"))] == "confirmed"
        assert table.cells[("p1", (E, "reason", "r-run"))] == "holds"
        assert (
            len([e for e in table.edges if e.parent == (E, "position", "p-fair")]) == 2
        )


def test_a_reading_inside_another_of_its_sentence_is_one_cell():
    """One grammar reads one sentence as two reasons, the first's words inside the second's: their spans overlap, so
    they are one statement and the latest stands. This undercounts a person who meant two things, knowingly."""
    words = "nobody owns it and that is fine"
    session = folded(
        [
            said("s-1", 1, "a shared computer"),
            said("s-1", 2, "it is fair"),
            said("s-1", 3, words),
        ],
        {
            **OPENING,
            words: one(
                words, ("ground", "fees", "nobody owns it"), ("ground", "fees", words)
            ),
        },
    )
    table = table_of(
        {"s-1": session},
        {
            "a shared computer": "m1",
            "it is fair": "p-fair",
            "nobody owns it": "r-part",
            words: "r-whole",
        },
    )
    assert table.cells[("p1", (E, "reason", "r-whole"))] == "holds"
    assert (E, "reason", "r-part") not in table.columns


def test_a_rejected_agent_reading_never_removes_a_counted_cell():
    """ "It is cheap. Nobody can fork it.", each sentence read by a form, and an agent reading, "cheap. Nobody", whose
    words run from one reading into the other and which the person rejected at the recap. The rejected reading does
    not count, so it takes no part in deciding rivals: it joins nothing and displaces nothing, and both counted cells
    stand."""
    again = "It is cheap. Nobody can fork it."
    read = {
        **OPENING,
        "no": "no",
        again: [
            ((0, 12), [("ground", "fees", "it is cheap")]),
            ((13, len(again)), [("ground", "fees", "nobody can fork it")]),
        ],
    }
    opening = [
        said("s-1", 1, "a shared computer"),
        said("s-1", 2, "it is fair"),
        said("s-1", 3, again),
    ]
    rejected = [
        Event("recap", "s-1", "p1", E, 5, lines=(("reason", "fees", 3, "cheap. Nobody", None),)),
        said("s-1", 6, "no"),
        Event("answered", "s-1", "p1", E, 7, turn=6, reply="no", answers=((0, "rejection", ()),)),
    ]  # fmt: skip
    session = folded([*opening, agent_fill(4, again, "cheap. Nobody"), *rejected], read)
    assert len(session.state.entries("reason", "fees")) == 3
    table = table_of(
        {"s-1": session},
        {
            "a shared computer": "m1",
            "it is fair": "p-fair",
            "it is cheap": "r-cheap",
            "nobody can fork it": "r-fork",
            "cheap. Nobody": "r-agent",
        },
    )
    reasons = {c[2]: v for (_, c), v in table.cells.items() if c[1] == "reason"}
    assert reasons == {"r-cheap": "holds", "r-fork": "holds"}
    assert table.shapes[("p1", (E, "position", "p-fair"))].breadth == 2


def test_an_agent_entry_with_no_turn_text_is_one_statement_with_its_turns_readings():
    """With no events beside the state there is no turn text, and an agent entry cannot be placed in its turn: it is
    one statement with every reading of its place and turn, whatever their words (an undercount, never a double
    count). A reading of another turn stays apart."""
    same = entry("reason", "It is cheap.", turn=5, agent=True, status="confirmed")
    reading = entry("reason", "it is cheap", turn=5, span=(0, 12))
    other = entry(
        "reason", "it is cheap to fork", turn=5, agent=True, status="confirmed"
    )
    apart = entry("reason", "nobody owns it", turn=6, span=(0, 14))
    graph = state(E, entry("position", "it is fair"), reading, same, other, apart)
    table = table_of(
        {"s-1": built("p1", graph)},
        {
            "it is fair": "p-fair",
            "it is cheap": "r-read",
            "It is cheap.": "r-same",
            "it is cheap to fork": "r-fork",
            "nobody owns it": "r-owner",
        },
    )
    reasons = {c[2]: v for (_, c), v in table.cells.items() if c[1] == "reason"}
    assert reasons == {"r-fork": "confirmed", "r-owner": "holds"}


def test_two_sessions_of_one_row_on_one_topic_give_one_cell():
    """The more settled of two cells of one row and column stands: confirmed over holds."""
    first = state(E, entry("position", "it is fair"))
    second = state(E, entry("position", "it is fair, yes", status="confirmed"))
    table = table_of(
        {"s-1": built("p1", first), "s-2": built("p1", second)},
        {"it is fair": "p1", "it is fair, yes": "p1"},
    )
    assert table.rows == ["p1"]
    assert table.cells[("p1", (E, "position", "p1"))] == "confirmed"


def test_rejected_withdrawn_and_unattached_fills_are_not_cells():
    """None of these is categorised, makes a column, or counts the row among those who filled the place. Where the
    row's only reading was rejected (reopened: a bare no), corrected (withdrawn) or never placed (unattached), the row
    filled nothing: asked and empty where a question there got nothing (the condition), else ``no_view``."""
    rejected = entry("position", "it is too slow", status="reopened")
    withdrawn = entry("reason", "nobody owns it", status="withdrawn")
    reopened = entry("condition", "if fees fall", status="reopened")
    stray = entry("objection", "it is captured", about="the merge")
    one = state(
        E,
        entry("meaning", "a shared computer"),
        rejected,
        withdrawn,
        reopened,
        asked=(("condition", E),),
        unattached=(stray,),
    )
    other = state(
        E,
        entry("meaning", "a public ledger"),
        entry("position", "it is too slow, sadly"),
        entry("reason", "nobody owns it, really"),
        entry("condition", "if fees fall, then"),
        entry("objection", "it is captured, some say"),
    )
    found = {
        "a shared computer": "m1",
        "a public ledger": "m1",
        "it is too slow": "p-slow",
        "it is too slow, sadly": "p-slow",
        "nobody owns it": "r-owner",
        "nobody owns it, really": "r-owner",
        "if fees fall": "c-fees",
        "if fees fall, then": "c-fees",
        "it is captured": "o-captured",
        "it is captured, some say": "o-captured",
    }
    seen: list[str] = []
    categorise = by_words(found)

    def watched(fill: Fill, topic: str) -> str | None:
        seen.append(fill.text)
        return categorise(fill, topic)

    table = build_table({"s-1": built("p1", one), "s-2": built("p2", other)}, watched)

    assert sorted(seen) == sorted(
        [
            "a shared computer",
            "a public ledger",
            "it is too slow, sadly",
            "nobody owns it, really",
            "if fees fall, then",
            "it is captured, some say",
        ]
    )
    assert table.cells[("p1", (E, "meaning", "m1"))] == "holds"
    assert table.cells[("p1", (E, "position", "p-slow"))] == "no_view"
    assert table.cells[("p1", (E, "reason", "r-owner"))] == "no_view"
    assert table.cells[("p1", (E, "condition", "c-fees"))] == "asked_empty"
    assert table.cells[("p1", (E, "objection", "o-captured"))] == "no_view"
    assert table.cells[("p2", (E, "position", "p-slow"))] == "holds"
    for place in ("position", "reason", "condition", "objection"):
        assert table.spoke[(E, place)] == ("p2",)
    assert table.silent == {(E, "condition"): ("p1",)}


def test_a_rejected_reading_fills_nothing_and_is_a_silence_only_where_a_question_got_nothing():
    """A bare "no" leaves the reading reopened: it does not count, so the person filled nothing there. p1 was never
    asked there with nothing coming back: ``no_view``. p3 and p4 were (the fold's mark): asked and empty, a silence."""
    one = state(
        E,
        entry("position", "it is fair"),
        entry("reason", "nobody owns it", status="reopened"),
    )
    asked = state(
        E,
        entry("position", "it is fair, yes"),
        entry("reason", "nobody owns it, no", status="reopened"),
        asked=(("reason", E),),
    )
    other = state(
        E,
        entry("position", "it is fair, too"),
        entry("reason", "nobody owns it, really"),
    )
    silent = state(E, entry("position", "it is fair, sure"), asked=(("reason", E),))
    table = table_of(
        {
            "s-1": built("p1", one),
            "s-2": built("p2", other),
            "s-3": built("p3", asked),
            "s-4": built("p4", silent),
        },
        {
            "it is fair": "p-fair",
            "it is fair, too": "p-fair",
            "it is fair, yes": "p-fair",
            "it is fair, sure": "p-fair",
            "nobody owns it": "r-owner",
            "nobody owns it, really": "r-owner",
            "nobody owns it, no": "r-owner",
        },
    )
    column = (E, "reason", "r-owner")
    assert table.cells[("p1", column)] == "no_view"
    assert table.cells[("p3", column)] == "asked_empty"
    assert table.cells[("p4", column)] == "asked_empty"
    assert table.spoke[(E, "reason")] == ("p2",)
    assert table.silent == {(E, "reason"): ("p3", "p4")}


def test_an_agent_fill_is_a_cell_confirmed_or_not():
    """An agent-read fill counts from the moment it is read: a holds cell, and a confirmed one once the person
    confirmed it at the recap. The person filled the place, so they are never silent there, even when the key the
    agent filled was asked (the fold then also marks it asked and empty)."""
    waiting = entry("position", "fees are too high", agent=True)
    one = state(E, entry("meaning", "a computer"), waiting, asked=(("position", E),))
    other = state(
        E,
        entry("meaning", "a computer, yes"),
        entry("position", "fees are too high, really", agent=True, status="confirmed"),
    )
    seen: list[str] = []
    found = {
        "a computer": "m1",
        "a computer, yes": "m1",
        "fees are too high": "p-fees",
        "fees are too high, really": "p-fees",
    }

    def watched(fill: Fill, topic: str) -> str | None:
        seen.append(fill.text)
        return by_words(found)(fill, topic)

    table = build_table({"s-1": built("p1", one), "s-2": built("p2", other)}, watched)
    assert "fees are too high" in seen
    assert table.cells[("p1", (E, "position", "p-fees"))] == "holds"
    assert table.cells[("p2", (E, "position", "p-fees"))] == "confirmed"
    assert table.spoke_here((E, "position")) == ["p1", "p2"]
    assert table.silent == {}


def test_an_agent_reading_is_a_holds_cell_until_the_recap_confirms_it():
    """An agent-read fill carried in the next question and let stand (uptake) is confirmed by nothing: it counts, a
    holds cell. Confirmed at the recap, its cell is confirmed."""
    words = "honestly the fees are too high"
    opening = [
        said("s-1", 1, "a shared computer"),
        said("s-1", 2, "it is fair"),
        said("s-1", 3, words),
        agent_fill(4, words, "fees are too high"),
    ]
    carried = Event("asked", "s-1", "p1", E, 5, state="example", about="fees",
                    text="fees are too high", turn=3)  # fmt: skip
    uptake = Event("answered", "s-1", "p1", E, 7, turn=6, reply=None, answers=())
    let_stand = folded(
        [*opening, carried, said("s-1", 6, "it is just so"), uptake], OPENING
    )
    lines = (
        ("meaning", E, 1, "a shared computer", None),
        ("position", "fees", 2, "it is fair", None),
        ("reason", "fees", 3, "fees are too high", None),
    )
    recap = Event("recap", "s-1", "p1", E, 5, lines=lines)
    # what the yes answered, recorded when it was given (the fold applies the record)
    answers = (
        (0, "bare_yes", ("cxn.mean",)),
        (1, "bare_yes", ("cxn.hold",)),
        (2, "bare_yes", ()),
    )
    answered = Event(
        "answered", "s-1", "p1", E, 7, turn=6, reply="yes", answers=answers
    )
    confirmed = folded([*opening, recap, said("s-1", 6, "yes"), answered], OPENING)
    found = {
        "a shared computer": "m1",
        "it is fair": "p-fair",
        "fees are too high": "r-fees",
    }
    fees = (E, "reason", "r-fees")
    table = table_of({"s-1": let_stand}, found)
    assert table.cells[("p1", fees)] == "holds"
    table = table_of({"s-1": confirmed}, found)
    assert table.cells[("p1", fees)] == "confirmed"


def test_an_uncategorised_fill_makes_no_column_and_is_tallied():
    """A fill no category reads counts the row among those who filled its place, makes no column, and is tallied per
    place and row. In another category's column of that place the row has no cell: it spoke there, but not that."""
    one = state(
        E,
        entry("position", "it is fair"),
        entry("reason", "a reason nothing reads"),
        entry("reason", "another reason nothing reads", about="the fees"),
    )
    other = state(
        E, entry("position", "it is fair, too"), entry("reason", "it is open")
    )
    table = table_of(
        {"s-1": built("p1", one), "s-2": built("p2", other)},
        {"it is fair": "p-fair", "it is fair, too": "p-fair", "it is open": "r-open"},
    )

    assert [c for c in table.columns if c[1] == "reason"] == [(E, "reason", "r-open")]
    assert table.uncategorised == {(E, "reason"): {"p1": 2}}
    assert table.spoke[(E, "reason")] == ("p1", "p2")
    assert ("p1", (E, "reason", "r-open")) not in table.cells
    assert table.cell("p1", (E, "reason", "r-open")) is None


def test_a_cell_is_asked_empty_or_no_view_where_the_row_filled_nothing():
    """Where a row filled nothing at a place: asked and empty when a question about that state got nothing there, else
    ``no_view``; a row with no session on the topic has no view there."""
    asked = state(E, entry("position", "it is fair"), asked=(("reason", E),))
    other = state(
        E, entry("position", "it is fair, too"), entry("reason", "it is open")
    )
    elsewhere = state(D, entry("meaning", "nobody is in charge"))
    table = table_of(
        {
            "s-1": built("p1", asked),
            "s-2": built("p2", other),
            "s-3": built("p3", elsewhere),
        },
        {
            "it is fair": "p-fair",
            "it is fair, too": "p-fair",
            "it is open": "r-open",
            "nobody is in charge": "dm-none",
        },
    )
    assert table.cells[("p1", (E, "reason", "r-open"))] == "asked_empty"
    assert table.cells[("p3", (E, "reason", "r-open"))] == "no_view"
    assert table.cells[("p3", (E, "position", "p-fair"))] == "no_view"
    assert table.cells[("p1", (D, "meaning", "dm-none"))] == "no_view"
    assert table.cells[("p3", (D, "meaning", "dm-none"))] == "holds"


def test_an_objection_is_an_objects_cell_in_its_own_column():
    """An objection fill, proposed or confirmed, is ``objects`` in its own column; the graph has the edge from the
    position it sits under."""
    one = state(
        E,
        entry("position", "it is fair"),
        entry("objection", "fees are high", status="confirmed"),
    )
    other = state(
        E,
        entry("position", "it is fair, too"),
        entry("objection", "fees are high, they say"),
    )
    table = table_of(
        {"s-1": built("p1", one), "s-2": built("p2", other)},
        {
            "it is fair": "p-fair",
            "it is fair, too": "p-fair",
            "fees are high": "o-fees",
            "fees are high, they say": "o-fees",
        },
    )
    column = (E, "objection", "o-fees")
    assert table.cells[("p1", column)] == "objects"
    assert table.cells[("p2", column)] == "objects"
    assert table.holders(column) == ["p1", "p2"]
    assert Edge("p1", (E, "position", "p-fair"), column) in table.edges


def test_the_rows_kinds_and_the_people():
    table = table_of(
        {
            "s-2": built("p2", state(E, entry("meaning", "a computer"))),
            "s-1": built("w1", state(E, entry("meaning", "a ledger")), "work"),
            "s-3": built("p1", state(E, entry("meaning", "a computer, yes"))),
        },
        {"a computer": "m1", "a ledger": "m1", "a computer, yes": "m1"},
    )
    assert table.rows == ["p1", "p2", "w1"]
    assert table.kind == {"p1": "person", "p2": "person", "w1": "work"}
    assert table.people() == ["p1", "p2"]
    assert table.holders((E, "meaning", "m1")) == ["p1", "p2"]
    assert table.spoke_here((E, "meaning")) == ["p1", "p2"]
    assert table.spoke[(E, "meaning")] == ("p1", "p2", "w1")


def test_a_row_given_two_kinds_is_refused():
    with pytest.raises(ValueError, match="two kinds"):
        _ = table_of(
            {
                "s-1": built("r1", state(E, entry("meaning", "a computer"))),
                "s-2": built("r1", state(D, entry("meaning", "a ledger")), "work"),
            },
            {},
        )


# -- the group graph -------------------------------------------------------------------------------------------------


def test_no_edge_is_dropped_in_the_group_graph():
    """Every row's edges between its cells are kept: an edge one row alone has, the same edge of two rows, the same
    edge twice in one row (two positions of one category, each with its reason), and a second reason under one
    position, from a later turn or from the same answer, which keeps the first reason's cell and edge. An edge to an
    uncategorised fill has no node, so it is not an edge of the graph."""
    one = state(
        E,
        entry("meaning", "a shared computer"),
        entry("position", "it is fair", about="the base layer"),
        entry("reason", "it is open", about="the base layer"),
        entry("position", "it is fair as well", about="the fees"),
        entry("reason", "it is open as well", about="the fees"),
    )
    other = state(
        E,
        entry("meaning", "a shared computer, I think"),
        entry("position", "it is fair, mostly"),
        entry("reason", "it is open, mostly"),
        entry("example", "an example nothing reads"),
        entry("condition", "if it stays cheap"),
    )
    found = {
        "a shared computer": "m1",
        "a shared computer, I think": "m1",
        "it is fair": "p1",
        "it is fair as well": "p1",
        "it is fair, mostly": "p1",
        "it is open": "r1",
        "it is open as well": "r1",
        "it is open, mostly": "r1",
        "if it stays cheap": "c1",
        "it is fair, I say": "p1",
        "a first reason": "r1",
        "a second reason": "r2",
    }
    third = state(
        E,
        entry("position", "it is fair, I say"),
        entry("reason", "a first reason", status="confirmed"),
        entry("reason", "a second reason"),
    )
    # one answer of two sentences, each a reason: other words, so two cells and two edges
    fourth = state(
        E,
        entry("position", "it is fair, you see"),
        entry("reason", "a first reason, said", turn=9, span=(0, 21)),
        entry("reason", "a second reason, said", turn=9, span=(22, 44)),
    )
    found |= {
        "it is fair, you see": "p1",
        "a first reason, said": "r1",
        "a second reason, said": "r2",
    }
    table = table_of(
        {
            "s-1": built("a", one),
            "s-2": built("b", other),
            "s-3": built("c", third),
            "s-4": built("d", fourth),
        },
        found,
    )

    m, p, r, c = (
        (E, "meaning", "m1"),
        (E, "position", "p1"),
        (E, "reason", "r1"),
        (E, "condition", "c1"),
    )
    r2 = (E, "reason", "r2")
    assert table.edges == (
        Edge("a", m, p),
        Edge("a", m, p),
        Edge("a", p, r),
        Edge("a", p, r),
        Edge("b", m, p),
        Edge("b", p, c),
        Edge("b", p, r),
        Edge("c", p, r),
        Edge("c", p, r2),
        Edge("d", p, r),
        Edge("d", p, r2),
    )
    assert table.cells[("c", r)] == "confirmed"
    assert table.cells[("c", r2)] == "holds"
    assert (table.cells[("d", r)], table.cells[("d", r2)]) == ("holds", "holds")


def test_a_position_cell_has_its_depth_and_breadth():
    """Depth is the longest filled chain under a position (itself, a reason, its example), categorised or not; breadth
    the number of its children's counted entries (reasons, objections, conditions, links: two reasons are two
    branches). A child a form on trial read is filled like any other; a rejected one is not."""
    graph = state(
        E,
        entry("position", "it is fair"),
        entry("reason", "a reason nothing reads"),
        entry("reason", "a later reason nothing reads"),
        entry("example", "an example nothing reads"),
        entry("condition", "if it stays cheap"),
        entry("link", "it ties to the next", trial=True, to=D),
        entry("objection", "some call it unfair", status="reopened"),
        entry("position", "it is fair, too", about="the fees"),
    )
    table = table_of(
        {"s-1": built("p1", graph)},
        {
            "it is fair": "p-fair",
            "it is fair, too": "p-other",
            "if it stays cheap": "c1",
        },
    )
    assert table.shapes[("p1", (E, "position", "p-fair"))] == Shape(
        3, 4, ("reason", "condition", "link")
    )
    assert table.shapes[("p1", (E, "position", "p-other"))] == Shape(1, 0, ())


def test_a_link_cell_keeps_the_topics_it_links_to():
    """Only a target that is one of the topics is kept: any other target is a person's words."""
    graph = state(
        E,
        entry("position", "it is fair"),
        entry("link", "it ties to that", to="Decentralization"),
        entry("link", "it ties to my words", about="the fees", to="something said"),
        entry("position", "it is fair, too", about="the fees"),
    )
    table = table_of(
        {"s-1": built("p1", graph)},
        {
            "it is fair": "p-fair",
            "it is fair, too": "p-fair",
            "it ties to that": "l1",
            "it ties to my words": "l1",
        },
    )
    assert table.targets[("p1", (E, "link", "l1"))] == (D,)


def test_sessions_of_takes_each_row_from_its_events():
    """Each replayed session is its person's, its events kept beside the state (the table finds its words in them)."""
    graph = state(E, entry("meaning", "a computer"))
    said = Event("said", "s-1", "p-7", E, 1, text="a computer")
    found = sessions_of(
        {"s-1": Replayed((said,), graph, ()), "s-2": Replayed((), SessionState(), ())}
    )
    assert found == {"s-1": Session("p-7", graph, events=(said,))}


def test_the_cell_entries_are_what_the_table_categorises():
    """``cell_entries``: the entries the table categorises, by place: of each turn's readings under a key the one that
    stands (a confirmed entry over its proposed sibling), each turn's apart. A caller categorises them one category
    grammar at a time and hands ``build_table`` a lookup."""
    held = entry("position", "it is fair", status="confirmed", turn=-2)
    sibling = entry("position", "it is fair, read again", turn=-2)
    later = entry("position", "it is cheap", turn=-1)
    graph = state(
        E,
        entry("meaning", "a computer"),
        held,
        sibling,
        later,
        entry("reason", "it is open", trial=True),
        entry("objection", "it is closed", status="reopened"),
        asked=(("condition", E),),
    )
    sessions = {"s-1": built("p1", graph)}
    found = cell_entries(sessions)
    assert sorted(found) == [(E, "meaning"), (E, "position"), (E, "reason")]
    assert found[(E, "position")] == [held, later]
    lookup = {(E, fill): "c" for fills in found.values() for fill in fills}
    table = build_table(sessions, lambda fill, topic: lookup.get((topic, fill)))
    assert table.columns == [
        (E, "meaning", "c"),
        (E, "position", "c"),
        (E, "reason", "c"),
    ]


# -- a reading stands on its words (the amendment of 2026-11-20) -----------------------------------------------------


def test_a_reading_counts_whoever_read_it_and_without_any_confirmation():
    """An entry counts while it is live, proposed or confirmed: the agent's with no confirmation, a form on trial's and
    a seed form's alike. Each fills its place and is a cell."""
    graph = state(
        E,
        entry("meaning", "a shared computer"),
        entry("position", "fees are too high", agent=True),
        entry("reason", "nobody owns it", trial=True),
        entry("condition", "if fees fall", agent=True, status="confirmed"),
    )
    found = {
        "a shared computer": "m1",
        "fees are too high": "p-fees",
        "nobody owns it": "r-owner",
        "if fees fall": "c-fees",
    }
    table = table_of({"s-1": built("p1", graph)}, found)
    assert {column[2]: cell for (_, column), cell in table.cells.items()} == {
        "m1": "holds",
        "p-fees": "holds",
        "r-owner": "holds",
        "c-fees": "confirmed",
    }
    for place in ("meaning", "position", "reason", "condition"):
        assert table.spoke[(E, place)] == ("p1",)
    assert not hasattr(table, "pending")


def test_an_agent_reading_counts_until_it_is_rejected_at_the_recap():
    """The agent read a reason and nothing confirmed it: it is a cell. At the recap the person says no to that line:
    the reading is rejected and counts no more; the lines the reply did not name stand."""
    words = "honestly the fees are too high"
    opening = [
        said("s-1", 1, "a shared computer"),
        said("s-1", 2, "it is fair"),
        said("s-1", 3, words),
        agent_fill(4, words, "fees are too high"),
    ]
    found = {
        "a shared computer": "m1",
        "it is fair": "p-fair",
        "fees are too high": "r-fees",
    }
    fees = (E, "reason", "r-fees")
    table = table_of({"s-1": folded(opening, OPENING)}, found)
    assert table.cells[("p1", fees)] == "holds"
    assert table.spoke[(E, "reason")] == ("p1",)
    lines = (
        ("meaning", E, 1, "a shared computer", None),
        ("position", "fees", 2, "it is fair", None),
        ("reason", "fees", 3, "fees are too high", None),
    )
    recap = Event("recap", "s-1", "p1", E, 5, lines=lines)
    no = Event("answered", "s-1", "p1", E, 7, turn=6, reply="no", answers=((2, "rejection", ()),))  # fmt: skip
    rejected = folded([*opening, recap, said("s-1", 6, "no"), no], {**OPENING, "no": "no"})  # fmt: skip
    table = table_of({"s-1": rejected}, found)
    assert fees not in table.columns
    assert (E, "reason") not in table.spoke
    assert table.cells[("p1", (E, "position", "p-fair"))] == "holds"
