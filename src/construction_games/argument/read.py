"""A counted statement's argument, read, picked and kept (spec 2b at analysis, 2c, 2d).

``read_statement(reader, words, picker, grammar)`` reads one statement's words through the statement root
(``Reader.argument``: every reading, in the grammar's order), turns each into an outline (``outline.outline``) and keeps
one (``Kept``):

* the grammar's first alternative left out by the reader (``ArgumentReadings.first_left_out``: its walk refused, cut
  short or raised, also when every reading was): nothing is asked and the statement is kept bare, as a cut-short read
  is (``"first"``, ``cut_short``, not ``failed``): it would be left out again, so it is not read again, and it is
  counted with the cut-short ones. A statement whose search raised (``Reader.argument``: no reading, cut short) is
  kept the same way, by the next point;
* no reading, or one option besides the bare one that holds the grammar's first reading: that option's outline, kept
  with no question (``how`` ``"only"``; ``"first"`` when the search was cut short, since there may be readings it did
  not reach). Words the reader does not read (longer than ``reader.MAX_PLANNED``, a question, marks alone, a reply
  alone) have no reading, so they are kept bare (a known limit);
* otherwise one question to the picker (``codes.Picker``, so ``--picker`` chooses Jev or the chat model as for the
  codes): the statement's words, ``QUESTION``, and the menu (``menu``) as options, each outline as ``outline.render``
  gives it and the last ``WHOLE``. A pick keeps that option's outline (``"picked"``), whether the grammar's first
  reading was the one picked (``first``), the path of the earliest reading merged into the picked option, and the
  (winner, loser) pairs of 2d (``option_pairs``). No answer, or an index outside the menu, keeps the outline of the
  option that holds the grammar's first reading (``first_outline``) unpicked (``"first"``, ``failed``): no pair, and
  the next analysis asks again. Nothing else is put to the picker: no construction id, no score, no person.

``menu`` merges two kinds of outlines into one option (spec 2c, 2d): equal ones (readings that differ only in which
operator sits inside which), and two that differ only in a connective one reads inside the other's as clause words: a
relation of the same kind over the same clause in each, one's word holding the other's as whole words ("only if" and
"if": ``only if {d}`` against ``{h} if {d}`` with "only" as the head). Such an option shows the outline with the longer
connective, whichever the grammar read first, so the picker is not asked to tell them apart and no pair parts them.

``pairs``: a path beats each other path at the place where the two part ways, the deepest slot that holds every
difference between them: the picked path's construction there wins one, the other's loses one, and the same
construction there gives nothing. Where the two paths first differ in one slot (a different connective outermost, a
clause one reads and the other leaves whole), that slot is the place, and the pair is what each holds there. Where
they differ in two slots under one construction, they part ways at that construction: one connective used twice and
nested two ways ("I left because it was slow because nobody cared") gives nothing, as no score can split it (which is
why the pick itself is kept).

``option_pairs``: an option stands for every reading merged into it (``menu``'s members). The picked option beats each
other option offered once: of one member of each, the two paths that part ways deepest (the parting slot with the most
names; of equals, the earliest picked member, then the earliest other member, in the grammar's order) give the pair,
by ``pairs``'s rule. So a pick teaches the most specific place the two outlines disagree, never an operator order
inside one of them that the outlines do not show. An option capped away from the menu was not offered and loses
nothing. "Keep the statement whole" stands for the bare reading when there is one, else ``WHOLE_PATH``; picked, each
other option's outermost construction loses to the generated clause filler (``GENERATED``, which keeps no standing:
nothing wins).

``choices(kept, counting, grammar, families)`` are the pairs every build folds (``Grammar.entrench``): those of each
pick under the argument file's hash ``grammar`` whose key still counts, each as ``folded`` gives it. The fold's rule
(spec 2d, amended 2026-11-25 from the real run and by the final review): a construction the picked reading itself uses
does not lose, nor does one of a family it uses. A pair's loser is folded as ``(winner, GENERATED)``, so the winner
gains one and nobody loses (the store skips the generated filler's side, as it does for a structured reading picked
over keeping the statement whole), when it is on the picked reading's path (one of the construction ids of
``Kept.path``), or when it is a row of the installed file (``families``: its id -> its kind and word, read from the
file's own rows, ``argument.families``) whose family is a mark's or a relation's of the kept outline, at any depth,
compared lowercase, or has the kind of one of them and a word that holds its word or is held by it as whole words (the
shorter connective a longer one is read around, "if" in "only if", either way: the menu merges such outlines, and an
option's pairs are taken from its earliest member, which may be the shorter one). Any other loser loses one; a loser that is no row of the file (a taught row) is its own family, so
only the path spares it. The pick then says where that construction goes, not that it is wrong: "because" outermost
with "can" inside its clause, picked over "can" over the whole, must not debit "can", or it sinks under the generated
filler and the search leaves its clause whole; "if" up front, picked over the bare "if" that reads the whole rest as
its condition, must not debit the bare "if", which reads the commonest short answers. A pick of "keep the statement
whole" folds as recorded (its outline holds no mark and no relation, its path, the bare reading's or ``WHOLE_PATH``, no
other construction): each other option's outermost construction loses. ``Kept.pairs`` stays the raw record
(``option_pairs``): the rule is applied when the pairs are folded, so picks already kept fold by it without asking the
picker again. ``FOLD`` numbers the rule, so an analysis can tell pairs folded by another one, and ``folded`` still
folds by the earlier ones (``FOLDS``), so it can tell whether the kept picks fold otherwise now.

Where a statement's argument lives: ``argument.json`` (``ARGUMENT``) under the private data directory the caller
passes, keyed by the caller's key (the reading's codes key), written whole and atomically (``save``). It holds people's
words, so nothing of it is logged: ``load`` gives ``{}`` for a missing file (a first run), and ``{}`` with one WARNING
naming the error's type and nothing else for a torn or unparseable one.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from memory_kernel.runtime.api import GENERATED

from construction_games.argument import STATEMENT_ROOT, Family
from construction_games.argument.outline import (
    Clause,
    bare,
    from_json,
    outline,
    render,
    to_json,
)
from construction_games.growth.versions import write_atomically

if TYPE_CHECKING:
    from construction_games.analysis.codes import Picker
    from construction_games.interview.reader import Reader, Walked

__all__ = [
    "ARGUMENT",
    "MENU",
    "QUESTION",
    "WHOLE",
    "WHOLE_PATH",
    "How",
    "Kept",
    "Option",
    "SlotPath",
    "FOLD",
    "FOLDS",
    "choices",
    "first_outline",
    "folded",
    "load",
    "menu",
    "option_pairs",
    "pairs",
    "read_statement",
    "save",
]

log = logging.getLogger(__name__)

#: the kept arguments' file under the data directory
ARGUMENT = "argument.json"
#: what the picker is asked
QUESTION = "Which reading of this statement is right?"
#: the last option of every menu: the bare reading
WHOLE = "keep the statement whole"
#: the most options a menu shows, the last (``WHOLE``) included
MENU = 6
#: the rule ``folded`` folds a pick's pairs by: 1, every loser loses (as first built); 2, a loser the picked reading
#: itself applies (on its path) does not; 3, nor does a row of a family the picked outline uses (spec 2d, amended
#: 2026-11-25)
FOLD = 3
#: every rule ``folded`` folds by, the current one last
FOLDS = (1, 2, FOLD)
#: the statement root's one slot
ROOT_SLOT = "s"
#: a reading's path: (slot address, construction spec id), the root first (``Alternative.path``)
SlotPath = tuple[tuple[str, str], ...]
#: the path of a picked "keep the statement whole": the statement root, its slot left to the generated filler
WHOLE_PATH: SlotPath = (("", STATEMENT_ROOT), (ROOT_SLOT, GENERATED))
#: one option of a menu: its outline and its members, the indices into the readings of every reading merged into it,
#: in the grammar's order (the first stands for it; none for "keep the statement whole" when no reading is bare)
Option = tuple[Clause, tuple[int, ...]]

#: how a kept argument was chosen: the only reading; picked; the first, because unpicked or cut short
How = Literal["only", "picked", "first"]
_HOWS: tuple[How, ...] = ("only", "picked", "first")


@dataclass(frozen=True)
class Kept:
    """One statement's argument as kept under one argument file (``grammar``, its sha256): the outline chosen, how
    (``How``), how many options were shown (0 when nothing was asked), the (winner, loser) pairs of 2d, and for a pick
    whether the grammar's first reading was the picked one when it was read (``first``) and the path of the earliest
    reading merged into the picked option (``WHOLE_PATH`` for "keep the statement whole" with no bare reading); whether
    the search was cut short (also kept so: a statement the reader could not read, its search raising or the grammar's
    first alternative left out, which would fail again); and whether the statement is to be read again next time
    (``failed``: a pick that got no answer)."""

    grammar: str
    outline: Clause
    how: How
    offered: int
    pairs: tuple[tuple[str, str], ...]
    first: bool | None
    path: tuple[tuple[str, str], ...]
    cut_short: bool = False
    failed: bool = False


def menu(readings: Sequence[Walked], words: str) -> list[Option]:
    """The options for the statement ``words`` read as ``readings``, each ``(outline, members)`` (``Option``): the
    outlines in the grammar's order, merged into one option whose members are every reading that gives it (the
    earliest first, and it stands for the option; a reading past the cap that gives a shown outline is a member too)
    when they are equal or one reads a connective inside the other's (``_holds``: the option then shows the outline
    with the longer connective), at most ``MENU`` options in all, the last always ``bare(words)``, listed once, whose
    members are the bare readings (none when no reading is bare)."""
    whole = bare(words)
    shown: list[tuple[Clause, list[int]]] = []
    whole_at: list[int] = []
    for index, (steps, _path) in enumerate(readings):
        found = outline(words, steps)
        if found == whole:
            whole_at.append(index)
            continue
        at = next(
            (
                k
                for k, (o, _) in enumerate(shown)
                if _holds(o, found) or _holds(found, o)
            ),
            None,
        )
        if at is not None:
            held, members = shown[at]
            members.append(index)
            if found != held and _holds(found, held):
                shown[at] = (found, members)
        elif len(shown) < MENU - 1:
            shown.append((found, [index]))
    return [(o, tuple(members)) for o, members in (*shown, (whole, whole_at))]


def first_outline(readings: Sequence[Walked], words: str) -> Clause:
    """The outline of the option of ``menu(readings, words)`` that holds the grammar's first reading (``readings[0]``;
    with the longer connective when one is read inside another); ``bare(words)`` for no reading."""
    return _first(menu(readings, words), words)


def _first(shown: Sequence[Option], words: str) -> Clause:
    return next((o for o, members in shown if members[:1] == (0,)), bare(words))


def _holds(longer: Clause, shorter: Clause) -> bool:
    """Whether ``longer`` is ``shorter`` but for the words of some relations, each read longer: the same words, the
    same marks and, relation by relation, the same kind, a word that holds ``shorter``'s as whole words
    (``_whole_words``) and a clause that holds the other's the same way. Equal outlines hold each other."""
    return (
        longer.words == shorter.words
        and longer.marks == shorter.marks
        and len(longer.relations) == len(shorter.relations)
        and all(
            a.kind == b.kind
            and _whole_words(b.word, a.word)
            and _holds(a.clause, b.clause)
            for a, b in zip(longer.relations, shorter.relations, strict=True)
        )
    )


