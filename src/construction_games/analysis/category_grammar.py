"""The category grammar: the constructions that read a fill's words into a shared category, on the runtime engine.

Path A (the probe: ``tests/analysis/test_categories.py::test_the_category_grammar_reads_fill_texts_on_the_engine``).
A category grammar is its own runtime over an in-memory store (``interview.memory_store``) with a one-tool catalogue,
``categorise(label)``; each phrasing of a category is taught as one slotless root (the kernel's ``teach`` and
``confirm``, one phrasing per request) whose body is ``categorise(label=<the category's id>)``. A fill's text is read
when the plan's root is one of a category's constructions and its one step is that call; its category is the one
whose construction the root is. The tool's argument carries the category's id, never its label: a label is a
model-written name, stored and shown, never used for membership. The probe, on ``en_core_web_sm``:

=====================================  ===============================================================================
check                                  result
=====================================  ===============================================================================
a slotless root teaches and reads      "takes forever" reads as its category
two phrasings of one category          "takes forever" and "is too slow" both read as one category
an unrelated text                      unread ("the release is fine")
tense and number of a verb             read: "took forever", "taking forever", "are too slow" (verbs are lemmas)
case and spacing                       read: "Takes Forever"; but a capitalised "Took" at the start is tagged with
                                       the lemma "took", so "Took forever" is a skeleton of its own (the tagger, K9)
number of a noun                       unread: "the teams are small" against "the team is small"
a final mark                           read: kernel 2.0.2 reads "takes forever." without its mark (K3; 2.0.1 did not)
a determiner clause                    "the team is small" reads as itself; "team is small" does not
a clause with a pronoun                "nobody owns it" reads as itself (no window repair: "it" is a literal there)
one word                               "slow" reads; "slower" does not
more words around a phrasing           unread: "far too slow", "takes forever and a day" (a root spans the whole text)
a one-slot root                        refused by ``teach``: with ``categorise(label)`` the body never names the slot
=====================================  ===============================================================================

So membership is by whole text, at the kernel's skeleton level (verbs as lemmas, case and spacing ignored), and two
categories of one grammar never share a skeleton: the kernel refuses the second at teach time, and the first keeps the
text (``test_the_first_category_taught_keeps_a_text_two_could_read``). A category taught later can therefore never take
a text from one taught before; adding a category only adds. For the same reason two phrasings of one skeleton in one
category cannot both be taught: ``categories`` keeps the first before a build. (A one-slot root would
need a second argument for its slot, which a probe with ``categorise(label, about)`` showed to work; it is not built.)

``build_categories(categories, engine)`` teaches the categories in the order given inside one
``kernel_shims.claim_engine`` block, every phrasing of each; a category one of whose phrasings the kernel refuses is
refused whole (``REFUSED_BY_KERNEL``; ``KERNEL_RAISED`` when the kernel raised another error than an engine fault),
and the build goes on. The kernel's ``RuntimeEngineError`` ends the build. ``teachable(categories, engine)`` teaches
them the same way but one phrasing at a time, and keeps the phrasings the kernel teaches (``Kept``): a refused phrasing
is skipped and counted, never the category (the conversion of the seed's phrasings, ``scripts/convert_seed.py``). A grammar holds the categories of one
topic and state (the caller groups them), and like every grammar it is valid until another grammar is built on its
engine: the interview grammar built before it is stale from then on, and it is stale once another is built (K5).

``CategoryReader.read(text)`` gives the category ``text`` reads as, or None. The text is planned once, as written, on a
fixed turn (speaker ``person``, chat ``categories``, an empty window); a text that is blank once its trailing run of
``.``, ``!`` and whitespace is dropped (``reader.without_final_marks``, the project's rule for what it sends) or that
holds a kernel mark (``reader.KERNEL_MARKS``) is never planned. The
plan is walked the kernel's own way: its pending ``categorise`` step is resumed as committed with the value None until
the plan ends, and the text reads only when it ends ``answered``. A read runs inside ``kernel_shims.engine_held``
(``StaleGrammar`` when the engine holds another grammar now), never writes standing, and never loads a grammar. An
engine failure raises ``reader.EngineUnavailable``, without the kernel's error as cause or context; any other
exception leaves the text unread, logged with its type alone.

Privacy: phrasings and labels come from people's words through a model. Log lines and messages hold no phrasing,
label, text, construction name or spec id (the kernel derives those from a phrasing's words).
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import json
import logging
import threading
from collections import Counter
from collections.abc import Coroutine, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any, Literal

from memory_kernel.runtime.api import Runtime, default_registry
from memory_kernel.runtime.catalogue import parse_catalogue
from memory_kernel.runtime.constructions import spec_id
from memory_kernel.runtime.engine import RuntimeEngine, RuntimeEngineError
from memory_kernel.runtime.executor import Turn
from memory_kernel.runtime.lexicon import Lexicon, QuestionMap
from memory_kernel.runtime.store import ConstructionStore
from memory_kernel.runtime.teach import TeachRequest, confirm, teach

from construction_games.interview.kernel_shims import (
    check_engine,
    claim_engine,
    engine_held,
)
from construction_games.interview.memory_store import InProcessWriter, NoGraph
from construction_games.interview.reader import (
    ENGINE_FAILURE,
    KERNEL_MARKS,
    MAX_RESUMES,
    SPEAKER,
    EngineUnavailable,
    without_final_marks,
)

if TYPE_CHECKING:
    from memory_kernel.runtime.api import TurnPlan

log = logging.getLogger(__name__)

Source = Literal["seed", "batch"]


@dataclass(frozen=True)
class Category:
    """A shared category (``analysis.categories``, which keeps them): its id, its label (a name a model or the seed
    wrote, shown, never used for membership), the state and topic it belongs to, its phrasings (the texts its
    constructions read; none for a seed category), where it came from, and the grammar version it was added under."""

    id: str
    label: str
    state: str
    topic: str
    forms: tuple[str, ...]
    source: Source
    since: str


#: the category grammar's one tool; its ``label`` is the category's id
TOOL = "categorise"
CATALOGUE: dict[str, Any] = {
    "schema_version": "kernel-catalogue/v1",
    "tools": [
        {
            "name": TOOL,
            "description": "Assign a fill the shared category its words belong to.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "label": {"type": "string", "description": "the category's id"}
                },
                "required": ["label"],
            },
            "x-args": {"label": {"role": "attribute"}},
            "x-side-effect": True,
            "x-consent": "speaker_turn",
        }
    ],
}
#: the runtime's bonfire name, who teaches the phrasings, and the chat they are taught and read in
BONFIRE = "construction-games-categories"
TEACHER = "interviewer"
CHAT = "categories"
#: why a build refused a category: fixed sentences that quote nothing from it
REFUSED_BY_KERNEL = "a phrasing of it was refused by the kernel"
KERNEL_RAISED = "the kernel raised while teaching a phrasing of it"


@dataclass(frozen=True)
class Kept:
    """What a check kept of categories' phrasings: each category's kept phrasings by its id, in their order, and the
    phrasings it skipped, counted by fixed reason (no phrasing is named)."""

    phrasings: dict[str, tuple[str, ...]]
    skipped: dict[str, int]


@dataclass
class CategoryGrammar:
    """A built category grammar: its runtime, each taught phrasing's spec id mapped to its category's id (``cited``:
    the categories the build accepted), every category given by id, and the refused ones with a fixed reason."""

    runtime: Runtime
    cited: dict[str, str]
    categories: dict[str, Category]
    refused: dict[str, str]

    def reader(self) -> CategoryReader:
        """A new reader of this grammar. ``StaleGrammar`` when another grammar was built on the engine since."""
        check_engine(self.runtime)
        return CategoryReader(self.runtime, self.cited, self.categories)


def _runtime(engine: RuntimeEngine) -> Runtime:
    """A runtime on ``engine`` over the one-tool catalogue and an empty in-memory store (not started)."""
    catalogue = parse_catalogue(
        json.dumps(CATALOGUE).encode("utf-8"), "category-catalogue"
    )
    runtime = Runtime(
        BONFIRE,
        engine,
        NoGraph(),
        default_registry(list(catalogue.tools)),
        store=ConstructionStore(InProcessWriter()),
        lexicon=Lexicon([], QuestionMap.load()),
        cards=catalogue.cards,
    )
    runtime.record_standing = False
    return runtime


def _teach(runtime: Runtime, category: Category) -> tuple[str | None, list[str]]:
    """Teach and confirm each phrasing of ``category``: the refusal's reason (None when every phrasing was taught) and
    the spec ids ``confirm`` returned. The kernel's ``RuntimeEngineError`` is raised: a fault, never a verdict."""
    specs: list[str] = []
    for form in category.forms:
        body: list[str | dict[str, Any]] = [
            {"call": TOOL, "args": {"label": category.id}}
        ]
        request = TeachRequest([form], body, {}, TEACHER, CHAT)
        try:
            draft = teach(
                runtime.store, runtime.engine, request, registry=runtime.registry
            )
            if draft.problems:
                return REFUSED_BY_KERNEL, specs
            confirmed = confirm(
                runtime.store, runtime.engine, draft.draft_id, by=TEACHER
            )
        except RuntimeEngineError:
            raise
        except Exception as exc:  # one category's failure never ends the build
            log.warning(
                "categories: the kernel raised %s while teaching a phrasing",
                type(exc).__name__,
            )
            return KERNEL_RAISED, specs
        specs += [spec.id for spec in confirmed]
    return None, specs


