"""A person's view of a finished session and their member check of it: the lines a page shows them, in their own
words (``lines``, ``layout``, ``parents``), whether the view is open for a check (``due``), and the check itself
(``member_check``), which writes the lines as shown (a ``recap`` event) and what the person answered (the ``answered``
record) to the session's log. The fold and the batch read that record and never this module's rule again. Nothing
here is part of an interview: it runs over a closed session's log and a reader.

The lines (``lines``). A line is a statement (``analysis.statements``: the readings of one state and one turn whose
words overlap are one statement, and one of them stands): every statement of the session that counts, once, as the
identity's parts ``(state, about, turn, text, to)`` (``log.Line``) of the entry that stands for it. Readings of the
same words at two places (a meaning and a reason) are two statements, so two lines. The order is the tree's, walked
over every placed entry whose status is ``proposed`` or ``confirmed`` (not a rejected, ``reopened``, one, not a
withdrawn one, and not an unattached one); an entry that does not stand for its statement is then left out where it
was, and nothing else moves. The walk: the topic's meaning, then each position key, in the order its first entry
arrived, with what hangs under it (its reasons, then its objections, conditions and links), each key's entries in
order of arrival. An example is keyed by its subject, which every reason on that subject shares, so the model ties it
to no one reason: its own reason is taken to be the latest reason on its subject (whatever that reason's status) given
in or before the example's turn (the first one when there is none), and it is listed right after it. A line whose
parent is not walked is an orphan: a subtree whose position or reason has no such entry (all rejected or withdrawn,
the key still live) comes after every other line, and an example whose own reason is not walked comes last; each at
the top level, so no other line's children follow it. A provisional entry (a form on trial read it), an agent's and a
reply entry are listed like any other. The other readings of a line's statement are its rivals (``rivals``).

The depths (``layout``): a line sits one level under the line it hangs under (an example under its own reason alone),
and at the top level when that line is not listed before it, never under another line. The graph (``parents``) hangs
each line from the same line, except a meaning and a position, which hang from the topic, as does every line whose
parent is not listed before it. A page shows the words, the person's own (the bound span), with no paraphrase and no
link target (the agent gives a link's target without quoting the turn).

The member check (``member_check``). The person saw every line and said which are not quite theirs, by place: a page
that knows which line they mean gives the places of the lines they reject and, for any of them, what they would say
instead. A reply to a line is a reply to its statement: a rejected line's rivals are rejected with it, or one of them
would stand and come back at the next analysis without ever having been shown; a line left as it is is confirmed, and
its rivals are left as they are. In one write (``InputLog.extend``: the whole check reaches the log, or none of it) it
logs:

* a ``recap`` event: the lines as they were shown, with the reader's grammar hash, then the rivals of the lines the
  person rejected (never shown: the lines of the statements they rejected), and how many lines were shown
  (``lines_shown``: the first ones);
* a ``said`` event with no text: the person's answer, with no words invented for them;
* its ``answered`` record: one answer per line of the ``recap`` event, its place, its grade (``checked``) and the
  construction names the grade credits or debits (those on the receipt of the line's entry; none when the agent read
  it, alone or as well). A line left as it is is confirmed (``grade.CONFIRMED``); a rejected one is a ``correction``
  when the forms read what the person would say instead, at the line's place, as other words for the line's key (or,
  for a link, another target), else a ``rejection``. A rival is a ``rejection`` and names no construction: the person
  did not see its words, so its rejection is no evidence about the form that read them;
* one ``graded`` event per answer: the grades are these events and nothing else (``grade.fold_grades`` reads them);
* per correction, the person's own turn: an ``asked`` event at the line's place (its state and ``about``; its
  ``text`` and ``turn`` name the line it replaces: the line shown, never a rival, so one statement has one correction)
  and a ``said`` event holding their words, which the fold reads there, so its reading takes the rejected line's
  place. One that holds no reading there is still logged, and the line stays rejected: the next analysis reads it.

The fold applies the record and nothing else: a confirmed line is confirmed, a corrected one withdrawn, a rejected one
(a rival included) reopened, and neither of the last two counts. Everything is read before the write, so a check the
engine cannot read now logs nothing.

A check recorded before a line was a statement named the lines of a longer list, one per reading, by their places in
it. It reads back as it did: the fold, the showings (``showings``) and the corrections take the lines from the
``recap`` event the check wrote, never from ``lines`` as it is now. Its view now lists, of the lines the longer list
would hold, the one that stands for each statement: a line the person has answered stays answered (``due``), so the
shorter list never opens a view again, and a reading they left beside a rejected one may now be the line shown.

When a view is open for a check (``due``): the session is closed, the view holds a line, and either the person has
answered no showing of it yet, or a later analysis changed it: the showing they answered last came before the latest
analysis that covered the session (that analysis read it), and the view holds a line no showing they answered holds.
A showing's lines are the ones it showed and, after them, the rivals rejected with a rejected line, which it did not
show; ``due`` counts both as answered, which changes nothing, since a rejected rival is reopened on every fold and so
is never listed again. An analysis can change a view under the same grammar (it notes a reading of a correction no form read), so an
analysis is named by what it read of the session, not by a grammar hash. So one check per showing that changed.

The corrections (``corrections``): each turn a member check logged for a correction, with whether a reading from it
stands at its line's place; one that holds none is shown on my view as the person's own words until an analysis reads
it (``study analyse``: the forms, else the analyst's note).
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence

from construction_games.analysis.statements import Statement, statements
from construction_games.interview.grade import CONFIRMED, Grade
from construction_games.interview.log import Answer, Event, InputLog, Line
from construction_games.interview.reader import Reader
from construction_games.interview.schema import PARENT, STATES, TOOL_STATE
from construction_games.interview.state import (
    Fill,
    Identity,
    Key,
    Read,
    SessionState,
    closed,
    fold,
    identity,
    paired,
    records,
    squash,
)

__all__ = [
    "CheckRefused",
    "checked",
    "corrections",
    "due",
    "identity_of",
    "layout",
    "line_of",
    "lines",
    "member_check",
    "parents",
    "rivals",
    "showings",
]


class CheckRefused(RuntimeError):
    """The member check cannot be given now, or names a place that is not a rejected line of the view. A fixed
    message, never the person's words."""


