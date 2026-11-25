"""The analysis snapshot: what one analysis leaves for the server to answer from without an engine. Built here over the
findings tests' hand-built fixture (``tests/analysis/test_findings.py``: six invented people and one work), written and
read back whole."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from construction_games.agent.harness import bounded, ground_of, rechecks
from construction_games.analysis import snapshot
from construction_games.analysis.findings import all_findings
from construction_games.analysis.snapshot import (
    NOT_ANALYSED,
    SNAPSHOT,
    ArgumentSummary,
    Snapshot,
    VersionRead,
    line,
    load,
    make,
    write,
)
from construction_games.analysis.table import build_table
from construction_games.argument.outline import Clause, Mark, Relation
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
        set(r)
        == {
            "row",
            "person",
            "topic",
            "state",
            "category",
            "sentiment",
            "words",
            "argument",
        }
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


#: a kept argument with a mark and a nested relation (``argument.outline``)
ARGUED = Clause(
    "I would not trust it if one company could change the rules",
    (Mark("modal", "would"), Mark("negation", "not")),
    (
        Relation(
            "condition",
            "if",
            Clause("one company could change the rules", (Mark("modal", "could"),), ()),
        ),
    ),
)
SUMMARY = ArgumentSummary(
    name="argument",
    sha256="a" * 64,
    read=9,
    plural=4,
    picked=3,
    unpicked=1,
    cut_short=1,
    first_when_read=(2, 3),
    first_now=(3, 3),
)


def test_a_snapshot_with_arguments_reads_back_as_it_was_written(tmp_path: Path):
    """Each reading's argument (by its codes key: here every other reading has one), the summary, how many readings
    lack one and the pairs folded: written and read back equal; a reading keeps no key."""
    argued: list[str] = []

    def argue(at: str) -> Clause | None:
        argued.append(at)
        return ARGUED if len(argued) % 2 else None

    kept = make(
        SIX.sessions,
        by_words(SIX.found),
        SEED,
        CATEGORIES,
        made=MADE,
        grammar="v-1",
        covered=COVERED,
        argue=argue,
        argument=SUMMARY,
        unargued=2,
        choices=[("cx.reason.mid.because", "cx.condition.mid.if"), ("clause", "op.x")],
    )
    assert argued and len(argued) == len(kept.readings)
    assert [r.argument for r in kept.readings][:2] == [ARGUED, None]
    assert all(
        "|" in at for at in argued
    )  # the codes key, given to argue and kept nowhere
    _ = write(kept, tmp_path)
    text = (tmp_path / SNAPSHOT).read_text(encoding="utf-8")
    assert not any(at in text for at in argued)
    assert json.loads(text)["version"] == snapshot.VERSION
    loaded = load(tmp_path)
    assert loaded == kept
    assert loaded is not None and loaded.argument == SUMMARY and loaded.unargued == 2
    assert loaded.choices == (
        ("cx.reason.mid.because", "cx.condition.mid.if"),
        ("clause", "op.x"),
    )
    # a snapshot made with no argument file says so
    plain = made()
    assert (plain.argument, plain.unargued, plain.choices) == (None, 0, ())
    assert {r.argument for r in plain.readings} == {None}


def version_1(snapshot_file: Path) -> None:
    """Rewrite the snapshot at ``snapshot_file`` as version 1 wrote it: no version, no argument fields."""
    raw = json.loads(snapshot_file.read_text(encoding="utf-8"))
    for name in ("version", "argument", "unargued", "choices"):
        del raw[name]
    for reading in raw["readings"]:
        del reading["argument"]
    _ = snapshot_file.write_text(json.dumps(raw), encoding="utf-8")


def test_a_snapshot_of_version_1_reads_with_its_history_and_every_reading_lacking_its_argument(
    tmp_path: Path,
):
    """A file written before the argument fields (no version) still reads: the history of what each version read and
    everything else as written, with no summary, no pairs, no reading's argument, and every reading counted as lacking
    one, so the next analysis is due. A file that says version 1 reads the same."""
    kept = made()
    _ = write(kept, tmp_path)
    version_1(tmp_path / SNAPSHOT)
    loaded = load(tmp_path)
    assert loaded is not None
    assert loaded.read == READ and loaded.findings == kept.findings
    assert loaded.readings == kept.readings and loaded.readings
    assert (loaded.argument, loaded.choices) == (None, ())
    assert loaded.unargued == len(loaded.readings)
    assert replace(loaded, unargued=0) == kept
    raw = json.loads((tmp_path / SNAPSHOT).read_text(encoding="utf-8"))
    _ = (tmp_path / SNAPSHOT).write_text(json.dumps({**raw, "version": 1}), encoding="utf-8")  # fmt: skip
    assert load(tmp_path) == loaded


def test_the_argument_rows_of_the_table_and_the_findings_read_back_and_an_older_file_has_none(
    tmp_path: Path,
):
    """Spec 2b: the table's and the findings' ``argument_constructions`` (the argument rows read inside a form's slot,
    apart from the forms) are written and read back; a file written before they existed reads them as empty, with
    everything else as written."""
    base = made()
    table = replace(base.table, argument_constructions={at: ("cx.because",) for at in base.table.constructions})  # fmt: skip
    found = tuple(replace(f, argument_constructions=("cx-000000000001",)) for f in base.findings)  # fmt: skip
    kept = replace(base, table=table, findings=found)
    assert found and table.argument_constructions
    _ = write(kept, tmp_path)
    assert load(tmp_path) == kept
    raw = json.loads((tmp_path / SNAPSHOT).read_text(encoding="utf-8"))
    del raw["table"]["argument_constructions"]
    for f in raw["findings"]:
        del f["argument_constructions"]
    _ = (tmp_path / SNAPSHOT).write_text(json.dumps(raw), encoding="utf-8")
    older = load(tmp_path)
    assert older is not None and older.table.argument_constructions == {}
    assert all(f.argument_constructions == () for f in older.findings)
    assert replace(older, table=table, findings=found) == kept


def test_a_snapshot_of_an_unknown_version_does_not_read(tmp_path: Path):
    """Versions 1 and 2 read; a file of any other version is refused with the fixed sentence, so the analysis stands
    for nothing read and reads everything again."""
    _ = write(made(), tmp_path)
    raw = json.loads((tmp_path / SNAPSHOT).read_text(encoding="utf-8"))
    for version in (0, snapshot.VERSION + 1, "2", True):
        _ = (tmp_path / SNAPSHOT).write_text(json.dumps({**raw, "version": version}), encoding="utf-8")  # fmt: skip
        with pytest.raises(ValueError, match="does not read as one"):
            _ = load(tmp_path)


def test_a_snapshot_names_the_rule_its_pairs_were_folded_by(tmp_path: Path):
    """``fold`` is written and read back; a file of version 2 written before it had one was folded by rule 1 (every
    loser lost), which makes the next analysis fold its picks again."""
    from construction_games.argument.read import FOLD

    kept = make({}, by_words({}), SEED, CATEGORIES, made=MADE, grammar="v-1", argument=SUMMARY, choices=[("cx.a", "cx.b")])  # fmt: skip
    assert kept.fold == FOLD == 3
    _ = write(kept, tmp_path)
    assert load(tmp_path) == kept
    raw = json.loads((tmp_path / SNAPSHOT).read_text(encoding="utf-8"))
    assert raw["fold"] == FOLD
    del raw["fold"]
    _ = (tmp_path / SNAPSHOT).write_text(json.dumps(raw), encoding="utf-8")
    loaded = load(tmp_path)
    assert (
        loaded is not None
        and loaded.fold == 1
        and loaded.choices == (("cx.a", "cx.b"),)
    )