def build_categories(
    categories: Sequence[Category], engine: RuntimeEngine
) -> CategoryGrammar:
    """The category grammar of ``categories`` on ``engine`` (see the module docstring)."""
    runtime = _runtime(engine)
    cited: dict[str, str] = {}
    refused: dict[str, str] = {}
    with claim_engine(runtime):
        for category in categories:
            reason, specs = _teach(runtime, category)
            if reason is not None:
                refused[category.id] = reason
            else:
                cited.update(dict.fromkeys(specs, category.id))
    given = {category.id: category for category in categories}
    return CategoryGrammar(runtime, cited, given, refused)


def teachable(categories: Sequence[Category], engine: RuntimeEngine) -> Kept:
    """The phrasings of ``categories`` the kernel teaches: taught in the order given, in one runtime over an in-memory
    store inside one ``kernel_shims.claim_engine`` block, as ``build_categories`` teaches them, but one phrasing at a
    time (``_teach`` of the category with that phrasing alone). A phrasing the kernel refuses (``REFUSED_BY_KERNEL``) or
    raises on (``KERNEL_RAISED``) is skipped and counted, and the category's other phrasings are still taught; so a
    build of the kept phrasings, in that order, teaches every one. The kernel's ``RuntimeEngineError`` is raised. Like
    a grammar, one call holds the categories of one topic and state (the caller groups them)."""
    runtime = _runtime(engine)
    kept: dict[str, tuple[str, ...]] = {}
    skipped: Counter[str] = Counter()
    with claim_engine(runtime):
        for category in categories:
            taught: list[str] = []
            for form in category.forms:
                reason, _ = _teach(runtime, replace(category, forms=(form,)))
                if reason is None:
                    taught.append(form)
                else:
                    skipped[reason] += 1
            kept[category.id] = tuple(taught)
    return Kept(kept, dict(skipped))


