"""A seed turned into the grammar the reader and the harness use: the one way a grammar is built in this project.

``build_grammar(seed, engine, trial)`` builds one runtime on ``engine`` over the project catalogue and an in-memory
store (``interview.memory_store``: nothing is written to disk), inside one ``kernel_shims.claim_engine`` block: first
the argument grammar (``argument``, spec 2a) installed into the fresh store through the kernel's door
(``memory_kernel.runtime.grammar.install``, which reads the file's examples on the engine and writes all of it or
nothing), then each form without ``answers`` (the seed's, then the trial's, in the order given) taught and confirmed
with the kernel's ``teach`` and ``confirm``, its steps in order as a structured body; then each answer form, taught by
``reader.teach_answer_forms``, one form per call. ``Grammar.answer_specs`` holds the answer forms' spec ids, which the
reader gates on: every row the store gained across an answer form's teach, also when the kernel raised after writing
it live and the form is refused (fail closed: such a row is gated like any answer form). A main form whose teach
raises after its row went live is refused too, and its row reads as the main form it is. One engine holds one grammar: a ``Grammar`` built on an engine is valid until another grammar is built
on that engine, after which its ``reader()`` and any reader made from it raise ``kernel_shims.StaleGrammar``.

What the kernel refuses (a form ``teach`` refuses, an answer form ``teach_answer_forms`` refuses) is recorded in
``Grammar.refused`` with the kernel's reason (for an answer form, the message of ``teach_answer_forms``'s
``ValueError``, which carries the kernel's problems) and the build goes on. So is a form on which the kernel raises any
other error while teaching or confirming it, with the fixed reason ``KERNEL_RAISED`` and the error's type. In one
runtime every form competes with every other at teach time: a main form and an answer form that are one form to the
kernel (``model.skeleton``) cannot both be taught, and the kernel refuses the answer form, taught second.
A seed with structural problems (``model.structural_problems``, over the seed's and the trial's forms) raises
``SeedError`` before the engine is touched. Quotations are not checked here: callers run ``Seed.problems(texts)``.

Citations. ``Grammar.cited`` maps a form construction's spec id to the categories it carries: the form's steps'
categories, in step order, without duplicates and skipping steps with none. A receipt names the construction, not the
step, so a reading of a two-step form leads to both steps' categories. The map is the source; nothing is written into
the kernel's ``provenance`` for it.

Terms are not constructions. On the pinned kernel a filler's pattern is normalised from its literal alone while a
sentence is normalised in context, so whether a term's filler applies depends on the tagger (ledger K1, K9). A term's
categories are cited instead when the term occurs in an entry's words, by ``terms_in``: a lookup that does not depend on
the tagger, the engine, capitalisation or position. ``Grammar.cite(fill)`` gives a fill's citations: its form's
categories, then its terms'.

Versions. ``Grammar.forms`` maps each taught form's text to its spec ids; they are the same in every build (the kernel
derives a spec id from the form and the teach request, never from the store). ``Grammar.trial`` holds the spec ids of
the forms on trial, empty here: ``growth.versions.build_version`` sets it, and the reader marks every receipt that rests
on one of them.

The argument grammar. ``build_grammar``'s ``argument`` is the file installed: by default (``DEFAULT``) the shipped
``argument.load()``, any other ``GrammarFile`` as given, and None for none (the catalogue's three argument tools are then
registered and unused, and the build is the one before the argument grammar existed). The file is installed before
any form, so its examples are checked against the file alone and what the forms are never decides whether it installs.
Two errors come out of the install, never confused (the kernel's door tells them apart):

* ``GrammarError`` (a ``ValueError``): a refused FILE. A row the door does not take (a tool the catalogue does not
  have, a slot it reserves, a field the door sets), an example that does not read as the file states, or a live engine
  that answered the file's scratch grammar or an example's read with a refusal. The build raises it and returns no
  grammar: it never goes on without the argument grammar. The shipped file installs (``tests/argument``).
* ``RuntimeEngineError``: an engine FAULT while the door reads the examples (a timeout, a dead process, a transport
  failure), raised as from any other engine call of the build (the claim's load). The door has written nothing and
  has restored the engine where it could; building again may succeed (``growth.batch`` builds again, as after a
  teach the kernel raised on).

``Grammar.argument`` is the installed file's sha256 and ``Grammar.argument_name`` its name (None for none);
``grammar_hash`` covers the forms alone, so a grammar's hash does not depend on the argument file.
``Grammar.entrench(pairs)`` counts (winner, loser) choices in the grammar's store (``ConstructionStore.record_choices``)
and loads the engine with the store again, so the grammar reads with the scores the choices moved; nothing is taught or
installed again. The kernel's store cannot take a choice back, so an entrench whose load fails after the count leaves
the grammar spoiled: built again from the file and the kept picks (spec 2d: the scores are a function of those two),
never entrenched again.
"""

