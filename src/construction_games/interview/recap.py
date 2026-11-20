"""The recap: what the interviewer took from a session, listed once before the close for the person to confirm or fix,
and how the person's reply answers and grades each line. Pure. The harness decides what a reply answered when the
reply is given (``verdicts``) and logs it as the reply's ``answered`` record; the fold, the batch and a resume read that
record and never this module's rule again, so another grammar never moves a reply onto other lines.

The lines (``lines``). Every placed entry of the session whose status is ``proposed`` or ``confirmed`` (not a rejected,
``reopened``, one, not a withdrawn one, and not an unattached one), once, as its identity's parts ``(state, about,
turn, text, to)`` (``log.Line``), grouped the way the tree reads: the topic's meaning, then each position key, in the
order its first entry arrived, with what hangs under it (its reasons, then its objections, conditions and links), each
key's entries in order of arrival. An example is keyed by its subject, which every reason on that subject shares, so
the model ties it to no one reason: its own reason is taken to be the latest reason on its subject (whatever that
reason's status) given in or before the example's turn (the first one when there is none), and it is listed right
after it. A line whose parent is not listed is an orphan: a subtree whose position or reason has no listed line (all
rejected or withdrawn, the key still live) comes after every other line, and an example whose own reason is not listed
comes last; each at the top level, so no other line's children follow it. A provisional entry (a form on trial read
it), an agent's and a reply entry are listed like any other.

The text (``recap_text``): ``RECAP_OPENING`` (``RECAP_WHICH`` for a recap given after a no that named no line), one row
per line, ``RECAP_CLOSING``. A row is the line's words in curly quotes, indented two spaces under the line it hangs
under (``layout``: an example under its own reason alone), and at the top level when that line is not listed, never
under another line. The words are the person's own (the bound span), with no label, no paraphrase and no link target
(the agent gives a link's target without quoting the turn).

The reply (``recap_answers``, graded by ``verdicts``). The reply turn is read like any other turn, with no asked state.
Its reply word is that of its first sentence read as a reply, after only leading sentences the kernel applied no root
to (``state.reply_of``):

* ``yes``: every line is confirmed. A line is ``elaborated_yes`` when a reading of the reply hangs under it (the
  reading's parent key is the line's key: a position under the meaning, a reason under a position, an example under a
  reason), else ``bare_yes``. A reading that only says a listed line's words again (its key, words and target) adds
  nothing. Every line of the parent key is elaborated, as the tree hangs a child under its parent's key.
* ``no``: the lines the reply names are answered, and no other. When the reply holds text in curly quotes (“…”, as a
  page's per-line button sends a line's words), a line is named only when a quoted text is exactly that line's words
  (case, spacing, and the punctuation at either end aside), and in no other way, so a quoted line names that line and
  no other, even when one line's words hold another's. With no quoted text, a reply names a line when its text holds
  the line's words as whole words (case and spacing aside: ``state.squash``), or when its reading fills the line's key
  with other words (or, for a link, another target) and no other line has that key. A named line is a ``correction``
  when the reply fills its key with other words, else a ``rejection``: ``grade.grade``'s rule. A no that
  names no line answers nothing (the harness then gives a recap that asks which line is wrong).
* no reply word: nothing is answered (the harness gives the recap again, within ``MAX_RECAPS``).

What the added words of a yes can attach to. The reply is read with no asked state (a recap asks about no one state),
so an answer form (a form that reads only when its state was asked, such as ``because of {Y}``) never reads there: "yes,
because of the handoffs" is a bare yes for every line. Only a full form (one that names its subject, "the release
matters because of the handoffs") can hang a reading under a line and make that line elaborated.

Not handled. Each of these answers less than the person meant: a line named by its place ("the second one") or by a
paraphrase of its words; a correction of a key two lines share that quotes neither; a yes that takes part of a line
back ("yes, but not the last part"); a yes the grammar does not read as one ("Yeah.", "Correct.": only "yes" and "no"
are replies, ledger K12, and a sentence like "That's right." is skipped as unread; such a turn gets the recap again).
And two answer a line the person did not mean: a no that names a line in order to keep it ("no, too slow is right,
the rest is not") rejects that line; and a sentence that opens with "No" the reader peels off as a reply, first or
after sentences no root read, is a no (ledger K11): "No one asked me", "No team owns the handoffs", "That's right. No
one asked me before.", and "Hmm. No, wait. <the view restated>", which rejects the restated lines.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from typing import Literal, NamedTuple, cast

from construction_games.interview.grade import Grade, grade
from construction_games.interview.log import Line
from construction_games.interview.schema import PARENT, STATES, TOOL_STATE
from construction_games.interview.state import (
    Effect,
    Fill,
    Identity,
    Key,
    Read,
    SessionState,
    reply_of,
    squash,
)

__all__ = [
    "MAX_RECAPS",
    "RECAP_CLOSING",
    "RECAP_OPENING",
    "RECAP_WHICH",
    "Verdict",
    "checked",
    "identity_of",
    "layout",
    "line_of",
    "lines",
    "recap_answers",
    "recap_text",
    "verdicts",
]

#: a session is given at most this many recaps: the first, and one more after each reply that said no
MAX_RECAPS = 3
RECAP_OPENING = (
    "Before we finish, here is what I took from what you said, in your own words:"
)
#: one sentence that asks for the words the grammar reads: yes if this is the person's view, or no and which part is
#: not right (only "yes" and "no" are replies: ledger K12)
RECAP_CLOSING = (
    "If this is your view, say yes; if not, say no and which part is not right."
)
#: the opening of a recap given after a no that named no line: it asks which line is wrong
RECAP_WHICH = "Which of these did I get wrong? Here is again what I took from what you said, in your own words:"


class Verdict(NamedTuple):
    """How a reply to the recap answered one line."""

    line: Line
    grade: Grade


def line_of(fill: Fill) -> Line:
    """``fill``'s identity parts, as a recap lists it."""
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
    """The placed entries of ``key`` a recap lists: proposed or confirmed, in order of arrival."""
    return [
        fill
        for fill in state.fills.get(key, [])
        if fill.status in ("proposed", "confirmed")
    ]


