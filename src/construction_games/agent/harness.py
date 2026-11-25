"""The group agent's symbolic harness. A question triggers findings, and each is a record: one sentence the harness
renders from a fixed template of the finding's kind, every number and category label in it from that record (spec,
"The agent and the harness"). Over the records the answering model writes an account (spec, "Amendment, 2026-11-20",
"The account of the group"): paragraphs on how the group understands the topics, each naming the records it rests on.
The harness renders every record itself and checks a paragraph only where it can check for certain (``check``).

**Triggering** (``triggered``) is symbolic: no model decides which findings apply, nothing is taught to the kernel and
no engine runs. A question is read through the question forms, one finding construction per kind (``QUESTION_FORMS``:
"where does the group split on {topic}"), each a pattern over the question with case, spacing, hyphens and final marks
aside and any words before it. A form with a ``{topic}`` slot triggers the findings of its kind whose topic the slot
names, or one of whose categories it names: by a label (one of the finding's own, or a seed category's in the grammar)
or by a seed term (``Grammar.terms``, through ``seed.build.terms_in``). A form with no slot triggers every finding of
its kind. Where no form triggers anything, the question selects every finding of the topics, categories or terms it
names (anywhere in it), else every finding: every question is answered, and the forms only narrow what is read when
the agent's choice (``menu_of``) is unusable. The shipped seed has no terms, so on the real data a question names categories by their labels alone.

**Rendering** (``render``): one sentence per record from its kind's template, filled only from its ``text_slots``.
Numbers are digits, labels are bare, and no template uses a quantity word ("most", "all", "none", "majority", a share)
or a quotation mark (``categories.quotation_mark_in``: an apostrophe between two letters, as in a contraction or
possessive, is none). A batch label never holds one (``categories.LABEL_QUOTES``); the shipped seed's labels hold none.
A template says only what its slots hold, and every slot counts readings that stand (``statements.counts``: an entry
placed in a person's view, proposed or confirmed, whoever read it; ``agent.answer.COUNTED`` says so on the page). There
is no class of people read but not yet confirmed: a reading counts from the moment it is read, and stops when the
person rejects or corrects it. So a template says "reading", "reason" and "statement" plainly, and never what people
said, made, gave, set, raised or spoke: the one verb it puts on a number of people is that they hold a category. The
wording:

* a count at a place is "n of the m here", m being the persons with a reading that stands at the place the sentence
  names (``Table.spoke_here``). Where a sentence names no one place (a viewpoint, an uptake), it says "the m people
  with a view": the persons with a reading that stands anywhere (a viewpoint) or where the work's categories sit;
* people too sparse to separate: "s of the q pairs of them do not have a view on enough of the same things to be
  compared"
  (the pairs who both filled fewer than ``viewpoints.MIN_SHARED`` of the same places);
* a silence: "s people asked about the <state> have no reading there, where c have one", never "n of m";
* a consensus: "k of them hold it by a reading they confirmed": holders whose cell is confirmed (at their member
  check), as the ``confirmed`` slot counts them; left out while k is 0 (before any member check it would read as if
  people declined to confirm). A cell is confirmed by any confirmed reading that stands, a form on trial's included;
* an objection divide: "n hold P; k of them also hold the objection O to it" (the k are among P's holders), and "c of
  them hold the reason R for it": holders with an edge from P's cell to R's;
* an uptake: "h are held; n of the m people with a view where they sit hold a category of that work";
* a verb follows its number everywhere ("1 of them holds");
* a lone dissent: "1 holds X where the other n hold c"; "opposes" only when ``opposed`` is 1;
* a divide between two categories: when ``bound`` is set, every count of it says "up to";
* what is under a position (``_shape``): the largest number of reasons, objections, conditions and links a holder has
  under it (``breadth``; no clause when it is 0), and, when ``depth`` is 3, that a holder has an example under a
  reason. Nothing else is said of depth: an example can stand under a reason the person rejected, and a clause that
  counted levels, or said that nothing is under the position, would deny or misplace it;
* "g of them have a reason for it and b do not" (``grounded``, ``bare``);
* a place where m is 0 (an empty table): a fixed sentence that no reading stands there, never "of the 0". Counts are
  of persons only (``Table.spoke_here``); a work row, if one is ever built, is in none of them, and these sentences
  would then need a word for it.

Slots no template renders: a divide's per-side depth and breadth, a lone dissent's depth and breadth, and a viewpoint's
member rows (``row_*``), which never leave the module. A quotation is never part of a sentence or a paragraph: the
answer carries a chosen one beside the paragraph that chose it, with the label of the category it is for, its work and
its passage, so the page can set it apart. The quotations allowed for a record come through one lookup (``Quotations``:
category ids to quotations, each with its work and passage), today ``seed_quotations`` over ``analysis.literature``;
``quotations_for`` gives a record's, one category at a time in sorted order, each marked with its category's label.

**What the answerer is given** (``Brief``, built by ``brief``): the question; per record (``Offer``) its opaque
reference, its kind, the sentence the harness renders for it, and the readings it counts (``readings_of``: those of
its cells, or for readings no category reads the uncategorised ones of its place), each as its person's pseudonym
(``P<n>``, stable inside the snapshot only), its sentiment, the person's words and their argument (``Said``:
``argument_text``); the seed categories the records name (``Claim``), each once in the order the records name them,
with its label and its claim; the quotations of those records, each once, in one list, each sent with its number from 0
(``Numbered``) and the label it is for, its work and its passage; and the fixed line of what a count covers. A batch
category has no claim and cites no work: its label is in the sentences, and nothing more of it is given. People's words
are given (an operator's decision of 2026-11-20: the agent reads what people said, without ids, and may paraphrase and
quote it). No finding id (a viewpoint's is its members' row ids; the others hold seed category ids), no row id, no
person id, no session id, no category id and no slot leave the module. A record is offered only when it rechecks
against the table (``rechecks``, over ``analysis.findings.recheck``); one that does not is neither offered nor shown. A
recheck that raises is a fault, not a mismatch: ``RecheckFault`` with the fixed message ``FAULT``, raised outside the
handler and from None, so the kind's own exception travels neither as cause nor as context, and the answer fails.

**A reading's argument** (spec 2f: the outline an analysis kept for its words, ``Reading.argument``), two ways. To the
answerer, beside its words (``argument_text``): ``outline.render``'s short indented text, the words in quotation marks
with the statement's marks, then a line per inner relation, each mark and connective by its word and its kind. To a
page (``argument_row``: my view's lines, the group page's readings): its marks, each ``{kind, word}``, the word as the
person wrote it in its clause (``interview.harness.shown_word``) and ``not`` for any negation, negations first, then
modals, then hedges; its relations, each ``{kind, word, words, marks, relations}``, the connective as the person wrote
it in the clause it hangs under. A reading with no argument kept, or a bare one (no mark, no relation), has none: ``""``
and None. Neither holds an id, a score, a key, a construction or a slot.

**The account's check** (``check``). The answerer writes paragraphs (``Draft``: a text, the references of the records
it rests on, and the numbers of the quotations it chooses). Each is dropped with a fixed reason at the first rule it
fails, and these are the only rules:

1. it names one record or more, and every reference it names was offered (``NO_RECORD``);
2. its text names no person by a pseudonym: ``P`` and digits, as a word (``PSEUDONYM``). A person is quoted, in double
   quotation marks, as one person or another; a work is quoted by choosing, and the quotation is shown set apart.

A quotation number is not a reason to drop a paragraph: one that is not a ``Numbered.number`` of the brief (an int,
never a bool) is left out where the answer is built (``agent.answer``), and the paragraph stays. No number, quantity
word, label, quotation mark, quoted words or meaning of a paragraph is checked.

**Bounds** (``bounded``). The table can count one person on both sides of a divide when they have a counted
construction reading, proposed or confirmed, whose words are not, as whole words, in the sentence it was read from (a
form's literal text). The table alone does not keep the words, so ``ground_of`` reads the sessions the table was built
from for such readings and keeps where they are (``Ground.literal``: row, topic, state), and ``bounded`` looks there for
one at the divide's place by anyone counted on a side. A reading whose turn's text is not known (a state built by
hand), and a side row with no session on the topic (``Ground.topics``), count as bounds too: the safe side. Only a divide between
two categories has ``both``; an objection divide is never bounds. Known limit, not computed: the fold keeps the first
receipt of a merged identity (the words of one form read from two sentences), so a literal reading of the second
sentence leaves nothing in the state to find, and that divide is not flagged (the Task 12 re-review's X1).

Known limit, not fixed: the same literal reading can make a finding of the wrong kind, which "up to" cannot repair. A
counted reading by a form whose literal text is not in its sentence can put a person in a second category of a place,
so one side's holders fall inside the other's: the divide between them disappears, and a consensus (or an objection
divide, a lone dissent, or any other kind's counts) is reported for a category the person may not hold. No shipped form
can do this today; a grown form with such a literal text could, from the moment it goes on trial (a form on trial's
readings count like any other). A later change to how a reading's words are matched in its sentence closes it.

Stated limit: a paragraph is the model's paraphrase of its records and can drift from them (spec, "Amendment,
2026-11-20", "The account of the group", 3). No rule above reads what it says; the records under it, rendered by the
harness, are how a reader checks it.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace

from construction_games.analysis.categories import CategorySet
from construction_games.argument import MARKS, outline
from construction_games.argument.outline import Clause, Mark, Relation
from construction_games.analysis.finding import Finding, Slots
from construction_games.analysis.findings import recheck
from construction_games.analysis.literature import literature
from construction_games.analysis.statements import counts
from construction_games.analysis.table import Session, Table
from construction_games.interview.harness import shown_word
from construction_games.interview.schema import TOPICS
from construction_games.seed.build import Grammar, terms_in
from construction_games.seed.model import Seed, lookup_key

__all__ = [
    "BRIEF_READINGS",
    "FAULT",
    "NO_RECORD",
    "MenuEntry",
    "PSEUDONYM",
    "QUESTION_FORMS",
    "Brief",
    "Claim",
    "Draft",
    "Ground",
    "Numbered",
    "Offer",
    "Quotation",
    "Quotations",
    "Reading",
    "RecheckFault",
    "Said",
    "argument_row",
    "argument_text",
    "bounded",
    "brief",
    "check",
    "ground_of",
    "menu_of",
    "quotations_for",
    "readings_of",
    "rechecks",
    "render",
    "seed_quotations",
    "shown",
    "topics_named",
    "triggered",
]

#: the question forms, one per finding kind; ``{topic}`` names a topic or a category
QUESTION_FORMS: dict[str, str] = {
    "consensus": "what does the group agree on about {topic}",
    "divides": "where does the group split on {topic}",
    "viewpoints": "which viewpoints does the group hold",
    "same_position_different_meaning": "where do people mean different things by {topic}",
    "grounded_or_bare": "which positions on {topic} have reasons behind them",
    "conditions": "on what conditions do people hold their positions on {topic}",
    "links": "what does the group link {topic} to",
    "silences": "where is the group silent on {topic}",
    "unanticipated": "what did the group say about {topic} that no category reads",
    "lone_dissent": "where does one person stand apart on {topic}",
    "uptake_per_work": "which works does the group take up",
    "outside_literature": "what does the group hold on {topic} that the literature does not",
}
_SLOT = "{topic}"

#: why a paragraph of the account was dropped (fixed, no text)
NO_RECORD = "it names no record, or a record that was not offered"
PSEUDONYM = "its text names a person by a pseudonym"
#: a pseudonym of the brief: ``P`` and digits, as a word
_PSEUDONYM = re.compile(r"\bP\d+\b")
#: the message of a recheck fault
FAULT = "a finding could not be rechecked against the table: the answer is withheld"

#: a word boundary on each side: no letter or digit next to it
_BEFORE = r"(?<![^\W_])"
_AFTER = r"(?![^\W_])"
#: what joins the words of a label as the term lookup does: whitespace, hyphens and en dashes
_JOIN = r"[\s\-‐‑–]+"
_JOINS = re.compile(_JOIN)


class RecheckFault(RuntimeError):
    """A finding's kind raised while it was rechecked: the answer fails as a whole (message ``FAULT``)."""


