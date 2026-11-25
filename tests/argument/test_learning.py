"""The argument grammar learns (spec proof 5): on the flat test file (``fixtures/flat-grammar.json``: every connective at
0.65, so no score orders "because" and the comma-led "but"), picks on some "…because…, but…" statements fix the first
reading of an unseen one; and a connective taught on top of the installed grammar as a single construction starts
below the installed ones and rises with picks. On the engine (``needs_fcg``), over the shipped seed's grammar.

The picker is scripted and decides from the option texts alone, as a person or Jev would (``ObjectionOutside``). The
scores are the kernel's ``entrenched``: start + 0.2 * (won - lost) / (won + lost + 4), the start being the row's stated
score, else 0.5. A pick beats each other option it was offered against: here the other outline and "keep the statement
whole", whose generated filler keeps no standing, so that pair counts a win for the picked side alone. The picks are
folded by spec 2d's rule (``argument.read.choices``, rule 3): a construction the picked reading itself uses does not
lose, nor does one of a family it uses (the installed file's rows, ``Grammar.argument_families``). In every pick here
the other outline's outermost construction ("because") sits inside the picked one, so its pair, too, counts a win
alone: "because" is never debited, and a construction passes it only by its own wins (the figures are the same by rule 2,
which spared the picked path alone: every loser here is on it). The last test pins
what that rule is for: on the shipped file, picks of "because" outermost over "can" (which the picked reading applies
inside the reason's clause) leave "can" where it was, while the raw pairs would sink it under the generated filler
and drop the modal mark from the first reading. Every sentence is made up."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import pytest
from memory_kernel.runtime.api import GENERATED
from memory_kernel.runtime.constructions import entrenched
from memory_kernel.runtime.engine import RuntimeEngine
from memory_kernel.runtime.grammar import parse_grammar
from memory_kernel.runtime.teach import TeachRequest, confirm, teach

from construction_games.argument import STATEMENT_ROOT
from construction_games.argument.outline import outline
from construction_games.argument.read import Kept, choices, read_statement
from construction_games.interview.kernel_shims import claim_engine
from construction_games.interview.reader import CHAT
from construction_games.seed.build import TEACHER, Grammar, build_grammar
from construction_games.seed.model import SEED_FILE, load_seed
from tests.argument.conftest import FIXTURES

FLAT_PATH = FIXTURES / "flat-grammar.json"
FLAT = parse_grammar(FLAT_PATH.read_bytes(), FLAT_PATH.name)
SEED = load_seed(SEED_FILE)
BECAUSE, COMMA_BUT, BUT = (
    "cx.reason.mid.because",
    "cx.objection.mid.comma-but",
    "cx.objection.mid.but",
)
#: one ``read`` step, as ``Reader.argument`` gives it: (tool, args)
Step = tuple[str, Mapping[str, str]]
#: one reading: its steps and its path, ``(slot address, construction spec id)`` from the root
Reading = tuple[Sequence[Step], Sequence[tuple[str, str]]]

#: an unseen "…because…, but…" statement, and six others of that kind to pick on
UNSEEN = "I use it because the fees are low, but the app is slow."
TRAINING = {
    f"t{n}": words
    for n, words in enumerate(
        (
            "We joined because the group was friendly, but the meetings were long.",
            "She stayed because the pay was good, but the hours were bad.",
            "They pay with it because it is fast, but the wallet is confusing.",
            "He trusts the network because the code is open, but the founders hold most coins.",
            "We switched because the old bank charged fees, but the new app crashes.",
            "I like the market because the prices are fair, but the stalls close early.",
        )
    )
}

#: the connective of Task 12, taught as a clause filler that refers to its own whole span (``{X}``)
EVEN_FORM = "{H:clause} even though {D:clause}"
EVEN_BODY: list[str | dict[str, Any]] = [
    {
        "call": "relation",
        "args": {
            "kind": "objection",
            "word": "even though",
            "whole": "{X}",
            "head": "{H}",
            "text": "{D}",
        },
    }
]
#: seven "…because… even though…" statements, each picked on
EVEN_THOUGH = {
    f"e{n}": words
    for n, words in enumerate(
        (
            "I stay because the rent is low even though the flat is small.",
            "We use the app because it is cheap even though the screens are confusing.",
            "She votes because the board listens even though the meetings run long.",
            "They trade there because the fees are low even though the site is slow.",
            "He keeps the car because the bus is late even though the fuel costs a lot.",
            "We shop there because the staff are kind even though the prices are high.",
            "They walk to work because the train is full even though the road is long.",
        )
    )
}
#: "…because … can…" statements: the reason's clause holds the modal
CAN = "op.modal.can.mid"
BECAUSE_CAN = {
    f"c{n}": words
    for n, words in enumerate(
        (
            "People join because they can vote on the rules.",
            "We use it because we can send money abroad.",
            "She stays because she can work from home.",
            "They switched because they can leave at any time.",
            "He trusts it because anyone can check the code.",
            "We pay with it because we can see every fee.",
            "I keep it because I can sell it later.",
        )
    )
}


class ObjectionOutside:
    """The scripted picker: the first option (an outline as ``outline.render`` writes it) with an objection's line at
    the first indent, so the objection hangs under no other relation's clause; None when no option has one. It reads
    the option texts alone ("keep the statement whole", the last, is never it) and records each question's options."""

    def __init__(self) -> None:
        self.asked: list[list[str]] = []

    def pick(self, text: str, question: str, options: Sequence[str]) -> int | None:
        self.asked.append(list(options))
        for at, option in enumerate(options[:-1]):
            for line in option.split("\n")[1:]:
                outside = line.startswith("  ") and not line.startswith("   ")
                if outside and " (objection): " in line:
                    return at
        return None


