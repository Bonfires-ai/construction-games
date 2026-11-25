"""The group graph (``analysis.graph``): one node per column of the table, the edges between them, what was said with
no category, and counts, from a snapshot alone; and nothing in it names anyone. Made-up sentences only."""

from __future__ import annotations

import json
import re
from typing import Any
from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import replace

from construction_games.agent.harness import shown
from construction_games.analysis.categories import CategorySet
from construction_games.analysis.graph import OTHER, group_graph, node_id
from construction_games.analysis.table import Session
from construction_games.analysis.snapshot import THICK, Snapshot, make
from construction_games.interview.schema import STATES, TOPICS
from tests.analysis.test_findings import CATEGORIES, SEED, SIX
from tests.analysis.test_snapshot import COVERED, MADE, READ
from tests.analysis.test_table import by_words


def graphed(s: Snapshot) -> dict[str, Any]:
    return dict(group_graph(s))


def relabelled(categories: CategorySet) -> CategorySet:
    """The set with every label made of no part of its category's id (the fixture's labels embed the id)."""
    held = tuple(
        replace(c, label=f"Idea number {n}")
        for n, c in enumerate(categories.categories)
    )
    return replace(categories, categories=held)


def snapshot_of(
    sessions: Mapping[str, Session] = SIX.sessions, found: Mapping[str, str] = SIX.found
) -> Snapshot:
    made = make(
        sessions,
        by_words(found),
        SEED,
        CATEGORIES,
        made=MADE,
        grammar="v-1",
        covered=COVERED,
        passes=2,
        added=(0, 0),
        read=READ,
    )
    return replace(made, categories=relabelled(made.categories))


def test_a_node_per_column_with_its_label_holders_and_what_was_said():
    s = snapshot_of()
    found = graphed(s)
    assert set(found) == {
        "topics",
        "states",
        "nodes",
        "edges",
        "other",
        "spoke",
        "thick",
    }
    assert found["topics"] == list(TOPICS)
    assert found["states"] == list(STATES)
    assert found["thick"] == THICK
    nodes = found["nodes"]
    assert isinstance(nodes, list) and len(nodes) == len(s.table.columns) > 0
    labels = {c.id: c.label for c in s.categories.categories}
    by_id = {n["id"]: n for n in nodes}
    assert len(by_id) == len(nodes)
    for column in s.table.columns:
        topic, state, category = column
        node = by_id[node_id(column)]
        assert set(node) == {"id", "topic", "kind", "label", "holders", "said"}
        assert (node["topic"], node["kind"], node["label"]) == (topic, state, labels[category])  # fmt: skip
        assert node["holders"] == len(s.table.holders(column))
        assert node["said"] == [
            shown(r) for r in s.readings if (r.topic, r.state, r.category) == column
        ]
    assert any(n["said"] for n in nodes)
    keys = [(TOPICS.index(n["topic"]), STATES.index(n["kind"]), n["label"], n["id"]) for n in nodes]  # fmt: skip
    assert keys == sorted(keys)
    assert re.fullmatch(r"n-[0-9a-f]{12}", node_id(s.table.columns[0]))
    assert node_id(("a", "b", "c")) != node_id(("a", "bc", ""))
    assert found["spoke"] == {
        topic: len(
            {row for state in STATES for row in s.table.spoke_here((topic, state))}
        )  # fmt: skip
        for topic in TOPICS
    }
    assert found["spoke"]["ethereum"] == 6


def test_edges_count_the_people_who_hold_a_child_under_a_parent_once_each():
    s = snapshot_of()
    found = graphed(s)
    ids = {n["id"] for n in found["nodes"]}
    people: dict[tuple[str, str], set[str]] = defaultdict(set)
    everyone: dict[tuple[str, str], set[str]] = defaultdict(set)
    for e in s.table.edges:
        everyone[(node_id(e.parent), node_id(e.child))].add(e.row)
        if s.table.kind[e.row] == "person":
            people[(node_id(e.parent), node_id(e.child))].add(e.row)
    assert people and any(len(r) > 1 for r in people.values())
    expected = [
        {"parent": p, "child": c, "holders": len(r)}
        for (p, c), r in sorted(people.items())
    ]
    assert found["edges"] == expected
    assert all(e["parent"] in ids and e["child"] in ids for e in found["edges"])
    assert len({(e["parent"], e["child"]) for e in found["edges"]}) == len(expected)
    # an edge only a written work holds is no edge, and every number is of people
    held_by_a_work_alone = set(everyone) - set(people)
    assert held_by_a_work_alone
    assert not held_by_a_work_alone & {(e["parent"], e["child"]) for e in found["edges"]}  # fmt: skip
    holders = {n["id"]: n["holders"] for n in found["nodes"]}
    assert all(e["holders"] <= holders[e["child"]] for e in found["edges"])
    assert all(e["holders"] <= holders[e["parent"]] for e in found["edges"])


