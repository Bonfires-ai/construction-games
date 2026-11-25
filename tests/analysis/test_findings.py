"""The findings: each a deterministic query over the table, its counts "n of the m who spoke here", resting on cells
it names.

The fixture (``six``) is six people and one work on two topics, built by hand; every word, category, work and label in
it is invented. What each person holds, by place (E: ethereum, D: decentralization; ``-`` is a fill no category reads,
``(asked)`` a question that got nothing):

======  ==========  ==========  ========  =========  =========  ========  =====  ========  ======
row     E meaning   E position  E reason  E example  E cond.    E obj.    E link D meaning D pos.
======  ==========  ==========  ========  =========  =========  ========  =====  ========  ======
p1      m-tool*     p-neutral*  r-open    x-client   c-scale    o-fees    l-dec  dm-plain  dp-yes
p2      m-tool      p-neutral   ?         x-client   c-scale              -^*    dm-plain* dp-yes
p3      m-commons   p-neutral   -                    c-scale    o-fees           dm-plain  dp-yes
p4      m-commons   p-captured  b-cost    -          c-scale                     dm-plain  dp-no
p5      m-commons   p-captured  b-cost               c-scale                     dm-plain  dp-no
p6      m-commons   b-local     (asked)              c-local                     dm-plain  dp-no
w1      m-tool      p-captured  r-open                                           -
======  ==========  ==========  ========  =========  =========  ========  =====  ========  ======

``*`` confirmed, ``^`` read by the agent (no receipt), ``?`` read by the agent and rejected by p2 (reopened: no cell,
and p2 is not counted at that place); w1 is a work. Every child is under the position of its topic.
The seed declares p-neutral against p-captured (cited) and dp-yes against dp-no (inferred); b-local, b-cost and c-local
are batch categories. Works: w-one (m-tool, p-neutral, r-open, x-client, c-scale, l-dec), w-two (m-commons, p-captured,
o-fees, dm-plain, dp-yes), w-three (dp-no) and w-four (p-never, which nobody holds)."""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from dataclasses import dataclass, replace

import pytest

from construction_games.analysis.categories import (
    Category,
    CategorySet,
    grown,
    seed_categories,
)
from construction_games.analysis.findings import (
    Finding,
    all_findings,
    conditions,
    consensus,
    construction_names,
    recheck,
    divides,
    grounded_or_bare,
    links,
    lone_dissent,
    outside_literature,
    same_position_different_meaning,
    silences,
    unanticipated,
    uptake_per_work,
    viewpoints,
)
from construction_games.analysis import finding, findings
from construction_games.analysis.literature import UnknownCategory, literature
from construction_games.analysis.table import RowKind, Session, Table, build_table
from construction_games.interview.log import Event
from construction_games.interview.schema import Status
from construction_games.interview.state import Fill, fold, squash
from construction_games.seed.model import Category as SeedCategory
from construction_games.seed.model import Seed, Source
from tests.analysis.test_table import (
    D,
    E,
    built,
    by_words,
    entry,
    reader,
    said,
    state,
)
from tests.analysis.test_table import one as one_sentence

SINCE = "v-test"


def seed_category(
    id: str,
    topic: str,
    state: str,
    work: str,
    opposes: tuple[str, ...] = (),
    opposition: str | None = None,
    also: tuple[str, ...] = (),
) -> SeedCategory:
    """A seed category citing ``work``, then each work of ``also``."""
    quote = f"an invented passage for {id}"
    return SeedCategory(
        id=id,
        topic=topic,
        state=state,
        label=f"label of {id}",
        claim=f"the claim of {id}",
        sources=tuple(
            Source(
                work=cited,
                passage="chapter one",
                quote=said,
                quote_sha256=hashlib.sha256(squash(said).encode("utf-8")).hexdigest(),
            )
            for n, cited in enumerate((work, *also))
            for said in [quote if n == 0 else f"{quote}, {n}"]
        ),
        opposes=opposes,
        opposition="cited"
        if opposition == "cited"
        else "inferred"
        if opposes
        else None,
    )


SEED = Seed(
    categories=(
        seed_category("m-tool", E, "meaning", "w-one"),
        seed_category("m-commons", E, "meaning", "w-two"),
        seed_category("p-neutral", E, "position", "w-one", ("p-captured",), "cited"),
        seed_category("p-captured", E, "position", "w-two", ("p-neutral",), "cited"),
        seed_category("p-never", E, "position", "w-four"),
        seed_category("r-open", E, "reason", "w-one"),
        seed_category("x-client", E, "example", "w-one"),
        seed_category("o-fees", E, "objection", "w-two"),
        seed_category("c-scale", E, "condition", "w-one"),
        seed_category("l-dec", E, "link", "w-one"),
        seed_category("dm-plain", D, "meaning", "w-two"),
        seed_category("dp-yes", D, "position", "w-two", ("dp-no",)),
        seed_category("dp-no", D, "position", "w-three", ("dp-yes",)),
    ),
    forms=(),
    terms=(),
)


