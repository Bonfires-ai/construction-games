"""The harness an interviewing agent talks to: the only way the agent reaches a session's state graph.

The interview explores; it does not verify. The grammar's forms and the agent read each turn silently, and no reading
is ever put back to the person for confirmation before the end: the one member check is the recap. The agent
understands talk the grammar cannot read yet, but it never writes the state itself. Per person turn:

1. ``turn(text)`` appends the ``said`` event to the input log before anything is read, folds the whole session
   (``state.fold``) and, when the turn answers a move that put something to the person (``state.put``: the reading a
   question carried, the recap), decides what it answered and logs that as its ``answered`` record (below), then
   logs one ``graded`` event per answer the record holds (the grade, the names, the reader's grammar hash, the
   reply's turn) and records each grade in the standing ledger against the names it credits or debits. ``start()``
   instead begins a session (new or resumed from its log), appending nothing.
2. The agent may call ``propose_fill``. A fill is admitted only for a reachable key (``state.admit_agent_fill``), a
   quote found word for word in the person's last turn that is not a bare reply word (``yes`` or ``no``), and while
   the turn has fewer than ``MAX_TURN_FILLS`` admitted fills; an admitted fill is appended as an ``agent_fill`` event
   and the session folded again. A refused one leaves no trace.
3. The agent may call ``places()``: the open places the next question may be about, ranked as the policy ranks them
   (``policy.probes``), at most three, each with the key it hangs under and the person's words a question about it
   would carry. The agent chooses where to go from them and from its own map of the topic (what the seed's works hold,
   which the agent keeps: the harness holds no seed category), to which the harness adds ``coverage()``: how far this
   person has gone in each state, the turn's fills counted.
4. The agent calls ``next(choice)`` once (``choice``: a place's index in ``places()``; the first when none is given
   or it is out of range, and the ``asked`` event's ``chosen`` says whether the place was the agent's). The harness
   decides what the interviewer may say and logs it. A fill is never echoed back as a turn of its own, whoever read it; until the session's first recap the move is, in this order:

   * a question (``ask``, logged as ``asked``) about the place chosen, while fewer than
     ``budget`` questions were asked. It carries the reading it follows from: the words of the current entry of the
     key it hangs under (``SessionState.current``), unless that entry was rejected (``reopened``); a question about
     the meaning carries nothing. The words are ``Move.quote``, logged as the event's ``text`` with their ``turn``
     (``state.carried``), and the agent must say them word for word (``wording_refused``);
   * the recap (``recap``, logged as ``recap`` with its lines: ``recap.lines``), when the session holds a line;
   * the closing line (``closed``, logged once per session: a later close in the same session logs nothing).

   Once a recap was given the move is another recap, while the reply to the last one was anything but a yes (its
   record: below) and fewer than ``MAX_RECAPS`` were given, else the close: no question follows a recap. A
   no that named a line corrected or rejected it, and the next recap lists the lines again without it; a no that named
   none gets a recap that asks which line is wrong (``recap.RECAP_WHICH``); a turn that is no reply at all ("Yeah":
   the grammar cannot add ways of saying yes, ledger K12) is read like any turn and gets the recap again, listing the
   lines as they now stand. At the bound the session closes with nothing confirmed. After a turn that could not be
   read, it is the fixed failure line. The unavailable close (below) logs nothing: that session did not finish.

What a reply answers and credits (``answered``: a carried reading itself, the recap through ``recap_answered``). A
turn's reply is its first sentence read as a reply, after only leading sentences
the kernel applied no root to (``state.reply_of``): "Okay. Yes." is a yes, while in "Because of the handoffs. No one
…" a root read the first sentence (as a reason when one was asked; else through the answer form, gated off), which
ends the search, so the "No" the reader peels off "No one" replies nothing. Uptake (a turn that answers a question, a "yes" included)
changes no status and is not graded. A "no" to a question's carried reading (the person correcting us unasked) or to a
recap line debits the constructions that read those words (a correction or a rejection), when it is given. Only a
recap line the reply confirms credits the constructions that read it (bare, or elaborated when the reply adds a
reading under it), and only there is an entry confirmed. A session without its recap credits nothing.

The member check given by place (``member_check``). A page knows which line a person means, so it does not write a
sentence for the grammar to parse back: it gives the places, among the pending recap's lines, of the lines the person
rejects (none: a yes to every line) and, for any of them, what they would say instead. The harness logs it as the
person's turn, with no words invented for them: a ``said`` event with no text (the structured reply), then the same
``answered`` record and ``graded`` events a typed reply naming those lines would have given (``recap.checked`` grades
by the typed reply's rules: a yes with no words is ``bare_yes`` for every line; a rejected line is a correction when
the person's correction, read at the line's place, fills its key with other words, else a rejection). Each correction
is then the person's own turn: an ``asked`` event at the line's place (its state and ``about``, carrying nothing) and a
``said`` event holding their words, read there by the forms and then open to the interviewer's fills, so its reading
takes the rejected line's place; one that holds no reading there is still logged, and the line stays rejected. Then the
session closes. It is asked once: the typed recap (yes, no, which line, ``MAX_RECAPS`` rounds) is what a chat gives.

What a turn answered is recorded once. For every turn that answers a move that put something to the person
(``state.put``), the harness decides once, when the turn is given, under the session's one grammar, what it answered
and how (``answered``), and logs it right after the turn as its ``answered`` record: the reply word and, per thing
answered, its place among what the move put (a recap's line; 0 for a carried reading), its grade
and the names it credits or debits; an empty record when the turn answered nothing (uptake, a turn that is no
reply). The grades follow it, taken from it, so the two agree. The fold applies the record and nothing else
(``state.fold``), the batch counts by it, the next move (another recap, or the close) reads it and a resume completes
from it: nothing asks a reader again whether a turn was a reply, so a later grammar never revives a rejected line,
applies a "no" that was never graded, or moves a reply onto other lines. A turn after a move that put nothing (a
question that carried nothing) has no record and answers nothing.

The agent is not trusted, so the bounds live here: questions and recaps are budgeted, so every session reaches the
closing line whatever fills the agent proposes, and one turn admits at most ``MAX_TURN_FILLS`` fills.
Failed turns are bounded too: the harness counts failed turns in a row during its own lifetime (the count is not
logged), and from the ``MAX_FAILED_TURNS``-th on ``next()`` gives the close with ``policy.UNAVAILABLE_LINE`` instead
of the failure line, until a turn is read again, which resets the count.

The interviewer's event for a turn is appended after the agent's fills, because the fold reads an agent fill against
the ``said`` event just before it. Reading and caching: the harness folds the whole session every time, and reads each
``(text, asked)`` once per ``Harness`` (a read that raised is not cached), so earlier turns are not read again. The
``asked`` it reads a turn with is the one the fold gives that turn: the key of the last ``asked`` event after the
previous ``said``, the meaning keyed by the topic (none after a ``recap``).

Grading and standing follow the fold's pairing of a turn with the interviewer's event before it (``state.paired``),
and only the turn being appended is graded (or, on a resume, a turn the log ends in: below). Every grade is logged
when it is given, as ``graded`` events right after the reply's record, one per answer it holds (in line order for a
recap), each with the construction names it credits or debits: those of the answered entry, in the fold as it stood
before the reply, when it has a receipt (a construction read it) and no ``agent_fill`` event also produced it; none
for an agent-read entry and a construction reading the agent also made word for word (``answered``).
A resume never grades an earlier turn again, so each reply is logged at most once. The standing ledger records the
same grade against the same names (nothing when there are none). The batch's standing is the fold of the logged
grades (``grade.fold_grades``): a grade is a fact about what the person said to what was put to them under the grammar
of that moment, and is never recomputed under another.

A turn that could not be read. When ``turn()`` fails after the ``said`` event is on the log (the engine is
unavailable, or anything else raises) and before a grade was logged for it, the harness appends a ``failed`` event
naming that turn (no text). A failed turn answers nothing, live and on replay (``state.paired``): its reply word
confirms, corrects and rejects nothing and is never graded, and the question or recap that was pending is still
pending, so the reply the person sends again answers it and is graded as usual. A turn is marked so unless a grade of
it is logged: a turn whose record was written (an empty one included) and that then failed is marked ``failed``, its
record ignored. Whatever else the failed turn says is read with the next turn into ordinary proposed entries. So
every reply the fold applies has its ``graded`` events, unless the process stopped, or the log could not be written,
between a turn and its record, its grades or its marker and the session was not resumed; the batch counts such a
reply and promotes no trial form over it
(``growth.batch.BatchReport.ungraded_replies``, ``held_back``). When the marker itself cannot be written, the next
``turn()`` writes it before logging its own turn. A failure in ``propose_fill`` marks nothing on the log: that turn
was read and graded.

One grammar per session. Every move (``MOVES``) logs the grammar hash of the reader that gave it, and a session lives
under the grammar of its first logged move (``session_grammar``). ``start()`` on a log begun under another grammar, or a
``turn()`` given with no ``start()`` on one, raises ``SessionGrammarChanged`` before reading or logging anything, every
time a harness tries: no move of it is given again under the new grammar, no reply of it is decided there, and no later
turn is accepted. That harness's ``next()`` gives the unavailable close and logs nothing (never "send that again"), and
its ``turn()`` and ``propose_fill()`` raise ``HarnessError``. A session cut off across a grammar change is not
continued: the caller starts a new session for the person. A log whose first move logged no grammar (written before
moves carried it) names none, and is resumed whatever the reader.

A log from an older version. A session whose log holds a ``reflected`` event (a check, which this version never
gives) is refused the same way, with ``OlderLog``: nothing is read or logged, ``next()`` gives the unavailable close,
and the person starts a new session. Nothing migrates such a log.

Resuming. When the log a harness starts from still holds an unanswered ``asked`` or ``recap`` event (it
ends in it, or only failed turns follow it), the first ``next()`` after ``start()`` gives that same move again, rebuilt
from the logged event, and appends nothing: the person's answer is then paired with the original event. A log that
ends in ``closed`` gives the close again, and appends nothing either. A log that ends in a ``said`` event with nothing
after it but its own ``answered`` record and ``graded`` events (the process stopped before the turn was read, or
before its record, all its grades or anything else followed it) has that turn processed by ``start()``, before
anything is issued, under the session's grammar (above). With its record: the grades the record holds that are not on
the log yet (those after the ones logged, in their order) are logged from the record alone, never from the resuming
reader's reading. With no record and no grade: it is read, and its record and grades are logged. With grades and no
record (a log from before every reply was recorded): the record is completed from the grades when they say what was
answered (one known grade per thing put, all yeses or all noes), logged after them; else nothing is added, and the
turn answers nothing. Each once (a later resume finds them all); when the turn cannot be read then, it is marked
``failed``, unless a grade of it is logged. A turn whose record was written but whose first grade could not be is
marked ``failed`` like any turn with no grade: it answers nothing, its record is ignored, and the reply sent again
answers the move.

Errors. ``start()``, ``turn()`` and ``propose_fill()`` mark the turn failed before raising anything other than
``EngineUnavailable`` (which gives a failed context), ``SessionGrammarChanged`` and ``OlderLog`` (above), a log that cannot be read
(``OSError``, or ``ValueError`` for a malformed line) included, so a following ``next()`` gives the failure line,
computes no stale move and appends nothing. ``next()`` itself gives the failure line, without raising, when it cannot
read the log.

Choices the rulings left open, made to keep the agent bounded and the log replayable: ``start()`` is called at most
once and only before any turn; every ``start()`` or ``turn()`` is answered by exactly one ``next()`` before the next
``turn()``; a position, reason, objection, example, condition or link with a blank ``about`` is refused as
``state_not_open``; an admitted fill whose words repeat an entry already held (which the fold drops) is still logged,
and the held entry is returned; the context of ``start()`` lists every entry the log already holds as new.

Nothing here logs or raises with the person's words, a quote or the person id.
"""

