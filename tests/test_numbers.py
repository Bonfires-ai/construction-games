"""Numbers come from results: make_numbers turns results/**/*.json into macros, check_numbers finds hand-typed ones."""

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from construction_games import guards

REPO_ROOT = Path(__file__).resolve().parents[1]
MAKE = REPO_ROOT / "scripts" / "make_numbers.py"
CHECK = REPO_ROOT / "scripts" / "check_numbers.py"


def _load(path: Path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _run(script: Path, *args: str):
    return subprocess.run([sys.executable, str(script), *args], capture_output=True, text=True)


def _results(tmp_path: Path, files: dict[str, dict]) -> Path:
    root = tmp_path / "results"
    for rel, data in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(json.dumps(data))
    return root


def _paper(tmp_path: Path, body: str) -> Path:
    paper = tmp_path / "paper"
    (paper / "sections").mkdir(parents=True)
    (paper / "main.tex").write_text("\\documentclass{article}\n")
    (paper / "sections" / "s.tex").write_text(body)
    return paper


# ---- make_numbers ----------------------------------------------------------------------------------------------

def test_macro_per_result_key(tmp_path):
    root = _results(tmp_path, {"locomo/run-a.json": {"accuracy": 0.8403, "n": 1540, "answer_model": "gpt-4.1-mini",
                                                      "cats": {"cat1": 0.5}}})
    out = tmp_path / "numbers.tex"
    assert _run(MAKE, "--results", str(root), "--out", str(out)).returncode == 0
    text = out.read_text()
    assert text.startswith("%")
    assert "\\newcommand{\\locomoRunAAccuracy}{0.8403}" in text
    assert "\\newcommand{\\locomoRunAAccuracyPct}{84.0\\%}" in text
    assert "\\newcommand{\\locomoRunAAccuracyPctTwo}{84.03\\%}" in text
    assert "\\newcommand{\\locomoRunAN}{1540}" in text
    assert "\\newcommand{\\locomoRunAAnswerModel}{gpt-4.1-mini}" in text
    assert "\\newcommand{\\locomoRunACatsCatOne}{0.5}" in text
    assert not re.search(r"\\newcommand\{\\[A-Za-z]*\d", text)


def test_numbers_file_is_stable_and_sorted(tmp_path):
    root = _results(tmp_path, {"b.json": {"z": 1, "a": 2}, "a.json": {"k": 3}})
    out = tmp_path / "numbers.tex"
    _run(MAKE, "--results", str(root), "--out", str(out))
    first = out.read_bytes()
    _run(MAKE, "--results", str(root), "--out", str(out))
    assert out.read_bytes() == first
    names = re.findall(r"\\newcommand\{\\(\w+)\}", first.decode())
    assert names == sorted(names)


def test_colliding_names_are_an_error(tmp_path):
    root = _results(tmp_path, {"a.json": {"b_c": 1, "bC": 2}})
    out = tmp_path / "numbers.tex"
    proc = _run(MAKE, "--results", str(root), "--out", str(out))
    assert proc.returncode != 0
    assert "aBC" in proc.stderr and "b_c" in proc.stderr and "bC" in proc.stderr


def test_strings_are_escaped(tmp_path):
    root = _results(tmp_path, {"a.json": {"p": "50% & a_b"}})
    out = tmp_path / "numbers.tex"
    _run(MAKE, "--results", str(root), "--out", str(out))
    assert "{50\\% \\& a\\_b}" in out.read_text()


def test_lists_nulls_and_long_strings_make_no_macro(tmp_path):
    long_note = "n" * 81
    root = _results(tmp_path, {"control/cost.json": {
        "status": "measured",
        "label": "s" * 80,
        "notes": ["a note", "another note"],
        "actions": [{"kind": "MOVE", "calls": 6}, {"kind": "TAKE", "calls": 9}],
        "paths": {"old": {"MOVE": {"n": 10, "rows": [1, 2, 3]}}},
        "provenance": long_note,
        "missing": None,
    }})
    out = tmp_path / "numbers.tex"
    assert _run(MAKE, "--results", str(root), "--out", str(out)).returncode == 0
    names = re.findall(r"\\newcommand\{\\(\w+)\}", out.read_text())
    assert names == ["controlCostLabel", "controlCostPathsOldMOVEN", "controlCostStatus"]
    assert long_note not in out.read_text()


def test_committed_numbers_are_current():
    module = _load(MAKE)
    expected = module.render(module.collect(REPO_ROOT / "results"))
    assert (REPO_ROOT / "paper" / "numbers.tex").read_text() == expected


def test_results_hold_no_benchmark_data():
    assert guards.benchmark_data_in(REPO_ROOT / "results") == []


# ---- check_numbers ---------------------------------------------------------------------------------------------

def test_hand_typed_percentage_fails(tmp_path):
    paper = _paper(tmp_path, "Run A scores 86\\% here.\n")
    proc = _run(CHECK, "--strict", "--paper", str(paper))
    assert proc.returncode == 1
    assert "s.tex:1" in proc.stdout


def test_hand_typed_dollar_fails(tmp_path):
    for body in ("It cost \\$15.90 in total.\n", "It cost USD 15.9068 in total.\n"):
        paper = _paper(tmp_path / str(abs(hash(body))), body)
        assert _run(CHECK, "--strict", "--paper", str(paper)).returncode == 1


def test_report_mode_lists_but_passes(tmp_path):
    paper = _paper(tmp_path, "ok line\nRun A scores 86\\% here.\n")
    proc = _run(CHECK, "--paper", str(paper))
    assert proc.returncode == 0
    assert "s.tex:2" in proc.stdout and "86\\%" in proc.stdout
    assert "1 hand-typed" in proc.stdout


def test_macro_passes(tmp_path):
    paper = _paper(tmp_path, "Run A scores \\locomoRunAAccuracyPct{} here, and \\locomoRunACorrect/\\locomoRunAN.\n")
    proc = _run(CHECK, "--strict", "--paper", str(paper))
    assert proc.returncode == 0
    assert "0 hand-typed" in proc.stdout


def test_comments_are_ignored_and_escaped_percent_is_not_a_comment(tmp_path):
    paper = _paper(tmp_path, "% a note about 86\\% and \\$5\nfine text % 90\\%\nthis is 50\\% real\n")
    module = _load(CHECK)
    hits = module.find_hand_typed(paper)
    assert [(h.line, h.text) for h in hits] == [(3, "50\\%")]
    # a backslash-escaped percent sign does not start a comment, so the number after it is still seen
    paper2 = _paper(tmp_path / "two", "up 5\\% and then 7\\% more\n")
    assert len(module.find_hand_typed(paper2)) == 2


@pytest.mark.parametrize(
    "body, hits",
    [
        ("scores 84.03\\% here", ["84.03\\%"]),  # a decimal is taken whole
        ("1,294\\% and 1,294.50\\%", ["1,294\\%", "1,294.50\\%"]),  # thousands separators
        ("cost USD~15.90 then \\$1,294.50", ["USD~15.90", "\\$1,294.50"]),
        ("USD\\,3 and \\$ 4", ["USD\\,3 and \\$ 4"]),  # an amount joined by "and" is the same hit
        ("86 \\% and 87\\ \\% and 88~\\% and 89\\,\\%", ["86 \\%", "87\\ \\%", "88~\\%", "89\\,\\%"]),
        ("the band 85.5--86.5\\% and 3-4\\%", ["85.5--86.5\\%", "3-4\\%"]),  # a range's first number is flagged
        ("between USD 0.88 and 1.77 each", ["USD 0.88 and 1.77"]),
        ("USD 2.36 on 1.8 against USD 8.21 on 1.7", ["USD 2.36", "USD 8.21"]),  # "on" joins nothing
        ("USD 5 and 7\\% more", ["USD 5", "7\\%"]),  # a joined percentage stays its own hit
        ("categories 1--4, run 2, conv 26, 5,882 of 5,882 keys", []),  # no unit, no hit
    ],
)
def test_what_the_checker_flags(tmp_path, body, hits):
    module = _load(CHECK)
    assert [h.text for h in module.find_hand_typed(_paper(tmp_path, body + "\n"))] == hits


def test_main_tex_is_scanned(tmp_path):
    paper = _paper(tmp_path, "nothing\n")
    (paper / "main.tex").write_text("\\begin{abstract}84.0\\%\\end{abstract}\n")
    assert _run(CHECK, "--strict", "--paper", str(paper)).returncode == 1
