"""No stand-alone echo: the reading is carried in the next question (uptake), checked outright only when an agent or a
form on trial read it, and confirmed in one recap at the end of the session, which alone counts in a construction's
favour.

Every test runs without the engine, on the harness tests' fake reader and invented sentences (``test_harness``)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import override

import pytest

from construction_games.interview.grade import Standing
from construction_games.interview.harness import (
    Harness,
    HarnessError,
    Move,
    SessionGrammarChanged,
    reply_grades,
    wording_refused,
)
from construction_games.interview.log import Event, InputLog
from construction_games.interview.policy import (
    CLOSING_LINE,
    UNAVAILABLE_LINE,
    reflection,
)
from construction_games.interview.recap import (
    MAX_RECAPS,
    RECAP_CLOSING,
    RECAP_OPENING,
    RECAP_WHICH,
    layout,
    lines,
    recap_text,
    verdicts,
)
from construction_games.growth.batch import (
    _ungraded,  # pyright: ignore[reportPrivateUsage]
)
from construction_games.growth.replay import replay
from construction_games.interview.state import (
    Effect,
    Fill,
    Read,
    Receipt,
    Refused,
    SessionState,
    fold,
    identity,
    paired,
)
from tests.interview.test_harness import (
    BECAUSE,
    CORRECTION,
    FRAGILE,
    HOLD,
    MEANING,
    NO_SLOW,
    PERSON,
    SESSION,
    TOPIC,
    UNREAD,
    YES_ROLLUPS,
    FakeReader,
    Session,
    effect,
    read_of,
    reply,
    said_seq,
    unread,
)

NO_QUOTE = "No. Nobody owns it is not what I said."
YES_SLOW = "Yes. Decentralization is too slow."
#: the reader peels "No" off "No one …" as a reply token (``reader._reply``); here it opens the second sentence
NO_ONE_REASON = "Because of the handoffs. No one coordinates them."
THATS_RIGHT = "That's right. No one asked me before."
YES_NO_ONE = "Yes. No one asked me before."
#: a recap reply that quotes the meaning; its last sentence is unread under these tests' grammar, and a later head
#: (``LaterHead``) reads it as another position on decentralization
SLUGGISH = "No. Nobody owns it is not it. Decentralization is sluggish."
NO_SLUGGISH = "No. Decentralization is sluggish."
#: a filler sentence the grammar reads as nothing, then the reply
OKAY_NO = "Okay. No, decentralization is too costly."
#: a turn that is no reply but fills a position
ROLLUPS = "Rollups are the way forward."
#: what a page's per-line "not quite" sends for the line "too slow": the no first, then the line's words quoted whole;
#: with the person's own words after it, read into the line's key, it is a correction of that line
NOT_QUITE = "No, not “too slow”."
NOT_QUITE_BECAUSE = "No, not “too slow”. Decentralization is too costly."
OKAY_YES = "Okay. Yes."
#: a second reason, an example given after it, and a no that quotes the reason (``test_recap_layout_resumes_the_same``)
FEES = "The fees matter."
GAS = "Gas spikes, for example."
NO_FEES = "No. The fees is not it."


def _no_token() -> Read:
    return Read("No", (), "no", False)


#: the replies these tests give, beside the harness tests' table
REPLIES: dict[str, list[Read]] = {
    NO_QUOTE: [reply("no"), unread("Nobody owns it is not what I said.")],
    YES_SLOW: [
        reply("yes"),
        read_of(
            "Decentralization is too slow.",
            effect("hold", "decentralization", "too slow", YES_SLOW),
        ),
    ],
    NO_ONE_REASON: [
        read_of(
            "Because of the handoffs.",
            effect("ground", "decentralization", "handoffs", NO_ONE_REASON),
        ),
        _no_token(),
        unread("one coordinates them."),
    ],
    THATS_RIGHT: [unread("That's right."), _no_token(), unread("one asked me before.")],
    YES_NO_ONE: [reply("yes"), _no_token(), unread("one asked me before.")],
    SLUGGISH: [
        reply("no"),
        unread("Nobody owns it is not it."),
        unread("Decentralization is sluggish."),
    ],
    NO_SLUGGISH: [reply("no"), unread("Decentralization is sluggish.")],
    OKAY_NO: [
        unread("Okay."),
        _no_token(),
        read_of(
            "decentralization is too costly.",
            effect("hold", "decentralization", "too costly", OKAY_NO),
        ),
    ],
    OKAY_YES: [unread("Okay."), reply("yes")],
    ROLLUPS: [read_of(ROLLUPS, effect("hold", "rollups", "the way forward", ROLLUPS))],
    NOT_QUITE: [_no_token(), unread("not “too slow”.")],
    NOT_QUITE_BECAUSE: [
        _no_token(),
        unread("not “too slow”."),
        read_of(
            "Decentralization is too costly.",
            effect("hold", "decentralization", "too costly", NOT_QUITE_BECAUSE),
        ),
    ],
    FEES: [read_of(FEES, effect("ground", "decentralization", "the fees", FEES))],
    GAS: [read_of(GAS, effect("exemplify", "decentralization", "gas spikes", GAS))],
    NO_FEES: [reply("no"), unread("The fees is not it.")],
}


class LaterHead(FakeReader):
    """The harness tests' reader with one more form, under its own grammar hash: it reads the last sentence of
    ``SLUGGISH`` as a position on decentralization, and the meaning under another construction name (so a name taken
    from it would differ)."""

    grammar: str = "g-later"

    @override
    def read(self, text: str, asked: tuple[str, str] | None = None) -> list[Read]:
        self.calls.append((text, asked))
        return self.read_fn(text, asked)

    @override
    def read_fn(self, text: str, asked: tuple[str, str] | None) -> list[Read]:
        if text == SLUGGISH:
            sluggish = effect("hold", "decentralization", "sluggish", SLUGGISH)
            return [
                *REPLIES[SLUGGISH][:2],
                read_of("Decentralization is sluggish.", sluggish),
            ]
        if text == MEANING:
            other = Effect(
                "mean",
                "it",
                "nobody owns it",
                None,
                Receipt(("cxn.later.mean",), "g-later", (0, 1), None),
            )
            return [read_of(MEANING, other)]
        return super().read_fn(text, asked)


@pytest.fixture(autouse=True)
def replies(monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.interview import test_harness

    monkeypatch.setattr(test_harness, "TABLE", {**test_harness.TABLE, **REPLIES})


@pytest.fixture
def s(tmp_path: Path) -> Session:
    return Session(tmp_path)


def graded_events(s: Session) -> list[Event]:
    return [e for e in s.events() if e.kind == "graded"]


def credits(s: Session) -> list[tuple[str | None, tuple[str, ...] | None]]:
    return [(e.grade, e.constructions) for e in graded_events(s)]


def replayed(s: Session) -> SessionState:
    return fold(s.events(), s.reader.read_fn, TOPIC)


#: the three lines of the session ``to_the_recap`` runs: the meaning, a position on it and the position's reason
THREE = (
    ("meaning", TOPIC, 2, "nobody owns it", None),
    ("position", "decentralization", 4, "too slow", None),
    ("reason", "decentralization", 6, "handoffs", None),
)


def to_the_recap(s: Session) -> Move:
    """A session of four questions (the meaning, a position, its reason, the reason's example), every reading a seed
    form's, then the recap."""
    moves = [s.opened(), *s.exchange(MEANING, HOLD, BECAUSE, UNREAD)]
    assert [m.kind for m in moves] == ["ask"] * 4 + ["recap"]
    return moves[-1]


# -- no echo, and the reading carried in the next question ------------------------------------------------------------


def test_no_echo_after_a_fill(s: Session):
    moves = [s.opened(), *s.exchange(MEANING, HOLD, BECAUSE)]
    assert [m.kind for m in moves] == ["ask"] * 4
    assert not any(e.kind == "reflected" for e in s.events())


def test_a_question_carries_the_parents_exact_words(s: Session):
    # the meaning hangs under nothing: its question carries nothing
    assert s.opened() == Move("ask", "meaning", TOPIC)
    assert s.events()[-1].text is None and s.events()[-1].turn is None
    assert s.exchange(MEANING) == [
        Move("ask", "position", TOPIC, quote="nobody owns it")
    ]
    asked = s.events()[-1]
    assert (asked.kind, asked.state, asked.about, asked.text, asked.turn) == (
        "asked",
        "position",
        TOPIC,
        "nobody owns it",
        said_seq(s, MEANING),
    )
    assert s.exchange(HOLD) == [Move("ask", "reason", TOPIC, quote="too slow")]
    assert s.events()[-1].turn == said_seq(s, HOLD)


def test_a_wording_that_drops_or_alters_the_carried_words_is_refused():
    move = Move("ask", "reason", TOPIC, quote="too slow")
    for allowed in (
        "When you say “too slow”, why is that?",
        "Why is it too slow?",
        "too slow: why?",
    ):
        assert wording_refused(move, allowed) is None
    for wording in (
        "When you say it is slow, why is that?",
        "Why is it Too Slow?",
        "Why do you see it that way?",
        "Why is it too slower?",  # the words must stand whole: altered, not carried
        "Why is it ttoo slow?",
        "",
    ):
        assert wording_refused(move, wording) == Refused("quote_dropped")
    # a question that carries nothing may be worded freely; a line the harness gives is said exactly
    assert wording_refused(Move("ask", "meaning", TOPIC), "What is it to you?") is None
    check = Move("reflect", "meaning", TOPIC, reflection("nobody owns it"))
    assert wording_refused(check, reflection("nobody owns it")) is None
    assert wording_refused(check, "So nobody owns it?") == Refused("not_the_text")


def test_uptake_changes_no_status_and_logs_no_credit(s: Session):
    _ = s.opened()
    _ = s.exchange(
        MEANING, HOLD
    )  # HOLD answers the question that carried "nobody owns it"
    meaning = s.harness.state().current("meaning", TOPIC)
    assert meaning is not None and (meaning.status, meaning.replied) == (
        "proposed",
        None,
    )
    # a yes to a question is uptake too
    _ = s.exchange("yes")
    position = s.harness.state().current("position", TOPIC)
    assert position is not None and (position.status, position.replied) == (
        "proposed",
        None,
    )
    assert graded_events(s) == [] and not s.standing_path.exists()


def test_a_no_after_a_sentence_that_reads_as_something_else_is_not_a_reply(
    tmp_path: Path,
):
    """The reply is the first sentence the reader reads as a reply, after only wholly unread ones: a leading sentence
    that reads as anything else (here a reason) ends the search, so a later "No" ("No one …") rejects nothing."""
    s = Session(tmp_path / "carried")
    _ = s.opened()
    _ = s.exchange(MEANING, HOLD)  # the reason question carries "too slow"
    _ = s.exchange(NO_ONE_REASON)
    [slow] = s.harness.state().fills[("position", TOPIC)]
    assert (slow.text, slow.status, slow.replied) == ("too slow", "proposed", None)
    assert graded_events(s) == []
    checked = Session(tmp_path / "checked")
    _ = checked.opened()
    _ = checked.exchange(MEANING, FRAGILE)  # a check of the trial form's reading
    _ = checked.exchange(NO_ONE_REASON)
    [fragile] = checked.harness.state().fills[("position", TOPIC)]
    assert (fragile.status, fragile.replied) == ("proposed", None)
    assert graded_events(checked) == [] and not checked.standing_path.exists()


@pytest.mark.parametrize(
    ("answer", "grade", "status"),
    [
        (OKAY_NO, "correction", "withdrawn"),
        # "That's right." is no reply the grammar reads (the reply vocabulary is not built: NEEDS_CONTEXT), so it is
        # skipped like a filler and the "No" the reader peels off "No one …" is the reply
        (THATS_RIGHT, "rejection", "reopened"),
    ],
)
def test_a_reply_after_a_wholly_unread_sentence_is_the_reply(
    s: Session, answer: str, grade: str, status: str
):
    _ = s.opened()
    _ = s.exchange(MEANING, HOLD)  # the reason question carries "too slow"
    _ = s.exchange(answer)
    [slow] = [
        f for f in s.harness.state().fills[("position", TOPIC)] if f.text == "too slow"
    ]
    assert (slow.status, slow.replied) == (status, said_seq(s, answer))
    assert credits(s) == [(grade, ("cxn.test.hold",))]


def test_okay_then_yes_at_the_recap_is_a_yes(s: Session):
    _ = to_the_recap(s)
    assert s.exchange(OKAY_YES) == [Move("close", text=CLOSING_LINE)]
    assert [grade for grade, _ in credits(s)] == ["bare_yes"] * 3


@pytest.mark.parametrize(
    ("word", "grade", "status"),
    [("no", "rejection", "reopened"), (CORRECTION, "correction", "withdrawn")],
)
def test_a_no_to_a_carried_reading_rejects_and_debits_at_once(
    s: Session, word: str, grade: str, status: str
):
    _ = s.opened()
    _ = s.exchange(MEANING, HOLD)  # the reason question carries "too slow"
    _ = s.exchange(word)
    no = said_seq(s, word)
    [logged] = graded_events(s)
    assert (logged.grade, logged.constructions, logged.turn, logged.seq) == (
        grade,
        ("cxn.test.hold",),
        no,
        no + 1,
    )
    assert s.standing().tally("cxn.test.hold")[grade] == 1  # pyright: ignore[reportArgumentType]
    for state in (s.harness.state(), replayed(s)):
        [slow] = [f for f in state.fills[("position", TOPIC)] if f.text == "too slow"]
        assert (slow.status, slow.replied) == (status, no)
    if word == CORRECTION:
        costly = s.harness.state().current("position", TOPIC)
        assert costly is not None and (costly.text, costly.status) == (
            "too costly",
            "proposed",
        )


# -- checks ------------------------------------------------------------------------------------------------------------


def test_a_check_is_issued_for_an_agent_read_fill_and_a_trial_form_fill_only(
    tmp_path: Path,
):
    trial = Session(tmp_path / "trial")
    _ = trial.opened()
    _ = trial.exchange(MEANING)
    assert trial.exchange(FRAGILE) == [
        Move("reflect", "position", "decentralization", reflection("too fragile"))
    ]
    agent = Session(tmp_path / "agent")
    _ = agent.opened()
    _ = agent.harness.turn(UNREAD)
    _ = agent.harness.propose_fill("meaning", TOPIC, "mostly about trust", "model-a")
    assert agent.harness.next() == Move(
        "reflect", "meaning", TOPIC, reflection("mostly about trust")
    )
    # a seed form's reading, and a seed form's reading the agent also made word for word: no check
    seed = Session(tmp_path / "seed")
    _ = seed.opened()
    _ = seed.harness.turn(MEANING)
    added = seed.harness.propose_fill("meaning", TOPIC, "nobody owns it", "model-a")
    assert isinstance(added, Fill) and added.also_agent
    assert seed.harness.next().kind == "ask"
    _ = seed.exchange(HOLD, BECAUSE)
    assert not any(e.kind == "reflected" for e in seed.events())


def test_a_yes_to_a_check_confirms_and_credits_nothing(tmp_path: Path):
    s = Session(tmp_path / "yes")
    _ = s.opened()
    _ = s.exchange(MEANING, FRAGILE, "yes")
    fragile = s.harness.state().current("position", TOPIC)
    assert fragile is not None and (fragile.text, fragile.status) == (
        "too fragile",
        "confirmed",
    )
    assert credits(s) == [("bare_yes", ())]
    assert not s.standing_path.exists()
    # a no to a check counts against the form that read it
    refused = Session(tmp_path / "no")
    _ = refused.opened()
    _ = refused.exchange(MEANING, FRAGILE, "no")
    assert credits(refused) == [("rejection", ("cxn.test.trial",))]
    assert refused.standing().tally("cxn.test.trial")["rejection"] == 1


# -- the recap ---------------------------------------------------------------------------------------------------------


TREE: dict[str, list[Read]] = {
    "t-meaning": [read_of("t-meaning", effect("mean", TOPIC, "nobody owns it", "t"))],
    "t-two": [
        read_of(
            "t-two",
            effect("hold", "decentralization", "too slow", "t"),
            effect("ground", "decentralization", "handoffs", "t"),
        )
    ],
    "t-rollups": [
        read_of("t-rollups", effect("hold", "rollups", "the way forward", "t"))
    ],
    "t-more": [
        read_of(
            "t-more",
            effect("ground", "rollups", "the fees", "t"),
            effect("exemplify", "decentralization", "the queue", "t"),
            effect("ground", "bridges", "no owner", "t"),
            effect("hold", "decentralization", "too old", "t"),
        )
    ],
    "no": [reply("no")],
    "t-dead": [
        read_of("t-dead", effect("hold", "rollups", "a dead end", "t"), reply="no")
    ],
}


def _tree_read(text: str, asked: tuple[str, str] | None) -> list[Read]:
    del asked
    return list(TREE.get(text, [unread(text)]))


def test_the_recap_lists_every_live_fill_once_in_tree_order():
    """Every placed entry neither rejected (reopened) nor withdrawn, once, the meaning first and then each position
    with what hangs under it, whatever the order of arrival; an unattached entry (a reason on a subject nobody holds a
    view on) is not listed."""

    def ev(seq: int, kind: str, **fields: object) -> Event:
        return Event(kind, SESSION, PERSON, TOPIC, seq, **fields)  # pyright: ignore[reportArgumentType]

    events = [
        ev(1, "said", text="t-meaning"),
        ev(2, "said", text="t-two"),
        ev(3, "said", text="t-rollups"),
        ev(4, "said", text="t-more"),
        ev(5, "reflected", state="position", about="decentralization", text="too old", turn=4),
        ev(6, "said", text="no"),
        ev(7, "reflected", state="position", about="rollups", text="the way forward", turn=3),
        ev(8, "said", text="t-dead"),
    ]  # fmt: skip
    state = fold(events, _tree_read, TOPIC)
    assert [f.text for f in state.unattached] == ["no owner"]
    assert lines(state) == (
        ("meaning", TOPIC, 1, "nobody owns it", None),
        ("position", "decentralization", 2, "too slow", None),
        ("reason", "decentralization", 2, "handoffs", None),
        ("example", "decentralization", 4, "the queue", None),
        ("position", "rollups", 8, "a dead end", None),
        ("reason", "rollups", 4, "the fees", None),
    )
    assert recap_text(lines(state)) == "\n".join(
        [
            RECAP_OPENING,
            "- “nobody owns it”",
            "  - “too slow”",
            "    - “handoffs”",
            "      - “the queue”",
            "  - “a dead end”",
            "    - “the fees”",
            RECAP_CLOSING,
        ]
    )


LAYOUT: dict[str, list[Read]] = {
    "t-meaning": TREE["t-meaning"],
    "t-slow": [read_of("t-slow", effect("hold", "decentralization", "too slow", "t"))],
    "t-why1": [
        read_of("t-why1", effect("ground", "decentralization", "handoffs", "t"))
    ],
    "t-eg1": [
        read_of("t-eg1", effect("exemplify", "decentralization", "the queue", "t"))
    ],
    "t-why2": [
        read_of("t-why2", effect("ground", "decentralization", "the fees", "t"))
    ],
    "t-eg2": [
        read_of("t-eg2", effect("exemplify", "decentralization", "gas spikes", "t"))
    ],
    "t-rollups": [
        read_of(
            "t-rollups",
            effect("hold", "rollups", "the way forward", "t"),
            effect("ground", "rollups", "cheap", "t"),
        )
    ],
    "no": [reply("no")],
}


def test_the_recap_puts_an_example_under_its_own_reason_and_an_orphan_at_the_top():
    """An example is keyed by its subject, shared by every reason on it: it is listed under the reason that was the
    latest given when the example came. A reason whose position was rejected (its key still live, the position not
    listed) is listed at the top level, not under the position before it."""

    def ev(seq: int, kind: str, **fields: object) -> Event:
        return Event(kind, SESSION, PERSON, TOPIC, seq, **fields)  # pyright: ignore[reportArgumentType]

    texts = ("t-meaning", "t-slow", "t-why1", "t-eg1", "t-why2", "t-eg2", "t-rollups")
    events = [ev(seq, "said", text=text) for seq, text in enumerate(texts, start=1)]
    events += [
        ev(8, "reflected", state="position", about="rollups", text="the way forward", turn=7),
        ev(9, "said", text="no"),
    ]  # fmt: skip
    state = fold(
        events, lambda text, _asked: list(LAYOUT.get(text, [unread(text)])), TOPIC
    )
    listed = lines(state)
    assert [line[3] for line in listed] == [
        "nobody owns it",
        "too slow",
        "handoffs",
        "the queue",
        "the fees",
        "gas spikes",
        "cheap",
    ]
    assert recap_text(listed).splitlines()[1:-1] == [
        "- “nobody owns it”",
        "  - “too slow”",
        "    - “handoffs”",
        "      - “the queue”",
        "    - “the fees”",
        "      - “gas spikes”",
        "- “cheap”",
    ]


def test_an_example_whose_own_reason_is_not_listed_is_at_the_top_level_at_the_end():
    """The own reason of "gas spikes" is "the fees" (the latest reason given in or before its turn), rejected by a
    check's no; "handoffs", an earlier reason on the same subject, is listed. The example is never put under it: it is
    a top-level row after every other line, so the next position's rows do not look like its children."""

    def ev(seq: int, kind: str, **fields: object) -> Event:
        return Event(kind, SESSION, PERSON, TOPIC, seq, **fields)  # pyright: ignore[reportArgumentType]

    texts = ("t-meaning", "t-slow", "t-why1", "t-eg1", "t-why2", "t-eg2")
    events = [ev(seq, "said", text=text) for seq, text in enumerate(texts, start=1)]
    events += [
        ev(7, "reflected", state="reason", about="decentralization", text="the fees", turn=5),
        ev(8, "said", text="no"),
        ev(9, "said", text="t-rollups"),
    ]  # fmt: skip
    state = fold(
        events, lambda text, _asked: list(LAYOUT.get(text, [unread(text)])), TOPIC
    )
    listed = lines(state)
    assert [line[3] for line in listed] == [
        "nobody owns it",
        "too slow",
        "handoffs",
        "the queue",
        "the way forward",
        "cheap",
        "gas spikes",
    ]
    assert recap_text(listed, depths=layout(state, listed)).splitlines()[1:-1] == [
        "- “nobody owns it”",
        "  - “too slow”",
        "    - “handoffs”",
        "      - “the queue”",
        "  - “the way forward”",
        "    - “cheap”",
        "- “gas spikes”",
    ]


def test_a_recap_with_an_orphaned_example_resumes_with_the_same_text(tmp_path: Path):
    """The second recap, after the example's own reason was rejected at the first, lists the example at the top level;
    a resumed harness gives that recap again with the same text."""
    s = Session(tmp_path, budget=5)
    moves = [s.opened(), *s.exchange(MEANING, HOLD, BECAUSE, FEES, GAS)]
    first = moves[-1]
    assert first.kind == "recap" and first.text is not None
    assert (
        "      - “gas spikes”" in first.text.splitlines()
    )  # under its own reason, "the fees"
    [second] = s.exchange(NO_FEES)
    assert second.text is not None
    assert second.text.splitlines()[1:-1] == [
        "- “nobody owns it”",
        "  - “too slow”",
        "    - “handoffs”",
        "- “gas spikes”",
    ]
    resumed = s.new_harness(budget=5)
    _ = resumed.start()
    assert resumed.next() == second


def test_a_bare_yes_at_the_recap_credits_every_construction_read_line_once(s: Session):
    recap = to_the_recap(s)
    assert recap == Move("recap", text=recap_text(THREE), lines=THREE)
    [event] = [e for e in s.events() if e.kind == "recap"]
    assert event.lines == THREE and event.text is None
    assert (
        event.grammar == "g-fake"
    )  # the grammar the recap was put under (a resume under another one stops)
    assert s.exchange("yes") == [Move("close", text=CLOSING_LINE)]
    yes = said_seq(s, "yes")
    # what the reply answered is recorded when it is given (line, grade, names), then one grade per line
    [record] = [e for e in s.events() if e.kind == "answered"]
    assert (record.seq, record.turn, record.reply, record.text) == (
        yes + 1,
        yes,
        "yes",
        None,
    )
    assert record.answers == (
        (0, "bare_yes", ("cxn.test.mean",)),
        (1, "bare_yes", ("cxn.test.hold",)),
        (2, "bare_yes", ("cxn.test.ground",)),
    )
    assert credits(s) == [
        ("bare_yes", ("cxn.test.mean",)),
        ("bare_yes", ("cxn.test.hold",)),
        ("bare_yes", ("cxn.test.ground",)),
    ]
    assert [(e.turn, e.seq) for e in graded_events(s)] == [
        (yes, yes + 2),
        (yes, yes + 3),
        (yes, yes + 4),
    ]
    for name in ("cxn.test.mean", "cxn.test.hold", "cxn.test.ground"):
        assert s.standing().tally(name)["bare_yes"] == 1
        assert s.standing().people(name) == {PERSON}
    for state in (s.harness.state(), replayed(s)):
        assert [f.status for f in state.fills[("meaning", TOPIC)]] == ["confirmed"]
        assert [f.status for f in state.fills[("position", TOPIC)]] == ["confirmed"]
        assert [f.status for f in state.fills[("reason", TOPIC)]] == ["confirmed"]
    assert [e.kind for e in s.events()].count("closed") == 1


def test_an_agent_read_line_confirmed_at_the_recap_credits_no_construction(s: Session):
    _ = s.opened()
    _ = s.harness.turn(UNREAD)
    _ = s.harness.propose_fill("meaning", TOPIC, "mostly about trust", "model-a")
    assert s.harness.next().kind == "reflect"
    # the check is answered with no reply: the agent's reading stays proposed until the recap
    moves = s.exchange(UNREAD, UNREAD, UNREAD)
    assert [m.kind for m in moves] == ["ask", "ask", "recap"]
    assert moves[-1].lines == (("meaning", TOPIC, 2, "mostly about trust", None),)
    _ = s.exchange("yes")
    assert credits(s) == [("bare_yes", ())]
    entry = s.harness.state().current("meaning", TOPIC)
    assert entry is not None and (entry.source, entry.status) == ("agent", "confirmed")
    assert not s.standing_path.exists()


def test_a_yes_with_more_is_elaborated_for_the_lines_the_added_words_hang_under(
    tmp_path: Path,
):
    """A position added at the recap hangs under the meaning: the meaning's line is elaborated, the others bare. A
    reading that only says a line's words again adds nothing."""
    more = Session(tmp_path / "more")
    _ = to_the_recap(more)
    _ = more.exchange(YES_ROLLUPS)
    assert credits(more) == [
        ("elaborated_yes", ("cxn.test.mean",)),
        ("bare_yes", ("cxn.test.hold",)),
        ("bare_yes", ("cxn.test.ground",)),
    ]
    rollups = more.harness.state().current("position", "rollups")
    assert rollups is not None and rollups.status == "proposed"
    again = Session(tmp_path / "again")
    _ = to_the_recap(again)
    _ = again.exchange(YES_SLOW)
    assert [grade for grade, _ in credits(again)] == ["bare_yes"] * 3


def test_a_correction_at_the_recap_corrects_that_line_and_a_second_recap_confirms_the_rest(
    s: Session,
):
    _ = to_the_recap(s)
    [second] = s.exchange(CORRECTION)
    no = said_seq(s, CORRECTION)
    # the corrected line is graded against at once, and nothing else is confirmed
    assert credits(s) == [("correction", ("cxn.test.hold",))]
    state = s.harness.state()
    assert [(f.text, f.status) for f in state.fills[("position", TOPIC)]] == [
        ("too slow", "withdrawn"),
        ("too costly", "proposed"),
    ]
    assert [f.status for f in state.fills[("meaning", TOPIC)]] == ["proposed"]
    # the second recap lists the lines again without it, the correction in its place
    assert second.kind == "recap" and second.lines == (
        THREE[0],
        ("position", "decentralization", no, "too costly", None),
        THREE[2],
    )
    assert s.exchange("yes") == [Move("close", text=CLOSING_LINE)]
    assert credits(s)[1:] == [
        ("bare_yes", ("cxn.test.mean",)),
        ("bare_yes", ("cxn.test.hold",)),
        ("bare_yes", ("cxn.test.ground",)),
    ]
    tally = s.standing().tally("cxn.test.hold")
    assert (tally["correction"], tally["bare_yes"]) == (1, 1)
    assert s.harness.state() == replayed(s)


def test_a_no_that_quotes_a_line_rejects_it(s: Session):
    _ = to_the_recap(s)
    [second] = s.exchange(NO_QUOTE)
    assert credits(s) == [("rejection", ("cxn.test.mean",))]
    meaning = s.harness.state().current("meaning", TOPIC)
    assert meaning is not None and meaning.status == "reopened"
    assert second.lines == THREE[1:]


def test_recaps_are_bounded(s: Session):
    _ = to_the_recap(s)
    moves = s.exchange(CORRECTION, NO_SLOW, CORRECTION)
    assert [m.kind for m in moves] == ["recap", "recap", "close"]
    assert [e.kind for e in s.events()].count("recap") == MAX_RECAPS == 3
    assert credits(s) == [("correction", ("cxn.test.hold",))] * 3
    assert s.exchange("yes") == [Move("close", text=CLOSING_LINE)]
    assert len(graded_events(s)) == 3


def test_a_no_that_names_no_line_asks_which_one_until_the_bound(s: Session):
    """A bare no (or a no that names no line) gives a recap that asks which line is wrong and lists the lines again; at
    the bound of three recaps the session closes with nothing confirmed. A resumed session asks the same way."""
    _ = to_the_recap(s)
    [second] = s.exchange("no")
    assert second == Move("recap", text=recap_text(THREE, which=True), lines=THREE)
    assert second.text is not None and second.text.startswith(RECAP_WHICH)
    resumed = s.new_harness()
    _ = resumed.start()
    assert resumed.next() == second
    _ = resumed.turn(NO_SLUGGISH)  # a no with words that name no line
    third = resumed.next()
    assert third.kind == "recap" and third.text == recap_text(THREE, which=True)
    _ = resumed.turn("no")
    assert resumed.next() == Move("close", text=CLOSING_LINE)
    assert graded_events(s) == [] and not s.standing_path.exists()
    assert [(e.reply, e.answers) for e in s.events() if e.kind == "answered"] == [
        ("no", ()),
    ] * 3


def test_a_no_one_opener_at_the_recap_asks_which_line(s: Session):
    """Without a reply vocabulary (NEEDS_CONTEXT), "That's right. No one asked me before." is read as a no that names
    no line: the recap asks which line is wrong."""
    _ = to_the_recap(s)
    [again] = s.exchange(THATS_RIGHT)
    assert again.kind == "recap" and again.text is not None
    assert again.text.startswith(RECAP_WHICH)
    assert graded_events(s) == []


def test_a_turn_that_is_no_reply_gets_the_recap_again(s: Session):
    """ "Yeah" is no reply the grammar reads (ledger K12): the turn is read like any other and the recap is given again,
    listing the lines as they now stand, its closing line asking for a yes; then a "yes" confirms every line and
    credits each once. Live, replay and resume agree at every turn."""
    first = to_the_recap(s)
    moves: list[Move] = []
    for text in ("Yeah", "yes"):
        moves += s.exchange(text)
        assert s.harness.state() == replayed(s)
        resumed = s.new_harness()
        _ = resumed.start()
        assert resumed.state() == s.harness.state()
    assert moves == [first, Move("close", text=CLOSING_LINE)]
    assert first.text is not None and first.text.endswith(RECAP_CLOSING)
    assert [(e.reply, e.answers) for e in s.events() if e.kind == "answered"][0] == (
        None,
        (),
    )
    assert credits(s) == [
        ("bare_yes", ("cxn.test.mean",)),
        ("bare_yes", ("cxn.test.hold",)),
        ("bare_yes", ("cxn.test.ground",)),
    ]
    assert {f.status for fills in s.harness.state().fills.values() for f in fills} == {
        "confirmed"
    }


def test_a_non_reply_is_read_like_any_turn_and_the_next_recap_lists_what_it_filled(
    s: Session,
):
    """A non-reply at the recap that fills something: what it filled is added, and the recap given again lists it."""
    _ = to_the_recap(s)
    [again] = s.exchange(ROLLUPS)
    assert again.kind == "recap" and again.lines[: len(THREE)] == THREE
    rollups = ("position", "rollups", said_seq(s, ROLLUPS), "the way forward", None)
    assert rollups in again.lines
    assert graded_events(s) == []


@pytest.mark.parametrize(
    ("sent", "grade", "status"),
    [
        (NOT_QUITE, "rejection", "reopened"),
        (NOT_QUITE_BECAUSE, "correction", "withdrawn"),
    ],
)
def test_the_words_a_page_sends_for_a_line_that_is_not_quite_right(
    s: Session, sent: str, grade: str, status: str
):
    """A per-line "not quite" is read as such only in the grammar's words: a no first, then the line's words quoted
    whole. It rejects that line and no other; the person's words after it, read into the line's key, correct it."""
    _ = to_the_recap(s)
    [again] = s.exchange(sent)
    assert again.kind == "recap"
    assert credits(s) == [(grade, ("cxn.test.hold",))]
    [slow] = [
        f for f in s.harness.state().fills[("position", TOPIC)] if f.text == "too slow"
    ]
    assert slow.status == status
    assert [f.status for f in s.harness.state().fills[("meaning", TOPIC)]] == [
        "proposed"
    ]


def test_three_non_replies_at_the_recap_close_with_nothing_confirmed(s: Session):
    _ = to_the_recap(s)
    moves = s.exchange(UNREAD, "Yeah", "Hmm")
    assert [m.kind for m in moves] == ["recap", "recap", "close"]
    assert [e.kind for e in s.events()].count("recap") == MAX_RECAPS
    assert [e.kind for e in s.events()].count("closed") == 1
    assert graded_events(s) == [] and not s.standing_path.exists()
    for state in (s.harness.state(), replayed(s)):
        assert {f.status for fills in state.fills.values() for f in fills} == {
            "proposed"
        }
    resumed = s.new_harness()
    _ = resumed.start()
    assert resumed.state() == s.harness.state()
    assert resumed.next() == Move("close", text=CLOSING_LINE)


def test_an_abandoned_session_credits_nothing(tmp_path: Path):
    """The recap was given and never answered; or a check was confirmed and the session ended before its recap; or
    the turns after the recap could not be read: no construction is credited, and only a real close is logged."""
    s = Session(tmp_path / "abandoned")
    _ = s.opened()
    _ = s.exchange(
        MEANING, FRAGILE, "yes"
    )  # the trial form's reading confirmed at its check
    assert credits(s) == [("bare_yes", ())]
    _ = s.exchange(UNREAD, UNREAD)
    assert s.events()[-1].kind == "recap"
    assert not s.standing_path.exists()
    s.reader.fail = True
    moves = s.exchange("yes", "yes", "yes")
    assert moves[-1] == Move("close", text=UNAVAILABLE_LINE)
    assert not any(e.kind == "closed" for e in s.events())
    assert credits(s) == [("bare_yes", ())]
    assert not s.standing_path.exists()


def test_a_reply_to_a_recap_in_a_failed_turn_answers_nothing(s: Session):
    _ = to_the_recap(s)
    s.reader.fail = True
    _ = s.exchange("yes")
    s.reader.fail = False
    pending = paired(s.events())[1]
    assert pending is not None and pending.kind == "recap"
    assert graded_events(s) == []
    assert s.exchange("yes") == [Move("close", text=CLOSING_LINE)]
    second = [e.seq for e in s.events() if e.kind == "said" and e.text == "yes"][-1]
    assert [e.turn for e in graded_events(s)] == [second] * 3
    for state in (s.harness.state(), replayed(s)):
        [meaning] = state.fills[("meaning", TOPIC)]
        assert (meaning.status, meaning.replied) == ("confirmed", second)


def test_resuming_reissues_a_pending_recap(s: Session):
    recap = to_the_recap(s)
    logged = s.events()
    resumed = s.new_harness()
    _ = resumed.start()
    assert resumed.next() == recap
    assert s.events() == logged
    _ = resumed.turn("yes")
    assert len(graded_events(s)) == 3
    assert resumed.next() == Move("close", text=CLOSING_LINE)


class GradeFails(InputLog):
    """An input log whose ``graded`` appends after the first ``allowed`` raise ``OSError``, ``refuse`` times."""

    def __init__(self, path: Path, allowed: int) -> None:
        super().__init__(path)
        self.allowed: int = allowed
        self.refuse: int = 1
        self.grades: int = 0

    @override
    def append(self, event: Event) -> None:
        if event.kind == "graded":
            self.grades += 1
            if self.grades > self.allowed and self.refuse > 0:
                self.refuse -= 1
                raise OSError("the log could not be written")
        super().append(event)


def _on(s: Session, log: InputLog, reader: FakeReader | None = None) -> Harness:
    return Harness(
        PERSON,
        TOPIC,
        reader or s.reader,  # pyright: ignore[reportArgumentType]
        log,
        Standing(s.standing_path),
        session=SESSION,
    )


class SameHashOtherNames(LaterHead):
    """``LaterHead``'s reads under the session's grammar hash: a resume under it is allowed (``session_grammar``), and
    whatever it would name the meaning by (``cxn.later.mean``) shows whether a grade was taken from the record or read
    again."""

    grammar: str = FakeReader.grammar


def test_a_resume_completes_the_grades_of_a_recap_reply_from_its_record(s: Session):
    """The process wrote the reply's record but only the first of its three grades: the session's resume logs the
    other two from the record (lines, grades and names as given), after it, in line order, never from the resuming
    reader's reading (here one that would name other constructions), and logs nothing twice."""
    _ = to_the_recap(s)
    harness = _on(s, GradeFails(s.log.path, allowed=1))
    _ = harness.start()
    assert harness.next().kind == "recap"  # given again: nothing appended
    with pytest.raises(OSError):
        _ = harness.turn("yes")
    assert len(graded_events(s)) == 1
    later = _on(s, s.log, SameHashOtherNames())
    _ = later.start()
    yes = said_seq(s, "yes")
    assert credits(s) == [
        (
            "bare_yes",
            ("cxn.test.mean",),
        ),  # LaterHead reads the meaning as cxn.later.mean: the record decides
        ("bare_yes", ("cxn.test.hold",)),
        ("bare_yes", ("cxn.test.ground",)),
    ]
    assert [(e.turn, e.seq) for e in graded_events(s)] == [
        (yes, yes + 2),
        (yes, yes + 3),
        (yes, yes + 4),
    ]
    _ = s.new_harness().start()
    assert len(graded_events(s)) == 3


def test_a_resume_adds_nothing_to_a_recap_reply_with_grades_but_no_record(s: Session):
    """A log written before replies were recorded can end in a recap reply that has grades and no record: a resume
    appends nothing (no grade recomputed under its reader, no record behind the grades), the fold applies nothing to
    that reply, and the batch counts it as ungraded, with every listed line's names."""
    _ = to_the_recap(s)
    yes = max(e.seq for e in s.events()) + 1
    s.log.append(Event("said", SESSION, PERSON, TOPIC, yes, text="yes"))
    s.log.append(
        Event(
            "graded",
            SESSION,
            PERSON,
            TOPIC,
            yes + 1,
            turn=yes,
            grade="bare_yes",
            constructions=("cxn.test.mean",),
            grammar="g-fake",
        )
    )
    logged = s.events()
    resumed = s.new_harness()
    _ = resumed.start()
    assert s.events() == logged
    assert {f.status for fills in resumed.state().fills.values() for f in fills} == {
        "proposed"
    }
    assert _ungraded({SESSION: replay(s.events(), s.reader.read_fn)}) == (
        1,
        {"cxn.test.mean", "cxn.test.hold", "cxn.test.ground"},
    )


def _cut_after_a_reply(s: Session, cut: str) -> str:
    """A session whose process stopped right after the person's reply was logged: to a recap, a check, or a question
    that carried a reading. Returns the reply."""
    if cut == "recap":
        _ = to_the_recap(s)
    elif cut == "check":
        _ = s.opened()
        _ = s.exchange(MEANING, FRAGILE)
    else:
        _ = s.opened()
        _ = s.exchange(MEANING)
    pending = s.events()[-1]
    assert (pending.kind, pending.grammar) == (
        {"recap": "recap", "check": "reflected", "carried": "asked"}[cut],
        "g-fake",
    )
    text = "no" if cut == "carried" else "yes"
    seq = max(e.seq for e in s.events()) + 1
    s.log.append(Event("said", SESSION, PERSON, TOPIC, seq, text=text))
    return text


def _refused_under_another_grammar(s: Session, text: str) -> None:
    """Under another grammar the session is not continued, and nothing is read or logged: ``start()`` raises (each time
    a harness tries), and so does a ``turn()`` given with no ``start()``; the harness then gives the unavailable close
    (never "send that again"), logs nothing, and refuses any later turn or fill."""
    logged = s.log.path.read_bytes()
    for begin in ("start", "start", "turn"):
        head = LaterHead()
        later = _on(s, s.log, head)
        with pytest.raises(SessionGrammarChanged) as raised:
            _ = later.start() if begin == "start" else later.turn(text)
        assert str(raised.value) == str(
            SessionGrammarChanged()
        )  # a fixed message: no words of the session
        assert head.calls == []
        assert later.next() == Move("close", text=UNAVAILABLE_LINE)
        with pytest.raises(HarnessError):
            _ = later.turn(text)
        with pytest.raises(HarnessError):
            _ = later.propose_fill("meaning", TOPIC, text, "model-a")
        assert s.log.path.read_bytes() == logged


@pytest.mark.parametrize("cut", ["recap", "check", "carried"])
def test_a_session_cut_off_after_a_reply_is_not_continued_under_another_grammar(
    tmp_path: Path, cut: str
):
    """A session lives under the grammar it was started under (its first move's): a reply the process stopped before
    deciding, to a recap, a check or a carried reading, is never decided under another grammar, nor is the reply sent
    again; a resume under the session's grammar completes it."""
    s = Session(tmp_path)
    text = _cut_after_a_reply(s, cut)
    _refused_under_another_grammar(s, text)
    same = s.new_harness()
    _ = same.start()
    assert len(graded_events(s)) == {"recap": 3, "check": 1, "carried": 1}[cut]


@pytest.mark.parametrize("left", ["recap", "check", "closed", "closed first"])
def test_a_move_is_never_given_again_under_another_grammar(tmp_path: Path, left: str):
    """A session left at an unanswered recap or check, or after its close, is not given that move again under another
    grammar (its reply would be decided there): nothing is reissued and nothing logged. Under its own grammar it is.
    A close that is the session's first move (nothing to ask) names the grammar too."""
    s = Session(tmp_path, budget=0 if left == "closed first" else 4)
    if left == "check":
        _ = s.opened()
        last = s.exchange(MEANING, FRAGILE)[-1]
    elif left == "closed first":
        last = s.opened()
        assert [(e.kind, e.grammar) for e in s.events()] == [("closed", "g-fake")]
    else:
        last = to_the_recap(s)
        if left == "closed":
            [last] = s.exchange("yes")
    _refused_under_another_grammar(s, "yes")
    same = s.new_harness()
    _ = same.start()
    assert same.next() == last


def test_a_log_whose_moves_carry_no_grammar_is_resumed_as_before(tmp_path: Path):
    """A log written before moves carried their grammar names no grammar for its session: a resume under any grammar
    goes on as it did."""
    s = Session(tmp_path)
    _ = _cut_after_a_reply(s, "recap")
    old = InputLog(tmp_path / "old.jsonl")
    for event in s.events():
        old.append(replace(event, grammar=None))
    resumed = _on(s, old, LaterHead())
    _ = resumed.start()
    assert [e.kind for e in old.events()].count("graded") == 3


def test_a_record_with_no_grade_written_leaves_the_turn_failed(s: Session):
    """The record was written and its first grade could not be: the turn is marked failed, so it answers nothing (the
    record is ignored, live and on replay) and the person's reply sent again answers the recap."""
    _ = to_the_recap(s)
    harness = _on(s, GradeFails(s.log.path, allowed=0))
    _ = harness.start()
    _ = harness.next()
    with pytest.raises(OSError):
        _ = harness.turn("yes")
    assert [e.kind for e in s.events()][-3:] == ["said", "answered", "failed"]
    assert harness.next().kind == "failed"
    for state in (harness.state(), replayed(s)):
        assert {f.status for fills in state.fills.values() for f in fills} == {
            "proposed"
        }
    _ = harness.turn("yes")
    assert harness.next() == Move("close", text=CLOSING_LINE)
    second = [e.seq for e in s.events() if e.kind == "said" and e.text == "yes"][-1]
    assert [e.turn for e in graded_events(s)] == [second] * 3
    assert replayed(s) == harness.state()


def test_what_a_recap_reply_answered_is_never_recomputed(s: Session):
    """The review's probe: live, the reply quotes the meaning and nothing else names a line, so only the meaning is
    rejected. A later head reads its last sentence as another position on decentralization, which would name the
    position's line. Replayed under that head (a batch's) the same lines are answered and nothing is ungraded; a
    resume is under the session's grammar only (a resume under that head raises), and live, replay and resume agree on
    every recap line."""
    _ = to_the_recap(s)
    assert s.exchange(SLUGGISH) == [
        Move("recap", text=recap_text(THREE[1:]), lines=THREE[1:])
    ]
    assert credits(s) == [("rejection", ("cxn.test.mean",))]
    later = LaterHead()
    head = replay(s.events(), later.read_fn)
    with pytest.raises(SessionGrammarChanged):
        _ = _on(s, s.log, later).start()
    resumed = _on(s, s.log, SameHashOtherNames())
    _ = resumed.start()
    assert resumed.state() == head.state

    def statuses(found: SessionState) -> list[str]:
        held = {identity(f): f for fills in found.fills.values() for f in fills}
        return [held[i].status for i in (_line_identity(line) for line in THREE)]

    assert statuses(s.harness.state()) == ["reopened", "proposed", "proposed"]
    assert (
        statuses(head.state) == statuses(resumed.state()) == statuses(s.harness.state())
    )
    # the later head's own reading of the reply is an ordinary new entry beside them
    assert [f.text for f in head.state.fills[("position", TOPIC)]] == [
        "too slow",
        "sluggish",
    ]
    assert _ungraded({SESSION: head}) == (0, set())
    assert _ungraded({SESSION: replay(s.events(), s.reader.read_fn)}) == (0, set())


def _line_identity(
    line: tuple[str, str, int, str, str | None],
) -> tuple[str, str, int, str, str | None]:
    state, about, turn, words, _ = line
    return (state, TOPIC if state == "meaning" else about, turn, words, None)


def test_a_yes_whose_later_sentence_opens_with_no_is_a_yes(s: Session):
    """The first sentence is the reply: "Yes. No one asked me before." confirms every line (bare: the unread words
    hang under none of them)."""
    _ = to_the_recap(s)
    assert s.exchange(YES_NO_ONE) == [Move("close", text=CLOSING_LINE)]
    assert credits(s) == [
        ("bare_yes", ("cxn.test.mean",)),
        ("bare_yes", ("cxn.test.hold",)),
        ("bare_yes", ("cxn.test.ground",)),
    ]


def test_live_and_replay_agree(s: Session):
    """Uptake, a no to a carried reading, a check, the recap's correction and the second recap: the live harness, a
    replay of its log and a harness resumed from it hold the same state at every turn."""
    _ = s.opened()
    script = (MEANING, HOLD, CORRECTION, FRAGILE, "yes", NO_QUOTE, "yes")
    moves: list[Move] = []
    for text in script:
        moves += s.exchange(text)
        assert s.harness.state() == replayed(s)
        resumed = s.new_harness()
        _ = resumed.start()
        assert resumed.state() == s.harness.state()
    assert [m.kind for m in moves] == [
        *["ask"] * 3,
        "reflect",
        "recap",
        "recap",
        "close",
    ]
    assert credits(s) == [
        (
            "correction",
            ("cxn.test.hold",),
        ),  # the carried "too slow", corrected in the flow
        ("bare_yes", ()),  # the trial form's reading, confirmed at its check
        ("rejection", ("cxn.test.mean",)),  # the quoted meaning, at the first recap
        ("bare_yes", ("cxn.test.hold",)),  # "too costly", at the second
        ("bare_yes", ("cxn.test.trial",)),  # "too fragile", at the second
    ]


def test_reply_grades_names_what_a_turn_answers(s: Session):
    """``reply_grades`` gives nothing for uptake, the names behind the carried entry for a no to it, and one grade
    per line for a reply to the recap."""
    _ = s.opened()
    _ = s.exchange(MEANING)
    before = s.events()
    assert reply_grades(before, HOLD, s.reader.read_fn, TOPIC) == []
    assert reply_grades(before, "no", s.reader.read_fn, TOPIC) == [
        (("cxn.test.mean",), "rejection")
    ]


def test_reply_grades_leaves_a_recap_reply_to_its_record(s: Session):
    """A recap reply's grades come from its ``answered`` record (``Harness._grade``), never from a fresh reading."""
    _ = to_the_recap(s)
    assert reply_grades(s.events(), "yes", s.reader.read_fn, TOPIC) == []


def test_the_first_of_two_records_for_one_turn_is_the_record(s: Session):
    """A malformed log with two ``answered`` records for one recap reply: the first is the record for the fold, the
    batch's count and a resume alike."""
    _ = to_the_recap(s)
    yes = max(e.seq for e in s.events()) + 1

    def ev(seq: int, kind: str, **fields: object) -> Event:
        return Event(kind, SESSION, PERSON, TOPIC, seq, **fields)  # pyright: ignore[reportArgumentType]

    s.log.append(ev(yes, "said", text="yes"))
    s.log.append(ev(yes + 1, "answered", turn=yes, reply="no", answers=((0, "rejection", ("cxn.test.mean",)),)))  # fmt: skip
    bare = tuple((at, "bare_yes", ()) for at in range(3))
    s.log.append(ev(yes + 2, "answered", turn=yes, reply="yes", answers=bare))
    s.log.append(ev(yes + 3, "graded", turn=yes, grade="rejection", constructions=("cxn.test.mean",), grammar="g-fake"))  # fmt: skip
    state = replayed(s)
    assert [state.fills[key][0].status for key in state.fills] == [
        "reopened",
        "proposed",
        "proposed",
    ]
    assert _ungraded({SESSION: replay(s.events(), s.reader.read_fn)}) == (0, set())
    logged = s.events()
    resumed = s.new_harness()
    _ = resumed.start()
    assert (
        s.events() == logged
    )  # the first record's one answer has its grade: nothing to add


def test_the_recap_closing_line_invites_a_yes():
    """One sentence that asks for the words the grammar reads: a yes, or which part is not right."""
    assert RECAP_CLOSING.count(".") + RECAP_CLOSING.count("?") == 1
    assert "say yes" in RECAP_CLOSING and "which part" in RECAP_CLOSING


def test_verdicts_follow_the_reply():
    three = THREE
    assert verdicts(three, [reply("yes")], "yes", TOPIC) == tuple(
        (line, "bare_yes") for line in three
    )
    assert verdicts(three, [reply("no")], "no", TOPIC) == ()
    assert verdicts(three, [unread("hmm")], "hmm", TOPIC) == ()


# -- the log -----------------------------------------------------------------------------------------------------------


def test_a_recap_event_and_a_carried_question_round_trip(tmp_path: Path):
    log = InputLog(tmp_path / "log.jsonl")
    recap = Event("recap", SESSION, PERSON, TOPIC, 3, lines=THREE)
    asked = Event(
        "asked",
        SESSION,
        PERSON,
        TOPIC,
        4,
        state="reason",
        about=TOPIC,
        text="too slow",
        turn=2,
    )
    answered = Event(
        "answered",
        SESSION,
        PERSON,
        TOPIC,
        6,
        turn=5,
        reply="no",
        answers=((1, "correction", ("cxn.test.hold",)), (2, "rejection", ())),
    )
    for event in (recap, asked, answered):
        log.append(event)
    assert log.events() == [recap, asked, answered]