from __future__ import annotations

import enum
import hashlib
import json
import re
import weakref
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Final

from memory_kernel.runtime.api import Runtime, default_registry
from memory_kernel.runtime.constructions import spec_id
from memory_kernel.runtime.engine import RuntimeEngine
from memory_kernel.runtime.grammar import GrammarError, GrammarFile, install
from memory_kernel.runtime.lexicon import Lexicon, QuestionMap
from memory_kernel.runtime.store import ConstructionStore
from memory_kernel.runtime.teach import TeachRequest, confirm, teach

from construction_games import argument as argument_grammar
from construction_games.argument import Family, families
from construction_games.interview.kernel_shims import (
    StaleGrammar,
    check_engine,
    claim_engine,
    reload_engine,
)
from construction_games.interview.memory_store import InProcessWriter, NoGraph
from construction_games.interview.reader import (
    ANSWER_TEACHER,
    CHAT,
    AnswerForm,
    Reader,
    teach_answer_forms,
)
from construction_games.interview.schema import load_runtime_catalogue
from construction_games.interview.state import Fill, Receipt
from construction_games.seed.model import (
    Category,
    Form,
    Seed,
    Term,
    lookup_key,
    structural_problems,
)
from construction_games.seed.texts import SeedError

#: the runtimes' bonfire name, and who teaches the forms in which chat (the reader's answer teacher and chat)
BONFIRE = "construction-games-interview"
TEACHER = ANSWER_TEACHER
#: how a refusal begins when the kernel raised an error while teaching or confirming a form (not a problem it reported):
#: the error's type follows; its message is not kept
KERNEL_RAISED = "the kernel raised "


class _Shipped(enum.Enum):
    FILE = "the shipped argument grammar"


#: ``build_grammar``'s default ``argument``: the shipped argument grammar (``argument.load()``)
DEFAULT: Final = _Shipped.FILE
#: what ``build_grammar``'s ``argument`` takes: a grammar file, None for none, or ``DEFAULT``
ArgumentFile = GrammarFile | None | _Shipped


def _raised(exc: Exception) -> str:
    return f"{KERNEL_RAISED}{type(exc).__name__}"


def refused_file(exc: GrammarError) -> str:
    """The one line an entry point prints when the argument grammar file is refused (``build_grammar``'s
    ``GrammarError``): its problems counted, none shown."""
    n = len(exc.problems)
    return f"the argument grammar file was refused ({n} problem{'' if n == 1 else 's'}); no grammar was built"


def terms_in(text: str, terms: Sequence[Term]) -> tuple[Term, ...]:
    """The terms that occur in ``text``, in order of first occurrence, without duplicates. Both sides are compared as
    ``lookup_key`` gives them, so case, hyphens, en dashes and spacing do not matter ("Re-use", "re use", "RE–USE" all
    hold ``re-use``), and a term matches only on word boundaries: the characters before and after it are not letters or
    digits, so "fork" is not in "pitchfork". No inflection is matched: a plural or any other suffix glued to the term
    is part of another word ("forks" does not hold ``fork``). A possessive's apostrophe is not a letter, so "fork's"
    does hold ``fork``. It does not depend on a tagger, the engine, capitalisation or position."""
    haystack = lookup_key(text)
    found: list[tuple[int, int, Term]] = []
    for index, term in enumerate(terms):
        key = lookup_key(term.text)
        if not key:
            continue
        match = re.search(rf"(?<![^\W_]){re.escape(key)}(?![^\W_])", haystack)
        if match is not None and all(term is not t for _, _, t in found):
            found.append((match.start(), index, term))
    return tuple(term for _, _, term in sorted(found, key=lambda item: item[:2]))


