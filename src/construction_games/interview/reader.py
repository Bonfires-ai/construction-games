"""The reader: one turn of text into the ``Read``s the state fold consumes, with no model involved.

A turn is split into sentences by a fixed rule (``split_sentences``). A sentence that begins with the token ``yes`` or
``no`` followed by more words starts with a reply, which the reader peels off whatever the grammar holds (turn
segmentation, which the kernel does not do); the token ends at the end of the sentence, or at punctuation (after any
whitespace) other than a joiner (``-``, ``‐``, ``‑``, ``'``, ``’``) followed by a letter or digit, so "No-one" is no
reply. A token followed by whitespace and then a word is no reply either: "No one should own it." opens a statement
and is read whole (and so is "Yes because it works.", with no comma). What follows the token goes through the same
path again (a second reply token is a second reply). A sentence
that is only a reply (its token followed by punctuation and whitespace alone) is the kernel's to read: it is planned
as written, and its reply is the one the plan's reply frame names (the kernel's base reply rows read "yes", "no",
alone, with one final ``.`` or ``!``, or, since kernel 2.0.2, with any trailing run of punctuation but a question mark:
"yes!!", "Yes...", "yes,", "No —"). A bare reply the kernel leaves unread (an unread plan with no reply frame) is
unread. A reply's ``sentence`` is its token as written.

This project has statement forms only. A sentence that ends in ``?`` once its trailing run of ``.``, ``!`` and
whitespace is dropped (``without_final_marks``: the project's rule for what it sends, never applied to the text sent)
is a question: it is unread and never handed to the kernel (the same for what follows a reply token, and for a bare
reply: "No?" is unread). A sentence holding one of the kernel's sentinel or verb-mark characters (``⟦ ⟧ ⟪ ⟫``) is
unread and never planned, as is one of ``.``, ``!`` and whitespace alone.

A long sentence is read in pieces (spec 2b: the grammar's search slows steeply with a sentence's length, and one
request past the engine's timeout costs the whole turn). A sentence of at most ``MAX_PLANNED`` characters is planned
whole, so what a form records from it does not change. A longer one is first checked whole: a question, or one that
holds a kernel mark, has its leading replies peeled as a short one has, and the rest is unread whole, no piece of it
planned. Any other is cut by ``split_long``: while a piece is longer than
``MAX_PLANNED``, it is cut at the clause mark nearest its middle (``,`` ``;`` ``:`` ``—`` or ``–`` followed by
whitespace; the mark and that whitespace belong to neither piece). Each piece is read as a sentence is, its span its
offsets in the turn, with one difference: leading replies are peeled from the first piece only ("no, that is wrong"
later in the sentence is part of a piece). A piece still longer than ``MAX_PLANNED`` (it has no clause mark) is unread
and never handed to the kernel.

Every other sentence is planned once by the runtime grammar (``Runtime.plan``), on a fixed turn (speaker ``person``,
chat ``interview``, an empty turn window), so a reading never depends on who spoke or on earlier reads. One runtime
holds the whole grammar, and one engine holds one grammar: a read runs inside ``kernel_shims.engine_held`` (K5), which
raises ``kernel_shims.StaleGrammar`` when another grammar was loaded into the engine since this reader's (a grammar is
valid until another one is built on its engine; nothing reloads it). The text handed to ``plan`` is the sentence as
written: the kernel reads a sentence without its final marks when no root reads it with them, and never lets a slot
take them (kernel 2.0.2, K3). ``Read.sentence`` and ``Receipt.span`` keep the sentence as written too; an effect's text
is the kernel's ("Mr." keeps the dot the tagger reads as part of the word).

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
status, or still waits after ``MAX_RESUMES`` resumes, leaves it unread.

The reader sorts a plan's steps by their tool (spec 2b). One grammar holds the forms and the argument grammar
(``construction_games.argument``, installed at every build): a form's steps call the seven state-change tools, and the
argument rows inside its slots, or the statement root that reads a sentence no form reads, call ``statement``,
``relation`` and ``mark`` (``argument.ARGUMENT_TOOLS``), which change no state. A state-change step (a tool of
``schema.TOOL_STATE``) must have every argument a non-blank string, an ``about`` and a ``text``, and none of its
``about``, ``text`` and ``to`` may be punctuation and whitespace alone (K3b's residual: kernel 2.0.2 keeps the
sentence's final marks out of every slot, but a slot away from them can still hold marks alone, "— is too slow"). An
argument step needs string arguments only: it has no ``about`` or ``text``, and a missing piece is the literal ``-``.
A step of any other tool is refused (fail closed: what is not known to change a state, or known to change none, is
never an effect). A step the reader refuses (another tool, an argument the kernel left None because it is an earlier
tool's result, which the reader never has, a blank one, or one of marks alone) leaves the sentence unread, and nothing
after it is resumed. The effects are the state-change steps, in the
order the kernel pended them; the argument steps are none of them, and an answer form's gate (above) looks at the
effects alone. So a sentence whose reading has argument steps only (the statement root read it, no form did) is
unread, as it was before the argument grammar existed.

What the grammar noticed (spec 2g). ``Read.noticed`` holds one ``state.Notice(kind, word)`` per ``relation`` and
``mark`` step of the walk, in the order the kernel pended them, each once (a ``statement`` step notices nothing): for
every walk that ended ``answered``, read or unread, so also a sentence only the statement root read and an answer the
gate kept out. A reading the engine cut short (``reading["complete"]`` not True), a plan that ended otherwise, a refused
step and a bare reply notice nothing. A notice is no effect: the fold never reads it, and nothing logs it (any replay
computes the same notice from the turn).

A statement's argument (spec 2b, at analysis). ``Reader.argument(words)`` reads one statement's words on their own,
on the same fixed turn, through the statement root alone: every alternative reading ``Runtime.alternatives`` finds
through that root, each walked as a plan is walked here, as its steps and its path (``Walked``). A statement that
opens with a reply ("No, it is decentralized": an interviewer's note can keep the person's reply) is read without its
leading replies, peeled by the rule ``read`` peels a sentence by, so a reply's "no" is no negation of the statement; its
clauses are still spans of the statement's words. It is never part of ``read``: a turn's reading is unchanged by it.

Receipts (spec 2b, the operator's decision of 2026-11-25). A reading's applied constructions are split by spec id: the
argument grammar's rows (``argument_rows``, the installed file's ids) go to ``Receipt.argument_constructions``, every
other name to ``Receipt.constructions``, so a receipt names the forms as it did before the argument grammar existed
(the table, the findings, a member check's grades and the growth guard see those alone).

A read never writes to a store: the reader turns the runtime's standing writes off. A read never loads another grammar
into the engine (a runtime that was never started, over the store the engine holds, loads that same store on its first
plan). A resume never touches the engine; with this project's forms (no memory ops) it runs no memory query, except
that a resume that ends the plan in a repair for an empty or unresolved result reads the memory reader once (the
kernel's fallback ``recall``): a read, never a write, and the sentence is then unread.

Failures. An exception from splitting, normalising, planning or resuming one sentence makes that sentence unread,
logged at WARNING with the exception type and no text from the turn; one from peeling or searching a statement's
argument makes it no reading, cut short (``Reader.argument``: the caller keeps it bare as a cut-short read is and does
not read it again). An engine failure is not a reading: a plan whose diagnostics carry the kernel's engine-failure
marker, or a ``RuntimeEngineError`` out of ``plan`` or the search, raises ``EngineUnavailable`` (one WARNING that says
what was being read, no turn text, and no trace of the kernel's error: neither ``__cause__`` nor ``__context__``, whose
message can quote the turn); the caller keeps the turn and reads it again later. A stale grammar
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
from typing import TYPE_CHECKING, Literal, NamedTuple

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

from construction_games.argument import ARGUMENT_TOOLS, STATEMENT_ROOT
from construction_games.interview.kernel_shims import claim_engine, engine_held
from construction_games.interview.schema import TOOL_STATE
from construction_games.interview.state import Effect, Notice, Read, Receipt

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
#: the trailing run ``without_final_marks`` drops (a ``?`` stays)
_TRAILING_MARKS = re.compile(r"[.!\s]+$")
#: the literal an answer form's step gives as ``about``; a counted answer carries the asked about key instead
ASKED_ABOUT = "asked"
#: who teaches and confirms the answer forms (the kernel's teach names a teacher and a chat)
ANSWER_TEACHER = "interviewer"
#: a slot in a form, ``{Name}`` or ``{Name:kind}``, as the kernel's teach finds them: the name, then the kind after the
#: first ``:`` (None when the slot writes none)
SLOT = re.compile(r"\{([^{}:]*)(?::([^{}]*))?\}")
#: the kinds a slot may write after its name: ``np`` (what ``{Name}`` is) and ``clause`` (kernel 2.0.2: the clause as
#: written)
SLOT_KINDS = frozenset({"np", "clause"})
#: why a form whose slot writes any other kind is refused (a fixed sentence)
UNKNOWN_SLOT_KIND = "a slot is written {Name}, {Name:np} or {Name:clause}"
#: a reader's default ``trial``: no construction is on trial
NOTHING_ON_TRIAL: frozenset[str] = frozenset()
#: a reader's default ``answer_specs``: the grammar has no answer form
NO_ANSWER_FORMS: frozenset[str] = frozenset()
#: a reader's default ``argument_rows``: the grammar has no argument file installed
NO_ARGUMENT_ROWS: frozenset[str] = frozenset()
#: the most resumes one sentence's plan gets (a form of this project has at most 3 steps; the argument grammar's
#: statement, relations and marks inside a sentence add one step each)
MAX_RESUMES = 32
#: the longest sentence (in characters) the reader plans whole; a longer one is read in pieces (``split_long``). It is
#: above the longest sentence a one-slot seed form can read (a clause of 200 normalised characters and its literal), so
#: no split cuts a clause a form records whole.
MAX_PLANNED = 240
#: a clause mark a long sentence is cut at: the mark and the whitespace after it
_CLAUSE_MARK = re.compile(r"[,;:—–]\s+")
#: the argument tools whose steps the reader notices (a ``statement`` step names the sentence itself)
NOTICED_TOOLS = frozenset({"relation", "mark"})
#: what an engine failure's line says was being read: a turn (``read``), or a statement's argument (``argument``)
TURN = "the turn"
STATEMENT = "a statement's argument"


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


def split_long(
    sentence: str, span: tuple[int, int]
) -> list[tuple[str, tuple[int, int]]]:
    """``sentence`` (at ``span`` in the turn) in pieces, with each piece's ``(start, end)`` in the turn: itself when it
    has at most ``MAX_PLANNED`` characters; else, while a piece is longer, it is cut at the clause mark nearest its
    middle (``,`` ``;`` ``:`` ``—`` or ``–`` followed by whitespace, with words on both sides; of two equally near, the
    earlier), the mark and the whitespace after it in neither piece, and each piece stripped of the whitespace around
    it. A piece with no such mark stays whole, however long."""
    if len(sentence) <= MAX_PLANNED:
        return [(sentence, span)]
    out: list[tuple[str, tuple[int, int]]] = []
    _cut(sentence, span[0], out)
    return out


def _cut(text: str, start: int, out: list[tuple[str, tuple[int, int]]]) -> None:
    """Append ``text`` (at ``start`` in the turn), stripped, to ``out``: cut at the clause mark nearest its middle and
    each side cut again while it is longer than ``MAX_PLANNED`` (``split_long``)."""
    start += len(text) - len(text.lstrip())
    text = text.strip()
    if not text:
        return
    if len(text) > MAX_PLANNED:
        cuts = [
            mark
            for mark in _CLAUSE_MARK.finditer(text)
            if text[: mark.start()].strip() and text[mark.end() :].strip()
        ]
        if cuts:
            middle = len(text) / 2
            cut = min(cuts, key=lambda mark: abs(mark.start() - middle))
            _cut(text[: cut.start()], start, out)
            _cut(text[cut.end() :], start + cut.end(), out)
            return
    out.append((text, (start, start + len(text))))


def _is_punctuation(char: str) -> bool:
    return unicodedata.category(char).startswith("P")


def _reply(sentence: str) -> Literal["yes", "no"] | None:
    """The reply token ``sentence`` begins with (see the module docstring), or None."""
    for word in REPLIES:
        n = len(word)
        if sentence[:n].lower() != word:
            continue
        if len(sentence) == n:
            return word
        if sentence[n].isspace():
            # a word after the spaces opens a statement: "No one should own it."
            after = sentence[n:].lstrip()
            if not after or _is_punctuation(after[0]):
                return word
            continue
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


def without_final_marks(text: str) -> str:
    """``text`` without its trailing run of ``.``, ``!`` and whitespace (a ``?`` stays). This is the project's own rule,
    not a kernel workaround: the kernel is always handed a text as written. The rule decides only what is sent at all
    (a sentence is a question when this ends in ``?`` and is marks alone when this is empty, ``Reader``; a category text
    is blank when this is, ``analysis.category_grammar``), never a reading or a phrasing (a proposed category phrasing
    drops what the kernel drops, ``analysis.categories._phrasing``)."""
    return _TRAILING_MARKS.sub("", text)


def unknown_slot_kind(text: str) -> bool:
    """Whether a slot of the form ``text`` writes a kind outside ``SLOT_KINDS``, compared without surrounding spaces as
    the kernel's teach compares it (which refuses such a form): an empty kind, ``Clause`` or ``verb`` is unknown."""
    return any(
        match.group(2) is not None and match.group(2).strip() not in SLOT_KINDS
        for match in SLOT.finditer(text)
    )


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