# -- triggering ------------------------------------------------------------------------------------------------------


def _form_kind(kind: str) -> str:
    return "viewpoints" if kind == "viewpoints_not_separable" else kind


def _form_pattern(form: str) -> re.Pattern[str]:
    pieces = [
        r"(?P<slot>.+?)" if word == _SLOT else re.escape(word)
        for word in lookup_key(form).split()
    ]
    return re.compile(_BEFORE + r"\s+".join(pieces) + r"[\W_]*$")


def _names(text: str, phrase: str) -> bool:
    """Whether ``text`` holds ``phrase`` as whole words, case, spacing and hyphens aside."""
    parts = [part for part in _JOINS.split(phrase) if part]
    if not parts:
        return False
    body = _JOIN.join(re.escape(part) for part in parts)
    return re.search(_BEFORE + body + _AFTER, text, re.IGNORECASE) is not None


def topics_named(text: str) -> set[str]:
    """The topics ``text`` names as whole words, case, spacing and hyphens aside."""
    return {topic for topic in TOPICS if _names(text, topic)}


def _is_label_key(key: str) -> bool:
    return key == "label" or key.startswith("label_") or key.endswith("_label")


def _labels(finding: Finding) -> list[str]:
    return [
        value
        for key, value in finding.text_slots.items()
        if _is_label_key(key) and isinstance(value, str)
    ]


