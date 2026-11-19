"""The reader: one turn of text into the ``Read``s the state fold consumes, with no model involved.

A turn is split into sentences by a fixed rule (``split_sentences``). A sentence that begins with the token ``yes`` or
``no`` followed by more words starts with a reply, which the reader peels off whatever the grammar holds (turn
segmentation, which the kernel does not do); the token ends at the end of the sentence, at whitespace, or at
punctuation other than a joiner (``-``, ``‐``, ``‑``, ``'``, ``’``) followed by a letter or digit, so "No-one" is no
reply. What follows the token goes through the same path again (a second reply token is a second reply). A sentence
that is only a reply (its token followed by punctuation and whitespace alone) is the kernel's to read: it is planned
as written, and its reply is the one the plan's reply frame names (the kernel's base reply rows read "yes", "no",
either alone or with one final ``.`` or ``!``). When the kernel leaves it unread (an unread plan with no reply frame)
and only a run of two or more final marks follows the token ("yes!!", "Yes...", "no!."), the reader's own rule gives
the token's reply (K3); any other bare reply the kernel leaves unread ("yes,", "No —") is unread. A reply's
``sentence`` is its token as written.

This project has statement forms only. A sentence that, once its trailing run of ``.``, ``!`` and whitespace is
stripped, ends in ``?`` is a question: it is unread and never handed to the kernel (the same for what follows a reply
token, and for a bare reply: "No?" is unread). A sentence holding one of the kernel's sentinel or verb-mark characters
(``⟦ ⟧ ⟪ ⟫``) is unread and never planned, as is one of marks alone.

Every other sentence is planned once by the runtime grammar (``Runtime.plan``), on a fixed turn (speaker ``person``,
chat ``interview``, an empty turn window), so a reading never depends on who spoke or on earlier reads. One runtime
holds the whole grammar, and one engine holds one grammar: a read runs inside ``kernel_shims.engine_held`` (K5), which
raises ``kernel_shims.StaleGrammar`` when another grammar was loaded into the engine since this reader's (a grammar is
valid until another one is built on its engine; nothing reloads it). The text handed to ``plan`` is the sentence
without its trailing run of ``.``, ``!`` and whitespace (K3: a taught root does not read a sentence that ends in a mark,
and a trailing slot takes the mark into its text). ``Read.sentence`` and ``Receipt.span`` keep the sentence as written.

Answer forms. A short answer to a follow-up names no topic ("because of the handoffs"). Answer forms (``AnswerForm``,
taught with ``teach_answer_forms``) are taught in the same runtime as every other form, each a one-step body calling
its tool with ``about`` set to the literal ``ASKED_ABOUT``; the reader knows them by their spec ids (``answer_specs``)
and gates them on the plan's applied root (``reading["root"]``), never on the literal ``about``. A reading whose root is
an answer form counts only when ``asked`` is given, ``asked[1]`` has words and every effect's tool answers ``asked[0]``
(``schema.TOOL_STATE``); then each effect's ``about`` is ``asked[1]``, and its receipt names the answer form's
constructions, this reader's grammar hash and the asked state. Any other reading through an answer form leaves the
sentence unread. A reading whose root is no answer form is read as any other. Because the forms share one grammar, an
answer form with more literal characters than a main form that reads the same sentence wins it (the precedence order):
with nothing asked, or another state asked, that sentence is unread, and with the answer form's state asked it is read
as that answer (about the asked key), where the main form alone would read it as its own state: a documented limit
(``docs/findings/09-kernel-diagnosis.md``).

A sentence is read the kernel's own way, one tool step at a time: when its plan needs tools and its reading is
complete, the reader records the pending step's tool and arguments and resumes it (``Runtime.resume``) as committed
with the value None, until the plan ends. It is read when the plan ends ``answered``; a plan that ends in any other
status, or still waits after ``MAX_RESUMES`` resumes, leaves it unread. Every argument of every step must be a
non-blank string, every step must have an ``about`` and a ``text``, and none of its ``about``, ``text`` and ``to`` may
be punctuation and whitespace alone (K3b: the kernel's own " ?" retry can be all a trailing slot takes): a step the
reader refuses (an argument the kernel left None because it is an earlier tool's result, which the reader never has, a
blank one, or one of marks alone) leaves the sentence unread, and nothing after it is resumed. The effects are the
steps, in the order the kernel pended them. A read never writes to a store: the reader turns the runtime's standing
writes off. A read never loads another grammar into the engine (a runtime that was never started, over the store the
engine holds, loads that same store on its first plan). A resume never touches the engine; with this project's forms
(no memory ops) it runs no memory query, except that a resume that ends the plan in a repair for an empty or
unresolved result reads the memory reader once (the kernel's fallback ``recall``): a read, never a write, and the
sentence is then unread.

Every read says whether the kernel applied a root to its sentence (``Read.rooted``: the plan's ``reading["root"]``),
whatever came of it: a sentence a root read that is unread all the same (an answer form the asked state gates off, a
refused step, a plan that did not end answered) is rooted; a sentence never planned (a question, kernel marks), one
whose planning raised and one no construction read are not. The reply rule skips only the unrooted
(``state.reply_of``); a turn's gaps and unread sentences are its unread reads, rooted or not.

Failures. An exception from splitting, normalising, planning or resuming one sentence makes that sentence unread,
logged at WARNING with the exception type and no text from the turn. An engine failure is not a reading: a plan whose
diagnostics carry the kernel's engine-failure marker, or a ``RuntimeEngineError`` out of ``plan``, raises
``EngineUnavailable`` (one WARNING, no turn text, and no trace of the kernel's error: neither ``__cause__`` nor
``__context__``, whose message can quote the turn); the caller keeps the turn and reads it again later. A stale grammar
raises ``StaleGrammar`` before anything is read. The reader's own plumbing (the private event loop it runs the kernel
on) raises when it fails.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import logging
import re
import threading
import unicodedata
from collections.abc import Coroutine, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Literal

from memory_kernel.runtime.constructions import spec_id
from memory_kernel.runtime.engine import RuntimeEngineError
from memory_kernel.runtime.executor import Turn
from memory_kernel.runtime.normalise import (
    SENTINEL_END,
    SENTINEL_START,
    VERB_CLOSE,
    VERB_OPEN,
)
from memory_kernel.runtime.teach import TeachRequest, confirm, teach

from construction_games.interview.kernel_shims import claim_engine, engine_held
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
#: K3: what may follow a bare reply's token for the reader's own rule to read it: two or more final marks
_REPLY_MARKS = re.compile(r"\s*[.!](?:\s*[.!])+\s*")
#: the literal an answer form's step gives as ``about``; a counted answer carries the asked about key instead
ASKED_ABOUT = "asked"
#: who teaches and confirms the answer forms (the kernel's teach names a teacher and a chat)
ANSWER_TEACHER = "interviewer"
#: a ``{Name}`` slot in a form, as the kernel's teach finds them
_SLOT = re.compile(r"\{([^{}]*)\}")
#: a reader's default ``trial``: no construction is on trial
NOTHING_ON_TRIAL: frozenset[str] = frozenset()
#: a reader's default ``answer_specs``: the grammar has no answer form
NO_ANSWER_FORMS: frozenset[str] = frozenset()
#: the most resumes one sentence's plan gets (a form of this project has at most 3 steps)
MAX_RESUMES = 8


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


#: the same K3 shim for the category reader (``analysis.category_grammar``), which plans a fill's text this way
strip_final_mark = _strip_final_mark


def _reply_final_marks(sentence: str, token: str) -> bool:
    """K3 (``SHIMS["reply_final_marks"]``): whether the bare reply ``sentence`` is its reply ``token`` followed only by
    a run of ``.``, ``!`` and whitespace that holds two or more marks. The kernel's base reply rows read the token with
    no final mark or one ("Yes.", "no!", "YES !", "yes ."); a longer run ("yes!!", "Yes...", "no!.") leaves the reply
    unread, so the reader's own rule reads it, and only then."""
    return _REPLY_MARKS.fullmatch(sentence[len(token) :]) is not None


