"""The demo's seed as shipped (``seed.model.SEED_FILE``, written by ``scripts/convert_seed.py`` from the synthesised
grid): it loads clean with the grid's 172 categories, its forms are generic, its phrasings are the guards' fixed point,
and (``needs_works``) every quotation checks against the pinned works. On the engine (``needs_fcg``): every form is
taught and reads the sentences it is for, every phrasing is taught in its category grammar, and an interview reaches
the table through a seed category. The seed's strings derive from published texts: no test prints one or carries one
in its name; the sentences read are invented around phrasings read from the file at run time."""

from __future__ import annotations

import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from construction_games.analysis.categories import (
    categorise,
    seed_categories,
    seed_phrasings,
)
from construction_games.analysis.category_grammar import Category as Phrased
from construction_games.analysis.category_grammar import Kept, build_categories
from construction_games.interview.reader import ASKED_ABOUT, SLOT, Reader
from construction_games.interview.schema import TOOL_STATE
from construction_games.seed.model import (
    MAX_PASSAGE,
    SEED_FILE,
    literal_problems,
    load_seed,
    quote_sha256,
    structural_problems,
)
from construction_games.seed.texts import MAX_QUOTE, load_bibliography, load_text
from tests.seed.test_texts import needs_works, skip_without_works

REPO_ROOT = Path(__file__).resolve().parents[2]
SEED = load_seed(SEED_FILE)
GRID = {"ethereum": 49, "decentralization": 67, "cosmolocalism": 56}


def test_the_shipped_seed_loads_clean_with_the_grid():
    assert len(SEED.categories) == 172
    assert Counter(c.topic for c in SEED.categories) == GRID
    assert structural_problems(SEED) == []
    assert SEED.terms == ()
    for c in SEED.categories:
        assert c.sources, c.id
        for s in c.sources:
            assert len(s.quote) <= MAX_QUOTE, c.id
            assert s.quote_sha256 == quote_sha256(s.quote), c.id
            assert len(s.passage) <= MAX_PASSAGE, c.id
    # with no texts, the only problem of each source is that its work is not among them: the tree, the links, the
    # oppositions and the caps all hold
    problems = SEED.problems({})
    assert len(problems) == sum(len(c.sources) for c in SEED.categories)
    assert all("is not among the texts" in p for p in problems)


def test_several_categories_cite_more_than_one_work():
    assert sum(len({s.work for s in c.sources}) > 1 for c in SEED.categories) == 21


def test_every_shipped_form_is_generic():
    """No form carries a category; no step has a literal but the reader's ``ASKED_ABOUT``, and none that is not words
    of its text; every state has forms, a link's only main forms (its tool takes ``to``)."""
    assert SEED.forms
    for form in SEED.forms:
        assert literal_problems(form) == [], form.text
        for step in form.steps:
            assert step.category is None, form.text
            assert all(
                value == ASKED_ABOUT or value.startswith("{")
                for value in step.args.values()
            ), form.text
    states = Counter(TOOL_STATE[form.steps[0].tool] for form in SEED.forms)
    assert set(states) == set(TOOL_STATE.values())
    assert all(
        form.answers is None for form in SEED.forms if form.steps[0].tool == "link"
    )


def test_the_shipped_forms_are_the_conversions():
    """The file is current with the script: its forms are ``FORMS``, in order (a change to them needs a re-run)."""
    from tests.seed.test_convert import convert_seed

    assert SEED.forms == convert_seed.FORMS


def test_the_shipped_phrasings_are_the_guards_fixed_point():
    """The file holds the phrasings the conversion kept: through the guards again, every one is kept as it is and
    nothing is skipped; the category store's root carries them, ``source`` seed."""
    assert seed_phrasings(SEED) == Kept({c.id: c.says for c in SEED.categories}, {})
    root = seed_categories(SEED)
    assert [(c.id, c.forms, c.source) for c in root.categories] == [
        (c.id, c.says, "seed") for c in SEED.categories
    ]


def test_no_shipped_category_is_left_without_a_phrasing():
    assert [c.id for c in SEED.categories if not c.says] == []