def _strings(slots: Slots) -> set[str]:
    return {value for value in slots.values() if isinstance(value, str)}


def triggered(
    question: str, findings: Sequence[Finding], grammar: Grammar
) -> list[Finding]:
    """The findings ``question`` selects, in the order of ``findings``: those the forms that read it trigger; else,
    when none does, every finding of the topics, categories or terms the question names; else every finding. Only
    when there are no findings is the result empty."""
    key = lookup_key(question)
    chosen: set[str] = set()
    for kind, form in QUESTION_FORMS.items():
        match = _form_pattern(form).search(key)
        if match is None:
            continue
        of_kind = [f for f in findings if _form_kind(f.kind) == kind]
        if _SLOT not in form:
            chosen |= {f.id for f in of_kind}
            continue
        chosen |= {
            f.id for f in of_kind if _names_finding(match.group("slot"), f, grammar)
        }
    if not chosen:  # no form triggers anything: what the question names, else all
        chosen = {f.id for f in findings if _names_finding(key, f, grammar)} or {
            f.id for f in findings
        }
    return [f for f in findings if f.id in chosen]


def _names_finding(text: str, finding: Finding, grammar: Grammar) -> bool:
    """Whether ``text`` names the finding's topic, one of its categories (a label or a seed term) or one of its
    own labels."""
    named = {c for term in terms_in(text, grammar.terms) for c in term.categories}
    named |= {cid for cid, c in grammar.categories.items() if _names(text, c.label)}
    return (
        any(_names(text, topic) for topic in TOPICS if finding.topic == topic)
        or bool(_strings(finding.text_slots) & named)
        or any(_names(text, label) for label in _labels(finding))
    )


@dataclass(frozen=True)
class MenuEntry:
    """One thing the analysis holds that the agent may choose to read: a kind of finding on a topic, described by its
    question form, and how many records it holds. ``number`` counts from 1. No record text."""

    number: int
    kind: str
    topic: str
    description: str
    count: int


