"""Categories over fills: each fill gets a shared category, so that "takes forever" and "is too slow" both land in one,
and later tasks can build a table of who holds what and compare people.

``categorise(fill, topic, grammar, reader)`` gives a fill's category id, or None, in this order:

1. The category of the construction in the fill's receipt: of the categories the receipt's constructions carry in the
   interview grammar (``Grammar.categories_for``; a two-step form's reading carries both steps'), the first of the
   fill's own state. A term's categories (``Grammar.cite``) are not the construction's and are not used.
2. Else the category a category construction reads the fill's text as (``category_grammar``: path A, decided by the
   probe in that module's docstring), when it is of the fill's topic and state.
3. Else None.

A provisional fill is categorised like any other. Nothing here logs, grades or credits anything: membership is derived
from the store and the grammar, never logged, so it is replayable.

A ``Category`` (defined beside the grammar that teaches its phrasings, ``category_grammar``) is ``(id, label, state,
topic, forms, source, since)``; its id is what ``categorise`` gives, its label only a name.

The store. ``Categories(dir)`` keeps one file per category set, ``<hash>.json``, and ``HEAD``, which holds the head's
hash, with the disciplines of ``growth.versions.Versions``: each file written atomically, the set file before
``HEAD``; history linear (a set is saved only as a child of the head); a child keeps every category of its parent, in
order, each with its id, label, state, topic, source and since, and its phrasings first; no file is ever rewritten or
removed. The root is ``seed_categories(seed)``: the seed's categories, ``source="seed"``, with no phrasings (a seed
category is reached through the construction in a receipt) and ``since`` the seed's root version. Categories a batch
adds are ``source="batch"`` with ``since`` the grammar version the batch returned. ``dir`` belongs under the caller's
private data directory: labels and phrasings come from people's words through a model.

``add_categories``, called by ``growth.batch.run_batch`` after the child's replay, once every read under the interview
grammar is done. It takes the current entry of each placed key (``SessionState.current``: never a withdrawn one) of
every session, grouped by (topic, state) in order of first appearance, and keeps the uncategorised ones; for a group
with stored phrasings it builds that group's category grammar to know which. A group of at least ``MIN_TEXTS`` such
fills is offered to the ``CategoryProposer`` once, with one text per fill, in log order (so the identical words of two
fills are two texts). Each proposed (label, phrasings) is checked, in order: a label with phrasings, within the
length caps of a seed's (``MALFORMED``); a label new for its topic and state, ignoring case and spacing
(``LABEL_KNOWN``); every phrasing taught by the group's category grammar built with the group's categories so far and
this one last (the build's reason); and it must read at least ``MIN_TEXTS`` of the texts it was proposed from
(``READS_TOO_FEW``). A phrasing's trailing marks are dropped first, as a text's are before it is read (K3). The
categories accepted are saved as one child of the head (the root first when the store is empty), once every group
is done; nothing is written when none is.

Faults. A proposer that raises, or gives something that is not a list, is logged (its type only) and counted, and the
next group is offered. The kernel's ``RuntimeEngineError``, ``reader.EngineUnavailable`` or ``StaleGrammar`` while
categorising, a stored category the kernel no longer teaches, or a store that does not start from the seed's
categories (both a ``SeedError`` with a fixed sentence) is raised before anything is saved, so the category head is
unchanged. Log lines and messages hold counts and hashes, never a text, label or phrasing.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, cast

from construction_games.analysis.category_grammar import (
    Category,
    CategoryReader,
    Source,
    as_planned,
    build_categories,
)
from construction_games.growth.versions import (
    _write,  # pyright: ignore[reportPrivateUsage]
    root,
)
from construction_games.interview.reader import KERNEL_MARKS
from construction_games.interview.schema import STATES, TOPICS
from construction_games.interview.state import Fill, squash
from construction_games.seed.model import MAX_FORM_TEXT, MAX_LABEL, Seed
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
    "add_categories",
    "categorise",
    "grown",
    "seed_categories",
    "set_hash",
]

SOURCES: tuple[Source, ...] = ("seed", "batch")
#: the fewest uncategorised fills a group needs to be offered, and the fewest of them a new category must read
MIN_TEXTS = 2
#: the file in a category directory that names the head
HEAD = "HEAD"
#: why a proposed category was refused, beside the build's reasons: fixed sentences that quote nothing from it
MALFORMED = "it is not a label with phrasings"
LABEL_KNOWN = "its label is not new for its state"
READS_TOO_FEW = "it reads fewer than two of the texts it was proposed from"
#: why categorising stops: fixed sentences
STORED_REFUSED = "a stored category is no longer taught by the kernel"
OTHER_SEED = "the category store does not start from the seed's categories"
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
    """The root of a category store: the seed's categories, ``source="seed"``, no phrasings, ``since`` the seed's root
    version (``versions.root``)."""
    since = root(seed).hash
    held = tuple(
        Category(c.id, c.label, c.state, c.topic, (), "seed", since)
        for c in seed.categories
    )
    return CategorySet(set_hash(None, held), None, held)


def grown(base: CategorySet, added: Sequence[Category]) -> CategorySet:
    """The child of ``base`` holding its categories, then ``added``."""
    held = (*base.categories, *added)
    return CategorySet(set_hash(base.hash, held), base.hash, held)


def categorise(
    fill: Fill, topic: str, grammar: Grammar, reader: CategoryReader | None = None
) -> str | None:
    """The id of ``fill``'s category (see the module docstring), ``topic`` being its session's. ``grammar`` is the
    interview grammar that read it (only its citations are used: no engine); ``reader`` reads with the category grammar
    of the fill's topic and state, or is None when that group has no phrasings."""
    if fill.receipt is not None:
        for category in grammar.categories_for(fill.receipt):
            if category.state == fill.state:
                return category.id
    if reader is not None:
        found = reader.read(fill.text)
        if found is not None and (found.topic, found.state) == (topic, fill.state):
            return found.id
    return None