async def _walk(
    runtime: Runtime, text: str, cited: Mapping[str, str]
) -> tuple[TurnPlan, str | None]:
    """The plan of ``text`` and the id of the category it reads as: its root is a category's construction, its reading
    complete, every pending step that category's ``categorise`` call, and the plan ends ``answered``; else None."""
    turn = Turn(
        text=text,
        speaker=SPEAKER,
        addressee=None,
        participants=(SPEAKER,),
        chat_id=CHAT,
        message_id=None,
    )
    first = await runtime.plan(turn, window=0)
    root = first.reading.get("root")
    found = cited.get(spec_id(root)) if isinstance(root, str) else None
    if (
        found is None
        or first.status != "needs_tools"
        or first.reading.get("complete") is not True
    ):
        return first, None
    plan = first
    for _ in range(MAX_RESUMES):
        pending = list(plan.tool_steps)
        if plan.status != "needs_tools" or not pending:
            break
        if any(
            step.get("tool") != TOOL or step.get("args") != {"label": found}
            for step in pending
        ):
            return first, None
        results = [
            {
                "step_id": step.get("step_id"),
                "tool": step.get("tool"),
                "args": step.get("args"),
                "verdict": "committed",
                "value": None,
            }
            for step in pending
        ]
        plan = await runtime.resume(plan.plan_id, results)
    return first, found if plan.status == "answered" else None