def _unread(sentence: str) -> Read:
    """``sentence`` read as nothing."""
    return Read(sentence=sentence, effects=(), reply=None, unread=True)


def _never_planned(sentence: str) -> bool:
    """Whether ``sentence`` is never handed to the kernel (see the module docstring): it holds a kernel mark, is
    ``.``, ``!`` and whitespace alone, or is a question (``without_final_marks``)."""
    if any(char in KERNEL_MARKS for char in sentence):
        return True
    bare = without_final_marks(sentence)
    return not bare or bare.endswith("?")


#: one tool step as the reader records it: the tool and its arguments
_Call = tuple[str, dict[str, str]]


def _argued_text(words: str) -> str | None:
    """What ``Reader.argument`` reads of a statement's ``words``: the words after their leading replies, peeled as
    ``Reader.read`` peels a sentence's (``_reply``, ``_rest``); None when there is nothing to read: words longer than
    ``MAX_PLANNED`` or never planned (``_never_planned``), before the peel or after it, or a reply alone."""
    if len(words) > MAX_PLANNED or _never_planned(words):
        return None
    text = words
    while (reply := _reply(text)) is not None:
        rest = _rest(text, len(reply))
        if rest is None:
            return None
        text = text[rest:]
    return None if _never_planned(text) else text