def _kernel_reply(plan: TurnPlan) -> Literal["yes", "no"] | None:
    """The reply the kernel read a bare reply as: the name of the reply frame of the plan's primary analysis (a reply
    root's plan is unread with that frame, ``Runtime.plan``), or None."""
    if plan.status != "unread":
        return None
    for frame in plan.frames:
        if frame.get("kind") == "reply" and frame.get("analysis") == 0:
            name = frame.get("name")
            for word in REPLIES:
                if name == word:
                    return word
    return None


def _unread(sentence: str, rooted: bool = False) -> Read:
    """``sentence`` read as nothing; ``rooted`` when the kernel applied a root to it all the same (``Read.rooted``)."""
    return Read(sentence=sentence, effects=(), reply=None, unread=True, rooted=rooted)


#: one tool step as the reader records it: the tool and its arguments
_Call = tuple[str, dict[str, str]]


def _marks_only(value: str) -> bool:
    """K3b (``SHIMS["mark_only_effect"]``): whether ``value`` is punctuation and whitespace alone. The kernel reads a
    turn that draws no root again with " ?" appended, and a trailing slot can take that "?" (or a final mark) as its
    whole text ("onboarding is too slow because" binds the reason "?")."""
    return all(char.isspace() or _is_punctuation(char) for char in value)