def test_a_row_with_the_same_edge_twice_counts_once():
    """The same people's sessions given twice (under other session ids): every table edge is then there twice for its
    row, and the graph's edges and holders are those of the single set."""
    twice = {**SIX.sessions, **{f"again-{sid}": x for sid, x in SIX.sessions.items()}}
    s = snapshot_of(twice)
    seen = Counter((e.row, e.parent, e.child) for e in s.table.edges)
    assert any(n > 1 for n in seen.values())
    assert graphed(s)["edges"] == graphed(snapshot_of())["edges"]
    assert [n["holders"] for n in graphed(s)["nodes"]] == [
        n["holders"] for n in graphed(snapshot_of())["nodes"]
    ]


def test_statements_with_no_category_are_one_other_entry_per_place():
    s = snapshot_of()
    found = graphed(s)
    other = found["other"]
    assert isinstance(other, list) and other
    places = [(TOPICS.index(o["topic"]), STATES.index(o["kind"])) for o in other]
    assert places == sorted(set(places))
    for o in other:
        assert set(o) == {"id", "topic", "kind", "count", "said"}
        place = (o["topic"], o["kind"])
        assert o["id"] == node_id((*place, OTHER))
        assert o["count"] == len(o["said"]) > 0
        assert o["said"] == [
            shown(r)
            for r in s.readings
            if (r.topic, r.state) == place and r.category is None
        ]
    assert {(o["topic"], o["kind"]) for o in other} == {
        place for place, tally in s.table.uncategorised.items() if sum(tally.values())
    }
    ids = {n["id"] for n in found["nodes"]} | {o["id"] for o in other}
    assert len(ids) == len(found["nodes"]) + len(other)
    assert all(type(o["count"]) is int for o in other)


def test_the_graph_is_the_same_whatever_order_the_table_was_built_in():
    forward = graphed(snapshot_of())
    backward = snapshot_of(dict(reversed(SIX.sessions.items())))

    def settled(graph: dict[str, Any]) -> str:
        """The graph with each ``said`` in a fixed order (it follows the snapshot's own readings, so the sessions')."""
        text = json.dumps(graph, sort_keys=True)
        data = json.loads(text)
        for entry in [*data["nodes"], *data["other"]]:
            entry["said"] = sorted(entry["said"], key=lambda r: json.dumps(r, sort_keys=True))  # fmt: skip
        return json.dumps(data)

    assert settled(graphed(backward)) == settled(forward)
    assert json.dumps(graphed(backward)["edges"]) == json.dumps(forward["edges"])
    assert json.dumps(graphed(snapshot_of())) == json.dumps(forward)


def test_nothing_in_the_graph_names_anyone():
    s = snapshot_of()
    text = json.dumps(graphed(s))
    assert s.table.rows and all(row not in text for row in s.table.rows)
    assert not re.search(r"\bP\d+\b", text) and "row-" not in text
    assert not any(session in text for session in [*s.sessions, *SIX.sessions])
    assert "|" not in text  # a codes key is <session>|<turn>|<state>|<hex>
    assert not any(r.person in text for r in s.readings)
    assert s.categories.categories and all(c.id not in text for c in s.categories.categories)  # fmt: skip


def test_a_category_id_that_is_in_a_label_never_leaves_the_graph_as_an_id():
    """The fixture's own labels embed the id; node ids and edge ends are hashes and no key holds one."""
    s = make(SIX.sessions, by_words(SIX.found), SEED, CATEGORIES, made=MADE, grammar="v-1")  # fmt: skip
    found = graphed(s)
    for node in found["nodes"]:
        assert re.fullmatch(r"n-[0-9a-f]{12}", node["id"])
    for edge in found["edges"]:
        assert re.fullmatch(r"n-[0-9a-f]{12}", edge["parent"])
        assert re.fullmatch(r"n-[0-9a-f]{12}", edge["child"])
    for other in found["other"]:
        assert re.fullmatch(r"n-[0-9a-f]{12}", other["id"])


def test_a_snapshot_with_no_category_gives_no_node_and_no_error():
    s = snapshot_of(found={})
    found = graphed(s)
    assert found["nodes"] == [] and found["edges"] == []
    other = found["other"]
    assert isinstance(other, list) and other
    assert all(o["count"] > 0 and o["said"] for o in other)
    assert found["spoke"]["ethereum"] > 0
    empty = make({}, by_words({}), SEED, CATEGORIES, made=MADE, grammar="v-1")
    nothing = graphed(empty)
    assert nothing["nodes"] == nothing["edges"] == nothing["other"] == []
    assert nothing["spoke"] == dict.fromkeys(TOPICS, 0)