def test_the_demos_path_does_not_load_the_superseded_proposer():
    probe = (
        "import sys, construction_games.interview.chat, construction_games.seed.build, "
        + "construction_games.growth.batch, construction_games.analysis.findings; "
        + "print('construction_games.seed.propose' in sys.modules)"
    )
    done = subprocess.run(
        [sys.executable, "-c", probe],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        check=True,
    )
    assert done.stdout.strip() == "False"


@needs_works
@skip_without_works
def test_every_shipped_quotation_checks_against_the_pinned_works():
    texts = {work.id: load_text(work) for work in load_bibliography()}
    assert SEED.problems(texts) == []


# -- on the engine ---------------------------------------------------------------------------------------------------


def _effects(
    reader: Reader, sentence: str, asked: tuple[str, str] | None = None
) -> list[tuple[str, str, str]]:
    return [
        (e.tool, e.about, e.text)
        for r in reader.read(sentence, asked=asked)
        for e in r.effects
    ]


#: (an invented sentence, what was asked, the effects it reads to): one or more per form, and the "I think" forms
READS: list[tuple[str, tuple[str, str] | None, list[tuple[str, str, str]]]] = [
    (
        "decentralization means nobody is in charge.",
        None,
        [("mean", "decentralization", "nobody is in charge")],
    ),
    (
        "ethereum is about who holds the keys.",
        None,
        [("mean", "ethereum", "who holds the keys")],
    ),
    (
        "it means shared control.",
        ("meaning", "decentralization"),
        [("mean", "decentralization", "shared control")],
    ),
    ("ethereum should stay simple.", None, [("hold", "ethereum", "stay simple")]),
    ("the base layer has to stay small.", None, [("hold", "base layer", "stay small")]),
    ("ethereum is too expensive.", None, [("hold", "ethereum", "expensive")]),
    (
        "I think ethereum should stay simple.",
        None,
        [("hold", "ethereum", "stay simple")],
    ),
    (
        "I think the base layer has to stay small.",
        None,
        [("hold", "base layer", "stay small")],
    ),
    ("I think ethereum is too expensive.", None, [("hold", "ethereum", "expensive")]),
    (
        "ethereum is good because nobody owns it.",
        None,
        [("ground", "ethereum", "nobody owns it")],
    ),
    (
        "because nobody owns it.",
        ("reason", "ethereum"),
        [("ground", "ethereum", "nobody owns it")],
    ),
    (
        "the reason is that nobody owns it.",
        ("reason", "ethereum"),
        [("ground", "ethereum", "that nobody owns it")],
    ),
    (
        "the problem with ethereum is that the fees are high.",
        None,
        [("object", "ethereum", "the fees are high")],
    ),
    (
        "the problem is that the fees are high.",
        ("objection", "ethereum"),
        [("object", "ethereum", "that the fees are high")],
    ),
    (
        "but the fees are high.",
        ("objection", "ethereum"),
        [("object", "ethereum", "the fees are high")],
    ),
    (
        "decentralization only works if people care.",
        None,
        [("qualify", "decentralization", "people care")],
    ),
    (
        "only if people care.",
        ("condition", "decentralization"),
        [("qualify", "decentralization", "people care")],
    ),
    (
        "as long as the code is open.",
        ("condition", "decentralization"),
        [("qualify", "decentralization", "the code is open")],
    ),
    (
        "for example my bank froze my account.",
        ("example", "the fees"),
        [("exemplify", "the fees", "my bank froze my account")],
    ),
    (
        "for example, my bank froze my account.",
        ("example", "the fees"),
        [("exemplify", "the fees", "my bank froze my account")],
    ),
    (
        "for instance uniswap.",
        ("example", "the fees"),
        [("exemplify", "the fees", "uniswap")],
    ),
    (
        "for instance, uniswap.",
        ("example", "the fees"),
        [("exemplify", "the fees", "uniswap")],
    ),
    (
        "ethereum is tied to decentralization.",
        None,
        [("link", "ethereum", "decentralization")],
    ),
    (
        "cosmolocalism goes hand in hand with decentralization.",
        None,
        [("link", "cosmolocalism", "decentralization")],
    ),
    # limits pinned, for the live run: an opener other than "I think" lands in about; an answer form is read only
    # when its state was asked
    (
        "but ethereum should stay simple.",
        None,
        [("hold", "but ethereum", "stay simple")],
    ),
    (
        "honestly ethereum should stay simple.",
        None,
        [("hold", "honestly ethereum", "stay simple")],
    ),
    (
        "I think that ethereum should stay simple.",
        None,
        [("hold", "that ethereum", "stay simple")],
    ),
    ("because nobody owns it.", None, []),
    # and of two forms whose literals a sentence holds, the one with more literal characters reads it: a meaning that
    # holds "should" reads as a position
    (
        "decentralization means people should decide.",
        None,
        [("hold", "decentralization means people", "decide")],
    ),
]