def readings(grammar: Grammar, words: str) -> list[Reading]:
    """Every reading of ``words`` through the statement root, in the grammar's order (one reader, closed after)."""
    reader = grammar.reader()
    try:
        found = reader.argument(words)
    finally:
        reader.close()
    assert not found.first_left_out and not found.cut_short, words
    return [(steps, path) for steps, path in found.readings]


def first(grammar: Grammar, words: str) -> Reading:
    """The grammar's first reading of ``words``."""
    return readings(grammar, words)[0]


def outer(reading: Reading) -> str:
    """The kind of the relation whose whole is the statement (the kernel's text of it: no final mark)."""
    steps, _ = reading
    [(_, statement)] = [(tool, args) for tool, args in steps if tool == "statement"]
    [kind] = [
        args["kind"]
        for tool, args in steps
        if tool == "relation" and args["whole"] == statement["text"]
    ]
    return kind


def at(reading: Reading, address: str) -> str:
    """The construction that fills the slot at ``address`` in ``reading``."""
    return dict(reading[1])[address]


def picked(grammar: Grammar, statements: Mapping[str, str]) -> dict[str, Kept]:
    """Each statement read and picked by ``ObjectionOutside`` under the flat file, on one reader: every one was put to
    the picker with two outlines and "keep the statement whole", and the picked one was not the grammar's first."""
    picker = ObjectionOutside()
    reader = grammar.reader()
    try:
        kept = {
            key: read_statement(reader, words, picker, FLAT.sha256)
            for key, words in statements.items()
        }
    finally:
        reader.close()
    assert len(picker.asked) == len(statements)
    for key, one in kept.items():
        assert (one.how, one.offered, one.first) == ("picked", 3, False), key
    return kept


def score(grammar: Grammar, name: str) -> float:
    row = grammar.runtime.store.get(name)
    assert row is not None, name
    return entrenched(row)


def standing(grammar: Grammar, name: str) -> tuple[int, int]:
    row = grammar.runtime.store.get(name)
    assert row is not None, name
    return row.standing.won, row.standing.lost


