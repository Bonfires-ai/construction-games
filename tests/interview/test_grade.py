"""Grading a reply to a reflection, and the standing ledger of how each construction has fared. No engine."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from construction_games.interview.grade import (
    GRADES,
    Grade,
    Standing,
    failing_counts,
    grade,
    ready_counts,
)
from construction_games.interview.harness import answered
from construction_games.interview.log import Event
from construction_games.interview.state import Effect, Read, Receipt, fold

RECEIPT = Receipt(("taught.t0",), "grammar-hash-for-tests", (0, 1), "reason")
ASKED = ("reason", "onboarding")
WORDS = "the docs"


def said(*effects: tuple[str, str, str]) -> Read:
    return Read(
        "a sentence",
        tuple(
            Effect(tool, about, text, None, RECEIPT) for tool, about, text in effects
        ),
        None,
        False,
    )


def reply(answer: str) -> Read:
    return Read(answer, (), answer, False)  # pyright: ignore[reportArgumentType]


UNREAD = Read("honestly", (), None, True)


# -- grade ----------------------------------------------------------------------------------------------------------


def test_yes_with_an_effect_is_elaborated():
    assert grade([reply("yes"), said(("ground", "onboarding", "handoffs"))]) == (
        "elaborated_yes"
    )
    # any effect anywhere in the turn, for any state (the reply is the first sentence: ``test_the_first_reply_decides``)
    assert grade(
        [reply("yes"), UNREAD, said(("hold", "pricing", "too slow"))], ASKED
    ) == ("elaborated_yes")


def test_yes_alone_is_bare():
    assert grade([reply("yes")]) == "bare_yes"
    assert grade([reply("yes"), UNREAD], ASKED, WORDS) == "bare_yes"


def test_no_with_other_words_for_the_asked_state_is_a_correction():
    reads = [reply("no"), said(("ground", "Onboarding ", "the  HANDOFFS"))]
    assert grade(reads, ASKED, WORDS) == "correction"
    assert grade(reads, ASKED) == "correction"  # no words given: any text corrects
    assert grade(reads, ("reason", "  ONBOARDING")) == "correction"


def test_no_alone_is_a_rejection():
    assert grade([reply("no")], ASKED, WORDS) == "rejection"
    assert grade([reply("no"), UNREAD]) == "rejection"


def test_a_no_that_repeats_the_refused_words_is_a_rejection():
    reads = [reply("no"), said(("ground", "onboarding", "The Docs"))]
    assert grade(reads, ASKED, WORDS) == "rejection"


def test_a_no_with_an_effect_for_another_key_is_a_rejection():
    other_state = [reply("no"), said(("hold", "onboarding", "too slow"))]
    other_about = [reply("no"), said(("ground", "pricing", "handoffs"))]
    for reads in (other_state, other_about):
        assert grade(reads, ASKED, WORDS) == "rejection"
    # without an asked key no effect can correct
    assert grade([reply("no"), said(("ground", "onboarding", "handoffs"))]) == (
        "rejection"
    )


def heard(*effects: tuple[str, str, str, str | None]) -> Read:
    """A read with effects given as ``(tool, about, text, to)``."""
    return Read(
        "a sentence",
        tuple(
            Effect(tool, about, text, to, RECEIPT) for tool, about, text, to in effects
        ),
        None,
        False,
    )


TOPIC = "decentralization"
LINKED = ("link", "onboarding")


def test_a_no_with_a_new_meaning_is_a_correction():
    # a meaning is keyed by the topic, whatever the effect's about says
    reads = [reply("no"), said(("mean", "something else", "shared control"))]
    assert grade(reads, ("meaning", TOPIC), "no single owner") == "correction"
    repeated = [reply("no"), said(("mean", "something else", "No single  owner"))]
    assert grade(repeated, ("meaning", TOPIC), "no single owner") == "rejection"


def test_a_no_to_a_link_with_another_target_is_a_correction():
    reads = [reply("no"), heard(("link", "onboarding", "like", "support"))]
    assert grade(reads, LINKED, "like", "pricing") == "correction"
    missing = [reply("no"), heard(("link", "onboarding", "like", None))]
    assert grade(missing, LINKED, "like", "pricing") == "correction"
    assert grade(reads, LINKED, "like") == "correction"  # no reflected target: empty


def test_a_no_to_a_link_with_the_same_target_is_a_rejection():
    reads = [reply("no"), heard(("link", "Onboarding", "Like ", " PRICING"))]
    assert grade(reads, LINKED, "like", "pricing") == "rejection"
    assert grade(
        [reply("no"), heard(("link", "onboarding", "like", None))], LINKED, "like"
    ) == ("rejection")


def test_a_target_counts_only_for_a_link():
    reads = [reply("no"), heard(("ground", "onboarding", "the docs", "pricing"))]
    assert grade(reads, ASKED, WORDS, "support") == "rejection"


def test_an_effect_with_no_words_never_corrects():
    reads = [reply("no"), heard(("ground", "onboarding", "  ", None))]
    assert grade(reads, ASKED, WORDS) == "rejection"
    assert grade(reads, ASKED) == "rejection"


#: (reflected state, about, words, to; the answer's effects as (tool, about, text, to))
PARITY: list[
    tuple[str, str, str, str | None, list[tuple[str, str, str, str | None]]]
] = [
    (
        "reason",
        "onboarding",
        "the docs",
        None,
        [("ground", "Onboarding", "handoffs", None)],
    ),
    (
        "reason",
        "onboarding",
        "the docs",
        None,
        [("ground", "onboarding", "THE docs", None)],
    ),
    (
        "reason",
        "onboarding",
        "the docs",
        None,
        [("ground", "pricing", "handoffs", None)],
    ),
    (
        "reason",
        "onboarding",
        "the docs",
        None,
        [("hold", "onboarding", "handoffs", None)],
    ),
    ("reason", "onboarding", "the docs", None, [("ground", "onboarding", " ", None)]),
    ("reason", "onboarding", "the docs", None, []),
    (
        "meaning",
        TOPIC,
        "no single owner",
        None,
        [("mean", "anything", "shared control", None)],
    ),
    (
        "meaning",
        TOPIC,
        "no single owner",
        None,
        [("mean", "anything", "no single owner", None)],
    ),
    (
        "link",
        "onboarding",
        "like",
        "pricing",
        [("link", "onboarding", "like", "support")],
    ),
    (
        "link",
        "onboarding",
        "like",
        "pricing",
        [("link", "onboarding", "like", "Pricing")],
    ),
    ("link", "onboarding", "like", "pricing", [("link", "onboarding", "like", None)]),
    ("link", "onboarding", "like", None, [("link", "onboarding", "like", None)]),
    (
        "link",
        "onboarding",
        "like",
        "pricing",
        [("link", "onboarding", "unlike", "pricing")],
    ),
    (
        "reason",
        "onboarding",
        "the docs",
        None,
        [
            ("hold", "onboarding", "slow", None),
            ("ground", "onboarding", "handoffs", None),
        ],
    ),
]


@pytest.mark.parametrize("case", PARITY)
def test_the_fold_applies_the_correction_the_harness_recorded(
    case: tuple[str, str, str, str | None, list[tuple[str, str, str, str | None]]],
):
    """A no to a check is graded once, when it is given (``harness.answered``, by ``grade``), and recorded; the fold
    applies the recorded grade and judges nothing: the checked words withdrawn for a correction, reopened for a
    rejection."""
    state, about, words, to, effects = case
    answer = [reply("no"), heard(*effects)]
    events = [
        Event("said", "s-1", "p-1", TOPIC, 1, text="the first turn"),
        Event(
            "reflected",
            "s-1",
            "p-1",
            TOPIC,
            2,
            text=words,
            state=state,
            about=about,
            turn=1,
            to=to,
        ),
    ]
    reads = {"the first turn": [], "the answer": answer}

    def read(text: str, _asked: tuple[str, str] | None) -> list[Read]:
        return reads[text]

    expected = grade(answer, (state, about), words, to)
    word, answers = answered(events, "the answer", read, TOPIC)
    assert (word, [given for _, given, _ in answers]) == ("no", [expected])
    events += [
        Event("said", "s-1", "p-1", TOPIC, 3, text="the answer"),
        Event("answered", "s-1", "p-1", TOPIC, 4, turn=3, reply=word, answers=answers),
    ]
    folded = fold(events, read)
    entries = [
        *(f for fills in folded.fills.values() for f in fills),
        *folded.unattached,
    ]
    [replied] = [f for f in entries if f.source == "reply"]
    by_fold = {"withdrawn": "correction", "reopened": "rejection"}[replied.status]
    assert by_fold == expected


def test_no_reply_is_no_grade():
    assert grade([]) is None
    assert grade([UNREAD]) is None
    assert grade([said(("ground", "onboarding", "handoffs"))], ASKED, WORDS) is None


def test_the_first_reply_decides():
    """The reply is the first read that is one, after only leading sentences the kernel applied no root to
    (``state.reply_of``): a read that is anything else ends the search, so a later "No" ("No one …", which the reader
    peels as a "no") replies nothing. A sentence a root read, though it gave no effect (an answer form the asked state
    gates off, a plan that did not end answered), ends it too: only the kernel reading nothing at all is skipped."""
    assert grade([reply("no"), reply("yes")], ASKED) == "rejection"
    assert grade([UNREAD, reply("yes"), reply("no")]) == "bare_yes"
    assert (
        grade([said(("ground", "onboarding", "handoffs")), reply("no")], ASKED) is None
    )
    rooted = Read("because of the handoffs", (), None, True, rooted=True)
    assert grade([rooted, reply("no")], ASKED) is None
    assert grade([UNREAD, rooted, reply("yes")]) is None


# -- standing -------------------------------------------------------------------------------------------------------

CXN = "taught.because.t0"


def ledger(tmp_path: Path) -> Standing:
    return Standing(tmp_path / "interview" / "standing.json")


def test_an_unseen_construction_has_zero_counts(tmp_path: Path):
    standing = ledger(tmp_path)
    assert standing.tally(CXN) == {
        "elaborated_yes": 0,
        "bare_yes": 0,
        "correction": 0,
        "rejection": 0,
    }
    assert standing.people(CXN) == set()
    assert not standing.ready(CXN)
    assert not standing.failing(CXN)


def test_record_counts_once_per_construction(tmp_path: Path):
    standing = ledger(tmp_path)
    standing.record([CXN, "np-bare", CXN], "bare_yes", "p1")
    assert standing.tally(CXN)["bare_yes"] == 1
    assert standing.tally("np-bare")["bare_yes"] == 1
    assert standing.people("np-bare") == {"p1"}


def test_ready_needs_two_people_one_elaborated(tmp_path: Path):
    standing = ledger(tmp_path)
    standing.record([CXN], "bare_yes", "p1")
    standing.record([CXN], "bare_yes", "p1")
    assert standing.people(CXN) == {"p1"}
    assert not standing.ready(CXN)  # one person, however often
    standing.record([CXN], "bare_yes", "p2")
    assert standing.people(CXN) == {"p1", "p2"}
    assert not standing.ready(CXN)  # two people, no elaborated yes
    standing.record([CXN], "elaborated_yes", "p2")
    assert standing.ready(CXN)


def test_one_rejection_blocks_ready(tmp_path: Path):
    standing = ledger(tmp_path)
    for person in ("p1", "p2", "p3"):
        standing.record([CXN], "elaborated_yes", person)
    assert standing.ready(CXN)
    standing.record([CXN], "rejection", "p4")
    assert not standing.ready(CXN)
    assert standing.people(CXN) == {"p1", "p2", "p3"}  # a "no" never confirms


def test_one_correction_blocks_ready(tmp_path: Path):
    standing = ledger(tmp_path)
    for person in ("p1", "p2"):
        standing.record([CXN], "elaborated_yes", person)
    standing.record([CXN], "correction", "p1")
    assert not standing.ready(CXN)


def test_failing_when_failures_exceed_successes(tmp_path: Path):
    standing = ledger(tmp_path)
    grades: list[Grade] = ["correction", "rejection", "elaborated_yes", "bare_yes"]
    for g in grades:
        standing.record([CXN], g, "p1")
    assert not standing.failing(CXN)  # two against two
    standing.record([CXN], "rejection", "p2")
    assert standing.failing(CXN)


def test_standing_survives_reload(tmp_path: Path):
    path = tmp_path / "interview" / "standing.json"
    standing = Standing(path)
    standing.record([CXN, "np-bare"], "elaborated_yes", "p1")
    standing.record([CXN], "bare_yes", "p2")
    standing.record(["np-bare"], "rejection", "p3")
    again = Standing(path)
    for cxn in (CXN, "np-bare", "never-seen"):
        assert again.tally(cxn) == standing.tally(cxn)
        assert again.people(cxn) == standing.people(cxn)
        assert again.ready(cxn) == standing.ready(cxn)
        assert again.failing(cxn) == standing.failing(cxn)
    assert again.ready(CXN)
    assert again.failing("np-bare") is False  # one yes against one no


def counts(**given: int) -> dict[Grade, int]:
    """The four grade counts: zeros but ``given``."""
    assert set(given) <= set(GRADES)
    return {g: given.get(g, 0) for g in GRADES}


def test_the_rule_is_written_once_and_the_ledger_uses_it(tmp_path: Path):
    two = {"p1", "p2"}
    assert ready_counts(counts(elaborated_yes=1, bare_yes=1), two)
    assert not ready_counts(counts(elaborated_yes=1, bare_yes=1), {"p1"})
    assert not ready_counts(counts(bare_yes=2), two)
    assert not ready_counts(counts(elaborated_yes=2, rejection=1), two)
    assert not ready_counts(counts(elaborated_yes=2, correction=1), two)
    assert failing_counts(counts(rejection=1))
    assert failing_counts(counts(correction=1, rejection=1, bare_yes=1))
    assert not failing_counts(counts(correction=1, elaborated_yes=1))
    assert not failing_counts(counts())
    standing = ledger(tmp_path)
    standing.record([CXN], "elaborated_yes", "p1")
    standing.record([CXN], "bare_yes", "p2")
    standing.record([CXN], "rejection", "p3")
    for cxn in (CXN, "never-seen"):
        tally, people = standing.tally(cxn), standing.people(cxn)
        assert standing.ready(cxn) == ready_counts(tally, people)
        assert standing.failing(cxn) == failing_counts(tally)


def test_names_are_every_construction_the_ledger_holds(tmp_path: Path):
    path = tmp_path / "interview" / "standing.json"
    standing = Standing(path)
    assert standing.names() == set()
    standing.record([CXN, "np-bare"], "bare_yes", "p1")
    standing.record(["taught.other.t1#v1"], "rejection", "p2")
    held = {CXN, "np-bare", "taught.other.t1#v1"}
    assert standing.names() == held
    assert Standing(path).names() == held
    standing.names().add("never-seen")  # a copy: changing it changes nothing
    assert standing.names() == held


def test_every_record_is_written_and_leaves_no_temporary_file(tmp_path: Path):
    path = tmp_path / "interview" / "standing.json"
    standing = Standing(path)
    assert not path.exists()  # a missing file is an empty ledger, nothing written yet
    standing.record([CXN], "bare_yes", "p1")
    assert json.loads(path.read_text(encoding="utf-8"))
    assert sorted(os.listdir(path.parent)) == ["standing.json"]
    standing.record([CXN], "rejection", "p2")
    assert Standing(path).tally(CXN)["rejection"] == 1
    assert sorted(os.listdir(path.parent)) == ["standing.json"]


def test_a_failed_write_leaves_the_ledger_and_the_file_as_they_were(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    path = tmp_path / "standing.json"
    standing = Standing(path)
    standing.record([CXN], "bare_yes", "p1")
    before = path.read_text(encoding="utf-8")

    def refuse(*_: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", refuse)
    with pytest.raises(OSError, match="disk full"):
        standing.record([CXN], "rejection", "p2")
    assert path.read_text(encoding="utf-8") == before
    assert sorted(os.listdir(tmp_path)) == ["standing.json"]
    assert standing.tally(CXN)["rejection"] == 0


def entry(people: object = (), **counts: object) -> str:
    """A ledger file of one construction ``c``: zero counts but ``counts``, and ``people``."""
    tally = {"elaborated_yes": 0, "bare_yes": 0, "correction": 0, "rejection": 0}
    return json.dumps(
        {"constructions": {"c": {"tally": {**tally, **counts}, "people": people}}}
    )


def test_the_entry_helper_writes_a_ledger(tmp_path: Path):
    path = tmp_path / "standing.json"
    _ = path.write_text(entry(["p1", "p2"], elaborated_yes=1), encoding="utf-8")
    assert Standing(path).ready("c")


@pytest.mark.parametrize(
    "content",
    [
        "{not json",
        "[]",
        '{"constructions": []}',
        '{"constructions": {"c": []}}',
        '{"constructions": {"c": {"tally": {"elaborated_yes": 1}, "people": []}}}',
        entry(maybe=1),
        entry(elaborated_yes=-1),
        entry(elaborated_yes=True),
        entry(elaborated_yes=1.0),
        entry([1]),
        entry("p1"),
    ],
)
def test_a_corrupt_file_raises(tmp_path: Path, content: str):
    path = tmp_path / "standing.json"
    _ = path.write_text(content, encoding="utf-8")
    with pytest.raises(ValueError, match="standing"):
        _ = Standing(path)
    assert path.read_text(encoding="utf-8") == content  # never silently started over


def test_an_unknown_grade_is_refused(tmp_path: Path):
    standing = ledger(tmp_path)
    with pytest.raises(ValueError, match="grade"):
        standing.record([CXN], "maybe", "p1")  # pyright: ignore[reportArgumentType]
    assert standing.tally(CXN)["bare_yes"] == 0