def _whole_words(part: str, word: str) -> bool:
    """Whether ``word`` holds ``part`` as whole words, compared lowercase: "only if" holds "if", "iff" does not."""
    inner, outer = part.lower().split(), word.lower().split()
    return inner == outer or (
        bool(inner)
        and any(
            outer[at : at + len(inner)] == inner
            for at in range(len(outer) - len(inner) + 1)
        )
    )


def pairs(
    picked: Sequence[tuple[str, str]], others: Iterable[Sequence[tuple[str, str]]]
) -> tuple[tuple[str, str], ...]:
    """The (winner, loser) pairs of the path ``picked`` against each of ``others``, in their order: where the two part
    ways, the deepest slot address that holds every address at which they differ, the construction each holds there;
    nothing for a path that holds the same construction there, or no difference (see the module docstring)."""
    return option_pairs([picked], ([other] for other in others))


def option_pairs(
    picked: Sequence[Sequence[tuple[str, str]]],
    others: Iterable[Sequence[Sequence[tuple[str, str]]]],
) -> tuple[tuple[str, str], ...]:
    """The (winner, loser) pairs of the option whose members' paths are ``picked`` against each other option's members'
    paths in ``others``, in their order, at most one per other option: of one member path of each, the two that part
    ways deepest (the parting address with the most names; of equals, the earliest picked member, then the earliest
    other member) give the pair, by ``pairs``'s rule (see the module docstring)."""
    found: list[tuple[str, str]] = []
    for other in others:
        best: tuple[int, str, dict[str, str], dict[str, str]] | None = None
        for mine in map(dict, picked):
            for theirs in map(dict, other):
                at = _parting(mine, theirs)
                if at is not None and (best is None or _depth(at) > best[0]):
                    best = (_depth(at), at, mine, theirs)
        if best is None:
            continue
        _, at, mine, theirs = best
        winner, loser = mine.get(at), theirs.get(at)
        if winner is not None and loser is not None and winner != loser:
            found.append((winner, loser))
    return tuple(found)


