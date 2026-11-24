"""The input log: what an interview session cannot recompute, one JSON object per line, append-only.

Eight kinds of event are logged (a ninth, ``reflected``, is read and never written: below):

* ``said``: a person's turn (``text``). With no ``text``: the person's answer at their member check, given by place
  (``recap.member_check``), for which no words are invented.
* ``asked``: an open question the interviewer asked about ``state`` and ``about`` before the next turn. When the
  question carried a reading in the person's own words (the entry the asked key hangs under), ``text`` is those
  words exactly and ``turn`` the ``seq`` of the ``said`` event they came from; a question that carried nothing (the
  meaning's) has neither. ``chosen`` says whether the place asked about was the agent's choice among those the
  harness offered (true), or the first place because the agent named none or one that was not offered (false); a
  log from before the agent chose has none. After the close, an ``asked`` event is the place a member check's
  correction is read at (the turn after it): its ``state`` and ``about`` are the corrected line's, and its ``text``
  and ``turn`` name that line (its words and the turn they came from); it has no ``chosen``.
* ``recap``: a showing of the person's view at their member check, after the interview; ``lines`` names each line
  shown by its identity's parts: ``(state, about, turn, text, to)``, in the order shown (``recap.lines``), then the
  readings rejected with a line the person rejected, which were not shown (``recap.rivals``: the other readings of
  that line's statement); ``lines_shown`` is how many of ``lines`` were shown (the first ones). A showing logged
  before ``lines_shown`` has none: it showed every line it names (one per reading, before a line was a statement).
  ``lines_shown`` is written only when it is set, so no other event's line changes. (A log from before the two
  phases holds one before its close: the interviewer's recap, answered by a typed reply.)
* ``answered``: what the person answered of a showing's lines, recorded once, when the member check was given,
  right after its ``said`` event and before its grades: ``turn`` is that event's ``seq``, ``reply`` is ``yes`` (that
  is my view) or ``no`` (some line is not quite right) and ``answers``, per line, ``(index, grade, names)``: the
  line's place in the showing's ``lines``, its grade and the construction names that grade credits or debits. No
  text. The fold and the batch take what was answered from this record and from nothing else, so another grammar
  never moves it. (An older log's record may answer a question's carried reading, at place 0: the fold ignores it.)
* ``agent_fill``: a fill the interviewing agent read itself: ``state``, ``about``, the ``span`` (start, end) of the text
  of the session's most recent preceding ``said`` event, the agent's ``model`` and, for a link, its target ``to``. One
  an analysis logs for a member check's correction that no form read (the analyst's reading, after the check) names
  the correction's ``said`` event by its ``seq`` in ``turn``, and its ``span`` is of that event's text.
* ``closed``: the interviewer gave the session's closing line; logged once per session and carrying nothing beyond the
  fields every event has and its ``grammar`` (no text). It changes no state; ``study analyse`` reads the sessions that
  hold it.
* ``graded``: the harness graded a line at a member check: the ``grade``, the construction names it credited or
  debited (``constructions``, possibly none: the agent's reading names none), the ``grammar`` hash it was read under
  and the ``turn`` (the answer's ``seq``); no text. One is logged per answer of the ``answered`` record, in its
  order, right after it. It changes no state; standing is the fold of these events (``grade.fold_grades``), so a
  grade is never recomputed under another grammar.
* ``failed``: the harness could not read a turn when it was given: ``turn`` is the ``seq`` of that ``said`` event; no
  text. The turn answers nothing, live and on replay (``state.paired``): what was pending before it stays pending.

``reflected`` is an older version's event: a check, a reading put back to the person outright. Nothing writes one
now. The kind is still parsed, so that a log holding one can be read and its session refused (``harness.OlderLog``;
``state.fold`` raises on it); nothing migrates it.

Each ``asked``, ``recap`` and ``closed`` event carries the ``grammar`` hash of the reader that gave it. A session is
not tied to one grammar; a showing's hash says which grammar's view the person checked (``recap.due``).

Everything derived (fills, statuses) is recomputed from these by ``state.fold``. Torn means one thing to the reader
and the writer: the bytes after the file's last newline, which only a crash in the middle of ``append`` leaves (it
writes a line and its newline, then fsyncs). ``events`` skips them and the next ``append`` cuts them off, so what
``events`` returns never changes behind it. Every line that ends in a newline is decoded as strict UTF-8 and parsed;
a malformed one raises ``ValueError``.
"""

from __future__ import annotations

import json
import os
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal, cast

