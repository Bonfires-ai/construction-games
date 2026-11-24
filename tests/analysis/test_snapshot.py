"""The analysis snapshot: what one analysis leaves for the server to answer from without an engine. Built here over the
findings tests' hand-built fixture (``tests/analysis/test_findings.py``: six invented people and one work), written and
read back whole."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from construction_games.agent.harness import bounded, ground_of, rechecks
from construction_games.analysis import snapshot
from construction_games.analysis.findings import all_findings
from construction_games.analysis.snapshot import (
    NOT_ANALYSED,
    SNAPSHOT,
    Snapshot,
    VersionRead,
    line,
    load,
    make,
    write,
)
from construction_games.analysis.table import build_table
from construction_games.interview.schema import STATES, TOPICS
from tests.analysis.test_findings import CATEGORIES, SEED, SIX
from tests.analysis.test_table import by_words

MADE = "2026-11-20T10:04:31+00:00"
COVERED = {"s-0": 11, "s-1": 7}
READ = (
    VersionRead(
        version="v-1",
        made=MADE,
        sessions=2,
        sentences=9,
        read=6,
        forms=5,
        interviewer=2,
        analyst=1,
        member_check=1,
    ),
)


def made() -> Snapshot:
    return make(
        SIX.sessions,
        by_words(SIX.found),
        SEED,
        CATEGORIES,
        made=MADE,
        grammar="v-1",
        covered=COVERED,
        passes=2,
        added=(0, 0),
        read=READ,
    )


def test_a_snapshot_reads_back_as_it_was_written_and_every_finding_rechecks(
    tmp_path: Path,
):
    """Written whole and read back equal, field for field (tuples stay tuples), so every finding still rechecks
    against the table and the seed's categories it holds, with nothing else: an answer from it is the answer the
    analysis would have given."""
    kept = made()
    assert write(kept, tmp_path) == tmp_path / SNAPSHOT
    loaded = load(tmp_path)
    assert loaded == kept
    assert loaded is not None
    assert loaded.findings and len(loaded.findings) == len(
        all_findings(loaded.table, loaded.seed, loaded.categories)
    )
    ground = loaded.ground()
    assert all(rechecks(found, ground) for found in loaded.findings)
    assert (loaded.sessions, loaded.people, loaded.passes) == (COVERED, 6, 2)


def test_a_snapshot_holds_the_seeds_labels_claims_and_quotations_and_no_phrasing():
    """What a record may show of the literature is in the snapshot: each seed category's label, claim and sources
    (work, passage, quotation), its place in the tree and its oppositions; not its everyday phrasings."""
    kept = made()
    assert [c.id for c in kept.seed.categories] == [c.id for c in SEED.categories]
    for held, given in zip(kept.seed.categories, SEED.categories, strict=True):
        assert held == replace(given, says=())
    assert (kept.seed.forms, kept.seed.terms) == ((), ())


def test_a_snapshot_holds_no_person_id_and_its_readings_no_session_id(tmp_path: Path):
    """Its rows are pseudonyms given in the snapshot (``row-<n>``, the person ids sorted); a category keeps no
    phrasing. Each counted reading is kept with its words (the operator's decision of 2026-11-20 replaces "no word of a
    turn": the group agent reads what people said, without ids), its place, its category, its sentiment and a
    pseudonym for its person (``P<n>``, in order of first appearance), and reads back as it was."""
    kept = made()
    _ = write(kept, tmp_path)
    text = (tmp_path / SNAPSHOT).read_text(encoding="utf-8")
    readings = json.loads(text)["readings"]
    for sid, session in SIX.sessions.items():
        assert f'"{session.row}"' not in text
        assert sid not in json.dumps(readings)
    assert all(
        set(r) == {"row", "person", "topic", "state", "category", "sentiment", "words"}
        for r in readings
    )
    people = list(dict.fromkeys(r.person for r in kept.readings))
    assert people == [f"P{n}" for n in range(1, len(people) + 1)]
    assert len({(r.row, r.person) for r in kept.readings}) == len(people)
    assert kept.readings and {r.words for r in kept.readings} <= set(SIX.texts)
    loaded = load(tmp_path)
    assert loaded is not None
    assert loaded.readings == kept.readings
    assert loaded.table.rows == [f"row-{n}" for n in range(1, 8)]
    assert all(not category.forms for category in loaded.categories.categories)
    assert {c.id for c in loaded.categories.categories} == {
        c.id for c in CATEGORIES.categories
    }


def test_the_ground_it_gives_checks_as_the_sessions_would():
    """The ground rebuilt from a snapshot is the ground of the sessions it was made from, rows renamed: the same
    bounds; and it carries the snapshot's readings, for the brief."""
    kept = made()
    renamed = snapshot.renamed(SIX.sessions)
    direct = ground_of(
        renamed, build_table(renamed, by_words(SIX.found)), SEED, CATEGORIES
    )
    ground = kept.ground()
    assert (ground.topics, ground.literal) == (direct.topics, direct.literal)
    assert ground.readings == kept.readings and kept.readings
    assert [bounded(f, ground) for f in kept.findings] == [
        bounded(f, direct) for f in kept.findings
    ]


def test_with_nothing_analysed_there_is_no_snapshot_and_the_line_says_so(
    tmp_path: Path,
):
    assert load(tmp_path) is None
    assert line(None) == NOT_ANALYSED == "The material has not been analysed yet."


def test_the_line_under_an_answer_says_when_the_analysis_was_made_and_whom_it_covers():
    assert line(made()) == (
        "From the analysis made on 20 November 2026 at 10:04 UTC, which covers 6 people."
    )
    one = make({}, by_words({}), SEED, CATEGORIES, made=MADE, grammar="v-1")
    assert (one.people, one.findings != ()) == (0, True)
    assert line(one) == (
        "From the analysis made on 20 November 2026 at 10:04 UTC, which covers no one yet."
    )


def test_places_counts_the_people_who_hold_a_reading_at_each_topic_and_state():
    """The map of what the group covered: for each topic (``TOPICS``'s order), each state (``STATES``'s), how many
    people hold a reading there (``Table.spoke_here``): the counts ``study report`` prints for this analysis
    (``tests/test_study.py``); a count and nothing else."""
    found = snapshot.places(made())
    assert list(found) == list(TOPICS)
    assert all(list(row) == list(STATES) for row in found.values())
    assert all(type(n) is int for row in found.values() for n in row.values())
    assert found == {
        "ethereum": {
            "meaning": 6,
            "position": 6,
            "reason": 4,
            "objection": 2,
            "example": 3,
            "condition": 6,
            "link": 2,
        },
        "decentralization": {"meaning": 6, "position": 6}
        | {state: 0 for state in STATES[2:]},
        "cosmolocalism": dict.fromkeys(STATES, 0),
    }
    empty = make({}, by_words({}), SEED, CATEGORIES, made=MADE, grammar="v-1")
    assert snapshot.places(empty) == {
        topic: dict.fromkeys(STATES, 0) for topic in TOPICS
    }
    assert snapshot.THICK == 2


def test_an_empty_snapshot_is_written_and_read_back(tmp_path: Path):
    """Nothing to analyse still makes a snapshot, and it says so: no session, no person."""
    empty = make({}, by_words({}), SEED, CATEGORIES, made=MADE, grammar="v-1")
    _ = write(empty, tmp_path)
    assert load(tmp_path) == empty
    assert json.loads((tmp_path / SNAPSHOT).read_text())["sessions"] == {}