def batch(id: str, state: str, label: str, topic: str = E) -> Category:
    return Category(id, label, state, topic, (f"a phrasing of {id}",), "batch", SINCE)


BATCH = (
    batch("b-local", "position", "local first"),
    batch("b-cost", "reason", "it costs too much"),
    batch("c-local", "condition", "only if run locally"),
)
CATEGORIES: CategorySet = grown(seed_categories(SEED), BATCH)

#: one fill of the fixture: (state, category or None, status, read by the agent, link target)
Held = tuple[str, str | None, Status, bool, str | None]
#: one session of the fixture: (row, kind, topic, its fills, the states asked there that got nothing)
Spec = tuple[str, RowKind, str, list[Held], tuple[str, ...]]


def h(
    state: str,
    category: str | None,
    status: Status = "proposed",
    agent: bool = False,
    to: str | None = None,
) -> Held:
    return (state, category, status, agent, to)


ROWS: list[Spec] = [
    ("p1", "person", E, [h("meaning", "m-tool", "confirmed"), h("position", "p-neutral", "confirmed"),
                         h("reason", "r-open"), h("example", "x-client"), h("condition", "c-scale"),
                         h("objection", "o-fees"), h("link", "l-dec", to=D)], ()),
    ("p1", "person", D, [h("meaning", "dm-plain"), h("position", "dp-yes")], ()),
    ("p2", "person", E, [h("meaning", "m-tool"), h("position", "p-neutral"), h("reason", None, "reopened", agent=True),
                         h("example", "x-client"), h("condition", "c-scale"),
                         h("link", None, "confirmed", agent=True, to=D)], ()),
    ("p2", "person", D, [h("meaning", "dm-plain", "confirmed"), h("position", "dp-yes")], ()),
    ("p3", "person", E, [h("meaning", "m-commons"), h("position", "p-neutral"), h("reason", None),
                         h("condition", "c-scale"), h("objection", "o-fees")], ()),
    ("p3", "person", D, [h("meaning", "dm-plain"), h("position", "dp-yes")], ()),
    ("p4", "person", E, [h("meaning", "m-commons"), h("position", "p-captured"), h("reason", "b-cost"),
                         h("example", None), h("condition", "c-scale")], ()),
    ("p4", "person", D, [h("meaning", "dm-plain"), h("position", "dp-no")], ()),
    ("p5", "person", E, [h("meaning", "m-commons"), h("position", "p-captured"), h("reason", "b-cost"),
                         h("condition", "c-scale")], ()),
    ("p5", "person", D, [h("meaning", "dm-plain"), h("position", "dp-no")], ()),
    ("p6", "person", E, [h("meaning", "m-commons"), h("position", "b-local"), h("condition", "c-local")],
     ("reason",)),
    ("p6", "person", D, [h("meaning", "dm-plain"), h("position", "dp-no")], ()),
    ("w1", "work", E, [h("meaning", "m-tool"), h("position", "p-captured"), h("reason", "r-open")], ()),
    ("w1", "work", D, [h("meaning", None)], ()),
]  # fmt: skip


@dataclass(frozen=True)
class Fixture:
    sessions: dict[str, Session]
    found: dict[str, str]
    texts: tuple[str, ...]

    def table(self) -> Table:
        return build_table(self.sessions, by_words(self.found))


def six(
    about: str | None = None,
    words: str = "words",
    link_to: str | None = None,
    name: str = "cxn",
) -> Fixture:
    """The fixture: every fill's words are ``"<words> <n>"`` (each distinct), every child is about ``about`` (the
    topic by default), ``link_to`` replaces each link's target when given, and each receipt names one construction
    ``"<name>.<category>.<row>"``."""
    sessions: dict[str, Session] = {}
    found: dict[str, str] = {}
    texts: list[str] = []
    for n, (row, kind, topic, held, asked) in enumerate(ROWS):
        under = about if about is not None else topic
        fills: list[Fill] = []
        for k, (st, category, status, agent, to) in enumerate(held):
            text = f"{words} {n}.{k}"
            texts.append(text)
            if category is not None:
                found[text] = category
            fills.append(
                entry(
                    st,
                    text,
                    about=topic if st == "meaning" else under,
                    status=status,
                    names=(f"{name}.{category or 'none'}.{row}",),
                    agent=agent,
                    to=link_to if (to and link_to) else to,
                )
            )
        keys = tuple((st, squash(under)) for st in asked)
        sessions[f"s-{n}"] = built(row, state(topic, *fills, asked=keys), kind)
    return Fixture(sessions, found, tuple(texts))


SIX = six()
TABLE = SIX.table()


def ids(found: list[Finding]) -> list[str]:
    return [f.id for f in found]


def one(found: list[Finding], id: str) -> Finding:
    return next(f for f in found if f.id == id)


def slots(f: Finding, *names: str) -> tuple[str | int, ...]:
    return tuple(f.text_slots[name] for name in names)


# -- one test per kind -----------------------------------------------------------------------------------------------