def _marks_only(value: str) -> bool:
    """K3b's residual (``SHIMS["mark_only_effect"]``): whether ``value`` is punctuation and whitespace alone. Kernel
    2.0.2 keeps a sentence's final marks out of every slot (its " ?" retry included), so such a value comes from a
    slot away from them: "— is too slow" binds the about "—", "… because ( )" the text "( )"."""
    return all(char.isspace() or _is_punctuation(char) for char in value)


def _call(step: Mapping[str, object]) -> _Call | None:
    """A pending tool step's tool and arguments, or None when the reader refuses the step: a tool that is not a string
    or arguments that are not a mapping. A step of one of the argument grammar's tools (``argument.ARGUMENT_TOOLS``)
    needs string arguments only (a missing piece is the literal ``-``, marks alone). A step of a state-change tool
    (``schema.TOOL_STATE``) is refused for arguments that are not non-blank strings, no ``about`` or ``text`` among
    them, or an ``about``, ``text`` or ``to`` of marks alone (``_marks_only``). A step of any other tool is refused."""
    tool, args = step.get("tool"), step.get("args")
    if not isinstance(tool, str) or not isinstance(args, Mapping):
        return None
    if tool in ARGUMENT_TOOLS:
        strings: dict[str, str] = {}
        for name, value in args.items():  # pyright: ignore[reportUnknownVariableType]
            if not isinstance(name, str) or not isinstance(value, str):
                return None
            strings[name] = value
        return tool, strings
    if tool not in TOOL_STATE:
        return None  # fail closed: neither a state change nor an argument step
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
    None until the plan ends, a step is refused (``_call``) or ``MAX_RESUMES`` resumes are spent (``_resumed``). Only a
    complete reading that needs tools is resumed."""
    first = await runtime.plan(turn, window=0)
    if (
        not steps
        or first.status != "needs_tools"
        or first.reading.get("complete") is not True
    ):
        return _Walk(first, (), first)
    return await _resumed(runtime, first)


async def _resumed(runtime: Runtime, first: TurnPlan) -> _Walk:
    """``first`` walked: every pending step resumed as committed with the value None until the plan ends, a step is
    refused (``_call``) or ``MAX_RESUMES`` resumes are spent."""
    plan = first
    calls: list[_Call] = []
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


#: one alternative reading of a statement's argument (``Reader.argument``): the tool steps its walk recorded, in the
#: order the kernel pended them, and its path, ``(slot address, construction spec id)`` from the root
#: (``Alternative.path``)
Walked = tuple[tuple[_Call, ...], tuple[tuple[str, str], ...]]


class ArgumentReadings(NamedTuple):
    """What ``Reader.argument`` read of one statement's words: the readings kept, in the grammar's order; whether the
    search was cut short; and whether the grammar's first alternative was left out (``first_left_out``: then
    ``readings[0]``, when there is one, is not the grammar's first reading, and an empty ``readings`` does not mean the
    kernel found none)."""

    readings: list[Walked]
    cut_short: bool
    first_left_out: bool


#: one alternative as ``_alternatives`` gives it: its plan, its walk (None when the walk raised) and its path
_Tried = tuple["TurnPlan", "_Walk | None", tuple[tuple[str, str], ...]]


async def _alternatives(runtime: Runtime, turn: Turn) -> tuple[list[_Tried], bool]:
    """Every alternative of ``turn`` through the statement root (``Runtime.alternatives``), in its order, each with its
    plan, its walk (``_resumed``) and its path, and whether the search was cut short. A walk that raises anything but
    the engine's error has no walk (None), with one WARNING naming the type."""
    found = await runtime.alternatives(turn, through=STATEMENT_ROOT)
    tried: list[_Tried] = []
    for alternative in found.found:
        walk: _Walk | None
        try:
            walk = await _resumed(runtime, alternative.plan)
        except RuntimeEngineError:
            raise
        except Exception as exc:  # noqa: BLE001 - one reading left out, never half-kept
            log.warning(
                "reader: an alternative's walk raised %s; it is left out",
                type(exc).__name__,
            )
            walk = None
        tried.append((alternative.plan, walk, alternative.path))
    return tried, found.cut_short


