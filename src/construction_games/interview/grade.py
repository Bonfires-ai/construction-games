"""The grades a person's member check gives the lines of their view, and the ledger that keeps the count for the
constructions that read those lines.

The grades are given once, when the member check is given (``Harness.member_check``, by ``recap.checked``), and
recorded in its ``answered`` record: a line the person left as it is is confirmed (``CONFIRMED``); a rejected line is a
``correction`` when they said other words for it, else a ``rejection``. The state fold applies the recorded grade (a
yes confirms, a correction withdraws, a rejection reopens) and judges nothing itself. Nothing in an interview grades:
a turn there is a turn.

``Standing`` is a small persistent ledger, per construction name: how often each grade was recorded and which persons
said yes. ``fold_grades`` builds one from a log's ``graded`` events, the grades the harness logged when they were given
(the batch's standing: a grade is never recomputed under another grammar). A later step reads it to decide when a
trial form goes live (``ready``) or is withdrawn (``failing``). The file is JSON, rewritten atomically on every
``record``; it lives under the git-ignored ``data/interview/``.

The two thresholds are written once, as ``ready_counts`` and ``failing_counts`` over grade counts and persons:
``Standing.ready`` and ``failing`` apply them to one name, ``growth.versions.promote`` to all of a form's names together.
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Iterable, Mapping
from collections.abc import Set as AbstractSet
from pathlib import Path
from typing import Literal, cast, get_args

from construction_games.interview.log import Event

#: ``bare_yes`` is given by nothing now (a typed "yes" with no more, in logs from before the member check was given by
#: place); it is still read from those logs and from the ledger
Grade = Literal["elaborated_yes", "bare_yes", "correction", "rejection"]
GRADES: tuple[Grade, ...] = get_args(Grade)
#: the grades that confirm: a person who gave one is one of a construction's ``people``
YESES: frozenset[Grade] = frozenset({"elaborated_yes", "bare_yes"})
#: what a member check gives a line the person left as it is: they saw it in their whole view and chose what to
#: correct, which is the strongest credit the ledger has (the one ``ready_counts`` asks for before a form goes live)
CONFIRMED: Grade = "elaborated_yes"


class Standing:
    """The standing ledger at ``path`` (JSON). A missing file is an empty ledger; a file that is not a ledger raises
    ``ValueError`` (the ledger never silently starts over). Every ``record`` rewrites the file atomically: a temporary
    file in the same directory, flushed and fsynced, then renamed over it."""

    def __init__(self, path: Path) -> None:
        self._path: Path = path
        self._tally: dict[str, dict[Grade, int]] = {}
        self._people: dict[str, set[str]] = {}
        self._load()

    def record(self, constructions: Iterable[str], grade: Grade, person: str) -> None:
        """Count ``grade`` once for each construction name in ``constructions`` (a name given twice counts once),
        attributed to ``person`` (an opaque id), and write the ledger."""
        if grade not in GRADES:
            raise ValueError(f"unknown grade {grade!r}")
        tally = {cxn: dict(counts) for cxn, counts in self._tally.items()}
        people = {cxn: set(who) for cxn, who in self._people.items()}
        for cxn in dict.fromkeys(constructions):
            counts = tally.setdefault(cxn, _zeros())
            counts[grade] += 1
            who = people.setdefault(cxn, set())
            if grade in YESES:
                who.add(person)
        self._write(tally, people)
        self._tally, self._people = tally, people

    def tally(self, cxn: str) -> dict[Grade, int]:
        """The four grade counts of ``cxn`` (zeros for a construction never graded)."""
        return dict(self._tally.get(cxn) or _zeros())

    def names(self) -> set[str]:
        """Every construction name the ledger holds (a copy)."""
        return set(self._tally) | set(self._people)

    def people(self, cxn: str) -> set[str]:
        """The persons who said yes (elaborated or bare) to ``cxn``."""
        return set(self._people.get(cxn, ()))

    def ready(self, cxn: str) -> bool:
        """``ready_counts`` of ``cxn``'s tally and people."""
        return ready_counts(self.tally(cxn), self.people(cxn))

    def failing(self, cxn: str) -> bool:
        """``failing_counts`` of ``cxn``'s tally."""
        return failing_counts(self.tally(cxn))

    # -- the file -----------------------------------------------------------------------------------------------------

    def _load(self) -> None:
        try:
            raw = self._path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return
        try:
            data = cast(object, json.loads(raw))
        except json.JSONDecodeError as exc:
            raise ValueError(f"standing file {self._path} is not JSON: {exc}") from None
        top = _object(data)
        constructions = _object(top.get("constructions")) if top is not None else None
        if constructions is None:
            raise self._corrupt("no constructions object")
        for cxn, entry in constructions.items():
            fields = _object(entry)
            if fields is None:
                raise self._corrupt(f"the entry of {cxn!r} is not an object")
            tally, who = _object(fields.get("tally")), fields.get("people")
            if tally is None or set(tally) != set(GRADES):
                raise self._corrupt(f"the tally of {cxn!r} is not the four grades")
            numbers = [tally[g] for g in GRADES]
            if not all(type(n) is int and n >= 0 for n in numbers):  # no bool
                raise self._corrupt(f"the tally of {cxn!r} holds a non-count")
            ids = cast(list[object], who) if isinstance(who, list) else None
            if ids is None or not all(isinstance(p, str) for p in ids):
                raise self._corrupt(f"the people of {cxn!r} are not a list of ids")
            self._tally[cxn] = {g: cast(int, tally[g]) for g in GRADES}
            self._people[cxn] = {str(p) for p in ids}

    def _corrupt(self, why: str) -> ValueError:
        return ValueError(f"standing file {self._path} is not a standing ledger: {why}")

    def _write(
        self, tally: dict[str, dict[Grade, int]], people: dict[str, set[str]]
    ) -> None:
        data = {
            "constructions": {
                cxn: {"tally": tally[cxn], "people": sorted(people.get(cxn, ()))}
                for cxn in sorted(tally)
            }
        }
        directory = self._path.parent
        directory.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(
            dir=directory, prefix=f".{self._path.name}.", suffix=".tmp"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as out:
                json.dump(data, out, indent=1, sort_keys=True)
                out.flush()
                os.fsync(out.fileno())
            os.replace(temporary, self._path)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise


def fold_grades(events: Iterable[Event], standing: Standing) -> None:
    """Record in ``standing`` every ``graded`` event of ``events``, in their order: its grade against the construction
    names it credited or debited (none for a reply to the agent's reading, which records nothing),
    for the event's person. Nothing
    is read and no reply is graded again. A log written before grades were logged has no ``graded`` event and gives no
    standing. ``ValueError`` for a ``graded`` event without a grade from ``GRADES``."""
    for event in events:
        if event.kind != "graded":
            continue
        if event.grade not in GRADES:
            raise ValueError(f"graded event {event.seq} carries no known grade")
        if event.constructions:
            standing.record(event.constructions, event.grade, event.person)


def ready_counts(counts: Mapping[Grade, int], people: AbstractSet[str]) -> bool:
    """The rule for going live, written once: at least two persons said yes (``people``), at least one yes was
    elaborated, and nobody corrected or rejected (``counts``, the four grade counts)."""
    return (
        len(people) >= 2
        and counts["elaborated_yes"] >= 1
        and counts["correction"] == 0
        and counts["rejection"] == 0
    )


def failing_counts(counts: Mapping[Grade, int]) -> bool:
    """The rule for being withdrawn, written once: corrections plus rejections exceed elaborated plus bare yeses."""
    failures = counts["correction"] + counts["rejection"]
    return failures > counts["elaborated_yes"] + counts["bare_yes"]


def _zeros() -> dict[Grade, int]:
    return dict.fromkeys(GRADES, 0)


def _object(value: object) -> dict[str, object] | None:
    """``value`` as a parsed JSON object (its keys are strings), or None when it is no object."""
    return cast(dict[str, object], value) if isinstance(value, dict) else None