def _parting(mine: Mapping[str, str], theirs: Mapping[str, str]) -> str | None:
    """Where two paths (address -> construction) part ways: the deepest address that is, or holds, every address at
    which they differ; None when they do not differ."""
    differ = [a for a in {*mine, *theirs} if mine.get(a) != theirs.get(a)]
    return _common(differ) if differ else None


def _depth(address: str) -> int:
    """How many slot names ``address`` holds (the root's ``""``: none)."""
    return address.count("/") + 1 if address else 0


def _common(addresses: Iterable[str]) -> str:
    """The deepest address that is ``addresses``' own or an ancestor of each (``"s/h"`` and ``"s/d/h"``: ``"s"``)."""
    parts = [address.split("/") if address else [] for address in addresses]
    common: list[str] = []
    for names in zip(*parts, strict=False):
        if any(name != names[0] for name in names):
            break
        common.append(names[0])
    return "/".join(common)


def read_statement(reader: Reader, words: str, picker: Picker, grammar: str) -> Kept:
    """The argument kept for the statement ``words`` under the argument file ``grammar`` (its sha256), read on
    ``reader`` and picked by ``picker`` when the grammar has two readings to offer (see the module docstring). Raises
    what ``Reader.argument`` raises (``StaleGrammar``, ``EngineUnavailable``) and what the picker lets out."""
    readings, cut_short, first_left_out = reader.argument(words)
    if first_left_out:  # it would be left out again: kept as a cut-short read is
        return Kept(grammar, bare(words), "first", 0, (), None, (), cut_short=True)
    unasked: How = "first" if cut_short else "only"
    if not readings:
        return Kept(grammar, bare(words), unasked, 0, (), None, (), cut_short=cut_short)
    shown = menu(readings, words)
    first = _first(shown, words)
    if len(shown) == 1 or (len(shown) == 2 and shown[0][1][:1] == (0,)):
        return Kept(grammar, first, unasked, 0, (), None, (), cut_short=cut_short)
    options = [*(render(found) for found, _ in shown[:-1]), WHOLE]
    at = picker.pick(words, QUESTION, options)
    if at is None or not 0 <= at < len(shown):
        return Kept(
            grammar,
            first,
            "first",
            len(shown),
            (),
            None,
            (),
            cut_short=cut_short,
            failed=True,
        )

    def paths(members: Sequence[int]) -> list[SlotPath]:
        return [tuple(readings[m][1]) for m in members] or [WHOLE_PATH]

    chosen, members = shown[at]
    mine = paths(members)
    others = [paths(held) for k, (_, held) in enumerate(shown) if k != at]
    return Kept(
        grammar,
        chosen,
        "picked",
        len(shown),
        option_pairs(mine, others),
        members[:1] == (0,),
        mine[0],
        cut_short=cut_short,
    )