def test_consensus():
    """The link place is no consensus: p2 filled it too (a confirmed agent reading no category reads)."""
    found = consensus(TABLE, SEED, CATEGORIES)
    assert ids(found) == [
        "consensus:decentralization:meaning:dm-plain",
        "consensus:ethereum:objection:o-fees",
    ]
    plain = one(found, "consensus:decentralization:meaning:dm-plain")
    assert slots(plain, "n", "m", "confirmed", "label") == (
        6,
        6,
        1,
        "label of dm-plain",
    )
    assert plain.contributions == 6 and len(plain.cells) == 6
    names = construction_names(TABLE)
    assert sorted(names[c] for c in plain.constructions) == [
        f"cxn.dm-plain.p{n}" for n in range(1, 7)
    ]
    objection = one(found, "consensus:ethereum:objection:o-fees")
    assert slots(objection, "n", "m") == (2, 2)
    assert (
        "confirmed" not in objection.text_slots
    )  # an objects cell has no confirmed kind


def test_no_finding_carries_a_pending_slot():
    """Two people hold p-neutral by a form's reading and a third by an agent reading nothing confirmed: the three are
    counted alike, and no finding holds a slot for people read but not yet confirmed."""
    sessions = {
        "s-1": built("p1", state(E, entry("position", "p1 holds"))),
        "s-2": built("p2", state(E, entry("position", "p2 holds"))),
        "s-3": built("p3", state(E, entry("position", "p3 holds", agent=True))),
    }
    held: dict[str, str] = dict.fromkeys(
        ("p1 holds", "p2 holds", "p3 holds"), "p-neutral"
    )
    table = build_table(sessions, by_words(held))
    (found,) = consensus(table, SEED, CATEGORIES)
    assert slots(found, "n", "m", "confirmed") == (3, 3, 0)
    everything = all_findings(TABLE, SEED, CATEGORIES)
    for made in (*all_findings(table, SEED, CATEGORIES), *everything):
        assert "pending" not in made.text_slots, made.id


def test_divides():
    found = divides(TABLE, SEED, CATEGORIES)
    assert ids(found) == [
        "divides:objection:ethereum:position:p-neutral:o-fees",
        "divides:seed:decentralization:position:dp-no:dp-yes",
        "divides:seed:ethereum:position:p-captured:p-neutral",
    ]
    raised = one(found, "divides:objection:ethereum:position:p-neutral:o-fees")
    assert slots(raised, "source", "category", "n", "objection", "k", "m") == (
        "objection",
        "p-neutral",
        3,
        "o-fees",
        2,
        6,
    )
    assert slots(raised, "reason_1", "reason_1_n", "depth", "breadth") == (
        "r-open",
        1,
        3,
        4,
    )
    objections = [
        (row, column) for row, column in raised.cells if column[1] == "objection"
    ]
    assert objections == [
        ("p1", (E, "objection", "o-fees")),
        ("p3", (E, "objection", "o-fees")),
    ]
    people = one(found, "divides:seed:ethereum:position:p-captured:p-neutral")
    assert slots(
        people, "source", "mark", "category_a", "n_a", "category_b", "n_b", "m"
    ) == (
        "seed",
        "cited",
        "p-captured",
        2,
        "p-neutral",
        3,
        6,
    )
    assert slots(
        people, "reason_a_1", "reason_a_1_n", "reason_b_1", "reason_b_1_n"
    ) == (
        "b-cost",
        2,
        "r-open",
        1,
    )
    assert slots(people, "depth_a", "breadth_a", "depth_b", "breadth_b") == (3, 2, 3, 4)
    # p3's reason has no category; p2's is the agent's, rejected by p2
    assert "reason_b_2" not in people.text_slots
    assert ("p1", (E, "reason", "r-open")) in people.cells
    d = one(found, "divides:seed:decentralization:position:dp-no:dp-yes")
    assert slots(d, "mark", "n_a", "n_b", "m", "both") == ("inferred", 3, 3, 6, 0)


def test_viewpoints():
    found = viewpoints(TABLE, SEED, CATEGORIES)
    assert ids(found) == ["viewpoints:p1,p2,p3", "viewpoints:p4,p5,p6"]
    first, second = found
    assert slots(first, "n", "m", "row_1", "row_2", "row_3") == (3, 6, "p1", "p2", "p3")
    assert [first.text_slots[f"held_{i}"] for i in range(1, 5)] == [
        "dm-plain",
        "dp-yes",
        "c-scale",
        "p-neutral",
    ]
    assert slots(first, "held", "distinct", "distinct_1", "distinct_2") == (
        4,
        2,
        "dp-yes",
        "p-neutral",
    )
    assert slots(
        second, "held", "held_1", "held_2", "held_3", "distinct", "distinct_1"
    ) == (
        3,
        "dm-plain",
        "dp-no",
        "m-commons",
        1,
        "dp-no",
    )
    assert first.contributions == 12


