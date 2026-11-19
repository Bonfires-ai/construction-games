"""A session's state graph, recomputed by folding its input log against a reader.

Two kinds of thing are kept apart. Readings (what ``read`` returns for a turn) depend on the reader. Inputs do not:
what the person said, the agent's fills, and the person's replies. A reply is recorded against the exact words it
answered and is never moved onto other words, whatever this fold's reader reads.

What a reply answers is an input. A turn answers the ``asked``, ``reflected`` or ``recap`` event before it
(``paired``). When that move put something to the person (``put``: a recap's lines, a check's words, the reading a
question carried), the harness decided, once, when the turn was given and under the session's one grammar, what the
turn answered and how, and logged it as the turn's ``answered`` record (``records``), an empty one when it answered
nothing (uptake, a turn that is no reply). The fold applies that record and nothing else, and never reads a turn to
find whether it is a reply: per recorded answer, the line it names is confirmed (a yes), withdrawn (a correction) or
reopened (a rejection); every other line is left as it is. So another grammar never moves a reply, nor makes a turn a
reply or no reply. A turn with no record answered nothing; only a log's last turn can still be undecided
(``undecided``: the process stopped before its record), and a resume decides it. A question that carried nothing puts
nothing, so a turn answering it has no record.

Keys. A key is ``(state, about_key)``; ``about_key`` is the ``about`` squashed (lowercased, whitespace collapsed).
``meaning`` is keyed by the session's topic whatever an effect's ``about`` says. The parent of a position is the
topic's meaning; of a reason, objection, condition or link, the position with the same ``about``; of an example, the
reason with the same ``about``. A key is live when it has a placed entry that is not ``withdrawn``, and reachable
when it has no parent or its parent is live.

Entries. An entry is one thing held under a key, a ``Fill``. Its identity is
``(state, about_key, turn, squash(text), squash(to) or None)``, ``turn`` being the ``seq`` of the ``said`` event its
words came from. Entries are never merged by resemblance: texts that differ after squashing are different entries.

The fold has three phases, each a function:

1. ``_collect`` walks the events once, in ``seq`` order, and gathers candidate entries (construction readings and
   agent fills), the replies (to checks, to carried readings and to the recap, from the records), the asked-empty
   marks and the gaps. Nothing is judged here.
2. ``_resolve`` turns candidates into entries (one per identity), then applies each reply to the entry with
   exactly its identity, adding a ``source="reply"`` entry when this fold's reader gave none: a recorded yes
   confirms, a correction withdraws, a rejection reopens. Last, repeats are dropped: an entry no reply names whose
   key, words and target are held, not withdrawn, from an earlier turn.
3. ``_place`` places, in order of arrival, every entry whose key is reachable, until nothing changes; the rest wait
   in ``unattached``. Placing after everything is collected makes the result independent of when a parent was
   filled relative to a reply.

An agent fill is an input: the fold applies every structurally sound one whatever the state's status. Whether its
key was reachable is checked once, before it is logged, by the harness through ``admit_agent_fill``.

A failed turn. A ``failed`` event names (``turn``) a ``said`` event the live harness could not read when it was given.
That turn answers nothing, live and on replay (``paired``, the one pairing rule the fold, the harness and the replay
share): it is read with no ``asked``, any record of it is ignored (it confirms, corrects and rejects nothing), it
leaves no asked-empty mark, and the question, check or recap that was pending before it is still pending after it,
for the next turn to answer. Whatever else it says is read into ordinary proposed entries.

The reply word (``reply_of``) is the harness's, when it decides a record: that of a turn's first sentence read as a
reply, after only leading sentences the kernel applied no root to ("Okay. Yes." is a yes; in "Because of the handoffs.
No one …" a root read the first sentence, whatever was asked, so the "No" replies nothing).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from typing import Literal

from construction_games.interview.log import Event, Line
from construction_games.interview.schema import PARENT, STATES, TOOL_STATE, Status

Key = tuple[str, str]
Identity = tuple[str, str, int, str, str | None]
Source = Literal["construction", "agent", "reply"]
_OPEN: frozenset[Status] = frozenset({"open", "asked_empty", "reopened"})
#: a recorded recap answer's grades (``grade.Grade``, which imports this module): those that confirm, and the others
_YESES = ("elaborated_yes", "bare_yes")
_NOES = ("correction", "rejection")
_SETTLED: dict[Status, int] = {"reopened": 0, "proposed": 1, "confirmed": 2}


@dataclass(frozen=True)
class Receipt:
    """What a construction reading rests on: the constructions necessary to it, the grammar's hash, the sentence's
    span in the turn, the asked state when it supplied the target, and whether one of its constructions is on trial in
    that grammar (``growth.versions``: its fills are provisional)."""

    constructions: tuple[str, ...]
    grammar: str
    span: tuple[int, int]
    asked: str | None
    trial: bool = False


@dataclass(frozen=True)
class Effect:
    """One state-change tool call read from a sentence; ``to`` is a link's target."""

    tool: str
    about: str
    text: str
    to: str | None
    receipt: Receipt