@dataclass
class Grammar:
    """A built grammar: its hash, the runtime that holds every form, the form citations by construction spec id, what
    the kernel refused as ``(form text, reason)``, the seed's terms, the seed's categories by id (what a term's
    categories are resolved against), each taught form's spec ids by its text (``forms``: a main form's as ``confirm``
    returned them, an answer form's as the rows the store gained; a refused form is not there), the spec ids of the
    forms on trial (``trial``: empty here, set by ``growth.versions.build_version``), the spec ids of the answer
    forms (``answer_specs``: the reader gates on them; it holds every row an answer form's teach left in the store,
    a refused form's included), the sha256 and name of the argument grammar file installed (``argument``,
    ``argument_name``: None for none), the ids of that file's rows (``argument_ids``: a receipt names them apart,
    ``Reader``'s ``argument_rows``) and their families (``argument_families``, ``argument.families``: what the fold of a
    kept pick reads a loser's kind and word from); both empty for none."""

    hash: str
    runtime: Runtime
    cited: dict[str, tuple[Category, ...]]
    refused: list[tuple[str, str]]
    terms: tuple[Term, ...]
    categories: Mapping[str, Category]
    forms: dict[str, tuple[str, ...]] = field(default_factory=dict)
    trial: frozenset[str] = frozenset()
    answer_specs: frozenset[str] = frozenset()
    argument: str | None = None
    argument_name: str | None = None
    argument_ids: frozenset[str] = frozenset()
    argument_families: Mapping[str, Family] = field(default_factory=dict[str, Family])

    def categories_for(self, receipt: Receipt) -> tuple[Category, ...]:
        """The categories the form constructions named by ``receipt`` carry (each name mapped to its spec id with the
        kernel's ``spec_id``), in the receipt's order, without duplicates."""
        found: list[Category] = []
        for name in receipt.constructions:
            for category in self.cited.get(spec_id(name), ()):
                if category not in found:
                    found.append(category)
        return tuple(found)

    def cite(self, fill: Fill) -> tuple[Category, ...]:
        """What ``fill`` echoes: the categories of the constructions in its receipt (``categories_for``; none for a
        fill with no receipt, such as an agent-read one), then the categories of the terms found in its ``about``, then
        in its ``text`` (``terms_in``), without duplicates."""
        found = list(self.categories_for(fill.receipt)) if fill.receipt else []
        for words in (fill.about, fill.text):
            for term in terms_in(words, self.terms):
                for ref in term.categories:
                    category = self.categories.get(ref)
                    if category is not None and category not in found:
                        found.append(category)
        return tuple(found)

    def reader(self) -> Reader:
        """A new ``Reader`` over this grammar's runtime and answer forms, its receipts carrying this grammar's hash,
        whether they rest on a construction on trial (``trial``) and the argument file's rows apart from the forms
        (``argument_ids``). ``StaleGrammar`` when another grammar was built on the engine since this one, and when an
        ``entrench`` of it failed after counting (``entrench``)."""
        _spoiled(self.runtime.store)
        check_engine(self.runtime)
        return Reader(
            self.runtime,
            self.hash,
            answer_specs=self.answer_specs,
            trial=self.trial,
            argument_rows=self.argument_ids,
        )

    def entrench(self, pairs: Iterable[tuple[str, str]]) -> None:
        """Count ``pairs`` of (winner, loser) construction names as choices in this grammar's store, in one write
        (``ConstructionStore.record_choices``: a side with no stored row is skipped, as is a pair naming one
        construction twice), then load the engine with the store once, both under the engine's lock
        (``kernel_shims.reload_engine``), so it reads with the scores the choices moved. Nothing is taught or installed
        again. The engine holds this grammar afterwards: a grammar built on it since is stale from then on. No pairs:
        nothing is counted and the engine is not touched.

        A failure. A count that raises counts nothing (the store's write is all or nothing) and leaves the engine as
        it was: calling again is safe. A load that fails after the count (the kernel's ``RuntimeEngineError``) leaves
        the engine nobody's, and the store holds the choices: the kernel's store cannot take a choice back (its
        ``update`` keeps a live row's standing, and this project's writer keeps nothing apart from the store's rows),
        so entrenching again would count them twice. The grammar is then spoiled: ``entrench`` and ``reader`` raise
        ``StaleGrammar`` from then on, and the caller builds the grammar again from the file and folds the kept picks
        again (spec 2d: the scores are a function of the file and the kept picks), as a later analysis or server start
        does."""
        given = list(pairs)
        if not given:
            return
        store = self.runtime.store
        _spoiled(store)
        counted = False

        def count() -> None:
            nonlocal counted
            _ = store.record_choices(given)
            counted = True

        try:
            reload_engine(self.runtime, count)
        except BaseException:
            if counted:
                _SPOILED.add(store)
            raise


