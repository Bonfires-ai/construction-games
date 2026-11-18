"""A session's state graph, recomputed by folding its input log against a reader.

Keys are ``(state, about)``. ``meaning`` is keyed by the session's topic whatever an effect's ``about`` says; a
``position`` is keyed by its own ``about`` and its parent is the topic's meaning; ``reason``, ``objection``,
``condition`` and ``link`` are children of the position with the same ``about``, and ``example`` is the child of the
reason with the same ``about``. ``about`` and fill texts are compared lowercased with whitespace collapsed.

Slots and versions. A key can hold several distinct fills (two reasons for one position): each is a ``slot``. A slot's
``version`` rises only by a correction, a fill for the key read in the turn that answers a ``reflected`` event for that
key with "no"; it goes in the reflected fill's slot. Any other fill opens a new slot, unless its text equals the
current text of an existing slot (the person repeated themselves: nothing is added), or it comes from the same
``turn`` as a fill already there and the texts are equal or one contains the other (one turn read two ways, by a
construction and by the agent): then it joins that fill's slot with the same version. A slot is represented by one
fill of its highest version: one that carries the person's reply (``confirmed`` or ``reopened``; between two, the
later reply), then a construction reading, then an agent reading; the others stay in ``fills`` as history.
``currents`` gives one per slot, ``current`` the highest slot's. A key's ``status`` is the least settled of its slots'
representatives: ``reopened``, then ``proposed``, then ``confirmed``.

Opening. At the start only the topic's meaning is open. A state opens when its parent has a current fill. A fill whose
parent has none (read or agent) waits in ``unattached`` and is placed by the rules above as soon as the parent is
filled. A key with no fill whose parent is unfilled is ``not_asked``, whatever was asked.

Replies. A reply to a reflection, "yes" or "no", is an input recorded against the exact words (and, for a link, the
target) that were reflected: it is never lost and never moved onto other words, whatever this fold's reader reads.
After a ``reflected`` event the next turn is read against that key, and the fill the event names is found when that
reply is read, before the turn's effects are applied. A fill matches when its text equals the reflected words and, if
the event has a ``to``, its ``to`` equals that too. When the event names a ``turn``, the named fill is a matching fill
of the key from that turn, else the fill of that turn in the lowest-numbered slot (that turn's best fill of its
highest version there); a reading of that turn still waiting in ``unattached`` is named the same way. Only an event
without a ``turn`` (an older log) falls back to the slot whose representative matches, else the highest slot's
representative. A matching named fill takes the reply: ``confirmed`` for yes, ``reopened`` for no. Otherwise (it
does not match, or this fold has no fill of that key from that turn) the fold adds a reply fill (``source="reply"``,
no receipt) with the reflected words and ``to`` and that status, in the slot of that turn's fill of that key when
there is one, placed or waiting and whatever the texts, else as a slot of its own placed or waiting by the parent
rule; the differing reading stays ``proposed``. A "no" with an effect for the reflected key, when the named fill is
placed, is a correction instead (a new version in that slot) and takes no other mark; when the named fill is waiting,
the "no" marks it and the effect is placed by the usual rules.

After an open question (``asked``), a turn that fills nothing for that key leaves it ``asked_empty`` if its parent is
filled. The fold sets ``not_asked``, ``open``, ``asked_empty``, ``proposed``, ``confirmed`` and ``reopened``;
``declined`` and ``withdrawn`` are never set here.

An agent fill is an input, not a reading: replay never recomputes it and never re-judges it. Whether its state is
open is checked once, before it is logged, by the harness through ``admit_agent_fill``. The fold applies every agent
fill that is structurally sound (a preceding turn in the session, a non-empty span inside that turn's text, a known
state) whatever the state's status; one that is not can only come from a corrupt log and is skipped.

``focus`` is the key the person last filled directly; a waiting child attached by that fill does not move it.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from typing import Literal

from construction_games.interview.log import Event
from construction_games.interview.schema import PARENT, STATES, TOOL_STATE, Status

Key = tuple[str, str]
Source = Literal["construction", "agent", "reply"]
OPEN_STATUSES: frozenset[Status] = frozenset({"open", "asked_empty", "reopened"})
REPLY_STATUSES: frozenset[Status] = frozenset({"confirmed", "reopened"})
_SETTLED: dict[Status, int] = {"reopened": 0, "proposed": 1, "confirmed": 2}


@dataclass(frozen=True)
class Receipt:
    """What a construction reading rests on: the constructions necessary to it, the grammar's hash, the sentence's
    span in the turn, and the asked state when it supplied the target."""

    constructions: tuple[str, ...]
    grammar: str
    span: tuple[int, int]
    asked: str | None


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
    """One sentence of a turn as the reader saw it: its effects, a yes/no reply, or nothing (``unread``)."""

    sentence: str
    effects: tuple[Effect, ...]
    reply: Literal["yes", "no"] | None
    unread: bool


ReadFn = Callable[[str, tuple[str, str] | None], list[Read]]


@dataclass(frozen=True)
class Fill:
    """One fill of a key. ``source`` is ``"construction"`` (with a receipt), ``"agent"`` (``model`` set) or
    ``"reply"`` (the words a person replied to when this fold read their turn differently). ``turn`` is the ``seq``
    of the ``said`` event its words came from; ``slot`` numbers the key's distinct fills from 1 and ``version`` the
    slot's corrections from 1. A fill waiting in ``unattached`` has ``slot`` and ``version`` 0 until it is placed.
    ``same_as`` names an earlier reason with the same text under another position, as ``"reason|<about>"``; ``to`` is
    a link's target; ``replied`` is the ``seq`` of the turn whose reply gave the fill its ``confirmed`` or
    ``reopened`` status."""

    state: str
    about: str
    text: str
    version: int
    status: Status
    receipt: Receipt | None
    same_as: str | None
    source: Source
    model: str | None
    turn: int
    slot: int
    to: str | None = None
    replied: int | None = None


@dataclass(frozen=True)
class Refused:
    reason: Literal["state_not_open", "span_not_in_turn", "no_turn"]


def squash(text: str) -> str:
    """Lowercased, whitespace collapsed: how ``about`` keys and fill texts are compared."""
    return " ".join(text.lower().split())


def _key(topic: str, state: str, about: str) -> Key:
    return (state, topic) if state == "meaning" else (state, squash(about))


def _parent(topic: str, key: Key) -> Key | None:
    parent = PARENT[key[0]]
    return None if parent is None else _key(topic, parent, key[1])


def _rank(fill: Fill) -> tuple[int, int]:
    """A fill carrying the person's reply first (the later reply first), then a construction reading, then an
    agent's."""
    if fill.status in REPLY_STATUSES:
        return (0, -(fill.replied or 0))
    return (1, 0) if fill.source == "construction" else (2, 0)