@dataclass(frozen=True)
class Read:
    """One sentence of a turn as the reader saw it: its effects, a yes/no reply, or nothing (``unread``). ``rooted``:
    the kernel applied a root (any root) to the sentence, whatever came of it, so an unread read may still be rooted
    (an answer form the asked state gates off, a plan that did not end answered, a refused step); a sentence never
    planned (a question, kernel marks), one whose planning raised, and one no construction read are not."""

    sentence: str
    effects: tuple[Effect, ...]
    reply: Literal["yes", "no"] | None
    unread: bool
    rooted: bool = False


ReadFn = Callable[[str, tuple[str, str] | None], list[Read]]


@dataclass(frozen=True)
class Fill:
    """One entry under a key. ``about`` is as its producer gave it (the session's topic for a meaning), so squashing
    it gives the key's ``about_key``. ``turn`` is the ``seq`` of the ``said`` event the words came from. ``source``
    is ``"construction"`` (with a receipt), ``"agent"`` (with its ``model``) or ``"reply"`` (words the person
    replied to that this fold's reader did not give). ``to`` is a link's target and ``None`` for any other state.
    ``also_agent`` marks a construction reading the agent also made, word for word, from the same turn. ``replied``
    is the ``seq`` of the turn whose reply set the status. ``same_as`` names an earlier equal reason under another
    position, as ``"reason|<about_key>"``. ``provisional`` is derived, not stored (see the property)."""

    state: str
    about: str
    text: str
    turn: int
    status: Status
    source: Source
    receipt: Receipt | None
    to: str | None = None
    model: str | None = None
    also_agent: bool = False
    replied: int | None = None
    same_as: str | None = None

    @property
    def provisional(self) -> bool:
        """A construction reading whose receipt is on trial, unless the agent read the same words from the same turn
        (that reading stands on its own). An agent or reply entry never is. The fold places, reflects and replies to a
        provisional entry like any other; it is not part of ``identity``."""
        return (
            self.source == "construction"
            and self.receipt is not None
            and self.receipt.trial
            and not self.also_agent
        )


@dataclass(frozen=True)
class Refused:
    reason: Literal[
        "state_not_open",
        "span_not_in_turn",
        "no_turn",
        "turn_limit",
        "is_reply",
        "quote_dropped",
        "not_the_text",
    ]


def squash(text: str) -> str:
    """Lowercased, whitespace collapsed, stripped: how ``about`` keys, texts and link targets are compared."""
    return " ".join(text.lower().split())


def identity(fill: Fill) -> Identity:
    """``(state, about_key, turn, squash(text), squash(to) or None)``: what makes two entries the same entry."""
    return (
        fill.state,
        squash(fill.about),
        fill.turn,
        squash(fill.text),
        squash(fill.to or "") or None,
    )