def menu_of(findings: Sequence[Finding]) -> dict[MenuEntry, list[Finding]]:
    """The menu of ``findings``: one entry per (kind, topic) that has findings, in ``QUESTION_FORMS`` then ``TOPICS``
    order, each with its findings in their own order."""
    kinds, topics = list(QUESTION_FORMS), list(TOPICS)
    groups: dict[tuple[str, str], list[Finding]] = {}
    for f in findings:
        groups.setdefault((_form_kind(f.kind), f.topic), []).append(f)

    def place(key: tuple[str, str]) -> tuple[int, int]:
        kind, topic = key
        return (
            kinds.index(kind) if kind in kinds else len(kinds),
            topics.index(topic) if topic in topics else len(topics),
        )

    out: dict[MenuEntry, list[Finding]] = {}
    for number, key in enumerate(sorted(groups, key=place), start=1):
        kind, topic = key
        form = QUESTION_FORMS.get(kind, kind)
        description = form.replace(_SLOT, topic) if topic else form.replace(_SLOT, "")
        out[MenuEntry(number, kind, topic, description.strip(), len(groups[key]))] = (
            groups[key]
        )
    return out


# -- what a record is checked against --------------------------------------------------------------------------------


@dataclass(frozen=True)
class Quotation:
    """A quotation a sentence may carry: the work, where in the work (a locator), its words, and the label of the
    record's category it is attached through (``on``: set by ``quotations_for``; the lookup leaves it empty)."""

    work: str
    passage: str
    text: str
    on: str = ""


#: the one lookup quotations come through: a finding's category ids to the quotations allowed, each with its work and
#: passage. Today ``seed_quotations``; a searchable memory of the works can plug in behind it.
Quotations = Callable[[Sequence[str]], tuple[Quotation, ...]]


def seed_quotations(seed: Seed, categories: CategorySet) -> Quotations:
    """The seed-backed lookup: each source of each given category the category set holds, in the order given and of
    its sources (``literature.Literature.sources``), each distinct quotation once; an id the set does not hold gives
    nothing."""
    lit = literature(seed, categories)

    def lookup(ids: Sequence[str]) -> tuple[Quotation, ...]:
        found = (
            Quotation(work, passage, quote)
            for cid in dict.fromkeys(ids)
            if cid in lit.categories
            for work, passage, quote in lit.sources(cid)
        )
        return tuple(dict.fromkeys(found))

    return lookup


@dataclass(frozen=True)
class Reading:
    """One counted reading as an analysis keeps it (``analysis.snapshot``): its row (the table's ``row-<n>``, which a
    record's cells name), a pseudonym for its person stable inside the snapshot only (``person``: ``P1``, ``P2``, … in
    order of first appearance), its place, its category (None: none), its sentiment (None: not coded), its words,
    the span it stands on as the person wrote it, and its argument (spec 2f: the outline kept for those words under the
    analysis's argument file, ``argument.read.Kept``; None: none kept)."""

    row: str
    person: str
    topic: str
    state: str
    category: str | None
    sentiment: str | None
    words: str
    argument: Clause | None = None


@dataclass(frozen=True)
class Ground:
    """What a choice is checked against and a sentence rendered from: the table and what it was built from (the seed
    and the category set), the quotations lookup, and of the sessions the table was built from only what the harness
    reads, as plain data an analysis can keep: ``topics``, each ``(row, topic)`` with a session; ``literal``, each
    ``(row, topic, state)`` where a session of the row has a literal reading (``bounded``); and ``readings``, the
    counted readings with their words (``Reading``: the snapshot's, ``Snapshot.ground``), which a brief carries under
    the records that count them (``readings_of``)."""

    table: Table
    seed: Seed
    categories: CategorySet
    quotations: Quotations
    topics: frozenset[tuple[str, str]] = frozenset()
    literal: frozenset[tuple[str, str, str]] = frozenset()
    readings: tuple[Reading, ...] = ()


def ground_of(
    sessions: Mapping[str, Session],
    table: Table,
    seed: Seed,
    categories: CategorySet,
    quotations: Quotations | None = None,
) -> Ground:
    """The ground of ``table``, built from ``sessions``, with ``quotations`` (by default ``seed_quotations(seed,
    categories)``); no readings (an analysis's snapshot holds them)."""
    lookup = seed_quotations(seed, categories) if quotations is None else quotations
    topics = {(s.row, s.state.topic) for s in sessions.values()}
    literal = {
        (s.row, s.state.topic, state)
        for s in sessions.values()
        for state in {at for at, _ in s.state.fills}
        if _literal_reading(s, state)
    }
    return Ground(
        table,
        seed,
        categories,
        lookup,
        frozenset(topics),
        frozenset(literal),
    )


def readings_of(record: Finding, ground: Ground) -> tuple[Reading, ...]:
    """The readings ``record`` counts, in the ground's order: those of its cells (a reading of a row in a column the
    record rests on) or, for readings no category reads (``unanticipated``, which rests on no cell), the uncategorised
    readings of its topic and state."""
    if record.kind == "unanticipated":
        place = (record.text_slots["topic"], record.text_slots["state"])
        return tuple(
            r
            for r in ground.readings
            if r.category is None and (r.topic, r.state) == place
        )
    cells = set(record.cells)
    return tuple(
        r
        for r in ground.readings
        if r.category is not None and (r.row, (r.topic, r.state, r.category)) in cells
    )


def _category_labels(slots: Slots) -> dict[str, str]:
    """Each category id of the slots with its label from the slots ("category" and "label", "category_a" and
    "label_a", "<x>_<i>" and "<x>_<i>_label", "objection" and "objection_label")."""
    out: dict[str, str] = {}
    for key, label in slots.items():
        if not _is_label_key(key):
            continue
        named = {"label": "category", "label_a": "category_a", "label_b": "category_b"}
        cid = slots.get(named.get(key, key.removesuffix("_label")))
        if isinstance(cid, str) and isinstance(label, str):
            _ = out.setdefault(cid, label)
    return out