def line_of(fill: Fill) -> Line:
    """``fill``'s identity parts, as a view lists it."""
    return (fill.state, fill.about, fill.turn, fill.text, fill.to)


def _key(topic: str, state: str, about: str) -> Key:
    """As the fold keys it: the meaning by the topic (squashed), any other state by its squashed ``about``."""
    return (state, squash(topic)) if state == "meaning" else (state, squash(about))


def identity_of(line: Line, topic: str) -> Identity:
    """The identity (``state.identity``) of the entry ``line`` names, in a session on ``topic``."""
    state, about, turn, words, to = line
    target = to if state == "link" else None
    return (
        *_key(topic, state, about),
        turn,
        squash(words),
        squash(target or "") or None,
    )


def _listed(state: SessionState, key: Key) -> list[Fill]:
    """The placed entries of ``key`` a view lists: proposed or confirmed, in order of arrival."""
    return [
        fill
        for fill in state.fills.get(key, [])
        if fill.status in ("proposed", "confirmed")
    ]


def lines(state: SessionState, events: Sequence[Event]) -> tuple[Line, ...]:
    """The lines of the view of ``state``, folded from the session ``events`` (see the module docstring): one per
    statement that counts (``analysis.statements``), the entry that stands for it, in the tree's order."""
    return _lines(state, statements(state, events))


def _lines(state: SessionState, found: Sequence[Statement]) -> tuple[Line, ...]:
    """The lines of the view of ``state`` whose statements are ``found``: the walk's entries (``_walk``) that stand
    for a statement that counts, in the walk's order."""
    stands = {identity(statement.fill) for statement in found if statement.counts}
    return tuple(line_of(fill) for fill in _walk(state) if identity(fill) in stands)