EventKind = Literal[
    "said",
    "asked",
    "reflected",
    "agent_fill",
    "closed",
    "graded",
    "failed",
    "recap",
    "answered",
]
KINDS: tuple[EventKind, ...] = (
    "said",
    "asked",
    "reflected",
    "agent_fill",
    "closed",
    "graded",
    "failed",
    "recap",
    "answered",
)
#: one line of a person's view, as a showing lists it: a fill's identity parts ``(state, about, turn, text, to)``
Line = tuple[str, str, int, str, str | None]
#: what a member check answered of one line shown: ``(index of the line, grade, construction names)``
Answer = tuple[int, str, tuple[str, ...]]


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
    lines: tuple[Line, ...] | None = None
    reply: str | None = None
    answers: tuple[Answer, ...] | None = None
    chosen: bool | None = None
    lines_shown: int | None = None


def _str(row: dict[str, object], name: str) -> str:
    value = row.get(name)
    if not isinstance(value, str):
        raise ValueError(f"event field {name!r} is not a string")
    return value


def _optional_str(row: dict[str, object], name: str) -> str | None:
    return None if row.get(name) is None else _str(row, name)


def _optional_bool(row: dict[str, object], name: str) -> bool | None:
    value = row.get(name)
    if value is not None and not isinstance(value, bool):
        raise ValueError(f"event field {name!r} is not true or false")
    return value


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


def _line(value: object) -> Line:
    if not isinstance(value, list) or len(cast(list[object], value)) != 5:
        raise ValueError("a recap line is not five fields")
    state, about, turn, text, to = cast(list[object], value)
    if not (
        isinstance(state, str) and isinstance(about, str) and isinstance(text, str)
    ):
        raise ValueError("a recap line's state, about or text is not a string")
    if to is not None and not isinstance(to, str):
        raise ValueError("a recap line's to is not a string")
    return (state, about, _int(turn, "lines"), text, to)


def _lines(row: dict[str, object]) -> tuple[Line, ...] | None:
    value = row.get("lines")
    if value is None:
        return None
    if not isinstance(value, list):
        raise ValueError("event field 'lines' is not a list")
    return tuple(_line(line) for line in cast(list[object], value))


def _answer(value: object) -> Answer:
    if not isinstance(value, list) or len(cast(list[object], value)) != 3:
        raise ValueError("a recap answer is not three fields")
    index, grade, names = cast(list[object], value)
    if not isinstance(grade, str):
        raise ValueError("a recap answer's grade is not a string")
    if not isinstance(names, list) or not all(
        isinstance(name, str) for name in cast(list[object], names)
    ):
        raise ValueError("a recap answer's names are not a list of strings")
    return (_int(index, "answers"), grade, tuple(cast(list[str], names)))


def _answers(row: dict[str, object]) -> tuple[Answer, ...] | None:
    value = row.get("answers")
    if value is None:
        return None
    if not isinstance(value, list):
        raise ValueError("event field 'answers' is not a list")
    return tuple(_answer(answer) for answer in cast(list[object], value))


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
        lines=_lines(row),
        reply=_optional_str(row, "reply"),
        answers=_answers(row),
        chosen=_optional_bool(row, "chosen"),
        lines_shown=None
        if row.get("lines_shown") is None
        else _int(row.get("lines_shown"), "lines_shown"),
    )


def _row(event: Event) -> dict[str, object]:
    """``event`` as its log line holds it: every field, but ``lines_shown`` only when it is set, so that every other
    event, and every line of a log written before the field existed, is written as it was then, byte for byte."""
    row = asdict(event)
    if row["lines_shown"] is None:
        del row["lines_shown"]
    return row


def _parse(line: str) -> dict[str, object]:
    row = cast(object, json.loads(line))
    if not isinstance(row, dict):
        raise ValueError("an event line is not a JSON object")
    return cast(dict[str, object], row)


class InputLog:
    """An append-only JSONL file of ``Event``s. A write returns only once its lines are on disk."""

    def __init__(self, path: Path) -> None:
        self.path: Path = Path(path)

    def append(self, event: Event) -> None:
        """Write one event (``extend``)."""
        self.extend([event])

    def extend(self, events: Sequence[Event]) -> None:
        """Write ``events``, one line each, in one write, then fsync before returning: events that belong together (a
        member check's) reach the log together or, when the write fails, not at all. The log's directory is made if
        missing; a torn last line left by a crash is cut off first, so the new lines start on a line of their own."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._cut_torn_tail()
        text = "".join(
            json.dumps(_row(event), ensure_ascii=False) + "\n" for event in events
        )
        with self.path.open("ab", buffering=0) as handle:
            _ = handle.write(text.encode("utf-8"))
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