def test_same_position_different_meaning():
    found = same_position_different_meaning(TABLE, SEED, CATEGORIES)
    assert ids(found) == ["same_position_different_meaning:ethereum:p-neutral"]
    assert slots(
        found[0], "n", "m", "meaning_1", "meaning_1_n", "meaning_2", "meaning_2_n"
    ) == (
        3,
        6,
        "m-tool",
        2,
        "m-commons",
        1,
    )


def test_a_holder_under_two_meanings_is_no_difference_by_itself():
    """One person restated the meaning (m-tool, then m-commons) and holds p-neutral; another holds it under m-tool.
    They share m-tool, so no two holders mean different things: no finding. A third holding it under m-commons
    alone differs from the second."""

    def person(row: str, *meanings: str) -> Session:
        fills = [entry("meaning", f"{row} means {m}") for m in meanings]
        return built(row, state(E, *fills, entry("position", f"{row} holds")))

    def found(*rows: Session) -> list[str]:
        words = {f"{s.row} holds": "p-neutral" for s in rows}
        words |= {
            f"{s.row} means {m}": m for s in rows for m in ("m-tool", "m-commons")
        }
        table = build_table({s.row: s for s in rows}, by_words(words))
        return ids(same_position_different_meaning(table, SEED, CATEGORIES))

    both, tool = person("p1", "m-tool", "m-commons"), person("p2", "m-tool")
    assert found(both, tool) == []
    assert found(both, tool, person("p3", "m-commons")) == [
        "same_position_different_meaning:ethereum:p-neutral"
    ]


@pytest.mark.parametrize(
    ("said_words", "agent_words", "form_words"),
    [
        # the form's reading holds the agent's words
        ("it is neutral though miners capture it", "it is neutral", "it is neutral though miners capture it"),
        # each runs past the other at one end (a hedge word the agent kept and the form left out)
        (
            "honestly it is neutral though miners capture it",
            "honestly it is neutral",
            "it is neutral though miners capture it",
        ),
    ],
)  # fmt: skip
def test_one_confirmed_statement_never_puts_a_person_on_both_sides(
    said_words: str, agent_words: str, form_words: str
):
    """The agent read a position (p-neutral) and the person confirmed it. After a batch a live form reads that sentence
    with other bounds, words a category of the other side reads (p-captured, set against p-neutral in the seed). Their
    words overlap in the turn: one statement. The person is on the confirmed side alone, and the divide has nobody on
    both."""
    about = "the base layer"
    start = said_words.index(agent_words)
    events = [
        said("s-1", 1, "a shared computer"),
        Event("asked", "s-1", "p1", E, 2, state="position", about=about),
        said("s-1", 3, said_words),
        Event("agent_fill", "s-1", "p1", E, 4, state="position", about=about,
              span=(start, start + len(agent_words)), model="m-test"),
        Event("recap", "s-1", "p1", E, 5, lines=(("position", about, 3, agent_words, None),)),
        said("s-1", 6, "yes"),
        Event("answered", "s-1", "p1", E, 7, turn=6, reply="yes", answers=((0, "bare_yes", ()),)),
    ]  # fmt: skip
    grown = {
        "a shared computer": one_sentence(
            "a shared computer", ("mean", E, "a shared computer")
        ),
        said_words: one_sentence(said_words, ("hold", about, form_words)),
        "yes": "yes",
    }
    graph = fold(events, reader(grown))
    assert (
        len(graph.entries("position", about)) == 2
    )  # the confirmed reading and the form's reread
    sessions = {
        "s-1": Session("p1", graph, events=tuple(events)),
        "s-2": built("p2", state(E, entry("position", "it is neutral, plain"))),
        "s-3": built("p3", state(E, entry("position", "it is captured, plain"))),
    }
    found = {
        "a shared computer": "m-tool",
        agent_words: "p-neutral",
        form_words: "p-captured",
        "it is neutral, plain": "p-neutral",
        "it is captured, plain": "p-captured",
    }
    table = build_table(sessions, by_words(found))
    assert table.cell("p1", (E, "position", "p-captured")) is None
    (divide,) = [
        f for f in divides(table, SEED, CATEGORIES) if f.text_slots["source"] == "seed"
    ]
    assert slots(divide, "category_a", "n_a", "category_b", "n_b", "both") == (
        "p-captured",
        1,
        "p-neutral",
        2,
        0,
    )


def test_grounded_or_bare():
    found = grounded_or_bare(TABLE, SEED, CATEGORIES)
    assert [(f.id, slots(f, "n", "grounded", "bare")) for f in found] == [
        ("grounded_or_bare:decentralization:dp-no", (3, 0, 3)),
        ("grounded_or_bare:decentralization:dp-yes", (3, 0, 3)),
        ("grounded_or_bare:ethereum:b-local", (1, 0, 1)),
        ("grounded_or_bare:ethereum:p-captured", (2, 2, 0)),
        # p3's reason is uncategorised: still a reason; p2's was rejected: none
        ("grounded_or_bare:ethereum:p-neutral", (3, 2, 1)),
    ]
    assert slots(found[2], "depth", "breadth", "m") == (2, 1, 6)
    neutral = found[4]
    assert (
        "p1",
        (E, "reason", "r-open"),
    ) in neutral.cells  # the reason cells it rests on


