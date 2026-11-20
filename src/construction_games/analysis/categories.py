"""Categories over fills: each fill gets a shared category, so that "takes forever" and "is too slow" both land in one,
and later tasks can build a table of who holds what and compare people.

``categorise(fill, topic, grammar, reader)`` gives a fill's category id, or None, in this order:

1. The category of the construction in the fill's receipt: of the categories the receipt's constructions carry in the
   interview grammar (``Grammar.categories_for``; a two-step form's reading carries both steps'), the first of the
   fill's own topic and state. A seed form has no topic, so a form whose step cites a category of one topic reads
   turns on every topic: in a session on another topic that category is not the fill's, which falls through. A term's
   categories (``Grammar.cite``) are not the construction's and are not used.
2. Else the category a category construction reads the fill's text as (``category_grammar``: path A, decided by the
   probe in that module's docstring), when it is of the fill's topic and state.
3. Else the reading's code: the category the analysis's picker coded it to (``analysis.codes``), when it was coded to
   one; else None.

A provisional fill is categorised like any other. Nothing here logs, grades or credits anything: membership is derived
from the store, the grammar and the codes file, never logged, so it is replayable.

A ``Category`` (defined beside the grammar that teaches its phrasings, ``category_grammar``) is ``(id, label, state,
topic, forms, source, since)``; its id is what ``categorise`` gives, its label only a name.

The store. ``Categories(dir)`` keeps one file per category set, ``<hash>.json``, and ``HEAD``, which holds the head's
hash, with the disciplines of ``growth.versions.Versions``: each file written atomically, the set file before
``HEAD``; history linear (a set is saved only as a child of the head); a child keeps every category of its parent, in
order, each with its id, label, state, topic, source and since, and its phrasings first; no file is ever rewritten or
removed. The root is ``seed_categories(seed)``: the seed's categories, ``source="seed"``, each with its ``says`` as its
phrasings, as the seed file holds them, and ``since`` the seed's root version. The file's phrasings already went
through the same guards a proposed phrasing takes (``seed_phrasings``: ``_candidate``'s, then ``COMPETES``) and the
kernel's teach, one phrasing at a time (``category_grammar.teachable``), when the seed was converted
(``scripts/convert_seed.py``), so the root depends on the file alone and every phrasing in it is taught. Categories a
batch adds are ``source="batch"`` with ``since`` the grammar version the batch returned. ``dir`` belongs under the caller's
private data directory: labels and phrasings come from people's words through a model.

Who saves, and in which order. Nothing here, and nothing in ``growth.batch.run_batch``, saves a store: the batch
returns the child version and the category set grown under it, and the caller saves the version first
(``Versions.save(child)``), then the categories (``Categories.save(categories)``). So every category's ``since`` names
a saved version, and a caller that drops the child drops its categories with it: the next batch offers those fills
again. A caller saves each store's root (``versions.root(seed)``, ``seed_categories(seed)``) before its first child.
``Categories`` knows nothing of ``Versions``: the order is the caller's (``tests/analysis`` drives it).

``category_base(store, seed)`` is the set a batch grows: the store's head, or the root when the store is empty.
``add_categories``, called by ``run_batch`` after the child's replay, once every read under the interview grammar is
done, grows it. It takes the entry that stands for each statement of every session (``statements.standing`` with the
replay's events, the table's own selection: each turn's reading of each statement, never a withdrawn one, and a
reading the person rejected among them where no counted reading overlaps its words), grouped by (topic, state)
in order of first appearance, and keeps the uncategorised ones. For each of these it first asks the picker's code
(``coded``: the category pick is made there, the first time, before the proposer): a fill coded to a category is
categorised (the last step above), and one picked "none of these" stays uncategorised. So every fill the table tallies as uncategorised is offered. For a group with stored phrasings it
builds that group's category grammar to know which. A group of at least ``MIN_TEXTS`` (one: a single text is enough)
such fills is offered to the ``CategoryProposer`` once, with one text per fill, in session, key and turn order (so the
identical words of two fills are two texts). Each proposed (label, phrasings) is checked, in order:

- a label with phrasings, within the length caps of a seed's (``MALFORMED``). A phrasing drops the final marks the
  kernel drops when it reads the text, by the kernel's own rule (``_phrasing``: a dot the tagger keeps in its word,
  "etc.", stays), so the root taught from it reads the text it was copied from; and of the phrasings one kernel
  skeleton holds (``model.skeleton``: "takes forever", "took forever" and "Takes forever" are one) only the first is
  kept, since the kernel would refuse the others as the same root. This is checked first, so a label of quotation
  marks alone with no phrasings is ``MALFORMED``, not ``LABEL_QUOTES``;
- a label holding no quotation mark of any kind (``LABEL_QUOTES``): it is written bare into the group agent's sentences,
  where a mark reads as a quotation. Refused: every character of Unicode's Quotation_Mark property (straight and curly,
  single and double, low marks, guillemets, corner brackets, fullwidth and vertical forms), any initial or final
  quotation punctuation, the quotation-mark ornaments, and the look-alikes outside that property: the backtick, the
  acute accent and the primes (``_QUOTATION_MARKS``). An apostrophe (U+0027, U+2019 or the modifier letter U+02BC)
  with a letter on both sides, a contraction or possessive, is no quotation mark; one at a word's edge is
  (``quotation_mark_in``);
- a label that shares no run of ``LABEL_RUN`` (four) consecutive words with a text it was proposed from, words being
  lower-cased runs of letters and digits compared whole (``analysis.words``: case, full stops, commas and hyphens
  aside) (``COPIES_TEXT``: a label is shown to the group agent in its findings, so it must not quote a person);
- a label whose words are not the whole words of any fill of the batch's sessions, compared as the run rule compares
  them (``analysis.words``: case, full stops, commas and hyphens aside) (``LABEL_IS_TEXT``). A short run inside a
  longer fill is not refused: below four words the run rule lets it through;
- a label new for its topic and state, ignoring case and spacing (``LABEL_KNOWN``);
- no phrasing whose skeleton another category of the group holds (``COMPETES``: the kernel would refuse it, and the
  text is that category's);
- every phrasing taught by the group's category grammar built with the group's categories so far and this one last
  (the build's reason);
- and it must read at least ``MIN_TEXTS`` of the texts it was proposed from: one (``READS_TOO_FEW``).

The categories accepted are one child of the set it grew from, in ``Added.categories`` (that set itself when none
is).

Faults. A proposer that raises, or gives something that is not a list, is logged (its type only) and counted, and the
next group is offered. A head that does not load, or a store that does not start from the seed's categories, is a
``SeedError`` from ``category_base`` (fixed sentences); the batch reads the head before any engine work. The kernel's
``RuntimeEngineError``, ``reader.EngineUnavailable`` or ``StaleGrammar`` while categorising, and a stored category the
kernel no longer teaches (``SeedError``, ``STORED_REFUSED``), are raised. Nothing is saved either way. A store whose
phrasing the kernel no longer teaches (after a move of the kernel's pin) stops every batch: the way out is a new store
from the seed's root beside the old one, which stays as history. Log lines and messages hold counts and hashes, never
a text, label or phrasing.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import unicodedata
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, cast

from memory_kernel.runtime import api as kernel_api
from memory_kernel.runtime.normalise import normalise

from construction_games.analysis.category_grammar import (
    Category,
    CategoryReader,
    Kept,
    Source,
    build_categories,
)
from construction_games.analysis.statements import standing
from construction_games.analysis.words import shares_run, words
from construction_games.growth.versions import root, write_atomically
from construction_games.interview.reader import KERNEL_MARKS
from construction_games.interview.schema import STATES, TOPICS
from construction_games.interview.state import Fill, squash
from construction_games.seed.model import MAX_FORM_TEXT, MAX_LABEL, Seed, skeleton
from construction_games.seed.texts import SeedError

if TYPE_CHECKING:
    from memory_kernel.runtime.engine import RuntimeEngine

    from construction_games.growth.replay import Replayed
    from construction_games.seed.build import Grammar

logger = logging.getLogger(__name__)

__all__ = [
    "Added",
    "Categories",
    "Category",
    "CategoryProposer",
    "CategorySet",
    "CodedAs",
    "add_categories",
    "categorise",
    "category_base",
    "grown",
    "seed_categories",
    "seed_phrasings",
    "set_hash",
]

SOURCES: tuple[Source, ...] = ("seed", "batch")
#: the category the analysis's picker codes a fill of a session to (``analysis.codes``; the pick made the first time it
#: is asked), or None: asked, with its topic and its group's categories (what a pick chooses among), for a fill no
#: category reads, before the proposer is offered it
CodedAs = Callable[[str, Fill, str, Sequence["Category"]], "str | None"]
#: the fewest uncategorised fills a group needs to be offered, and the fewest of them a new category must read: a
#: category may be made for a single text
MIN_TEXTS = 1
#: the file in a category directory that names the head
HEAD = "HEAD"
#: why a proposed category was refused, beside the build's reasons: fixed sentences that quote nothing from it
MALFORMED = "it is not a label with phrasings"
LABEL_KNOWN = "its label is not new for its state"
READS_TOO_FEW = "it reads none of the texts it was proposed from"
COMPETES = "a phrasing of it is another category's: it would compete"
COPIES_TEXT = (
    "its label copies four or more consecutive words of a text it was proposed from"
)
LABEL_IS_TEXT = "its label is the whole text of a fill"
LABEL_QUOTES = "its label holds a quotation mark"
#: Unicode's Quotation_Mark property (PropList.txt) and the quotation-mark ornaments (U+275B–275E, U+1F676–1F678);
#: initial and final quotation punctuation (categories Pi, Pf) is refused besides. Then the look-alikes outside the
#: property, which read as quotation marks all the same: the backtick (U+0060), the acute accent (U+00B4), the primes
#: and reversed primes (U+2032–2037, U+2057), the modifier letter primes (U+02B9, U+02BA) and the modifier letter
#: apostrophe (U+02BC)
_QUOTATION_MARKS = frozenset(
    "\"'«»‘’‚‛“”„‟‹›⹂"
    + "「」『』〝〞〟﹁﹂﹃﹄＂＇｢｣"
    + "❛❜❝❞\U0001f676\U0001f677\U0001f678"
    + "`´′″‴‵‶‷⁗ʹʺʼ"
)
#: the apostrophes (U+0027, U+2019, U+02BC), which are no quotation mark between two letters (a contraction or
#: possessive)
_APOSTROPHES = frozenset("'’ʼ")
#: why a seed phrasing was skipped, beside ``COMPETES``: fixed sentences that quote nothing from it
PHRASING_MALFORMED = (
    "a phrasing is blank, too long, holds a kernel mark or is final marks alone"
)
PHRASING_REPEATS = (
    "a phrasing has the kernel skeleton of an earlier phrasing of its category"
)
#: a label sharing a run of this many consecutive words with a text it was proposed from quotes a person
LABEL_RUN = 4
#: why categorising stops: fixed sentences
STORED_REFUSED = "a stored category is no longer taught by the kernel"
OTHER_SEED = "the category store does not start from the seed's categories"
BROKEN_STORE = "the category store's head does not load"
_HASH = re.compile(r"[0-9a-f]{64}")
_FIELDS = frozenset({"hash", "parent", "categories"})
_CATEGORY_FIELDS = frozenset(
    {"id", "label", "state", "topic", "forms", "source", "since"}
)


@dataclass(frozen=True)
class CategorySet:
    """One set of categories in the store: its hash, its parent's, and its categories in the order they arrived."""

    hash: str
    parent: str | None
    categories: tuple[Category, ...]