def quotations_for(record: Finding, ground: Ground) -> tuple[Quotation, ...]:
    """The quotations ``record`` may carry: those of the works its categories cite, its category ids in sorted order,
    each marked with the label of the category it is for (``on``), each distinct one once."""
    held = {c.id for c in ground.categories.categories}
    labels = _category_labels(record.text_slots)
    found = (
        replace(quoted, on=labels.get(cid, ""))
        for cid in sorted(_strings(record.text_slots) & held)
        for quoted in ground.quotations([cid])
    )
    return tuple(dict.fromkeys(found))


def _literal_reading(session: Session, state: str) -> bool:
    """Whether ``session`` has a counted construction reading of ``state``, proposed or confirmed, whose words are not,
    as whole words, in the sentence its receipt spans, or whose turn's text is not known."""
    turns = {
        e.seq: e.text for e in session.events if e.kind == "said" and e.text is not None
    }
    for (at, _), entries in session.state.fills.items():
        if at != state:
            continue
        for fill in entries:
            if fill.receipt is None or not counts(fill):
                continue
            text = turns.get(fill.turn)
            if text is None:
                return True
            start, end = fill.receipt.span
            parts = fill.text.split()
            body = r"\s+".join(re.escape(part) for part in parts)
            found = re.search(_BEFORE + body + _AFTER, text[start:end], re.IGNORECASE)
            if not parts or found is None:
                return True
    return False


def bounded(finding: Finding, ground: Ground) -> bool:
    """Whether a divide's counts are bounds (see the module docstring). False for any finding without ``both``."""
    slots = finding.text_slots
    if finding.kind != "divides" or "both" not in slots:
        return False
    topic, state = str(slots["topic"]), str(slots["state"])
    sides = {
        (topic, state, str(slots["category_a"])),
        (topic, state, str(slots["category_b"])),
    }
    for row in sorted({row for row, column in finding.cells if column in sides}):
        if (row, topic) not in ground.topics or (row, topic, state) in ground.literal:
            return True
    return False


# -- rendering -------------------------------------------------------------------------------------------------------

_MARK = {
    "cited": "which the works cite as opposed",
    "inferred": "which are inferred from the works to be opposed",
    "model-proposed": "which a model proposed as opposed",
}


def _verb(n: int) -> str:
    """The one verb a template puts on a counted number of people: they hold a category, whatever its state."""
    return "holds" if n == 1 else "hold"


def _does(n: int, state: str, label: str, many: bool = False) -> str:
    """``n``'s verb and the state's noun (plural for ``many`` labels) before ``label``: "hold the position X"."""
    return f"{_verb(n)} the {state}{'s' if many else ''} {label}"


def _be(n: int) -> str:
    return "is" if n == 1 else "are"


def _plural(n: int, one: str, more: str) -> str:
    return f"{n} {one if n == 1 else more}"


def _with_a_view(m: int) -> str:
    """The m of a sentence that names no one place: the persons with a counted reading where the sentence looks (any
    place for a viewpoint, the work's places for an uptake), said plainly."""
    return f"{_plural(m, 'person', 'people')} with a view"


def _and(parts: Sequence[str]) -> str:
    return parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"


def _int(slots: Slots, key: str) -> int:
    value = slots[key]
    return value if isinstance(value, int) else int(value)


def _str(slots: Slots, key: str) -> str:
    return str(slots[key])


def _listed(slots: Slots, prefix: str) -> list[tuple[str, str, int]]:
    """The listed ``<prefix>_<i>`` entries, in order: (value, label or the value, count)."""
    out: list[tuple[str, str, int]] = []
    at = 1
    while f"{prefix}_{at}" in slots:
        key = f"{prefix}_{at}"
        label = slots.get(f"{key}_label", slots[key])
        out.append((_str(slots, key), str(label), _int(slots, f"{key}_n")))
        at += 1
    return out


def _shape(slots: Slots) -> str:
    """What is under a position, when the slots have its depth and breadth: the most any holder's cell has
    (``finding.shape``) of the table's ``Shape`` (``table._shape``, built from counted statements). Breadth is the
    number of distinct reasons, objections, conditions and links under it, for one holder. Depth 3 is a reason and an
    example under that reason's key, for one holder; no other depth is said (the module docstring)."""
    breadth = _int(slots, "breadth") if "breadth" in slots else 0
    if "depth" not in slots or breadth < 1:
        return ""  # nothing under it for any holder: no clause (a reason is denied only where its own slot counts it)
    out = f"; {breadth} is the largest number of reasons, objections, conditions and links a holder has under it"
    if _int(slots, "depth") >= 3:
        out += ", and a holder has an example under a reason"
    return out


def _holds(slots: Slots) -> str:
    """The opening clause of a count: On <topic>, n of the m here hold the <state> <label>."""
    n, m, state = _int(slots, "n"), _int(slots, "m"), _str(slots, "state")
    return f"On {slots['topic']}, {n} of the {m} here {_does(n, state, _str(slots, 'label'))}"


def _consensus(slots: Slots) -> str:
    out = _holds(slots)
    confirmed = _int(slots, "confirmed") if "confirmed" in slots else 0
    if confirmed:  # at 0 (no member check yet) the clause would read as if people declined to confirm
        # holders whose cell is confirmed (findings.consensus), not confirmed readings: one holder can have two
        out += (
            f"; {confirmed} of them {_verb(confirmed)} it by a reading they confirmed"
        )
    return out + _shape(slots)