def test_conditions():
    found = conditions(TABLE, SEED, CATEGORIES)
    assert ids(found) == ["conditions:ethereum:c-local", "conditions:ethereum:c-scale"]
    scale = found[1]
    assert slots(
        scale, "n", "m", "position_1", "position_1_n", "position_2", "position_2_n"
    ) == (
        5,
        6,
        "p-neutral",
        3,
        "p-captured",
        2,
    )


def test_links():
    found = links(TABLE, SEED, CATEGORIES)
    assert ids(found) == ["links:ethereum:l-dec"]
    assert slots(found[0], "n", "m", "to_1", "to_1_n") == (1, 2, D, 1)


def test_silences():
    """p6 was asked about the reason and gave nothing. p2, whose only reason was rejected, was not asked there: p2 is
    neither silent nor among the four counted."""
    found = silences(TABLE, SEED, CATEGORIES)
    assert ids(found) == ["silences:ethereum:reason"]
    assert slots(found[0], "silent", "spoke") == (1, 4)
    assert found[0].cells == () and found[0].contributions == 0
    assert TABLE.silent[(E, "reason")] == ("p6",)
    assert "p2" not in TABLE.spoke[(E, "reason")]


def test_unanticipated():
    found = unanticipated(TABLE, SEED, CATEGORIES)
    assert [(f.id, slots(f, "n", "m", "fills")) for f in found] == [
        ("unanticipated:ethereum:example", (1, 3, 1)),
        ("unanticipated:ethereum:link", (1, 2, 1)),
        ("unanticipated:ethereum:reason", (1, 4, 1)),
    ]


def test_lone_dissent():
    """c-scale is held by five of the six who spoke on the condition; the sixth holds c-local, which none of the five
    holds and nothing opposes to it. The example place (two of three hold x-client) is not a lone dissent: the third
    holds no category there."""
    found = lone_dissent(TABLE, SEED, CATEGORIES)
    assert ids(found) == ["lone_dissent:ethereum:condition:c-scale"]
    assert slots(found[0], "n", "m", "other_1", "opposed") == (5, 6, "c-local", 0)


def test_lone_dissent_is_never_an_omission():
    """All six hold b-x; five also hold b-y. The sixth lacks b-y but holds nothing the five do not: no dissent, only
    the consensus on b-x. A seventh who holds b-z alone, where six hold b-x, is one."""

    def person(row: str, *held: str) -> Session:
        return built(
            row,
            state(E, *(entry("position", f"{row} {c}", about=c) for c in held)),
        )

    def run(rows: list[Session]) -> tuple[list[str], list[str]]:
        found = {f"{s.row} {c}": c for s in rows for c in ("b-x", "b-y", "b-z")}
        table = build_table({s.row: s for s in rows}, by_words(found))
        cats = grown(
            seed_categories(SEED),
            [batch(c, "position", f"label {c}") for c in ("b-x", "b-y", "b-z")],
        )
        return ids(lone_dissent(table, SEED, cats)), ids(consensus(table, SEED, cats))

    five = [person(f"p{n}", "b-x", "b-y") for n in range(1, 6)]
    dissents, agreed = run([*five, person("p6", "b-x")])
    assert dissents == []
    assert agreed == ["consensus:ethereum:position:b-x"]
    dissents, _ = run([*five, person("p6", "b-x", "b-y"), person("p7", "b-z")])
    assert dissents == [
        "lone_dissent:ethereum:position:b-x",
        "lone_dissent:ethereum:position:b-y",
    ]


def test_uptake_per_work():
    found = uptake_per_work(TABLE, SEED, CATEGORIES)
    assert [
        (f.id, slots(f, "categories", "held", "n", "m"), f.contributions) for f in found
    ] == [
        ("uptake_per_work:w-four", (1, 0, 0, 6), 0),
        ("uptake_per_work:w-one", (6, 6, 5, 6), 14),
        ("uptake_per_work:w-three", (1, 1, 3, 6), 3),
        ("uptake_per_work:w-two", (5, 5, 6, 6), 17),
    ]
    names = construction_names(TABLE)
    assert "cxn.p-neutral.p1" in {names[c] for c in found[1].constructions}
    assert found[0].constructions == ()


def test_uptake_counts_the_people_who_spoke_where_the_work_sits():
    """Two more people who spoke only on the ethereum meaning: w-one and w-two sit there (m-tool, m-commons), so their
    m grows; w-three sits only on the decentralization position, so its m stays the six who filled it."""
    more = dict(SIX.sessions)
    found = dict(SIX.found)
    for row in ("p7", "p8"):
        more[f"s-{row}"] = built(row, state(E, entry("meaning", f"{row} means")))
        found[f"{row} means"] = "m-commons"
    table = build_table(more, by_words(found))
    by_id = {f.id: f for f in uptake_per_work(table, SEED, CATEGORIES)}
    assert slots(by_id["uptake_per_work:w-three"], "n", "m") == (3, 6)
    assert slots(by_id["uptake_per_work:w-one"], "n", "m") == (5, 8)
    assert slots(by_id["uptake_per_work:w-two"], "n", "m") == (8, 8)


