"""The harness an interviewing agent talks to: the only way the agent reaches a session's state graph.

The agent understands talk the grammar cannot read yet, but it never writes the state itself. Per person turn:

1. ``turn(text)`` appends the ``said`` event to the input log before anything is read, folds the whole session
   (``state.fold``) and, when the turn answers a reflection, grades it (``grade.grade``) and records the grade in the
   standing ledger against the constructions that read the reflected entry. ``start()`` instead begins a session (new or
   resumed from its log), appending nothing.
2. The agent may call ``propose_fill`` any number of times. A fill is admitted only for a reachable key
   (``state.admit_agent_fill``) and a quote found word for word in the person's last turn; an admitted fill is appended
   as an ``agent_fill`` event and the session folded again. A refused one leaves no trace.
3. The agent calls ``next()`` once. The harness decides what the interviewer may say and logs it: the exact reflection
   of a proposed entry not yet reflected (``reflected``), else a question about the one open key ``policy.next_probe``
   picks (``asked``), else the closing line. After a turn the engine could not read, it is the fixed failure line.

The interviewer's event for a turn is appended after the agent's fills, because the fold reads an agent fill against
the ``said`` event just before it. Reading and caching: the harness folds the whole session every time, and reads each
``(text, asked)`` once per ``Harness`` (a read that raised is not cached), so earlier turns are not read again. The
``asked`` it reads a turn with is the one the fold gives that turn: the key of the last ``asked`` or ``reflected``
event after the previous ``said``, the meaning keyed by the topic.

Grading and standing follow the fold. A turn is graded only when the event just before it, with no other ``said``
between, is a ``reflected`` one, and only the turn being appended is graded: a reply in a turn the engine could not
read is applied by the fold when that turn is read again, but never graded. The grade is recorded only when the
reflected entry, in the fold as it stood when it was reflected, has a receipt (a construction read it); an agent-read
entry records nothing.

Choices the rulings left open, made to keep the agent bounded and the log replayable: ``start()`` is called at most
once and only before any turn; every ``start()`` or ``turn()`` is answered by exactly one ``next()`` before the next
``turn()``; a position, reason, objection, example, condition or link with a blank ``about`` is refused as
``state_not_open``; an admitted fill whose words repeat an entry already held (which the fold drops) is still logged,
and the held entry is returned; the context of ``start()`` lists every entry the log already holds as new.

Nothing here logs or raises with the person's words, a quote or the person id.
"""

from __future__ import annotations

import uuid
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Literal

from construction_games.interview.grade import Standing, grade
from construction_games.interview.log import Event, EventKind, InputLog
from construction_games.interview.policy import (
    CLOSING_LINE,
    FAILED_LINE,
    next_probe,
    reflection,
)
from construction_games.interview.reader import EngineUnavailable, Reader
from construction_games.interview.schema import PARENT, TOOL_STATE
from construction_games.interview.state import (
    Fill,
    Identity,
    Read,
    Refused,
    SessionState,
    admit_agent_fill,
    fold,
    identity,
    squash,
)

Key = tuple[str, str]


@dataclass(frozen=True)
class TurnContext:
    """What the agent learns from a turn (or the start). ``fills``: the entries new since the previous context, placed
    or unattached. ``cited``: empty until the seed supplies cited categories. ``open``: ``state.open()``. ``unread``:
    this turn's sentences no construction read, for the agent only. ``failed``: the turn was logged but could not be
    read; every list is then empty."""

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
    """The last ``asked`` or ``reflected`` event after the last ``said`` (as the fold pairs them with a turn)."""
    pending: Event | None = None
    for event in events:
        if event.kind == "said":
            pending = None
        elif event.kind in ("asked", "reflected"):
            pending = event
    return pending


def _next_seq(events: list[Event]) -> int:
    return max((event.seq for event in events), default=0) + 1


