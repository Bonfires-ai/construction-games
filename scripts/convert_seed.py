#!/usr/bin/env python3
"""Convert the synthesised seed grid (the merge of the readers' whole-work readings) into the demo's seed,
``src/construction_games/seed/seed.json`` (``seed.model.SEED_FILE``), so the conversion is re-run whenever the grid is
edited:

    python scripts/convert_seed.py MERGED.json [--out PATH]

The grid is a JSON object whose ``categories`` each carry ``id`` (``topic.state.slug``), ``topic``, ``state``,
``label``, ``claim``, ``under``, ``other_topic``, ``sources`` (``[{work, passage, quote}]``), ``opposes``
(``[{id, opposition}]``) and ``says``; its other keys (the merge's gaps and drops) are not read. Its strings derive from
published texts: they are data, and no quotation is ever printed.

What it does, in order (``convert``):

1. Each category becomes a ``seed.model.Category``, its id unchanged (no id rule refuses the dots), each quotation's
   sha256 computed (``model.quote_sha256``). A category whose ``opposes`` entries carry two opposition values stops
   the conversion (the model keeps one per category).
2. ``Seed.problems`` against the works' texts (the bibliography's, sha-pinned: ``texts.load_text``): a category with a
   problem is refused, and printed with the problem sentences (ids and fixed sentences, never a quotation); refusing
   one can leave another's ``under`` or ``opposes`` naming nothing, so this runs until nothing more is refused.
3. ``FORMS``: the generic capture forms, the same in every conversion and mined from no work. None carries a
   category, and every literal of theirs is words of their text (``model.literal_problems``); either failing stops the
   conversion.
4. The phrasings: each category's ``says`` through the guards a proposed phrasing takes
   (``analysis.categories.seed_phrasings``), then the kernel's teach, one phrasing at a time, per topic and state
   (``analysis.category_grammar.teachable``, on the runtime engine, port 9771). A phrasing a guard or the kernel
   refuses is skipped and counted, never forced; the categories left with no phrasing are listed.
5. The seed (the kept categories, their ``says`` the phrasings kept, as taught; ``FORMS``; no terms) is written with
   ``model.dump_seed``, after ``structural_problems`` finds nothing.

Every path runs the small spaCy parser (``MK_TURN_SPACY_MODEL=en_core_web_sm``, as the chat pins it), with the Hugging
Face hub offline. No model or network call is made. Exit codes: 0 written; 2 the grid, the works or the forms are not
usable (nothing written); 1 the engine did not start.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal, cast

from construction_games.analysis.categories import seed_phrasings
from construction_games.analysis.category_grammar import Category as Phrased
from construction_games.analysis.category_grammar import Kept
from construction_games.interview.reader import ASKED_ABOUT
from construction_games.seed.model import (
    OPPOSITIONS,
    SEED_FILE,
    Category,
    Form,
    Seed,
    Source,
    Step,
    dump_seed,
    literal_problems,
    quote_sha256,
    structural_problems,
)
from construction_games.seed.texts import SeedError, load_bibliography, load_text

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = REPO_ROOT / ".tools" / "mk-data"
PORT = 9771
#: what teaches a topic and state's categories and keeps the phrasings the kernel takes (``teachable`` on the engine)
Teach = Callable[[Sequence[Phrased]], Kept]


def _main(text: str, tool: str) -> Form:
    """A main form: its tool about the form's ``{X}``, its text the form's ``{Y}``."""
    return Form(text, (Step(tool, {"about": "{X}", "text": "{Y}"}),))


def _answer(text: str, tool: str, state: str) -> Form:
    """An answer form for ``state``: read only when it was asked, about what was asked, its text the form's ``{Y}``."""
    return Form(
        text, (Step(tool, {"about": ASKED_ABOUT, "text": "{Y}"}),), answers=state
    )


def _link(text: str) -> Form:
    """A link form: about the form's ``{X}``, its text and its target the form's ``{Y}`` (a thing: an np slot)."""
    return Form(text, (Step("link", {"about": "{X}", "text": "{Y}", "to": "{Y}"}),))


