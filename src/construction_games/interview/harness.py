"""The harness an interviewing agent talks to: the only way the agent reaches a session's state graph.

This module is the interview and nothing else. The interview elicits: a person talks about a topic and the
interviewer uses the grammar only to know where the conversation is on the topic's map, so it can decide where to go.
Nothing is put back to the person for approval, no reply is read as a judgement of a reading, and nothing is graded: a
turn is a turn. The analysis comes afterwards, over every session together, and then the person looks over their view
and says what is not quite right: the member check, which lives in ``recap`` and runs over a closed session's log.

The interview, per person turn:

1. ``turn(text)`` appends the ``said`` event to the input log before anything is read, then folds the whole session
   (``state.fold``). ``start()`` instead begins a session (new or resumed from its log), appending nothing.
2. The agent may call ``propose_fill`` to note a reading the forms missed. A fill is admitted only for a reachable key
   (``state.admit_agent_fill``), a quote found word for word in the person's last turn that is not a bare ``yes`` or
   ``no``, and while the turn has fewer than ``MAX_TURN_FILLS`` admitted fills; an admitted fill is appended as an
   ``agent_fill`` event and the session folded again. A refused one leaves no trace.
3. The agent may call ``places()``: the open places the next question may be about, ranked as the policy ranks them
   (``policy.probes``), at most three, each with the key it hangs under and the person's words a question about it
   would carry; and ``coverage()``: how far this person has gone in each state, the turn's fills counted. The agent
   chooses where to go from them and from its own map of the topic (the harness holds no seed category).
4. The agent calls ``next(choice)`` once (``choice``: a place's index in ``places()``; the first when none is given or
   it is out of range, and the ``asked`` event's ``chosen`` says whether the place was the agent's). The move is:

   * a question (``ask``, logged as ``asked``) about the place chosen, while fewer than ``budget`` questions were
     asked. It carries the reading it follows from: the words of the current entry of the key it hangs under
     (``SessionState.current``), without their trailing run of marks (``carried_words``); a question about the
     meaning carries nothing. The words are ``Move.quote``, logged as the event's ``text`` with their ``turn``, and
     the agent must say them word for word (``wording_refused``);
   * the closing line (``close``, logged as ``closed`` once per session) when no place is left or the budget is used.
     ``end()`` gives it when the person says they are done. A closed session asks nothing more;
   * after a turn that could not be read, the fixed failure line.

The agent is not trusted, so the bounds live here: questions are budgeted, so every session reaches the closing line
whatever fills the agent proposes, and one turn admits at most ``MAX_TURN_FILLS`` fills. Failed turns are bounded too:
the harness counts failed turns in a row during its own lifetime (the count is not logged), and from the
``MAX_FAILED_TURNS``-th on ``next()`` gives the close with ``policy.UNAVAILABLE_LINE`` instead of the failure line,
until a turn is read again, which resets the count. The unavailable close logs nothing: that session did not finish.

The interviewer's event for a turn is appended after the agent's fills, because the fold reads an agent fill against
the ``said`` event just before it. The harness folds the whole session every time, and reads each ``(text, asked)``
once per ``Harness`` (a read that raised is not cached), so earlier turns are not read again. The ``asked`` it reads a
turn with is the one the fold gives that turn: the key of the ``asked`` event the turn answers (``state.paired``), the
meaning keyed by the topic.

A turn that could not be read. When ``turn()`` fails after the ``said`` event is on the log (the engine is
unavailable, or anything else raises), the harness appends a ``failed`` event naming that turn (no text). A failed turn
answers nothing, live and on replay (``state.paired``): the question that was pending is still pending, so the turn the
person sends again answers it. Whatever the failed turn says is read with the next fold into ordinary entries. When the
marker itself cannot be written, the next ``turn()`` writes it before logging its own turn. A failure in
``propose_fill`` marks nothing on the log: that turn was read.

Resuming. When the log a harness starts from still holds an unanswered ``asked`` event (it ends in it, or only failed
turns follow it), the first ``next()`` after ``start()`` gives that same question again, rebuilt from the logged event,
and appends nothing: the person's answer is then paired with the original event. A log that holds the close gives the
close again, and appends nothing either. A log that ends in a turn (the process stopped before its move) goes on from
it; when it cannot be read then, it is marked ``failed``. A session is not tied to the grammar it began under: the
interview decides nothing under a grammar, so it goes on under the reader there is, and every move logs that reader's
grammar hash.

A log from an older version. A session whose log holds a ``reflected`` event (a check, which this version never
gives) is refused with ``OlderLog``: nothing is read or logged, ``next()`` gives the unavailable close, and the person
starts a new session. Nothing migrates such a log.

Errors. ``start()``, ``turn()`` and ``propose_fill()`` mark the turn failed before raising anything other than
``EngineUnavailable`` (which gives a failed context) and ``OlderLog``, a log that cannot be read (``OSError``, or
``ValueError`` for a malformed line) included, so a following ``next()`` gives the failure line, computes no stale move
and appends nothing. ``next()`` itself gives the failure line, without raising, when it cannot read the log.

Choices made to keep the agent bounded and the log replayable: ``start()`` is called at most once and only before any
turn; every ``start()`` or ``turn()`` is answered by exactly one ``next()`` before the next ``turn()``; a position,
reason, objection, example, condition or link with a blank ``about`` is refused as ``state_not_open``; an admitted fill
whose words repeat an entry already held (which the fold drops) is still logged, and the held entry is returned; the
context of ``start()`` lists every entry the log already holds as new.

Nothing here logs or raises with the person's words, a quote or the person id.
"""

