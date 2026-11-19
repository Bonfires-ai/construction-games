"""The input log: what an interview session cannot recompute, one JSON object per line, append-only.

Seven kinds of event are logged:

* ``said``: a person's turn (``text``).
* ``asked``: an open question the interviewer asked about ``state`` and ``about`` before the next turn.
* ``reflected``: the interviewer reflected a fill of ``state`` and ``about`` back to the person; ``text`` is the exact
  words it said back (the fill's text at that time), ``turn`` is the ``seq`` of the ``said`` event those words came
  from (required) and, for a link, ``to`` is the fill's target.
* ``agent_fill``: a fill the interviewing agent read itself: ``state``, ``about``, the ``span`` (start, end) of the text
  of the session's most recent preceding ``said`` event, the agent's ``model`` and, for a link, its target ``to``.
* ``closed``: the interviewer gave the session's closing line; logged once per session and carrying nothing beyond the
  fields every event has (no text). It changes no state; the batch counts closed sessions (``growth.batch.due``).
* ``graded``: the harness graded a reply to a reflection when it was given: the ``grade``, the construction names it
  credited (``constructions``, possibly none: a reply to the agent's reading credits none), the ``grammar`` hash the
  turn was read under and the ``turn`` (the reply's ``seq``); no text. Logged once per graded reply, it changes no
  state; standing is the fold of these events (``grade.fold_grades``), so a grade is never recomputed under another
  grammar.
* ``failed``: the harness could not read a turn when it was given: ``turn`` is the ``seq`` of that ``said`` event; no
  text. The turn answers nothing, live and on replay (``state.paired``): what was pending before it stays pending.

Everything derived (fills, statuses) is recomputed from these by ``state.fold``. Torn means one thing to the reader
and the writer: the bytes after the file's last newline, which only a crash in the middle of ``append`` leaves (it
writes a line and its newline, then fsyncs). ``events`` skips them and the next ``append`` cuts them off, so what
``events`` returns never changes behind it. Every line that ends in a newline is decoded as strict UTF-8 and parsed;
a malformed one raises ``ValueError``.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal, cast

EventKind = Literal[
    "said", "asked", "reflected", "agent_fill", "closed", "graded", "failed"
]
KINDS: tuple[EventKind, ...] = (
    "said",
    "asked",
    "reflected",
    "agent_fill",
    "closed",
    "graded",
    "failed",
)


@dataclass(frozen=True)
class Event:
    kind: EventKind
    session: str
    person: str
    topic: str
    seq: int
    text: str | None = None
    state: str | None = None
    about: str | None = None
    span: tuple[int, int] | None = None
    model: str | None = None
    to: str | None = None
    turn: int | None = None
    grade: str | None = None
    constructions: tuple[str, ...] | None = None
    grammar: str | None = None


def _str(row: dict[str, object], name: str) -> str:
    value = row.get(name)
    if not isinstance(value, str):
        raise ValueError(f"event field {name!r} is not a string")
    return value


def _optional_str(row: dict[str, object], name: str) -> str | None:
    return None if row.get(name) is None else _str(row, name)


def _int(value: object, name: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"event field {name!r} is not an integer")
    return value


def _span(row: dict[str, object]) -> tuple[int, int] | None:
    value = row.get("span")
    if value is None:
        return None
    if not isinstance(value, list) or len(cast(list[object], value)) != 2:
        raise ValueError("event field 'span' is not a pair")
    start, end = cast(list[object], value)
    return (_int(start, "span"), _int(end, "span"))


def _names(row: dict[str, object]) -> tuple[str, ...] | None:
    value = row.get("constructions")
    if value is None:
        return None
    if not isinstance(value, list) or not all(
        isinstance(name, str) for name in cast(list[object], value)
    ):
        raise ValueError("event field 'constructions' is not a list of strings")
    return tuple(cast(list[str], value))


def _event(row: dict[str, object]) -> Event:
    kind = _str(row, "kind")
    if kind not in KINDS:
        raise ValueError(f"unknown event kind {kind!r}")
    return Event(
        kind=kind,
        session=_str(row, "session"),
        person=_str(row, "person"),
        topic=_str(row, "topic"),
        seq=_int(row.get("seq"), "seq"),
        text=_optional_str(row, "text"),
        state=_optional_str(row, "state"),
        about=_optional_str(row, "about"),
        span=_span(row),
        model=_optional_str(row, "model"),
        to=_optional_str(row, "to"),
        turn=None if row.get("turn") is None else _int(row.get("turn"), "turn"),
        grade=_optional_str(row, "grade"),
        constructions=_names(row),
        grammar=_optional_str(row, "grammar"),
    )


def _parse(line: str) -> dict[str, object]:
    row = cast(object, json.loads(line))
    if not isinstance(row, dict):
        raise ValueError("an event line is not a JSON object")
    return cast(dict[str, object], row)


class InputLog:
    """An append-only JSONL file of ``Event``s. ``append`` returns only once the line is on disk."""

    def __init__(self, path: Path) -> None:
        self.path: Path = Path(path)

    def append(self, event: Event) -> None:
        """Write one event as a line, flush and fsync before returning. The log's directory is made if missing; a torn
        last line left by a crash is cut off first, so the new line starts on a line of its own."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._cut_torn_tail()
        line = json.dumps(asdict(event), ensure_ascii=False)
        with self.path.open("a", encoding="utf-8") as handle:
            _ = handle.write(line + "\n")
            handle.flush()
            os.fsync(handle.fileno())

    def events(self, session: str | None = None) -> list[Event]:
        """All events in file order, or only ``session``'s. A log that does not exist yet holds none. The bytes after
        the last newline are a torn append and are skipped; a malformed line that ends in a newline raises
        ``ValueError`` (a ``UnicodeDecodeError`` or ``json.JSONDecodeError`` among them)."""
        if not self.path.exists():
            return []
        *lines, _torn = self.path.read_bytes().split(b"\n")
        found: list[Event] = []
        for raw in lines:
            if not raw.strip():
                continue
            event = _event(_parse(raw.decode("utf-8")))
            if session is None or event.session == session:
                found.append(event)
        return found

    def _cut_torn_tail(self) -> None:
        if not self.path.exists():
            return
        with self.path.open("rb+") as handle:
            size = handle.seek(0, os.SEEK_END)
            if size == 0:
                return
            _ = handle.seek(size - 1)
            if handle.read(1) == b"\n":
                return
            _ = handle.seek(0)
            keep = handle.read().rfind(b"\n") + 1
            _ = handle.truncate(keep)
            handle.flush()
            os.fsync(handle.fileno())
