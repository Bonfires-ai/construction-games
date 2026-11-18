"""The reader: one turn of text into the ``Read``s the state fold consumes, with no model involved.

A turn is split into sentences by a fixed rule (``split_sentences``). A sentence that begins with the token ``yes`` or
``no`` is a reply, peeled off by the reader whatever the grammar holds; what follows the token, when it holds more than
punctuation and whitespace, is read as a sentence of its own. Every other sentence is planned once by the runtime
grammar (``Runtime.plan``), on a fixed turn (speaker ``person``, chat ``interview``, an empty turn window) so that a
reading never depends on who spoke or on earlier reads. The text handed to ``plan`` is the sentence without its trailing
run of ``.``, ``!``, ``?`` and whitespace: a taught root does not read a sentence that ends in a mark, and a trailing
slot would take the mark into its text. ``Read.sentence`` and ``Receipt.span`` keep the sentence as written.

A sentence is read when the plan's reading is complete and its program holds at least one tool op whose arguments all
resolve to non-empty strings, and every effect has an ``about`` and a ``text``; anything else is unread. The kernel
plans one pending tool step at a time, so each tool op's arguments are resolved from the plan's program and the values
its execution bound (``memory_results``), and the pending step is checked against them. The reader never resumes a
plan and turns the runtime's standing writes off: a read never writes to the store.

Nothing raises out of ``Reader.read`` for a sentence it cannot read: an exception from splitting, normalising or
planning makes that sentence unread, logged at WARNING with the exception type and no text from the turn. The reader's
own plumbing (the private event loop it runs the kernel on) is not covered by that: a failure there raises.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import logging
import re
import threading
import unicodedata
from collections.abc import Coroutine, Mapping
from typing import TYPE_CHECKING, Literal

from memory_kernel.runtime.executor import VALUE_SPECS, Turn
from memory_kernel.runtime.program import Const, OpSpec, Program, Var

from construction_games.interview.state import Effect, Read, Receipt

if TYPE_CHECKING:
    from memory_kernel.runtime.api import Runtime, TurnPlan

log = logging.getLogger(__name__)

#: the fixed turn every sentence is planned on: no person id reaches the kernel
SPEAKER = "person"
CHAT = "interview"
#: the reply tokens the reader peels off a sentence's start
REPLIES: tuple[Literal["yes", "no"], ...] = ("yes", "no")
#: a sentence ends at a mark followed by whitespace, or at a newline
_BOUNDARY = re.compile(r"(?<=[.!?])\s+|\n")
#: the trailing run stripped from a sentence before it is planned
_FINAL_MARKS = re.compile(r"[.!?\s]+$")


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
    """The reply token ``sentence`` begins with: ``yes`` or ``no`` in any case, ending at the end of the sentence, at
    whitespace or at punctuation."""
    for word in REPLIES:
        n = len(word)
        if sentence[:n].lower() == word and (
            len(sentence) == n or sentence[n].isspace() or _is_punctuation(sentence[n])
        ):
            return word
    return None


def _rest(sentence: str, after: int) -> int | None:
    """Where the words after a reply token begin, or None when only punctuation and whitespace follow it."""
    for index in range(after, len(sentence)):
        char = sentence[index]
        if not (char.isspace() or _is_punctuation(char)):
            return index
    return None


def _unread(sentence: str) -> Read:
    return Read(sentence=sentence, effects=(), reply=None, unread=True)


class Reader:
    """Reads a turn with ``runtime``'s grammar; ``grammar`` is the grammar version's hash every receipt carries.

    The reader turns ``runtime``'s standing writes off (``record_standing = False``). It runs the kernel's coroutines
    on a private event loop in a worker thread of its own, started on the first read and stopped by ``close``, so
    ``read`` is synchronous and works whether or not the caller is inside a running event loop."""

    def __init__(self, runtime: Runtime, grammar: str) -> None:
        self._runtime: Runtime = runtime
        self._grammar: str = grammar
        runtime.record_standing = False
        self._specs: Mapping[str, OpSpec] = {**runtime.registry.specs, **VALUE_SPECS}
        self._lock: threading.Lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None

    def read(self, text: str, asked: tuple[str, str] | None = None) -> list[Read]:
        """The ``Read``s of the turn ``text``, sentence by sentence, in order. ``asked`` is the ``(state, about_key)``
        the interviewer asked before the turn, or None; its state goes on every receipt."""
        try:
            sentences = split_sentences(text)
        except Exception as exc:  # noqa: BLE001 - a turn that cannot be split is one unread sentence
            log.warning("reader: the turn was not split: %s", type(exc).__name__)
            return [_unread(text)]
        out: list[Read] = []
        for sentence, span in sentences:
            out += self._sentence(sentence, span, asked)
        return out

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

    def _sentence(
        self, sentence: str, span: tuple[int, int], asked: tuple[str, str] | None
    ) -> list[Read]:
        try:
            reply = _reply(sentence)
            rest = _rest(sentence, len(reply)) if reply is not None else None
        except Exception as exc:  # noqa: BLE001 - see the module docstring
            return [self._failed(sentence, span, exc)]
        if reply is None:
            return [self._planned(sentence, span, asked)]
        reads = [
            Read(sentence=sentence[: len(reply)], effects=(), reply=reply, unread=False)
        ]
        if rest is not None:
            reads.append(
                self._planned(sentence[rest:], (span[0] + rest, span[1]), asked)
            )
        return reads

    def _planned(
        self, sentence: str, span: tuple[int, int], asked: tuple[str, str] | None
    ) -> Read:
        try:
            planned = _FINAL_MARKS.sub("", sentence)
            turn = Turn(
                text=planned,
                speaker=SPEAKER,
                addressee=None,
                participants=(SPEAKER,),
                chat_id=CHAT,
                message_id=None,
            )
        except Exception as exc:  # noqa: BLE001 - see the module docstring
            return self._failed(sentence, span, exc)
        if not planned:
            return _unread(sentence)  # marks alone: no words to read
        future = self._submit(self._runtime.plan(turn, window=0))
        try:
            plan = future.result()
            receipt = Receipt(
                constructions=tuple(plan.reading.get("applied") or ()),
                grammar=self._grammar,
                span=span,
                asked=asked[0] if asked is not None else None,
            )
            effects = self._effects(plan, receipt)
        except concurrent.futures.CancelledError:
            raise  # the reader's own loop stopped under a read: plumbing, not a sentence
        except Exception as exc:  # noqa: BLE001 - see the module docstring
            return self._failed(sentence, span, exc)
        if not effects:
            return _unread(sentence)
        return Read(sentence=sentence, effects=effects, reply=None, unread=False)

    def _failed(self, sentence: str, span: tuple[int, int], exc: Exception) -> Read:
        log.warning(
            "reader: the sentence at [%d, %d) was not read: %s",
            span[0],
            span[1],
            type(exc).__name__,
        )
        return _unread(sentence)

    # -- effects ------------------------------------------------------------------------------------------------------

    def _effects(self, plan: TurnPlan, receipt: Receipt) -> tuple[Effect, ...]:
        """The plan's tool calls as effects, in step order; () when the sentence is not read (see the module
        docstring)."""
        if plan.status != "needs_tools" or plan.reading.get("complete") is not True:
            return ()
        calls = self._calls(Program.from_json(plan.program), plan.memory_results)
        if not calls or not plan.tool_steps:
            return ()
        pending: Mapping[str, object] = plan.tool_steps[0]
        step_id = pending["step_id"]  # "<plan id>:<op index>:<occurrence>"
        op_index = int(step_id.split(":")[-2]) if isinstance(step_id, str) else -1
        if (op_index, pending["tool"], pending["args"]) not in calls:
            log.warning(
                "reader: the plan's pending step (op %d) is not its program's", op_index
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
        self, program: Program, values: Mapping[str, object]
    ) -> list[tuple[int, str, dict[str, str]]] | None:
        """Every tool op's ``(op index, tool, arguments)``, in the executor's step order, its arguments resolved as the
        executor's ``inputs`` does outside a distributed procedure: a variable from the values the plan's execution
        bound, a constant as written. None when the program distributes, or an argument is unbound, not a string, or
        empty. A small re-implementation: the kernel has no public function for the later steps' arguments."""
        if any(op.name == "distribute" for op in program.ops):
            return None
        calls: list[tuple[int, str, dict[str, str]]] = []
        for index in self._tool_order(program):
            op, spec = program.ops[index], self._specs[program.ops[index].name]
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

    def _tool_order(self, program: Program) -> list[int]:
        """The tool ops' indices in the executor's step order: each root procedure (in program order) by its ``seq``
        steps, nested procedures in place, then the tool ops outside any procedure in program order."""
        ops, specs = program.ops, self._specs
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
        in_tree = set(order)
        order += [
            index
            for index, op in enumerate(ops)
            if specs[op.name].kind == "tool" and index not in in_tree
        ]
        return order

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