from __future__ import annotations

import logging
import re
import unicodedata
import uuid
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from construction_games.interview.log import Event, EventKind, InputLog
from construction_games.interview.policy import (
    CLOSING_LINE,
    FAILED_LINE,
    UNAVAILABLE_LINE,
    Coverage,
    coverage,
    parent_key,
    probes,
)
from construction_games.interview.reader import (
    EngineUnavailable,
    Reader,
    without_final_marks,
)
from construction_games.interview.recap import identity_of
from construction_games.interview.schema import PARENT
from construction_games.interview.state import (
    Fill,
    Identity,
    Notice,
    Read,
    Refused,
    SessionState,
    admit_agent_fill,
    closed,
    fold,
    identity,
    paired,
    squash,
)

Key = tuple[str, str]

log = logging.getLogger(__name__)

#: at most this many admitted agent fills per turn
MAX_TURN_FILLS = 3
#: after this many failed turns in a row, the move is the unavailable close until a turn is read
MAX_FAILED_TURNS = 3
#: a quote that is only one of these (lowercased, punctuation and whitespace removed) is a reply, not a fill
REPLY_WORDS = frozenset({"yes", "no"})


@dataclass(frozen=True)
class Place:
    """One open place the next question may be about: its ``state`` and ``about``, the key it hangs under (``under``:
    None for the meaning) and the person's words a question about it would carry (``quote``: None when it carries
    none)."""

    state: str
    about: str
    under: Key | None
    quote: str | None


@dataclass(frozen=True)
class TurnContext:
    """What the agent learns from a turn (or the start). ``fills``: the entries new since the previous context, placed
    or unattached. ``cited``: the categories the harness's ``cited`` callable gives for each new entry (read by a
    construction or by the agent), in order, without duplicates (empty without the callable). ``open``:
    ``state.open()``. ``unread``: this turn's sentences no construction read, for the agent only. ``failed``: the turn
    was logged but could not be read; every list is then empty. ``noticed``: each sentence of this turn the argument
    grammar noticed something in (spec 2g), with its notices, in the turn's order; for the interviewer's request
    only, computed from the turn's reads, in memory, never logged or saved."""

    fills: list[Fill]
    cited: list[Any]
    open: list[tuple[str, str]]
    unread: list[str]
    failed: bool
    noticed: list[tuple[str, tuple[Notice, ...]]] = field(default_factory=list)


@dataclass(frozen=True)
class Move:
    """What the interviewer may say next. ``ask``: word a question about ``state`` and ``about`` and nothing else,
    holding ``quote`` (the person's words the question carries, when not None) word for word (``wording_refused``).
    ``close`` and ``failed``: say ``text`` exactly. The harness never sees the line the interviewer says: whatever
    words a move (an agent, a Hermes plugin) must check its wording with ``wording_refused`` before saying it, and say
    the move's own line when refused."""

    kind: Literal["ask", "close", "failed"]
    state: str | None = None
    about: str | None = None
    text: str | None = None
    quote: str | None = None