def _key(topic: str, state: str, about: str) -> Key:
    return (state, topic) if state == "meaning" else (state, squash(about))


def _fill_key(fill: Fill) -> Key:
    return (fill.state, squash(fill.about))


def _parent(topic: str, key: Key) -> Key | None:
    parent = PARENT[key[0]]
    return None if parent is None else _key(topic, parent, key[1])


@dataclass
class SessionState:
    """The state graph of one session. ``fills`` holds the placed entries of each key in order of arrival;
    ``unattached`` the entries whose parent key has no live entry; ``gaps`` ``(seq, asked state or None)`` for each
    turn with an unread sentence; ``focus`` the key of the last-arrived placed reading or agent fill;
    ``asked_empty`` the keys whose open question got a turn with no effect for that key."""

    topic: str = ""
    fills: dict[Key, list[Fill]] = field(default_factory=dict)
    unattached: list[Fill] = field(default_factory=list)
    gaps: list[tuple[int, str | None]] = field(default_factory=list)
    focus: Key | None = None
    asked_empty: set[Key] = field(default_factory=set)

    def entries(self, state: str, about: str) -> list[Fill]:
        """The key's placed entries that are not withdrawn, in order of arrival."""
        placed = self.fills.get(_key(self.topic, state, about), [])
        return [fill for fill in placed if fill.status != "withdrawn"]

    def current(self, state: str, about: str) -> Fill | None:
        """The last of ``entries``, unless a confirmed entry came from the same turn as it: then the last confirmed
        entry of that turn; ``None`` with no entries. So another reading of a confirmed turn (a later grammar's, or a
        second reading of that turn) never displaces the confirmed version, while an entry from a later turn still
        becomes current, and a reply still moves the entry it answers (a correction withdraws it, a bare no reopens
        it)."""
        found = self.entries(state, about)
        if not found:
            return None
        last = found[-1]
        confirmed = [
            fill
            for fill in found
            if fill.turn == last.turn and fill.status == "confirmed"
        ]
        return confirmed[-1] if confirmed else last

    def status(self, state: str, about: str) -> Status:
        """With entries, the least settled of their statuses (``reopened``, ``proposed``, ``confirmed``). Without:
        ``asked_empty`` or ``open`` when the key is reachable, else ``not_asked``."""
        found = self.entries(state, about)
        if found:
            return min((fill.status for fill in found), key=lambda s: _SETTLED[s])
        if not _reachable(self, state, about):
            return "not_asked"
        key = _key(self.topic, state, about)
        return "asked_empty" if key in self.asked_empty else "open"

    def open(self) -> list[Key]:
        """The reachable keys whose status is ``open``, ``asked_empty`` or ``reopened``: the meaning first, then in
        ``STATES`` order, then by ``about_key``. A key with no entry is offered when it is the topic's meaning, the
        child of a live key with the same ``about``, or carries an asked-empty mark."""
        if not self.topic:
            return []
        candidates: set[Key] = {("meaning", self.topic), *self.fills, *self.asked_empty}
        for state, about in self.fills:
            if self.entries(state, about):
                candidates.update(
                    (child, about)
                    for child, parent in PARENT.items()
                    if parent == state
                )
        found = [key for key in candidates if self.status(*key) in _OPEN]
        return sorted(found, key=lambda key: (STATES.index(key[0]), key[1]))


def _reachable(session: SessionState, state: str, about: str) -> bool:
    """A key of a known state is reachable when it has no parent or its parent is live."""
    if state not in PARENT:
        return False
    parent = _parent(session.topic, _key(session.topic, state, about))
    return parent is None or bool(session.entries(*parent))