@pytest.mark.needs_fcg
def test_picks_on_some_sentences_fix_the_first_reading_of_an_unseen_one(
    engine: RuntimeEngine,
):
    """Before any pick "because" is read outermost, with the objection inside its dependent clause. Six picks of the
    outline that keeps the objection outside it record twelve pairs: six of the comma-led "but" over "because" and six
    over the generated filler ("but" alone, the head keeping its comma, gives the same outline; the pair is taken from
    the earliest reading merged into it, the comma-led one). The picked reading applies "because" itself, inside the
    objection's head, so "because" does not lose: the twelve fold as wins of the comma-led "but" alone.
    The comma-led "but" goes from 0.65 to 0.65 + 0.2 * 12/16 = 0.80 (12 won), "because" stays at 0.65 (no choice),
    and so does "but" without the comma. Then the unseen statement is read with the comma-led "but" outermost first."""
    g = build_grammar(SEED, engine, argument=FLAT)
    assert g.argument == FLAT.sha256 and g.refused == []
    before = first(g, UNSEEN)
    assert outer(before) == "reason" and at(before, "s") == BECAUSE
    assert at(before, "s/d") == COMMA_BUT  # the objection, inside the reason's clause
    kept = picked(g, TRAINING)
    for one in (
        kept.values()
    ):  # the raw record names "because" as the loser; the picked reading applies it
        assert one.pairs == ((COMMA_BUT, BECAUSE), (COMMA_BUT, GENERATED))
        assert BECAUSE in {cxn for _, cxn in one.path}
    pairs = choices(kept, set(kept), FLAT.sha256, g.argument_families)
    assert pairs == [(COMMA_BUT, GENERATED)] * (2 * len(TRAINING))
    g.entrench(pairs)
    assert standing(g, COMMA_BUT) == (12, 0) and standing(g, BECAUSE) == (0, 0)
    assert score(g, COMMA_BUT) == pytest.approx(0.80)
    assert score(g, BECAUSE) == pytest.approx(0.65)
    assert score(g, BUT) == pytest.approx(0.65)
    after = first(g, UNSEEN)
    assert outer(after) == "objection" and at(after, "s") == COMMA_BUT
    assert at(after, "s/h") == BECAUSE  # the reason, inside the objection's head


@pytest.mark.needs_fcg
def test_a_taught_connective_starts_below_the_installed_ones_and_rises(
    engine: RuntimeEngine,
):
    """A connective taught through the kernel's door (``teach``, ``confirm``) on the built grammar, "even though",
    states no score, so it starts at 0.5, below every filler the file installs (0.6 to 0.65 here). Each statement is
    first read with "because" outermost and "even though" nested in its dependent clause. Each pick of "even though"
    outermost records two pairs, over "because" and over "keep the statement whole"; the picked reading applies
    "because" inside the objection's head, so "because" does not lose (spec 2d) and each pick is two wins of "even
    though" alone. "Because" stays at 0.65, so "even though" passes it only by its own wins:
    0.5 + 0.2 * w / (w + 4) > 0.65 needs w >= 13, seven picks. After five (w = 10) it stands at 0.5 + 0.2 * 10/14 =
    0.643, and "because" is still read outermost first (six would tie at 0.65 exactly); after seven (w = 14) it stands
    at 0.5 + 0.2 * 14/18 = 0.656, outermost where picked, past every untouched connective of the flat file (0.65) and
    still below 0.7, where a taught row tops out. Against the shipped file's "because" at 0.70 a taught connective
    cannot come first by picks; the kept pick still shows the right reading."""
    g = build_grammar(SEED, engine, argument=FLAT)
    request = TeachRequest([EVEN_FORM], EVEN_BODY, {}, TEACHER, CHAT, fills="clause")
    with claim_engine(g.runtime):
        draft = teach(
            g.runtime.store, g.runtime.engine, request, registry=g.runtime.registry
        )
        assert draft.problems == [] and draft.inside == {EVEN_FORM: STATEMENT_ROOT}
        [taught] = confirm(
            g.runtime.store, g.runtime.engine, draft.draft_id, by=TEACHER
        )
    even = taught.id
    assert (taught.kind, taught.unit, taught.fills, taught.score) == (
        "taught",
        "filler",
        "clause",
        None,
    )
    installed = [
        row
        for row in g.runtime.store.all()
        if row.provenance.get("grammar") == "argument" and row.unit == "filler"
    ]
    assert installed and score(g, even) == 0.5 < min(
        entrenched(row) for row in installed
    )
    for words in EVEN_THOUGH.values():
        reading = first(g, words)
        assert outer(reading) == "reason", words
        assert (at(reading, "s"), at(reading, "s/d")) == (BECAUSE, even), words
    kept = picked(g, EVEN_THOUGH)
    for one in kept.values():
        assert one.pairs == ((even, BECAUSE), (even, GENERATED))
    five = {key: kept[key] for key in list(kept)[:5]}
    pairs = choices(kept, set(five), FLAT.sha256, g.argument_families)
    assert pairs == [(even, GENERATED)] * (2 * len(five))
    g.entrench(pairs)
    assert standing(g, even) == (10, 0) and standing(g, BECAUSE) == (0, 0)
    assert score(g, even) == pytest.approx(0.5 + 0.2 * 10 / 14)
    assert score(g, BECAUSE) == pytest.approx(0.65) and score(g, even) < score(
        g, BECAUSE
    )
    for words in EVEN_THOUGH.values():  # not yet: "because" is still outermost first
        reading = first(g, words)
        assert (outer(reading), at(reading, "s")) == ("reason", BECAUSE), words
    g.entrench(
        choices(kept, set(kept) - set(five), FLAT.sha256, g.argument_families)
    )  # the other two picks
    assert standing(g, even) == (14, 0) and standing(g, BECAUSE) == (0, 0)
    assert score(g, even) == pytest.approx(0.5 + 0.2 * 14 / 18)
    # an installed connective no pair named
    assert score(g, COMMA_BUT) == pytest.approx(0.65)
    assert score(g, BECAUSE) == pytest.approx(0.65)
    assert score(g, BECAUSE) < score(g, even) < 0.7
    for words in EVEN_THOUGH.values():
        reading = first(g, words)
        assert outer(reading) == "objection", words
        assert (at(reading, "s"), at(reading, "s/h")) == (even, BECAUSE), words


