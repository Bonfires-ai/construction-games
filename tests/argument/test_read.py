"""A counted statement's argument (``argument.read``): the pairs a pick gives, the menu, what is kept and how it is
stored; and (``needs_fcg``) a statement read on the built seed grammar with the argument file installed, through the
statement root, with a scripted picker that records what it is asked. Every sentence is made up."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any, cast

import pytest

from construction_games import argument
from construction_games.agent.harness import argument_row
from construction_games.argument import STATEMENT_ROOT, table
from construction_games.argument.outline import (
    Clause,
    Mark,
    Relation,
    bare,
    outline,
    render,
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
    option_pairs,
    pairs,
    read_statement,
    save,
)
from construction_games.interview.kernel_shims import claim_engine
from construction_games.interview.reader import (
    MAX_PLANNED,
    ArgumentReadings,
    Reader,
    Walked,
)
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


class FakeReader:
    """A reader whose ``argument`` gives scripted readings, and records the words it was given."""

    def __init__(
        self,
        readings: Sequence[Walked],
        cut_short: bool = False,
        first_left_out: bool = False,
    ) -> None:
        self.found: ArgumentReadings = ArgumentReadings(
            list(readings), cut_short, first_left_out
        )
        self.calls: list[str] = []

    def argument(self, words: str) -> ArgumentReadings:
        self.calls.append(words)
        return self.found


def kept_by(
    readings: Sequence[Walked],
    words: str,
    answer: int | None,
    cut_short: bool = False,
    first_left_out: bool = False,
) -> tuple[Kept, Scripted]:
    """``read_statement`` of ``words`` on a ``FakeReader`` of ``readings``, picked by ``Scripted(answer)``."""
    picker = Scripted(answer)
    reader = FakeReader(readings, cut_short, first_left_out)
    kept = read_statement(reader, words, picker, G)  # pyright: ignore[reportArgumentType]
    return kept, picker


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
        _reading(
            words, "perhaps"
        ),  # past the cap, but its outline is shown: a member of that option
    ]
    shown = menu(readings, words)
    assert len(shown) == MENU
    assert [members for _, members in shown] == [
        (0, 1),
        (2, 10),
        (4,),
        (5,),
        (6,),
        (3,),
    ]
    assert shown[-1] == (bare(words), (3,))
    assert [o.marks for o, _ in shown[:2]] == [
        (Mark("hedge", "maybe"),),
        (Mark("hedge", "perhaps"),),
    ]
    # no bare reading: the whole statement is still last, with no member
    assert menu(readings[:3], words) == [
        (outline(words, readings[0][0]), (0, 1)),
        (outline(words, readings[2][0]), (2,)),
        (bare(words), ()),
    ]
    # the bare reading first: listed once, last
    assert menu([readings[3], readings[0]], words) == [
        (outline(words, readings[0][0]), (1,)),
        (bare(words), (0,)),
    ]


def _hedge(clause: str, scope: str) -> tuple[str, dict[str, str]]:
    return (
        "mark",
        {
            "kind": "hedge",
            "word": "i think",
            "clause": clause,
            "scope": scope,
            "rest": "-",
        },
    )


def _relation(
    kind: str, word: str, whole: str, head: str, text: str
) -> tuple[str, dict[str, str]]:
    return (
        "relation",
        {"kind": kind, "word": word, "whole": whole, "head": head, "text": text},
    )


HEDGED = "I think it works because it is open, but it is slow"
_AFTER = "it works because it is open, but it is slow"
#: "but" outermost, the hedge in its head (one member of the but-outermost option)
BUT_OUT: Walked = (
    (
        ("statement", {"text": HEDGED}),
        _relation(
            "objection",
            "but",
            HEDGED,
            "I think it works because it is open",
            "it is slow",
        ),
        _hedge("I think it works because it is open", "it works because it is open"),
        _relation(
            "reason", "because", "it works because it is open", "it works", "it is open"
        ),
    ),
    (
        ("", R),
        ("s", "cx.but"),
        ("s/h", "op.think"),
        ("s/h/b", "cx.because"),
        ("s/h/b/h", "clause"),
        ("s/h/b/d", "clause"),
        ("s/d", "clause"),
    ),
)
#: the hedge outermost, then "but", "because" in its head (the other member of the but-outermost option)
THINK_BUT: Walked = (
    (
        ("statement", {"text": HEDGED}),
        _hedge(HEDGED, _AFTER),
        _relation(
            "objection", "but", _AFTER, "it works because it is open", "it is slow"
        ),
        _relation(
            "reason", "because", "it works because it is open", "it works", "it is open"
        ),
    ),
    (
        ("", R),
        ("s", "op.think"),
        ("s/b", "cx.but"),
        ("s/b/h", "cx.because"),
        ("s/b/h/h", "clause"),
        ("s/b/h/d", "clause"),
        ("s/b/d", "clause"),
    ),
)
#: the hedge outermost, then "because", "but" in its dependent (one member of the because-outermost option)
THINK_BECAUSE: Walked = (
    (
        ("statement", {"text": HEDGED}),
        _hedge(HEDGED, _AFTER),
        _relation(
            "reason", "because", _AFTER, "it works", "it is open, but it is slow"
        ),
        _relation(
            "objection",
            "but",
            "it is open, but it is slow",
            "it is open",
            "it is slow",
        ),
    ),
    (
        ("", R),
        ("s", "op.think"),
        ("s/b", "cx.because"),
        ("s/b/h", "clause"),
        ("s/b/d", "cx.but"),
        ("s/b/d/h", "clause"),
        ("s/b/d/d", "clause"),
    ),
)
#: "because" outermost, the hedge in its head, "but" in its dependent (the other member of that option)
BECAUSE_OUT: Walked = (
    (
        ("statement", {"text": HEDGED}),
        _relation(
            "reason",
            "because",
            HEDGED,
            "I think it works",
            "it is open, but it is slow",
        ),
        _hedge("I think it works", "it works"),
        _relation(
            "objection",
            "but",
            "it is open, but it is slow",
            "it is open",
            "it is slow",
        ),
    ),
    (
        ("", R),
        ("s", "cx.because"),
        ("s/h", "op.think"),
        ("s/h/b", "clause"),
        ("s/d", "cx.but"),
        ("s/d/h", "clause"),
        ("s/d/d", "clause"),
    ),
)


def test_two_options_part_ways_where_their_members_part_deepest():
    # the earliest member of each option holds the hedge or "but" outermost
    readings = [BUT_OUT, THINK_BECAUSE, THINK_BUT, BECAUSE_OUT]
    shown = menu(readings, HEDGED)
    assert [members for _, members in shown] == [(0, 2), (1, 3), ()]
    # the two that stand for the options would set "but" against the hedge, which both outlines hold the same
    assert pairs(BUT_OUT[1], [THINK_BECAUSE[1]]) == (("cx.but", "op.think"),)
    # an option stands for all its members: the pair is where two of them part deepest, the hedge in both
    kept, picker = kept_by(readings, HEDGED, 0)
    assert len(picker.calls) == 1
    assert kept.pairs == (("cx.but", "cx.because"), ("cx.but", "clause"))
    assert (kept.path, kept.first) == (BUT_OUT[1], True)
    assert option_pairs(
        [BUT_OUT[1], THINK_BUT[1]], [[THINK_BECAUSE[1], BECAUSE_OUT[1]]]
    ) == (("cx.but", "cx.because"),)
    # the other option picked: the same place, the other way round; against keep-whole every member parts at the
    # statement's slot, so the earliest member's outermost construction wins
    kept, _ = kept_by(readings, HEDGED, 1)
    assert kept.pairs == (("cx.because", "cx.but"), ("op.think", "clause"))
    assert (kept.path, kept.first) == (THINK_BECAUSE[1], False)
    # keep the statement whole: each other option's earliest member's outermost construction loses
    kept, _ = kept_by(readings, HEDGED, 2)
    assert kept.pairs == (("clause", "cx.but"), ("clause", "op.think"))


NOT_BECAUSE = "I didn't leave because it might be slow"
#: n't outermost over "because"
NOT_OUT: Walked = (
    (
        ("statement", {"text": NOT_BECAUSE}),
        (
            "mark",
            {
                "kind": "negation",
                "word": "n't",
                "clause": NOT_BECAUSE,
                "scope": "leave because it might be slow",
                "rest": "I did",
            },
        ),
        _relation(
            "reason",
            "because",
            "leave because it might be slow",
            "leave",
            "it might be slow",
        ),
    ),
    (
        ("", R),
        ("s", "op.nt"),
        ("s/a", "clause"),
        ("s/b", "cx.because"),
        ("s/b/h", "clause"),
        ("s/b/d", "clause"),
    ),
)
_NT_IN_HEAD = (
    "mark",
    {
        "kind": "negation",
        "word": "n't",
        "clause": "I didn't leave",
        "scope": "leave",
        "rest": "I did",
    },
)
_BECAUSE_OUT = _relation(
    "reason", "because", NOT_BECAUSE, "I didn't leave", "it might be slow"
)
#: "because" outermost, n't in its head: one outline with ``NOT_OUT``
BECAUSE_OVER_NOT: Walked = (
    (("statement", {"text": NOT_BECAUSE}), _BECAUSE_OUT, _NT_IN_HEAD),
    (
        ("", R),
        ("s", "cx.because"),
        ("s/h", "op.nt"),
        ("s/h/a", "clause"),
        ("s/h/b", "clause"),
        ("s/d", "clause"),
    ),
)
#: the same, and "might" read in the dependent
WITH_MIGHT: Walked = (
    (
        ("statement", {"text": NOT_BECAUSE}),
        _BECAUSE_OUT,
        _NT_IN_HEAD,
        (
            "mark",
            {
                "kind": "modal",
                "word": "might",
                "clause": "it might be slow",
                "scope": "be slow",
                "rest": "it",
            },
        ),
    ),
    (
        ("", R),
        ("s", "cx.because"),
        ("s/h", "op.nt"),
        ("s/h/a", "clause"),
        ("s/h/b", "clause"),
        ("s/d", "op.might"),
        ("s/d/a", "clause"),
        ("s/d/b", "clause"),
    ),
)


def test_a_pick_credits_what_the_outlines_differ_in_whichever_member_comes_first():
    seen: list[tuple[list[str], tuple[tuple[str, str], ...]]] = []
    for readings in (
        [NOT_OUT, BECAUSE_OVER_NOT, WITH_MIGHT],
        [BECAUSE_OVER_NOT, NOT_OUT, WITH_MIGHT],
    ):
        kept, picker = kept_by(readings, NOT_BECAUSE, 1)
        [(_, _, options)] = picker.calls
        seen.append((options, kept.pairs))
        assert kept.path == WITH_MIGHT[1]
    assert seen[0] == seen[1]
    assert seen[0][1] == (("op.might", "clause"), ("cx.because", "clause"))


def test_the_cap_boundary_maps_the_picked_option_to_its_reading():
    words = "it works"
    readings = [_reading(words, f"w{i}") for i in range(8)] + [_reading(words, "w1")]
    for at in range(MENU - 1):
        kept, picker = kept_by(readings, words, at)
        [(_, _, options)] = picker.calls
        assert len(options) == MENU and options[at] == render(kept.outline)
        assert kept.path == readings[at][1]
        assert kept.outline.marks == (Mark("hedge", f"w{at}"),)
        assert kept.first is (at == 0)
        # one pair per other option offered; what the cap left out loses nothing
        assert len(kept.pairs) == MENU - 1
        assert not {f"op.w{i}" for i in (5, 6, 7)} & {loser for _, loser in kept.pairs}
    kept, _ = kept_by(readings, words, MENU - 1)
    assert (kept.outline, kept.path) == (bare(words), WHOLE_PATH)
    assert kept.pairs == tuple(("clause", f"op.w{i}") for i in range(MENU - 1))


def test_a_reading_merged_away_is_never_a_loser():
    words = "it works"
    maybe = _reading(words, "maybe")
    merged: Walked = (maybe[0], (("", R), ("s", "op.maybe.final")))
    perhaps = _reading(words, "perhaps")
    kept, _ = kept_by([maybe, merged, perhaps], words, 1)
    assert kept.pairs == (("op.perhaps", "op.maybe"), ("op.perhaps", "clause"))
    kept, _ = kept_by([maybe, merged, perhaps], words, 0)
    assert kept.pairs == (("op.maybe", "op.perhaps"), ("op.maybe", "clause"))
    assert kept.path == maybe[1]


def test_a_bare_first_reading_and_one_other_option_is_asked():
    words = "it works"
    readings = [_reading(words), _reading(words, "maybe")]
    kept, picker = kept_by(readings, words, 1)
    [(_, _, options)] = picker.calls
    assert options == [render(outline(words, readings[1][0])), WHOLE]
    # keeping it whole agrees with the grammar's first reading, the bare one
    assert (kept.how, kept.outline, kept.first) == ("picked", bare(words), True)
    assert kept.path == readings[0][1] and kept.pairs == (("clause", "op.maybe"),)
    kept, _ = kept_by(readings, words, 0)
    assert (kept.first, kept.pairs) == (False, (("op.maybe", "clause"),))


def test_cut_short_and_no_answer_is_left_unpicked():
    words = "it works"
    readings = [_reading(words, "maybe"), _reading(words, "perhaps")]
    kept, picker = kept_by(readings, words, None, cut_short=True)
    assert len(picker.calls) == 1
    assert kept == Kept(
        G,
        outline(words, readings[0][0]),
        "first",
        3,
        (),
        None,
        (),
        cut_short=True,
        failed=True,
    )


def test_a_first_reading_the_reader_left_out_is_read_again():
    words = "it works"
    for readings in ([_reading(words, "maybe"), _reading(words, "perhaps")], []):
        kept, picker = kept_by(readings, words, 0, first_left_out=True)
        assert picker.calls == []
        assert kept == Kept(G, bare(words), "first", 0, (), None, (), failed=True)
    kept, _ = kept_by([], words, 0, cut_short=True, first_left_out=True)
    assert (kept.how, kept.cut_short, kept.failed) == ("first", True, True)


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


def _pick(
    path: Sequence[tuple[str, str]], *pairs_: tuple[str, str], grammar: str = G
) -> Kept:
    return Kept(grammar, bare("x"), "picked", 3, tuple(pairs_), True, tuple(path))


def test_a_construction_the_picked_reading_uses_does_not_lose_when_the_picks_are_folded():
    """Spec 2d: a pair whose loser the picked reading itself applies (on its path) is folded as a win alone (the loser
    side the generated filler's, which the store skips); a loser the picked reading does not use still loses; a pick
    of "keep the statement whole" folds as recorded; a pick that no longer counts, or one under another file, folds
    nothing. ``Kept.pairs`` stays the raw record."""
    from construction_games.argument.read import folded

    used = _pick(
        (("", R), ("s", "cx.because"), ("s/d", "op.can")),
        ("cx.because", "op.can"),
        ("cx.because", "clause"),
    )
    assert folded(used) == (("cx.because", "clause"), ("cx.because", "clause"))
    assert used.pairs == (("cx.because", "op.can"), ("cx.because", "clause"))
    unused = _pick((("", R), ("s", "cx.because"), ("s/d", "clause")), ("cx.because", "op.can"))  # fmt: skip
    assert folded(unused) == (("cx.because", "op.can"),)
    whole = _pick(WHOLE_PATH, ("clause", "cx.because"), ("clause", "op.can"))
    assert folded(whole) == (("clause", "cx.because"), ("clause", "op.can"))
    bare_path = _pick(
        (("", R), ("s", "clause")), ("clause", "cx.if")
    )  # the bare reading picked as the whole
    assert folded(bare_path) == (("clause", "cx.if"),)
    kept = {
        "a-used": used,
        "b-unused": unused,
        "c-whole": whole,
        "gone": _pick((("", R), ("s", "cx.so"), ("s/d", "op.x")), ("cx.so", "op.x")),
        "other": _pick(
            (("", R), ("s", "cx.so"), ("s/d", "op.x")),
            ("cx.so", "op.x"),
            grammar="another-file",
        ),  # fmt: skip
        "only": Kept(G, bare("x"), "only", 0, (), None, ()),
    }
    assert choices(kept, {"a-used", "b-unused", "c-whole", "other", "only"}, G) == [
        ("cx.because", "clause"),
        ("cx.because", "clause"),
        ("cx.because", "op.can"),
        ("clause", "cx.because"),
        ("clause", "op.can"),
    ]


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
        assert record.getMessage().startswith(f"argument: {ARGUMENT} stands for")
    # a missing file is a first run: nothing kept, nothing logged
    path.unlink()
    caplog.clear()
    with caplog.at_level(logging.DEBUG, logger="construction_games.argument.read"):
        assert load(tmp_path) == {}
    assert caplog.records == []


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
    readings = reader.argument("it would not scale").readings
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
    readings = reader.argument(NESTING).readings
    first = outline(NESTING, readings[0][0])
    for answer in (None, 3, 99, -1):
        picker = Scripted(answer)
        kept = read_statement(reader, NESTING, picker, G)
        assert len(picker.calls) == 1
        assert kept == Kept(G, first, "first", 3, (), None, (), failed=True)


def _clauses(clause: Clause) -> Iterator[Clause]:
    """``clause`` and every clause under it, depth first."""
    yield clause
    for relation in clause.relations:
        yield from _clauses(relation.clause)


def _row_words(row: dict[str, object]) -> Iterator[str]:
    """The ``words`` of every relation of a row a page is sent (``argument_row``), depth first."""
    relations = cast(list[dict[str, object]], row["relations"])
    for relation in relations:
        words = relation["words"]
        assert isinstance(words, str)
        yield words
        yield from _row_words(relation)


#: made-up statements with capitals inside their clauses (names a lowercasing step would change)
CASED = (
    "I trust Ethereum because Vitalik wrote the first paper",
    "I trust Ethereum because Vitalik wrote the first paper, but Solana Labs could change the rules",
)


@pytest.mark.parametrize("words", CASED)
@pytest.mark.needs_fcg
def test_the_persons_case_is_kept_in_every_clause_and_in_what_a_page_is_sent(
    reader: Reader, words: str
):
    """Spec 2f quotes a relation's clause as the person's own words: every clause of every reading, the kept one, and
    every clause of the row a page is sent keep the case the person wrote, word for word (a span of the statement as
    written, never a lowercased one)."""
    readings = reader.argument(words).readings
    assert readings
    for steps, _ in readings:
        for clause in _clauses(outline(words, steps)):
            assert clause.words in words, clause.words
    kept = read_statement(reader, words, Scripted(0), G)
    assert kept.outline.words == words
    inner = [clause.words for clause in _clauses(kept.outline)][1:]
    assert inner and all(clause in words for clause in inner), inner
    assert any("Vitalik" in clause for clause in inner)
    row = argument_row(kept.outline)
    assert row is not None
    shown = list(_row_words(row))
    assert shown == inner
    assert any("Vitalik wrote the first paper" in clause for clause in shown)
    if "Solana" in words:
        assert any("Solana Labs could change the rules" in clause for clause in shown)


@pytest.mark.needs_fcg
def test_marks_alone_and_a_question_have_a_bare_outline(
    reader: Reader, picker: Scripted
):
    long = "it works for me, " * 15 + "and that is all"
    assert len(long) > MAX_PLANNED
    for words in ("?!", "is it open?", long):
        assert reader.argument(words) == ArgumentReadings([], False, False)
        kept = read_statement(reader, words, picker, G)
        assert kept == Kept(G, bare(words), "only", 0, (), None, ()), words
    assert picker.calls == []