def admit_agent_fill(
    state: SessionState,
    last_said: Event | None,
    fill_state: str,
    about: str,
    span: tuple[int, int],
) -> Refused | None:
    """Whether the agent may fill ``(fill_state, about)`` with ``span`` of the last turn: ``None`` if so, else why
    not. A reachable key that already has entries admits another: people give several reasons."""
    if last_said is None:
        return Refused("no_turn")
    if not _sound_span(last_said, span):
        return Refused("span_not_in_turn")
    if not _reachable(state, fill_state, about):
        return Refused("state_not_open")
    return None


def _sound_span(said: Event, span: tuple[int, int]) -> bool:
    """A span inside the turn's text whose words do not squash to nothing."""
    start, end = span
    text = said.text or ""
    return 0 <= start < end <= len(text) and bool(squash(text[start:end]))


def failed_turns(events: Iterable[Event]) -> frozenset[int]:
    """The ``seq`` of each ``said`` event a ``failed`` event of ``events`` (one session's) names. ``ValueError`` for a
    ``failed`` event that names no turn."""
    found: set[int] = set()
    for event in events:
        if event.kind != "failed":
            continue
        if event.turn is None:
            raise ValueError(f"failed event {event.seq} carries no turn")
        found.add(event.turn)
    return frozenset(found)


def paired(events: Iterable[Event]) -> tuple[dict[int, Event | None], Event | None]:
    """How the turns of one session pair with what the interviewer said: for each ``said`` event, by ``seq``, the
    ``asked``, ``reflected`` or ``recap`` event it answers (the last one after the previous turn that answered; None
    when there is none), and the one still pending after every event (None when the last was answered or there was
    none). A failed turn (``failed_turns``) answers nothing and clears nothing: what was pending before it stays
    pending."""
    ordered = sorted(events, key=lambda event: event.seq)
    failed = failed_turns(ordered)
    answers: dict[int, Event | None] = {}
    pending: Event | None = None
    for event in ordered:
        if event.kind in ("asked", "reflected", "recap"):
            pending = event
        elif event.kind == "said":
            if event.seq in failed:
                answers[event.seq] = None
            else:
                answers[event.seq], pending = pending, None
    return answers, pending


def carried(event: Event, topic: str) -> tuple[Key, str, int] | None:
    """The reading an ``asked`` event carried into its question (``log``): the key of the entry the asked key hangs
    under (the topic's meaning for a position, the position for a reason, objection, condition or link, the reason for
    an example; the meaning keyed by ``topic``), its words as logged and the ``seq`` of the turn they came from. None
    for any other event, a question about the meaning (it hangs under nothing) or about a state outside the schema,
    and a question that carried nothing (no words, or no turn)."""
    if event.kind != "asked" or event.state not in PARENT or event.turn is None:
        return None
    words = event.text or ""
    if not squash(words):
        return None
    name = squash(topic)
    parent = _parent(name, _key(name, event.state, event.about or ""))
    if parent is None:
        return None
    return parent, words, event.turn


def put(event: Event | None, topic: str) -> tuple[Line, ...]:
    """What the move ``event`` put to the person for a reply to answer, one line ``(state, about, turn, text, to)``
    (``log.Line``) per thing: a recap's lines; a check's one line, the words it said back (and a link's target); a
    question's one line, the reading it carried (``carried``: the entry of the key it hangs under). () for anything
    else: no move, a question that carried nothing, a check of no words or of a state outside the schema. A turn that
    answers a move with a line (``paired``) has an ``answered`` record (``answerable``)."""
    if event is None:
        return ()
    if event.kind == "recap":
        return event.lines or ()
    if event.kind == "reflected":
        if event.state not in PARENT or event.turn is None:
            return ()
        if not squash(event.text or ""):
            return ()
        to = _target(event.state, event.to)
        return ((event.state, event.about or "", event.turn, event.text or "", to),)
    held = carried(event, topic)
    if held is None:
        return ()
    (state, _), words, turn = held
    return ((state, event.about or "", turn, words, None),)