#: ``SEED`` with ``r-open`` citing w-one, then w-three, then w-one again (two passages of one work)
TWO_WORKS = Seed(
    categories=tuple(
        seed_category("r-open", E, "reason", "w-one", also=("w-three", "w-one"))
        if c.id == "r-open"
        else c
        for c in SEED.categories
    ),
    forms=(),
    terms=(),
)


def test_literature_gives_every_work_of_a_category_and_each_works_quotations():
    lit = literature(TWO_WORKS, CATEGORIES)
    assert lit.works("r-open") == ("w-one", "w-three")
    assert lit.quotations("r-open", "w-one") == (
        "an invented passage for r-open",
        "an invented passage for r-open, 2",
    )
    assert lit.quotations("r-open", "w-three") == ("an invented passage for r-open, 1",)
    assert lit.quotations("r-open", "w-four") == ()
    assert lit.works("m-tool") == ("w-one",)
    batch_id = next(c.id for c in CATEGORIES.categories if c.source == "batch")
    assert (lit.works(batch_id), lit.quotations(batch_id, "w-one")) == ((), ())
    with pytest.raises(UnknownCategory):
        _ = lit.works("no-such-category")


def test_uptake_counts_a_category_for_each_work_it_cites():
    """``r-open`` cites w-one and w-three: its holders count for both works, so one fill counts toward two works and
    the works' counts no longer add up to the categories held."""
    before = {f.id: f for f in uptake_per_work(TABLE, SEED, CATEGORIES)}
    after = {f.id: f for f in uptake_per_work(TABLE, TWO_WORKS, CATEGORIES)}
    open_cells = {
        cell for cell in before["uptake_per_work:w-one"].cells if cell[1][2] == "r-open"
    }
    assert open_cells
    assert after["uptake_per_work:w-one"] == before["uptake_per_work:w-one"]
    three, was = after["uptake_per_work:w-three"], before["uptake_per_work:w-three"]
    assert slots(three, "categories", "held") == (2, 2)
    assert slots(was, "categories", "held") == (1, 1)
    assert set(three.cells) == set(was.cells) | open_cells


def test_outside_literature():
    found = outside_literature(TABLE, SEED, CATEGORIES)
    assert [(f.id, slots(f, "n", "m", "label")) for f in found] == [
        (
            "outside_literature:ethereum:condition:c-local",
            (1, 6, "only if run locally"),
        ),
        ("outside_literature:ethereum:position:b-local", (1, 6, "local first")),
        ("outside_literature:ethereum:reason:b-cost", (2, 4, "it costs too much")),
    ]
    assert slots(found[1], "depth", "breadth") == (2, 1)


# -- the rulings' tests ----------------------------------------------------------------------------------------------


def test_counts_are_of_people_who_filled_the_state():
    """m is the people who filled that state on that topic: six on the position, four on the reason (p6 was asked and
    gave nothing; p2 rejected the one reason read), three on the example, two on the link; never everyone."""
    by_id = {f.id: f for f in all_findings(TABLE, SEED, CATEGORIES)}
    assert by_id["outside_literature:ethereum:reason:b-cost"].text_slots["m"] == 4
    assert by_id["unanticipated:ethereum:example"].text_slots["m"] == 3
    assert by_id["links:ethereum:l-dec"].text_slots["m"] == 2
    assert by_id["grounded_or_bare:ethereum:p-neutral"].text_slots["m"] == 6
    for f in by_id.values():
        if "n" in f.text_slots:
            n, m = f.text_slots["n"], f.text_slots["m"]
            assert isinstance(n, int) and isinstance(m, int) and n <= m, f.id


def test_work_rows_are_not_counted_as_people():
    """w1 holds m-tool, p-captured and r-open, and filled the D meaning with words no category reads; none of it is
    counted."""
    assert TABLE.kind["w1"] == "work" and "w1" in TABLE.rows
    assert "w1" not in TABLE.people()
    assert TABLE.spoke_here((D, "meaning")) == ["p1", "p2", "p3", "p4", "p5", "p6"]
    found = {f.id: f for f in all_findings(TABLE, SEED, CATEGORIES)}
    assert "consensus:decentralization:meaning:dm-plain" in found
    assert (
        found["divides:seed:ethereum:position:p-captured:p-neutral"].text_slots["n_a"]
        == 2
    )
    assert found["uptake_per_work:w-one"].contributions == 14
    assert found["uptake_per_work:w-two"].contributions == 17
    assert "unanticipated:decentralization:meaning" not in found
    assert all("w1" not in f.id for f in found.values())
    assert all(row != "w1" for f in found.values() for row, _ in f.cells)


