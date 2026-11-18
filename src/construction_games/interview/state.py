"""A session's state graph, recomputed by folding its input log against a reader.

Keys are ``(state, about)``. ``meaning`` is keyed by the session's topic whatever an effect's ``about`` says; a
``position`` is keyed by its own ``about`` and its parent is the topic's meaning; ``reason``, ``objection``,
``condition`` and ``link`` are children of the position with the same ``about``, and ``example`` is the child of the
reason with the same ``about``. ``about`` is compared lowercased with whitespace collapsed.

At the start only the topic's meaning is open. A state opens when its parent has a current fill; a fill whose parent
has none waits in ``unattached`` and becomes a normal proposed fill as soon as the parent is filled. Fills are
append-only: each key holds its versions oldest first, a new one always starts ``proposed``, and ``current`` is the
latest. After a reflection a "yes" confirms the reflected version only, a bare "no" reopens it, and a "no" with a new
fill for that key is a new version. After an open question a turn that fills nothing for the asked key leaves it
``asked_empty``. The fold sets ``not_asked``, ``open``, ``asked_empty``, ``proposed``, ``confirmed`` and
``reopened``; ``declined`` and ``withdrawn`` are never set here.

An agent fill is an input, not a reading: replay never recomputes it, and the fold applies it only when
``admit_agent_fill`` admits it against the state at that point of the log.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from typing import Literal

from construction_games.interview.log import Event
from construction_games.interview.schema import PARENT, STATES, TOOL_STATE, Status

Key = tuple[str, str]
REFLECT = "reflect"
OPEN_STATUSES: frozenset[Status] = frozenset({"open", "asked_empty", "reopened"})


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
    """One state-change tool call read from a sentence."""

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
    """One version of a state's fill. ``source`` is ``"construction"`` (with a receipt) or ``"agent"`` (receipt
    ``None``, ``model`` set). ``same_as`` names an earlier reason with the same text under another position, as
    ``"reason|<about>"``."""

    state: str
    about: str
    text: str
    version: int
    status: Status
    receipt: Receipt | None
    same_as: str | None
    source: Literal["construction", "agent"]
    model: str | None


@dataclass(frozen=True)
class Refused:
    reason: Literal["state_not_open", "span_not_in_turn", "no_turn"]


def squash(text: str) -> str:
    """Lowercased, whitespace collapsed: how ``about`` keys and reason texts are compared."""
    return " ".join(text.lower().split())


def _key(topic: str, state: str, about: str) -> Key:
    return (state, topic) if state == "meaning" else (state, squash(about))


def _parent(topic: str, key: Key) -> Key | None:
    parent = PARENT[key[0]]
    return None if parent is None else _key(topic, parent, key[1])


@dataclass
class SessionState:
    """The state graph of one session. ``asked_empty`` holds the keys an open question was asked about whose next
    turn filled nothing (until they are filled)."""

    topic: str = ""
    person: str = ""
    fills: dict[Key, list[Fill]] = field(default_factory=dict)
    unattached: list[Effect] = field(default_factory=list)
    gaps: list[tuple[int, str | None]] = field(default_factory=list)
    focus: Key | None = None
    asked_empty: set[Key] = field(default_factory=set)

    def current(self, state: str, about: str) -> Fill | None:
        versions = self.fills.get(_key(self.topic, state, about))
        return versions[-1] if versions else None

    def status(self, state: str, about: str) -> Status:
        if state not in PARENT:
            return "not_asked"
        key = _key(self.topic, state, about)
        if key in self.asked_empty:
            return "asked_empty"
        versions = self.fills.get(key)
        if versions:
            return versions[-1].status
        return "open" if _parent_filled(self, key) else "not_asked"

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
    start, end = span
    if not 0 <= start < end <= len(last_said.text or ""):
        return Refused("span_not_in_turn")
    if state.status(fill_state, about) not in OPEN_STATUSES:
        return Refused("state_not_open")
    return None


@dataclass(frozen=True)
class _Asked:
    key: Key
    reflect: bool
    version: int  # the reflected version (0 when the key had no fill)


def fold(events: Iterable[Event], read: ReadFn) -> SessionState:
    """Fold the events of ONE session, in ``seq`` order, into its state graph. Pure given a pure ``read``: the same
    events and reader always give an equal state. An ``asked`` event sets what the next ``said`` is read against.
    Effects of a tool outside the catalogue are skipped."""
    ordered = sorted(events, key=lambda event: event.seq)
    if len({event.session for event in ordered}) > 1:
        raise ValueError("fold takes the events of one session")
    state = SessionState()
    if ordered:
        state.topic, state.person = squash(ordered[0].topic), ordered[0].person
    pending: _Asked | None = None
    last_said: Event | None = None
    for event in ordered:
        if event.kind == "asked":
            pending = _asked(state, event)
        elif event.kind == "said":
            _said(state, event, pending, read)
            pending, last_said = None, event
        else:
            _agent_fill(state, event, last_said)
    return state


def _asked(state: SessionState, event: Event) -> _Asked | None:
    if event.state is None or event.state not in PARENT:
        return None
    key = _key(state.topic, event.state, event.about or "")
    return _Asked(key, event.text == REFLECT, len(state.fills.get(key, [])))


def _said(
    state: SessionState, event: Event, pending: _Asked | None, read: ReadFn
) -> None:
    reads = read(event.text or "", pending.key if pending else None)
    if any(sentence.unread for sentence in reads):
        state.gaps.append((event.seq, pending.key[0] if pending else None))
    answer = next(
        (sentence.reply for sentence in reads if sentence.reply is not None), None
    )
    if pending is not None and pending.reflect and pending.version and answer == "yes":
        _set_status(state, pending.key, pending.version, "confirmed")
    before = len(state.fills.get(pending.key, [])) if pending else 0
    for sentence in reads:
        for effect in sentence.effects:
            if effect.tool in TOOL_STATE:
                _place(state, effect)
    if pending is None or len(state.fills.get(pending.key, [])) != before:
        return
    if pending.reflect:
        if pending.version and answer == "no":
            _set_status(state, pending.key, pending.version, "reopened")
    elif state.status(*pending.key) not in ("proposed", "confirmed"):
        state.asked_empty.add(pending.key)


def _agent_fill(state: SessionState, event: Event, last_said: Event | None) -> None:
    if event.state is None or event.span is None or last_said is None:
        return
    about = event.about or ""
    if admit_agent_fill(state, last_said, event.state, about, event.span) is not None:
        return
    start, end = event.span
    text = (last_said.text or "")[start:end]
    _add(state, _key(state.topic, event.state, about), text, None, "agent", event.model)
    _attach(state)


def _place(state: SessionState, effect: Effect) -> None:
    key = _key(state.topic, TOOL_STATE[effect.tool], effect.about)
    if not _parent_filled(state, key):
        state.unattached.append(effect)
        return
    _add(state, key, effect.text, effect.receipt, "construction", None)
    _attach(state)


def _attach(state: SessionState) -> None:
    """Attach every unattached effect whose parent is now filled, until none attaches."""
    attached = True
    while attached:
        attached = False
        for index, effect in enumerate(state.unattached):
            key = _key(state.topic, TOOL_STATE[effect.tool], effect.about)
            if _parent_filled(state, key):
                del state.unattached[index]
                _add(state, key, effect.text, effect.receipt, "construction", None)
                attached = True
                break


def _add(
    state: SessionState,
    key: Key,
    text: str,
    receipt: Receipt | None,
    source: Literal["construction", "agent"],
    model: str | None,
) -> None:
    versions = state.fills.setdefault(key, [])
    versions.append(
        Fill(
            state=key[0],
            about=key[1],
            text=text,
            version=len(versions) + 1,
            status="proposed",
            receipt=receipt,
            same_as=_same_as(state, key, text),
            source=source,
            model=model,
        )
    )
    state.asked_empty.discard(key)
    state.focus = key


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


def _set_status(state: SessionState, key: Key, version: int, status: Status) -> None:
    versions = state.fills[key]
    versions[version - 1] = replace(versions[version - 1], status=status)
    state.asked_empty.discard(key)
