"""The recap: what the interviewer took from a session, listed once before the close for the person to confirm or fix,
and how the person's reply grades each line. Pure. Which lines a reply answers is the fold's rule
(``state.recap_answers``), which ``verdicts`` grades, so a reply answers the same lines live and on replay.

The lines (``lines``). Every placed entry of the session whose status is ``proposed`` or ``confirmed`` (not a rejected,
``reopened``, one, not a withdrawn one, and not an unattached one), once, as its identity's parts ``(state, about,
turn, text, to)`` (``log.Line``), grouped the way the tree reads: the topic's meaning, then each position key, in the
order its first entry arrived, with what hangs under it (its reasons, each followed by its examples, then its
objections, conditions and links), each key's entries in order of arrival. A provisional entry (a form on trial read
it), an agent's and a reply entry are listed like any other.

The text (``recap_text``): ``RECAP_OPENING``, one row per line, ``RECAP_CLOSING``. A row is the line's words in curly
quotes, indented two spaces per step from the meaning: the person's own words (the bound span), with no label, no
paraphrase and no link target (the agent gives a link's target without quoting the turn for it).

The reply (``verdicts``). The reply turn is read like any other turn (with no asked state); its first reply word
decides:

* ``yes``: every line is confirmed. A line is ``elaborated_yes`` when a reading of the reply hangs under it (the
  reading's parent key is the line's key: a position under the meaning, a reason under a position, an example under a
  reason), else ``bare_yes``. A reading that only says a listed line's words again (its key, words and target) adds
  nothing. Every line of the parent key is elaborated, as the tree hangs a child under its parent's key.
* ``no``: the lines the reply names are answered, and no other (``state.recap_answers``). A reply names a line when
  its text holds the line's words as whole words (case and spacing aside: ``state.squash``), or when its reading fills
  the line's key with other words (or, for a link, another target) and no other line has that key. A named line is a
  ``correction`` when the reply fills its key with other words, else a ``rejection``: ``grade.grade``'s rule for a
  check. A no that names no line answers nothing.
* no reply word: nothing is answered.

Not handled. Each of these answers less than the person meant: a line named by its place ("the second one") or by a
paraphrase of its words; a correction of a key two lines share that quotes neither; a yes that takes part of a line
back ("yes, but not the last part"). And one answers a line the person did not mean to refuse: a no that quotes a line
in order to keep it ("no, too slow is right, the rest is not") rejects that line.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import NamedTuple

from construction_games.interview.grade import Grade, grade
from construction_games.interview.log import Line
from construction_games.interview.policy import depth
from construction_games.interview.schema import PARENT, STATES, TOOL_STATE
from construction_games.interview.state import (
    Fill,
    Key,
    Read,
    SessionState,
    recap_answers,
    squash,
)

__all__ = [
    "MAX_RECAPS",
    "RECAP_CLOSING",
    "RECAP_OPENING",
    "Verdict",
    "line_of",
    "lines",
    "recap_text",
    "verdicts",
]

#: a session is given at most this many recaps: the first, and one more after each reply that named a line
MAX_RECAPS = 3
RECAP_OPENING = (
    "Before we finish, here is what I took from what you said, in your own words:"
)
RECAP_CLOSING = (
    "Is that right? If something is wrong, tell me which part and what you meant."
)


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


def lines(state: SessionState) -> tuple[Line, ...]:
    """The lines of the recap of ``state`` (see the module docstring)."""
    out: list[Line] = []

    def under(key: Key) -> None:
        out.extend(
            line_of(fill)
            for fill in state.fills.get(key, [])
            if fill.status in ("proposed", "confirmed")
        )
        if key[0] == "meaning":
            children = [found for found in state.fills if found[0] == "position"]
        else:
            children = [
                (child, key[1])
                for child in STATES
                if PARENT[child] == key[0] and (child, key[1]) in state.fills
            ]
        for child in children:
            under(child)

    if state.topic:
        under(("meaning", state.topic))
    return tuple(out)


def recap_text(listed: Sequence[Line]) -> str:
    """What the interviewer says for the recap of ``listed`` (see the module docstring)."""
    rows = [f"{'  ' * depth(line[0])}- “{line[3]}”" for line in listed]
    return "\n".join([RECAP_OPENING, *rows, RECAP_CLOSING])


def verdicts(
    listed: Sequence[Line], reads: Sequence[Read], text: str, topic: str
) -> tuple[Verdict, ...]:
    """How the reply ``text``, read as ``reads``, grades the recap of ``listed`` in a session on ``topic``: one verdict
    per line it answers (``state.recap_answers``), in the lines' order; none when it answers no line (see the module
    docstring)."""
    answered = recap_answers(listed, reads, text, topic)
    hung: set[Key] = _hung_under(listed, reads, topic) if answered else set()
    out: list[Verdict] = []
    for line, answer in answered:
        if answer == "yes":
            under = _key(topic, line[0], line[1]) in hung
            out.append(Verdict(line, "elaborated_yes" if under else "bare_yes"))
        else:
            out.append(Verdict(line, _refused(line, reads, topic)))
    return tuple(out)


def _refused(line: Line, reads: Sequence[Read], topic: str) -> Grade:
    """The grade a "no" in ``reads`` gives ``line``: a correction when a reading fills its key with other words (or,
    for a link, another target), else a rejection (``grade.grade``, as for a check)."""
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