def _reasons(slots: Slots, prefix: str, up: str) -> list[str]:
    return [
        f"{up}{n} {_verb(n)} the reason {label}"
        for _, label, n in _listed(slots, prefix)
    ]


def _divides(slots: Slots, bound: bool) -> str:
    if slots["source"] == "objection":
        k = _int(slots, "k")
        # "also" and "to it": the k are among P's holders (findings._raised), not people who oppose P
        out = f"{_holds(slots)}; {k} of them also {_verb(k)} the objection {slots['objection_label']} to it"
        # "for it": the n have an edge from P's cell to the reason's (findings._raised), not the reason anywhere
        out += "".join(
            f"; {n} of them {_verb(n)} the reason {label} for it"
            for _, label, n in _listed(slots, "reason")
        )
        return out + _shape(slots)
    up = "up to " if bound else ""
    state, m = _str(slots, "state"), _int(slots, "m")
    a, b = _str(slots, "label_a"), _str(slots, "label_b")
    n_a, n_b, both = _int(slots, "n_a"), _int(slots, "n_b"), _int(slots, "both")
    mark = _MARK.get(_str(slots, "mark"), "which are opposed")
    out = (
        f"On {slots['topic']}, the group splits on the {state} between {a} and {b}, {mark}: {up}{n_a} of the {m} "
        f"here {_verb(n_a)} {a}, {up}{n_b} {_verb(n_b)} {b} and {up}{both} {_verb(both)} both"
    )
    for side, label in (("reason_a", a), ("reason_b", b)):
        reasons = _reasons(slots, side, up)
        if reasons:
            out += f"; behind {label}, {_and(reasons)}"
    return out


def _viewpoints(slots: Slots) -> str:
    n, m, held = _int(slots, "n"), _int(slots, "m"), _int(slots, "held")
    labels = {
        _str(slots, f"held_{i}"): _str(slots, f"held_{i}_label")
        for i in range(1, held + 1)
    }
    out = (
        f"{n} of the {_with_a_view(m)} form a viewpoint: they hold {_plural(held, 'category', 'categories')} in "
        "common"
    )
    if held:
        out += f" ({'; '.join(labels.values())})"
        distinct = _int(slots, "distinct")
        named = [
            labels[c]
            for c in (_str(slots, f"distinct_{i}") for i in range(1, distinct + 1))
            if c in labels
        ]
        verb = "is" if distinct == 1 else "are"
        out += f", and {distinct} of these {verb} not held outside it"
        out += f" ({'; '.join(named)})" if named else ""
    return out


def _not_separable(slots: Slots) -> str:
    people, pairs, sparse = (_int(slots, k) for k in ("people", "pairs", "sparse"))
    if people == 0:
        return "No reading stands, so viewpoints cannot be separated"
    out = f"Viewpoints cannot be separated among the {_with_a_view(people)}"
    if pairs:
        # sparse: the pairs who both filled fewer than viewpoints.MIN_SHARED of the same places
        do = "does" if sparse == 1 else "do"
        out += f": {sparse} of the {_plural(pairs, 'pair', 'pairs')} of them {do} not have a view on enough of the "
        out += "same things to be compared"
    return out


def _different_meaning(slots: Slots) -> str:
    """n of the m hold the position; of them, how many hold each meaning of the topic (the holders under a counted,
    categorised meaning, by that meaning: ``meaning_<i>_n``)."""
    meanings = _listed(slots, "meaning")
    held = [
        f"{n}{' of them' if at == 0 else ''} {_verb(n)} the meaning {label}"
        for at, (_, label, n) in enumerate(meanings)
    ]
    out = f"{_holds(slots)}; by the word {slots['topic']}, {_and(held)}"
    if sum(n for _, _, n in meanings) > _int(slots, "n"):
        out += " (a holder can be counted under more than 1 meaning)"
    return out + _shape(slots)


def _grounded(slots: Slots) -> str:
    """n of the m hold the position; ``grounded`` of them have a reason under it (findings.grounded_or_bare: a reason
    among the counted children of the holder's cell, categorised or not), ``bare`` do not."""
    grounded, bare = _int(slots, "grounded"), _int(slots, "bare")
    have = "has" if grounded == 1 else "have"
    out = f"{_holds(slots)}; {grounded} of them {have} a reason for it and {bare} "
    out += "does not" if bare == 1 else "do not"
    return out + _shape(slots)


def _conditions(slots: Slots) -> str:
    under = _listed(slots, "position")
    out = _holds(slots)
    if under:
        first, *rest = under
        out += f"; it sits under the position {first[1]} for {first[2]} of them"
        out += "".join(f" and under {label} for {n}" for _, label, n in rest)
    return out


def _links(slots: Slots) -> str:
    to = _listed(slots, "to")
    out = _holds(slots)
    if to:
        first, *rest = to
        out += f"; it links {slots['topic']} to {first[0]} for {first[2]} of them"
        out += "".join(f" and to {target} for {n}" for target, _, n in rest)
    return out