class ModalInsideReason:
    """The scripted picker for ``BECAUSE_CAN``: the outline with "because" outermost and no mark on the statement
    itself, the modal ("can") on the reason's clause; None when no option is that one."""

    def pick(self, text: str, question: str, options: Sequence[str]) -> int | None:
        for at_, option in enumerate(options[:-1]):
            top, *lines = option.split("\n")
            if " · " in top or not lines:
                continue
            if lines[0].startswith("  because (reason): ") and lines[0].endswith(
                " · can (modal)"
            ):
                return at_
        return None


@pytest.mark.needs_fcg
def test_a_construction_the_picked_reading_uses_keeps_its_place_when_the_picks_are_folded(
    engine: RuntimeEngine,
):
    """The regression of the real run, on made-up statements and the shipped file. Each "…because … can…" statement is
    read first, before any pick, with "because" outermost and the modal on the reason's clause, and picked so: the
    pick records "because" over "can" (the other outline holds "can" over the whole statement) and over the whole, and
    its path applies "can" inside the reason's clause. Folded by spec 2d's rule, "because" wins fourteen times and
    "can" loses nothing, so every first reading still holds the modal. The raw pairs folded on a grammar built again
    debit "can" seven times, 0.6 - 0.2 * 7/11 = 0.473, under the generated filler's 0.5: the search then leaves the
    reason's clause whole, and the modal mark is gone from every first reading."""
    g = build_grammar(SEED, engine)
    assert g.argument is not None and score(g, CAN) == pytest.approx(0.6)
    reader = g.reader()
    try:
        kept = {
            key: read_statement(reader, words, ModalInsideReason(), g.argument)
            for key, words in BECAUSE_CAN.items()
        }
    finally:
        reader.close()
    for key, one in kept.items():
        assert (one.how, one.first) == ("picked", True), (
            key
        )  # the grammar's first reading, picked
        assert one.pairs == ((BECAUSE, CAN), (BECAUSE, GENERATED)), key
        assert (("s", BECAUSE) in one.path) and CAN in {cxn for _, cxn in one.path}, key
        [reason] = one.outline.relations
        assert [m.word for m in reason.clause.marks] == ["can"], key

    def firsts(grammar: Grammar) -> dict[str, Any]:
        return {
            key: outline(words, first(grammar, words)[0])
            for key, words in BECAUSE_CAN.items()
        }

    assert firsts(g) == {key: one.outline for key, one in kept.items()}
    spared = choices(kept, set(kept), g.argument, g.argument_families)
    assert spared == [(BECAUSE, GENERATED)] * (2 * len(kept))
    g.entrench(spared)
    assert standing(g, CAN) == (0, 0) and score(g, CAN) == pytest.approx(0.6)
    assert standing(g, BECAUSE) == (14, 0)
    assert firsts(g) == {key: one.outline for key, one in kept.items()}
    # the rule's reason: the raw pairs, folded on a grammar built again, sink "can" and drop the mark
    raw = build_grammar(SEED, engine)
    raw.entrench(pair for one in kept.values() for pair in one.pairs)
    assert standing(raw, CAN) == (0, 7) and score(raw, CAN) == pytest.approx(
        0.6 - 0.2 * 7 / 11
    )
    for key, found in firsts(raw).items():
        [reason] = found.relations
        assert reason.word == "because" and reason.clause.marks == (), key
        assert found.marks == (), (
            key
        )  # nor did the modal go to the statement itself: it is gone