def _category_json(category: Category) -> dict[str, object]:
    return {
        "id": category.id,
        "label": category.label,
        "state": category.state,
        "topic": category.topic,
        "forms": list(category.forms),
        "source": category.source,
        "since": category.since,
    }


def _canonical(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def set_hash(parent: str | None, categories: Sequence[Category]) -> str:
    """The sha256 (hex) of the canonical JSON of the parent's hash and the categories, in order."""
    payload = {"parent": parent, "categories": [_category_json(c) for c in categories]}
    return hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()


def seed_categories(seed: Seed) -> CategorySet:
    """The root of a category store: the seed's categories, ``source="seed"``, each with its ``says`` as its phrasings
    (as the seed file holds them: see the module docstring), ``since`` the seed's root version (``versions.root``)."""
    since = root(seed).hash
    held = tuple(
        Category(c.id, c.label, c.state, c.topic, c.says, "seed", since)
        for c in seed.categories
    )
    return CategorySet(set_hash(None, held), None, held)


def seed_phrasings(seed: Seed) -> Kept:
    """Each seed category's ``says`` through the guards a proposed phrasing takes, in the seed's order: ``_candidate``'s
    (a phrasing blank, over ``MAX_FORM_TEXT`` as given, holding a kernel mark or final marks alone is
    ``PHRASING_MALFORMED``; it is taught as ``_phrasing`` gives it; of the phrasings one kernel skeleton holds the first
    is kept, ``PHRASING_REPEATS``), then ``COMPETES``: a phrasing whose skeleton an earlier category of its topic and
    state keeps (one category grammar each). A phrasing a guard refuses is skipped and counted, never forced; its
    category keeps the others, and may keep none. No engine: the kernel's teach is ``category_grammar.teachable``."""
    held: dict[tuple[str, str], set[tuple[str, ...]]] = {}
    kept: dict[str, tuple[str, ...]] = {}
    skipped: Counter[str] = Counter()
    for c in seed.categories:
        shapes = held.setdefault((c.topic, c.state), set())
        mine: dict[tuple[str, ...], str] = {}
        for text in c.says:
            phrasing = "" if _malformed(text.strip()) else _phrasing(text.strip())
            if not phrasing:
                skipped[PHRASING_MALFORMED] += 1
                continue
            shape = skeleton(phrasing)
            if shape in mine:
                skipped[PHRASING_REPEATS] += 1
            elif shape in shapes:
                skipped[COMPETES] += 1
            else:
                mine[shape] = phrasing
        shapes.update(mine)
        kept[c.id] = tuple(mine.values())
    return Kept(kept, dict(skipped))


def grown(base: CategorySet, added: Sequence[Category]) -> CategorySet:
    """The child of ``base`` holding its categories, then ``added``."""
    held = (*base.categories, *added)
    return CategorySet(set_hash(base.hash, held), base.hash, held)


def categorise(
    fill: Fill,
    topic: str,
    grammar: Grammar,
    reader: CategoryReader | None = None,
    coded: str | None = None,
) -> str | None:
    """The id of ``fill``'s category (see the module docstring), ``topic`` being its session's: always one of that topic
    and the fill's state. ``grammar`` is the interview grammar that read it (only its citations are used: no engine);
    ``reader`` reads with the category grammar of the fill's topic and state, or is None when that group has no
    phrasings; ``coded`` is the category the analysis's picker coded the reading to (``analysis.codes``), if any."""
    if fill.receipt is not None:
        for category in grammar.categories_for(fill.receipt):
            if (category.topic, category.state) == (topic, fill.state):
                return category.id
    if reader is not None:
        found = reader.read(fill.text)
        if found is not None and (found.topic, found.state) == (topic, fill.state):
            return found.id
    return coded


class CategoryProposer(Protocol):
    """Proposes categories over ``texts`` (the words of the uncategorised fills of one ``state`` on one ``topic``, one
    text per fill): each a label and the phrasings whose texts belong to it. A model's: tests use a fake."""

    def propose(
        self, texts: Sequence[str], state: str, topic: str
    ) -> list[tuple[str, list[str]]]: ...


@dataclass(frozen=True)
class Added:
    """What ``add_categories`` did: the category set to save (a child of the set it grew from, or that set itself when
    nothing was accepted; it holds labels, so it is never put in a report), the categories accepted, the groups offered
    to the proposer, the offers that raised or gave no list, and the proposed categories refused, by fixed reason."""

    categories: CategorySet
    new: int
    asked: int = 0
    errors: int = 0
    refused: dict[str, int] = field(default_factory=dict)


def category_base(store: Categories, seed: Seed) -> CategorySet:
    """The set a batch grows: ``store``'s head, or ``seed_categories(seed)`` when the store is empty. ``SeedError``
    with a fixed sentence when the head does not load (``BROKEN_STORE``) or does not hold every category of ``seed`` as
    the root holds it (``OTHER_SEED``)."""
    broken = False
    try:
        head = store.head()
    except (
        ValueError
    ):  # its message names the directory and a hash: replaced by a fixed sentence
        head, broken = None, True
    if broken:
        raise SeedError(BROKEN_STORE)
    base = seed_categories(seed) if head is None else head
    _check_seed(seed, base)
    return base


def add_categories(
    replays: Mapping[str, Replayed],
    grammar: Grammar,
    base: CategorySet,
    proposer: CategoryProposer,
    engine: RuntimeEngine,
    since: str,
    coded: CodedAs | None = None,
) -> Added:
    """Grow ``base`` (``category_base``) with the categories ``proposer`` makes over the uncategorised fills of
    ``replays`` (every session replayed under ``grammar``), each with ``since`` (see the module docstring); ``coded``
    is asked, for each fill no category reads, the category the picker codes it to (``categorise``'s last step; the
    pick is made then, before the proposer), so a fill coded to a category is not offered and one picked "none of
    these" is. It saves nothing: the caller saves the version ``since`` names, then ``Added.categories``. Every read
    under ``grammar`` must be done: a category grammar built on ``engine`` makes it stale."""
    accepted: list[Category] = []
    refused: Counter[str] = Counter()
    asked = errors = 0
    groups = _groups(replays)
    said = {words(fill.text) for fills in groups.values() for _, fill in fills}
    for (topic, state), fills in groups.items():
        held = [c for c in base.categories if (c.topic, c.state) == (topic, state)]
        taught = [c for c in held if c.forms]
        # the pick comes before the proposer: a fill coded to a category is that category's, and is not offered
        texts = [
            f.text
            for sid, f in _uncategorised(fills, topic, grammar, taught, engine)
            if coded is None or coded(sid, f, topic, held) is None
        ]
        if len(texts) < MIN_TEXTS:
            continue
        asked += 1
        proposals = _ask(proposer, texts, state, topic)
        if proposals is None:
            errors += 1
            continue
        labels = {squash(c.label) for c in held}
        for proposal in proposals:
            candidate = _candidate(proposal, topic, state, since)
            if candidate is None:
                refused[MALFORMED] += 1
                continue
            if quotation_mark_in(candidate.label):
                refused[LABEL_QUOTES] += 1
                continue
            if _copies(candidate.label, texts):
                refused[COPIES_TEXT] += 1
                continue
            if words(candidate.label) in said:
                refused[LABEL_IS_TEXT] += 1
                continue
            if squash(candidate.label) in labels:
                refused[LABEL_KNOWN] += 1
                continue
            held_shapes = {skeleton(form) for c in taught for form in c.forms}
            if any(skeleton(form) in held_shapes for form in candidate.forms):
                refused[COMPETES] += 1
                continue
            reason = _tried(candidate, taught, texts, engine)
            if reason is not None:
                refused[reason] += 1
                continue
            taught.append(candidate)
            labels.add(squash(candidate.label))
            accepted.append(candidate)
    logger.info(
        "categories: %d groups offered, %d proposer errors, %d new categories, %d refused",
        asked,
        errors,
        len(accepted),
        sum(refused.values()),
    )
    return Added(
        grown(base, accepted) if accepted else base,
        len(accepted),
        asked,
        errors,
        {r: n for r, n in refused.items() if n},
    )


def _check_seed(seed: Seed, base: CategorySet) -> None:
    """``SeedError`` unless ``base`` holds every category of ``seed`` as the root holds it."""
    held = {c.id: c for c in base.categories}
    for category in seed_categories(seed).categories:
        if held.get(category.id) != category:
            raise SeedError(f"category set {base.hash}: {OTHER_SEED}")


def _groups(
    replays: Mapping[str, Replayed],
) -> dict[tuple[str, str], list[tuple[str, Fill]]]:
    """The entry that stands for each statement of every session (``statements.standing``, the table's own
    selection), with its session, by (topic, state), in order of first appearance."""
    groups: dict[tuple[str, str], list[tuple[str, Fill]]] = {}
    for sid, found in replays.items():
        topic = found.state.topic
        for fills in standing(found.state, found.events).values():
            for fill in fills:
                groups.setdefault((topic, fill.state), []).append((sid, fill))
    return groups


def _uncategorised(
    fills: Sequence[tuple[str, Fill]],
    topic: str,
    grammar: Grammar,
    taught: Sequence[Category],
    engine: RuntimeEngine,
) -> list[tuple[str, Fill]]:
    """The ``fills`` (one topic and state, each with its session) that ``categorise`` gives no category by a receipt
    or the category grammar of ``taught`` (built only when there is one, and closed before any code is asked for)."""
    reader: CategoryReader | None = None
    if taught:
        built = build_categories(taught, engine)
        if built.refused:
            raise SeedError(STORED_REFUSED)
        reader = built.reader()
    try:
        return [
            (sid, f)
            for sid, f in fills
            if categorise(f, topic, grammar, reader) is None
        ]
    finally:
        if reader is not None:
            reader.close()


def _ask(
    proposer: CategoryProposer, texts: Sequence[str], state: str, topic: str
) -> list[object] | None:
    """What the proposer gave for one group, or None when it raised or gave something that is not a list (logged)."""
    try:
        # an object: a proposer (a model's) can break its contract, which is counted, not trusted
        found = cast(object, proposer.propose(tuple(texts), state, topic))
    except Exception as exc:  # one group's failure never ends the batch
        logger.warning(
            "categories: the category proposer raised %s; the group is skipped",
            type(exc).__name__,
        )
        return None
    if not isinstance(found, list):
        logger.warning(
            "categories: the category proposer gave a %s, not a list; the group is skipped",
            type(found).__name__,
        )
        return None
    return cast(list[object], found)


def quotation_mark_in(text: str) -> bool:
    """Whether ``text`` holds a quotation mark of any kind (``_QUOTATION_MARKS``, or a character of Unicode category
    Pi or Pf; the backtick, the acute accent and the primes among them). An apostrophe (U+0027, U+2019 or U+02BC) with
    a letter on both sides, a contraction or possessive ("people's", "it’s"), is no quotation mark; one at a word's
    edge is."""
    for at, ch in enumerate(text):
        if ch not in _QUOTATION_MARKS and unicodedata.category(ch) not in ("Pi", "Pf"):
            continue
        inside = (
            0 < at < len(text) - 1 and text[at - 1].isalpha() and text[at + 1].isalpha()
        )
        if ch in _APOSTROPHES and inside:
            continue
        return True
    return False


def _copies(label: str, texts: Sequence[str]) -> bool:
    """Whether ``label`` shares a run of ``LABEL_RUN`` or more consecutive words with one of ``texts``, words being
    lower-cased runs of letters and digits compared whole (``analysis.words``): case and punctuation aside."""
    held = words(label)
    return any(shares_run(held, words(text), LABEL_RUN) for text in texts)


def _phrasing(text: str) -> str:
    """The phrasing a proposed ``text`` is taught as: ``text`` without the final marks the kernel drops when it reads
    it, by the kernel's own rule (``normalise``, then its private ``_final_marks``, ``_asks`` and
    ``_without_final_mark``, which ``Runtime`` reads a turn with; kernel 2.0.2 has no public name for them). The final
    marks are the trailing punctuation tokens, a closing quote or bracket kept, and none is dropped when they hold a
    question mark; a dot the tagger keeps in its word ("etc.", "a.m.") is no final mark. So the root taught from a
    phrasing reads the text it was copied from, marked or not; '' for marks alone. The kernel's tokenisation is the
    authority, so this is no project rule of its own."""
    norm = normalise(text)
    marks = kernel_api._final_marks(norm)  # pyright: ignore[reportPrivateUsage]
    if marks and not kernel_api._asks(norm, marks):  # pyright: ignore[reportPrivateUsage]
        return kernel_api._without_final_mark(norm)  # pyright: ignore[reportPrivateUsage]
    return text.strip()


def _malformed(text: str) -> bool:
    """Whether a phrasing (stripped) is refused before the kernel's normaliser runs on it: blank, longer than
    ``MAX_FORM_TEXT`` or holding a kernel mark."""
    return (
        not text
        or len(text) > MAX_FORM_TEXT
        or any(char in KERNEL_MARKS for char in text)
    )


def _candidate(proposal: object, topic: str, state: str, since: str) -> Category | None:
    """A proposed (label, phrasings) as a batch category of ``topic`` and ``state``, or None when it is not one: a
    non-blank label of at most ``MAX_LABEL`` characters and a non-empty list of phrasings, each non-blank, of at most
    ``MAX_FORM_TEXT`` characters as proposed (the cap runs before the kernel's normaliser) and holding no kernel mark,
    and not final marks alone; each is taught as ``_phrasing`` gives it. Of the phrasings one kernel skeleton holds, the
    first is kept. Its id is a hash of what it is."""
    if not isinstance(proposal, (tuple, list)):
        return None
    pair = cast(Sequence[object], proposal)
    if len(pair) != 2:
        return None
    label, given = pair[0], pair[1]
    if not isinstance(label, str) or not label.strip() or len(label) > MAX_LABEL:
        return None
    if not isinstance(given, (tuple, list)):
        return None
    forms = cast(Sequence[object], given)
    if not forms or not all(isinstance(form, str) for form in forms):
        return None
    texts = [cast(str, f).strip() for f in forms]
    if any(_malformed(t) for t in texts):
        return None
    planned = [_phrasing(t) for t in texts]
    if not all(planned):
        return None
    by_shape: dict[tuple[str, ...], str] = {}
    for p in planned:
        _ = by_shape.setdefault(skeleton(p), p)
    phrasings = tuple(by_shape.values())
    label = label.strip()
    digest = hashlib.sha256(
        _canonical([topic, state, label, list(phrasings), since]).encode("utf-8")
    ).hexdigest()
    return Category(
        f"cat-{digest[:16]}", label, state, topic, phrasings, "batch", since
    )


def _tried(
    candidate: Category,
    taught: Sequence[Category],
    texts: Sequence[str],
    engine: RuntimeEngine,
) -> str | None:
    """Why ``candidate`` is refused, or None: built last beside ``taught`` (its group's categories so far), it must be
    taught and read at least ``MIN_TEXTS`` of ``texts``."""
    built = build_categories([*taught, candidate], engine)
    if any(category.id in built.refused for category in taught):
        raise SeedError(STORED_REFUSED)
    reason = built.refused.get(candidate.id)
    if reason is not None:
        return reason
    reader = built.reader()
    try:
        reads = 0
        for text in texts:
            found = reader.read(text)
            if found is not None and found.id == candidate.id:
                reads += 1
    finally:
        reader.close()
    return None if reads >= MIN_TEXTS else READS_TOO_FEW


# -- the store -------------------------------------------------------------------------------------------------------


def _check(s: CategorySet) -> None:
    """``ValueError`` when ``s.hash`` is not the hash of its content, or a category id is in it more than once."""
    if s.hash != set_hash(s.parent, s.categories):
        raise ValueError(f"category set {s.hash} is not the hash of its content")
    ids = [category.id for category in s.categories]
    if len(set(ids)) < len(ids):
        raise ValueError(f"category set {s.hash} holds a category more than once")


def _keeps(parent: CategorySet, child: CategorySet) -> None:
    """``ValueError`` unless ``child`` keeps ``parent``: the parent's categories start the child's, each with its id,
    label, state, topic, source and since, and its phrasings first."""
    kept = len(child.categories) >= len(parent.categories) and all(
        (old.id, old.label, old.state, old.topic, old.source, old.since)
        == (new.id, new.label, new.state, new.topic, new.source, new.since)
        and new.forms[: len(old.forms)] == old.forms
        for old, new in zip(parent.categories, child.categories)
    )
    if not kept:
        raise ValueError(
            f"category set {child.hash} does not keep the categories of its parent {parent.hash}"
        )


class Categories:
    """The category directory ``dir`` (see the module docstring). Reading never writes; a missing directory holds no
    set. It knows nothing of ``Versions``: a caller saves the version a batch returned first, then the category set it
    returned, so every ``since`` names a saved version."""

    def __init__(self, dir: Path) -> None:
        self._dir: Path = Path(dir)

    def save(self, s: CategorySet) -> None:
        """Write ``s`` and make it the head. ``ValueError`` when ``s.hash`` is not the hash of its content, a category
        is in it twice, the head is broken, ``s`` is not a child of the head (``s.parent`` must be the head's hash, or
        None when there is no head), or it does not keep its parent. Saving the head again does nothing."""
        _check(s)
        head = self.head()
        if head is not None and head.hash == s.hash:
            return
        expected = head.hash if head is not None else None
        if s.parent != expected:
            raise ValueError(
                f"category set {s.hash} is not a child of the head ({expected or 'none'})"
            )
        if head is not None:
            _keeps(head, s)
        self._dir.mkdir(parents=True, exist_ok=True)
        path = self._file(s.hash)
        if path.exists():
            _ = self.load(s.hash)  # kept, never rewritten: it loads, so it holds ``s``
        else:
            write_atomically(path, _dump(s))
        write_atomically(self._dir / HEAD, f"{s.hash}\n")

    def load(self, hash: str) -> CategorySet:
        """The set ``hash``. ``KeyError`` for a hash the directory does not hold; ``ValueError`` for a file that does
        not parse as a set or whose content does not hash to its name."""
        if not _HASH.fullmatch(hash):
            raise KeyError(hash)
        try:
            raw = self._file(hash).read_bytes()
        except FileNotFoundError:
            raise KeyError(hash) from None
        return _parse(raw, hash)

    def head(self) -> CategorySet | None:
        """The head set, or None when the directory has no ``HEAD``. ``ValueError`` when ``HEAD`` holds no hash or
        names a set the directory does not hold, and for a head that does not load."""
        try:
            raw = (self._dir / HEAD).read_bytes()
        except FileNotFoundError:
            return None
        name = raw.decode("utf-8", errors="replace").removesuffix("\n")
        if not _HASH.fullmatch(name):
            raise ValueError(f"the HEAD file in {self._dir} holds no category set hash")
        try:
            return self.load(name)
        except KeyError:
            raise ValueError(
                f"HEAD names category set {name}, which is not in {self._dir}"
            ) from None

    def _file(self, hash: str) -> Path:
        return self._dir / f"{hash}.json"


def _dump(s: CategorySet) -> str:
    content = {
        "hash": s.hash,
        "parent": s.parent,
        "categories": [_category_json(c) for c in s.categories],
    }
    return json.dumps(content, ensure_ascii=False, indent=1, sort_keys=True) + "\n"


def _parse(raw: bytes, name: str) -> CategorySet:
    """The set a file named ``<name>.json`` holds. Its messages name the file, never its content."""
    where = f"category set file {name}.json"
    try:
        data = cast(object, json.loads(raw.decode("utf-8")))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError(f"{where} is not JSON") from None
    row = _object(data, _FIELDS, where)
    stored, parent, held = row["hash"], row["parent"], row["categories"]
    if not (
        isinstance(stored, str)
        and (parent is None or isinstance(parent, str))
        and isinstance(held, list)
    ):
        raise ValueError(f"{where} is not a category set")
    categories = tuple(_category(item, where) for item in cast(list[object], held))
    if stored != name or set_hash(parent, categories) != name:
        raise ValueError(f"{where}: its content does not hash to its name")
    s = CategorySet(stored, parent, categories)
    _check(s)
    return s


def _object(value: object, fields: frozenset[str], where: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError(f"{where} does not hold the fields {sorted(fields)}")
    row = cast(dict[str, object], value)  # parsed JSON: its keys are strings
    if frozenset(row) != fields:
        raise ValueError(f"{where} does not hold the fields {sorted(fields)}")
    return row


def _category(value: object, where: str) -> Category:
    row = _object(value, _CATEGORY_FIELDS, where)
    texts = [row[name] for name in ("id", "label", "state", "topic", "since")]
    forms, source = row["forms"], row["source"]
    if not all(isinstance(text, str) for text in texts) or not isinstance(forms, list):
        raise ValueError(f"{where}: a category is not a category")
    phrasings = cast(list[object], forms)
    if not all(isinstance(form, str) for form in phrasings):
        raise ValueError(f"{where}: a category is not a category")
    cid, label, state, topic, since = cast(list[str], texts)
    if state not in STATES or topic not in TOPICS or source not in SOURCES:
        raise ValueError(f"{where}: a category has an unknown state, topic or source")
    return Category(
        cid,
        label,
        state,
        topic,
        tuple(cast(list[str], phrasings)),
        source,
        since,
    )
