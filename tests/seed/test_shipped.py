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
from construction_games.interview.reader import ASKED_ABOUT, Reader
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
    of its text. Every form is an answer form (read only when its own state was asked: the only forms that file no
    ordinary sentence under another state, ``ORDINARY``), so positions and links have none: the agent reads them."""
    assert SEED.forms
    for form in SEED.forms:
        assert literal_problems(form) == [], form.text
        assert form.answers == TOOL_STATE[form.steps[0].tool], form.text
        for step in form.steps:
            assert step.category is None, form.text
            assert all(
                value == ASKED_ABOUT or value.startswith("{")
                for value in step.args.values()
            ), form.text
    states = Counter(form.answers for form in SEED.forms)
    assert set(states) == set(TOOL_STATE.values()) - {"position", "link"}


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


#: (an invented sentence, what was asked, the effects it reads to): one or more per form, then the limits pinned
READS: list[tuple[str, tuple[str, str] | None, list[tuple[str, str, str]]]] = [
    (
        "it means shared control.",
        ("meaning", "decentralization"),
        [("mean", "decentralization", "shared control")],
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
        "the problem is that the fees are high.",
        ("objection", "ethereum"),
        [("object", "ethereum", "that the fees are high")],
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
    # limits pinned, for the live run: an opener before an answer form leaves the sentence unread; an answer form is
    # read only when its own state was asked; a sentence with no answer form's opening is unread, whatever it says
    # (no main form ships, so an opener can no longer land in about); a sentence opening with "No" peels off a reply
    ("Well, because nobody owns it.", ("reason", "ethereum"), []),
    ("Sure, but the fees are high.", ("objection", "ethereum"), []),
    ("Mainly because it's cheaper.", ("reason", "ethereum"), []),
    ("because nobody owns it.", None, []),
    ("because nobody owns it.", ("objection", "ethereum"), []),
    ("it means shared control.", ("reason", "ethereum"), []),
    ("decentralization means nobody is in charge.", None, []),
    ("To me, decentralization means power is spread out.", None, []),
    ("Ethereum should stay simple.", None, []),
    ("No company should run ethereum.", None, []),
]

#: a negation in what a person said: a reading of a negated sentence must keep it in the text it records
_NEGATION = re.compile(
    r"\b(?:no|not|never|nobody|nothing|none|neither|nor|cannot)\b|n't", re.IGNORECASE
)
D, E, C = "decentralization", "ethereum", "cosmolocalism"
#: ordinary interview sentences (invented; the S1 review's probe sentences and more), each with what was asked, the
#: state a person saying it means, and whether it is negated. A shipped form may leave any of them unread; it may never
#: read one under another state, nor record a negated one without its negation.
ORDINARY: list[tuple[str, tuple[str, str] | None, str, bool]] = [
    # meanings
    ("decentralization means nobody is in charge.", None, "meaning", True),
    ("Decentralization means that power is spread out.", None, "meaning", False),
    ("To me, decentralization means power is spread out.", None, "meaning", False),
    ("For me decentralization is about who holds the keys.", None, "meaning", False),
    ("It means nobody can shut it down.", ("meaning", D), "meaning", True),
    ("Ethereum means different things to different people.", None, "meaning", False),
    ("I think decentralization means nobody is in charge.", None, "meaning", True),
    (
        "decentralization means people should decide for themselves.",
        None,
        "meaning",
        False,
    ),
    (
        "cosmolocalism means you share designs globally and build locally.",
        None,
        "meaning",
        False,
    ),
    (
        "Well, cosmolocalism is about local production with global knowledge.",
        None,
        "meaning",
        False,
    ),
    ("it's about who holds the keys.", ("meaning", E), "meaning", False),
    (
        "Basically it means communities run their own stuff.",
        ("meaning", C),
        "meaning",
        False,
    ),
    (
        "decentralization means no single company has to be trusted.",
        None,
        "meaning",
        True,
    ),
    ("ethereum is a world computer.", ("meaning", E), "meaning", False),
    ("decentralization means that no one should be in charge.", None, "meaning", True),
    ("ethereum means anyone should be able to build on it.", None, "meaning", False),
    (
        "cosmolocalism means production should happen close to home.",
        None,
        "meaning",
        False,
    ),
    (
        "decentralization means power should be spread out.",
        ("meaning", D),
        "meaning",
        False,
    ),
    ("decentralization means power should be spread out.", None, "meaning", False),
    ("decentralization means no one is too powerful.", None, "meaning", True),
    ("ethereum means a ledger that is too hard to censor.", None, "meaning", False),
    ("decentralization means nobody has to ask permission.", None, "meaning", True),
    (
        "cosmolocalism means communities have to make their own things.",
        None,
        "meaning",
        False,
    ),
    (
        "decentralization means a network that only works if many people run it.",
        None,
        "meaning",
        False,
    ),
    ("ethereum means money that works because of math.", None, "meaning", False),
    ("decentralization is about how power should be shared.", None, "meaning", False),
    ("it means nobody should own the network.", ("meaning", D), "meaning", True),
    ("No one can shut it down.", ("meaning", D), "meaning", True),
    ("decentralization means no one can shut it down.", None, "meaning", True),
    # positions
    ("Ethereum should stay simple.", None, "position", False),
    ("I think ethereum should focus on the base layer.", None, "position", False),
    ("I believe ethereum should stay neutral.", None, "position", False),
    ("Honestly, ethereum is too expensive for normal people.", None, "position", False),
    ("We should keep the base layer small.", None, "position", False),
    ("Decentralization has to come first.", None, "position", False),
    ("I don't think ethereum should change much.", None, "position", True),
    ("ethereum shouldn't change much.", None, "position", True),
    ("ethereum should not change much.", None, "position", True),
    ("Ethereum must stay neutral.", None, "position", False),
    ("Ethereum needs to scale.", None, "position", False),
    ("Ethereum's too slow.", None, "position", False),
    ("Decentralization is too often just marketing.", None, "position", False),
    ("It should be cheaper.", None, "position", False),
    (
        "Ethereum should stay simple because complexity breeds bugs.",
        None,
        "position",
        False,
    ),
    ("I think that cosmolocalism should start with food.", None, "position", False),
    ("Communities should run their own infrastructure.", None, "position", False),
    ("cosmolocalism has to start with food.", None, "position", False),
    ("Yeah, I think decentralization should be the default.", None, "position", False),
    ("So ethereum has to stay credibly neutral.", None, "position", False),
    ("No single company should run the network.", None, "position", True),
    ("No company should run ethereum.", None, "position", True),
    ("No company should run ethereum.", ("position", E), "position", True),
    ("Ethereum is good for the world.", ("position", E), "position", False),
    # reasons
    ("Because nobody owns it.", ("reason", E), "reason", True),
    (
        "Because if one company controls it they can censor you.",
        ("reason", E),
        "reason",
        False,
    ),
    ("The reason is that banks can freeze your money.", ("reason", E), "reason", False),
    ("Ethereum is good because anyone can build on it.", None, "reason", False),
    (
        "Well, because otherwise a few people decide for everyone.",
        ("reason", D),
        "reason",
        False,
    ),
    ("Mainly because it's cheaper.", ("reason", E), "reason", False),
    ("Decentralization matters because power corrupts.", None, "reason", False),
    ("Because ethereum has to stay neutral.", ("reason", E), "reason", False),
    ("Because I think ethereum should be neutral.", ("reason", E), "reason", False),
    ("I think ethereum is good because anyone can build on it.", None, "reason", False),
    (
        "Because it is too easy to censor a single server.",
        ("reason", D),
        "reason",
        False,
    ),
    ("Because no one can shut it down.", ("reason", D), "reason", True),
    ("Because it is tied to decentralization.", ("reason", E), "reason", False),
    (
        "Because it only works if people trust each other.",
        ("reason", D),
        "reason",
        False,
    ),
    ("Because it is about who holds the keys.", ("reason", E), "reason", False),
    (
        "Because decentralization goes hand in hand with freedom.",
        ("reason", C),
        "reason",
        False,
    ),
    (
        "Because decentralization means nobody can censor you.",
        ("reason", E),
        "reason",
        True,
    ),
    (
        "Well, that means a few people decide for everyone.",
        ("reason", D),
        "reason",
        False,
    ),
    (
        "The problem with banks is that they can freeze your money.",
        ("reason", D),
        "reason",
        False,
    ),
    (
        "The problem with one company is that it can censor you.",
        ("reason", E),
        "reason",
        False,
    ),
    ("That is good because nobody owns it.", ("reason", E), "reason", True),
    # objections
    (
        "The problem with decentralization is that nobody is accountable.",
        None,
        "objection",
        True,
    ),
    (
        "But nobody is accountable when things go wrong.",
        ("objection", D),
        "objection",
        True,
    ),
    ("The problem is that it's slow.", ("objection", E), "objection", False),
    ("But the fees are too high.", ("objection", E), "objection", False),
    ("But ethereum is too slow.", ("objection", E), "objection", False),
    ("But ethereum should stay neutral.", ("objection", E), "objection", False),
    ("But I think ethereum is too slow.", ("objection", E), "objection", False),
    ("The problem with ethereum is the fees.", None, "objection", False),
    (
        "I'd say the problem is that nobody is accountable.",
        ("objection", D),
        "objection",
        True,
    ),
    ("Sure, but the fees are high.", ("objection", E), "objection", False),
    (
        "The problem is it has to trust a few operators.",
        ("objection", E),
        "objection",
        False,
    ),
    ("But it only works if everyone joins.", ("objection", D), "objection", False),
    (
        "The problem is it only works if everyone joins.",
        ("objection", D),
        "objection",
        False,
    ),
    ("But it is not about the money.", ("objection", E), "objection", True),
    ("That means nobody is accountable.", ("objection", D), "objection", True),
    ("But that means nobody can fix it.", ("objection", D), "objection", True),
    (
        "But the old way is good because people trust it.",
        ("objection", E),
        "objection",
        False,
    ),
    (
        "Honestly the current system is good because it works.",
        ("objection", D),
        "objection",
        False,
    ),
    # conditions
    ("Only if people actually participate.", ("condition", D), "condition", False),
    ("As long as the code stays open source.", ("condition", D), "condition", False),
    ("Decentralization only works if people care about it.", None, "condition", False),
    ("It only works if the community is small.", ("condition", C), "condition", False),
    ("Probably only if people care.", ("condition", D), "condition", False),
    ("Only if the base layer has to stay small.", ("condition", E), "condition", False),
    ("cosmolocalism only works if designs are open.", None, "condition", False),
    (
        "As long as it is tied to real communities.",
        ("condition", C),
        "condition",
        False,
    ),
    ("Only if nobody can take it over.", ("condition", D), "condition", True),
    # examples
    (
        "For example, my bank froze my account last year.",
        ("example", "the fees"),
        "example",
        False,
    ),
    (
        "For instance the fab labs in Barcelona.",
        ("example", "local production"),
        "example",
        False,
    ),
    (
        "For instance, the fab labs in Barcelona.",
        ("example", "local production"),
        "example",
        False,
    ),
    (
        "Like when Uniswap launched without permission.",
        ("example", "the fees"),
        "example",
        False,
    ),
    (
        "Yeah, for example Gitcoin funds open source.",
        ("example", "the fees"),
        "example",
        False,
    ),
    (
        "For example I think Gitcoin should get more funding.",
        ("example", "public goods"),
        "example",
        False,
    ),
    (
        "For example ethereum is too slow for payments.",
        ("example", "the fees"),
        "example",
        False,
    ),
    ("Take Gitcoin for example.", ("example", "public goods"), "example", False),
    # links
    ("Ethereum is tied to decentralization.", None, "link", False),
    ("Cosmolocalism goes hand in hand with decentralization.", None, "link", False),
    (
        "Ethereum is tied to decentralization because it has no owner.",
        None,
        "link",
        True,
    ),
    ("I think cosmolocalism is tied to decentralization.", None, "link", False),
    ("Decentralization is tied to how we organize locally.", None, "link", False),
    ("Ethereum is closely tied to decentralization.", None, "link", False),
]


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
        # a sentence opening with "No" peels off a reply "no" whatever follows (K11); the rest is unread
        peeled = [
            (r.reply, r.unread) for r in reader.read("No company should run ethereum.")
        ]
    finally:
        reader.close()
    assert found == READS
    assert peeled == [("no", False), (None, True)]


def misfiled(
    found: dict[tuple[str, tuple[str, str] | None], list[tuple[str, str, str]]],
) -> list[tuple[str, tuple[str, str] | None, list[tuple[str, str, str]]]]:
    """The ``ORDINARY`` sentences whose readings in ``found`` (by sentence and what was asked) are filed under a state
    the person did not mean, or record a negated sentence without its negation."""
    return [
        (sentence, asked, found[(sentence, asked)])
        for sentence, asked, meant, negated in ORDINARY
        if any(
            TOOL_STATE[tool] != meant or (negated and not _NEGATION.search(text))
            for tool, _, text in found[(sentence, asked)]
        )
    ]


@pytest.mark.needs_fcg
def test_no_shipped_form_files_an_ordinary_sentence_wrongly(interview_engine: Any):
    """A seed form is live and its readings are never checked, so on ordinary interview sentences it may read nothing,
    but never a state the person did not mean, nor a negated sentence without its negation. Every state a form fills
    still reads some of them."""
    from construction_games.seed.build import build_grammar

    reader = build_grammar(SEED, interview_engine).reader()
    try:
        found = {
            (sentence, asked): _effects(reader, sentence, asked)
            for sentence, asked, _, _ in ORDINARY
        }
    finally:
        reader.close()
    assert misfiled(found) == []
    read = {TOOL_STATE[tool] for effects in found.values() for tool, _, _ in effects}
    assert read == {TOOL_STATE[form.steps[0].tool] for form in SEED.forms}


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
    """The whole path on the shipped seed: the meaning asked, the answer read by a seed form, the session replayed, its
    fill categorised by the category grammar built from the store's root, and the table: the person holds the seed
    category's cell."""
    from construction_games.analysis.table import build_table, sessions_of
    from construction_games.growth.replay import cached, replay, sessions
    from construction_games.seed.build import build_grammar
    from tests.growth.test_batch import TOPIC, a_log, asked, said

    [meaning] = [
        c for c in SEED.categories if (c.topic, c.state) == (TOPIC, "meaning")
    ][:1]
    log = a_log(
        tmp_path,
        asked("s-1", "p-1", 1, "meaning", TOPIC),
        said("s-1", "p-1", 2, f"it means {meaning.says[0]}."),
    )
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