class CategoryProposer(Protocol):
    """Proposes categories over ``texts`` (the words of the uncategorised fills of one ``state`` on one ``topic``, one
    text per fill): each a label and the phrasings whose texts belong to it. A model's: tests use a fake."""

    def propose(
        self, texts: Sequence[str], state: str, topic: str
    ) -> list[tuple[str, list[str]]]: ...


@dataclass(frozen=True)
class Added:
    """What ``add_categories`` did: the categories accepted, the groups offered to the proposer, the offers that
    raised or gave no list, and the proposed categories refused, by fixed reason."""

    new: int
    asked: int = 0
    errors: int = 0
    refused: dict[str, int] = field(default_factory=dict)


def add_categories(
    replays: Mapping[str, Replayed],
    grammar: Grammar,
    seed: Seed,
    store: Categories,
    proposer: CategoryProposer,
    engine: RuntimeEngine,
    since: str,
) -> Added:
    """Add the categories ``proposer`` makes over the uncategorised fills of ``replays`` (every session replayed under
    ``grammar``) to ``store``, each with ``since`` (see the module docstring). Every read under ``grammar`` must be
    done: a category grammar built on ``engine`` makes it stale."""
    head = store.head()
    base = seed_categories(seed) if head is None else head
    _check_seed(seed, base)
    accepted: list[Category] = []
    refused: Counter[str] = Counter()
    asked = errors = 0
    for (topic, state), fills in _groups(replays).items():
        held = [c for c in base.categories if (c.topic, c.state) == (topic, state)]
        taught = [c for c in held if c.forms]
        texts = _uncategorised(fills, topic, grammar, taught, engine)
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
            if squash(candidate.label) in labels:
                refused[LABEL_KNOWN] += 1
                continue
            reason = _tried(candidate, taught, texts, engine)
            if reason is not None:
                refused[reason] += 1
                continue
            taught.append(candidate)
            labels.add(squash(candidate.label))
            accepted.append(candidate)
    if accepted:
        if head is None:
            store.save(base)
        store.save(grown(base, accepted))
    logger.info(
        "categories: %d groups offered, %d proposer errors, %d new categories, %d refused",
        asked,
        errors,
        len(accepted),
        sum(refused.values()),
    )
    return Added(len(accepted), asked, errors, {r: n for r, n in refused.items() if n})


def _check_seed(seed: Seed, base: CategorySet) -> None:
    """``SeedError`` unless ``base`` holds every category of ``seed`` as the root holds it."""
    held = {c.id: c for c in base.categories}
    for category in seed_categories(seed).categories:
        if held.get(category.id) != category:
            raise SeedError(f"category set {base.hash}: {OTHER_SEED}")


def _groups(replays: Mapping[str, Replayed]) -> dict[tuple[str, str], list[Fill]]:
    """The current entry of each placed key of every session, by (topic, state), in order of first appearance."""
    groups: dict[tuple[str, str], list[Fill]] = {}
    for found in replays.values():
        topic = found.state.topic
        for key in found.state.fills:
            current = found.state.current(*key)
            if current is not None:
                groups.setdefault((topic, current.state), []).append(current)
    return groups


def _uncategorised(
    fills: Sequence[Fill],
    topic: str,
    grammar: Grammar,
    taught: Sequence[Category],
    engine: RuntimeEngine,
) -> list[str]:
    """The texts of the ``fills`` (one topic and state) that ``categorise`` gives no category, with the category
    grammar of ``taught`` (built only when there is one) as the reader."""
    reader: CategoryReader | None = None
    if taught:
        built = build_categories(taught, engine)
        if built.refused:
            raise SeedError(STORED_REFUSED)
        reader = built.reader()
    try:
        return [f.text for f in fills if categorise(f, topic, grammar, reader) is None]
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


def _candidate(proposal: object, topic: str, state: str, since: str) -> Category | None:
    """A proposed (label, phrasings) as a batch category of ``topic`` and ``state``, or None when it is not one: a
    non-blank label of at most ``MAX_LABEL`` characters and a non-empty list of phrasings, each non-blank once its
    trailing marks are dropped, of at most ``MAX_FORM_TEXT`` characters and holding no kernel mark. A phrasing given
    twice is kept once. Its id is a hash of what it is."""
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
    phrasings = tuple(dict.fromkeys(as_planned(cast(str, f)).strip() for f in forms))
    if any(
        not p or len(p) > MAX_FORM_TEXT or any(char in KERNEL_MARKS for char in p)
        for p in phrasings
    ):
        return None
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
    set."""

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
            _write(path, _dump(s))
        _write(self._dir / HEAD, f"{s.hash}\n")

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
