"""A counted statement's argument, read, picked and kept (spec 2b at analysis, 2c, 2d).

``read_statement(reader, words, picker, grammar)`` reads one statement's words through the statement root
(``Reader.argument``: every reading, in the grammar's order), turns each into an outline (``outline.outline``) and keeps
one (``Kept``):

* the grammar's first alternative left out by the reader (``ArgumentReadings.first_left_out``: its walk refused, cut
  short or raised, also when every reading was): nothing is asked and the statement is kept bare, unpicked
  (``"first"``, ``failed``), so the next analysis reads it again; never ``"only"``;
* no reading, or one outline besides the bare one that is also the first reading's: that outline, kept with no
  question (``how`` ``"only"``; ``"first"`` when the search was cut short, since there may be readings it did not
  reach). Words the reader does not read (longer than ``reader.MAX_PLANNED``, a question, marks alone) have no
  reading, so they are kept bare (a known limit);
* otherwise one question to the picker (``codes.Picker``, so ``--picker`` chooses Jev or the chat model as for the
  codes): the statement's words, ``QUESTION``, and the menu (``menu``) as options, each outline as ``outline.render``
  gives it and the last ``WHOLE``. A pick keeps that option's outline (``"picked"``), whether the grammar's first
  reading was the one picked (``first``), the path of the earliest reading merged into the picked option, and the
  (winner, loser) pairs of 2d (``option_pairs``). No answer, or an index outside the menu, keeps the first reading's
  outline unpicked (``"first"``, ``failed``): no pair, and the next analysis asks again. Nothing else is put to the
  picker: no construction id, no score, no person.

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

``choices(kept, counting, grammar)`` are the pairs every build folds (``Grammar.entrench``): those of each pick under
the argument file's hash ``grammar`` whose key still counts, each as ``folded`` gives it. The fold's rule (spec 2d, "a
construction the picked reading itself uses does not lose", amended 2026-11-25 from the real run): a pair whose loser
is a construction the picked reading itself applies (one of the construction ids of ``Kept.path``) is folded as
``(winner, GENERATED)``, so the winner gains one and nobody loses (the store skips the generated filler's side, as it
does for a structured reading picked over keeping the statement whole); a loser the picked reading does not use loses
one. The pick then says where that construction goes, not that it is wrong: "because" outermost with "can" inside its
clause, picked over "can" over the whole, must not debit "can", or it sinks under the generated filler and the search
leaves its clause whole. A pick of "keep the statement whole" folds as recorded (its path is the bare reading's or
``WHOLE_PATH``, which holds no other construction): each other option's outermost construction loses. ``Kept.pairs``
stays the raw record (``option_pairs``): the rule is applied when the pairs are folded, so picks already kept fold by
it without asking the picker again. ``FOLD`` numbers the rule, so an analysis can tell pairs folded by another one.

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

from construction_games.argument import STATEMENT_ROOT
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
    "choices",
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
#: itself uses does not (spec 2d, amended 2026-11-25)
FOLD = 2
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
    the search was cut short; and whether the statement is to be read again next time (``failed``: a pick that got no
    answer, or the grammar's first alternative left out by the reader)."""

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
    outlines in the grammar's order, equal ones merged into one option whose members are every reading that gives it
    (the earliest first, and it stands for the option; a reading past the cap that gives a shown outline is a member
    too), at most ``MENU`` options in all, the last always ``bare(words)``, listed once, whose members are the bare
    readings (none when no reading is bare)."""
    whole = bare(words)
    shown: list[tuple[Clause, list[int]]] = []
    whole_at: list[int] = []
    for index, (steps, _path) in enumerate(readings):
        found = outline(words, steps)
        if found == whole:
            whole_at.append(index)
            continue
        held = next((members for o, members in shown if o == found), None)
        if held is not None:
            held.append(index)
        elif len(shown) < MENU - 1:
            shown.append((found, [index]))
    return [(o, tuple(members)) for o, members in (*shown, (whole, whole_at))]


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
    if first_left_out:
        return Kept(
            grammar,
            bare(words),
            "first",
            0,
            (),
            None,
            (),
            cut_short=cut_short,
            failed=True,
        )
    unasked: How = "first" if cut_short else "only"
    if not readings:
        return Kept(grammar, bare(words), unasked, 0, (), None, (), cut_short=cut_short)
    first = outline(words, readings[0][0])
    shown = menu(readings, words)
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


def folded(kept: Kept) -> tuple[tuple[str, str], ...]:
    """The pairs the pick ``kept`` folds into a grammar (rule ``FOLD``, see the module docstring): each of its recorded
    pairs, in order, but one whose loser is among the construction ids of the picked reading's path, which is folded as
    ``(winner, GENERATED)``: the winner gains one and nothing loses. A pick of "keep the statement whole" (its path
    the bare reading's or ``WHOLE_PATH``) folds its pairs as recorded."""
    used = {cxn for _, cxn in kept.path}
    return tuple(
        (winner, GENERATED) if loser in used else (winner, loser)
        for winner, loser in kept.pairs
    )


def choices(
    kept: Mapping[str, Kept], counting: AbstractSet[str], grammar: str
) -> list[tuple[str, str]]:
    """The pairs every build folds: of every pick kept under the argument file ``grammar`` (``how`` ``"picked"``)
    whose key is in ``counting``, in the order of their keys, its pairs as ``folded`` gives them (a construction the
    picked reading itself uses does not lose; a pick of "keep the statement whole" folds as recorded)."""
    return [
        pair
        for key in sorted(kept)
        if key in counting
        and kept[key].grammar == grammar
        and kept[key].how == "picked"
        for pair in folded(kept[key])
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