from __future__ import annotations

import logging
import re
import unicodedata
import uuid
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, cast

from construction_games.interview.grade import GRADES, YESES, Grade, Standing, grade
from construction_games.interview.log import Answer, Event, EventKind, InputLog, Line
from construction_games.interview.policy import (
    CLOSING_LINE,
    FAILED_LINE,
    UNAVAILABLE_LINE,
    Coverage,
    coverage,
    parent_key,
    probes,
)
from construction_games.interview.kernel_shims import StaleGrammar
from construction_games.interview.reader import EngineUnavailable, Reader
from construction_games.interview.recap import (
    MAX_RECAPS,
    checked,
    layout,
    lines as recap_lines,
    recap_text,
    verdicts,
)
from construction_games.interview.schema import PARENT
from construction_games.interview.state import (
    Fill,
    Identity,
    Read,
    ReadFn,
    Refused,
    SessionState,
    admit_agent_fill,
    carried,
    fold,
    identity,
    paired,
    put,
    records,
    reply_of,
    squash,
    trailing,
)

Key = tuple[str, str]

log = logging.getLogger(__name__)

#: at most this many admitted agent fills per turn
MAX_TURN_FILLS = 3
#: after this many failed turns in a row, the move is the unavailable close until a turn is read
MAX_FAILED_TURNS = 3
#: a quote that is only one of these (lowercased, punctuation and whitespace removed) is a reply, not a fill
REPLY_WORDS = frozenset({"yes", "no"})