def _walk(state: SessionState) -> list[Fill]:
    """Every placed entry of ``state`` a view could list (``_listed``), once, in the tree's order (see the module
    docstring)."""
    main: list[Fill] = []
    orphans: list[
        Fill
    ] = []  # subtrees whose parent has no line listed: at the top level, after the rest
    loose: list[
        Fill
    ] = []  # examples whose own reason is not listed: at the top level, last

    def walk(key: Key, sink: list[Fill]) -> None:
        if key[0] == "reason":
            every = state.fills.get(key, [])
            shown = _listed(state, key)
            examples = _listed(state, ("example", key[1]))
            for reason in shown:
                sink.append(reason)
                sink.extend(e for e in examples if _own_reason(e, every) is reason)
            loose.extend(
                e
                for e in examples
                if all(_own_reason(e, every) is not reason for reason in shown)
            )
            return
        own = _listed(state, key)
        sink.extend(own)
        if key[0] == "meaning":
            children = [found for found in state.fills if found[0] == "position"]
        else:
            children = [
                (child, key[1])
                for child in STATES
                if PARENT[child] == key[0] and (child, key[1]) in state.fills
            ]
        for child in children:
            walk(child, sink if own else orphans)

    if state.topic:
        walk(("meaning", state.topic), main)
    return [*main, *orphans, *loose]


def rivals(
    state: SessionState, events: Sequence[Event], line: Line
) -> tuple[Line, ...]:
    """The lines of the other entries of ``line``'s statement (``analysis.statements``: readings of one state and one
    turn whose words overlap), in order of arrival; none when it has none."""
    return _rivals(statements(state, events), line, state.topic)


def _rivals(found: Sequence[Statement], line: Line, topic: str) -> tuple[Line, ...]:
    """The lines of the other entries of the statement among ``found`` that holds the entry ``line`` names."""
    same = identity_of(line, topic)
    for statement in found:
        if any(identity(fill) == same for fill in statement.fills):
            return tuple(
                line_of(fill) for fill in statement.fills if identity(fill) != same
            )
    return ()


def _own_reason(example: Fill, reasons: Sequence[Fill]) -> Fill | None:
    """The reason an example belongs to, among every reason on its subject (``reasons``, whatever their status): the
    latest given in or before its turn, else the first; None when there is none."""
    given = [reason for reason in reasons if reason.turn <= example.turn]
    return given[-1] if given else (reasons[0] if reasons else None)


def layout(state: SessionState, listed: Sequence[Line]) -> tuple[int, ...]:
    """Each line's depth in the view ``listed`` (``lines``) of a session whose state is ``state``: one more than the
    line it hangs under when that line is listed before it, else 0 (the top level). A position hangs under a meaning
    line, a reason, objection, condition or link under a position line on its subject, and an example under its own
    reason (``_own_reason``, among every reason on its subject in ``state``), never under another reason."""
    depths: list[int] = []
    for under in _under(state, listed):
        depths.append(0 if under is None else depths[under] + 1)
    return tuple(depths)


def parents(state: SessionState, listed: Sequence[Line]) -> tuple[int | None, ...]:
    """For each line of the view ``listed`` (``lines``) of a session whose state is ``state``, the place in ``listed``
    of the line it hangs from in the graph, or None for the topic: a meaning and a position hang from the topic; a
    reason, objection, condition or link from its position line, and an example from its own reason, as ``layout``
    places them; any line whose parent is not listed (before it) from the topic. So a parent always comes before its
    children."""
    return tuple(
        None if line[0] in ("meaning", "position") else under
        for line, under in zip(listed, _under(state, listed), strict=True)
    )


def _under(state: SessionState, listed: Sequence[Line]) -> list[int | None]:
    """For each line of ``listed``, the place of the line it hangs under (``layout``) when that line is listed before
    it, else None."""
    at_line: dict[Line, int] = {}
    found: list[int | None] = []
    for at, line in enumerate(listed):
        _ = at_line.setdefault(line, at)
        parent: int | None
        if line[0] == "example":
            every = state.fills.get(("reason", squash(line[1])), [])
            example = next(
                (
                    f
                    for f in state.fills.get(("example", squash(line[1])), [])
                    if line_of(f) == line
                ),
                None,
            )
            own = _own_reason(example, every) if example is not None else None
            parent = at_line.get(line_of(own)) if own is not None else None
        else:
            parent = _parent_at(listed, at)
        found.append(None if parent is None or parent >= at else parent)
    return found