class Harness:
    """One person's session on one topic (see the module docstring). ``session`` names the session in ``log`` (a new
    id when None); ``budget`` is the number of questions asked on the topic before the interviewer closes."""

    def __init__(
        self,
        person: str,
        topic: str,
        reader: Reader,
        log: InputLog,
        standing: Standing,
        session: str | None = None,
        budget: int = 4,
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
        self._cache: dict[tuple[str, Key | None], list[Read]] = {}
        self._state: SessionState = fold([], self._read, topic)
        self._known: set[Identity] = set()
        self._began: bool = False  # start() or turn() has run
        self._pending: bool = False  # a start or turn waits for its move
        self._fillable: bool = False  # a turn was read and next() has not run
        self._failed: bool = False  # the waiting start or turn could not be read

    # -- the agent's calls --------------------------------------------------------------------------------------------

    def start(self) -> TurnContext:
        """Begin the session: fold whatever the log already holds for it, append nothing. Once per harness, before
        any turn."""
        if self._began:
            raise HarnessError("start: the session has already begun in this harness")
        self._began, self._pending, self._fillable = True, True, False
        try:
            self._state = self._fold(self._events())
        except EngineUnavailable:
            self._failed = True
            return _failed_context()
        self._failed = False
        return TurnContext(
            fills=self._new_fills(),
            cited=[],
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
        before = self._events()
        pending = _pending(before)
        said = self._event("said", seq=_next_seq(before), text=text)
        self._log.append(said)  # before anything is read
        self._began, self._pending, self._fillable = True, True, False
        asked = self._asked_key(pending) if pending is not None else None
        try:
            state = self._fold([*before, said])
            reads = self._read(text, asked)
            if pending is not None and pending.kind == "reflected":
                self._grade(before, pending, reads, asked)
        except EngineUnavailable:
            self._failed = True
            return _failed_context()
        self._failed, self._fillable, self._state = False, True, state
        return TurnContext(
            fills=self._new_fills(),
            cited=[],
            open=state.open(),
            unread=[read.sentence for read in reads if read.unread],
            failed=False,
        )

    def propose_fill(
        self, state: str, about: str, quote: str, model: str, to: str | None = None
    ) -> Fill | Refused:
        """Fill ``(state, about)`` with ``quote``, found word for word (first occurrence) in the person's last turn.
        Refused, with nothing logged and the state unchanged, when the quote is not in that turn
        (``span_not_in_turn``) or the key is not reachable or has a blank ``about`` (``state_not_open``). Admitted, it
        is logged as an ``agent_fill`` event of ``model`` and the entry is returned from a fresh fold. Only after a
        turn that was read, before ``next()``."""
        if not self._fillable:
            raise HarnessError(
                "propose_fill: allowed only after a turn that was read and before next()"
            )
        events = self._events()
        last_said = next((e for e in reversed(events) if e.kind == "said"), None)
        text = (last_said.text or "") if last_said is not None else ""
        start = text.find(quote) if quote else -1
        if start < 0:
            return Refused("span_not_in_turn")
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
        if self._failed:
            return Move("failed", text=FAILED_LINE)
        events = self._events()
        entry = self._to_reflect(events)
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
        return Move("close", text=CLOSING_LINE)

    def state(self) -> SessionState:
        """The latest fold of the session."""
        return self._state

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
        )

    # -- keys and identities ------------------------------------------------------------------------------------------

    def _key(self, state: str, about: str) -> Key:
        """As the fold keys it: the meaning by the topic, anything else by its squashed ``about``."""
        return (
            (state, self._topic_key) if state == "meaning" else (state, squash(about))
        )

    def _asked_key(self, event: Event) -> Key | None:
        """The ``asked`` the fold reads the turn after ``event`` with: None for a state outside the schema."""
        if event.state not in PARENT:
            return None
        return self._key(event.state, event.about or "")

    def _identity(
        self, state: str, about: str, turn: int, text: str, to: str | None
    ) -> Identity:
        """An entry's identity as ``state.identity`` computes it, from its parts."""
        target = to if state == "link" else None
        return (
            *self._key(state, about),
            turn,
            squash(text),
            squash(target or "") or None,
        )

    def _entries(self) -> list[Fill]:
        """Every entry of the latest fold: the placed ones by key, then the unattached ones."""
        placed = [fill for fills in self._state.fills.values() for fill in fills]
        return [*placed, *self._state.unattached]

    def _new_fills(self) -> list[Fill]:
        entries = self._entries()
        new = [fill for fill in entries if identity(fill) not in self._known]
        self._known.update(identity(fill) for fill in entries)
        return new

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

    def _grade(
        self, before: list[Event], pending: Event, reads: list[Read], asked: Key | None
    ) -> None:
        """Grade the turn that answers the reflection ``pending`` and record the grade against the constructions
        behind the reflected entry, as it stood in the fold of ``before`` (the events up to the reflection)."""
        verdict = grade(reads, asked=asked, words=pending.text, to=pending.to)
        if verdict is None or pending.state is None or pending.turn is None:
            return
        same = self._identity(
            pending.state,
            pending.about or "",
            pending.turn,
            pending.text or "",
            pending.to,
        )
        then = self._fold(before)
        placed = [fill for fills in then.fills.values() for fill in fills]
        entry = next(
            (fill for fill in [*placed, *then.unattached] if identity(fill) == same),
            None,
        )
        if entry is None or entry.receipt is None:
            return  # an agent-read entry (or words no reading gave) has no receipt
        self._standing.record(entry.receipt.constructions, verdict, self._person)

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
        pending = _pending(events[:index])
        asked = self._asked_key(pending) if pending is not None else None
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