def _not_argued(exc: Exception) -> ArgumentReadings:
    """A statement's argument that raised ``exc`` (anything but the engine's error): no reading, cut short, nothing
    left out, with one WARNING naming the type alone (the message can quote the statement)."""
    log.warning(
        "reader: a statement's argument was not read (%s); it is kept as cut short",
        type(exc).__name__,
    )
    return ArgumentReadings([], True, False)


def _noticed(walk: _Walk) -> tuple[Notice, ...]:
    """What the argument grammar noticed on ``walk``: one ``Notice`` per ``relation`` and ``mark`` step (its ``kind``
    and ``word``), in order, each once; () unless the plan ended ``answered`` (see the module docstring)."""
    if walk.last.status != "answered":
        return ()
    found = (
        Notice(args["kind"], args["word"])
        for tool, args in walk.calls
        if tool in NOTICED_TOOLS and "kind" in args and "word" in args
    )
    return tuple(dict.fromkeys(found))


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
    slot, written ``{Name}`` (the form may write ``{Name:np}`` or ``{Name:clause}``; the body writes no kind). Every form
    is checked before any is taught: ``ValueError`` when a form's tool does not answer its state
    (``schema.TOOL_STATE``), a slot writes another kind (``UNKNOWN_SLOT_KIND``) or the form has other than one slot. A
    form ``teach`` refuses raises ``ValueError`` with the kernel's problems (about the form, never about a person); the
    forms before it stay taught."""
    slots: list[str] = []
    for form in forms:
        if TOOL_STATE.get(form.tool) != form.state:
            raise ValueError(
                f"answer form {form.text!r}: the tool {form.tool!r} does not answer {form.state!r}"
            )
        if unknown_slot_kind(form.text):
            raise ValueError(f"answer form {form.text!r}: {UNKNOWN_SLOT_KIND}")
        found = [match.group(1) for match in SLOT.finditer(form.text)]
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
    """A sentence to plan, as written (the text handed to ``plan``), its span in the turn, and for a sentence that is
    only a reply, its reply token (its plan is read for the kernel's reply frame, never walked)."""

    sentence: str
    span: tuple[int, int]
    reply: Literal["yes", "no"] | None = None


class Reader:
    """Reads a turn with ``runtime``'s grammar (see the module docstring); ``grammar`` is the grammar version's hash
    every receipt carries. ``answer_specs`` holds the spec ids of the answer forms in that grammar: a reading whose
    applied root is one of them is an answer, counted only as the module docstring says. ``trial`` holds the spec ids of
    the constructions on trial in that version (``growth.versions``): a receipt is ``trial`` when any construction name
    it carries maps (the kernel's ``spec_id``) to one of them. ``argument_rows`` holds the ids of the argument file's
    rows installed in that grammar: a receipt names those apart (``Receipt.argument_constructions``).

    The reader turns the standing writes of ``runtime`` off (``record_standing = False``). It runs the kernel's
    coroutines on a private event loop in a worker thread of its own, started on the first read and stopped by
    ``close``, so ``read`` is synchronous and works whether or not the caller is inside a running event loop."""

    def __init__(
        self,
        runtime: Runtime,
        grammar: str,
        answer_specs: frozenset[str] = NO_ANSWER_FORMS,
        trial: frozenset[str] = NOTHING_ON_TRIAL,
        argument_rows: frozenset[str] = NO_ARGUMENT_ROWS,
    ) -> None:
        self._runtime: Runtime = runtime
        self._grammar: str = grammar
        self._answer_specs: frozenset[str] = frozenset(answer_specs)
        self._trial: frozenset[str] = frozenset(trial)
        self._argument_rows: frozenset[str] = frozenset(argument_rows)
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
            items = [item for s, span in sentences for item in self._pieces(s, span)]
            return [
                self._plan(item, asked) if isinstance(item, _Job) else item
                for item in items
            ]

    def argument(self, words: str) -> ArgumentReadings:
        """Every reading of the argument in ``words`` (one statement's words, as the person wrote them) through the
        statement root (``argument.STATEMENT_ROOT``), in the grammar's order, whether the search was cut short, and
        whether the grammar's first alternative was left out (``ArgumentReadings``; spec 2b, at analysis). The readings
        are ``Runtime.alternatives`` through that root (at most its default count; the first is the grammar's first
        reading through the root, also when a form reads the words first), on the fixed turn ``read`` plans on, each
        walked as ``read`` walks a plan (``_resumed``); each is its walk's steps and its path (``Walked``).

        The words read are the statement's after its leading replies (``_argued_text``: "No, it is open" is read as "it
        is open"), so a step's spans are spans of ``words`` still. Fail closed: a reading whose walk does not end
        ``answered`` (a step refused, ``MAX_RESUMES`` spent), holds a step of a tool outside ``argument.ARGUMENT_TOOLS``,
        or raised anything but the engine's error (one WARNING, its type) is left out, never half-kept. When that
        reading is the grammar's first, ``first_left_out`` says so (also when every reading was left out), so the
        caller does not take ``readings[0]`` for the grammar's first. Words of more than ``MAX_PLANNED`` characters,
        words ``read`` never plans (a question, a kernel mark, marks alone) and a reply alone are not read: no reading,
        not cut short, nothing left out (a known limit: the caller keeps them bare). A peel or a search that raises
        anything but the engine's error (the kernel's message can quote the statement) gives no reading, cut short,
        nothing left out, with one WARNING naming its type alone: the caller keeps the statement as a cut-short read is
        and does not read it again (it would raise again).

        It records no standing (the reader's runtime records none, an alternative's plan never does) and keeps no plan
        of its own: a walk left out is left to the kernel, which expires it. Raises ``StaleGrammar`` when the engine
        holds another grammar now, and ``EngineUnavailable`` when the engine fails (an engine error out of the search or
        a resume, or an engine-failure diagnostic on an alternative's plan; as ``read``: no trace of the kernel's
        error)."""
        with engine_held(self._runtime):
            try:
                text = _argued_text(words)
            except Exception as exc:  # noqa: BLE001 - kept as a cut-short read is (see the docstring)
                return _not_argued(exc)
            if text is None:
                return ArgumentReadings([], False, False)
            turn = Turn(
                text=text,
                speaker=SPEAKER,
                addressee=None,
                participants=(SPEAKER,),
                chat_id=CHAT,
                message_id=None,
            )
            future = self._submit(_alternatives(self._runtime, turn))
            result: tuple[list[_Tried], bool] | str
            try:
                result = future.result()
            except concurrent.futures.CancelledError:
                raise  # the reader's own loop stopped under a read: plumbing, not a statement
            except RuntimeEngineError as exc:
                result = type(exc).__name__
            except Exception as exc:  # noqa: BLE001 - kept as a cut-short read is (see the docstring)
                return _not_argued(exc)
            # raised outside the except, so the kernel's error is neither cause nor context
            if isinstance(result, str):
                raise self._engine_failed(result, STATEMENT)
            tried, cut_short = result
            if any(
                str(d).startswith(ENGINE_FAILURE)
                for plan, _, _ in tried
                for d in plan.diagnostics
            ):
                raise self._engine_failed(RuntimeEngineError.__name__, STATEMENT)
            kept = [
                (index, (walk.calls, path))
                for index, (_, walk, path) in enumerate(tried)
                if walk is not None
                and walk.last.status == "answered"
                and all(tool in ARGUMENT_TOOLS for tool, _ in walk.calls)
            ]
            first_left_out = bool(tried) and (not kept or kept[0][0] != 0)
            return ArgumentReadings(
                [reading for _, reading in kept], cut_short, first_left_out
            )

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

    def _pieces(self, sentence: str, span: tuple[int, int]) -> list[Read | _Job]:
        """A sentence's items (``_items``), in order: a sentence of at most ``MAX_PLANNED`` characters whole; a longer
        one that is never planned (``_never_planned``: a question, a kernel mark) whole too, so its leading replies are
        peeled as a short one's are and the rest is refused whole (``_job``), no piece of it planned; any other in
        pieces (``split_long``), the first with its leading replies peeled, each later one as it is (``_job``). No kernel
        work."""
        if len(sentence) <= MAX_PLANNED:
            return self._items(sentence, span)
        try:
            if _never_planned(sentence):
                return self._items(sentence, span)
            first, *rest = split_long(sentence, span)
        except Exception as exc:  # noqa: BLE001 - see the module docstring
            return [self._failed(sentence, span, exc)]
        return [*self._items(*first), *(self._job(text, at) for text, at in rest)]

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
        """``sentence`` as a ``_Job`` (planned as written), or unread when it is never planned: ``_never_planned``, or
        longer than ``MAX_PLANNED`` (a piece ``split_long`` found no clause mark in)."""
        if _never_planned(sentence) or len(sentence) > MAX_PLANNED:
            return _unread(sentence)
        return _Job(sentence, span, reply)

    def _plan(self, job: _Job, asked: tuple[str, str] | None) -> Read:
        turn = Turn(
            text=job.sentence,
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
        applied = tuple(walk.first.reading.get("applied") or ())
        argued = tuple(n for n in applied if spec_id(n) in self._argument_rows)
        constructions = tuple(
            n for n in applied if spec_id(n) not in self._argument_rows
        )
        receipt = Receipt(
            constructions=constructions,
            grammar=self._grammar,
            span=job.span,
            asked=asked[0] if asked is not None else None,
            trial=any(spec_id(name) in self._trial for name in constructions),
            argument_constructions=argued,
        )
        effects = self._effects(walk, receipt)
        if effects and walk.first.reading.get("root") in self._answer_specs:
            effects = self._answered(effects, asked)
        return Read(
            sentence=job.sentence,
            effects=effects,
            reply=None,
            unread=not effects,
            noticed=_noticed(walk),
        )

    def _replied(self, job: _Job, token: Literal["yes", "no"], plan: TurnPlan) -> Read:
        """A sentence that is only a reply: the reply the kernel read it as (``_kernel_reply``), else unread. Its
        ``sentence`` is the token as written."""
        reply = _kernel_reply(plan)
        if reply is None:
            return _unread(job.sentence)
        return Read(
            sentence=job.sentence[: len(token)], effects=(), reply=reply, unread=False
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

    def _engine_failed(self, kind: str, what: str = TURN) -> EngineUnavailable:
        """The engine's failure of type ``kind`` while ``what`` was read (``TURN``, ``STATEMENT``): one WARNING and the
        error, both naming the type alone."""
        log.warning(
            "reader: the runtime engine failed (%s); %s was not read", kind, what
        )
        return EngineUnavailable(
            f"the runtime engine failed ({kind}); {what} was not read"
        )

    # -- effects ------------------------------------------------------------------------------------------------------

    def _effects(self, walk: _Walk, receipt: Receipt) -> tuple[Effect, ...]:
        """The walk's state-change steps as effects, in the order the kernel pended them (an argument step is no
        effect); () when the sentence is not read (see the module docstring)."""
        if walk.last.status != "answered":
            return ()
        return tuple(
            Effect(tool, args["about"], args["text"], args.get("to"), receipt)
            for tool, args in walk.calls
            if tool in TOOL_STATE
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