def test_sparse_table_reports_not_separable():
    """Three people who each filled two places: every pair shares fewer than five places."""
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
    result = viewpoints(table, SEED, CATEGORIES)
    assert [(f.id, f.kind) for f in result] == [
        ("viewpoints_not_separable", "viewpoints_not_separable")
    ]
    assert slots(result[0], "pairs", "sparse", "people") == (3, 3, 3)


def test_findings_are_deterministic():
    first = all_findings(TABLE, SEED, CATEGORIES)
    again = all_findings(SIX.table(), SEED, CATEGORIES)
    reversed_table = build_table(
        dict(reversed(SIX.sessions.items())), by_words(SIX.found)
    )
    assert reversed_table == TABLE
    assert first == again == all_findings(reversed_table, SEED, CATEGORIES)
    kinds = [f.kind for f in first]
    assert kinds == sorted(kinds, key=KINDS.index)
    for kind in KINDS:
        of_kind = [f.id for f in first if f.kind == kind]
        assert of_kind == sorted(of_kind)


KINDS = [
    "consensus",
    "divides",
    "viewpoints",
    "same_position_different_meaning",
    "grounded_or_bare",
    "conditions",
    "links",
    "silences",
    "unanticipated",
    "lone_dissent",
    "uptake_per_work",
    "outside_literature",
]


def _strings(f: Finding) -> Iterator[str]:
    yield f.id
    yield f.kind
    yield f.topic
    for key, value in f.text_slots.items():
        yield key
        yield str(value)
    yield from f.constructions
    for row, column in f.cells:
        yield row
        yield from column


def test_a_finding_holds_no_interview_text():
    """The fixture again, with distinctive words in every fill, every child's ``about`` and every link's target, and in
    every construction name (a batch form's name can embed a slug of a person's words): no field of any finding holds
    any of them. The table holds none of the words; its construction names stay with it, and the name map is the
    checker's."""
    private = six(
        about="zqx about phrase",
        words="zqx private words",
        link_to="zqx target phrase",
        name="qzv-slug-of-words",
    )
    table = private.table()
    assert "zqx" not in repr(table)
    found = all_findings(table, SEED, CATEGORIES)
    assert {f.kind for f in found} == set(KINDS)
    for f in found:
        for text in _strings(f):
            assert "zqx" not in text and "qzv" not in text, f.id
    names = construction_names(table)
    assert all(name.startswith("qzv-slug-of-words.") for name in names.values())
    assert {c for f in found for c in f.constructions} <= set(names)


def test_a_finding_names_the_argument_rows_of_its_cells_apart_from_their_forms():
    """Spec 2b: a finding's ``constructions`` are the ids of its cells' form names, as before the argument grammar; the
    ids of the argument rows read inside them are its ``argument_constructions`` (none where the table has none), and
    a recheck finds the finding again with both."""
    from construction_games.analysis.finding import construction_id, make

    at = sorted(TABLE.constructions)[0]
    table = replace(
        TABLE,
        argument_constructions={
            c: ("cx.reason.mid.because",) for c in TABLE.constructions
        },
    )
    made = make("k", "t", ("x",), {}, table, [at])
    assert made.constructions == make("k", "t", ("x",), {}, TABLE, [at]).constructions
    assert made.constructions == tuple(sorted({construction_id(n) for n in TABLE.constructions[at]}))  # fmt: skip
    assert made.argument_constructions == (construction_id("cx.reason.mid.because"),)
    assert make("k", "t", ("x",), {}, TABLE, [at]).argument_constructions == ()
    assert all(f.argument_constructions == () for f in all_findings(TABLE, SEED, CATEGORIES))  # fmt: skip
    argued = all_findings(table, SEED, CATEGORIES)
    assert all(
        f.argument_constructions == made.argument_constructions
        for f in argued
        if f.cells
    )
    assert all(recheck(f, table, SEED, CATEGORIES) for f in argued)


def test_a_finding_rechecks_against_its_table_and_a_tampered_one_does_not():
    """``recheck`` re-runs the finding's kind on the table: every finding as made passes; one with a count, a cell or a
    construction changed fails, and so does any finding against a table that differs where it rests."""
    found = all_findings(TABLE, SEED, CATEGORIES)
    assert all(recheck(f, TABLE, SEED, CATEGORIES) for f in found)
    first = one(found, "divides:seed:ethereum:position:p-captured:p-neutral")
    bumped = replace(first, text_slots={**first.text_slots, "n_a": 3})
    assert not recheck(bumped, TABLE, SEED, CATEGORIES)
    fewer = replace(first, cells=first.cells[1:], contributions=first.contributions - 1)
    assert not recheck(fewer, TABLE, SEED, CATEGORIES)
    renamed = replace(first, constructions=("cx-000000000000",))
    assert not recheck(renamed, TABLE, SEED, CATEGORIES)
    argued = replace(first, argument_constructions=("cx-000000000000",))
    assert not recheck(argued, TABLE, SEED, CATEGORIES)
    view = one(found, "viewpoints:p1,p2,p3")
    assert not recheck(
        replace(view, text_slots={**view.text_slots, "distinct": 1}),
        TABLE,
        SEED,
        CATEGORIES,
    )
    without_p6 = build_table(
        {k: s for k, s in SIX.sessions.items() if s.row != "p6"}, by_words(SIX.found)
    )
    assert not recheck(view, without_p6, SEED, CATEGORIES)


