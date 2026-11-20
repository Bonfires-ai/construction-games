"""The conversion of a synthesised seed grid into the demo's seed (``scripts/convert_seed.py``), on an invented grid
over invented works, with the kernel's teach stood in for (the engine is not started here)."""

from __future__ import annotations

import importlib.util
import sys
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from construction_games.analysis.categories import (
    COMPETES,
    PHRASING_MALFORMED,
    PHRASING_REPEATS,
)
from construction_games.analysis.category_grammar import (
    REFUSED_BY_KERNEL,
    Category as Phrased,
    Kept,
)
from construction_games.seed.model import literal_problems, quote_sha256
from construction_games.seed.texts import SeedError

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "convert_seed.py"


def _load(path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


convert_seed = _load(SCRIPT)

GARDEN = "w-garden"
ORCHARD = "w-orchard"
TEXTS = {
    GARDEN: "The gardeners agreed that every bed should be tended by whoever passed it. "
    + "A path, they said, is a promise kept by many feet.",
    ORCHARD: "In the orchard the pickers shared every ladder and every basket they had made together.",
}
BEDS = "every bed should be tended by whoever passed it"
PATH = "A path, they said, is a promise kept by many feet"
LADDERS = "the pickers shared every ladder and every basket"
#: a quotation no work holds
NOWHERE = "every bed must be weeded by the oldest gardener"


def row(
    cid: str,
    state: str,
    under: str = "",
    sources: Sequence[tuple[str, str]] = ((GARDEN, BEDS),),
    says: Sequence[str] = (),
    **more: Any,
) -> dict[str, Any]:
    return {
        "id": cid,
        "topic": "decentralization",
        "state": state,
        "label": f"label of {cid}",
        "claim": f"the claim of {cid}",
        "under": under,
        "other_topic": more.pop("other_topic", ""),
        "sources": [
            {"work": work, "passage": "the first page", "quote": quote}
            for work, quote in sources
        ],
        "opposes": more.pop("opposes", []),
        "says": list(says),
        **more,
    }


GRID: dict[str, Any] = {
    "categories": [
        row(
            "decentralization.meaning.many-feet",
            "meaning",
            says=["Nobody owns the path."],
        ),
        row(
            "decentralization.position.shared-tending",
            "position",
            "decentralization.meaning.many-feet",
            sources=[(GARDEN, BEDS), (ORCHARD, LADDERS), (GARDEN, PATH)],
            says=["Everyone tends the beds.", "everyone tended the beds", "x" * 121],
            opposes=[
                {
                    "id": "decentralization.position.one-gardener",
                    "opposition": "inferred",
                }
            ],
        ),
        row(
            "decentralization.position.one-gardener",
            "position",
            says=["One gardener decides.", "everyone tends the beds"],
            opposes=[
                {
                    "id": "decentralization.position.shared-tending",
                    "opposition": "inferred",
                }
            ],
        ),
        row(
            "decentralization.reason.weeds-everywhere",
            "reason",
            "decentralization.position.one-gardener",
            sources=[(GARDEN, NOWHERE)],
            says=["The weeds win."],
        ),
        row(
            "decentralization.example.the-north-bed",
            "example",
            "decentralization.reason.weeds-everywhere",
            says=["The north bed went wild."],
        ),
        row(
            "decentralization.link.paths-and-chains",
            "link",
            "decentralization.position.shared-tending",
            other_topic="ethereum",
            says=["yes", "Paths are like chains."],
        ),
    ],
    "gaps": [{"topic": "ethereum", "state": "example", "note": "not read"}],
    "dropped": [],
}


def keep_all_but_yes(group: Sequence[Phrased]) -> Kept:
    """A stand-in for the kernel's teach: it refuses the base reply "yes" and teaches every other phrasing."""
    kept = {c.id: tuple(f for f in c.forms if f != "yes") for c in group}
    refused = sum(len(c.forms) - len(kept[c.id]) for c in group)
    return Kept(kept, {REFUSED_BY_KERNEL: refused} if refused else {})


def test_a_grid_converts_refusing_what_fails_and_what_hangs_from_it():
    conversion = convert_seed.convert(GRID, TEXTS, keep_all_but_yes)
    seed = conversion.seed
    ids = [c.id for c in seed.categories]
    assert ids == [
        "decentralization.meaning.many-feet",
        "decentralization.position.shared-tending",
        "decentralization.position.one-gardener",
        "decentralization.link.paths-and-chains",
    ]
    # the reason's quotation is in no work; its example then hangs under nothing that is kept
    assert conversion.refused == {
        "decentralization.reason.weeds-everywhere": (
            "category 'decentralization.reason.weeds-everywhere', source 1: the quotation is not found in the work "
            + "'w-garden'",
        ),
        "decentralization.example.the-north-bed": (
            "category 'decentralization.example.the-north-bed' hangs under "
            + "'decentralization.reason.weeds-everywhere', which is not a category",
        ),
    }
    shared = seed.categories[1]
    assert [(s.work, s.quote_sha256) for s in shared.sources] == [
        (GARDEN, quote_sha256(BEDS)),
        (ORCHARD, quote_sha256(LADDERS)),
        (GARDEN, quote_sha256(PATH)),
    ]
    assert (shared.opposes, shared.opposition) == (
        ("decentralization.position.one-gardener",),
        "inferred",
    )
    # the phrasings, through the guards and the stand-in kernel
    assert [c.says for c in seed.categories] == [
        ("Nobody owns the path",),
        ("Everyone tends the beds",),
        ("One gardener decides",),
        ("Paths are like chains",),
    ]
    assert conversion.skipped == {
        PHRASING_REPEATS: 1,
        PHRASING_MALFORMED: 1,
        COMPETES: 1,
        REFUSED_BY_KERNEL: 1,
    }
    assert conversion.unphrased == ()
    assert seed.forms == convert_seed.FORMS and seed.terms == ()
    assert seed.problems(TEXTS) == []


def test_a_category_left_with_no_phrasing_is_kept_and_listed():
    grid = {
        "categories": [
            row("decentralization.meaning.many-feet", "meaning", says=["yes"])
        ]
    }
    conversion = convert_seed.convert(grid, TEXTS, keep_all_but_yes)
    assert [c.id for c in conversion.seed.categories] == [
        "decentralization.meaning.many-feet"
    ]
    assert conversion.unphrased == ("decentralization.meaning.many-feet",)


def test_the_report_names_ids_and_never_a_quotation(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
):
    conversion = convert_seed.convert(GRID, TEXTS, keep_all_but_yes)
    convert_seed.report(conversion, tmp_path / "seed.json")
    printed = capsys.readouterr().out
    assert "decentralization.reason.weeds-everywhere" in printed
    assert "4 categories (decentralization 4)" in printed
    for c in GRID["categories"]:
        for source in c["sources"]:
            assert source["quote"] not in printed
        assert c["label"] not in printed and c["claim"] not in printed
        assert all(said not in printed for said in c["says"])


def test_opposition_values_that_differ_within_a_category_stop_the_conversion():
    two = row(
        "decentralization.position.one-gardener",
        "position",
        opposes=[
            {"id": "decentralization.position.a", "opposition": "inferred"},
            {"id": "decentralization.position.b", "opposition": "cited"},
        ],
    )
    with pytest.raises(SeedError, match="2 opposition values"):
        _ = convert_seed.convert({"categories": [two]}, TEXTS, keep_all_but_yes)


def test_an_opposition_value_that_is_neither_cited_nor_inferred_stops_the_conversion():
    """One value, but not one the model knows: the message names the allowed values, not a count."""
    odd = row(
        "decentralization.position.one-gardener",
        "position",
        opposes=[{"id": "decentralization.position.a", "opposition": "guessed"}],
    )
    with pytest.raises(SeedError) as raised:
        _ = convert_seed.convert({"categories": [odd]}, TEXTS, keep_all_but_yes)
    assert str(raised.value).endswith(
        "its opposition is not one of ['cited', 'inferred']"
    )
    assert "opposition values" not in str(raised.value)


def test_a_grid_missing_a_field_stops_the_conversion():
    broken = row("decentralization.meaning.many-feet", "meaning")
    del broken["under"]
    with pytest.raises(SeedError, match="'under'"):
        _ = convert_seed.convert({"categories": [broken]}, TEXTS, keep_all_but_yes)


def test_the_forms_carry_no_category_and_only_words_the_person_says():
    assert all(
        step.category is None for form in convert_seed.FORMS for step in form.steps
    )
    assert [p for form in convert_seed.FORMS for p in literal_problems(form)] == []