def _parent_at(listed: Sequence[Line], at: int) -> int | None:
    """The place in ``listed`` of the line the line at ``at`` hangs under, when one is listed before it: for a
    position, a meaning line; for any other state, a line of its parent key (the parent state, the same ``about``)."""
    state, about = listed[at][0], squash(listed[at][1])
    parent = PARENT.get(state)
    if parent is None:
        return None
    for before in range(at - 1, -1, -1):
        other = listed[before]
        if other[0] == parent and (parent == "meaning" or squash(other[1]) == about):
            return before
    return None


def checked(
    listed: Sequence[Line],
    rejected: Collection[int],
    corrections: Mapping[int, Sequence[Read]],
    topic: str,
) -> tuple[Grade, ...]:
    """How a member check grades the view ``listed``, one grade per line, in order: a line whose place is not in
    ``rejected`` is confirmed (``grade.CONFIRMED``); a rejected one is a ``correction`` when the reads of the person's
    correction for it (``corrections``, by place, read at the line's place) hold a reading with the line's key and
    other words (or, for a link, another target), else a ``rejection``."""
    return tuple(
        CONFIRMED
        if at not in rejected
        else "correction"
        if _fills_otherwise(topic, corrections.get(at, ()), line)
        else "rejection"
        for at, line in enumerate(listed)
    )


def _fills_otherwise(topic: str, reads: Sequence[Read], line: Line) -> bool:
    """Whether one of the effects of ``reads`` (one with words) has ``line``'s key and other words, or for a link
    another target, than ``line``."""
    key = _key(topic, line[0], line[1])
    said = (squash(line[3]), squash(line[4] or "") or None)
    for effect in (effect for read in reads for effect in read.effects):
        state = TOOL_STATE.get(effect.tool)
        if state is None or not squash(effect.text):
            continue
        if _key(topic, state, effect.about) != key:
            continue
        target = (squash(effect.to or "") or None) if state == "link" else None
        if (squash(effect.text), target) != said:
            return True
    return False


def showings(events: Sequence[Event]) -> list[Event]:
    """The showings of the session ``events`` the person answered: its ``recap`` events whose answer is recorded
    (``state.paired``, ``state.records``), in order."""
    recorded = records(events)
    return [
        move
        for turn, move in paired(events)[0].items()
        if move is not None and move.kind == "recap" and turn in recorded
    ]


def due(events: Sequence[Event], shown: Sequence[Line], since: int) -> bool:
    """Whether the view ``shown`` (``lines`` of the session ``events`` as the reader there is reads it) is open for a
    member check (see the module docstring): one check per showing that changed. ``since`` names the latest analysis
    that covered the session: the ``seq`` of the last event of it that analysis read. A showing answered after it was
    answered under that analysis; one it read came before it. A line is answered when a showing the person answered
    holds it: among the lines it showed, or among the rivals after them (never listed again)."""
    if not closed(events) or not shown:
        return False
    answered = showings(events)
    if not answered:
        return True
    if answered[-1].seq > since:
        return False
    topic = events[0].topic
    seen = {identity_of(line, topic) for move in answered for line in move.lines or ()}
    return any(identity_of(line, topic) not in seen for line in shown)


def corrections(
    events: Sequence[Event], state: SessionState
) -> list[tuple[Event, Event, bool]]:
    """The corrections the person wrote at the session's member checks, in order: each turn after the close that
    answers a correction's place (an ``asked`` event after the close, naming the line it replaces) and holds words,
    as that ``asked`` event, the ``said`` event and whether a reading from that turn stands at that place in
    ``state`` (proposed or confirmed: a form's reading, or the analyst's note of it)."""
    said = {event.seq: event for event in events if event.kind == "said"}
    end = next((event.seq for event in events if event.kind == "closed"), None)
    found: list[tuple[Event, Event, bool]] = []
    for turn, move in paired(events)[0].items():
        if end is None or move is None or move.kind != "asked" or move.seq < end:
            continue
        if not (said[turn].text or "").strip():
            continue
        place = _key(state.topic, move.state or "", move.about or "")
        read = any(
            fill.turn == turn and fill.status in ("proposed", "confirmed")
            for fill in state.fills.get(place, [])
        )
        found.append((move, said[turn], read))
    return found