def lines(state: SessionState) -> tuple[Line, ...]:
    """The lines of the recap of ``state`` (see the module docstring)."""
    main: list[Line] = []
    orphans: list[
        Line
    ] = []  # subtrees whose parent has no line listed: at the top level, after the rest
    loose: list[
        Line
    ] = []  # examples whose own reason is not listed: at the top level, last

    def walk(key: Key, sink: list[Line]) -> None:
        if key[0] == "reason":
            every = state.fills.get(key, [])
            shown = _listed(state, key)
            examples = _listed(state, ("example", key[1]))
            for reason in shown:
                sink.append(line_of(reason))
                sink.extend(
                    line_of(e) for e in examples if _own_reason(e, every) is reason
                )
            loose.extend(
                line_of(e)
                for e in examples
                if all(_own_reason(e, every) is not reason for reason in shown)
            )
            return
        own = _listed(state, key)
        sink.extend(line_of(fill) for fill in own)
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
    return (*main, *orphans, *loose)


def _own_reason(example: Fill, reasons: Sequence[Fill]) -> Fill | None:
    """The reason an example belongs to, among every reason on its subject (``reasons``, whatever their status): the
    latest given in or before its turn, else the first; None when there is none."""
    given = [reason for reason in reasons if reason.turn <= example.turn]
    return given[-1] if given else (reasons[0] if reasons else None)


def layout(state: SessionState, listed: Sequence[Line]) -> tuple[int, ...]:
    """Each line's depth in the recap of ``listed`` (``lines``, or a logged recap's lines) of a session whose state is
    ``state``: one more than the line it hangs under when that line is listed before it, else 0 (the top level). A
    position hangs under a meaning line, a reason, objection, condition or link under a position line on its subject,
    and an example under its own reason (``_own_reason``, among every reason on its subject in ``state``), never under
    another reason."""
    at_line: dict[Line, int] = {}
    depths: list[int] = []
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
        depths.append(0 if parent is None or parent >= at else depths[parent] + 1)
    return tuple(depths)