def answerable(event: Event | None, topic: str) -> bool:
    """Whether a turn that answers the move ``event`` (``paired``) is one whose ``answered`` record says what it
    answered: the move put something to the person (``put``): a recap, a check, a question that carried a reading."""
    return bool(put(event, topic))


def records(events: Iterable[Event]) -> dict[int, Event]:
    """The ``answered`` record of each turn of the session ``events``, by the turn's ``seq``: the first one in ``seq``
    order (a later one for the same turn is ignored). ``ValueError`` for a record that names no turn."""
    found: dict[int, Event] = {}
    for event in sorted(events, key=lambda event: event.seq):
        if event.kind != "answered":
            continue
        if event.turn is None:
            raise ValueError(f"answered event {event.seq} carries no turn")
        _ = found.setdefault(event.turn, event)
    return found


def trailing(
    events: Sequence[Event],
) -> tuple[list[Event], Event, list[Event]] | None:
    """When the log ``events`` (a session's, in ``seq`` order) ends in a ``said`` event followed by nothing but that
    turn's ``answered`` record and ``graded`` events: the events before it, the turn and the events after it; else
    None. Only such a turn can still lack its record or grades: anything logged after a turn follows its record."""
    at = next(
        (i for i in range(len(events) - 1, -1, -1) if events[i].kind == "said"), None
    )
    if at is None:
        return None
    said, after = events[at], list(events[at + 1 :])
    if not all(
        event.kind in ("answered", "graded") and event.turn == said.seq
        for event in after
    ):
        return None
    return list(events[:at]), said, after


def undecided(events: Iterable[Event], topic: str) -> Event | None:
    """The turn of the session ``events`` whose reply is not decided yet: its last turn (``trailing``), when it answers
    a move that put something to the person (``answerable``) and has no ``answered`` record, the process having
    stopped before it was logged. A resume (under the session's grammar) decides it. None when there is none: any
    other turn with no record answered nothing."""
    ordered = sorted(events, key=lambda event: event.seq)
    found = trailing(ordered)
    if found is None:
        return None
    before, said, after = found
    if any(event.kind == "answered" for event in after):
        return None
    return said if answerable(paired(before)[1], topic) else None


def fold(
    events: Iterable[Event], read: ReadFn, topic: str | None = None
) -> SessionState:
    """Fold the events of ONE session, in ``seq`` order, into its state graph. Pure given a pure ``read``: the same
    events and reader give an equal state, in whatever order the events are passed. ``topic`` names the session's
    topic when there are no events; with events it must equal theirs. A ``closed`` or ``graded`` event changes
    nothing (its ``seq`` still counts among the session's); a ``failed`` event makes the turn it names answer nothing
    (``paired``). Raises ``ValueError`` for more than one
    session, two events with one ``seq``, an unknown event kind, a ``reflected`` event missing ``state``, ``about``,
    ``text`` or ``turn``, a ``recap`` event missing ``lines``, a ``failed`` event missing ``turn``, and an effect of a
    tool outside the catalogue."""
    ordered = sorted(events, key=lambda event: event.seq)
    if len({event.session for event in ordered}) > 1:
        raise ValueError("fold takes the events of one session")
    if len({event.seq for event in ordered}) < len(ordered):
        raise ValueError("two events of the session have the same seq")
    name = squash(topic) if topic is not None else ""
    if ordered:
        found = squash(ordered[0].topic)
        if topic is not None and name != found:
            raise ValueError(
                f"topic {topic!r} is not the events' topic {ordered[0].topic!r}"
            )
        name = found
    collected = _collect(ordered, read, name)
    entries = _resolve(collected.candidates, collected.replies)
    fills, unattached, focus = _place(name, entries)
    return SessionState(
        topic=name,
        fills=fills,
        unattached=unattached,
        gaps=collected.gaps,
        focus=focus,
        asked_empty=collected.asked_empty,
    )


# --- phase 1: collect ---


