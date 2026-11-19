"""The reader: one turn of text into the ``Read``s the state fold consumes, with no model involved.

A turn is split into sentences by a fixed rule (``split_sentences``). A sentence that begins with the token ``yes`` or
``no`` is a reply, peeled off by the reader whatever the grammar holds; the token ends at the end of the sentence, at
whitespace, or at punctuation other than a joiner (``-``, ``‐``, ``‑``, ``'``, ``’``) followed by a letter or digit,
so "No-one" is no reply. What follows a reply token, when it holds more than punctuation and whitespace, goes through
the same path again (a second reply token is a second reply).

This project has statement forms only. A sentence that, once its trailing run of ``.``, ``!`` and whitespace is
stripped, ends in ``?`` is a question: it is unread and never handed to the kernel (the same for what follows a reply
token). A sentence holding one of the kernel's sentinel or verb-mark characters (``⟦ ⟧ ⟪ ⟫``) is unread and never
planned, as is one of marks alone.

Every other sentence is planned once by the runtime grammar (``Runtime.plan``), on a fixed turn (speaker ``person``,
chat ``interview``, an empty turn window), so a reading never depends on who spoke or on earlier reads. The main
grammar's work for one turn runs inside one ``kernel_shims.reading_with`` block (K5): the engine holds this reader's
grammar for every sentence of the turn, whichever runtime loaded it last. The text handed to ``plan`` is the sentence
without its trailing run of ``.``, ``!`` and whitespace (K3: a taught root does not read a sentence that ends in a mark,
and a trailing slot takes the mark into its text). ``Read.sentence`` and ``Receipt.span`` keep the sentence as written.

Answer forms. A short answer to a follow-up names no topic ("because of the handoffs"), so the main grammar leaves it
unread. Answer forms (``AnswerForm``, taught with ``teach_answer_forms``) live in a second small runtime store, the
reader's ``answers`` runtime, each a one-step body calling its tool with ``about`` set to the literal ``ASKED_ABOUT``.
The answers are loaded only for a read that has ``asked``, and only for a sentence the main grammar left unread: once
the main block has ended (never nested inside it), the turn's unread sentences are planned again, as the same stripped
text on the same fixed turn, inside one ``reading_with`` block of the answers runtime. Such a reading counts only when
every effect's tool answers ``asked[0]`` (``schema.TOOL_STATE``); then each effect's ``about`` is ``asked[1]``, its
receipt names the answers' constructions, this reader's grammar hash and the asked state. Any other reading leaves the
sentence unread. Replies, questions and sentences with kernel marks never reach the answers; an engine failure in
their block raises as in the main block. With ``asked`` None, or an ``asked[1]`` with no words, the answers are never
consulted. The next turn's main block loads the main grammar again.

A sentence is read when the plan needs tools, its reading is complete, every tool op of its program is a step of a
procedure (the only shape the reader's step order is checked against: a tool op outside any procedure makes the
sentence unread), every argument resolves to a non-empty string, every effect has an ``about`` and a ``text``, and the
plan's pending step is the first effect. The kernel plans one pending step at a time, so the arguments of every step
are resolved from the plan's program and the values its execution bound (``memory_results``; K4). The reader never
resumes a plan and turns the standing writes of both runtimes off: a read never writes to a store.

Failures. An exception from splitting, normalising or planning one sentence makes that sentence unread, logged at
WARNING with the exception type and no text from the turn. An engine failure is not a reading: a plan whose diagnostics
carry the kernel's engine-failure marker, a ``RuntimeEngineError`` out of ``plan``, or an engine failure while loading
the grammar raises ``EngineUnavailable`` (one WARNING, no turn text, and no trace of the kernel's error: neither
``__cause__`` nor ``__context__``, whose message can quote the turn); the caller keeps the turn and reads it again
later. The reader's own plumbing (the private event loop it runs the kernel on) raises when it fails.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import logging
import re
import threading
import unicodedata
from collections.abc import Coroutine, Mapping, Sequence
from contextlib import ExitStack
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Literal

from memory_kernel.runtime.constructions import spec_id
from memory_kernel.runtime.engine import RuntimeEngineError
from memory_kernel.runtime.executor import VALUE_SPECS, Turn
from memory_kernel.runtime.normalise import (
    SENTINEL_END,
    SENTINEL_START,
    VERB_CLOSE,
    VERB_OPEN,
)
from memory_kernel.runtime.program import Const, OpSpec, Program, Var
from memory_kernel.runtime.teach import TeachRequest, confirm, teach

from construction_games.interview.kernel_shims import reading_with
from construction_games.interview.schema import TOOL_STATE
from construction_games.interview.state import Effect, Read, Receipt

if TYPE_CHECKING:
    from memory_kernel.runtime.api import Runtime, TurnPlan

log = logging.getLogger(__name__)

#: the fixed turn every sentence is planned on: no person id reaches the kernel
SPEAKER = "person"
CHAT = "interview"
#: the reply tokens the reader peels off a sentence's start
REPLIES: tuple[Literal["yes", "no"], ...] = ("yes", "no")
#: punctuation that, followed by a letter or digit, joins a reply token into a word ("No-one", "no'")
JOINERS = frozenset("-‐‑'’")
#: the prefix of the diagnostic ``Runtime.plan`` gives a turn the engine failed (``api.Runtime._plan``)
ENGINE_FAILURE = "runtime engine:"
#: characters the kernel's normaliser reserves for the text's edges and verbs: a sentence holding one is never planned
KERNEL_MARKS = frozenset({SENTINEL_START, SENTINEL_END, VERB_OPEN, VERB_CLOSE})
#: a sentence ends at a mark followed by whitespace, or at a newline
_BOUNDARY = re.compile(r"(?<=[.!?])\s+|\n")
#: K3: the trailing run stripped from a sentence before it is planned (a ``?`` stays)
_FINAL_MARKS = re.compile(r"[.!\s]+$")
#: the literal an answer form's step gives as ``about``; a counted answer carries the asked about key instead
ASKED_ABOUT = "asked"
#: who teaches and confirms the answer forms (the kernel's teach names a teacher and a chat)
ANSWER_TEACHER = "interviewer"
#: a ``{Name}`` slot in a form, as the kernel's teach finds them
_SLOT = re.compile(r"\{([^{}]*)\}")
#: a reader's default ``trial``: no construction is on trial
NOTHING_ON_TRIAL: frozenset[str] = frozenset()


class EngineUnavailable(RuntimeError):
    """The runtime engine failed while a turn was read, so no reading was made. Its message names the failure type and
    holds no text from the turn."""


def split_sentences(text: str) -> list[tuple[str, tuple[int, int]]]:
    """The sentences of ``text`` with their ``(start, end)`` in it: split after ``.``, ``!`` or ``?`` followed by
    whitespace, and at every newline; each sentence stripped of surrounding whitespace, and an empty one dropped."""
    out: list[tuple[str, tuple[int, int]]] = []
    start = 0
    for boundary in _BOUNDARY.finditer(text):
        _add_sentence(text, start, boundary.start(), out)
        start = boundary.end()
    _add_sentence(text, start, len(text), out)
    return out


def _add_sentence(
    text: str, start: int, end: int, out: list[tuple[str, tuple[int, int]]]
) -> None:
    piece = text[start:end]
    if not piece.strip():
        return
    left = start + len(piece) - len(piece.lstrip())
    right = start + len(piece.rstrip())
    out.append((text[left:right], (left, right)))


def _is_punctuation(char: str) -> bool:
    return unicodedata.category(char).startswith("P")


def _reply(sentence: str) -> Literal["yes", "no"] | None:
    """The reply token ``sentence`` begins with (see the module docstring), or None."""
    for word in REPLIES:
        n = len(word)
        if sentence[:n].lower() != word:
            continue
        if len(sentence) == n or sentence[n].isspace():
            return word
        if not _is_punctuation(sentence[n]):
            continue
        joined = (
            sentence[n] in JOINERS
            and n + 1 < len(sentence)
            and sentence[n + 1].isalnum()
        )
        if not joined:
            return word
    return None


def _rest(sentence: str, after: int) -> int | None:
    """Where the words after a reply token begin, or None when only punctuation and whitespace follow it."""
    for index in range(after, len(sentence)):
        char = sentence[index]
        if not (char.isspace() or _is_punctuation(char)):
            return index
    return None


def _strip_final_mark(sentence: str) -> str:
    """K3 (``SHIMS["strip_final_mark"]``): the text a sentence is planned as, without its trailing run of ``.``, ``!``
    and whitespace."""
    return _FINAL_MARKS.sub("", sentence)


def _program(meaning: list[list[object]]) -> Program:
    """A plan's program (``TurnPlan.program``) as the kernel's ``Program``. The kernel annotates ``from_json``'s
    argument as a bare ``list[list]``, which the checker reads as partly unknown; the result is typed here."""
    program: Program = Program.from_json(meaning)  # pyright: ignore[reportUnknownMemberType]
    return program


def _op_index(step: Mapping[str, object]) -> int:
    """The op index of a plan's tool step, from its id ``<plan id>:<op index>:<occurrence>``."""
    step_id = step.get("step_id")
    if not isinstance(step_id, str):
        raise ValueError("a tool step without a string step_id")
    return int(step_id.split(":")[-2])


