"""The harness an interviewing agent talks to: the only way the agent reaches a session's state graph.

The agent understands talk the grammar cannot read yet, but it never writes the state itself. Per person turn:

1. ``turn(text)`` appends the ``said`` event to the input log before anything is read, folds the whole session
   (``state.fold``) and, when the turn answers a reflection, grades it (``grade.grade``) and records the grade in the
   standing ledger against the constructions that read the reflected entry, after logging it as a ``graded`` event (the
   grade, the names credited, the reader's grammar hash, the reply's turn). ``start()`` instead begins a session (new or
   resumed from its log), appending nothing.
2. The agent may call ``propose_fill``. A fill is admitted only for a reachable key (``state.admit_agent_fill``), a
   quote found word for word in the person's last turn that is not a bare reply word (``yes`` or ``no``), and while
   the turn has fewer than ``MAX_TURN_FILLS`` admitted fills; an admitted fill is appended as an ``agent_fill`` event
   and the session folded again. A refused one leaves no trace.
3. The agent calls ``next()`` once. The harness decides what the interviewer may say and logs it: the exact reflection
   of a proposed entry not yet reflected (``reflected``), while the session has fewer than ``reflections`` reflections;
   else a question about the one open key ``policy.next_probe`` picks (``asked``), while fewer than ``budget``
   questions were asked; else the closing line (``closed``, logged once per session: a later close in the same
   session logs nothing). After a turn that could not be read, it is the fixed failure line. The unavailable close
   (below) logs nothing: that session did not finish.

The agent is not trusted, so the bounds live here: questions and reflections are both budgeted, so every session
reaches the closing line whatever fills the agent proposes, and one turn admits at most ``MAX_TURN_FILLS`` fills.
Failed turns are bounded too: the harness counts failed turns in a row during its own lifetime (the count is not
logged), and from the ``MAX_FAILED_TURNS``-th on ``next()`` gives the close with ``policy.UNAVAILABLE_LINE`` instead
of the failure line, until a turn is read again, which resets the count.

The interviewer's event for a turn is appended after the agent's fills, because the fold reads an agent fill against
the ``said`` event just before it. Reading and caching: the harness folds the whole session every time, and reads each
``(text, asked)`` once per ``Harness`` (a read that raised is not cached), so earlier turns are not read again. The
``asked`` it reads a turn with is the one the fold gives that turn: the key of the last ``asked`` or ``reflected``
event after the previous ``said``, the meaning keyed by the topic.

Grading and standing follow the fold's pairing of a turn with the interviewer's event before it (``state.paired``).
A turn is graded only when the event it answers is a ``reflected`` one, and only the turn being appended is graded
(or, on a resume, a turn the log ends in: below). Every grade is logged when it is given, as one ``graded`` event right
after the reply, with the construction names it credits: those of the reflected entry, in the fold as it stood when it
was reflected, when it has a receipt (a construction read it) and no ``agent_fill`` event also produced it; none for an
agent-read entry, or a construction reading the agent also made word for word (``reply_grade``). A resume never grades
an earlier turn again, so each reply is logged at most once. The standing ledger records the same grade against the
same names (nothing when there are none). The batch's standing is the fold of the logged grades
(``grade.fold_grades``): a grade is a fact about what the person said to what was reflected under the grammar of that
moment, and is never recomputed under another.

A turn that could not be read. When ``turn()`` fails after the ``said`` event is on the log (the engine is
unavailable, or anything else raises) and before a grade was logged for it, the harness appends a ``failed`` event
naming that turn (no text). A failed turn answers nothing, live and on replay (``state.paired``): its reply word
confirms, corrects and rejects nothing and is never graded, and the question or reflection that was pending is still
pending, so the reply the person sends again answers it and is graded as usual. Whatever else the failed turn says is
read with the next turn into ordinary proposed entries. So every reply the fold applies has its ``graded`` event,
unless the process stopped, or the log could not be written, between a turn and its grade (or its marker) and the
session was not resumed; the batch counts such a reply and promotes no trial form over it
(``growth.batch.BatchReport.ungraded_replies``, ``held_back``). When the marker itself cannot be written, the next
``turn()`` writes it before logging its own turn. A failure in ``propose_fill`` marks nothing on the log: that turn
was read and graded.

Resuming. When the log a harness starts from still holds an unanswered ``asked`` or ``reflected`` event (it ends in
it, or only failed turns follow it), the first ``next()`` after ``start()`` gives that same move again, rebuilt from
the logged event, and appends nothing: the person's answer is then paired with the original event. A log that ends in
``closed`` gives the close again, and appends nothing either. A log that ends in a ``said`` event with nothing after it
(the process stopped before the turn was read, or before anything followed it) has that turn processed by ``start()``,
before anything is issued: it is read and, when it answers a reflection, graded and logged, once (a later resume finds
the ``graded`` event after it); when it cannot be read then, it is marked ``failed``.

Errors. ``start()``, ``turn()`` and ``propose_fill()`` mark the turn failed before raising anything other than
``EngineUnavailable`` (which gives a failed context), a log that cannot be read (``OSError``, or ``ValueError`` for a
malformed line) included, so a following ``next()`` gives the failure line, computes no stale move and appends
nothing. ``next()`` itself gives the failure line, without raising, when it cannot read the log.

Choices the rulings left open, made to keep the agent bounded and the log replayable: ``start()`` is called at most
once and only before any turn; every ``start()`` or ``turn()`` is answered by exactly one ``next()`` before the next
``turn()``; a position, reason, objection, example, condition or link with a blank ``about`` is refused as
``state_not_open``; an admitted fill whose words repeat an entry already held (which the fold drops) is still logged,
and the held entry is returned; the context of ``start()`` lists every entry the log already holds as new.

Nothing here logs or raises with the person's words, a quote or the person id.
"""

