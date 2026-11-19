"""How a person's reply to words put to them (a check, a question's carried reading, a recap line) grades the
constructions behind them, and the ledger that keeps the count. Which replies credit and which debit is the harness's
(``harness.reply_grades``: only a recap line's yes credits).

``grade`` is pure: the reads of the answering turn, the key the words were put under and the words (and a link's
target) give one of four grades, or None when the turn holds no reply. A "no" with other words (or, for a link, another
target) for that key corrects, a meaning being keyed by the topic; a "no" that only repeats the refused words is a
plain refusal. The harness grades a check's or a carried reading's reply with it once, when the reply is given, and
records the grade in the turn's ``answered`` record; the state fold applies that grade (a correction withdraws, a
rejection reopens) and judges nothing itself.

``Standing`` is a small persistent ledger, per construction name: how often each grade was recorded and which persons
said yes. ``fold_grades`` builds one from a log's ``graded`` events, the grades the harness logged when they were given
(the batch's standing: a grade is never recomputed under another grammar). A later step reads it to decide when a trial form goes live (``ready``) or is withdrawn (``failing``). The
file is JSON, rewritten atomically on every ``record``; it lives under the git-ignored ``data/interview/``.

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
from construction_games.interview.schema import TOOL_STATE
from construction_games.interview.state import Read, reply_of, squash

Grade = Literal["elaborated_yes", "bare_yes", "correction", "rejection"]
GRADES: tuple[Grade, ...] = get_args(Grade)
#: the grades that confirm: a person who gave one is one of a construction's ``people``
YESES: frozenset[Grade] = frozenset({"elaborated_yes", "bare_yes"})


def grade(
    reads: list[Read],
    asked: tuple[str, str] | None = None,
    words: str | None = None,
    to: str | None = None,
) -> Grade | None:
    """The grade of the answering turn ``reads`` to the reflection of ``words`` (and, for a link, its target ``to``)
    under the key ``asked``. The turn's reply word decides the answer (``state.reply_of``: the first read that is a
    reply, after only leading sentences the kernel applied no root to); with none, None, whatever a later sentence
    holds. "yes" with any effect anywhere in the turn is ``elaborated_yes``, without one ``bare_yes``. "no" with at least one effect on the asked key that differs from what was reflected is a
    ``correction``; any other "no" is a ``rejection``.

    Compared through ``state.squash`` (the fold applies the grade this gives, as recorded): an effect
    with no words is no reading; an effect is on the asked key when its state (through ``TOOL_STATE``) is ``asked[0]``
    and the state is ``meaning`` (keyed by the topic, whatever the effect's ``about``) or its ``about`` is
    ``asked[1]``; it differs when its text differs from ``words``, or, for a link, its ``to`` from ``to`` (a missing
    one as empty). Without ``words`` every effect on the asked key differs."""
    answer = reply_of(reads)
    if answer is None:
        return None
    effects = [effect for read in reads for effect in read.effects]
    if answer == "yes":
        return "elaborated_yes" if effects else "bare_yes"
    if asked is None:
        return "rejection"
    state, about = asked[0], squash(asked[1])
    for effect in effects:
        if not squash(effect.text) or TOOL_STATE.get(effect.tool) != state:
            continue
        if state != "meaning" and squash(effect.about) != about:
            continue
        if words is None or squash(effect.text) != squash(words):
            return "correction"
        if state == "link" and squash(effect.to or "") != squash(to or ""):
            return "correction"
    return "rejection"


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
    names it credited or debited (none for a yes to a check or a reply to the agent's reading, which records nothing),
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