def member_check(
    log: InputLog,
    session: str,
    reader: Reader,
    rejected: Collection[int],
    corrections: Mapping[int, str],
    since: int,
) -> None:
    """The person's member check of the session ``session`` of ``log``, as ``reader`` reads it (see the module
    docstring): ``rejected`` the places, among the lines of its view (``lines``), of the lines the person says are not
    quite theirs (none: that is their view); ``corrections`` what they would say instead, by place, for any of them;
    ``since`` the last ``seq`` of the session the latest analysis that covered it read (``due``). Every line left as
    it is is confirmed; a rejected line's rivals (``rivals``) are rejected with it. ``CheckRefused``, with nothing
    logged, unless the view is open for a check (``due``), and for a place that is not a line or a correction of a
    line not rejected; ``EngineUnavailable``, with nothing logged, when the session or a correction cannot be read
    now; whatever the one write raises, with nothing logged."""
    events = sorted(log.events(session), key=lambda event: event.seq)
    topic = events[0].topic if events else ""
    held: dict[tuple[str, Key | None], list[Read]] = {}

    def read(text: str, asked: Key | None) -> list[Read]:
        if (text, asked) not in held:
            held[(text, asked)] = reader.read(text, asked)
        return list(held[(text, asked)])

    state = fold(events, read, topic)
    found = statements(state, events)
    shown = _lines(state, found)
    if not due(events, shown, since):
        raise CheckRefused("the view is not open for a member check")
    places = set(rejected)
    if any(not 0 <= at < len(shown) for at in places) or any(
        at not in places for at in corrections
    ):
        raise CheckRefused("a place is not a rejected line of the view")
    given = {at: text for at, text in sorted(corrections.items()) if text.strip()}
    # every read first (each correction at its line's place, the answer's no words): nothing is logged before
    reads = {
        at: read(text, _key(topic, shown[at][0], shown[at][1]))
        for at, text in given.items()
    }
    _ = read("", None)
    entries = {
        identity(entry): entry for fills in state.fills.values() for entry in fills
    }
    # the readings of each rejected line's statement that the view did not show: rejected with it, after the lines
    # shown, by no construction's credit (the person did not see their words)
    with_them = tuple(
        rival for at in sorted(places) for rival in _rivals(found, shown[at], topic)
    )
    answers: tuple[Answer, ...] = (
        *(
            (at, grade, _credited(entries.get(identity_of(line, topic))))
            for at, (line, grade) in enumerate(
                zip(shown, checked(shown, places, reads, topic), strict=True)
            )
        ),
        *((len(shown) + at, "rejection", ()) for at in range(len(with_them))),
    )
    first = max((event.seq for event in events), default=0) + 1
    said = first + 1

    def event(kind: str, seq: int, **fields: object) -> Event:
        return Event(kind, session, events[0].person, events[0].topic, seq, **fields)  # pyright: ignore[reportArgumentType]

    check = [
        event(
            "recap",
            first,
            lines=(*shown, *with_them),
            lines_shown=len(shown),
            grammar=reader.grammar,
        ),
        event("said", said),  # the person said no words
        event(
            "answered",
            said + 1,
            turn=said,
            reply="no" if places else "yes",
            answers=answers,
        ),
        *(
            event(
                "graded",
                said + 2 + at,
                turn=said,
                grade=grade,
                constructions=names,
                grammar=reader.grammar,
            )
            for at, grade, names in answers
        ),
    ]
    for at, text in given.items():
        state_name, about, turn, words, _ = shown[at]
        at_seq = check[-1].seq + 1
        check += [
            event(
                "asked",
                at_seq,
                state=state_name,
                about=about,
                text=words,
                turn=turn,
                grammar=reader.grammar,
            ),
            event("said", at_seq + 1, text=text),
        ]
    log.extend(check)


def _credited(entry: Fill | None) -> tuple[str, ...]:
    """The construction names a grade of ``entry`` credits or debits: those on its receipt; none when there is no such
    entry, no construction read it, or the agent read it as well (``Fill.also_agent``: the person answered the agent's
    reading, so no construction earned it, not even the form a batch grew from that very fill)."""
    if entry is None or entry.receipt is None or entry.also_agent:
        return ()
    return entry.receipt.constructions