@dataclass(frozen=True)
class Place:
    """One open place the next question may be about: its ``state`` and ``about``, the key it hangs under (``under``:
    None for the meaning) and the person's words a question about it would carry (``quote``: None when it carries
    none)."""

    state: str
    about: str
    under: Key | None
    quote: str | None


@dataclass(frozen=True)
class TurnContext:
    """What the agent learns from a turn (or the start). ``fills``: the entries new since the previous context, placed
    or unattached. ``cited``: the categories the harness's ``cited`` callable gives for each new entry (read by a
    construction or by the agent), in order, without duplicates (empty without the callable). ``open``:
    ``state.open()``. ``unread``: this turn's sentences no construction read, for the agent only. ``failed``: the turn
    was logged but could not be read; every list is then empty."""

    fills: list[Fill]
    cited: list[Any]
    open: list[tuple[str, str]]
    unread: list[str]
    failed: bool


@dataclass(frozen=True)
class Move:
    """What the interviewer may say next. ``ask``: word a question about ``state`` and ``about`` and nothing else,
    holding ``quote`` (the person's
    words the question carries, when not None) word for word (``wording_refused``). ``recap``: say ``text`` exactly;
    ``lines`` are what it lists (``recap.lines``), for a page that shows them. ``close`` and ``failed``: say ``text``
    exactly. The harness never sees the line the interviewer says: whatever words a move (an agent, a Hermes plugin)
    must check its wording with ``wording_refused`` before saying it, and say the move's own line when refused."""

    kind: Literal["ask", "recap", "close", "failed"]
    state: str | None = None
    about: str | None = None
    text: str | None = None
    quote: str | None = None
    lines: tuple[Line, ...] = ()


@dataclass(frozen=True)
class Checked:
    """What a member check given by place did (``Harness.member_check``): the move that follows it (the close), and the
    places of the lines whose correction holds no reading in the line's place, from the grammar's forms or the
    interviewer's fills (each such line is recorded as rejected; the correction's words are logged as said)."""

    move: Move
    unread: tuple[int, ...]


class HarnessError(RuntimeError):
    """The agent called the harness out of turn. The message names the call, never the person's words."""


class SessionGrammarChanged(StaleGrammar):
    """The session's log was begun under another grammar than this harness's reader's (``session_grammar``):
    ``start()``, or a ``turn()`` given with no ``start()``, raises this before reading or logging anything. A session
    lives under one grammar: it is not continued under another; the person starts a new session. A fixed message."""

    def __init__(self) -> None:
        super().__init__(
            "the session was begun under another grammar: it is not continued; start a new session"
        )


class OlderLog(HarnessError):
    """The session's log holds a ``reflected`` event: a check, which an older version gave and this one never does.
    ``start()``, or a ``turn()`` given with no ``start()``, raises this before reading or logging anything; the session
    is not continued and nothing migrates it. A fixed message."""

    def __init__(self) -> None:
        super().__init__(
            "the session's log holds a check from an older version: it is not continued; start a new session"
        )


def _failed_context() -> TurnContext:
    return TurnContext(fills=[], cited=[], open=[], unread=[], failed=True)


def _pending(events: Iterable[Event]) -> Event | None:
    """The ``asked`` or ``recap`` event a turn logged after ``events`` would answer, as the fold pairs them
    (``state.paired``): the last one no turn answered, a failed turn answering nothing."""
    return paired(events)[1]


def _marked(events: Iterable[Event], seq: int) -> bool:
    """Whether the turn ``seq`` already has a ``failed`` or a ``graded`` event."""
    return any(
        event.kind in ("failed", "graded") and event.turn == seq for event in events
    )


def _next_seq(events: list[Event]) -> int:
    return max((event.seq for event in events), default=0) + 1


def _found(quote: str, text: str) -> int:
    """Where ``quote`` occurs word for word (first occurrence) in ``text``; -1 when it does not, or is empty."""
    return text.find(quote) if quote else -1


def wording_refused(move: Move, wording: str) -> Refused | None:
    """Why the interviewer may not say ``wording`` for ``move``, or None when it may. A question that carries the
    person's words (``Move.quote``) must hold them word for word and whole: exactly as given (case included), with no
    letter or digit right before or after them, so "too slower" does not carry "too slow" (``quote_dropped``); any
    other question may be worded freely; the recap, the close and the failure line are said exactly as the
    move's ``text`` (``not_the_text``). The harness never sees what the interviewer says: the caller that words a move
    must apply this (``agent.ModelAgent`` does)."""
    if move.kind == "ask":
        if move.quote is None or _whole(move.quote, wording):
            return None
        return Refused("quote_dropped")
    return None if wording == (move.text or "") else Refused("not_the_text")


def _whole(quote: str, text: str) -> bool:
    """Whether ``quote`` occurs in ``text`` exactly, with no letter or digit right before or after it."""
    return (
        bool(quote) and re.search(rf"(?<!\w){re.escape(quote)}(?!\w)", text) is not None
    )


def _is_reply(quote: str) -> bool:
    """Whether ``quote``, lowercased with punctuation and whitespace removed, is a bare reply word."""
    kept = "".join(
        char
        for char in quote.lower()
        if not (char.isspace() or unicodedata.category(char).startswith("P"))
    )
    return kept in REPLY_WORDS


def _fills_this_turn(events: list[Event]) -> int:
    """The admitted agent fills logged since the last ``said``."""
    count = 0
    for event in events:
        if event.kind == "said":
            count = 0
        elif event.kind == "agent_fill":
            count += 1
    return count


def _record_of(events: Sequence[Event], recap: Event) -> Event | None:
    """The ``answered`` record of the turn that answered ``recap`` (``state.paired``), or None when no turn answered
    it or its record is not on the log."""
    answers, _ = paired(events)
    said = next(
        (
            seq
            for seq, event in answers.items()
            if event is not None and event.seq == recap.seq
        ),
        None,
    )
    if said is None:
        return None
    return records(events).get(said)


def _asks_which(events: Sequence[Event], recap: Event) -> bool:
    """Whether ``recap`` follows a recap whose reply said no and named no line: then it asks which line is wrong."""
    earlier = [e for e in events if e.kind == "recap" and e.seq < recap.seq]
    record = _record_of(events, earlier[-1]) if earlier else None
    return record is not None and record.reply == "no" and not record.answers