def _representatives(versions: list[Fill]) -> list[int]:
    """For each slot in slot order, the index in ``versions`` of the fill that represents it."""
    slots: dict[int, list[int]] = {}
    for index, fill in enumerate(versions):
        slots.setdefault(fill.slot, []).append(index)
    chosen: list[int] = []
    for slot in sorted(slots):
        indices = slots[slot]
        top = max(versions[index].version for index in indices)
        latest = [index for index in indices if versions[index].version == top]
        chosen.append(min(latest, key=lambda index: (_rank(versions[index]), index)))
    return chosen


@dataclass
class SessionState:
    """The state graph of one session. ``fills`` holds every fill of a key in order of arrival; ``unattached`` the
    fills waiting for a parent; ``gaps`` ``(seq, asked state or None)`` for each turn with an unread sentence;
    ``asked_empty`` the keys with no fill whose open question got a turn that filled nothing."""

    topic: str = ""
    person: str = ""
    fills: dict[Key, list[Fill]] = field(default_factory=dict)
    unattached: list[Fill] = field(default_factory=list)
    gaps: list[tuple[int, str | None]] = field(default_factory=list)
    focus: Key | None = None
    asked_empty: set[Key] = field(default_factory=set)

    def currents(self, state: str, about: str) -> list[Fill]:
        """One fill per slot, in slot order."""
        versions = self.fills.get(_key(self.topic, state, about), [])
        return [versions[index] for index in _representatives(versions)]

    def current(self, state: str, about: str) -> Fill | None:
        """The highest slot's fill, or ``None`` when the key has none."""
        found = self.currents(state, about)
        return found[-1] if found else None

    def status(self, state: str, about: str) -> Status:
        """For a key with fills, the least settled status among its slots: ``reopened``, ``proposed``,
        ``confirmed``."""
        if state not in PARENT:
            return "not_asked"
        found = self.currents(state, about)
        if found:
            return min(
                (fill.status for fill in found),
                key=lambda status: _SETTLED.get(status, 1),
            )
        key = _key(self.topic, state, about)
        if not _parent_filled(self, key):
            return "not_asked"
        return "asked_empty" if key in self.asked_empty else "open"

    def open(self) -> list[Key]:
        """The keys whose status is ``open``, ``asked_empty`` or ``reopened``, in ``STATES`` order then by ``about``."""
        if not self.topic:
            return []
        candidates: set[Key] = {("meaning", self.topic), *self.fills, *self.asked_empty}
        for key, versions in self.fills.items():
            if versions:
                candidates.update(
                    (child, key[1])
                    for child, parent in PARENT.items()
                    if parent == key[0]
                )
        found = [key for key in candidates if self.status(*key) in OPEN_STATUSES]
        return sorted(found, key=lambda key: (STATES.index(key[0]), key[1]))