class HarnessError(RuntimeError):
    """The agent called the harness out of turn. The message names the call, never the person's words."""


class OlderLog(HarnessError):
    """The session's log holds a ``reflected`` event: a check, which an older version gave and this one never does.
    ``start()``, or a ``turn()`` given with no ``start()``, raises this before reading or logging anything; the session
    is not continued and nothing migrates it. A fixed message."""

    def __init__(self) -> None:
        super().__init__(
            "the session's log holds a check from an older version: it is not continued; start a new session"
        )


def _failed_context() -> TurnContext:
    return TurnContext(fills=[], cited=[], open=[], unread=[], failed=True)


def shown_word(sentence: str, word: str) -> str:
    """The person's own writing of a notice's ``word`` (the grammar's, lowercase): the slice of ``sentence`` that
    matches it as a whole word ignoring case, else any slice that matches it ignoring case, else ``word`` as it is."""
    escaped = re.escape(word)
    for pattern in (rf"(?<!\w){escaped}(?!\w)", escaped):
        found = re.search(pattern, sentence, re.IGNORECASE)
        if found:
            return found.group()
    return word


def _next_seq(events: list[Event]) -> int:
    return max((event.seq for event in events), default=0) + 1


def wording_refused(move: Move, wording: str) -> Refused | None:
    """Why the interviewer may not say ``wording`` for ``move``, or None when it may. A question that carries the
    person's words (``Move.quote``) must hold them word for word and whole: exactly as given (case included), with no
    letter or digit right before or after them, so "too slower" does not carry "too slow" (``quote_dropped``); any
    other question may be worded freely; the close and the failure line are said exactly as the move's ``text``
    (``not_the_text``). The harness never sees what the interviewer says: the caller that words a move must apply this
    (``agent.ModelAgent`` does)."""
    if move.kind == "ask":
        if move.quote is None or _whole(move.quote, wording):
            return None
        return Refused("quote_dropped")
    return None if wording == (move.text or "") else Refused("not_the_text")


def carried_words(text: str) -> str | None:
    """The words a question carries from an entry whose words are ``text``: ``text`` without its trailing run of ``.``,
    ``!`` and whitespace (``reader.without_final_marks``), so the model, the check, the template and the page hold the
    same words; None when nothing is left."""
    return without_final_marks(text) or None


def _whole(quote: str, text: str) -> bool:
    """Whether ``quote`` occurs in ``text`` exactly, with no letter or digit right before or after it."""
    return (
        bool(quote) and re.search(rf"(?<!\w){re.escape(quote)}(?!\w)", text) is not None
    )


def _is_reply(quote: str) -> bool:
    """Whether ``quote``, lowercased with punctuation and whitespace removed, is a bare reply word."""
    kept = "".join(
        char
        for char in quote.lower()
        if not (char.isspace() or unicodedata.category(char).startswith("P"))
    )
    return kept in REPLY_WORDS


def _fills_this_turn(events: list[Event]) -> int:
    """The admitted agent fills logged since the last ``said``."""
    count = 0
    for event in events:
        if event.kind == "said":
            count = 0
        elif event.kind == "agent_fill":
            count += 1
    return count


def _reissued(events: Sequence[Event]) -> Move | None:
    """The move the log ``events`` (a session's, in ``seq`` order) still waits on, rebuilt from it: the close when the
    session is closed; else the question still pending (``state.paired``: the log ends in it, or only failed turns
    followed it), with the words it carried; None when there is none."""
    if closed(events):
        return Move("close", text=CLOSING_LINE)
    event = paired(events)[1]
    if event is None or event.kind != "asked":
        return None
    return Move("ask", event.state, event.about, quote=event.text)


def _key_in(topic_key: str, state: str, about: str) -> Key:
    """As the fold keys it: the meaning by the topic (``topic_key``, squashed), anything else by its squashed
    ``about``."""
    return (state, topic_key) if state == "meaning" else (state, squash(about))


def _asked_in(topic_key: str, event: Event | None) -> Key | None:
    """The ``asked`` the fold reads the turn that answers ``event`` with: None for no event, and for a state outside
    the schema (a ``recap`` event names none)."""
    if event is None or event.state not in PARENT:
        return None
    return _key_in(topic_key, event.state, event.about or "")


