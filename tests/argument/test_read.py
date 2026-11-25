"""A counted statement's argument (``argument.read``): the pairs a pick gives, the menu, what is kept and how it is
stored; and (``needs_fcg``) a statement read on the built seed grammar with the argument file installed, through the
statement root, with a scripted picker that records what it is asked. Every sentence is made up."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest

from construction_games import argument
from construction_games.argument import STATEMENT_ROOT, table
from construction_games.argument.outline import (
    Clause,
    Mark,
    Relation,
    bare,
    outline,
)
from construction_games.argument.read import (
    ARGUMENT,
    MENU,
    QUESTION,
    WHOLE,
    WHOLE_PATH,
    Kept,
    choices,
    load,
    menu,
    pairs,
    read_statement,
    save,
)
from construction_games.interview.kernel_shims import claim_engine
from construction_games.interview.reader import MAX_PLANNED, Reader
from construction_games.seed.build import Grammar, build_grammar
from construction_games.seed.model import SEED_FILE, load_seed

R = STATEMENT_ROOT
#: the argument file's hash every kept argument here is kept under
G = argument.load().sha256
#: two connectives that nest either way; the grammar reads "because" outermost first
NESTING = "It only works if people trust it because they run their own nodes."


class Scripted:
    """A picker that answers ``answer`` and records every call as ``(text, question, options)``."""

    def __init__(self, answer: int | None = 0) -> None:
        self.answer: int | None = answer
        self.calls: list[tuple[str, str, list[str]]] = []

    def pick(self, text: str, question: str, options: Sequence[str]) -> int | None:
        self.calls.append((text, question, list(options)))
        return self.answer


# -- without the engine -------------------------------------------------------------------------------------------


def test_pairs_credit_where_two_readings_part_ways():
    because_out = (("", R), ("s", "cx.because"), ("s/h", "clause"), ("s/d", "cx.but"))
    but_out = (("", R), ("s", "cx.but"), ("s/h", "cx.because"), ("s/d", "clause"))
    assert pairs(but_out, [because_out]) == (("cx.but", "cx.because"),)
    assert pairs(because_out, [but_out]) == (("cx.because", "cx.but"),)
    # deeper: the two part ways inside an operator that both apply
    hedged_because = (
        ("", R),
        ("s", "op.hedge"),
        ("s/b", "cx.because"),
        ("s/b/h", "clause"),
        ("s/b/d", "cx.if"),
        ("s/b/d/h", "clause"),
        ("s/b/d/d", "clause"),
    )
    hedged_if = (
        ("", R),
        ("s", "op.hedge"),
        ("s/b", "cx.if"),
        ("s/b/h", "cx.because"),
        ("s/b/h/h", "clause"),
        ("s/b/h/d", "clause"),
        ("s/b/d", "clause"),
    )
    assert pairs(hedged_if, [hedged_because]) == (("cx.if", "cx.because"),)
    # a clause the grammar's first reading left whole, read by a filler in the picked one
    left_whole = (("", R), ("s", "cx.because"), ("s/h", "clause"), ("s/d", "clause"))
    read_inside = (
        ("", R),
        ("s", "cx.because"),
        ("s/h", "clause"),
        ("s/d", "op.not"),
        ("s/d/b", "clause"),
    )
    assert pairs(read_inside, [left_whole]) == (("op.not", "clause"),)
    assert pairs(left_whole, [read_inside]) == (("clause", "op.not"),)


def test_keeping_the_statement_whole_makes_each_outermost_construction_lose():
    because_out = (("", R), ("s", "cx.because"), ("s/h", "clause"), ("s/d", "cx.but"))
    but_out = (("", R), ("s", "cx.but"), ("s/h", "cx.because"), ("s/d", "clause"))
    assert WHOLE_PATH == (("", R), ("s", "clause"))
    assert pairs(WHOLE_PATH, [but_out, because_out]) == (
        ("clause", "cx.but"),
        ("clause", "cx.because"),
    )


def test_one_construction_at_both_ends_gives_nothing():
    # the two readings of "I left because it was slow because nobody cared." through the statement root, as the
    # engine gives them: one connective used twice, nested two ways; they part ways at the outer "because"
    left = (
        ("", R),
        ("s", "cx.reason.mid.because"),
        ("s/h", "cx.reason.mid.because"),
        ("s/h/h", "clause"),
        ("s/h/d", "clause"),
        ("s/d", "op.negation.nobody.initial"),
        ("s/d/b", "clause"),
    )
    right = (
        ("", R),
        ("s", "cx.reason.mid.because"),
        ("s/h", "clause"),
        ("s/d", "cx.reason.mid.because"),
        ("s/d/h", "clause"),
        ("s/d/d", "op.negation.nobody.initial"),
        ("s/d/d/b", "clause"),
    )
    assert pairs(right, [left]) == ()
    assert pairs(left, [right]) == ()
    assert pairs(left, [left]) == ()
    # the control: against a reading that parts ways at another construction, the same pick credits
    nobody_out = (
        ("", R),
        ("s", "op.negation.nobody.mid"),
        ("s/a", "cx.reason.mid.because"),
        ("s/a/h", "clause"),
        ("s/a/d", "clause"),
        ("s/b", "clause"),
    )
    assert pairs(right, [left, nobody_out]) == (
        ("cx.reason.mid.because", "op.negation.nobody.mid"),
    )


def _reading(words: str, *marks: str) -> tuple[Any, tuple[tuple[str, str], ...]]:
    """A made-up reading of ``words``: one hedge per word in ``marks`` over the whole statement."""
    steps = [("statement", {"text": words})] + [
        (
            "mark",
            {
                "kind": "hedge",
                "word": word,
                "clause": words,
                "scope": words,
                "rest": "-",
            },
        )
        for word in marks
    ]
    return tuple(steps), (("", R), ("s", "clause" if not marks else f"op.{marks[0]}"))


def test_the_menu_ends_with_the_whole_statement_and_holds_at_most_six():
    words = "it works"
    readings = [
        _reading(words, "maybe"),
        _reading(words, "maybe"),  # an equal outline: merged, the earliest stands
        _reading(words, "perhaps"),
        _reading(words),  # the bare one
        *(_reading(words, f"w{i}") for i in range(6)),
    ]
    shown = menu(readings, words)
    assert len(shown) == MENU
    assert [index for _, index in shown] == [0, 2, 4, 5, 6, 3]
    assert shown[-1] == (bare(words), 3)
    assert [o.marks for o, _ in shown[:2]] == [
        (Mark("hedge", "maybe"),),
        (Mark("hedge", "perhaps"),),
    ]
    # no bare reading: the whole statement is still last, with no index
    assert menu(readings[:3], words) == [
        (outline(words, readings[0][0]), 0),
        (outline(words, readings[2][0]), 2),
        (bare(words), None),
    ]
    # the bare reading first: listed once, last
    assert menu([readings[3], readings[0]], words) == [
        (outline(words, readings[0][0]), 1),
        (bare(words), 0),
    ]


def _kept(grammar: str, how: str, *pairs_: tuple[str, str]) -> Kept:
    return Kept(grammar, bare("x"), how, 2, tuple(pairs_), True, WHOLE_PATH)  # pyright: ignore[reportArgumentType]


def test_choices_leave_out_what_no_longer_counts_and_other_hashes():
    kept = {
        "b": _kept(G, "picked", ("cx.but", "cx.because")),
        "a": _kept(G, "picked", ("clause", "cx.if"), ("clause", "cx.so")),
        "gone": _kept(G, "picked", ("cx.x", "cx.y")),
        "old": _kept("another-file", "picked", ("cx.p", "cx.q")),
        "only": _kept(G, "only"),
        "unpicked": _kept(G, "first"),
    }
    counting = {"a", "b", "old", "only", "unpicked"}
    assert choices(kept, counting, G) == [
        ("clause", "cx.if"),
        ("clause", "cx.so"),
        ("cx.but", "cx.because"),
    ]
    assert choices(kept, set(), G) == []


def test_a_torn_file_stands_for_nothing_kept(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    words = "I would not trust it if one company could change the rules."
    found = Clause(
        words,
        (Mark("modal", "would"), Mark("negation", "not")),
        (Relation("condition", "if", bare("one company could change the rules")),),
    )
    kept = {
        "k1": Kept(G, found, "picked", 3, (("cx.if", "op.could"),), False, WHOLE_PATH),
        "k2": Kept(G, bare("it works"), "first", 0, (), None, (), cut_short=True),
        "k3": Kept(G, bare("it is open"), "first", 2, (), None, (), failed=True),
    }
    save(tmp_path, kept)
    assert load(tmp_path) == kept
    path = tmp_path / ARGUMENT
    whole = path.read_text(encoding="utf-8")
    assert json.loads(whole)["k1"]["outline"]["words"] == words
    for torn in (whole[: len(whole) // 2], "[]", '{"k1": {"grammar": 1}}'):
        _ = path.write_text(torn, encoding="utf-8")
        caplog.clear()
        with caplog.at_level(
            logging.WARNING, logger="construction_games.argument.read"
        ):
            assert load(tmp_path) == {}
        [record] = caplog.records
        assert record.levelno == logging.WARNING
        assert "trust" not in record.getMessage() and "k1" not in record.getMessage()
    path.unlink()
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="construction_games.argument.read"):
        assert load(tmp_path) == {}
    assert [r.getMessage() for r in caplog.records] == [
        f"argument: {ARGUMENT} stands for nothing kept (FileNotFoundError)"
    ]


# -- on the engine: the built seed grammar, the argument file installed --------------------------------------------


@pytest.fixture(scope="module")
def grammar(engine: Any) -> Grammar:
    """The shipped seed's grammar with the argument file installed (``build_grammar``'s default), built once."""
    built = build_grammar(load_seed(SEED_FILE), engine)
    assert built.argument == G
    return built


@pytest.fixture
def reader(grammar: Grammar) -> Iterator[Reader]:
    """A reader of ``grammar``, its store loaded into the engine again (another module may have loaded another)."""
    with claim_engine(grammar.runtime):
        pass
    made = grammar.reader()
    yield made
    made.close()


@pytest.fixture
def picker() -> Scripted:
    return Scripted(0)


def _ids() -> list[str]:
    return [row["id"] for row in table.rows()]


@pytest.mark.needs_fcg
def test_one_reading_is_kept_without_a_question(reader: Reader, picker: Scripted):
    kept = read_statement(reader, "it is open", picker, G)
    assert kept == Kept(G, bare("it is open"), "only", 0, (), None, ())
    # many readings, one outline: the operators' orders are one option, so nothing is asked either
    readings, _ = reader.argument("it would not scale")
    assert len(readings) > 1
    kept = read_statement(reader, "it would not scale", picker, G)
    assert (kept.how, kept.offered, kept.pairs) == ("only", 0, ())
    assert kept.outline.marks == (Mark("modal", "would"), Mark("negation", "not"))
    assert picker.calls == []


@pytest.mark.needs_fcg
def test_two_readings_are_put_to_the_picker_once(reader: Reader):
    picker = Scripted(1)  # not the grammar's first
    kept = read_statement(reader, NESTING, picker, G)
    [(text, question, options)] = picker.calls
    assert (text, question, len(options), options[-1]) == (NESTING, QUESTION, 3, WHOLE)
    assert not any(cxn in option for option in options for cxn in _ids())
    assert kept.how == "picked" and kept.first is False and kept.offered == 3
    # it beats each option it was offered against: the other reading, and keeping the statement whole (the generated
    # filler keeps no standing, so the store skips that side)
    assert kept.pairs == (
        ("cx.condition.mid.if", "cx.reason.mid.because"),
        ("cx.condition.mid.if", "clause"),
    )
    assert kept.path[:2] == (("", R), ("s", "cx.condition.mid.if"))
    [condition] = kept.outline.relations
    assert (condition.word, condition.clause.words) == (
        "if",
        "people trust it because they run their own nodes",
    )
    [reason] = condition.clause.relations
    assert (reason.word, reason.clause) == ("because", bare("they run their own nodes"))
    # the grammar's first reading picked: it is the first, and still beats the other
    agreed = read_statement(reader, NESTING, Scripted(0), G)
    assert agreed.first is True
    assert agreed.pairs == (
        ("cx.reason.mid.because", "cx.condition.mid.if"),
        ("cx.reason.mid.because", "clause"),
    )
    # keep the statement whole: each other reading's outermost construction loses to the generated filler
    whole = read_statement(reader, NESTING, Scripted(2), G)
    assert (whole.outline, whole.path, whole.first) == (
        bare(NESTING),
        WHOLE_PATH,
        False,
    )
    assert whole.pairs == (
        ("clause", "cx.reason.mid.because"),
        ("clause", "cx.condition.mid.if"),
    )


@pytest.mark.needs_fcg
def test_a_statement_a_form_also_reads_goes_through_the_statement_root(
    reader: Reader, picker: Scripted
):
    words = "only if it is open"
    # the control: a form reads these words in the turn
    [read] = reader.read(words, asked=("condition", "ethereum"))
    assert [e.text for e in read.effects] == ["it is open"]
    kept = read_statement(reader, words, picker, G)
    assert kept.outline.words == words and kept.how == "picked"
    assert kept.path[0] == ("", STATEMENT_ROOT)
    assert all(a == "" or a.startswith("s") for a, _ in kept.path or ())


@pytest.mark.needs_fcg
def test_no_answer_or_an_index_outside_the_menu_is_left_unpicked(reader: Reader):
    readings, _ = reader.argument(NESTING)
    first = outline(NESTING, readings[0][0])
    for answer in (None, 3, 99, -1):
        picker = Scripted(answer)
        kept = read_statement(reader, NESTING, picker, G)
        assert len(picker.calls) == 1
        assert kept == Kept(G, first, "first", 3, (), None, (), failed=True)


@pytest.mark.needs_fcg
def test_marks_alone_and_a_question_have_a_bare_outline(
    reader: Reader, picker: Scripted
):
    long = "it works for me, " * 15 + "and that is all"
    assert len(long) > MAX_PLANNED
    for words in ("?!", "is it open?", long):
        assert reader.argument(words) == ([], False)
        kept = read_statement(reader, words, picker, G)
        assert kept == Kept(G, bare(words), "only", 0, (), None, ()), words
    assert picker.calls == []