def _reissued(events: Sequence[Event], state: SessionState) -> Move | None:
    """The move the log ``events`` (a session's, in ``seq`` order, folded as ``state``) ends in, unanswered, rebuilt
    from its event: the close when the last event is ``closed``; else the question or recap still pending
    (``state.paired``: the log ends in it, or only failed turns followed it); None when there is none. A recap is laid
    out as it was given (``recap.layout`` of its lines: what follows a pending recap answers nothing, so it changes no
    line's place)."""
    if not events:
        return None
    if events[-1].kind == "closed":
        return Move("close", text=CLOSING_LINE)
    event = _pending(events)
    if event is None:
        return None
    if event.kind == "recap":
        return _recap_move(events, event, state)
    quote = event.text if carried(event, event.topic) is not None else None
    return Move("ask", event.state, event.about, quote=quote)


def _recap_move(events: Sequence[Event], recap: Event, state: SessionState) -> Move:
    """The move of the ``recap`` event, logged in ``events``: its text (asking which line is wrong after a no that
    named none, laid out by ``recap.layout`` over ``state``) and its lines."""
    listed = recap.lines or ()
    text = recap_text(
        listed, which=_asks_which(events, recap), depths=layout(state, listed)
    )
    return Move("recap", text=text, lines=listed)


#: the interviewer's events: each logs the grammar hash of the reader that gave it
MOVES: tuple[EventKind, ...] = ("asked", "recap", "closed")


def session_grammar(events: Iterable[Event]) -> str | None:
    """The grammar hash the session ``events`` (one session's) was begun under: that of its first move (``MOVES``, in
    ``seq`` order). None when it has no move yet, or its first move logged none (a log from before moves carried it)."""
    first = min(
        (e for e in events if e.kind in MOVES), key=lambda e: e.seq, default=None
    )
    return first.grammar if first is not None else None


def _key_in(topic_key: str, state: str, about: str) -> Key:
    """As the fold keys it: the meaning by the topic (``topic_key``, squashed), anything else by its squashed
    ``about``."""
    return (state, topic_key) if state == "meaning" else (state, squash(about))


def _asked_in(topic_key: str, event: Event) -> Key | None:
    """The ``asked`` the fold reads the turn after ``event`` with: None for a state outside the schema."""
    if event.state not in PARENT:
        return None
    return _key_in(topic_key, event.state, event.about or "")


def _identity_in(
    topic_key: str, state: str, about: str, turn: int, text: str, to: str | None
) -> Identity:
    """An entry's identity as ``state.identity`` computes it, from its parts."""
    target = to if state == "link" else None
    return (
        *_key_in(topic_key, state, about),
        turn,
        squash(text),
        squash(target or "") or None,
    )


def pending_asked(before: Sequence[Event], topic: str) -> Key | None:
    """The ``asked`` a turn about to be logged after ``before`` (its session's events) is read with, as the fold pairs
    them (``state.paired``): the key of the ``asked`` event still pending, the meaning keyed by the topic; None when
    there is none (a recap asks about no one state) or its state is outside the schema. (For the turns already on a log, one of which
    may be marked failed and so read with no ``asked``, use ``asked_of``.)"""
    pending = _pending(before)
    return _asked_in(squash(topic), pending) if pending is not None else None


def asked_of(events: Iterable[Event], topic: str) -> dict[int, Key | None]:
    """The ``asked`` each turn of the session ``events`` is read with, by the turn's ``seq``, as the fold pairs them
    (``state.paired``): the key of the event the turn answers, the meaning keyed by the topic; None for a turn that
    answers none (a failed turn among them) or one whose state is outside the schema."""
    topic_key = squash(topic)
    return {
        seq: _asked_in(topic_key, event) if event is not None else None
        for seq, event in paired(events)[0].items()
    }


def recap_answered(
    before: Sequence[Event], text: str, read: ReadFn, topic: str
) -> tuple[Literal["yes", "no"] | None, tuple[Answer, ...]]:
    """What the turn ``text``, logged after ``before`` (whose pending event is a ``recap``), answers, as its
    ``answered`` record holds it: its reply word (``state.reply_of``) and, per line ``recap.verdicts`` answers, the
    line's place in the recap, its grade and the construction names on the receipt of its entry in the fold of
    ``before`` (none for the agent's reading: see ``answered``). Nothing when no recap is pending."""
    pending = _pending(before)
    if pending is None or pending.kind != "recap":
        return None, ()
    listed = pending.lines or ()
    reads = read(text, None)
    found = verdicts(listed, reads, text, topic)
    return reply_of(reads), _recorded(before, listed, found, read, topic)


def _recorded(
    before: Sequence[Event],
    listed: Sequence[Line],
    found: Sequence[tuple[Line, str]],
    read: ReadFn,
    topic: str,
) -> tuple[Answer, ...]:
    """The answers of a recap reply's record, from its verdicts (``found``, line and grade, in the lines' order): each
    line's place among ``listed``, its grade and the construction names on the receipt of its entry in the fold of
    ``before`` (``_names_in``)."""
    names = _names_in(before, read, topic)
    topic_key = squash(topic)
    at = {line: index for index, line in reversed(list(enumerate(listed)))}
    return tuple(
        (at[line], verdict, names(_identity_in(topic_key, *line)))
        for line, verdict in found
    )


def answered(
    before: Sequence[Event], text: str, read: ReadFn, topic: str
) -> tuple[Literal["yes", "no"] | None, tuple[Answer, ...]]:
    """What the turn ``text``, logged after ``before`` (its session's events, in ``seq`` order), answers of what the
    pending move put to the person (``state.put``), as its ``answered`` record holds it: its reply word
    (``state.reply_of``) and, per thing it answers, the thing's place among those put, its grade and the construction
    names that grade credits or debits. The harness decides this once, when the turn is given, and logs it; the fold,
    the batch and the next move read the record, never this. The turn answers the event ``state.paired`` gives it:

    * the recap: its lines, as ``recap_answered`` answers them;
    * a question that carried a reading (``state.carried``): the carried reading's one line (place 0), for a "no" (a
      correction or a rejection of the carried words: the person correcting us unasked); nothing for anything else, a
      "yes" included (uptake), nor for a turn that holds no reply;
    * a move that put nothing (a question that carried nothing), or no move: nothing, and no reply word.

    A no names the constructions on the receipt of the answered entry, as the fold of ``before`` with ``read`` holds
    it; none when the entry has no receipt (an agent-read entry, or words no reading gave) and when an ``agent_fill``
    event also produced it (``Fill.also_agent``): the person answered the agent's reading, so no construction is
    credited or debited with it, not even the form a batch grew from that very fill."""
    pending = _pending(before)
    if pending is not None and pending.kind == "recap":
        return recap_answered(before, text, read, topic)
    held_words = carried(pending, topic) if pending is not None else None
    if pending is None or held_words is None:
        return None, ()
    topic_key = squash(topic)
    (state, about), words, turn = held_words
    reads = read(text, _asked_in(topic_key, pending))
    verdict = grade(reads, asked=(state, about), words=words)
    if verdict is None or verdict in YESES:
        return reply_of(reads), ()  # uptake, or no reply
    same = _identity_in(topic_key, state, about, turn, words, None)
    return reply_of(reads), ((0, verdict, _names_in(before, read, topic)(same)),)