def _unread(sentence: str) -> Read:
    return Read(sentence=sentence, effects=(), reply=None, unread=True)


def _specs_of(runtime: Runtime) -> Mapping[str, OpSpec]:
    return {**runtime.registry.specs, **VALUE_SPECS}


@dataclass(frozen=True)
class AnswerForm:
    """A short answer that names no topic, such as ``AnswerForm("because of {Y}", "ground", "reason")``: read only
    when ``state`` was asked, as a call of ``tool`` (which must answer ``state``) whose ``text`` is the form's one
    slot."""

    text: str
    tool: str
    state: str


def teach_answer_forms(runtime: Runtime, forms: Sequence[AnswerForm]) -> None:
    """Teach and confirm each form on ``runtime`` (a reader's ``answers`` runtime) with the kernel's ``teach`` and
    ``confirm``, inside ``reading_with(runtime)``: one form, a one-step body calling the form's tool with ``about`` the
    literal ``ASKED_ABOUT`` and ``text`` the form's slot. Every form is checked before any is taught: ``ValueError``
    when a form's tool does not answer its state (``schema.TOOL_STATE``) or the form has other than one slot. A form
    ``teach`` refuses raises ``ValueError`` with the kernel's problems (about the form, never about a person); the forms
    before it stay taught."""
    slots: list[str] = []
    for form in forms:
        if TOOL_STATE.get(form.tool) != form.state:
            raise ValueError(
                f"answer form {form.text!r}: the tool {form.tool!r} does not answer {form.state!r}"
            )
        found = [match.group(1) for match in _SLOT.finditer(form.text)]
        if len(found) != 1:
            raise ValueError(
                f"answer form {form.text!r}: an answer form has one slot, not {len(found)}"
            )
        slots.append(found[0].strip())
    with reading_with(runtime):
        for form, slot in zip(forms, slots, strict=True):
            body: list[str | dict[str, object]] = [
                {
                    "call": form.tool,
                    "args": {"about": ASKED_ABOUT, "text": f"{{{slot}}}"},
                }
            ]
            request = TeachRequest([form.text], body, {}, ANSWER_TEACHER, CHAT)
            draft = teach(
                runtime.store, runtime.engine, request, registry=runtime.registry
            )
            if draft.problems:
                raise ValueError(
                    f"answer form {form.text!r} was not taught: {'; '.join(draft.problems)}"
                )
            _ = confirm(
                runtime.store, runtime.engine, draft.draft_id, by=ANSWER_TEACHER
            )