#: the generic capture forms: the plain ways a person gives each state, a clause slot where a sentence fills it and an
#: np slot where a thing does. No form carries a category (the bibliography's categories are reached through their
#: phrasings, ``analysis.categories``), and no step has a literal but the reader's ``ASKED_ABOUT``. Kept as the engine
#: probes of S1 left them: "{X} matters because …" and "like when …" never read (a tagger case), a comma after "for
#: example" or "for instance" stays in a slot without its own form, and "I think" before ``{X}`` lands in ``about``
#: without the forms that write it.
FORMS: tuple[Form, ...] = (
    _main("{X} means {Y:clause}", "mean"),
    _main("{X} is about {Y:clause}", "mean"),
    _answer("it means {Y:clause}", "mean", "meaning"),
    _main("{X} should {Y:clause}", "hold"),
    _main("{X} has to {Y:clause}", "hold"),
    _main("{X} is too {Y}", "hold"),
    _main("I think {X} should {Y:clause}", "hold"),
    _main("I think {X} has to {Y:clause}", "hold"),
    _main("I think {X} is too {Y}", "hold"),
    _main("{X} is good because {Y:clause}", "ground"),
    _answer("because {Y:clause}", "ground", "reason"),
    _answer("the reason is {Y:clause}", "ground", "reason"),
    _main("the problem with {X} is that {Y:clause}", "object"),
    _answer("the problem is {Y:clause}", "object", "objection"),
    _answer("but {Y:clause}", "object", "objection"),
    _main("{X} only works if {Y:clause}", "qualify"),
    _answer("only if {Y:clause}", "qualify", "condition"),
    _answer("as long as {Y:clause}", "qualify", "condition"),
    _answer("for example {Y:clause}", "exemplify", "example"),
    _answer("for example, {Y:clause}", "exemplify", "example"),
    _answer("for instance {Y:clause}", "exemplify", "example"),
    _answer("for instance, {Y:clause}", "exemplify", "example"),
    _link("{X} is tied to {Y}"),
    _link("{X} goes hand in hand with {Y}"),
)


@dataclass(frozen=True)
class Conversion:
    """What ``convert`` made: the seed to write, the categories refused with their problem sentences (by id, in the
    grid's order), the phrasings skipped by fixed reason (the guards' and the kernel's), and the ids of the categories
    kept with no phrasing."""

    seed: Seed
    refused: dict[str, tuple[str, ...]]
    skipped: dict[str, int]
    unphrased: tuple[str, ...]


