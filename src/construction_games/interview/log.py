"""The input log: what an interview session cannot recompute, one JSON object per line, append-only.

Three kinds of event are logged. ``said`` is a person's turn (``text``). ``asked`` is what the interviewer asked
before the next turn: ``state`` and ``about`` name the state, and ``text`` is ``"reflect"`` when the interviewer
reflected that state's current fill back to the person, ``None`` when it asked an open question about it.
``agent_fill`` is a fill the interviewing agent read itself: ``state``, ``about``, the ``span`` (start, end) of the
text of the session's most recent preceding ``said`` event, and the agent's ``model``. Everything derived (fills,
statuses) is recomputed from these by ``state.fold``.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal, cast

EventKind = Literal["said", "asked", "agent_fill"]
KINDS: tuple[EventKind, ...] = ("said", "asked", "agent_fill")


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


def _optional_str(value: Any) -> str | None:
    return None if value is None else str(value)


def _event(row: dict[str, Any]) -> Event:
    kind = str(row["kind"])
    if kind not in KINDS:
        raise ValueError(f"unknown event kind {kind!r}")
    span = row.get("span")
    return Event(
        kind=kind,
        session=str(row["session"]),
        person=str(row["person"]),
        topic=str(row["topic"]),
        seq=int(row["seq"]),
        text=_optional_str(row.get("text")),
        state=_optional_str(row.get("state")),
        about=_optional_str(row.get("about")),
        span=None if span is None else (int(span[0]), int(span[1])),
        model=_optional_str(row.get("model")),
    )


class InputLog:
    """An append-only JSONL file of ``Event``s. ``append`` returns only once the line is on disk."""

    def __init__(self, path: Path) -> None:
        self.path: Path = Path(path)

    def append(self, event: Event) -> None:
        """Write one event as a line, flush and fsync before returning. The log's directory is made if missing."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(asdict(event), ensure_ascii=False)
        with self.path.open("a", encoding="utf-8") as handle:
            _ = handle.write(line + "\n")
            handle.flush()
            os.fsync(handle.fileno())

    def events(self, session: str | None = None) -> list[Event]:
        """All events in file order, or only ``session``'s. A log that does not exist yet holds none."""
        if not self.path.exists():
            return []
        found: list[Event] = []
        with self.path.open(encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                event = _event(cast(dict[str, Any], json.loads(line)))
                if session is None or event.session == session:
                    found.append(event)
        return found