class CategoryReader:
    """Reads fill texts with a category grammar (see the module docstring). It runs the kernel's coroutines on a worker
    thread of its own, started on the first read and stopped by ``close``, so ``read`` works whether or not the caller
    is inside a running event loop."""

    def __init__(
        self,
        runtime: Runtime,
        cited: Mapping[str, str],
        categories: Mapping[str, Category],
    ) -> None:
        self._runtime: Runtime = runtime
        self._cited: dict[str, str] = dict(cited)
        self._categories: dict[str, Category] = dict(categories)
        runtime.record_standing = False
        self._lock: threading.Lock = threading.Lock()
        self._pool: concurrent.futures.ThreadPoolExecutor | None = None

    def read(self, text: str) -> Category | None:
        """The category ``text`` reads as, or None. ``StaleGrammar`` when the engine holds another grammar now,
        ``EngineUnavailable`` when the engine fails."""
        # the walk, or the type name of the engine's error
        result: tuple[TurnPlan, str | None] | str
        with engine_held(self._runtime):
            if not without_final_marks(text).strip() or any(
                char in KERNEL_MARKS for char in text
            ):
                return None
            try:
                result = self._run(_walk(self._runtime, text, self._cited))
            except concurrent.futures.CancelledError:
                raise  # the reader's own worker stopped under a read: plumbing, not a text
            except RuntimeEngineError as exc:
                result = type(exc).__name__
            except Exception as exc:  # noqa: BLE001 - a text the kernel fails on is unread
                log.warning("categories: a text was not read: %s", type(exc).__name__)
                return None
        # raised outside the except, so the kernel's error is neither cause nor context
        if isinstance(result, str):
            raise _engine_failed(result)
        first, found = result
        if any(str(d).startswith(ENGINE_FAILURE) for d in first.diagnostics):
            raise _engine_failed(RuntimeEngineError.__name__)
        return self._categories.get(found) if found is not None else None

    def close(self) -> None:
        """Stop the worker thread; a later ``read`` starts it again."""
        with self._lock:
            pool, self._pool = self._pool, None
        if pool is not None:
            pool.shutdown(wait=True)

    def _run[T](self, coro: Coroutine[Any, Any, T]) -> T:
        """Run ``coro`` to its end on the worker thread, in an event loop of its own."""
        try:
            with self._lock:
                if self._pool is None:
                    self._pool = concurrent.futures.ThreadPoolExecutor(
                        max_workers=1, thread_name_prefix="category-reader"
                    )
                pool = self._pool
            future = pool.submit(asyncio.run, coro)
        except BaseException:
            coro.close()
            raise
        return future.result()


def _engine_failed(kind: str) -> EngineUnavailable:
    log.warning("categories: the runtime engine failed (%s); nothing was read", kind)
    return EngineUnavailable(f"the runtime engine failed ({kind}); nothing was read")
