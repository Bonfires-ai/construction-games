"""A seed turned into the grammar the reader and the harness use: the one way a grammar is built in this project.

``build_grammar(seed, engine, trial)`` builds two runtimes on ``engine`` over the project catalogue, each over an
in-memory store (``interview.memory_store``: nothing is written to disk):

* the main runtime. Each term becomes a one-word noun-phrase filler ``concept.<slug>`` (``model.concept_id``). A term
  whose bare compiled pattern is a marked verb never applies on kernel 2.0.1 (ledger K1), so its compiled filler is
  rewritten by ``kernel_shims.unmark_term_filler`` and registered with ``kernel_shims.register_extras`` (added after
  every load by ``reading_with``); any other term is stored as an ordinary row. Then each form without ``answers``
  (the seed's, then the trial's, in the order given) is taught and confirmed with the kernel's ``teach`` and
  ``confirm``, its steps in order as a structured body;
* the answers runtime, only when an answer form is given: each answer form taught by
  ``reader.teach_answer_forms``, one form per call, after the main runtime's block has ended (never nested).

What the kernel refuses (a term filler that does not compile, a form ``teach`` refuses, an answer form
``teach_answer_forms`` refuses) is recorded in ``Grammar.refused`` with the kernel's reason (for an answer form, the
message of ``teach_answer_forms``'s ``ValueError``, which carries the kernel's problems) and the build goes on. A seed
with structural problems (``model.structural_problems``, over the seed's and the trial's forms) raises ``SeedError``
before the engine is touched. Quotations are not checked here: callers run ``Seed.problems(texts)``.

Citations. ``Grammar.cited`` maps a construction's spec id to the categories it carries: a taught form's steps'
categories, in step order, without duplicates and skipping steps with none, and a term's categories. A receipt names
the construction, not the step, so a reading of a two-step form leads to both steps' categories. The map is the
source; nothing is written into the kernel's ``provenance`` for it.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

import pyfcg
from memory_kernel.runtime.api import Runtime, default_registry
from memory_kernel.runtime.constructions import (
    CompileError,
    CxnSpec,
    compile_spec,
    spec_id,
)
from memory_kernel.runtime.engine import RuntimeEngine
from memory_kernel.runtime.lexicon import Lexicon, QuestionMap
from memory_kernel.runtime.normalise import VERB_CLOSE, VERB_OPEN
from memory_kernel.runtime.store import ConstructionStore
from memory_kernel.runtime.teach import TeachRequest, confirm, teach

from construction_games.interview.kernel_shims import (
    reading_with,
    register_extras,
    unmark_term_filler,
)
from construction_games.interview.memory_store import InProcessWriter, NoGraph
from construction_games.interview.reader import (
    ANSWER_TEACHER,
    CHAT,
    AnswerForm,
    Reader,
    teach_answer_forms,
)
from construction_games.interview.schema import load_catalogue
from construction_games.interview.state import Receipt
from construction_games.seed.model import (
    Category,
    Form,
    Seed,
    Term,
    concept_id,
    structural_problems,
)
from construction_games.seed.texts import SeedError

#: the runtimes' bonfire name, and who teaches the forms in which chat (the reader's answer teacher and chat)
BONFIRE = "construction-games-interview"
TEACHER = ANSWER_TEACHER


@dataclass
class Grammar:
    """A built grammar: its hash, the main runtime, the answers runtime (None when no answer form was given), the
    citations by construction spec id, and what the kernel refused as ``(form or term text, reason)``."""

    hash: str
    runtime: Runtime
    answers: Runtime | None
    cited: dict[str, tuple[Category, ...]]
    refused: list[tuple[str, str]]

    def categories_for(self, receipt: Receipt) -> tuple[Category, ...]:
        """The categories the constructions named by ``receipt`` carry (each name mapped to its spec id with the
        kernel's ``spec_id``), in the receipt's order, without duplicates."""
        found: list[Category] = []
        for name in receipt.constructions:
            for category in self.cited.get(spec_id(name), ()):
                if category not in found:
                    found.append(category)
        return tuple(found)

    def reader(self) -> Reader:
        """A new ``Reader`` over this grammar's runtimes, its receipts carrying this grammar's hash."""
        return Reader(self.runtime, self.hash, answers=self.answers)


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
    """A runtime on ``engine`` over the project catalogue and an empty in-memory store (not started)."""
    catalogue = load_catalogue()
    return Runtime(
        BONFIRE,
        engine,
        NoGraph(),
        default_registry(list(catalogue.tools)),
        store=ConstructionStore(InProcessWriter()),
        lexicon=Lexicon([], QuestionMap.load()),
        cards=catalogue.cards,
    )


def _term_spec(term: Term) -> CxnSpec:
    return CxnSpec(
        id=concept_id(term.text),
        kind="mined",
        unit="filler",
        fills="np",
        status="live",
        form=[term.text],
        meaning=[["name-span", "?x", "?l", "?r"]],
    )


def _verb_marked(cxn: pyfcg.Construction) -> bool:
    """Whether a compiled filler's ``#form`` pattern holds a verb mark (ledger K1)."""
    for unit in cxn.conditional_pole:
        for element in unit:
            sequences = element.get("#form") if isinstance(element, dict) else None
            for sequence in sequences or []:
                if (
                    sequence
                    and sequence[0] == "sequence"
                    and isinstance(sequence[1], str)
                ):
                    if VERB_OPEN in sequence[1] or VERB_CLOSE in sequence[1]:
                        return True
    return False


def _categories(
    refs: Iterable[str | None], known: Mapping[str, Category]
) -> tuple[Category, ...]:
    """The categories ``refs`` name, in order, without duplicates, skipping None."""
    out: list[Category] = []
    for ref in refs:
        if ref is not None and known[ref] not in out:
            out.append(known[ref])
    return tuple(out)


def _add_terms(
    runtime: Runtime,
    terms: Sequence[Term],
    known: Mapping[str, Category],
    cited: dict[str, tuple[Category, ...]],
    refused: list[tuple[str, str]],
) -> list[pyfcg.Construction]:
    """Store each term's filler, or shim it (K1); returns the shimmed constructions, to be registered."""
    extras: list[pyfcg.Construction] = []
    for term in terms:
        spec = _term_spec(term)
        try:
            # compile_spec, never the store's cached ``compiled``: the shim changes the construction in place
            cxns = compile_spec(spec).cxns
        except CompileError as exc:
            refused.append((term.text, str(exc)))
            continue
        if len(cxns) == 1 and _verb_marked(cxns[0]):
            extras.append(unmark_term_filler(cxns[0], term.text))
        else:
            runtime.store.put(spec)
        categories = _categories(term.categories, known)
        if categories:
            cited[spec.id] = categories
    return extras


def _teach_forms(
    runtime: Runtime,
    forms: Sequence[Form],
    known: Mapping[str, Category],
    cited: dict[str, tuple[Category, ...]],
    refused: list[tuple[str, str]],
) -> None:
    """Teach and confirm each form on ``runtime``, inside one ``reading_with`` block."""
    with reading_with(runtime):
        for form in forms:
            body: list[str | dict[str, Any]] = [
                {"call": step.tool, "args": dict(step.args)} for step in form.steps
            ]
            request = TeachRequest([form.text], body, {}, TEACHER, CHAT)
            draft = teach(
                runtime.store, runtime.engine, request, registry=runtime.registry
            )
            if draft.problems:
                refused.append((form.text, "; ".join(draft.problems)))
                continue
            for spec in confirm(
                runtime.store, runtime.engine, draft.draft_id, by=TEACHER
            ):
                categories = _categories((s.category for s in form.steps), known)
                if categories:
                    cited[spec.id] = categories


def _teach_answers(
    runtime: Runtime,
    forms: Sequence[Form],
    known: Mapping[str, Category],
    cited: dict[str, tuple[Category, ...]],
    refused: list[tuple[str, str]],
) -> None:
    """Teach each answer form on ``runtime`` with ``teach_answer_forms``, one form per call; a form's construction is
    the row the store gained."""
    for form in forms:
        assert form.answers is not None  # only answer forms come here
        before = {spec.id for spec in runtime.store.all()}
        try:
            teach_answer_forms(
                runtime, [AnswerForm(form.text, form.steps[0].tool, form.answers)]
            )
        except ValueError as exc:
            refused.append((form.text, str(exc)))
            continue
        categories = _categories((s.category for s in form.steps), known)
        if not categories:
            continue
        for spec in runtime.store.all():
            if spec.id not in before:
                cited[spec.id] = categories


def build_grammar(
    seed: Seed, engine: RuntimeEngine, trial: Iterable[Form] = ()
) -> Grammar:
    """Build the grammar of ``seed`` and the ``trial`` forms on ``engine`` (see the module docstring). ``SeedError``
    for a seed or trial form with structural problems, raised before the engine is touched."""
    trial = tuple(trial)
    whole = replace(seed, forms=(*seed.forms, *trial))
    problems = structural_problems(whole)
    if problems:
        raise SeedError(f"the seed cannot be built: {'; '.join(problems)}")
    known = {category.id: category for category in seed.categories}
    cited: dict[str, tuple[Category, ...]] = {}
    refused: list[tuple[str, str]] = []
    main = _runtime(engine)
    extras = _add_terms(main, seed.terms, known, cited, refused)
    _teach_forms(
        main, [f for f in whole.forms if f.answers is None], known, cited, refused
    )
    register_extras(main, extras)
    answer_forms = [f for f in whole.forms if f.answers is not None]
    answers: Runtime | None = None
    if answer_forms:
        answers = _runtime(engine)
        _teach_answers(answers, answer_forms, known, cited, refused)
    return Grammar(grammar_hash(seed, trial), main, answers, cited, refused)