def _object(value: object, where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise SeedError(f"{where} is not a JSON object")
    return cast(dict[str, Any], value)


def _text(row: Mapping[str, Any], key: str, where: str) -> str:
    value = row.get(key)
    if not isinstance(value, str):
        raise SeedError(f"{where}: {key!r} is missing or not a string")
    return value


def _list(row: Mapping[str, Any], key: str, where: str) -> list[object]:
    value = row.get(key)
    if not isinstance(value, list):
        raise SeedError(f"{where}: {key!r} is missing or not a list")
    return cast(list[object], value)


def _category(value: object, where: str) -> Category:
    """One grid category as a seed category (step 1). ``SeedError`` names the field, never its content."""
    row = _object(value, where)
    sources: list[Source] = []
    for n, item in enumerate(_list(row, "sources", where), start=1):
        source = _object(item, f"{where}, source {n}")
        quote = _text(source, "quote", f"{where}, source {n}")
        sources.append(
            Source(
                work=_text(source, "work", f"{where}, source {n}"),
                passage=_text(source, "passage", f"{where}, source {n}"),
                quote=quote,
                quote_sha256=quote_sha256(quote),
            )
        )
    opposes: list[str] = []
    marks: set[str] = set()
    for n, item in enumerate(_list(row, "opposes", where), start=1):
        pair = _object(item, f"{where}, opposes {n}")
        opposes.append(_text(pair, "id", f"{where}, opposes {n}"))
        marks.add(_text(pair, "opposition", f"{where}, opposes {n}"))
    if len(marks) > 1 or not marks <= set(OPPOSITIONS):
        raise SeedError(
            f"{where}: its opposes carry {len(marks)} opposition values; a category has one of {list(OPPOSITIONS)}"
        )
    says = _list(row, "says", where)
    if not all(isinstance(phrasing, str) for phrasing in says):
        raise SeedError(f"{where}: 'says' is not a list of strings")
    return Category(
        id=_text(row, "id", where),
        topic=_text(row, "topic", where),
        state=_text(row, "state", where),
        label=_text(row, "label", where),
        claim=_text(row, "claim", where),
        sources=tuple(sources),
        says=tuple(cast(list[str], says)),
        under=_text(row, "under", where),
        other_topic=_text(row, "other_topic", where),
        opposes=tuple(opposes),
        opposition=cast(Literal["cited", "inferred"], marks.pop()) if marks else None,
    )


def categories_of(grid: object) -> list[Category]:
    """The grid's categories as seed categories, in its order (step 1)."""
    rows = _list(_object(grid, "the grid"), "categories", "the grid")
    return [_category(row, f"categories[{n}]") for n, row in enumerate(rows)]


def _refused(
    categories: Sequence[Category], texts: Mapping[str, str]
) -> tuple[list[Category], dict[str, tuple[str, ...]]]:
    """Step 2: the categories ``Seed.problems`` finds nothing against, and the refused ones with their problem
    sentences, run until nothing more is refused. A problem that names no category (a duplicate id) stops it."""
    kept = list(categories)
    refused: dict[str, tuple[str, ...]] = {}
    while True:
        problems = Seed(tuple(kept), (), ()).problems(texts)
        found: dict[str, tuple[str, ...]] = {}
        for c in kept:
            mine = tuple(p for p in problems if p.startswith(f"category {c.id!r}"))
            if mine:
                found[c.id] = mine
        loose = [p for p in problems if not any(p in mine for mine in found.values())]
        if loose:
            raise SeedError(f"the grid cannot be converted: {'; '.join(loose)}")
        if not found:
            return kept, refused
        refused |= found
        kept = [c for c in kept if c.id not in found]


def _form_problems() -> list[str]:
    """Step 3: what keeps ``FORMS`` from shipping: a step with a category, a literal that is not words of its text."""
    out = [
        f"form {form.text!r} carries a category"
        for form in FORMS
        if any(step.category is not None for step in form.steps)
    ]
    return out + [p for form in FORMS for p in literal_problems(form)]


def convert(grid: object, texts: Mapping[str, str], teach: Teach) -> Conversion:
    """The demo's seed from ``grid`` (see the module docstring): ``texts`` maps each work id to its text, ``teach``
    keeps the phrasings the kernel teaches of one topic and state's categories. ``SeedError`` when the grid or the forms
    cannot be converted."""
    problems = _form_problems()
    if problems:
        raise SeedError(f"the forms cannot ship: {'; '.join(problems)}")
    kept, refused = _refused(categories_of(grid), texts)
    guarded = seed_phrasings(Seed(tuple(kept), (), ()))
    skipped: Counter[str] = Counter(guarded.skipped)
    groups: dict[tuple[str, str], list[Phrased]] = {}
    for c in kept:
        groups.setdefault((c.topic, c.state), []).append(
            Phrased(
                c.id, c.label, c.state, c.topic, guarded.phrasings[c.id], "seed", ""
            )
        )
    taught: dict[str, tuple[str, ...]] = {}
    for group in groups.values():
        found = teach(group)
        skipped.update(found.skipped)
        taught |= found.phrasings
    final = tuple(replace(c, says=taught[c.id]) for c in kept)
    seed = Seed(final, FORMS, ())
    problems = structural_problems(seed)
    if problems:
        raise SeedError(f"the seed cannot be built: {'; '.join(problems)}")
    unphrased = tuple(c.id for c in final if not c.says)
    return Conversion(seed, refused, dict(skipped), unphrased)


def report(conversion: Conversion, out: Path) -> None:
    """Print what was written, refused and skipped: ids, counts and fixed sentences, never a quotation, label, claim
    or phrasing."""
    seed = conversion.seed
    by_topic = Counter(c.topic for c in seed.categories)
    print(
        f"wrote {out}: {len(seed.categories)} categories ("
        + ", ".join(f"{topic} {n}" for topic, n in sorted(by_topic.items()))
        + f"), {len(seed.forms)} forms, "
        + f"{sum(len(c.says) for c in seed.categories)} phrasings"
    )
    print(f"refused: {len(conversion.refused)}")
    for cid, problems in conversion.refused.items():
        for problem in problems:
            print(f"  {cid}: {problem}")
    print(f"phrasings skipped: {sum(conversion.skipped.values())}")
    for reason, n in sorted(conversion.skipped.items()):
        print(f"  {n:>4}  {reason}")
    print(f"categories with no phrasing: {len(conversion.unphrased)}")
    for cid in conversion.unphrased:
        print(f"  {cid}")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python scripts/convert_seed.py",
        description="Convert the synthesised seed grid into the demo's seed file.",
    )
    _ = parser.add_argument("grid", type=Path, help="the merged grid (JSON)")
    _ = parser.add_argument(
        "--out",
        type=Path,
        default=SEED_FILE,
        help=f"where to write (default {SEED_FILE})",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    grid_path, out = cast(Path, args.grid), cast(Path, args.out)
    _ = os.environ.setdefault("MK_TURN_SPACY_MODEL", "en_core_web_sm")
    _ = os.environ.setdefault("HF_HUB_OFFLINE", "1")
    try:
        grid = cast(object, json.loads(grid_path.read_text(encoding="utf-8")))
        texts = {work.id: load_text(work) for work in load_bibliography()}
    except (
        OSError,
        ValueError,
    ) as exc:  # SeedError and JSON errors are ValueErrors; none quotes the grid
        print(f"the grid or the works were not read: {exc}", file=sys.stderr)
        return 2
    from memory_kernel.runtime.engine import RuntimeEngine, RuntimeEngineError

    from construction_games.analysis.category_grammar import teachable

    engine = RuntimeEngine(
        PORT, DATA_DIR, out=Path(tempfile.mkdtemp(prefix="convert-seed-"))
    )
    try:
        try:
            engine.start()
        except RuntimeEngineError as exc:
            print(
                f"the runtime engine did not start: {type(exc).__name__}",
                file=sys.stderr,
            )
            return 1
        try:
            conversion = convert(grid, texts, lambda group: teachable(group, engine))
        except SeedError as exc:
            print(f"the seed was not converted: {exc}", file=sys.stderr)
            return 2
    finally:
        _ = engine.stop()  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    dump_seed(conversion.seed, out)
    report(conversion, out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