def _parent_filled(state: SessionState, key: Key) -> bool:
    parent = _parent(state.topic, key)
    return parent is None or bool(state.fills.get(parent))


def admit_agent_fill(
    state: SessionState,
    last_said: Event | None,
    fill_state: str,
    about: str,
    span: tuple[int, int],
) -> Refused | None:
    """Whether the agent may fill ``(fill_state, about)`` with ``span`` of the last turn: ``None`` if so, else why
    not. A state may be filled while it is ``open``, ``asked_empty`` or ``reopened``."""
    if last_said is None:
        return Refused("no_turn")
    if not _in_turn(last_said, span):
        return Refused("span_not_in_turn")
    if state.status(fill_state, about) not in OPEN_STATUSES:
        return Refused("state_not_open")
    return None


def _in_turn(said: Event, span: tuple[int, int]) -> bool:
    start, end = span
    return 0 <= start < end <= len(said.text or "")


@dataclass(frozen=True)
class _Pending:
    """What the next turn answers: an open question, or a reflection of ``words`` (and ``to``) from ``turn``."""

    key: Key
    reflected: bool
    words: str = ""
    to: str | None = None
    turn: int | None = None


@dataclass(frozen=True)
class _Named:
    """The fill a reflection names: ``fills[key][index]`` when ``placed``, else ``unattached[index]``."""

    placed: bool
    index: int
    matched: bool


def fold(
    events: Iterable[Event], read: ReadFn, topic: str | None = None
) -> SessionState:
    """Fold the events of ONE session, in ``seq`` order, into its state graph. Pure given a pure ``read``: the same
    events and reader always give an equal state. ``topic`` names the session's topic when there are no events; with
    events it must equal theirs. An effect of a tool outside the catalogue raises ``ValueError``."""
    ordered = sorted(events, key=lambda event: event.seq)
    if len({event.session for event in ordered}) > 1:
        raise ValueError("fold takes the events of one session")
    state = SessionState(topic=squash(topic) if topic is not None else "")
    if ordered:
        found = squash(ordered[0].topic)
        if topic is not None and squash(topic) != found:
            raise ValueError(
                f"topic {topic!r} is not the events' topic {ordered[0].topic!r}"
            )
        state.topic, state.person = found, ordered[0].person
    pending: _Pending | None = None
    last_said: Event | None = None
    for event in ordered:
        if event.kind in ("asked", "reflected"):
            pending = _pending(state, event)
        elif event.kind == "said":
            _said(state, event, pending, read)
            pending, last_said = None, event
        else:
            _agent_fill(state, event, last_said)
    return state


def _pending(state: SessionState, event: Event) -> _Pending | None:
    if event.state is None or event.state not in PARENT:
        return None
    key = _key(state.topic, event.state, event.about or "")
    if event.kind == "asked":
        return _Pending(key, reflected=False)
    return _Pending(key, True, event.text or "", event.to, event.turn)


def _matches(fill: Fill, pending: _Pending) -> bool:
    if squash(fill.text) != squash(pending.words):
        return False
    return pending.to is None or squash(fill.to or "") == squash(pending.to)


def _turn_order(fills: list[Fill], index: int) -> tuple[int, int, tuple[int, int], int]:
    """Lowest slot first, then its highest version, then the representative's order."""
    fill = fills[index]
    return (fill.slot, -fill.version, _rank(fill), index)