def _call(step: Mapping[str, object]) -> _Call | None:
    """A pending tool step's tool and arguments, or None when the reader refuses the step: a tool that is not a string,
    arguments that are not a mapping of names to non-blank strings, no ``about`` or ``text`` among them, or an
    ``about``, ``text`` or ``to`` of marks alone (``_marks_only``)."""
    tool, args = step.get("tool"), step.get("args")
    if not isinstance(tool, str) or not isinstance(args, Mapping):
        return None
    given: dict[str, str] = {}
    for name, value in args.items():  # pyright: ignore[reportUnknownVariableType]
        if not isinstance(name, str) or not isinstance(value, str) or not value.strip():
            return None
        given[name] = value
    if "about" not in given or "text" not in given:
        return None
    if any(
        _marks_only(given[name]) for name in ("about", "text", "to") if name in given
    ):
        return None
    return tool, given


@dataclass(frozen=True)
class _Walk:
    """One sentence's plan walked to its end: the plan as made, the tool steps the kernel pended (each resumed as
    committed), and the plan where the walk stopped."""

    first: TurnPlan
    calls: tuple[_Call, ...]
    last: TurnPlan


async def _walk(runtime: Runtime, turn: Turn, steps: bool) -> _Walk:
    """Plan ``turn`` on the fixed window, then (when ``steps``) resume every pending step as committed with the value
    None until the plan ends, a step is refused (``_call``) or ``MAX_RESUMES`` resumes are spent. Only a complete
    reading that needs tools is resumed."""
    first = await runtime.plan(turn, window=0)
    plan = first
    calls: list[_Call] = []
    if (
        not steps
        or first.status != "needs_tools"
        or first.reading.get("complete") is not True
    ):
        return _Walk(first, (), first)
    for _ in range(MAX_RESUMES):
        pending = list(plan.tool_steps)
        if plan.status != "needs_tools" or not pending:
            break
        found = [_call(step) for step in pending]
        known = [call for call in found if call is not None]
        if len(known) < len(found):
            break
        calls.extend(known)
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
    return _Walk(first, tuple(calls), plan)


@dataclass(frozen=True)
class AnswerForm:
    """A short answer that names no topic, such as ``AnswerForm("because of {Y}", "ground", "reason")``: read only
    when ``state`` was asked, as a call of ``tool`` (which must answer ``state``) whose ``text`` is the form's one
    slot."""

    text: str
    tool: str
    state: str


