"""The findings note: one row per probe, "not run" kept apart from "does not load", the hand-written part kept, and
only the probe command rewrites it."""

import pytest

from construction_games.probe.report import END_MARKER, ProbeResult, note_is_due, write_report

PROBES = ("a", "b")
ALL_RAN = {"a": ProbeResult("a", True, "x"), "b": ProbeResult("b", False, "y")}


def test_only_the_probe_command_rewrites_the_note():
    assert note_is_due("needs_fcg", ALL_RAN, PROBES, "needs_fcg")
    assert note_is_due(" needs_fcg ", ALL_RAN, PROBES, "needs_fcg")


@pytest.mark.parametrize(
    "markexpr",
    [None, "", "not needs_fcg", "needs_fcg and not slow", "needs_fcg or other", "not (needs_fcg)"],
)
def test_a_plain_or_other_run_never_rewrites_the_note(markexpr):
    # a plain pytest runs with pyproject's addopts expression "not needs_fcg", which contains the marker's name
    assert not note_is_due(markexpr, ALL_RAN, PROBES, "needs_fcg")


def test_a_partial_or_unrun_probe_set_never_rewrites_the_note():
    assert not note_is_due("needs_fcg", {"a": ALL_RAN["a"]}, PROBES, "needs_fcg")
    not_run = {name: ProbeResult(name, False, "absent", ran=False) for name in PROBES}
    assert not note_is_due("needs_fcg", not_run, PROBES, "needs_fcg")


def test_one_row_per_result_with_its_outcome(tmp_path):
    note = tmp_path / "findings" / "note.md"
    write_report(
        [
            ProbeResult("a", True, "it loads"),
            ProbeResult("b", False, "refused: no such slot | kind"),
            ProbeResult("c", False, "no parser here", ran=False),
        ],
        note,
    )
    text = note.read_text()
    assert "| `a` | loads | it loads |" in text
    assert "| `b` | does not load | refused: no such slot \\| kind |" in text
    assert "| `c` | not run | no parser here |" in text
    assert text.rstrip().endswith(END_MARKER)


def test_the_hand_written_part_survives_a_rewrite(tmp_path):
    note = tmp_path / "note.md"
    write_report([ProbeResult("a", True, "first")], note)
    note.write_text(note.read_text() + "\nWhat this means, by hand.\n")
    write_report([ProbeResult("a", False, "second")], note)
    text = note.read_text()
    assert "| `a` | does not load | second |" in text and "first" not in text
    assert text.endswith(f"{END_MARKER}\n\nWhat this means, by hand.\n")


def test_a_detail_is_one_line(tmp_path):
    note = tmp_path / "note.md"
    write_report([ProbeResult("a", True, "line one\nline two")], note)
    assert "| `a` | loads | line one line two |" in note.read_text()