def _named(state: SessionState, pending: _Pending) -> _Named | None:
    """The fill a reflection names in this fold (see the module docstring), or ``None``."""
    if not squash(pending.words):
        return None
    versions = state.fills.get(pending.key, [])
    if pending.turn is None:
        slots = _representatives(versions)
        index = next((i for i in slots if _matches(versions[i], pending)), None)
        if index is not None:
            return _Named(True, index, True)
        return _Named(True, slots[-1], False) if slots else None
    for placed, pool in ((True, versions), (False, state.unattached)):
        of_turn = sorted(
            (
                i
                for i, fill in enumerate(pool)
                if (fill.state, fill.about) == pending.key and fill.turn == pending.turn
            ),
            key=lambda i: _turn_order(pool, i),
        )
        if of_turn:
            index = next((i for i in of_turn if _matches(pool[i], pending)), of_turn[0])
            return _Named(placed, index, _matches(pool[index], pending))
    return None


def _said(
    state: SessionState, event: Event, pending: _Pending | None, read: ReadFn
) -> None:
    asked = pending.key if pending else None
    reads = read(event.text or "", asked)
    if any(sentence.unread for sentence in reads):
        state.gaps.append((event.seq, asked[0] if asked else None))
    effects = [effect for sentence in reads for effect in sentence.effects]
    for effect in effects:
        if effect.tool not in TOOL_STATE:
            raise ValueError(
                f"an effect of a tool outside the catalogue: {effect.tool!r}"
            )
    answer: Literal["yes", "no"] | None = next(
        (sentence.reply for sentence in reads if sentence.reply is not None), None
    )
    reflected = pending if pending is not None and pending.reflected else None
    named = _named(state, reflected) if reflected is not None else None
    correcting: int | None = None
    if reflected is not None and answer is not None:
        if (
            answer == "no"
            and named is not None
            and named.placed
            and any(_effect_key(state, effect) == reflected.key for effect in effects)
        ):
            correcting = state.fills[reflected.key][named.index].slot
        else:
            _reply(state, reflected, named, answer, event.seq)

    for effect in effects:
        fill = _from_effect(state, effect, event.seq)
        if (
            reflected is not None
            and correcting is not None
            and (fill.state, fill.about) == reflected.key
        ):
            _correct(state, fill, correcting)
            correcting = None
            state.focus = reflected.key
            _attach(state)
        else:
            _place(state, fill)

    if pending is None or pending.reflected:
        return
    if not state.fills.get(pending.key) and _parent_filled(state, pending.key):
        state.asked_empty.add(pending.key)


def _reply(
    state: SessionState,
    pending: _Pending,
    named: _Named | None,
    answer: Literal["yes", "no"],
    seq: int,
) -> None:
    """Record a reply to a reflection before the turn's effects are applied: on the named fill when it matches, else as
    a reply fill beside that turn's fill, else (a turn this fold has no fill of) in a slot of its own."""
    if not squash(pending.words):
        return
    status: Status = "confirmed" if answer == "yes" else "reopened"
    if named is not None and named.matched:
        _mark(state, pending.key, named, status, seq)
        return
    if named is not None and named.placed:
        target = state.fills[pending.key][named.index]
        reply = replace(
            target,
            text=pending.words,
            status=status,
            receipt=None,
            source="reply",
            model=None,
            to=pending.to,
            replied=seq,
        )
        _append(state, pending.key, reply)
        return
    turn = state.unattached[named.index].turn if named is not None else pending.turn
    if turn is not None:
        _reply_fill(state, pending, turn, status, seq)


def _effect_key(state: SessionState, effect: Effect) -> Key:
    return _key(state.topic, TOOL_STATE[effect.tool], effect.about)


def _from_effect(state: SessionState, effect: Effect, turn: int) -> Fill:
    key = _effect_key(state, effect)
    return Fill(
        state=key[0],
        about=key[1],
        text=effect.text,
        version=0,
        status="proposed",
        receipt=effect.receipt,
        same_as=None,
        source="construction",
        model=None,
        turn=turn,
        slot=0,
        to=effect.to,
    )