def _silences(slots: Slots) -> str:
    """``silent``: the persons asked at the place who have no reading that stands there (``Table.silent``: a person
    whose only reading there was rejected, or is unattached, among them); ``spoke``: the persons who have one
    (``Table.spoke_here``)."""
    silent, spoke = _int(slots, "silent"), _int(slots, "spoke")
    return (
        f"On {slots['topic']}, {_plural(silent, 'person', 'people')} asked about the {slots['state']} "
        f"{'has' if silent == 1 else 'have'} no reading there, where {spoke} {'has' if spoke == 1 else 'have'} one"
    )


def _unanticipated(slots: Slots) -> str:
    """``fills`` readings no category reads, held by ``n`` of the ``m`` at the place (``Table.uncategorised``)."""
    n, m, fills = _int(slots, "n"), _int(slots, "m"), _int(slots, "fills")
    held = "it is" if fills == 1 else "they are"
    return (
        f"On {slots['topic']}, {_plural(fills, 'reading', 'readings')} on the {slots['state']} "
        f"{_be(fills)} not read by the categories yet; {held} held by {n} of the {m} here"
    )


def _lone_dissent(slots: Slots) -> str:
    n, m, state = _int(slots, "n"), _int(slots, "m"), _str(slots, "state")
    others = [label for _, label, _ in _listed(slots, "other")]
    lone = m - n
    out = (
        f"On {slots['topic']}, {lone} of the {m} here "
        f"{_does(lone, state, _and(others), many=len(others) > 1)} where the other "
        f"{n} {_does(n, state, _str(slots, 'label'))}"
    )
    if _int(slots, "opposed") == 1:
        subject = "it opposes" if len(others) == 1 else "among these, a view opposes"
        out += f"; {subject} {slots['label']}"
    return out


def _uptake(slots: Slots) -> str:
    """``held`` of the work's categories are held by someone; apart, ``n`` of the ``m`` people with a view where they
    sit hold one or more of them (findings.uptake_per_work). Two clauses, so the n are not read as each holding all
    ``held``."""
    categories, held = _int(slots, "categories"), _int(slots, "held")
    n, m = _int(slots, "n"), _int(slots, "m")
    sit = "it sits" if categories == 1 else "they sit"
    return (
        f"Of the {_plural(categories, 'category', 'categories')} the work {slots['work']} has in the seed, {held} "
        f"{_be(held)} held; {n} of the {_with_a_view(m)} where {sit} {_verb(n)} a category of that work"
    )


def _outside(slots: Slots) -> str:
    out = f"{_holds(slots)}, a category grown from the interviews and outside the literature"
    return out + _shape(slots)


#: the template of each kind but ``divides`` (``_divides``, which also reads ``bound``)
_TEMPLATES: dict[str, Callable[[Slots], str]] = {
    "consensus": _consensus,
    "viewpoints": _viewpoints,
    "viewpoints_not_separable": _not_separable,
    "same_position_different_meaning": _different_meaning,
    "grounded_or_bare": _grounded,
    "conditions": _conditions,
    "links": _links,
    "silences": _silences,
    "unanticipated": _unanticipated,
    "lone_dissent": _lone_dissent,
    "uptake_per_work": _uptake,
    "outside_literature": _outside,
}


def _no_reading(record: Finding) -> str | None:
    """The fixed sentence for a place where no reading stands (m is 0), or None."""
    slots = record.text_slots
    if "m" not in slots or _int(slots, "m") != 0:
        return None
    if record.kind == "uptake_per_work":
        return f"No reading stands where the categories of the work {slots['work']} sit"
    return (
        f"No reading stands on the {slots.get('state', '')} of {slots.get('topic', '')}"
    )


def render(record: Finding) -> str:
    """The one sentence shown for ``record``: its kind's template over its ``text_slots`` and ``bound``. It holds no
    quotation: a chosen one travels beside the paragraph that chose it (``agent.answer.Paragraph.quotations``).
    ``KeyError`` for a kind with no template."""
    slots = record.text_slots
    sentence = _no_reading(record)
    if sentence is None and record.kind == "divides":
        sentence = _divides(slots, record.bound)
    elif sentence is None:
        sentence = _TEMPLATES[record.kind](slots)
    return sentence + "."


# -- what the answerer is given, and the check of what it wrote ------------------------------------------------------


@dataclass(frozen=True)
class Said:
    """A reading as the answerer is given it under a record: its person's pseudonym, its sentiment, the person's words
    and their argument (``argument_text``; ``""``: none, or bare). No row, no id."""

    person: str
    sentiment: str | None
    words: str
    argument: str = ""


def _bare(clause: Clause) -> bool:
    """Whether ``clause`` says nothing beyond its words: no mark and no relation."""
    return not (clause.marks or clause.relations)


def argument_text(clause: Clause | None) -> str:
    """A reading's argument as the answerer is given it beside its words (the module docstring): ``outline.render``'s
    lines; ``""`` for none or a bare one."""
    if clause is None or _bare(clause):
        return ""
    return outline.render(clause)


def shown(reading: Reading) -> dict[str, object]:
    """A reading as the page shows it under a record: the kind of its place, the person's words and the sentiment;
    then its argument (``argument_row``; the group graph's ``said`` too), only when it has one that is not bare, so a bare reading is as it was."""
    shown: dict[str, object] = {
        "state": reading.state,
        "words": reading.words,
        "sentiment": reading.sentiment,
    }
    argued = argument_row(reading.argument)
    if argued is not None:
        shown["argument"] = argued
    return shown


