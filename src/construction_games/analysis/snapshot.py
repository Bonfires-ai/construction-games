"""The analysis snapshot: what one analysis (``study analyse``) leaves for the server, which reads it and never analyses.
``/ask`` answers from it with no engine, and my view opens a session's card only once it covers that session.

One file, ``analysis.json`` (``SNAPSHOT``) under the private data directory, written whole and atomically
(``write``); the latest analysis replaces it. ``make`` builds it from the sessions an analysis covered, replayed under
the grammar it ended with, and a categorise callable; ``load`` reads it back, field for field. It holds:

* ``made``: when the analysis was made (UTC, ISO 8601, to the second); ``grammar``: the hash of the grammar version
  its findings were read under;
* ``sessions``: each session it covered (a closed session), by its id, with the ``seq`` of the last event of it the
  analysis read (``recap.due``: a showing answered after it was answered under this analysis); ``people``: how many
  people they are;
* ``passes``: how many passes of the batch it ran, and ``added``: what the last one added (forms, categories), so
  "did the grammar stop finding anything new?" can be answered; ``read``: per grammar version, how much of what
  people said its forms read and how much the interviewer read (``VersionRead``), the earlier analyses' rows first;
* ``findings``: every finding (``analysis.findings.all_findings``) of ``table``, the table of the sessions; the table's
  and the findings' ``argument_constructions`` (the argument rows read inside a form's slot, apart from the forms, spec
  2b) read as empty from a file written before they existed;
* ``categories``: the category set the fills were categorised against, each category with its id, label, state,
  topic, source and since, and none of its phrasings (people's words, through a model): the labels a record shows;
* ``seed``: the seed's categories the analysis grew from, each with its label, claim, sources (work, passage,
  quotation), place in the tree and oppositions, and none of its everyday phrasings: the claims and quotations a
  record may show, and what a finding is rechecked against (every work, every declared opposition);
* the ground's facts of the sessions (``agent.harness.Ground``): ``topics`` and ``literal``, where a row has a session
  and a literal reading;
* ``readings``: each counted reading (``readings``: the reading that stands for each counted statement, the table's
  own selection), as ``agent.harness.Reading``: its row, a pseudonym for its person (``P1``, ``P2``, … in order of
  first appearance, stable inside this snapshot only), its topic and state, its category (or none), its sentiment (or
  none: not coded, ``analysis.codes``), its words, the span it stands on as the person wrote it, and its argument (the
  outline kept for those words, ``argument.read``; or none); ``uncoded``: how many readings have no code (a failed
  pick), which makes the next analysis due;
* the argument grammar (spec 2e; None when the grammar had no argument file): ``argument`` (``ArgumentSummary``: the
  file's name and hash and the figures over the readings that count), ``unargued`` (how many readings have no argument
  kept under that file, or one left unpicked: work for the next analysis), ``choices``, every (winner, loser) pair
  folded for that file as of this analysis (construction ids only), which the server's build folds again, and
  ``fold``, the rule they were folded by (``argument.read.FOLD``; a file of version 2 written without it, by rule 1):
  pairs folded by another rule than the current one make the next analysis due unless the kept picks explain them and
  fold alike now (``study._argument_changed``; then only ``fold`` is written again), and the server folds none of them
  meanwhile.

``VERSION`` is the file's shape, written in every file (2). A file of version 1 (one with no version: written before
the argument grammar's fields) still reads, with those fields at what an analysis with no argument kept would give:
no summary, no pairs, no reading's argument, and every reading counted as lacking one (``unargued``), so the next
analysis is due while the history it holds (``read``) is kept, and the server serves it and folds nothing from it. A
file of any other version does not read (``load``), and an analysis then stands for nothing read.

So ``Snapshot.ground`` needs nothing beyond the snapshot. What it does not hold. No person id: a row is a pseudonym
given in this snapshot (``row-<n>``, ``n`` the place of the row among the sorted person ids: ``renamed``), so the
table, the findings (a viewpoint's id is its members' rows), the facts and the readings all name rows by it; a
reading's person is ``P<n>``. No token, and no session id beyond ``sessions``'s keys. People's words are in it, in
``readings`` alone (an operator's decision of 2026-11-20: the group agent reads what people said, without ids). The
table's construction names are kept as the kernel gives them (a finding is rechecked by re-running its kind on the
table, which hashes them again, ``analysis.finding.make``); a name can embed a slug of a grown form's first literal,
which the form's version file holds too.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass, fields, replace
from datetime import datetime
from pathlib import Path
from typing import Any, cast

from construction_games.agent.harness import (
    Ground,
    Reading,
    ground_of,
    seed_quotations,
)
from construction_games.analysis.categories import Category, CategorySet
from construction_games.analysis.codes import key
from construction_games.analysis.finding import Finding
from construction_games.analysis.findings import all_findings
from construction_games.analysis.statements import spans
from construction_games.analysis.table import (
    Categorise,
    Edge,
    Place,
    Session,
    Shape,
    Table,
    build_table,
    cell_entries,
)
from construction_games.argument.outline import Clause, from_json, to_json
from construction_games.argument.read import FOLD
from construction_games.growth.versions import write_atomically
from construction_games.interview.schema import STATES, TOPICS
from construction_games.interview.state import Fill
from construction_games.seed.model import Category as SeedCategory
from construction_games.seed.model import Seed, Source

__all__ = [
    "NOT_ANALYSED",
    "OLDER",
    "SNAPSHOT",
    "THICK",
    "VERSION",
    "ArgumentSummary",
    "Snapshot",
    "VersionRead",
    "line",
    "load",
    "make",
    "places",
    "readings",
    "renamed",
    "spoken",
    "write",
]

#: the snapshot's file under the data directory
SNAPSHOT = "analysis.json"
#: what the group page says while no analysis has been made
NOT_ANALYSED = "The material has not been analysed yet."
#: what ``study report`` and the server say of a saved analysis that does not read (an older version's), and go on
#: without it
OLDER = "The saved analysis is from an older version: run `study analyse`."
#: the people a place needs to be thick (thin: one; empty: none), in ``study report`` (and sent with the group's
#: graph, ``analysis.graph``)
THICK = 2
#: the snapshot file's shape (2: the argument grammar's fields; a file without one is of version 1, which still reads)
VERSION = 2
#: the versions ``load`` reads
_READ_VERSIONS = (1, VERSION)


@dataclass(frozen=True)
class VersionRead:
    """How much of what people said one grammar version read, over the sessions of the analysis made at ``made`` that
    read with it: of the ``sentences`` people said (a reply token alone is none), how many its forms read (``read``);
    and of the readings that stand or were rejected (not withdrawn), how many its forms made (``forms``), the
    interviewer noted (``interviewer``: of an interview turn), the analyst noted (``analyst``: of a member check's
    correction, after the close) and a member check added (``member_check``: a line the person kept that this
    grammar's forms no longer read)."""

    version: str
    made: str
    sessions: int
    sentences: int
    read: int
    forms: int
    interviewer: int
    analyst: int
    member_check: int


@dataclass(frozen=True)
class ArgumentSummary:
    """The argument grammar of one analysis (spec 2e), over the readings that count: the file's name and hash; how many
    have an argument kept under it (``read``: unpicked ones included), how many were offered more than one reading
    (``plural``), picked (``picked``), left unpicked (``unpicked``: to be read again) and cut short; and of the picks,
    ``(how many, of how many)`` whose picked reading was the grammar's first when it was read (``first_when_read``)
    and is now, with every kept pair folded (``first_now``)."""

    name: str
    sha256: str
    read: int
    plural: int
    picked: int
    unpicked: int
    cut_short: int
    first_when_read: tuple[int, int]
    first_now: tuple[int, int]


@dataclass(frozen=True)
class Snapshot:
    """One analysis (see the module docstring)."""

    made: str
    grammar: str
    sessions: Mapping[str, int]
    people: int
    table: Table
    categories: CategorySet
    seed: Seed
    findings: tuple[Finding, ...] = ()
    passes: int = 0
    added: tuple[int, int] = (0, 0)
    read: tuple[VersionRead, ...] = ()
    topics: frozenset[tuple[str, str]] = frozenset()
    literal: frozenset[tuple[str, str, str]] = frozenset()
    readings: tuple[Reading, ...] = ()
    uncoded: int = 0
    argument: ArgumentSummary | None = None
    unargued: int = 0
    choices: tuple[tuple[str, str], ...] = ()
    fold: int = FOLD

    def ground(self) -> Ground:
        """What ``agent.answer.answer`` checks against, from the snapshot alone: the table, the seed's categories (their
        claims and quotations), the category set, the facts of the sessions and the readings."""
        return Ground(
            self.table,
            self.seed,
            self.categories,
            seed_quotations(self.seed, self.categories),
            self.topics,
            self.literal,
            self.readings,
        )


def renamed(sessions: Mapping[str, Session]) -> dict[str, Session]:
    """``sessions`` with each row renamed ``row-<n>``, ``n`` its place among the sorted rows, from 1."""
    rows = {
        row: f"row-{n}"
        for n, row in enumerate(sorted({s.row for s in sessions.values()}), 1)
    }
    return {sid: replace(s, row=rows[s.row]) for sid, s in sessions.items()}


def make(
    sessions: Mapping[str, Session],
    categorise: Categorise,
    seed: Seed,
    categories: CategorySet,
    *,
    made: str,
    grammar: str,
    covered: Mapping[str, int] | None = None,
    passes: int = 0,
    added: tuple[int, int] = (0, 0),
    read: tuple[VersionRead, ...] = (),
    sentiment: Categorise = lambda fill, topic: None,
    uncoded: int = 0,
    argue: Callable[[str], Clause | None] = lambda key: None,
    argument: ArgumentSummary | None = None,
    unargued: int = 0,
    choices: Sequence[tuple[str, str]] = (),
    fold: int = FOLD,
) -> Snapshot:
    """The snapshot of ``sessions`` (those the analysis covered, replayed under ``grammar``): rows renamed
    (``renamed``), the table built with ``categorise``, its findings against ``seed`` and ``categories``, the ground's
    facts, and each counted reading (``readings``) with its category, its sentiment (``sentiment``, a lookup like
    ``categorise``) and its argument (``argue``, by the reading's codes key, ``codes.key``); ``covered`` gives each
    session's last ``seq`` read, ``uncoded`` how many readings have no code; ``argument``, ``unargued``, ``choices`` and
    ``fold`` are the argument grammar's (the module docstring)."""
    rows = renamed(sessions)
    table = build_table(rows, categorise)
    ground = ground_of(rows, table, seed, categories)
    return Snapshot(
        made=made,
        grammar=grammar,
        sessions=dict(covered or {}),
        people=len(table.people()),
        table=table,
        categories=CategorySet(
            categories.hash,
            categories.parent,
            tuple(replace(c, forms=()) for c in categories.categories),
        ),
        seed=Seed(tuple(replace(c, says=()) for c in seed.categories), (), ()),
        findings=tuple(all_findings(table, seed, categories)),
        passes=passes,
        added=added,
        read=read,
        topics=ground.topics,
        literal=ground.literal,
        readings=readings(rows, categorise, sentiment, argue),
        uncoded=uncoded,
        argument=argument,
        unargued=unargued,
        choices=tuple((winner, loser) for winner, loser in choices),
        fold=fold,
    )


def spoken(
    sessions: Mapping[str, Session],
) -> Iterator[tuple[str, Session, Place, Fill, str]]:
    """Each counted reading of ``sessions``: the reading that stands for each counted statement
    (``table.cell_entries``, the selection the codes use), session by session, as ``(session id, session, place,
    fill, words)``, its words the first span it stands on in its turn (``statements.spans``), as the person wrote it,
    or its own words when the turn's text is not known or the span is the whole turn. What ``readings`` keeps, and what
    the analysis reads each statement's argument from."""
    for sid, session in sessions.items():
        turns = {e.seq: e.text for e in session.events if e.kind == "said" and e.text}
        where = spans(session.state, session.events)
        for place, fills in cell_entries({sid: session}).items():
            for fill in fills:
                text = turns.get(fill.turn, "")
                start, end = where[fill][0]
                yield sid, session, place, fill, (text[start:end] if end <= len(text) else fill.text)  # fmt: skip


def readings(
    rows: Mapping[str, Session],
    categorise: Categorise,
    sentiment: Categorise,
    argue: Callable[[str], Clause | None] = lambda key: None,
) -> tuple[Reading, ...]:
    """Each counted reading of ``rows`` (the sessions, rows renamed; ``spoken``), session by session, each with its
    row, a pseudonym for its person (``P<n>``, in order of first appearance), its place, its category, its sentiment,
    its words and its argument (``argue`` of its codes key)."""
    people: dict[str, str] = {}
    out: list[Reading] = []
    for sid, session, (topic, state), fill, said in spoken(rows):
        person = people.setdefault(session.row, f"P{len(people) + 1}")
        out.append(
            Reading(
                session.row,
                person,
                topic,
                state,
                categorise(fill, topic),
                sentiment(fill, topic),
                said,
                argue(key(sid, fill)),
            )
        )
    return tuple(out)


def places(snapshot: Snapshot) -> dict[str, dict[str, int]]:
    """What the group covered: for each topic of ``TOPICS``, for each state of ``STATES`` (in their orders), how many
    people hold a reading there (``Table.spoke_here``). Counts only: what ``study report`` prints."""
    return {
        topic: {
            state: len(snapshot.table.spoke_here((topic, state))) for state in STATES
        }
        for topic in TOPICS
    }


def line(snapshot: Snapshot | None) -> str:
    """The plain line the group page shows in its bar, sent with its graph and with each answer: when the analysis
    was made and how many people it covers; ``NOT_ANALYSED`` with none."""
    if snapshot is None:
        return NOT_ANALYSED
    at = datetime.fromisoformat(snapshot.made)
    whom = {0: "no one yet", 1: "1 person"}.get(
        snapshot.people, f"{snapshot.people} people"
    )
    return f"From the analysis made on {at.day} {at:%B %Y at %H:%M} UTC, which covers {whom}."


# -- the file ----------------------------------------------------------------------------------------------------------


def write(snapshot: Snapshot, data_dir: Path) -> Path:
    """Write ``snapshot`` as ``data_dir/analysis.json``, atomically; returns the path."""
    path = Path(data_dir) / SNAPSHOT
    path.parent.mkdir(parents=True, exist_ok=True)
    write_atomically(
        path, json.dumps(_dump(snapshot), ensure_ascii=False, indent=1) + "\n"
    )
    return path


def load(data_dir: Path) -> Snapshot | None:
    """The snapshot under ``data_dir``, or None when no analysis has been made. ``ValueError`` (a fixed sentence) for a
    file that does not read as one."""
    path = Path(data_dir) / SNAPSHOT
    if not path.exists():
        return None
    try:
        return _parse(
            cast(dict[str, Any], json.loads(path.read_text(encoding="utf-8")))
        )
    except (ValueError, KeyError, TypeError, AttributeError):
        raise ValueError("the analysis snapshot does not read as one") from None


def _dump(s: Snapshot) -> dict[str, object]:
    t = s.table
    return {
        "version": VERSION,
        "made": s.made,
        "grammar": s.grammar,
        "sessions": dict(s.sessions),
        "people": s.people,
        "passes": s.passes,
        "added": {"forms": s.added[0], "categories": s.added[1]},
        "read": [asdict(r) for r in s.read],
        "findings": [
            {**asdict(f), "cells": [[row, list(column)] for row, column in f.cells]}
            for f in s.findings
        ],
        "table": {
            "rows": t.rows,
            "columns": [list(c) for c in t.columns],
            "kind": t.kind,
            "cells": [[row, list(c), cell] for (row, c), cell in t.cells.items()],
            "spoke": [[list(p), list(rows)] for p, rows in t.spoke.items()],
            "silent": [[list(p), list(rows)] for p, rows in t.silent.items()],
            "uncategorised": [[list(p), n] for p, n in t.uncategorised.items()],
            "constructions": [
                [row, list(c), list(n)] for (row, c), n in t.constructions.items()
            ],
            "edges": [[e.row, list(e.parent), list(e.child)] for e in t.edges],
            "shapes": [
                [row, list(c), x.depth, x.breadth, list(x.children)]
                for (row, c), x in t.shapes.items()
            ],
            "targets": [[row, list(c), list(n)] for (row, c), n in t.targets.items()],
            "argument_constructions": [
                [row, list(c), list(n)]
                for (row, c), n in t.argument_constructions.items()
            ],
        },
        "categories": {
            "hash": s.categories.hash,
            "parent": s.categories.parent,
            "categories": [
                {k: v for k, v in asdict(c).items() if k != "forms"}
                for c in s.categories.categories
            ],
        },
        "seed": [
            {k: v for k, v in asdict(c).items() if k != "says"}
            for c in s.seed.categories
        ],
        "topics": sorted(list(x) for x in s.topics),
        "literal": sorted(list(x) for x in s.literal),
        "readings": [_reading(r) for r in s.readings],
        "uncoded": s.uncoded,
        "argument": asdict(s.argument) if s.argument is not None else None,
        "unargued": s.unargued,
        "choices": [list(pair) for pair in s.choices],
        "fold": s.fold,
    }


def _reading(r: Reading) -> dict[str, object]:
    held: dict[str, object] = {f.name: getattr(r, f.name) for f in fields(r)}
    held["argument"] = to_json(r.argument) if r.argument is not None else None
    return held


def _parse_reading(raw: dict[str, Any], version: int) -> Reading:
    argued = raw["argument"] if version >= 2 else None
    return Reading(
        row=_text(raw["row"]),
        person=_text(raw["person"]),
        topic=_text(raw["topic"]),
        state=_text(raw["state"]),
        category=_maybe(raw["category"]),
        sentiment=_maybe(raw["sentiment"]),
        words=_text(raw["words"]),
        argument=from_json(cast(dict[str, Any], argued))
        if argued is not None
        else None,
    )


def _text(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("a text was expected")
    return value


def _maybe(value: object) -> str | None:
    return None if value is None else _text(value)


def _summary(raw: dict[str, Any] | None) -> ArgumentSummary | None:
    if raw is None:
        return None
    when, now = raw["first_when_read"], raw["first_now"]
    return ArgumentSummary(
        name=str(raw["name"]),
        sha256=str(raw["sha256"]),
        read=int(raw["read"]),
        plural=int(raw["plural"]),
        picked=int(raw["picked"]),
        unpicked=int(raw["unpicked"]),
        cut_short=int(raw["cut_short"]),
        first_when_read=(int(when[0]), int(when[1])),
        first_now=(int(now[0]), int(now[1])),
    )


def _column(value: list[str]) -> tuple[str, str, str]:
    topic, state, category = value
    return (topic, state, category)


def _parse(raw: dict[str, Any]) -> Snapshot:
    version = raw.get("version", 1)
    if isinstance(version, bool) or version not in _READ_VERSIONS:
        raise ValueError("a snapshot of another version")
    t = raw["table"]
    table = Table(
        rows=[str(row) for row in t["rows"]],
        columns=[_column(c) for c in t["columns"]],
        cells={(row, _column(c)): cell for row, c, cell in t["cells"]},
        kind={str(row): kind for row, kind in t["kind"].items()},
        spoke={(p[0], p[1]): tuple(rows) for p, rows in t["spoke"]},
        silent={(p[0], p[1]): tuple(rows) for p, rows in t["silent"]},
        uncategorised={(p[0], p[1]): dict(n) for p, n in t["uncategorised"]},
        constructions={(row, _column(c)): tuple(n) for row, c, n in t["constructions"]},
        edges=tuple(Edge(row, _column(a), _column(b)) for row, a, b in t["edges"]),
        shapes={
            (row, _column(c)): Shape(depth, breadth, tuple(children))
            for row, c, depth, breadth, children in t["shapes"]
        },
        targets={(row, _column(c)): tuple(n) for row, c, n in t["targets"]},
        argument_constructions={
            (row, _column(c)): tuple(n)
            for row, c, n in t.get("argument_constructions", [])
        },
    )
    held = raw["categories"]
    categories = CategorySet(
        held["hash"],
        held["parent"],
        tuple(
            Category(
                c["id"], c["label"], c["state"], c["topic"], (), c["source"], c["since"]
            )
            for c in held["categories"]
        ),
    )
    seed = Seed(
        tuple(
            SeedCategory(
                id=c["id"],
                topic=c["topic"],
                state=c["state"],
                label=c["label"],
                claim=c["claim"],
                sources=tuple(
                    Source(s["work"], s["passage"], s["quote"], s["quote_sha256"])
                    for s in c["sources"]
                ),
                under=c["under"],
                other_topic=c["other_topic"],
                opposes=tuple(c["opposes"]),
                opposition=c["opposition"],
            )
            for c in raw["seed"]
        ),
        (),
        (),
    )
    findings = tuple(
        Finding(
            f["id"],
            f["kind"],
            f["topic"],
            dict(f["text_slots"]),
            tuple(f["constructions"]),
            f["contributions"],
            tuple((row, _column(c)) for row, c in f["cells"]),
            f["bound"],
            tuple(f.get("argument_constructions", ())),
        )
        for f in raw["findings"]
    )
    added = raw["added"]
    readings = tuple(_parse_reading(r, version) for r in raw["readings"])
    return Snapshot(
        made=raw["made"],
        grammar=raw["grammar"],
        sessions={str(sid): int(seq) for sid, seq in raw["sessions"].items()},
        people=raw["people"],
        table=table,
        categories=categories,
        seed=seed,
        findings=findings,
        passes=raw["passes"],
        added=(added["forms"], added["categories"]),
        read=tuple(VersionRead(**r) for r in raw["read"]),
        topics=frozenset((row, topic) for row, topic in raw["topics"]),
        literal=frozenset((row, topic, state) for row, topic, state in raw["literal"]),
        readings=readings,
        uncoded=int(raw["uncoded"]),
        # version 1: argued under no file, so every reading lacks its argument (the next analysis is due)
        argument=_summary(raw["argument"]) if version >= 2 else None,
        unargued=int(raw["unargued"]) if version >= 2 else len(readings),
        choices=tuple((str(w), str(lo)) for w, lo in raw["choices"])
        if version >= 2
        else (),
        # written before the rule had a number: rule 1 (every loser lost)
        fold=_count(raw.get("fold", 1)) if version >= 2 else FOLD,
    )


def _count(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("a count was expected")
    return value