def _agent_fill(state: SessionState, event: Event, last_said: Event | None) -> None:
    """Apply a logged agent fill without re-judging its state's status; skip it only if it is structurally unsound."""
    if event.state is None or event.state not in PARENT or event.span is None:
        return
    if last_said is None or not _in_turn(last_said, event.span):
        return
    key = _key(state.topic, event.state, event.about or "")
    start, end = event.span
    fill = Fill(
        state=key[0],
        about=key[1],
        text=(last_said.text or "")[start:end],
        version=0,
        status="proposed",
        receipt=None,
        same_as=None,
        source="agent",
        model=event.model,
        turn=last_said.seq,
        slot=0,
        to=event.to,
    )
    _place(state, fill)


def _place(state: SessionState, fill: Fill) -> None:
    """Place a fill the person just gave: it waits if its parent is unfilled, else it moves the focus and lets any
    waiting child attach."""
    key = (fill.state, fill.about)
    if not _parent_filled(state, key):
        state.unattached.append(fill)
        return
    if _put(state, fill):
        state.focus = key
        _attach(state)


def _attach(state: SessionState) -> None:
    """Place every waiting fill whose parent is now filled, until none is placed. The focus does not move."""
    placed = True
    while placed:
        placed = False
        for index, fill in enumerate(state.unattached):
            if _parent_filled(state, (fill.state, fill.about)):
                del state.unattached[index]
                _ = _put(state, fill)
                placed = True
                break


def _related(one: str, other: str) -> bool:
    a, b = squash(one), squash(other)
    return a == b or (bool(a) and bool(b) and (a in b or b in a))


def _reply_fill(
    state: SessionState, pending: _Pending, turn: int, status: Status, seq: int
) -> None:
    """A reply fill (``source="reply"``) of the reflected words from ``turn``, placed by ``_put`` or waiting for its
    parent. The focus does not move."""
    fill = Fill(
        state=pending.key[0],
        about=pending.key[1],
        text=pending.words,
        version=0,
        status=status,
        receipt=None,
        same_as=None,
        source="reply",
        model=None,
        turn=turn,
        slot=0,
        to=pending.to,
        replied=seq,
    )
    if not _parent_filled(state, pending.key):
        state.unattached.append(fill)
        return
    _ = _put(state, fill)
    _attach(state)


def _put(state: SessionState, fill: Fill) -> bool:
    """Put a fill that is not a correction in its slot; ``False`` when it repeats a slot and adds nothing. A reply
    fill (``source="reply"``) joins the slot of any fill of its key from its turn (the lowest such slot); a fill
    carrying a reply is never dropped as a repetition."""
    key = (fill.state, fill.about)
    versions = state.fills.get(key, [])
    if fill.source == "reply":
        of_turn = sorted(
            (i for i, other in enumerate(versions) if other.turn == fill.turn),
            key=lambda i: _turn_order(versions, i),
        )
        if of_turn:
            other = versions[of_turn[0]]
            _append(state, key, replace(fill, version=other.version, slot=other.slot))
            return True
    else:
        for other in versions:
            if other.turn == fill.turn and _related(other.text, fill.text):
                _append(
                    state, key, replace(fill, version=other.version, slot=other.slot)
                )
                return True
    if fill.status not in REPLY_STATUSES and any(
        squash(versions[i].text) == squash(fill.text)
        for i in _representatives(versions)
    ):
        return False
    slot = max((other.slot for other in versions), default=0) + 1
    _append(state, key, replace(fill, version=1, slot=slot))
    return True


def _correct(state: SessionState, fill: Fill, slot: int) -> None:
    key = (fill.state, fill.about)
    version = max(other.version for other in state.fills[key] if other.slot == slot) + 1
    _append(state, key, replace(fill, version=version, slot=slot))


def _append(state: SessionState, key: Key, fill: Fill) -> None:
    placed = replace(fill, same_as=_same_as(state, key, fill.text))
    state.fills.setdefault(key, []).append(placed)
    state.asked_empty.discard(key)


def _same_as(state: SessionState, key: Key, text: str) -> str | None:
    if key[0] != "reason":
        return None
    wanted = squash(text)
    for other, versions in state.fills.items():
        if (
            other[0] == "reason"
            and other != key
            and any(squash(fill.text) == wanted for fill in versions)
        ):
            return f"reason|{other[1]}"
    return None


def _mark(
    state: SessionState, key: Key, named: _Named, status: Status, seq: int
) -> None:
    """Give the named fill the person's reply."""
    pool = state.fills[key] if named.placed else state.unattached
    pool[named.index] = replace(pool[named.index], status=status, replied=seq)