def asked_of(events: Iterable[Event], topic: str) -> dict[int, Key | None]:
    """The ``asked`` each turn of the session ``events`` is read with, by the turn's ``seq``, as the fold pairs them
    (``state.paired``): the key of the question the turn answers, the meaning keyed by the topic; None for a turn that
    answers none (a failed turn among them)."""
    topic_key = squash(topic)
    return {
        seq: _asked_in(topic_key, event) for seq, event in paired(events)[0].items()
    }


def _entries(state: SessionState) -> list[Fill]:
    """Every entry of ``state``: the placed ones by key, then the unattached ones."""
    placed = [fill for fills in state.fills.values() for fill in fills]
    return [*placed, *state.unattached]


class Harness:
    """One person's session on one topic (see the module docstring). ``session`` names the session in ``log`` (a new
    id when None); ``budget`` is the number of questions asked on the topic before the interviewer stops asking.
    ``cited`` (the grammar's ``cite``) gives the categories an entry echoes; each context's ``cited`` comes from it."""

    def __init__(
        self,
        person: str,
        topic: str,
        reader: Reader,
        log: InputLog,
        session: str | None = None,
        budget: int = 4,
        cited: Callable[[Fill], Sequence[Any]] | None = None,
    ) -> None:
        self._person: str = person
        self._topic: str = topic
        self._topic_key: str = squash(topic)
        self._reader: Reader = reader
        self._log: InputLog = log
        self._session: str = (
            session if session is not None else f"s-{uuid.uuid4().hex[:12]}"
        )
        self._budget: int = budget
        self._cite: Callable[[Fill], Sequence[Any]] | None = cited
        self._cache: dict[tuple[str, Key | None], list[Read]] = {}
        self._state: SessionState = fold([], self._read, topic)
        self._known: set[Identity] = set()
        self._began: bool = False  # start() or turn() has run
        self._pending: bool = False  # a start or turn waits for its move
        self._fillable: bool = False  # a turn was read and next() has not run
        self._failed: bool = False  # the waiting start or turn could not be read
        # the log is an older version's (``OlderLog``): nothing more is read, logged or accepted
        self._older: bool = False
        # the unanswered move the log ended in, given again by the first next() after start()
        self._reissue: Move | None = None
        self._failures: int = 0  # failed turns in a row, in this harness's lifetime
        # the seq of a failed turn whose ``failed`` event could not be written yet
        self._unmarked: int | None = None

    # -- the interview ------------------------------------------------------------------------------------------------

    def start(self) -> TurnContext:
        """Begin the session: fold whatever the log already holds for it, append nothing. Once per harness, before
        any turn."""
        if self._began:
            raise HarnessError("start: the session has already begun in this harness")
        self._began, self._pending, self._fillable = True, True, False
        last: Event | None = None
        try:
            events = self._events()
            self._continued(events)
            if events and events[-1].kind == "said":
                last = events[-1]  # the process stopped before this turn was read
            self._state = self._fold(events)
        except OlderLog:
            raise  # nothing read or logged, and nothing will be: next() gives the unavailable close
        except EngineUnavailable:
            self._fail_turn(last)
            return _failed_context()
        except BaseException:
            self._fail_turn(last)
            raise
        self._failed, self._failures = False, 0
        self._reissue = _reissued(events)
        return self._context([])

    def turn(self, text: str) -> TurnContext:
        """Log the person's turn, then read and fold the session and return what the agent may use. When the engine
        fails, the turn stays logged and the context is ``failed``."""
        if self._pending:
            raise HarnessError(
                "turn: the previous turn has no move yet; call next() first"
            )
        if self._older:
            raise HarnessError(
                "turn: the session is not continued (an older version's log); start a new session"
            )
        self._began, self._pending, self._fillable = True, True, False
        said: Event | None = None
        try:
            before = self._events()
            self._continued(before)
            if self._unmarked is not None:
                # a failed turn whose marker could not be written: it is written before the next turn is logged
                self._mark_failed(before, self._unmarked)
                self._unmarked = None
                before = self._events()
            said = self._event("said", seq=_next_seq(before), text=text)
            self._log.append(said)  # before anything is read
            state = self._fold([*before, said])
            reads = self._read(text, _asked_in(self._topic_key, paired(before)[1]))
        except OlderLog:
            raise  # raised before the turn was logged: nothing read or logged, next() gives the unavailable close
        except EngineUnavailable:
            self._fail_turn(said)
            return _failed_context()
        except BaseException:
            self._fail_turn(said)  # no stale move: next() gives the failure line
            raise
        self._failed, self._fillable, self._state = False, True, state
        self._failures = 0
        noticed = [(read.sentence, read.noticed) for read in reads if read.noticed]
        return self._context([read.sentence for read in reads if read.unread], noticed)

    def propose_fill(
        self, state: str, about: str, quote: str, model: str, to: str | None = None
    ) -> Fill | Refused:
        """Fill ``(state, about)`` with ``quote``, found word for word (first occurrence) in the person's last turn.
        Refused, with nothing logged and the state unchanged, when the turn already has ``MAX_TURN_FILLS`` admitted
        fills (``turn_limit``), the quote is not in that turn (``span_not_in_turn``), the quote is a bare ``yes`` or
        ``no`` (``is_reply``), or the key is not reachable or has a blank ``about`` (``state_not_open``). Admitted, it
        is logged as an ``agent_fill`` event of ``model`` and the entry is returned from a fresh fold. Only after a
        turn that was read, before ``next()``."""
        if not self._fillable:
            raise HarnessError(
                "propose_fill: allowed only after a turn that was read and before next()"
            )
        try:
            return self._propose_fill(state, about, quote, model, to)
        except BaseException:
            self._fail()  # no stale move: next() gives the failure line
            raise

    def _propose_fill(
        self, state: str, about: str, quote: str, model: str, to: str | None
    ) -> Fill | Refused:
        events = self._events()
        if _fills_this_turn(events) >= MAX_TURN_FILLS:
            return Refused("turn_limit")
        last_said = next((e for e in reversed(events) if e.kind == "said"), None)
        text = (last_said.text or "") if last_said is not None else ""
        start = text.find(quote) if quote else -1
        if start < 0:
            return Refused("span_not_in_turn")
        if _is_reply(quote):
            return Refused("is_reply")
        span = (start, start + len(quote))
        refused = admit_agent_fill(self._state, last_said, state, about, span)
        if refused is not None:
            return refused
        if state != "meaning" and not squash(about):
            return Refused("state_not_open")
        assert last_said is not None  # admit_agent_fill refuses a session with no turn
        target = to if state == "link" else None
        event = self._event(
            "agent_fill",
            seq=_next_seq(events),
            state=state,
            about=about,
            span=span,
            model=model,
            to=target,
        )
        self._log.append(event)
        self._state = self._fold([*events, event])
        fill = self._resolve(
            identity_of((state, about, last_said.seq, quote, target), self._topic)
        )
        self._known.add(identity(fill))
        return fill

    def places(self) -> list[Place]:
        """The open places the next question may be about, best first, at most ``policy.MAX_PLACES`` (see the module
        docstring): what ``next(choice)`` chooses among. [] when the next move is not a question: after a turn that
        could not be read, when a pending move is given again, once the session is closed or the questions are spent,
        and when the log cannot be read. It logs nothing. Only while a start or a turn waits for its move; a fill
        admitted after it can change what is offered, so the agent asks once its fills are proposed."""
        if not self._pending:
            raise HarnessError("places: no turn is waiting for a move")
        if self._older or self._failed or self._reissue is not None:
            return []
        try:
            offered = self._offered(self._events())
        except (OSError, ValueError):
            return []  # next() says so
        topic = self._state.topic
        return [Place(*key, parent_key(topic, key), words) for key, words, _ in offered]

    def coverage(self) -> dict[str, Coverage]:
        """How far the person has gone in each state (``policy.coverage``: filled, thin or untouched), from the latest
        fold: read after the turn's fills, it counts them."""
        return coverage(self._state)

    def next(self, choice: int | None = None) -> Move:
        """Decide and log what the interviewer may say next (see the module docstring); when it is a question, about
        the place at ``choice`` in ``places()``, or the first when the agent names none (None) or one that was not
        offered; the ``asked`` event says which (``chosen``). Once per turn."""
        if not self._pending:
            raise HarnessError("next: no turn is waiting for a move")
        self._pending = self._fillable = False
        reissue, self._reissue = self._reissue, None
        if self._older:
            # the session is not continued: no move of it is given, nothing is logged, and the person is not asked to
            # send anything again
            return Move("close", text=UNAVAILABLE_LINE)
        if self._failed:
            return self._failure_move()
        if reissue is not None:
            return reissue  # the log still waits on it: the same move, nothing appended
        try:
            events = self._events()
        except (OSError, ValueError) as exc:
            log.warning(
                "harness: the input log could not be read (%s); the move is the failure line",
                type(exc).__name__,
            )
            self._fail()
            return self._failure_move()
        return self._question(events, choice) or self._close(events)

    def end(self) -> Move:
        """The person says they are done: the close, logged unless the session already holds it. Not while a turn
        waits for its move."""
        if self._pending:
            raise HarnessError(
                "end: the previous turn has no move yet; call next() first"
            )
        return self._close(self._events())

    def state(self) -> SessionState:
        """The latest fold of the session."""
        return self._state

    # -- failure ------------------------------------------------------------------------------------------------------

    def _continued(self, events: Sequence[Event]) -> None:
        """Raise ``OlderLog``, and leave this harness refusing everything after it, when the session ``events`` holds
        a ``reflected`` event (an older version's check)."""
        if any(event.kind == "reflected" for event in events):
            self._older, self._fillable = True, False
            raise OlderLog

    def _fail(self) -> None:
        """Mark the waiting turn failed (no fill may follow) and count it among the failed turns in a row."""
        self._failed, self._fillable = True, False
        self._failures += 1

    def _fail_turn(self, said: Event | None) -> None:
        """``_fail``, and mark the turn ``said`` (logged, then not read) with a ``failed`` event, so that it answers
        nothing live or on replay. Nothing is marked when the turn was never logged (``said`` is None). When the marker
        cannot be written it is kept for the next ``turn()``, which writes it before logging its own turn. Never
        raises."""
        self._fail()
        if said is None:
            return
        try:
            self._mark_failed(self._events(), said.seq)
        except Exception as exc:
            self._unmarked = said.seq
            log.warning(
                "harness: a failed turn could not be marked (%s); it is marked before the next turn",
                type(exc).__name__,
            )

    def _mark_failed(self, events: list[Event], seq: int) -> None:
        """Append the ``failed`` event of the turn ``seq`` to the log (whose events are ``events``), unless that turn
        is not on the log or already has one."""
        logged = any(event.kind == "said" and event.seq == seq for event in events)
        marked = any(event.kind == "failed" and event.turn == seq for event in events)
        if logged and not marked:
            self._log.append(self._event("failed", seq=_next_seq(events), turn=seq))

    def _failure_move(self) -> Move:
        """The failure line, or the unavailable close once ``MAX_FAILED_TURNS`` turns in a row have failed."""
        if self._failures >= MAX_FAILED_TURNS:
            return Move("close", text=UNAVAILABLE_LINE)
        return Move("failed", text=FAILED_LINE)

    # -- reading and folding ------------------------------------------------------------------------------------------

    def _read(self, text: str, asked: Key | None) -> list[Read]:
        """``reader.read`` through the harness's cache; a read that raises is not cached."""
        key = (text, asked)
        found = self._cache.get(key)
        if found is None:
            found = self._reader.read(text, asked)
            self._cache[key] = found
        return list(found)

    def _fold(self, events: list[Event]) -> SessionState:
        return fold(events, self._read, self._topic)

    def _events(self) -> list[Event]:
        return sorted(self._log.events(self._session), key=lambda event: event.seq)

    def _event(
        self,
        kind: EventKind,
        *,
        seq: int,
        text: str | None = None,
        state: str | None = None,
        about: str | None = None,
        span: tuple[int, int] | None = None,
        model: str | None = None,
        to: str | None = None,
        turn: int | None = None,
        grammar: str | None = None,
        chosen: bool | None = None,
    ) -> Event:
        """An event of this session with the fields an interview logs."""
        return Event(
            kind=kind,
            session=self._session,
            person=self._person,
            topic=self._topic,
            seq=seq,
            text=text,
            state=state,
            about=about,
            span=span,
            model=model,
            to=to,
            turn=turn,
            grammar=grammar,
            chosen=chosen,
        )

    # -- what the agent learns ----------------------------------------------------------------------------------------

    def _context(
        self,
        unread: list[str],
        noticed: list[tuple[str, tuple[Notice, ...]]] | None = None,
    ) -> TurnContext:
        """What the agent learns from the start or turn just read: the new entries and what they echo, the open keys,
        the turn's ``unread`` sentences and what the grammar ``noticed`` in them."""
        fills = self._new_fills()
        return TurnContext(
            fills=fills,
            cited=self._cited(fills),
            open=self._state.open(),
            unread=unread,
            failed=False,
            noticed=noticed or [],
        )

    def _new_fills(self) -> list[Fill]:
        entries = _entries(self._state)
        new = [fill for fill in entries if identity(fill) not in self._known]
        self._known.update(identity(fill) for fill in entries)
        return new

    def _cited(self, fills: list[Fill]) -> list[Any]:
        """The categories ``cited`` gives for each of ``fills``, in order, without duplicates; [] without ``cited``."""
        out: list[Any] = []
        if self._cite is None:
            return out
        for fill in fills:
            for category in self._cite(fill):
                if category not in out:
                    out.append(category)
        return out

    def _resolve(self, same: Identity) -> Fill:
        """The entry an admitted fill became: the one with its identity or, when the fold dropped it as a repeat, the
        held entry with its key, words and target from an earlier turn."""
        entries = _entries(self._state)
        found = next((fill for fill in entries if identity(fill) == same), None)
        if found is not None:
            return found
        state, about, turn, words, to = same
        held = [
            fill
            for fill in entries
            if (identity(fill)[:2], identity(fill)[3:]) == ((state, about), (words, to))
            and fill.turn < turn
            and fill.status != "withdrawn"
        ]
        if not held:
            raise RuntimeError("an admitted agent fill is missing from the fold")
        return held[0]

    # -- the move -----------------------------------------------------------------------------------------------------

    def _offered(self, events: list[Event]) -> list[tuple[Key, str | None, int | None]]:
        """The open keys the next question may be about (``policy.probes``: ranked, at most ``MAX_PLACES``), each with
        the words a question about it carries and their turn: those of the entry it hangs under (``_carried``, as
        ``carried_words`` gives them), only the first time: none when an earlier ``asked`` event carried the same words
        from the same turn; none, with no turn, for the meaning; [] once the session is closed or the questions are
        spent."""
        if closed(events):
            return []
        asked = [event for event in events if event.kind == "asked"]
        counts = Counter(
            key
            for event in asked
            if (key := _asked_in(self._topic_key, event)) is not None
        )
        carried = {(event.text, event.turn) for event in asked if event.text}
        offered: list[tuple[Key, str | None, int | None]] = []
        for key in probes(self._state, counts, self._budget):
            entry = self._carried(key)
            words = carried_words(entry.text) if entry is not None else None
            if entry is None or not words or (words, entry.turn) in carried:
                offered.append((key, None, None))
            else:
                offered.append((key, words, entry.turn))
        return offered

    def _question(self, events: list[Event], choice: int | None) -> Move | None:
        """The question about the place at ``choice`` among those offered (``_offered``), or about the first when
        ``choice`` is None or out of range (the one range guard), carrying the reading it follows from, logged with
        whether the place was the agent's choice (``chosen``); None when no place is offered."""
        offered = self._offered(events)
        if not offered:
            return None
        at = choice if choice is not None and 0 <= choice < len(offered) else None
        key, words, turn = offered[at or 0]
        self._log.append(
            self._event(
                "asked",
                seq=_next_seq(events),
                state=key[0],
                about=key[1],
                text=words,
                turn=turn,
                grammar=self._reader.grammar,
                chosen=at is not None,
            )
        )
        return Move("ask", key[0], key[1], quote=words)

    def _carried(self, key: Key) -> Fill | None:
        """The entry a question about ``key`` carries: the current entry of the key it hangs under; None for the
        meaning, which hangs under nothing."""
        parent = parent_key(self._state.topic, key)
        return None if parent is None else self._state.current(*parent)

    def _close(self, events: list[Event]) -> Move:
        """The closing line, logged as ``closed`` unless the session ``events`` already holds it."""
        if not closed(events):
            self._log.append(
                self._event(
                    "closed", seq=_next_seq(events), grammar=self._reader.grammar
                )
            )
        return Move("close", text=CLOSING_LINE)