def folded(
    kept: Kept, families: Mapping[str, Family], rule: int = FOLD
) -> tuple[tuple[str, str], ...]:
    """The pairs the pick ``kept`` folds into a grammar by ``rule`` (``FOLD`` by default; see the module docstring), the
    installed file's rows' families being ``families`` (``argument.families``): each of its recorded pairs, in order,
    but one whose loser the picked reading uses, which is folded as ``(winner, GENERATED)``: the winner gains one and
    nothing loses. Uses: by rule 3, a construction id of the picked reading's path, or a row of ``families`` whose
    family has the kind of a mark's or a relation's of the kept outline and a word that holds that one's, or is held
    by it, as whole words (``_whole_words``, lowercase: the same word, or "if" and "only if" either way, as the menu
    merges them); by rule 2, the path alone; by rule 1, nothing (the recorded pairs). A pick of "keep the statement
    whole" folds its pairs as recorded. ``ValueError`` for a rule outside ``FOLDS``."""
    if rule not in FOLDS:
        raise ValueError("no fold rule of that number")
    if rule == 1:
        return kept.pairs
    used = {cxn for _, cxn in kept.path}
    kinds = _families(kept.outline) if rule >= 3 else set[Family]()

    def spared(loser: str) -> bool:
        found = families.get(loser)
        return loser in used or (
            found is not None
            and any(
                kind == found[0]
                and (_whole_words(word, found[1]) or _whole_words(found[1], word))
                for kind, word in kinds
            )
        )

    return tuple(
        (winner, GENERATED) if spared(loser) else (winner, loser)
        for winner, loser in kept.pairs
    )