def test_recheck_is_type_strict_and_lets_a_kinds_own_error_through(
    monkeypatch: pytest.MonkeyPatch,
):
    """A slot of another type that compares equal is a different finding (2.0 is not 2, False is not 0). A kind that
    fails for a reason of its own raises; it is not read as "does not match"."""
    found = all_findings(TABLE, SEED, CATEGORIES)
    first = one(found, "divides:seed:ethereum:position:p-captured:p-neutral")
    assert not recheck(
        replace(first, text_slots={**first.text_slots, "n_a": 2.0}),
        TABLE,
        SEED,
        CATEGORIES,
    )
    lone = one(found, "lone_dissent:ethereum:condition:c-scale")
    assert lone.text_slots["opposed"] == 0
    assert not recheck(
        replace(lone, text_slots={**lone.text_slots, "opposed": False}),
        TABLE,
        SEED,
        CATEGORIES,
    )
    as_float = replace(first, contributions=float(first.contributions))
    assert not recheck(as_float, TABLE, SEED, CATEGORIES)

    def broken(table: Table, seed: Seed, categories: CategorySet) -> list[Finding]:
        del table, seed, categories
        raise RuntimeError("a bug of the kind's own")

    monkeypatch.setitem(findings._BY_KIND, "divides", broken)  # pyright: ignore[reportPrivateUsage]
    with pytest.raises(RuntimeError):
        _ = recheck(first, TABLE, SEED, CATEGORIES)


def test_two_names_with_one_id_are_refused(monkeypatch: pytest.MonkeyPatch):
    def constant(name: str) -> str:
        del name
        return "cx-000000000000"

    monkeypatch.setattr(finding, "construction_id", constant)
    with pytest.raises(ValueError, match="share one id"):
        _ = construction_names(TABLE)


def test_one_person_cannot_be_separated_into_viewpoints():
    table = build_table(
        {"s-1": built("p1", state(E, entry("meaning", "p1 means")))},
        by_words({"p1 means": "m-tool"}),
    )
    result = viewpoints(table, SEED, CATEGORIES)
    assert [f.kind for f in result] == ["viewpoints_not_separable"]
    assert slots(result[0], "pairs", "sparse", "people") == (0, 0, 1)


def test_viewpoint_ties_break_by_row_id():
    """sim(a, b) = sim(b, c) = 1/2 and sim(a, c) = 0 over six shared places. The two first merges tie; the pair with the
    lower row ids merges, and the third person no longer joins (1/4 is below the cut). Renaming a to z flips the tie."""
    places = ["meaning", "position", "reason", "objection", "example", "condition"]

    def table_for(a: str, b: str, c: str) -> Table:
        held = {
            a: ["s1", "s2", "s3", "a4", "a5", "a6"],
            b: ["s1", "s2", "s3", "s4", "s5", "s6"],
            c: ["c1", "c2", "c3", "s4", "s5", "s6"],
        }
        found = {
            f"{row} {p}": cats[n]
            for row, cats in held.items()
            for n, p in enumerate(places)
        }
        sessions = {
            f"s-{row}": built(row, state(E, *(entry(p, f"{row} {p}") for p in places)))
            for row in held
        }
        return build_table(sessions, by_words(found))

    # category <letter><n> is of the n-th place
    base = grown(
        seed_categories(SEED),
        [
            batch(f"{x}{n}", places[n - 1], f"label {x}{n}")
            for x in "acs"
            for n in range(1, 7)
        ],
    )
    first = viewpoints(table_for("p-a", "p-b", "p-c"), SEED, base)
    assert ids(first) == ["viewpoints:p-a,p-b"]
    flipped = viewpoints(table_for("p-z", "p-b", "p-c"), SEED, base)
    assert ids(flipped) == ["viewpoints:p-b,p-c"]


def test_a_batch_category_is_outside_the_literature():
    """Every batch category held by someone is outside the literature, and only those: p6's position, held under a
    seed category instead (p-never, which no one else holds), is not."""
    found = outside_literature(TABLE, SEED, CATEGORIES)
    assert {f.text_slots["category"] for f in found} == {"b-local", "b-cost", "c-local"}
    assert all(f.text_slots["source"] == "batch" for f in found)
    as_seed = {t: "p-never" if c == "b-local" else c for t, c in SIX.found.items()}
    table = build_table(SIX.sessions, by_words(as_seed))
    assert ids(outside_literature(table, SEED, CATEGORIES)) == [
        "outside_literature:ethereum:condition:c-local",
        "outside_literature:ethereum:reason:b-cost",
    ]