def teach_answer_forms(runtime: Runtime, forms: Sequence[AnswerForm]) -> None:
    """Teach and confirm each form on ``runtime`` (the runtime that holds the whole grammar) with the kernel's ``teach``
    and ``confirm``, inside ``kernel_shims.claim_engine(runtime)`` (teaching loads the runtime's store into its engine):
    one form, a one-step body calling the form's tool with ``about`` the literal ``ASKED_ABOUT`` and ``text`` the form's
    slot. Every form is checked before any is taught: ``ValueError`` when a form's tool does not answer its state
    (``schema.TOOL_STATE``) or the form has other than one slot. A form ``teach`` refuses raises ``ValueError`` with the
    kernel's problems (about the form, never about a person); the forms before it stay taught."""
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
    with claim_engine(runtime):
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
    """A sentence to plan: as written, its span in the turn, the text handed to ``plan``, and for a sentence that is
    only a reply, its reply token (its plan is read for the kernel's reply frame, never walked)."""

    sentence: str
    span: tuple[int, int]
    planned: str
    reply: Literal["yes", "no"] | None = None


class Reader:
    """Reads a turn with ``runtime``'s grammar (see the module docstring); ``grammar`` is the grammar version's hash
    every receipt carries. ``answer_specs`` holds the spec ids of the answer forms in that grammar: a reading whose
    applied root is one of them is an answer, counted only as the module docstring says. ``trial`` holds the spec ids of
    the constructions on trial in that version (``growth.versions``): a receipt is ``trial`` when any construction name
    it carries maps (the kernel's ``spec_id``) to one of them.

    The reader turns the standing writes of ``runtime`` off (``record_standing = False``). It runs the kernel's
    coroutines on a private event loop in a worker thread of its own, started on the first read and stopped by
    ``close``, so ``read`` is synchronous and works whether or not the caller is inside a running event loop."""

    def __init__(
        self,
        runtime: Runtime,
        grammar: str,
        answer_specs: frozenset[str] = NO_ANSWER_FORMS,
        trial: frozenset[str] = NOTHING_ON_TRIAL,
    ) -> None:
        self._runtime: Runtime = runtime
        self._grammar: str = grammar
        self._answer_specs: frozenset[str] = frozenset(answer_specs)
        self._trial: frozenset[str] = frozenset(trial)
        runtime.record_standing = False
        self._lock: threading.Lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None

    @property
    def grammar(self) -> str:
        """The grammar version's hash this reader's receipts carry."""
        return self._grammar

    def read(self, text: str, asked: tuple[str, str] | None = None) -> list[Read]:
        """The ``Read``s of the turn ``text``, sentence by sentence, in order. ``asked`` is the ``(state, about_key)``
        the interviewer asked before the turn, or None; its state goes on every receipt, and only with it does a
        reading through an answer form count. Raises ``StaleGrammar`` when the engine holds another grammar now, and
        ``EngineUnavailable`` when the engine fails."""
        with engine_held(self._runtime):
            try:
                sentences = split_sentences(text)
            except Exception as exc:  # noqa: BLE001 - a turn that cannot be split is one unread sentence
                log.warning("reader: the turn was not split: %s", type(exc).__name__)
                return [_unread(text)]
            items = [item for s, span in sentences for item in self._items(s, span)]
            return [
                self._plan(item, asked) if isinstance(item, _Job) else item
                for item in items
            ]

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
        """The sentence's leading replies peeled off, then what is left to plan (a sentence that is only a reply is
        planned too, for the kernel's reply); no kernel work."""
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
            if rest is None:
                items.append(self._job(sentence, span, reply))
                return items
            items.append(
                Read(
                    sentence=sentence[: len(reply)],
                    effects=(),
                    reply=reply,
                    unread=False,
                )
            )
            sentence, span = sentence[rest:], (span[0] + rest, span[1])

    def _job(
        self,
        sentence: str,
        span: tuple[int, int],
        reply: Literal["yes", "no"] | None = None,
    ) -> Read | _Job:
        """``sentence`` as a ``_Job``, or unread when it is never planned. A sentence that is only a reply is planned
        as written (the kernel's reply rows hold their final marks); any other without its final marks (K3)."""
        if any(char in KERNEL_MARKS for char in sentence):
            return _unread(sentence)
        stripped = _strip_final_mark(sentence)
        if not stripped or stripped.endswith("?"):
            return _unread(sentence)  # marks alone, or a question: never planned
        return _Job(sentence, span, sentence if reply is not None else stripped, reply)

    def _plan(self, job: _Job, asked: tuple[str, str] | None) -> Read:
        turn = Turn(
            text=job.planned,
            speaker=SPEAKER,
            addressee=None,
            participants=(SPEAKER,),
            chat_id=CHAT,
            message_id=None,
        )
        future = self._submit(_walk(self._runtime, turn, steps=job.reply is None))
        result: _Walk | str  # the walk, or the type name of the engine's error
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
        walk = result
        if any(str(d).startswith(ENGINE_FAILURE) for d in walk.first.diagnostics):
            raise self._engine_failed(RuntimeEngineError.__name__)
        if job.reply is not None:
            return self._replied(job, job.reply, walk.first)
        rooted = (
            walk.first.reading.get("root") is not None
        )  # a root read it, whatever came of it
        constructions = tuple(walk.first.reading.get("applied") or ())
        receipt = Receipt(
            constructions=constructions,
            grammar=self._grammar,
            span=job.span,
            asked=asked[0] if asked is not None else None,
            trial=any(spec_id(name) in self._trial for name in constructions),
        )
        effects = self._effects(walk, receipt)
        if effects and walk.first.reading.get("root") in self._answer_specs:
            effects = self._answered(effects, asked)
        if not effects:
            return _unread(job.sentence, rooted)
        return Read(
            sentence=job.sentence,
            effects=effects,
            reply=None,
            unread=False,
            rooted=rooted,
        )

    def _replied(self, job: _Job, token: Literal["yes", "no"], plan: TurnPlan) -> Read:
        """A sentence that is only a reply: the reply the kernel read it as (``_kernel_reply``); else, when the kernel
        left it unread and only a run of two or more final marks follows its token (``_reply_final_marks``), the
        token's; else unread. Its ``sentence`` is the token as written."""
        reply = _kernel_reply(plan)
        rooted = plan.reading.get("root") is not None
        if (
            reply is None
            and plan.status == "unread"
            and _reply_final_marks(job.sentence, token)
        ):
            reply = token
        if reply is None:
            return _unread(job.sentence, rooted)
        return Read(
            sentence=job.sentence[: len(token)],
            effects=(),
            reply=reply,
            unread=False,
            rooted=rooted,
        )

    def _answered(
        self, effects: tuple[Effect, ...], asked: tuple[str, str] | None
    ) -> tuple[Effect, ...]:
        """The effects of a reading through an answer form: each about ``asked[1]`` when a question was asked, its
        about key has words and every effect's tool answers the asked state; () otherwise."""
        if asked is None or not asked[1].strip():
            return ()
        if any(TOOL_STATE.get(effect.tool) != asked[0] for effect in effects):
            return ()
        return tuple(replace(effect, about=asked[1]) for effect in effects)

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

    def _effects(self, walk: _Walk, receipt: Receipt) -> tuple[Effect, ...]:
        """The walk's steps as effects, in the order the kernel pended them; () when the sentence is not read (see the
        module docstring)."""
        if walk.last.status != "answered" or not walk.calls:
            return ()
        return tuple(
            Effect(tool, args["about"], args["text"], args.get("to"), receipt)
            for tool, args in walk.calls
        )

    # -- the private event loop ---------------------------------------------------------------------------------------

    def _submit[T](
        self, coro: Coroutine[object, None, T]
    ) -> concurrent.futures.Future[T]:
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