def recap_text(
    listed: Sequence[Line], which: bool = False, depths: Sequence[int] | None = None
) -> str:
    """What the interviewer says for the recap of ``listed`` (see the module docstring); ``which`` for a recap given
    after a no that named no line; ``depths`` each line's depth (``layout``). Without ``depths`` they are worked out
    from the lines alone, an example hanging under the nearest reason line on its subject before it: right for lines
    with no example whose own reason is not listed (the harness always passes ``layout``)."""
    if depths is None:
        depths = []
        for at in range(len(listed)):
            parent = _parent_at(listed, at)
            depths.append(0 if parent is None else depths[parent] + 1)
    rows = [f"{'  ' * d}- “{line[3]}”" for d, line in zip(depths, listed, strict=True)]
    return "\n".join([RECAP_WHICH if which else RECAP_OPENING, *rows, RECAP_CLOSING])


def _parent_at(listed: Sequence[Line], at: int) -> int | None:
    """The place in ``listed`` of the line the line at ``at`` hangs under, when one is listed before it: for a
    position, a meaning line; for an example, the nearest reason line on its subject before it; for any other state,
    a line of its parent key (the parent state, the same ``about``)."""
    state, about = listed[at][0], squash(listed[at][1])
    parent = PARENT.get(state)
    if parent is None:
        return None
    for before in range(at - 1, -1, -1):
        other = listed[before]
        if other[0] == parent and (parent == "meaning" or squash(other[1]) == about):
            return before
    return None


def recap_answers(
    listed: Sequence[Line], reads: Sequence[Read], text: str, topic: str
) -> tuple[tuple[int, Literal["yes", "no"]], ...]:
    """Which lines of a recap of ``listed`` the reply ``text``, read as ``reads``, answers in a session on ``topic``,
    and with what: each answered line's place in ``listed``, in order (see the module docstring)."""
    answer = reply_of(reads)
    if answer is None or not listed:
        return ()
    if answer == "yes":
        return tuple((at, "yes") for at in range(len(listed)))
    said = squash(text)
    keys = [_key(topic, line[0], line[1]) for line in listed]
    shared = Counter(keys)
    effects = [effect for read in reads for effect in read.effects]
    spans = cast(list[str], _QUOTED.findall(text))  # one group: each match is its text
    quotes = {_bare(span) for span in spans} - {""}
    named: list[tuple[int, Literal["yes", "no"]]] = []
    for at, (line, key) in enumerate(zip(listed, keys, strict=True)):
        if (
            quotes
        ):  # the reply quotes: a line is named by its words quoted, and in no other way
            if _bare(line[3]) in quotes:
                named.append((at, "no"))
            continue
        words = squash(line[3])
        contained = bool(words) and re.search(rf"(?<!\w){re.escape(words)}(?!\w)", said)
        if contained or (
            shared[key] == 1 and _fills_otherwise(topic, effects, key, line)
        ):
            named.append((at, "no"))
    return tuple(named)


#: a span of a reply in curly quotes, as a page's per-line button quotes a line's words
_QUOTED = re.compile(r"“([^“”]*)”")
#: punctuation and whitespace at either end of words, which naming a line by quotation sets aside
_EDGES = re.compile(r"^[\W_]+|[\W_]+$")


def _bare(words: str) -> str:
    """``words`` squashed (``state.squash``), without the punctuation and whitespace at either end: what a quoted span
    and a line's words are compared as ("too slow." and "too slow" are the same words)."""
    return _EDGES.sub("", squash(words))


def _fills_otherwise(
    topic: str, effects: Sequence[Effect], key: Key, line: Line
) -> bool:
    """Whether one of ``effects`` (one with words) has ``key`` and other words, or for a link another target, than
    ``line``: what makes a "no" a correction."""
    said = (squash(line[3]), squash(line[4] or "") or None)
    for effect in effects:
        state = TOOL_STATE.get(effect.tool)
        if state is None or not squash(effect.text):
            continue
        if _key(topic, state, effect.about) != key:
            continue
        target = (squash(effect.to or "") or None) if state == "link" else None
        if (squash(effect.text), target) != said:
            return True
    return False