@dataclass(frozen=True)
class _Arrived:
    """An entry and when it arrived: the ``seq`` of the event that produced it, then its order within that event (a
    reading's place in read order; ``-1`` for an entry a reply added, which comes before its turn's readings)."""

    at: tuple[int, int]
    fill: Fill


@dataclass(frozen=True)
class _Reply:
    """A person's answer, at ``seq``, to ``words`` (and ``to``) from ``turn`` under ``key``, as a check, a carried
    question or the recap put them, taken from the turn's ``answered`` record: ``answer`` is "yes" for a recorded yes,
    "no" for a recorded correction or rejection; ``corrected`` for a recorded correction (the harness found, when the
    reply was given, a reading of other words, or another target, under that key)."""

    key: Key
    about: str
    words: str
    to: str | None
    turn: int
    answer: Literal["yes", "no"]
    seq: int
    corrected: bool


@dataclass
class _Collected:
    candidates: list[_Arrived] = field(default_factory=list)
    replies: list[_Reply] = field(default_factory=list)
    gaps: list[tuple[int, str | None]] = field(default_factory=list)
    asked_empty: set[Key] = field(default_factory=set)


def _collect(ordered: list[Event], read: ReadFn, topic: str) -> _Collected:
    """Walk the events once. Each turn is read against the ``asked``, ``reflected`` or ``recap`` event it answers
    (``paired``: none for a failed turn); what it answered is applied from its ``answered`` record (``records``) and
    from nothing else. A ``closed``, ``graded``, ``failed`` or ``answered`` event adds nothing of its own."""
    out = _Collected()
    answers, _ = paired(ordered)
    recorded = records(ordered)
    last_said: Event | None = None
    for event in ordered:
        if event.kind in ("closed", "graded", "failed", "asked", "answered"):
            continue
        if event.kind == "reflected":
            _check_reflected(event)
        elif event.kind == "recap":
            if event.lines is None:
                raise ValueError(f"recap event {event.seq} carries no lines")
        elif event.kind == "said":
            pending = answers[event.seq]
            record = recorded.get(event.seq)
            _collect_said(out, topic, event, pending, read, record)
            last_said = event
        elif event.kind == "agent_fill":
            _collect_agent_fill(out, topic, event, last_said)
        else:
            raise ValueError(f"unknown event kind {event.kind!r}")
    return out


def _check_reflected(event: Event) -> None:
    missing = [
        name
        for name, value in (
            ("state", event.state),
            ("about", event.about),
            ("text", event.text),
            ("turn", event.turn),
        )
        if value is None
    ]
    if missing:
        raise ValueError(f"reflected event {event.seq} carries no {missing[0]}")


def _display(topic: str, state: str, about: str) -> str:
    """A fill's ``about`` as given; a meaning is about the topic whatever was given."""
    return topic if state == "meaning" else about


def _target(state: str, to: str | None) -> str | None:
    return to if state == "link" else None


def _collect_said(
    out: _Collected,
    topic: str,
    event: Event,
    pending: Event | None,
    read: ReadFn,
    record: Event | None,
) -> None:
    """The turn ``event``: its readings (candidates), its gap, the asked-empty mark of the question it answers, and
    what it answered of what ``pending`` put to the person, as its ``answered`` ``record`` says (``_answered``)."""
    asked: Key | None = None
    if pending is not None and pending.state in PARENT:
        asked = _key(topic, pending.state, pending.about or "")
    reads = read(event.text or "", asked)
    if any(sentence.unread for sentence in reads):
        out.gaps.append((event.seq, asked[0] if asked else None))

    readings: list[Fill] = []
    effects = [effect for sentence in reads for effect in sentence.effects]
    for order, effect in enumerate(effects):
        if effect.tool not in TOOL_STATE:
            raise ValueError(
                f"an effect of a tool outside the catalogue: {effect.tool!r}"
            )
        state = TOOL_STATE[effect.tool]
        if not squash(effect.text):
            continue  # no words: it cannot be an entry
        fill = Fill(
            state=state,
            about=_display(topic, state, effect.about),
            text=effect.text,
            turn=event.seq,
            status="proposed",
            source="construction",
            receipt=effect.receipt,
            to=_target(state, effect.to),
        )
        readings.append(fill)
        out.candidates.append(_Arrived((event.seq, order), fill))

    if pending is None:
        return
    if pending.kind == "asked" and asked is not None:
        if all(_fill_key(fill) != asked for fill in readings):
            out.asked_empty.add(asked)
    _answered(out, topic, event, put(pending, topic), record)