@dataclass(frozen=True)
class _Job:
    """A sentence to plan: as written, its span in the turn, and the text handed to ``plan``."""

    sentence: str
    span: tuple[int, int]
    planned: str


class Reader:
    """Reads a turn with ``runtime``'s grammar, and a short answer with ``answers``' answer forms (see the module
    docstring); ``grammar`` is the grammar version's hash every receipt carries. ``trial`` holds the spec ids of the
    constructions on trial in that version (``growth.versions``): a receipt is ``trial`` when any construction name it
    carries maps (the kernel's ``spec_id``) to one of them, in either runtime.

    The reader turns the standing writes of ``runtime`` and ``answers`` off (``record_standing = False``). It runs the
    kernel's coroutines on a private event loop in a worker thread of its own, started on the first read and stopped by
    ``close``, so ``read`` is synchronous and works whether or not the caller is inside a running event loop."""

    def __init__(
        self,
        runtime: Runtime,
        grammar: str,
        answers: Runtime | None = None,
        trial: frozenset[str] = NOTHING_ON_TRIAL,
    ) -> None:
        self._runtime: Runtime = runtime
        self._answers: Runtime | None = answers
        self._grammar: str = grammar
        self._trial: frozenset[str] = frozenset(trial)
        runtime.record_standing = False
        self._specs: Mapping[str, OpSpec] = _specs_of(runtime)
        self._answer_specs: Mapping[str, OpSpec] = {}
        if answers is not None:
            answers.record_standing = False
            self._answer_specs = _specs_of(answers)
        self._lock: threading.Lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None

    def read(self, text: str, asked: tuple[str, str] | None = None) -> list[Read]:
        """The ``Read``s of the turn ``text``, sentence by sentence, in order. ``asked`` is the ``(state, about_key)``
        the interviewer asked before the turn, or None; its state goes on every receipt, and only with it are the
        answer forms consulted. Raises ``EngineUnavailable`` when the engine fails."""
        try:
            sentences = split_sentences(text)
        except Exception as exc:  # noqa: BLE001 - a turn that cannot be split is one unread sentence
            log.warning("reader: the turn was not split: %s", type(exc).__name__)
            return [_unread(text)]
        items = [item for s, span in sentences for item in self._items(s, span)]
        if not any(isinstance(item, _Job) for item in items):
            return [item for item in items if isinstance(item, Read)]
        runtime, specs = self._runtime, self._specs
        with ExitStack() as stack:
            self._hold(stack, runtime)
            reads = [
                self._plan(item, asked, runtime, specs)
                if isinstance(item, _Job)
                else item
                for item in items
            ]
        answers = self._answers
        if asked is None or answers is None or not asked[1].strip():
            return reads
        unread = [
            (index, item)
            for index, item in enumerate(items)
            if isinstance(item, _Job) and reads[index].unread
        ]
        if not unread:
            return reads
        # entered after the main block ended: never nested in it
        with ExitStack() as stack:
            self._hold(stack, answers)
            for index, job in unread:
                reads[index] = self._answer(job, asked, answers)
        return reads

    def close(self) -> None:
        """Stop the worker thread and close its event loop; a later ``read`` starts them again. Call it after the last
        read has returned."""
        with self._lock:
            loop, thread = self._loop, self._thread
            self._loop = self._thread = None
        if loop is None or thread is None:
            return
        _ = loop.call_soon_threadsafe(loop.stop)
        thread.join()

    # -- one sentence -------------------------------------------------------------------------------------------------

    def _items(self, sentence: str, span: tuple[int, int]) -> list[Read | _Job]:
        """The sentence's replies, then what is left to plan; no kernel work."""
        items: list[Read | _Job] = []
        while True:
            try:
                reply = _reply(sentence)
                if reply is None:
                    items.append(self._job(sentence, span))
                    return items
                rest = _rest(sentence, len(reply))
            except Exception as exc:  # noqa: BLE001 - see the module docstring
                items.append(self._failed(sentence, span, exc))
                return items
            items.append(
                Read(
                    sentence=sentence[: len(reply)],
                    effects=(),
                    reply=reply,
                    unread=False,
                )
            )
            if rest is None:
                return items
            sentence, span = sentence[rest:], (span[0] + rest, span[1])

    def _job(self, sentence: str, span: tuple[int, int]) -> Read | _Job:
        if any(char in KERNEL_MARKS for char in sentence):
            return _unread(sentence)
        planned = _strip_final_mark(sentence)
        if not planned or planned.endswith("?"):
            return _unread(sentence)  # marks alone, or a question: never planned
        return _Job(sentence, span, planned)

    def _hold(self, stack: ExitStack, runtime: Runtime) -> None:
        """Enter ``reading_with(runtime)`` on ``stack``; an engine failure while loading raises ``EngineUnavailable``."""
        failure: str | None = None
        try:
            stack.enter_context(reading_with(runtime))
        except RuntimeEngineError as exc:
            failure = type(exc).__name__
        # raised outside the except, so the kernel's error is neither cause nor context
        if failure is not None:
            raise self._engine_failed(failure)

    def _answer(self, job: _Job, asked: tuple[str, str], answers: Runtime) -> Read:
        """``job`` read by the answer forms: counted only when every effect answers ``asked[0]``, each then about
        ``asked[1]``."""
        read = self._plan(job, asked, answers, self._answer_specs)
        if read.unread or any(
            TOOL_STATE.get(effect.tool) != asked[0] for effect in read.effects
        ):
            return _unread(job.sentence)
        effects = tuple(replace(effect, about=asked[1]) for effect in read.effects)
        return replace(read, effects=effects)

    def _plan(
        self,
        job: _Job,
        asked: tuple[str, str] | None,
        runtime: Runtime,
        specs: Mapping[str, OpSpec],
    ) -> Read:
        turn = Turn(
            text=job.planned,
            speaker=SPEAKER,
            addressee=None,
            participants=(SPEAKER,),
            chat_id=CHAT,
            message_id=None,
        )
        future = self._submit(runtime.plan(turn, window=0))
        result: TurnPlan | str  # the plan, or the type name of the engine's error
        try:
            result = future.result()
        except concurrent.futures.CancelledError:
            raise  # the reader's own loop stopped under a read: plumbing, not a sentence
        except RuntimeEngineError as exc:
            result = type(exc).__name__
        except Exception as exc:  # noqa: BLE001 - see the module docstring
            return self._failed(job.sentence, job.span, exc)
        # raised outside the except, so the kernel's error is neither cause nor context
        if isinstance(result, str):
            raise self._engine_failed(result)
        plan = result
        if any(str(d).startswith(ENGINE_FAILURE) for d in plan.diagnostics):
            raise self._engine_failed(RuntimeEngineError.__name__)
        constructions = tuple(plan.reading.get("applied") or ())
        receipt = Receipt(
            constructions=constructions,
            grammar=self._grammar,
            span=job.span,
            asked=asked[0] if asked is not None else None,
            trial=any(spec_id(name) in self._trial for name in constructions),
        )
        try:
            effects = self._effects(plan, receipt, specs)
        except Exception as exc:  # noqa: BLE001 - see the module docstring
            return self._failed(job.sentence, job.span, exc)
        if not effects:
            return _unread(job.sentence)
        return Read(sentence=job.sentence, effects=effects, reply=None, unread=False)

    def _failed(self, sentence: str, span: tuple[int, int], exc: Exception) -> Read:
        log.warning(
            "reader: the sentence at [%d, %d) was not read: %s",
            span[0],
            span[1],
            type(exc).__name__,
        )
        return _unread(sentence)

    def _engine_failed(self, kind: str) -> EngineUnavailable:
        log.warning(
            "reader: the runtime engine failed (%s); the turn was not read", kind
        )
        return EngineUnavailable(
            f"the runtime engine failed ({kind}); the turn was not read"
        )

    # -- effects ------------------------------------------------------------------------------------------------------

    def _effects(
        self, plan: TurnPlan, receipt: Receipt, specs: Mapping[str, OpSpec]
    ) -> tuple[Effect, ...]:
        """The plan's tool calls as effects, in step order; () when the sentence is not read (see the module
        docstring). ``specs`` are the op specs of the runtime that planned it."""
        if plan.status != "needs_tools" or plan.reading.get("complete") is not True:
            return ()
        calls = self._calls(_program(plan.program), plan.memory_results, specs)
        if not calls or not plan.tool_steps:
            return ()
        pending = plan.tool_steps[0]
        op_index = _op_index(pending)
        if calls[0] != (op_index, pending.get("tool"), pending.get("args")):
            log.warning(
                "reader: the plan's pending step (op %d) is not its first", op_index
            )
            return ()
        effects: list[Effect] = []
        for _, tool, args in calls:
            about, text = args.get("about", ""), args.get("text", "")
            if not about.strip() or not text.strip():
                return ()
            effects.append(Effect(tool, about, text, args.get("to"), receipt))
        return tuple(effects)

    def _calls(
        self,
        program: Program,
        values: Mapping[str, object],
        specs: Mapping[str, OpSpec],
    ) -> list[tuple[int, str, dict[str, str]]] | None:
        """K4 (``SHIMS["later_step_arguments"]``): every tool op's ``(op index, tool, arguments)``, in step order, its
        arguments resolved as the executor's ``inputs`` does outside a distributed procedure: a variable from the
        values the plan's execution bound, a constant as written. None when the program distributes, holds a tool op
        outside any procedure, or an argument is unbound, not a string, or empty. A small re-implementation: the
        kernel has no public function for the later steps' arguments."""
        if any(op.name == "distribute" for op in program.ops):
            return None
        order = self._tool_order(program, specs)
        if order is None:
            return None
        calls: list[tuple[int, str, dict[str, str]]] = []
        for index in order:
            op, spec = program.ops[index], specs[program.ops[index].name]
            given = op.args[len(spec.outputs) :]
            if len(given) != len(spec.inputs):
                return None
            args: dict[str, str] = {}
            for name, arg in zip(spec.inputs, given, strict=True):
                value = values.get(arg.name) if isinstance(arg, Var) else arg.value
                if not isinstance(value, str) or not value.strip():
                    return None
                args[name] = value
            calls.append((index, op.name, args))
        return calls

    def _tool_order(
        self, program: Program, specs: Mapping[str, OpSpec]
    ) -> list[int] | None:
        """K4: the tool ops' indices in the executor's step order: each root procedure (in program order) by its
        ``seq`` steps, nested procedures in place. None when a tool op is outside every procedure."""
        ops = program.ops
        writer: dict[str, int] = {}
        for index, op in enumerate(ops):
            for arg in op.args[: len(specs[op.name].outputs)]:
                if isinstance(arg, Var):
                    _ = writer.setdefault(arg.name, index)
        steps: dict[str, list[tuple[int, int, str]]] = {}
        for index, op in enumerate(ops):
            if op.name != "seq" or len(op.args) != 3:
                continue
            proc, position, step = op.args
            if (
                isinstance(proc, Var)
                and isinstance(position, Const)
                and isinstance(position.value, int)
                and isinstance(step, Var)
            ):
                steps.setdefault(proc.name, []).append(
                    (position.value, index, step.name)
                )
        children = {step for entries in steps.values() for _, _, step in entries}
        roots = [
            op.args[0].name
            for op in ops
            if op.name == "procedure"
            and op.args
            and isinstance(op.args[0], Var)
            and op.args[0].name not in children
        ]
        order: list[int] = []

        def visit(proc: str, path: frozenset[str]) -> None:
            if proc in path:
                return
            for _, _, step in sorted(steps.get(proc, ())):
                index = writer.get(step)
                if index is None:
                    continue
                if ops[index].name == "procedure":
                    visit(step, path | {proc})
                elif specs[ops[index].name].kind == "tool":
                    order.append(index)

        for root in roots:
            visit(root, frozenset())
        tools = {index for index, op in enumerate(ops) if specs[op.name].kind == "tool"}
        return order if tools <= set(order) else None

    # -- the private event loop ---------------------------------------------------------------------------------------

    def _submit(
        self, coro: Coroutine[object, None, TurnPlan]
    ) -> concurrent.futures.Future[TurnPlan]:
        """Run ``coro`` on the reader's own loop (started here on first use)."""
        try:
            with self._lock:
                if self._loop is None:
                    loop = asyncio.new_event_loop()
                    thread = threading.Thread(
                        target=_serve,
                        args=(loop,),
                        name="interview-reader",
                        daemon=True,
                    )
                    thread.start()
                    self._loop, self._thread = loop, thread
                loop = self._loop
            return asyncio.run_coroutine_threadsafe(coro, loop)
        except BaseException:
            coro.close()
            raise


def _serve(loop: asyncio.AbstractEventLoop) -> None:
    """The worker thread: run ``loop`` until ``Reader.close`` stops it, then shut it down and close it."""
    asyncio.set_event_loop(loop)
    try:
        loop.run_forever()
    finally:
        try:
            loop.run_until_complete(loop.shutdown_asyncgens())
            loop.run_until_complete(loop.shutdown_default_executor())
        finally:
            loop.close()