def verdicts(
    listed: Sequence[Line], reads: Sequence[Read], text: str, topic: str
) -> tuple[Verdict, ...]:
    """How the reply ``text``, read as ``reads``, grades the recap of ``listed`` in a session on ``topic``: one verdict
    per line it answers (``recap_answers``), in the lines' order; none when it answers no line (see the module
    docstring)."""
    answered = recap_answers(listed, reads, text, topic)
    hung: set[Key] = _hung_under(listed, reads, topic) if answered else set()
    return _graded(listed, answered, hung, lambda _: reads, topic)


#: the person's "not quite" on a line given by its place (a page's member check, ``checked``): a no, as the grammar
#: reads a bare no; the reads of what they would say instead follow it, as the sentence after a typed no would
_NOT_QUITE = Read("no", (), "no", False)


def checked(
    listed: Sequence[Line],
    rejected: Sequence[int],
    corrections: Mapping[int, Sequence[Read]],
    topic: str,
) -> tuple[Verdict, ...]:
    """How a member check given by place grades the recap of ``listed`` (``Harness.member_check``): with nothing
    ``rejected``, every line, as a bare yes would (no words were added under any line); else only the lines at the
    ``rejected`` places, in the lines' order, each a correction when the reads of the person's correction for it
    (``corrections``, read at the line's place) fill its key with other words, else a rejection: as a typed no that
    named that line, followed by the correction, would be graded (``_refused``)."""
    places = sorted(set(rejected))
    answered: list[tuple[int, Literal["yes", "no"]]] = (
        [(at, "no") for at in places]
        if places
        else [(at, "yes") for at in range(len(listed))]
    )
    return _graded(
        listed,
        answered,
        set(),
        lambda at: (_NOT_QUITE, *corrections.get(at, ())),
        topic,
    )


def _graded(
    listed: Sequence[Line],
    answered: Sequence[tuple[int, Literal["yes", "no"]]],
    hung: set[Key],
    reads_for: Callable[[int], Sequence[Read]],
    topic: str,
) -> tuple[Verdict, ...]:
    """One verdict per answered line: a yes is ``elaborated_yes`` when a reading hangs under the line's key (``hung``),
    else ``bare_yes``; a no is ``_refused`` over the reads that answered that line (``reads_for`` its place)."""
    out: list[Verdict] = []
    for at, answer in answered:
        line = listed[at]
        if answer == "yes":
            under = _key(topic, line[0], line[1]) in hung
            out.append(Verdict(line, "elaborated_yes" if under else "bare_yes"))
        else:
            out.append(Verdict(line, _refused(line, reads_for(at), topic)))
    return tuple(out)


def _refused(line: Line, reads: Sequence[Read], topic: str) -> Grade:
    """The grade a "no" in ``reads`` gives ``line``: a correction when a reading fills its key with other words (or,
    for a link, another target), else a rejection (``grade.grade``)."""
    found = grade(
        list(reads), asked=_key(topic, line[0], line[1]), words=line[3], to=line[4]
    )
    return "correction" if found == "correction" else "rejection"


def _hung_under(listed: Sequence[Line], reads: Sequence[Read], topic: str) -> set[Key]:
    """The parent keys of the readings in ``reads`` that do not only say a listed line again."""
    lines_said = {
        (_key(topic, line[0], line[1]), squash(line[3]), squash(line[4] or "") or None)
        for line in listed
    }
    out: set[Key] = set()
    for read in reads:
        for effect in read.effects:
            state = TOOL_STATE.get(effect.tool)
            if state is None or not squash(effect.text):
                continue
            key = _key(topic, state, effect.about)
            target = (squash(effect.to or "") or None) if state == "link" else None
            if (key, squash(effect.text), target) in lines_said:
                continue
            parent = PARENT[state]
            if parent is not None:
                out.add(_key(topic, parent, key[1]))
    return out