#: the stores an ``entrench`` counted choices in and then failed to load (``Grammar.entrench``): their grammars are
#: never read with nor entrenched again
_SPOILED: weakref.WeakSet[ConstructionStore] = weakref.WeakSet()
#: what a spoiled grammar raises
SPOILED = "an entrench of this grammar failed after counting its choices: build the grammar again"


def _spoiled(store: ConstructionStore) -> None:
    if store in _SPOILED:
        raise StaleGrammar(SPOILED)


def _canonical(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sorted(items: Iterable[object]) -> list[object]:
    """``items`` sorted by their canonical JSON (a list holding a dict or None does not sort in Python)."""
    return sorted(items, key=_canonical)


def grammar_hash(seed: Seed, trial: Iterable[Form] = ()) -> str:
    """The sha256 (hex) of the canonical JSON of the seed's and the trial's forms as ``(text, steps as (tool, args,
    category), answers)``, the terms as ``(text, topic, categories)``, each list sorted, and the sorted category ids.
    It does not depend on the order of declaration."""
    forms = [
        [form.text, [[s.tool, s.args, s.category] for s in form.steps], form.answers]
        for form in (*seed.forms, *trial)
    ]
    terms = [[t.text, t.topic, list(t.categories)] for t in seed.terms]
    payload = {
        "categories": sorted(c.id for c in seed.categories),
        "forms": _sorted(forms),
        "terms": _sorted(terms),
    }
    return hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()


def _runtime(engine: RuntimeEngine) -> Runtime:
    """A runtime on ``engine`` over the whole project catalogue (the seven state-change tools and the argument
    grammar's three) and an empty in-memory store (not started). It reads the primary analysis alone
    (``analyses=1``): the reader uses the primary's reading and the primary's reply frame only."""
    catalogue = load_runtime_catalogue()
    return Runtime(
        BONFIRE,
        engine,
        NoGraph(),
        default_registry(list(catalogue.tools)),
        store=ConstructionStore(InProcessWriter()),
        lexicon=Lexicon([], QuestionMap.load()),
        cards=catalogue.cards,
        analyses=1,
    )


def _categories(
    refs: Iterable[str | None], known: Mapping[str, Category]
) -> tuple[Category, ...]:
    """The categories ``refs`` name, in order, without duplicates, skipping None."""
    out: list[Category] = []
    for ref in refs:
        if ref is not None and known[ref] not in out:
            out.append(known[ref])
    return tuple(out)


def _teach_forms(
    runtime: Runtime,
    forms: Sequence[Form],
    known: Mapping[str, Category],
    cited: dict[str, tuple[Category, ...]],
    refused: list[tuple[str, str]],
    taught: dict[str, tuple[str, ...]],
) -> None:
    """Teach and confirm each form on ``runtime`` (the engine holds its grammar: the build's ``claim_engine`` block),
    recording in ``taught`` the spec ids ``confirm`` returned for it. An error raised while teaching or confirming one
    form refuses that form (``KERNEL_RAISED`` and the error's type) and the others are still taught."""
    for form in forms:
        body: list[str | dict[str, Any]] = [
            {"call": step.tool, "args": dict(step.args)} for step in form.steps
        ]
        request = TeachRequest([form.text], body, {}, TEACHER, CHAT)
        try:
            draft = teach(
                runtime.store, runtime.engine, request, registry=runtime.registry
            )
            if draft.problems:
                refused.append((form.text, "; ".join(draft.problems)))
                continue
            specs = list(
                confirm(runtime.store, runtime.engine, draft.draft_id, by=TEACHER)
            )
        except Exception as exc:  # one form's failure never ends the build
            refused.append((form.text, _raised(exc)))
            continue
        taught[form.text] = tuple(spec.id for spec in specs)
        categories = _categories((s.category for s in form.steps), known)
        for spec in specs:
            if categories:
                cited[spec.id] = categories


def _teach_answers(
    runtime: Runtime,
    forms: Sequence[Form],
    known: Mapping[str, Category],
    cited: dict[str, tuple[Category, ...]],
    refused: list[tuple[str, str]],
    taught: dict[str, tuple[str, ...]],
    answer_rows: set[str],
) -> None:
    """Teach each answer form on ``runtime`` with ``teach_answer_forms``, one form per call; a form's construction is
    the row the store gained, recorded in ``taught`` (its spec ids, sorted). Every row the store gained across an
    answer form's teach goes into ``answer_rows``, whether or not the teach returned: the kernel's ``confirm`` writes a
    row live before it reloads the engine, so a teach that raises can leave a live row, which must be gated as an
    answer form (fail closed) though the form itself is refused."""
    for form in forms:
        assert form.answers is not None  # only answer forms come here
        before = {spec.id for spec in runtime.store.all()}
        reason: str | None = None
        try:
            teach_answer_forms(
                runtime, [AnswerForm(form.text, form.steps[0].tool, form.answers)]
            )
        except ValueError as exc:  # the kernel's problems with the form
            reason = str(exc)
        except Exception as exc:  # one form's failure never ends the build
            reason = _raised(exc)
        gained = sorted(
            spec.id for spec in runtime.store.all() if spec.id not in before
        )
        answer_rows.update(gained)
        if reason is not None:
            refused.append((form.text, reason))
            continue
        taught[form.text] = tuple(gained)
        categories = _categories((s.category for s in form.steps), known)
        if not categories:
            continue
        for new_id in gained:
            cited[new_id] = categories


def build_grammar(
    seed: Seed,
    engine: RuntimeEngine,
    trial: Iterable[Form] = (),
    *,
    argument: ArgumentFile = DEFAULT,
) -> Grammar:
    """Build the grammar of ``seed`` and the ``trial`` forms on ``engine``, with the argument grammar file ``argument``
    installed first (``DEFAULT``: the shipped one; None: none), see the module docstring. ``SeedError`` for a seed or
    trial form with structural problems, raised before the engine is touched; the kernel's ``GrammarError`` for an
    argument file its door refuses (a refused file: no grammar comes back); the kernel's ``RuntimeEngineError`` for an
    engine fault, during the argument file's install as during the claim."""
    trial = tuple(trial)
    whole = replace(seed, forms=(*seed.forms, *trial))
    problems = structural_problems(whole)
    if problems:
        raise SeedError(f"the seed cannot be built: {'; '.join(problems)}")
    installed = argument_grammar.load() if isinstance(argument, _Shipped) else argument
    known = {category.id: category for category in seed.categories}
    cited: dict[str, tuple[Category, ...]] = {}
    refused: list[tuple[str, str]] = []
    taught: dict[str, tuple[str, ...]] = {}
    runtime = _runtime(engine)
    main_forms = [f for f in whole.forms if f.answers is None]
    answer_forms = [f for f in whole.forms if f.answers is not None]
    answer_rows: set[str] = set()
    with claim_engine(runtime):
        if installed is not None:
            _ = install(
                runtime.store,
                runtime.engine,
                installed,
                registry=runtime.registry,
                cards=runtime.cards,
            )
        _teach_forms(runtime, main_forms, known, cited, refused, taught)
        _teach_answers(
            runtime, answer_forms, known, cited, refused, taught, answer_rows
        )
    answer_specs = frozenset(answer_rows)
    return Grammar(
        grammar_hash(seed, trial),
        runtime,
        cited,
        refused,
        seed.terms,
        known,
        forms=taught,
        answer_specs=answer_specs,
        argument=None if installed is None else installed.sha256,
        argument_name=None if installed is None else installed.name,
        argument_ids=frozenset(
            row["id"] for row in installed.rows if isinstance(row.get("id"), str)
        )
        if installed is not None
        else frozenset(),
        argument_families=families(installed.rows) if installed is not None else {},
    )