from __future__ import annotations

import logging
import unicodedata
import uuid
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from construction_games.interview.grade import Grade, Standing, grade
from construction_games.interview.log import Event, EventKind, InputLog
from construction_games.interview.policy import (
    CLOSING_LINE,
    FAILED_LINE,
    UNAVAILABLE_LINE,
    next_probe,
    reflection,
)
from construction_games.interview.reader import EngineUnavailable, Reader
from construction_games.interview.schema import PARENT, TOOL_STATE
from construction_games.interview.state import (
    Fill,
    Identity,
    Read,
    ReadFn,
    Refused,
    SessionState,
    admit_agent_fill,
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
class TurnContext:
    """What the agent learns from a turn (or the start). ``fills``: the entries new since the previous context, placed
    or unattached. ``cited``: the categories the harness's ``cited`` callable gives for each new entry (read by a
    construction or by the agent), in order, without duplicates (empty without the callable). ``open``:
    ``state.open()``. ``unread``: this turn's sentences no construction read, for the agent only. ``failed``: the turn
    was logged but could not be read; every list is then empty."""

    fills: list[Fill]
    cited: list[Any]
    open: list[tuple[str, str]]
    unread: list[str]
    failed: bool


@dataclass(frozen=True)
class Move:
    """What the interviewer may say next. ``reflect``: say ``text`` (the reflection of ``state``/``about``'s words)
    exactly. ``ask``: word a question about ``state`` and ``about`` and nothing else. ``close`` and ``failed``: say
    ``text`` exactly."""

    kind: Literal["reflect", "ask", "close", "failed"]
    state: str | None = None
    about: str | None = None
    text: str | None = None


class HarnessError(RuntimeError):
    """The agent called the harness out of turn. The message names the call, never the person's words."""


def _failed_context() -> TurnContext:
    return TurnContext(fills=[], cited=[], open=[], unread=[], failed=True)


def _pending(events: Iterable[Event]) -> Event | None:
    """The ``asked`` or ``reflected`` event a turn logged after ``events`` would answer, as the fold pairs them
    (``state.paired``): the last one no turn answered, a failed turn answering nothing."""
    return paired(events)[1]


def _marked(events: Iterable[Event], seq: int) -> bool:
    """Whether the turn ``seq`` already has a ``failed`` or a ``graded`` event."""
    return any(
        event.kind in ("failed", "graded") and event.turn == seq for event in events
    )


def _next_seq(events: list[Event]) -> int:
    return max((event.seq for event in events), default=0) + 1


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
    """The move the log ``events`` (a session's, in ``seq`` order) ends in, unanswered, rebuilt from its event: the
    close when the last event is ``closed``; else the question or reflection still pending (``state.paired``: the log
    ends in it, or only failed turns followed it); None when there is none."""
    if not events:
        return None
    if events[-1].kind == "closed":
        return Move("close", text=CLOSING_LINE)
    event = _pending(events)
    if event is None:
        return None
    if event.kind == "asked":
        return Move("ask", event.state, event.about)
    return Move("reflect", event.state, event.about, reflection(event.text or ""))


def _key_in(topic_key: str, state: str, about: str) -> Key:
    """As the fold keys it: the meaning by the topic (``topic_key``, squashed), anything else by its squashed
    ``about``."""
    return (state, topic_key) if state == "meaning" else (state, squash(about))


def _asked_in(topic_key: str, event: Event) -> Key | None:
    """The ``asked`` the fold reads the turn after ``event`` with: None for a state outside the schema."""
    if event.state not in PARENT:
        return None
    return _key_in(topic_key, event.state, event.about or "")


def _identity_in(
    topic_key: str, state: str, about: str, turn: int, text: str, to: str | None
) -> Identity:
    """An entry's identity as ``state.identity`` computes it, from its parts."""
    target = to if state == "link" else None
    return (
        *_key_in(topic_key, state, about),
        turn,
        squash(text),
        squash(target or "") or None,
    )


def pending_asked(before: Sequence[Event], topic: str) -> Key | None:
    """The ``asked`` a turn about to be logged after ``before`` (its session's events) is read with, as the fold pairs
    them (``state.paired``): the key of the ``asked`` or ``reflected`` event still pending, the meaning keyed by the
    topic; None when there is none or its state is outside the schema. (For the turns already on a log, one of which
    may be marked failed and so read with no ``asked``, use ``asked_of``.)"""
    pending = _pending(before)
    return _asked_in(squash(topic), pending) if pending is not None else None


def asked_of(events: Iterable[Event], topic: str) -> dict[int, Key | None]:
    """The ``asked`` each turn of the session ``events`` is read with, by the turn's ``seq``, as the fold pairs them
    (``state.paired``): the key of the event the turn answers, the meaning keyed by the topic; None for a turn that
    answers none (a failed turn among them) or one whose state is outside the schema."""
    topic_key = squash(topic)
    return {
        seq: _asked_in(topic_key, event) if event is not None else None
        for seq, event in paired(events)[0].items()
    }


def reply_grade(
    before: Sequence[Event], text: str, read: ReadFn, topic: str
) -> tuple[tuple[str, ...], Grade] | None:
    """How the turn ``text``, logged after ``before`` (its session's events, in ``seq`` order), grades the
    constructions behind the entry a reflection put to the person: the names on that entry's receipt, as the fold of
    ``before`` with ``read`` holds the entry, and the grade (``grade.grade`` of the turn read with ``pending_asked``).
    None when the event just before the turn, with no other ``said`` between, is no ``reflected`` one, when the turn
    holds no reply. The names are none when the entry has no receipt (an agent-read entry, or words no reading gave)
    and when an ``agent_fill`` event also produced it (``Fill.also_agent``): the person answered the agent's reading,
    so no construction is credited with it, not even the form a batch grew from that very fill."""
    pending = _pending(before)
    if pending is None or pending.kind != "reflected":
        return None
    topic_key = squash(topic)
    asked = _asked_in(topic_key, pending)
    verdict = grade(read(text, asked), asked=asked, words=pending.text, to=pending.to)
    if verdict is None or pending.state is None or pending.turn is None:
        return None
    same = _identity_in(
        topic_key,
        pending.state,
        pending.about or "",
        pending.turn,
        pending.text or "",
        pending.to,
    )
    then = fold(before, read, topic)
    placed = [fill for fills in then.fills.values() for fill in fills]
    entry = next(
        (fill for fill in [*placed, *then.unattached] if identity(fill) == same),
        None,
    )
    if entry is None or entry.receipt is None or entry.also_agent:
        return (
            (),
            verdict,
        )  # the agent's reading (or words no reading gave): no construction earned the reply
    return entry.receipt.constructions, verdict


class Harness:
    """One person's session on one topic (see the module docstring). ``session`` names the session in ``log`` (a new
    id when None); ``budget`` is the number of questions asked on the topic, and ``reflections`` the number of
    reflections in the session, before the interviewer stops asking or reflecting. ``cited`` (the grammar's ``cite``)
    gives the categories an entry echoes; each context's ``cited`` comes from it."""

    def __init__(
        self,
        person: str,
        topic: str,
        reader: Reader,
        log: InputLog,
        standing: Standing,
        session: str | None = None,
        budget: int = 4,
        reflections: int = 12,
        cited: Callable[[Fill], Sequence[Any]] | None = None,
    ) -> None:
        self._person: str = person
        self._topic: str = topic
        self._topic_key: str = squash(topic)
        self._reader: Reader = reader
        self._log: InputLog = log
        self._standing: Standing = standing
        self._session: str = (
            session if session is not None else f"s-{uuid.uuid4().hex[:12]}"
        )
        self._budget: int = budget
        self._reflections: int = reflections
        self._cite: Callable[[Fill], Sequence[Any]] | None = cited
        self._cache: dict[tuple[str, Key | None], list[Read]] = {}
        self._state: SessionState = fold([], self._read, topic)
        self._known: set[Identity] = set()
        self._began: bool = False  # start() or turn() has run
        self._pending: bool = False  # a start or turn waits for its move
        self._fillable: bool = False  # a turn was read and next() has not run
        self._failed: bool = False  # the waiting start or turn could not be read
        # the unanswered move the log ended in, given again by the first next() after start()
        self._reissue: Move | None = None
        self._failures: int = 0  # failed turns in a row, in this harness's lifetime
        # the seq of a failed turn whose ``failed`` event could not be written yet
        self._unmarked: int | None = None

    # -- the agent's calls --------------------------------------------------------------------------------------------

    def start(self) -> TurnContext:
        """Begin the session: fold whatever the log already holds for it, append nothing. Once per harness, before
        any turn."""
        if self._began:
            raise HarnessError("start: the session has already begun in this harness")
        self._began, self._pending, self._fillable = True, True, False
        trailing: Event | None = None
        try:
            events = self._events()
            if events and events[-1].kind == "said":
                # the process stopped before this turn was read: read and grade it now, before anything is issued
                trailing = events[-1]
                before = events[:-1]
                _ = self._read(trailing.text or "", pending_asked(before, self._topic))
                self._grade(before, trailing)
                events = self._events()
            self._state = self._fold(events)
        except EngineUnavailable:
            self._fail_turn(trailing)
            return _failed_context()
        except BaseException:
            self._fail_turn(trailing)
            raise
        self._failed, self._failures = False, 0
        self._reissue = _reissued(events)
        fills = self._new_fills()
        return TurnContext(
            fills=fills,
            cited=self._cited(fills),
            open=self._state.open(),
            unread=[],
            failed=False,
        )

    def turn(self, text: str) -> TurnContext:
        """Log the person's turn, then read and fold the session, grade a reply to a reflection and return what the
        agent may use. When the engine fails, the turn stays logged and the context is ``failed``."""
        if self._pending:
            raise HarnessError(
                "turn: the previous turn has no move yet; call next() first"
            )
        self._began, self._pending, self._fillable = True, True, False
        said: Event | None = None
        try:
            before = self._events()
            if self._unmarked is not None:
                # a failed turn whose marker could not be written: it is written before the next turn is logged
                self._mark_failed(before, self._unmarked)
                self._unmarked = None
                before = self._events()
            said = self._event("said", seq=_next_seq(before), text=text)
            self._log.append(said)  # before anything is read
            asked = pending_asked(before, self._topic)
            state = self._fold([*before, said])
            reads = self._read(text, asked)
            self._grade(before, said)
        except EngineUnavailable:
            self._fail_turn(said)
            return _failed_context()
        except BaseException:
            self._fail_turn(said)  # no stale move: next() gives the failure line
            raise
        self._failed, self._fillable, self._state = False, True, state
        self._failures = 0
        fills = self._new_fills()
        return TurnContext(
            fills=fills,
            cited=self._cited(fills),
            open=state.open(),
            unread=[read.sentence for read in reads if read.unread],
            failed=False,
        )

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
        fill = self._resolve(self._identity(state, about, last_said.seq, quote, target))
        self._known.add(identity(fill))
        return fill

    def next(self) -> Move:
        """Decide and log what the interviewer may say next (see the module docstring). Once per turn."""
        if not self._pending:
            raise HarnessError("next: no turn is waiting for a move")
        self._pending = self._fillable = False
        reissue, self._reissue = self._reissue, None
        if self._failed:
            return self._failure_move()
        if reissue is not None:
            return reissue  # the log ended in it, unanswered: the same move, nothing appended
        try:
            events = self._events()
        except (OSError, ValueError) as exc:
            log.warning(
                "harness: the input log could not be read (%s); the move is the failure line",
                type(exc).__name__,
            )
            self._fail()
            return self._failure_move()
        reflected = sum(1 for event in events if event.kind == "reflected")
        entry = self._to_reflect(events) if reflected < self._reflections else None
        if entry is not None:
            self._log.append(
                self._event(
                    "reflected",
                    seq=_next_seq(events),
                    state=entry.state,
                    about=entry.about,
                    text=entry.text,
                    to=entry.to,
                    turn=entry.turn,
                )
            )
            return Move("reflect", entry.state, entry.about, reflection(entry.text))
        counts = Counter(
            key
            for event in events
            if event.kind == "asked" and (key := self._asked_key(event)) is not None
        )
        key = next_probe(self._state, counts, self._budget)
        if key is not None:
            self._log.append(
                self._event("asked", seq=_next_seq(events), state=key[0], about=key[1])
            )
            return Move("ask", key[0], key[1])
        if not any(event.kind == "closed" for event in events):
            self._log.append(self._event("closed", seq=_next_seq(events)))
        return Move("close", text=CLOSING_LINE)

    def state(self) -> SessionState:
        """The latest fold of the session."""
        return self._state

    # -- failure ------------------------------------------------------------------------------------------------------

    def _fail(self) -> None:
        """Mark the waiting turn failed (no fill may follow) and count it among the failed turns in a row."""
        self._failed, self._fillable = True, False
        self._failures += 1

    def _fail_turn(self, said: Event | None) -> None:
        """``_fail``, and mark the turn ``said`` (logged, then not read) with a ``failed`` event, so that it answers
        nothing live or on replay. Nothing is marked when the turn was never logged (``said`` is None) or its grade
        was (the turn was read: the failure came after). When the marker cannot be written it is kept for the next
        ``turn()``, which writes it before logging its own turn. Never raises."""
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
        is not on the log or already has a ``failed`` or ``graded`` event."""
        logged = any(event.kind == "said" and event.seq == seq for event in events)
        if logged and not _marked(events, seq):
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
        grade: str | None = None,
        constructions: tuple[str, ...] | None = None,
        grammar: str | None = None,
    ) -> Event:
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
            grade=grade,
            constructions=constructions,
            grammar=grammar,
        )

    # -- keys and identities ------------------------------------------------------------------------------------------

    def _asked_key(self, event: Event) -> Key | None:
        """The ``asked`` the fold reads the turn after ``event`` with: None for a state outside the schema."""
        return _asked_in(self._topic_key, event)

    def _identity(
        self, state: str, about: str, turn: int, text: str, to: str | None
    ) -> Identity:
        """An entry's identity as ``state.identity`` computes it, from its parts."""
        return _identity_in(self._topic_key, state, about, turn, text, to)

    def _entries(self) -> list[Fill]:
        """Every entry of the latest fold: the placed ones by key, then the unattached ones."""
        placed = [fill for fills in self._state.fills.values() for fill in fills]
        return [*placed, *self._state.unattached]

    def _new_fills(self) -> list[Fill]:
        entries = self._entries()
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
        entries = self._entries()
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

    # -- grading ------------------------------------------------------------------------------------------------------

    def _grade(self, before: list[Event], said: Event) -> None:
        """When the turn ``said`` (just appended after ``before``) answers a reflection, log its grade as a ``graded``
        event (the grade, the names ``reply_grade`` credits, the reader's grammar hash, the turn) and record it against
        those names in the standing ledger (nothing when there are none)."""
        found = reply_grade(before, said.text or "", self._read, self._topic)
        if found is None:
            return
        constructions, verdict = found
        self._log.append(
            self._event(
                "graded",
                seq=said.seq + 1,
                turn=said.seq,
                grade=verdict,
                constructions=constructions,
                grammar=self._reader.grammar,
            )
        )
        if constructions:
            self._standing.record(constructions, verdict, self._person)

    # -- the move -----------------------------------------------------------------------------------------------------

    def _to_reflect(self, events: list[Event]) -> Fill | None:
        """The proposed entry not yet reflected in this session from the most recent turn, earliest arrival within
        that turn; None when there is none."""
        reflected = {
            self._identity(e.state, e.about or "", e.turn, e.text or "", e.to)
            for e in events
            if e.kind == "reflected" and e.state is not None and e.turn is not None
        }
        waiting = [
            fill
            for fill in self._entries()
            if fill.status == "proposed" and identity(fill) not in reflected
        ]
        if not waiting:
            return None
        latest = max(fill.turn for fill in waiting)
        in_turn = {identity(fill): fill for fill in waiting if fill.turn == latest}
        for same in self._arrivals(events, latest):
            if same in in_turn:
                return in_turn[same]
        return next(iter(in_turn.values()))

    def _arrivals(self, events: list[Event], turn: int) -> list[Identity]:
        """The identities the turn ``turn`` brought, in the fold's order of arrival: its readings in read order, then
        the agent fills logged after it, in ``seq`` order. Its reads come from the cache."""
        index = next(
            (i for i, e in enumerate(events) if e.kind == "said" and e.seq == turn),
            None,
        )
        if index is None:
            return []
        said = events[index]
        asked = asked_of(events, self._topic)[turn]
        text = said.text or ""
        out: list[Identity] = []
        for read in self._read(text, asked):
            for effect in read.effects:
                state = TOOL_STATE.get(effect.tool)
                if state is not None and squash(effect.text):
                    out.append(
                        self._identity(
                            state, effect.about, turn, effect.text, effect.to
                        )
                    )
        for event in events[index + 1 :]:
            if event.kind == "said":
                break
            if event.kind == "agent_fill" and event.span is not None and event.state:
                start, end = event.span
                out.append(
                    self._identity(
                        event.state, event.about or "", turn, text[start:end], event.to
                    )
                )
        return out