def argument_row(clause: Clause | None) -> dict[str, object] | None:
    """A reading's argument as a page is sent it (the module docstring): ``{marks, relations}`` in the person's own
    words; None for none or a bare one."""
    if clause is None or _bare(clause):
        return None
    return {
        "marks": _marks_shown(clause.marks, clause.words),
        "relations": [_relation_shown(r, clause.words) for r in clause.relations],
    }


def _marks_shown(marks: Sequence[Mark], words: str) -> list[dict[str, object]]:
    """Each mark of a clause whose words are ``words``: negations first, then modals, then hedges (a kind of no other
    order last), each kind's in the outline's order; a negation's word is ``not``, any other the person's writing of it
    in ``words``."""
    ordered = sorted(
        marks, key=lambda m: MARKS.index(m.kind) if m.kind in MARKS else len(MARKS)
    )
    return [
        {
            "kind": m.kind,
            "word": "not" if m.kind == "negation" else shown_word(words, m.word),
        }
        for m in ordered
    ]


def _relation_shown(relation: Relation, around: str) -> dict[str, object]:
    """``relation`` under a clause whose words are ``around``: its kind, its connective as the person wrote it there,
    its clause's words, marks and relations."""
    inner = relation.clause
    return {
        "kind": relation.kind,
        "word": shown_word(around, relation.word),
        "words": inner.words,
        "marks": _marks_shown(inner.marks, inner.words),
        "relations": [_relation_shown(r, inner.words) for r in inner.relations],
    }


#: the most readings the answerer is given under one record (the page shows them all)
BRIEF_READINGS = 8


@dataclass(frozen=True)
class Offer:
    """What the answerer is given of one record: its opaque reference, its kind, the sentence shown for it, the first
    ``BRIEF_READINGS`` readings it counts (``readings_of``) and how many more it counts (``more``)."""

    reference: str
    kind: str
    sentence: str
    readings: tuple[Said, ...] = ()
    more: int = 0


@dataclass(frozen=True)
class Claim:
    """A seed category the records name, as the answerer is given it: its label and its claim (``text``)."""

    label: str
    text: str


@dataclass(frozen=True)
class Numbered:
    """A quotation the answerer may choose, sent with the number it is chosen by (its place in ``Brief.quotations``)."""

    number: int
    quotation: Quotation


@dataclass(frozen=True)
class Brief:
    """Everything the answerer is given (the module docstring): the question, the records, the seed categories they
    name, their quotations, each with its number, and the fixed line of what a count covers."""

    question: str
    records: tuple[Offer, ...]
    claims: tuple[Claim, ...]
    quotations: tuple[Numbered, ...]
    counted: str


@dataclass(frozen=True)
class Draft:
    """A paragraph the answerer wrote: its text, the references of the records it rests on, and the numbers of the
    quotations it chooses (``Numbered.number``)."""

    text: str
    references: tuple[str, ...]
    quotations: tuple[int, ...] = ()


def brief(
    question: str, records: Mapping[str, Finding], ground: Ground, counted: str
) -> Brief:
    """What the answerer is given for ``question`` over ``records`` (by reference, in order), with ``counted``: under
    each record at most ``BRIEF_READINGS`` of its readings, and how many more."""
    seeded = {c.id: c for c in ground.seed.categories}
    named = {
        cid: None
        for r in records.values()
        for cid in sorted(_strings(r.text_slots) & seeded.keys())
    }
    quotations = {q: None for r in records.values() for q in quotations_for(r, ground)}
    counted_by = {ref: readings_of(r, ground) for ref, r in records.items()}
    return Brief(
        question,
        tuple(
            Offer(
                ref,
                r.kind,
                render(r),
                tuple(
                    Said(x.person, x.sentiment, x.words, argument_text(x.argument))
                    for x in counted_by[ref][:BRIEF_READINGS]
                ),
                max(0, len(counted_by[ref]) - BRIEF_READINGS),
            )
            for ref, r in records.items()
        ),
        tuple(Claim(seeded[cid].label, seeded[cid].claim) for cid in named),
        tuple(Numbered(at, q) for at, q in enumerate(quotations)),
        counted,
    )


def rechecks(record: Finding, ground: Ground) -> bool:
    """Whether ``record`` rechecks against the table (``analysis.findings.recheck``); a raise becomes
    ``RecheckFault``, raised outside the handler so nothing of it travels along."""
    try:
        found: bool | None = recheck(
            record, ground.table, ground.seed, ground.categories
        )
    except Exception:  # a fault of the kind's own
        found = None
    if found is None:
        raise RecheckFault(FAULT) from None
    return found


def _dropped_for(draft: Draft, offered: set[str]) -> str | None:
    """Why ``draft`` is dropped, at the first rule it fails (the module docstring), or None."""
    if not draft.references or not set(draft.references) <= offered:
        return NO_RECORD
    if _PSEUDONYM.search(draft.text):
        return PSEUDONYM
    return None


def check(
    drafts: Sequence[Draft], given: Brief
) -> tuple[list[Draft], list[tuple[Draft, str]]]:
    """The paragraphs kept, and the ones dropped with their reason, each in order (the module docstring); ``given`` is
    what the answerer was given (the checks need the brief alone)."""
    offered = {o.reference for o in given.records}
    kept: list[Draft] = []
    dropped: list[tuple[Draft, str]] = []
    for draft in drafts:
        reason = _dropped_for(draft, offered)
        if reason is None:
            kept.append(draft)
        else:
            dropped.append((draft, reason))
    return kept, dropped