def _answered(
    out: _Collected,
    topic: str,
    event: Event,
    listed: Sequence[Line],
    record: Event | None,
) -> None:
    """The replies of the turn ``event`` to what its move put to the person (``listed``: ``put``), as its ``answered``
    ``record`` says, and nothing else: per answer, the line at its index gets the recorded grade (a yes confirms, a
    correction withdraws, a rejection reopens). With no record, nothing: the turn answered nothing. Nothing here reads
    the turn, so another grammar never moves a reply, nor makes a turn a reply or no reply. A line of a state outside
    the schema, or of no words, is skipped. ``ValueError`` for an answer that names no line or carries no grade."""
    if record is None:
        return
    for index, grade, _ in record.answers or ():
        if not 0 <= index < len(listed):
            raise ValueError(f"answered event {record.seq} names no line {index}")
        if grade not in (*_YESES, *_NOES):
            raise ValueError(f"answered event {record.seq} carries no known grade")
        state, about, turn, words, to = listed[index]
        if state not in PARENT or not squash(words):
            continue
        out.replies.append(
            _Reply(
                key=_key(topic, state, about),
                about=_display(topic, state, about),
                words=words,
                to=_target(state, to),
                turn=turn,
                answer="yes" if grade in _YESES else "no",
                seq=event.seq,
                corrected=grade == "correction",
            )
        )


def reply_of(reads: Sequence[Read]) -> Literal["yes", "no"] | None:
    """The reply word a turn read as ``reads`` gives: that of the first read that is a reply, skipping only leading
    reads the kernel applied no root to (unread and not ``rooted``: "Okay.", "Hmm.", a question, a sentence whose
    planning raised). Any other read ends the search: a reading, and a sentence a root read that gave no effect (an
    answer form gated off by the asked state, a plan that did not end answered). So a reply token the reader peels off
    a sentence after it ("Because of the handoffs. No one …", whatever was asked) replies nothing. None when no read
    qualifies."""
    for read in reads:
        if read.reply is not None:
            return read.reply
        if not read.unread or read.rooted:
            return None
    return None


def _collect_agent_fill(
    out: _Collected, topic: str, event: Event, last_said: Event | None
) -> None:
    """A structurally sound agent fill is a candidate, never judged against a status; an unsound one (no preceding
    turn, a span not inside it or with no words, an unknown state) is skipped."""
    if last_said is None or event.span is None or event.state not in PARENT:
        return
    if not _sound_span(last_said, event.span):
        return
    start, end = event.span
    fill = Fill(
        state=event.state,
        about=_display(topic, event.state, event.about or ""),
        text=(last_said.text or "")[start:end],
        turn=last_said.seq,
        status="proposed",
        source="agent",
        receipt=None,
        to=_target(event.state, event.to),
        model=event.model,
    )
    out.candidates.append(_Arrived((event.seq, 0), fill))


# --- phase 2: entries and replies ---