def _plain(phrasing: str) -> bool:
    """Whether no main form's literal words occur in ``phrasing`` (whole words, case aside): then, inside
    "<topic> means <phrasing>.", only the meaning form reads the sentence (see the last row of ``READS``)."""
    for form in SEED.forms:
        if form.answers is not None:
            continue
        for literal in SLOT.split(form.text)[::3]:
            words = literal.split()
            run = r"(?<![^\W_])" + r"\s+".join(map(re.escape, words)) + r"(?![^\W_])"
            if words and re.search(run, phrasing, re.IGNORECASE):
                return False
    return True


@pytest.mark.needs_fcg
def test_every_shipped_form_is_taught_and_reads_what_it_is_for(interview_engine: Any):
    from construction_games.seed.build import build_grammar

    grammar = build_grammar(SEED, interview_engine)
    assert grammar.refused == []
    assert sorted(grammar.forms) == sorted(form.text for form in SEED.forms)
    reader = grammar.reader()
    try:
        found = [
            (sentence, asked, _effects(reader, sentence, asked))
            for sentence, asked, _ in READS
        ]
    finally:
        reader.close()
    assert found == READS


@pytest.mark.needs_fcg
def test_every_shipped_phrasing_is_taught_in_its_category_grammar(
    interview_engine: Any,
):
    """Each topic and state's categories of the store's root, built as a batch builds them: nothing refused, and each
    category's first phrasing reads as that category."""
    groups: dict[tuple[str, str], list[Phrased]] = {}
    for category in seed_categories(SEED).categories:
        groups.setdefault((category.topic, category.state), []).append(category)
    assert len(groups) == 21
    for group in groups.values():
        grammar = build_categories(group, interview_engine)
        assert grammar.refused == {}
        reader = grammar.reader()
        try:
            read = {c.id: getattr(reader.read(c.forms[0]), "id", None) for c in group}
        finally:
            reader.close()
        assert read == {c.id: c.id for c in group}


@pytest.mark.needs_fcg
def test_an_interview_on_the_shipped_seed_reaches_the_table(
    interview_engine: Any, tmp_path: Path
):
    """The whole path on the shipped seed: a turn read by a seed form, the session replayed, its fill categorised by
    the category grammar built from the store's root, and the table: the person holds the seed category's cell."""
    from construction_games.analysis.table import build_table, sessions_of
    from construction_games.growth.replay import cached, replay, sessions
    from construction_games.seed.build import build_grammar
    from tests.growth.test_batch import TOPIC, a_log, said

    [meaning] = [
        c
        for c in SEED.categories
        if (c.topic, c.state) == (TOPIC, "meaning") and _plain(c.says[0])
    ][:1]
    log = a_log(tmp_path, said("s-1", "p-1", 1, f"{TOPIC} means {meaning.says[0]}."))
    grammar = build_grammar(SEED, interview_engine)
    reader = grammar.reader()
    try:
        read = cached(reader.read)
        replays = {sid: replay(events, read) for sid, events in sessions(log).items()}
    finally:
        reader.close()
    group = [
        c
        for c in seed_categories(SEED).categories
        if (c.topic, c.state) == (TOPIC, "meaning")
    ]
    categories = build_categories(group, interview_engine).reader()
    try:
        table = build_table(
            sessions_of(replays),
            lambda fill, topic: categorise(fill, topic, grammar, categories),
        )
    finally:
        categories.close()
    assert table.cells[("p-1", (TOPIC, "meaning", meaning.id))] == "holds"
