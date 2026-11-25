"""The argument grammar file: what the table writes, the rows' conventions, the three tools, and (``needs_fcg``) that it
installs through the kernel's door with every example and reads the made-up controls as annotated."""

from __future__ import annotations

import json
from typing import Any

import pytest

from construction_games import argument
from construction_games.argument import table
from construction_games.interview.schema import TOOL_STATE, load_catalogue
from tests.argument import flat as flat_grammar
from tests.argument.conftest import (
    FIXTURES,
    alone,
    features,
    fixture,
    misread,
    walk,
)

#: the value ops a row's meaning may use beside the three tools
VALUE_OPS = {"clause-span", "const", "procedure", "seq"}


# -- without the engine -------------------------------------------------------------------------------------------


def test_the_file_is_what_the_table_writes():
    assert json.loads(argument.GRAMMAR_FILE.read_text(encoding="utf-8")) == {
        "schema": "kernel-grammar/v1",
        "name": "argument",
        "rows": table.rows(),
        "examples": table.examples(),
    }
    # byte for byte: ``python -m construction_games.argument.table`` rewrites it
    assert argument.GRAMMAR_FILE.read_text(encoding="utf-8") == table.text(
        table.document()
    )
    loaded = argument.load()
    assert (loaded.name, len(loaded.rows), len(loaded.examples)) == (
        "argument",
        len(table.rows()),
        len(table.examples()),
    )


def test_no_argument_row_calls_a_state_tool_and_every_filler_is_whole_span():
    rows = table.rows()
    assert len({row["id"] for row in rows}) == len(rows)
    for row in rows:
        called = {step[0] for step in row["meaning"]}
        assert not called & set(TOOL_STATE), row["id"]
        assert called <= argument.ARGUMENT_TOOLS | VALUE_OPS, row["id"]
        assert set(row) <= {"id", "unit", "fills", "form", "meaning", "score"}, row[
            "id"
        ]
        slots = [part["slot"] for part in row["form"] if isinstance(part, dict)]
        assert not set(slots) & {"x", "l", "r"}, row["id"]
        if row["unit"] == "filler":
            # a filler refers to its own whole span, and holds a connective's or an operator's slots
            assert ["clause-span", "?x", "?l", "?r"] in row["meaning"], row["id"]
            assert set(slots) <= {"h", "d"} or set(slots) <= {"a", "b"}, row["id"]
        else:
            assert row["id"] == argument.STATEMENT_ROOT and slots == ["s"]


def test_the_rows_name_the_kinds_and_scores_of_the_spec():
    rows = table.rows()
    steps = [step for row in rows for step in row["meaning"]]
    kinds = {
        step[2]
        for step in steps
        if step[0] == "const" and step[1] == "?k"  # the kind of a relation or a mark
    }
    assert kinds == set(argument.RELATIONS) | set(argument.MARKS)
    scores = {row["id"]: row["score"] for row in rows}
    assert scores["cx.objection.mid.comma-but"] == 0.75
    for row in rows:
        if row["unit"] == "root":
            assert row["score"] == 0.2
        elif row["id"].startswith("op."):
            assert row["score"] == 0.6
        elif row["id"] != "cx.objection.mid.comma-but":
            assert 0.65 <= row["score"] <= 0.7, row["id"]
    # one statement root, and none before a final mark (spec 2a, amended 2026-11-25)
    roots = [row for row in rows if row["unit"] == "root"]
    assert [row["id"] for row in roots] == [argument.STATEMENT_ROOT]
    assert roots[0]["form"] == [{"slot": "s", "fills": "clause"}]


def test_so_reads_the_clause_before_it_as_the_dependent():
    [row] = [r for r in table.rows() if r["id"] == "cx.reason.left.comma-so"]
    assert row["form"] == [
        {"slot": "d", "fills": "clause"},
        ", so",
        {"slot": "h", "fills": "clause"},
    ]
    assert ["relation", "?g", "?k", "?w", "?x", "?h", "?d"] in row["meaning"]


def test_the_catalogue_holds_the_three_tools_with_no_card():
    from construction_games.interview.schema import load_runtime_catalogue

    whole = load_runtime_catalogue()
    params = {tool.name: tool.args for tool in whole.tools}
    assert params["statement"] == ("text",)
    assert params["relation"] == ("kind", "word", "whole", "head", "text")
    assert params["mark"] == ("kind", "word", "clause", "scope", "rest")
    assert {t.name for t in whole.tools} == set(TOOL_STATE) | argument.ARGUMENT_TOOLS
    assert all(
        not t.side_effect for t in whole.tools if t.name in argument.ARGUMENT_TOOLS
    )
    assert whole.cards == ()
    # what a form may call is still the seven state-change tools
    assert {t.name for t in load_catalogue().tools} == set(TOOL_STATE)


def test_the_examples_are_the_controls_and_the_nesting_read_at_first_sight():
    controls = [c["text"] for c in fixture("controls.json")]
    first = [c["text"] for c in fixture("nesting.json") if c["first_sight"]]
    texts = [e["text"] for e in table.examples()]
    assert texts == list(dict.fromkeys([*controls, *first]))
    assert len(texts) >= 24


def test_the_flat_grammar_is_the_table_with_every_connective_at_one_score():
    # the fixture is what ``tests.argument.flat`` writes, byte for byte (``python -m tests.argument.flat`` rewrites it)
    assert flat_grammar.FLAT_FILE == FIXTURES / "flat-grammar.json"
    written = flat_grammar.FLAT_FILE.read_text(encoding="utf-8")
    assert written == table.text(flat_grammar.document())
    flat = json.loads(written)
    expected = [
        {**row, "score": 0.65} if row["id"].startswith("cx.") else row
        for row in table.rows()
    ]
    assert (flat["schema"], flat["name"], flat["rows"]) == (
        "kernel-grammar/v1",
        "argument",
        expected,
    )
    examples = table.examples()
    assert set(flat_grammar.LEFT_OUT) <= {e["text"] for e in examples}
    assert flat["examples"] == [
        e for e in examples if e["text"] not in flat_grammar.LEFT_OUT
    ]


# -- on the engine --------------------------------------------------------------------------------------------------


@pytest.mark.needs_fcg
def test_the_file_installs_with_every_example(engine: Any):
    _, done = alone(engine)
    assert done.examples == len(table.examples()) >= 24
    assert (done.name, done.sha256) == ("argument", argument.load().sha256)
    assert (done.added, done.replaced, done.removed) == (len(table.rows()), 0, 0)


@pytest.mark.needs_fcg
def test_the_controls_read_as_expected(engine: Any):
    runtime, _ = alone(engine)
    controls = fixture("controls.json")
    nesting = [c for c in fixture("nesting.json") if c["first_sight"]]
    missed = {}
    for control in (*controls, *nesting):
        found = walk(runtime, control["text"])
        assert found.root == argument.STATEMENT_ROOT
        misses = misread(control, features(found.steps))
        if misses:
            missed[control["text"]] = misses
    assert missed == {}
    assert len(controls) == 24 and len(nesting) == 3


@pytest.mark.needs_fcg
def test_a_curly_apostrophe_is_a_negation(engine: Any):
    runtime, _ = alone(engine)
    for text, word in (("it doesn’t scale", "n’t"), ("it doesn't scale", "n't")):
        found = walk(runtime, text)
        assert found.status == "answered"
        assert [(a["kind"], a["word"]) for _, a in found.of("mark")] == [
            ("negation", word)
        ]
        [(_, statement)] = found.of("statement")
        assert statement == {"text": text}