def _families(clause: Clause) -> set[Family]:
    """The (kind, word) of every mark and relation of ``clause``, at every depth, lowercased."""
    found = {(m.kind.lower(), m.word.lower()) for m in clause.marks}
    for relation in clause.relations:
        found.add((relation.kind.lower(), relation.word.lower()))
        found |= _families(relation.clause)
    return found


def choices(
    kept: Mapping[str, Kept],
    counting: AbstractSet[str],
    grammar: str,
    families: Mapping[str, Family],
) -> list[tuple[str, str]]:
    """The pairs every build folds: of every pick kept under the argument file ``grammar`` (``how`` ``"picked"``)
    whose key is in ``counting``, in the order of their keys, its pairs as ``folded`` gives them by ``FOLD``, that
    file's rows' families being ``families`` (a construction the picked reading itself uses does not lose, nor one of a
    family it uses; a pick of "keep the statement whole" folds as recorded)."""
    return [
        pair
        for key in sorted(kept)
        if key in counting
        and kept[key].grammar == grammar
        and kept[key].how == "picked"
        for pair in folded(kept[key], families)
    ]


def load(data_dir: Path) -> dict[str, Kept]:
    """The arguments kept under ``data_dir``: ``{}`` for a missing ``ARGUMENT`` (a first run), and ``{}`` with one
    WARNING naming the error's type (never the file's content) for a torn or unparseable one."""
    path = Path(data_dir) / ARGUMENT
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        log.warning(
            "argument: %s stands for nothing kept (%s)", ARGUMENT, type(exc).__name__
        )
        return {}
    try:
        raw: object = json.loads(text)
        if not isinstance(raw, dict):
            raise ValueError("the file holds no object")
        return {_key(key): _kept(value) for key, value in raw.items()}  # pyright: ignore[reportUnknownVariableType]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        log.warning(
            "argument: %s stands for nothing kept (%s)", ARGUMENT, type(exc).__name__
        )
        return {}


def save(data_dir: Path, kept: Mapping[str, Kept]) -> None:
    """Write ``kept`` as ``data_dir/argument.json``, whole and atomically, its keys sorted."""
    path = Path(data_dir) / ARGUMENT
    path.parent.mkdir(parents=True, exist_ok=True)
    held = {key: _dump(k) for key, k in sorted(kept.items())}
    write_atomically(path, json.dumps(held, ensure_ascii=False, indent=1) + "\n")


def _dump(kept: Kept) -> dict[str, Any]:
    return {
        "grammar": kept.grammar,
        "outline": to_json(kept.outline),
        "how": kept.how,
        "offered": kept.offered,
        "pairs": [list(pair) for pair in kept.pairs],
        "first": kept.first,
        "path": [list(step) for step in kept.path],
        "cut_short": kept.cut_short,
        "failed": kept.failed,
    }


def _key(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("a key is a string")
    return value


def _kept(raw: object) -> Kept:
    """The ``Kept`` ``_dump`` wrote; ``ValueError`` for anything else."""
    if not isinstance(raw, dict):
        raise ValueError("a kept argument is an object")
    held: dict[str, Any] = raw  # pyright: ignore[reportUnknownVariableType]
    grammar, how, offered, first = (
        held["grammar"],
        held["how"],
        held["offered"],
        held["first"],
    )
    flags = (held["cut_short"], held["failed"])
    if not isinstance(grammar, str) or how not in _HOWS:
        raise ValueError("a kept argument names its grammar and how it was chosen")
    if isinstance(offered, bool) or not isinstance(offered, int) or offered < 0:
        raise ValueError("offered is a count")
    if first is not None and not isinstance(first, bool):
        raise ValueError("first is a bool or null")
    if not all(isinstance(flag, bool) for flag in flags):
        raise ValueError("cut_short and failed are bools")
    return Kept(
        grammar,
        from_json(held["outline"]),
        how,
        offered,
        _two_strings(held["pairs"]),
        first,
        _two_strings(held["path"]),
        cut_short=flags[0],
        failed=flags[1],
    )


def _two_strings(raw: object) -> tuple[tuple[str, str], ...]:
    if not isinstance(raw, list):
        raise ValueError("a list of pairs of strings was expected")
    out: list[tuple[str, str]] = []
    for item in raw:  # pyright: ignore[reportUnknownVariableType]
        if (
            not isinstance(item, list)
            or len(item) != 2  # pyright: ignore[reportUnknownArgumentType]
            or not all(isinstance(s, str) for s in item)  # pyright: ignore[reportUnknownVariableType]
        ):
            raise ValueError("a pair of strings was expected")
        out.append((item[0], item[1]))  # pyright: ignore[reportUnknownArgumentType]
    return tuple(out)