def _names_in(
    before: Sequence[Event], read: ReadFn, topic: str
) -> Callable[[Identity], tuple[str, ...]]:
    """The construction names on the receipt of the entry with an identity, in the fold of ``before`` with ``read``
    (folded once, when first asked): none when there is no such entry, it has no receipt (an agent-read entry, or words
    no reading gave), or an ``agent_fill`` event also produced it (``Fill.also_agent``)."""
    held: dict[Identity, Fill] = {}

    def names(same: Identity) -> tuple[str, ...]:
        if not held:
            then = fold(before, read, topic)
            placed = [fill for fills in then.fills.values() for fill in fills]
            held.update((identity(fill), fill) for fill in [*placed, *then.unattached])
        entry = held.get(same)
        if entry is None or entry.receipt is None or entry.also_agent:
            return ()  # the agent's reading (or words no reading gave): no construction earned the reply
        return entry.receipt.constructions

    return names


class Harness:
    """One person's session on one topic (see the module docstring). ``session`` names the session in ``log`` (a new
    id when None); ``budget`` is the number of questions asked on the topic before the interviewer stops asking.
    ``cited`` (the grammar's ``cite``) gives the categories an entry echoes; each context's ``cited`` comes from it."""

    def __init__(
        self,
        person: str,
        topic: str,
        reader: Reader,
        log: InputLog,
        standing: Standing,
        session: str | None = None,
        budget: int = 4,
        cited: Callable[[Fill], Sequence[Any]] | None = None,
    ) -> None:
        self._person: str = person
        self._topic: str = topic
        self._topic_key: str = squash(topic)
        self._reader: Reader = reader
        self._log: InputLog = log
        self._standing: Standing = standing
        self._session: str = (
            session if session is not None else f"s-{uuid.uuid4().hex[:12]}"
        )
        self._budget: int = budget
        self._cite: Callable[[Fill], Sequence[Any]] | None = cited
        self._cache: dict[tuple[str, Key | None], list[Read]] = {}
        self._state: SessionState = fold([], self._read, topic)
        self._known: set[Identity] = set()
        self._began: bool = False  # start() or turn() has run
        self._pending: bool = False  # a start or turn waits for its move
        self._fillable: bool = False  # a turn was read and next() has not run
        self._failed: bool = False  # the waiting start or turn could not be read
        # the log was begun under another grammar or by an older version (``SessionGrammarChanged``, ``OlderLog``):
        # nothing more is read, logged or accepted
        self._stale: bool = False
        # the unanswered move the log ended in, given again by the first next() after start()
        self._reissue: Move | None = None
        self._failures: int = 0  # failed turns in a row, in this harness's lifetime
        # the seq of a failed turn whose ``failed`` event could not be written yet
        self._unmarked: int | None = None

    # -- the agent's calls --------------------------------------------------------------------------------------------

    def start(self) -> TurnContext:
        """Begin the session: fold whatever the log already holds for it, append nothing. Once per harness, before
        any turn."""
        if self._began:
            raise HarnessError("start: the session has already begun in this harness")
        self._began, self._pending, self._fillable = True, True, False
        last: Event | None = None
        try:
            events = self._events()
            self._continued(events)
            found = trailing(events)
            if found is not None:
                # the process stopped before this turn was read, or before its record or all its grades were logged:
                # read it and log what it lacks now, before anything is issued
                before, last, after = found
                _ = self._read(last.text or "", pending_asked(before, self._topic))
                if self._grade(before, last, after):
                    events = self._events()
            self._state = self._fold(events)
        except (SessionGrammarChanged, OlderLog):
            raise  # nothing read or logged, and nothing will be: next() gives the unavailable close
        except EngineUnavailable:
            self._fail_turn(last)
            return _failed_context()
        except BaseException:
            self._fail_turn(last)
            raise
        self._failed, self._failures = False, 0
        self._reissue = _reissued(events, self._state)
        return self._context([])

    def turn(self, text: str) -> TurnContext:
        """Log the person's turn, then read and fold the session, grade the reply (``answered``) and return what
        the agent may use. When the engine fails, the turn stays logged and the context is ``failed``."""
        if self._pending:
            raise HarnessError(
                "turn: the previous turn has no move yet; call next() first"
            )
        if self._stale:
            raise HarnessError(
                "turn: the session is not continued (another grammar, or an older version's log); start a new session"
            )
        self._began, self._pending, self._fillable = True, True, False
        said: Event | None = None
        try:
            before = self._events()
            self._continued(before)
            if self._unmarked is not None:
                # a failed turn whose marker could not be written: it is written before the next turn is logged
                self._mark_failed(before, self._unmarked)
                self._unmarked = None
                before = self._events()
            said = self._event("said", seq=_next_seq(before), text=text)
            self._log.append(said)  # before anything is read
            asked = pending_asked(before, self._topic)
            state = self._fold([*before, said])
            reads = self._read(text, asked)
            logged = self._grade(before, said, [])
            if logged:  # what the turn answered is applied from its record
                state = self._fold([*before, said, *logged])
        except (SessionGrammarChanged, OlderLog):
            raise  # raised before the turn was logged: nothing read or logged, next() gives the unavailable close
        except EngineUnavailable:
            self._fail_turn(said)
            return _failed_context()
        except BaseException:
            self._fail_turn(said)  # no stale move: next() gives the failure line
            raise
        self._failed, self._fillable, self._state = False, True, state
        self._failures = 0
        return self._context([read.sentence for read in reads if read.unread])

    def propose_fill(
        self, state: str, about: str, quote: str, model: str, to: str | None = None
    ) -> Fill | Refused:
        """Fill ``(state, about)`` with ``quote``, found word for word (first occurrence) in the person's last turn.
        Refused, with nothing logged and the state unchanged, when the turn already has ``MAX_TURN_FILLS`` admitted
        fills (``turn_limit``), the quote is not in that turn (``span_not_in_turn``), the quote is a bare ``yes`` or
        ``no`` (``is_reply``), or the key is not reachable or has a blank ``about`` (``state_not_open``). Admitted, it
        is logged as an ``agent_fill`` event of ``model`` and the entry is returned from a fresh fold. Only after a
        turn that was read, before ``next()``."""
        if not self._fillable:
            raise HarnessError(
                "propose_fill: allowed only after a turn that was read and before next()"
            )
        try:
            return self._propose_fill(state, about, quote, model, to)
        except BaseException:
            self._fail()  # no stale move: next() gives the failure line
            raise

    def _propose_fill(
        self, state: str, about: str, quote: str, model: str, to: str | None
    ) -> Fill | Refused:
        events = self._events()
        if _fills_this_turn(events) >= MAX_TURN_FILLS:
            return Refused("turn_limit")
        last_said = next((e for e in reversed(events) if e.kind == "said"), None)
        text = (last_said.text or "") if last_said is not None else ""
        start = _found(quote, text)
        if start < 0:
            return Refused("span_not_in_turn")
        if _is_reply(quote):
            return Refused("is_reply")
        span = (start, start + len(quote))
        refused = admit_agent_fill(self._state, last_said, state, about, span)
        if refused is not None:
            return refused
        if state != "meaning" and not squash(about):
            return Refused("state_not_open")
        assert last_said is not None  # admit_agent_fill refuses a session with no turn
        target = to if state == "link" else None
        event = self._event(
            "agent_fill",
            seq=_next_seq(events),
            state=state,
            about=about,
            span=span,
            model=model,
            to=target,
        )
        self._log.append(event)
        self._state = self._fold([*events, event])
        fill = self._resolve(self._identity(state, about, last_said.seq, quote, target))
        self._known.add(identity(fill))
        return fill

    def places(self) -> list[Place]:
        """The open places the next question may be about, best first, at most ``policy.MAX_PLACES`` (see the module
        docstring): what ``next(choice)`` chooses among. [] when the next move is not a question: after a turn that
        could not be read, when a pending move is given again, once the recap was given or the questions are spent,
        and when the log cannot be read. It logs nothing. Only while a start or a turn waits for its move; a fill
        admitted after it can change what is offered, so the agent asks once its fills are proposed."""
        if not self._pending:
            raise HarnessError("places: no turn is waiting for a move")
        if self._stale or self._failed or self._reissue is not None:
            return []
        try:
            offered = self._offered(self._events())
        except (OSError, ValueError):
            return []  # next() says so
        topic = self._state.topic
        return [
            Place(*key, parent_key(topic, key), entry.text if entry else None)
            for key, entry in offered
        ]

    def next(self, choice: int | None = None) -> Move:
        """Decide and log what the interviewer may say next (see the module docstring); when it is a question, about
        the place at ``choice`` in ``places()``, or the first when the agent names none (None) or one that was not
        offered; the ``asked`` event says which (``chosen``). Once per turn."""
        if not self._pending:
            raise HarnessError("next: no turn is waiting for a move")
        self._pending = self._fillable = False
        reissue, self._reissue = self._reissue, None
        if self._stale:
            # the session is not continued under this grammar: no move of it is given, nothing is logged, and the
            # person is not asked to send anything again
            return Move("close", text=UNAVAILABLE_LINE)
        if self._failed:
            return self._failure_move()
        if reissue is not None:
            return reissue  # the log ended in it, unanswered: the same move, nothing appended
        try:
            events = self._events()
        except (OSError, ValueError) as exc:
            log.warning(
                "harness: the input log could not be read (%s); the move is the failure line",
                type(exc).__name__,
            )
            self._fail()
            return self._failure_move()
        move = self._question(events, choice)
        return move if move is not None else self._recap_or_close(events)

    def member_check(
        self,
        rejected: Sequence[int],
        corrections: Mapping[int, str],
        fill: Callable[[Harness, str], None] | None = None,
    ) -> Checked:
        """The member check given by place, as a page gives it (see the module docstring): ``rejected`` the places,
        among the pending recap's lines, of the lines the person says are not their view (none: a yes to every line);
        ``corrections`` what they would say instead, by place, for any of them. ``fill`` (the interviewer's) may
        propose fills for each correction once the forms have read it, as after any turn. Then the session closes.
        ``HarnessError``, with nothing logged, unless the last move is a recap and no turn waits for its move, and for a
        place that is not a line of the recap or a correction of a line not rejected; ``EngineUnavailable``, with
        nothing logged, when a correction cannot be read now."""
        if self._pending:
            raise HarnessError(
                "member_check: the previous turn has no move yet; call next() first"
            )
        if self._stale:
            raise HarnessError(
                "member_check: the session is not continued (another grammar, or an older version's log)"
            )
        self._began = True
        events = self._events()
        self._continued(events)
        if self._unmarked is not None:
            self._mark_failed(events, self._unmarked)
            self._unmarked = None
            events = self._events()
        recap = _pending(events)
        if recap is None or recap.kind != "recap":
            raise HarnessError("member_check: the last move is not a recap")
        listed = recap.lines or ()
        places = sorted(set(rejected))
        if any(not 0 <= at < len(listed) for at in places) or any(
            at not in places for at in corrections
        ):
            raise HarnessError(
                "member_check: a place is not a rejected line of the recap"
            )
        given = {
            at: corrections[at] for at in places if corrections.get(at, "").strip()
        }
        keys = {at: _key_in(self._topic_key, *listed[at][:2]) for at in given}
        # every read first (the corrections at their lines' places, the reply's no words): nothing is logged before
        reads = {at: self._read(text, keys[at]) for at, text in given.items()}
        _ = self._read("", None)
        found = checked(listed, places, reads, self._topic)
        try:
            said = self._event(
                "said", seq=_next_seq(events)
            )  # the person said no words
            answers = _recorded(events, listed, found, self._read, self._topic)
            record = self._event(
                "answered",
                seq=said.seq + 1,
                turn=said.seq,
                reply="no" if places else "yes",
                answers=answers,
            )
            self._log.append(said)
            self._log.append(record)
            _ = self._grade(events, said, [record])
            unread = [
                at
                for at, text in given.items()
                if not self._corrected(listed[at], keys[at], text, fill)
            ]
            now = self._events()
            if not any(event.kind == "closed" for event in now):
                self._log.append(
                    self._event(
                        "closed", seq=_next_seq(now), grammar=self._reader.grammar
                    )
                )
            self._state = self._fold(self._events())
        except BaseException:
            self._fail()
            raise
        self._failed, self._failures = False, 0
        return Checked(Move("close", text=CLOSING_LINE), tuple(unread))

    def _corrected(
        self,
        line: Line,
        key: Key,
        text: str,
        fill: Callable[[Harness, str], None] | None,
    ) -> bool:
        """Log the person's correction of ``line`` as their turn, answering a question at the line's place (an
        ``asked`` event of its state and ``about``, carrying nothing), so the fold reads it there; let ``fill`` propose
        fills for it; and say whether a reading of it stands in the line's place (``key``)."""
        now = self._events()
        asked = self._event(
            "asked",
            seq=_next_seq(now),
            state=line[0],
            about=line[1],
            grammar=self._reader.grammar,
        )
        turn = self._event("said", seq=asked.seq + 1, text=text)
        self._log.append(asked)
        self._log.append(turn)
        self._state = self._fold([*now, asked, turn])
        if fill is not None:
            self._fillable = True
            try:
                fill(self, text)
            except (
                Exception
            ) as exc:  # the interviewer's failure: the forms' reading stands
                log.warning(
                    "harness: the interviewer's fills of a correction failed (%s)",
                    type(exc).__name__,
                )
            finally:
                self._fillable = False
        return any(identity(f)[:3] == (*key, turn.seq) for f in self._entries())

    def coverage(self) -> dict[str, Coverage]:
        """How far the person has gone in each state (``policy.coverage``: filled, thin or untouched), from the latest
        fold: read after the turn's fills, it counts them."""
        return coverage(self._state)

    def state(self) -> SessionState:
        """The latest fold of the session."""
        return self._state

    # -- failure ------------------------------------------------------------------------------------------------------

    def _continued(self, events: Sequence[Event]) -> None:
        """Raise, and leave this harness refusing everything after it, when the session ``events`` cannot be continued:
        ``OlderLog`` when they hold a ``reflected`` event (an older version's check), ``SessionGrammarChanged`` when
        they were begun under another grammar than the reader's (``session_grammar``); else nothing."""
        older = any(event.kind == "reflected" for event in events)
        begun = session_grammar(events)
        if older or (begun is not None and begun != self._reader.grammar):
            self._stale, self._fillable = True, False
            raise OlderLog if older else SessionGrammarChanged

    def _fail(self) -> None:
        """Mark the waiting turn failed (no fill may follow) and count it among the failed turns in a row."""
        self._failed, self._fillable = True, False
        self._failures += 1

    def _fail_turn(self, said: Event | None) -> None:
        """``_fail``, and mark the turn ``said`` (logged, then not read) with a ``failed`` event, so that it answers
        nothing live or on replay. Nothing is marked when the turn was never logged (``said`` is None) or its grade
        was (the turn was read: the failure came after). When the marker cannot be written it is kept for the next
        ``turn()``, which writes it before logging its own turn. Never raises."""
        self._fail()
        if said is None:
            return
        try:
            self._mark_failed(self._events(), said.seq)
        except Exception as exc:
            self._unmarked = said.seq
            log.warning(
                "harness: a failed turn could not be marked (%s); it is marked before the next turn",
                type(exc).__name__,
            )

    def _mark_failed(self, events: list[Event], seq: int) -> None:
        """Append the ``failed`` event of the turn ``seq`` to the log (whose events are ``events``), unless that turn
        is not on the log or already has a ``failed`` or ``graded`` event."""
        logged = any(event.kind == "said" and event.seq == seq for event in events)
        if logged and not _marked(events, seq):
            self._log.append(self._event("failed", seq=_next_seq(events), turn=seq))

    def _failure_move(self) -> Move:
        """The failure line, or the unavailable close once ``MAX_FAILED_TURNS`` turns in a row have failed."""
        if self._failures >= MAX_FAILED_TURNS:
            return Move("close", text=UNAVAILABLE_LINE)
        return Move("failed", text=FAILED_LINE)

    # -- reading and folding ------------------------------------------------------------------------------------------

    def _read(self, text: str, asked: Key | None) -> list[Read]:
        """``reader.read`` through the harness's cache; a read that raises is not cached."""
        key = (text, asked)
        found = self._cache.get(key)
        if found is None:
            found = self._reader.read(text, asked)
            self._cache[key] = found
        return list(found)

    def _fold(self, events: list[Event]) -> SessionState:
        return fold(events, self._read, self._topic)

    def _events(self) -> list[Event]:
        return sorted(self._log.events(self._session), key=lambda event: event.seq)

    def _event(
        self,
        kind: EventKind,
        *,
        seq: int,
        text: str | None = None,
        state: str | None = None,
        about: str | None = None,
        span: tuple[int, int] | None = None,
        model: str | None = None,
        to: str | None = None,
        turn: int | None = None,
        grade: str | None = None,
        constructions: tuple[str, ...] | None = None,
        grammar: str | None = None,
        lines: tuple[Line, ...] | None = None,
        reply: str | None = None,
        answers: tuple[Answer, ...] | None = None,
        chosen: bool | None = None,
    ) -> Event:
        return Event(
            kind=kind,
            session=self._session,
            person=self._person,
            topic=self._topic,
            seq=seq,
            text=text,
            state=state,
            about=about,
            span=span,
            model=model,
            to=to,
            turn=turn,
            grade=grade,
            constructions=constructions,
            grammar=grammar,
            lines=lines,
            reply=reply,
            answers=answers,
            chosen=chosen,
        )

    # -- keys and identities ------------------------------------------------------------------------------------------

    def _asked_key(self, event: Event) -> Key | None:
        """The ``asked`` the fold reads the turn after ``event`` with: None for a state outside the schema."""
        return _asked_in(self._topic_key, event)

    def _identity(
        self, state: str, about: str, turn: int, text: str, to: str | None
    ) -> Identity:
        """An entry's identity as ``state.identity`` computes it, from its parts."""
        return _identity_in(self._topic_key, state, about, turn, text, to)

    def _entries(self) -> list[Fill]:
        """Every entry of the latest fold: the placed ones by key, then the unattached ones."""
        placed = [fill for fills in self._state.fills.values() for fill in fills]
        return [*placed, *self._state.unattached]

    def _context(self, unread: list[str]) -> TurnContext:
        """What the agent learns from the start or turn just read: the new entries and what they echo, the open keys
        and the turn's ``unread`` sentences."""
        fills = self._new_fills()
        return TurnContext(
            fills=fills,
            cited=self._cited(fills),
            open=self._state.open(),
            unread=unread,
            failed=False,
        )

    def _new_fills(self) -> list[Fill]:
        entries = self._entries()
        new = [fill for fill in entries if identity(fill) not in self._known]
        self._known.update(identity(fill) for fill in entries)
        return new

    def _cited(self, fills: list[Fill]) -> list[Any]:
        """The categories ``cited`` gives for each of ``fills``, in order, without duplicates; [] without ``cited``."""
        out: list[Any] = []
        if self._cite is None:
            return out
        for fill in fills:
            for category in self._cite(fill):
                if category not in out:
                    out.append(category)
        return out

    def _resolve(self, same: Identity) -> Fill:
        """The entry an admitted fill became: the one with its identity or, when the fold dropped it as a repeat, the
        held entry with its key, words and target from an earlier turn."""
        entries = self._entries()
        found = next((fill for fill in entries if identity(fill) == same), None)
        if found is not None:
            return found
        state, about, turn, words, to = same
        held = [
            fill
            for fill in entries
            if (identity(fill)[:2], identity(fill)[3:]) == ((state, about), (words, to))
            and fill.turn < turn
            and fill.status != "withdrawn"
        ]
        if not held:
            raise RuntimeError("an admitted agent fill is missing from the fold")
        return held[0]

    # -- grading ------------------------------------------------------------------------------------------------------

    def _grade(
        self, before: list[Event], said: Event, after: list[Event]
    ) -> list[Event]:
        """Log what the turn ``said`` (appended after ``before``; ``after`` are its record and grades already on the
        log) lacks, right after it, and return what was appended. Nothing for a turn whose move put nothing to the
        person (``state.put``): it answers nothing and has no record. Any other turn: its ``answered`` record
        (``answered``, decided once, here), unless it is there, then one ``graded`` event per recorded answer, taken
        from the record alone, so the record and the grades agree. Grades logged with no record before them (a log from
        before every reply was recorded): the record is completed from them when they say what was answered (one grade
        per thing put, in order, all yeses or all noes: ``_completed``), logged after them; else nothing is added (the
        turn answers nothing, and the batch counts it while it is the log's last turn). Grades already logged are not
        logged again; each one logged is recorded against its names in the standing ledger (nothing when there are
        none)."""
        appended: list[Event] = []
        listed = put(_pending(before), self._topic)
        if not listed:
            return appended
        record = next((e for e in after if e.kind == "answered"), None)
        grades = [event for event in after if event.kind == "graded"]
        if record is None and grades:
            record = self._completed(said, listed, grades, _next_seq([said, *after]))
            if record is not None:
                self._log.append(record)
                appended.append(record)
            return appended  # every answer of a completed record has its grade
        if record is None:
            reply, answers = answered(before, said.text or "", self._read, self._topic)
            record = self._event(
                "answered",
                seq=said.seq + 1,
                turn=said.seq,
                reply=reply,
                answers=answers,
            )
            self._log.append(record)
            appended.append(record)
        found: list[tuple[tuple[str, ...], Grade]] = [
            (names, cast(Grade, given)) for _, given, names in record.answers or ()
        ]
        first = record.seq + 1
        logged = len(grades)
        for at, (constructions, verdict) in enumerate(found):
            if at < logged:
                continue
            event = self._event(
                "graded",
                seq=first + at,
                turn=said.seq,
                grade=verdict,
                constructions=constructions,
                grammar=self._reader.grammar,
            )
            self._log.append(event)
            appended.append(event)
            if constructions:
                self._standing.record(constructions, verdict, self._person)
        return appended

    def _completed(
        self, said: Event, listed: Sequence[Line], grades: Sequence[Event], seq: int
    ) -> Event | None:
        """The ``answered`` record of the turn ``said`` that its ``grades`` (logged with no record) say, at ``seq``:
        when there is one grade per line ``listed`` (what the move put), every grade known and all of them yeses (the
        reply was a yes) or all noes (a no that answered every line), the answer at each line's place is that line's
        grade and names, in order. None when the grades do not say it (fewer grades than lines: which lines a no named,
        or what a yes's missing grades were, is not known)."""
        given = [event.grade for event in grades]
        if len(given) != len(listed) or not all(g in GRADES for g in given):
            return None
        yes = all(g in YESES for g in given)
        if not yes and any(g in YESES for g in given):
            return None
        answers = tuple(
            (at, event.grade or "", event.constructions or ())
            for at, event in enumerate(grades)
        )
        return self._event(
            "answered",
            seq=seq,
            turn=said.seq,
            reply="yes" if yes else "no",
            answers=answers,
        )

    # -- the move -----------------------------------------------------------------------------------------------------

    def _offered(self, events: list[Event]) -> list[tuple[Key, Fill | None]]:
        """The open keys the next question may be about (``policy.probes``: ranked, at most ``MAX_PLACES``), each with
        the entry a question about it carries (``_carried``); [] once a recap was given or the questions are spent."""
        if any(event.kind == "recap" for event in events):
            return []
        counts = Counter(
            key
            for event in events
            if event.kind == "asked" and (key := self._asked_key(event)) is not None
        )
        return [
            (key, self._carried(key))
            for key in probes(self._state, counts, self._budget)
        ]

    def _question(self, events: list[Event], choice: int | None) -> Move | None:
        """The question about the place at ``choice`` among those offered (``_offered``), or about the first when
        ``choice`` is None or out of range (the one range guard), carrying the reading it follows from, logged with
        whether the place was the agent's choice (``chosen``); None when no place is offered."""
        offered = self._offered(events)
        if not offered:
            return None
        at = choice if choice is not None and 0 <= choice < len(offered) else None
        key, entry = offered[at or 0]
        words, turn = (entry.text, entry.turn) if entry is not None else (None, None)
        self._log.append(
            self._event(
                "asked",
                seq=_next_seq(events),
                state=key[0],
                about=key[1],
                text=words,
                turn=turn,
                grammar=self._reader.grammar,
                chosen=at is not None,
            )
        )
        return Move("ask", key[0], key[1], quote=words)

    def _carried(self, key: Key) -> Fill | None:
        """The entry a question about ``key`` carries: the current entry of the key it hangs under, unless it was
        rejected (``reopened``); None for the meaning, which hangs under nothing."""
        parent = parent_key(self._state.topic, key)
        if parent is None:
            return None
        entry = self._state.current(*parent)
        if entry is None or entry.status == "reopened":
            return None
        return entry

    def _recap_or_close(self, events: list[Event]) -> Move:
        """The recap due (module docstring), logged, or else the close (``closed`` logged once per session)."""
        recaps = [event for event in events if event.kind == "recap"]
        record = _record_of(events, recaps[-1]) if recaps else None
        # another recap after any reply but a yes: a no that named a line, a no that named none (then it asks which),
        # or a turn that is no reply at all ("Yeah": the lines are given again, the closing line asking for a yes);
        # never once the session was closed after its last recap (a member check given by place is asked once)
        closed = bool(recaps) and any(
            event.kind == "closed" and event.seq > recaps[-1].seq for event in events
        )
        again = (
            record is not None
            and len(recaps) < MAX_RECAPS
            and record.reply != "yes"
            and not closed
        )
        listed = recap_lines(self._state) if again or not recaps else ()
        if listed:
            event = self._event(
                "recap",
                seq=_next_seq(events),
                lines=listed,
                grammar=self._reader.grammar,
            )
            self._log.append(event)
            return _recap_move([*events, event], event, self._state)
        if not any(event.kind == "closed" for event in events):
            self._log.append(
                self._event(
                    "closed", seq=_next_seq(events), grammar=self._reader.grammar
                )
            )
        return Move("close", text=CLOSING_LINE)