def _resolve(candidates: list[_Arrived], replies: list[_Reply]) -> list[_Arrived]:
    """The entries, by identity, in order of arrival. Candidates first: one entry per identity. Then each reply, in
    ``seq`` order, sets the status of the entry with exactly its identity, or adds that entry when there is none.
    Last, repeats are dropped; an entry a reply names is never one. Nothing else changes because of a reply."""
    entries: dict[Identity, _Arrived] = {}
    for candidate in candidates:
        same = identity(candidate.fill)
        held = entries.get(same)
        if held is None:
            entries[same] = candidate
        else:
            entries[same] = replace(held, fill=_merged(held.fill, candidate.fill))

    named: set[Identity] = set()
    for reply in sorted(replies, key=lambda reply: reply.seq):
        status = _reply_status(reply)
        same = (
            *reply.key,
            reply.turn,
            squash(reply.words),
            squash(reply.to or "") or None,
        )
        named.add(same)
        held = entries.get(same)
        if held is not None:
            fill = replace(held.fill, status=status, replied=reply.seq)
            entries[same] = replace(held, fill=fill)
            continue
        fill = Fill(
            state=reply.key[0],
            about=reply.about,
            text=reply.words,
            turn=reply.turn,
            status=status,
            source="reply",
            receipt=None,
            to=reply.to,
            replied=reply.seq,
        )
        entries[same] = _Arrived((reply.seq, -1), fill)
    kept = [
        entry
        for same, entry in entries.items()
        if same in named or not _repeats(entries, same)
    ]
    return sorted(kept, key=lambda entry: entry.at)


def _merged(held: Fill, other: Fill) -> Fill:
    """Two candidates with one identity are one entry: the first, or, when a construction and the agent both read
    the words, the construction's, marked ``also_agent`` and carrying the agent's model."""
    if held.source == other.source:
        return held
    reading, agent = (held, other) if held.source == "construction" else (other, held)
    return replace(reading, also_agent=True, model=reading.model or agent.model)


def _repeats(entries: dict[Identity, _Arrived], candidate: Identity) -> bool:
    """Whether an entry from an earlier turn, not withdrawn, has the candidate's key, words and target. (Whether
    that earlier entry is itself a repeat does not matter: then a still earlier one holds the words.)"""
    state, about, turn, words, to = candidate
    return any(
        (state, about, words, to) == (s, a, w, t)
        and earlier < turn
        and entry.fill.status != "withdrawn"
        for (s, a, earlier, w, t), entry in entries.items()
    )


def _reply_status(reply: _Reply) -> Status:
    if reply.answer == "yes":
        return "confirmed"
    return "withdrawn" if reply.corrected else "reopened"


# --- phase 3: placement ---


def _place(
    topic: str, entries: list[_Arrived]
) -> tuple[dict[Key, list[Fill]], list[Fill], Key | None]:
    """Place every entry whose key is reachable, repeating until nothing changes, and return the placed entries per
    key and the waiting ones, both in order of arrival, with the focus. A placed reason equal to an earlier-arrived
    placed reason under another position gets its ``same_as``."""
    live: set[Key] = set()
    placed: set[Identity] = set()
    grew = True
    while grew:
        grew = False
        for entry in entries:
            same, key = identity(entry.fill), _fill_key(entry.fill)
            parent = _parent(topic, key)
            if same in placed or (parent is not None and parent not in live):
                continue
            placed.add(same)
            grew = True
            if entry.fill.status != "withdrawn":
                live.add(key)

    fills: dict[Key, list[Fill]] = {}
    unattached: list[Fill] = []
    focus: Key | None = None
    reasons: dict[str, list[str]] = {}
    for entry in entries:
        fill = entry.fill
        if identity(fill) not in placed:
            unattached.append(fill)
            continue
        key = _fill_key(fill)
        if fill.state == "reason":
            abouts = reasons.setdefault(squash(fill.text), [])
            earlier = next((about for about in abouts if about != key[1]), None)
            if earlier is not None:
                fill = replace(fill, same_as=f"reason|{earlier}")
            abouts.append(key[1])
        fills.setdefault(key, []).append(fill)
        if fill.source != "reply":
            focus = key
    return fills, unattached, focus
