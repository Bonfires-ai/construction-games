"""The group agent's symbolic harness: which findings a question triggers, and the check every sentence of an answer
passes before it is shown. The agent may state only the triggered records, one sentence per record, and every number,
category label and quotation in a sentence must appear in its record (spec, "The agent and the harness").

**Triggering** (``triggered``) is symbolic: no model decides which findings apply, nothing is taught to the kernel and
no engine runs. A question is read through the question forms, one finding construction per kind (``QUESTION_FORMS``:
"where does the group split on {topic}"), each a pattern over the question with case, spacing, hyphens and final marks
aside and any words before it. A form with a ``{topic}`` slot triggers the findings of its kind whose topic the slot
names, or one of whose categories it names: by a label (one of the finding's own, or a seed category's in the grammar)
or by a seed term (``Grammar.terms``, through ``seed.build.terms_in``). A form with no slot triggers every finding of
its kind. A question no form reads, or whose slot names nothing a finding holds, triggers nothing. The questions that
can be asked are then ``question_forms(findings)``: each form of a kind present, once per topic it holds. The shipped
seed has no terms, so on the real data a question names categories by their labels alone.

**The check** (``check``; ``verdicts`` gives each sentence's verdict, in order). A sentence is ``(text, finding id)``.
It is dropped at the first rule it fails, in this order, with a fixed reason that holds no text:

1. its id is among the triggered records (``NOT_TRIGGERED``);
2. that finding rechecks against the table (``analysis.findings.recheck``; ``NOT_RECHECKED``). A recheck that raises
   is a fault, not a dropped sentence: ``RecheckFault`` with the fixed message ``FAULT``, and the answer fails;
3. every number in it is a value of the finding's ``text_slots`` (``NUMBER``), and every quantity word holds there
   (``QUANTIFIER``; "Numbers" below);
4. every category label or id in it is a value of the finding's ``text_slots`` (``LABEL``), and every quoted span is,
   verbatim, a quotation of a work attached to a category the finding names (``QUOTATION``; "Quotations" below);
5. it holds no contributor's words (``CONTRIBUTOR``);
6. it names no person (``PERSON``): no person's row id as a whole word;
7. its finding kind's wording rules ("Wording" below);
8. no earlier kept sentence states the same finding (``REPEATED``): one sentence per record.

**Numbers.** Digits, and the plain number words "zero" to "nineteen", the tens to "ninety" and their compounds
("twenty-one", "twenty one"), must each be a value of the slots; a decimal is no count and is dropped. Masked first,
so not counted: the finding's own string slot values (a label holding a digit) and the citation (work id, passage) of
a quotation the sentence carries. Each quantity word must hold for a count and its total in the slots (``n`` of
``m``; ``n_a``, ``n_b``, ``both`` and ``k`` of ``m``; ``grounded`` and ``bare`` of ``n``; a listed count
``<x>_<i>_n`` of its side's count, ``other``'s of ``m``; uptake's ``held`` of ``categories``; a viewpoint's
``distinct`` of ``held``). ``confirmed``, ``pending``, ``opposed``, depth and breadth are no such count.

* "all", "every", "everyone", "everybody": a count of the ``m`` who spoke here equal to ``m``, above 0 (the ruling's
  "n == m");
* "none", "nobody", "no one", "noone": a count of the ``m`` who spoke here of 0, never ``both`` (0 on most divides,
  whatever the sentence says it of), or silences' ``silent`` or ``spoke`` of 0;
* "most", "majority": a count above half its total; "minority": above 0 and below half;
* "half" ("a half", "one half"), "a third" or "one third", "two thirds", "a quarter" or "one quarter", "three
  quarters": exactly that share of its total;
* refused whatever the counts, having no count to check or being a share: "many", "few", "several", "couple",
  "handful", "dozen", "hundred", "thousand", "million" (and their plurals), "percent", "per cent", "%".

Not covered: "some", "both", "only", "others", ordinals, and which count a quantity word or a number is about (only
that some count makes it true: "half" said of the grounded holders passes on a record where ``n`` is half of ``m``;
"nobody holds both" is refused, since ``both`` never licenses "none", and is written "0 hold both").

**Labels.** The label and id of every category in the category set are searched for, as whole words with case,
spacing and hyphens aside, outside quotation marks, once the finding's own string slot values are masked (longest
first: a label inside a longer allowed one is no hit). A label inside quotation marks is a quoted span.

**Quotations.** A quoted span is text inside “…”, "…" or «…»; a quotation mark left unpaired drops the sentence.
The allowed quotations come through one lookup (``Quotations``: a finding's category ids to the quotations allowed,
each with its work and passage), today ``seed_quotations`` over ``analysis.literature``. A span passes when, compared
as ``seed.texts.squash`` gives it (NFKC, straight quotes, spacing; case kept), it is a whole allowed quotation, or a run
of at least four whole words of one.

**Contributor text.** ``Ground.exclude`` holds the words of every entry of the sessions: text, about and link target,
of every status, placed or unattached (``contributor_texts``). A sentence holding one of four words or more is dropped,
found as a substring with case and spacing aside, or as a run of whole words (punctuation aside). A shorter text cannot
be told from ordinary words and is let through. A work's quotation is exempt only inside quotation marks and only when
it passes the quotation rule.

**Wording**, enforced where it is symbolic:

* a silence is never "n of m": two numbers joined by "of", "of the" or "out of" (``SILENCE_N_OF_M``);
* any other kind says nothing is "silent" or a "silence" (``SILENCE``): pending is not silence;
* a number that is ``pending``'s value and no other slot's needs "not yet confirmed" in the sentence (``PENDING``);
* a lone dissent says "oppose…" only when ``opposed`` is 1 (``OPPOSES``);
* a divide that is bounds (``bounded``): every number equal to ``both`` has "up to" right before it (``BOUND``). The
  sides need no "at least".

Not enforced: an objection divide worded as if the k hold a rival view; a share of a wider population worded without
a share word; a reason taken to imply a counted position above it.

**Bounds.** The table can count one person on both sides of a divide when they have a confirmed construction reading
whose words are not, as whole words, in the sentence it was read from (a form's literal text). ``bounded`` reads the
sessions the table was built from for such a reading of the divide's place by anyone counted on a side: the table alone
does not keep the words. A reading whose turn's text is not known (a state built by hand) counts as one: the safe side.
Only a divide between two categories has ``both``; an objection divide is never bounds.

Stated limit: a paraphrase that keeps the labels and numbers but drifts in meaning passes this check. It cannot detect
it.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from construction_games.analysis.categories import CategorySet
from construction_games.analysis.finding import Finding, Slots
from construction_games.analysis.findings import recheck
from construction_games.analysis.literature import literature
from construction_games.analysis.statements import counts
from construction_games.analysis.table import Session, Table
from construction_games.analysis.words import shares_run, words
from construction_games.interview.schema import TOPICS
from construction_games.seed.build import Grammar, terms_in
from construction_games.seed.model import Seed, lookup_key
from construction_games.seed.texts import squash as squash_text

__all__ = [
    "BOUND",
    "CONTRIBUTOR",
    "FAULT",
    "LABEL",
    "NOT_RECHECKED",
    "NOT_TRIGGERED",
    "NUMBER",
    "OPPOSES",
    "PENDING",
    "PERSON",
    "QUANTIFIER",
    "QUESTION_FORMS",
    "QUOTATION",
    "REPEATED",
    "SILENCE",
    "SILENCE_N_OF_M",
    "Ground",
    "Quotation",
    "Quotations",
    "RecheckFault",
    "bounded",
    "check",
    "contributor_texts",
    "ground_of",
    "question_forms",
    "seed_quotations",
    "triggered",
    "verdicts",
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

#: why a sentence was dropped (fixed, no text)
NOT_TRIGGERED = "it names no finding the question triggered"
NOT_RECHECKED = "its finding does not recheck against the table"
NUMBER = "a number in it is not a value of its finding"
QUANTIFIER = "a quantity word in it claims a count its finding does not hold"
LABEL = "a category label in it is not one of its finding's"
QUOTATION = (
    "a quoted span in it is not a quotation of a work its finding's categories cite"
)
CONTRIBUTOR = "it holds a contributor's words"
PERSON = "it names a person"
SILENCE_N_OF_M = "it words a silence as n of m"
SILENCE = "it speaks of silence for a finding that is not a silence"
PENDING = (
    "it says more of people whose reading is pending than that it is not yet confirmed"
)
OPPOSES = "it says opposes where its finding's categories are not opposed"
BOUND = "it gives how many hold both sides of a divide without 'up to' where that count is a bound"
REPEATED = "its finding already has a sentence"
#: the message of a recheck fault
FAULT = "a finding could not be rechecked against the table: the answer is withheld"

#: a word boundary on each side: no letter or digit next to it
_BEFORE = r"(?<![^\W_])"
_AFTER = r"(?![^\W_])"
#: what joins the words of a label as the term lookup does: whitespace, hyphens and en dashes
_JOIN = r"[\s\-‐‑–]+"
_JOINS = re.compile(_JOIN)
#: a quoted span, and a quotation mark
_QUOTED = re.compile(r"“([^“”]*)”|\"([^\"]*)\"|«([^«»]*)»")
_QUOTE_MARK = re.compile(r"[“”\"«»]")
#: a work's quotation is let through as an excerpt of at least this many words
_EXCERPT_WORDS = 4
#: a contributor text of fewer words is let through: it cannot be told from ordinary words
_CONTRIBUTOR_WORDS = 4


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


def _phrase(text: str) -> re.Pattern[str] | None:
    """``text`` as whole words, case, spacing and hyphens aside; None for a text with no words."""
    parts = [part for part in _JOINS.split(text) if part]
    if not parts:
        return None
    body = _JOIN.join(re.escape(part) for part in parts)
    return re.compile(_BEFORE + body + _AFTER, re.IGNORECASE)


def _names(text: str, phrase: str) -> bool:
    pattern = _phrase(phrase)
    return pattern is not None and pattern.search(text) is not None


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
    """The findings ``question`` triggers, read through ``QUESTION_FORMS`` (see the module docstring), in the order of
    ``findings``; [] when no form reads it or its slot names nothing a finding of the form's kind holds."""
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
        slot = match.group("slot")
        topics = {topic for topic in TOPICS if _names(slot, topic)}
        named = {c for term in terms_in(slot, grammar.terms) for c in term.categories}
        named |= {cid for cid, c in grammar.categories.items() if _names(slot, c.label)}
        chosen |= {
            f.id
            for f in of_kind
            if f.topic in topics
            or _strings(f.text_slots) & named
            or any(_names(slot, label) for label in _labels(f))
        }
    return [f for f in findings if f.id in chosen]


def question_forms(findings: Sequence[Finding]) -> list[str]:
    """The questions that can be asked of ``findings``: each form of a kind present (in ``QUESTION_FORMS`` order),
    once per topic its findings hold (in ``TOPICS`` order) when it has a slot."""
    out: list[str] = []
    for kind, form in QUESTION_FORMS.items():
        held = {f.topic for f in findings if _form_kind(f.kind) == kind}
        if not held:
            continue
        if _SLOT not in form:
            out.append(form)
            continue
        out += [form.replace(_SLOT, topic) for topic in TOPICS if topic in held]
    return out


# -- what a sentence is checked against ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Quotation:
    """A quotation a sentence may carry: the category it is attached through, the work, where in the work (a
    locator), and its words."""

    category: str
    work: str
    passage: str
    text: str


#: the one lookup quotations come through: a finding's category ids to the quotations allowed, each with its work and
#: passage. Today ``seed_quotations``; a searchable memory of the works can plug in behind it.
Quotations = Callable[[Sequence[str]], tuple[Quotation, ...]]


def seed_quotations(seed: Seed, categories: CategorySet) -> Quotations:
    """The seed-backed lookup: each source of each given category the category set holds, in the order given and of
    its sources (``literature.Literature.sources``); an id the set does not hold gives nothing."""
    lit = literature(seed, categories)

    def lookup(ids: Sequence[str]) -> tuple[Quotation, ...]:
        return tuple(
            Quotation(cid, work, passage, quote)
            for cid in dict.fromkeys(ids)
            if cid in lit.categories
            for work, passage, quote in lit.sources(cid)
        )

    return lookup


@dataclass(frozen=True)
class Ground:
    """What a sentence is checked against: the table and what it was built from (its sessions, the seed and the
    category set), the contributor texts to keep out, and the quotations lookup."""

    table: Table
    sessions: Mapping[str, Session]
    seed: Seed
    categories: CategorySet
    exclude: tuple[str, ...]
    quotations: Quotations


def contributor_texts(sessions: Mapping[str, Session]) -> tuple[str, ...]:
    """The words of every entry of ``sessions``, placed or unattached, of every status: its text, its about and its
    link target, each distinct text once, in order."""
    found: dict[str, None] = {}
    for session in sessions.values():
        graph = session.state
        placed = [fill for entries in graph.fills.values() for fill in entries]
        for fill in (*placed, *graph.unattached):
            for text in (fill.text, fill.about, fill.to or ""):
                if text.strip():
                    found.setdefault(text, None)
    return tuple(found)


def ground_of(
    sessions: Mapping[str, Session],
    table: Table,
    seed: Seed,
    categories: CategorySet,
    quotations: Quotations | None = None,
) -> Ground:
    """The ground of ``table``, built from ``sessions``: every entry's words kept out (``contributor_texts``), and
    ``quotations`` (by default ``seed_quotations(seed, categories)``)."""
    lookup = seed_quotations(seed, categories) if quotations is None else quotations
    return Ground(
        table, sessions, seed, categories, contributor_texts(sessions), lookup
    )


def _literal_reading(session: Session, state: str) -> bool:
    """Whether ``session`` has a confirmed construction reading of ``state`` that counts, whose words are not, as whole
    words, in the sentence its receipt spans, or whose turn's text is not known."""
    turns = {
        e.seq: e.text for e in session.events if e.kind == "said" and e.text is not None
    }
    for (at, _), entries in session.state.fills.items():
        if at != state:
            continue
        for fill in entries:
            if fill.receipt is None or fill.status != "confirmed" or not counts(fill):
                continue
            text = turns.get(fill.turn)
            if text is None:
                return True
            start, end = fill.receipt.span
            pattern = _phrase_exact(fill.text)
            if pattern is None or pattern.search(text[start:end]) is None:
                return True
    return False


def _phrase_exact(text: str) -> re.Pattern[str] | None:
    """``text`` as whole words, case and spacing aside (as the fold compares words)."""
    parts = text.split()
    if not parts:
        return None
    body = r"\s+".join(re.escape(part) for part in parts)
    return re.compile(_BEFORE + body + _AFTER, re.IGNORECASE)


def bounded(finding: Finding, ground: Ground) -> bool:
    """Whether a divide's counts are bounds: anyone counted on a side has a confirmed construction reading of the
    divide's place whose words are not, as whole words, in the sentence it was read from (or whose turn's text is not
    known), or has no session on the topic. False for any finding without ``both``."""
    slots = finding.text_slots
    if finding.kind != "divides" or "both" not in slots:
        return False
    topic, state = str(slots["topic"]), str(slots["state"])
    sides = {
        (topic, state, str(slots["category_a"])),
        (topic, state, str(slots["category_b"])),
    }
    for row in sorted({row for row, column in finding.cells if column in sides}):
        held = [
            s
            for s in ground.sessions.values()
            if s.row == row and s.state.topic == topic
        ]
        if not held or any(_literal_reading(s, state) for s in held):
            return True
    return False


# -- numbers and quantity words --------------------------------------------------------------------------------------

#: a number written in digits (its own word), a word (letters and digits: "p1" and "2nd" are no numbers), or "%"
_TOKEN = re.compile(r"(?<![^\W_])\d+(?:[.,]\d+)*(?![^\W_])|[^\W_]+|%")
_DIGITS = re.compile(r"\d+(?:[.,]\d+)*")
_WHOLE = re.compile(r"\d+|\d{1,3}(?:,\d{3})+")
_UNITS: dict[str, int] = {
    word: n
    for n, word in enumerate(
        (
            *"zero one two three four five six seven eight nine ten".split(),
            *"eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(),
        )
    )
}
_TENS: dict[str, int] = {
    word: 10 * n
    for n, word in enumerate(
        "twenty thirty forty fifty sixty seventy eighty ninety".split(), start=2
    )
}
_QUANTITY: dict[str, str] = {
    **dict.fromkeys(("all", "every", "everyone", "everybody"), "all"),
    **dict.fromkeys(("none", "nobody", "noone"), "none"),
    **dict.fromkeys(("most", "majority"), "most"),
    "minority": "minority",
    **dict.fromkeys(
        (
            *"many few several couple handful dozen dozens".split(),
            *"hundred hundreds thousand thousands million millions percent %".split(),
        ),
        "never",
    ),
}
#: a share's denominator by its word, alone ("half") or after "a", "one" or a number word
_SHARE: dict[str, int] = {
    "half": 2,
    "halves": 2,
    "third": 3,
    "thirds": 3,
    "quarter": 4,
    "quarters": 4,
}
#: the total each count of people (or of a work's categories, or of a viewpoint's columns) is of
_TOTAL: dict[str, str] = {
    "n": "m",
    "n_a": "m",
    "n_b": "m",
    "both": "m",
    "k": "m",
    "grounded": "n",
    "bare": "n",
    "held": "categories",
    "distinct": "held",
}
_LISTED = re.compile(r"(?P<prefix>.+)_\d+_n")
_LISTED_TOTAL: dict[str, str] = {"reason_a": "n_a", "reason_b": "n_b", "other": "m"}
#: "all" and "none" speak of the m who spoke here; "none" never of ``both`` (0 on most divides, whatever is said)
_OF_EVERYONE = "m"
_NEVER_NONE = ("both",)
#: place-level counts that can be 0 for "none" (they have no total)
_PLACE_COUNTS = ("silent", "spoke")


@dataclass(frozen=True)
class _Number:
    start: int
    end: int
    value: int | None  # None: not a whole count


#: a quantity claim: its kind ("all", "none", "most", "minority", "share", "never") and, for a share, k of d
_Claim = tuple[str, int, int]


def _read(text: str) -> tuple[list[_Number], list[_Claim]]:
    """The numbers (digits and number words) and quantity claims in ``text``, in order."""
    tokens = [
        (m.group(0).casefold(), m.start(), m.end()) for m in _TOKEN.finditer(text)
    ]
    numbers: list[_Number] = []
    claims: list[_Claim] = []
    at = 0
    while at < len(tokens):
        word, start, end = tokens[at]
        after = tokens[at + 1][0] if at + 1 < len(tokens) else ""
        step = 1
        if _DIGITS.fullmatch(word):
            whole = _WHOLE.fullmatch(word) is not None
            numbers.append(
                _Number(start, end, int(word.replace(",", "")) if whole else None)
            )
        elif word == "no" and after == "one":
            claims.append(("none", 0, 0))
            step = 2
        elif word == "per" and after == "cent":
            claims.append(("never", 0, 0))
            step = 2
        elif word in ("a", "one") and after in ("half", "third", "quarter"):
            claims.append(("share", 1, _SHARE[after]))
            step = 2
        elif word in _UNITS and after in ("halves", "thirds", "quarters"):
            claims.append(("share", _UNITS[word], _SHARE[after]))
            step = 2
        elif word in _TENS and 0 < _UNITS.get(after, 0) < 10:
            numbers.append(
                _Number(start, tokens[at + 1][2], _TENS[word] + _UNITS[after])
            )
            step = 2
        elif word in _TENS or word in _UNITS:
            numbers.append(_Number(start, end, _TENS.get(word, _UNITS.get(word))))
        elif word == "half":
            claims.append(("share", 1, 2))
        elif word in _QUANTITY:
            claims.append((_QUANTITY[word], 0, 0))
        at += step
    return numbers, claims


def _is_int(value: object) -> bool:
    return type(value) is int


def _total(key: str) -> str | None:
    if key in _TOTAL:
        return _TOTAL[key]
    listed = _LISTED.fullmatch(key)
    return _LISTED_TOTAL.get(listed.group("prefix"), "n") if listed else None


def _pairs(slots: Slots, of: str | None = None) -> list[tuple[str, int, int]]:
    """Each count of the slots as ``(key, count, total)``; only the counts of the total ``of`` when given."""
    out: list[tuple[str, int, int]] = []
    for key, value in slots.items():
        total = _total(key)
        whole = slots.get(total) if total else None
        if of is not None and total != of:
            continue
        if (
            isinstance(value, int)
            and isinstance(whole, int)
            and _is_int(value)
            and _is_int(whole)
        ):
            out.append((key, value, whole))
    return out


def _holds(claim: _Claim, slots: Slots) -> bool:
    kind, k, d = claim
    pairs = [(c, t) for _, c, t in _pairs(slots)]
    if kind == "all":
        return any(c == t > 0 for _, c, t in _pairs(slots, _OF_EVERYONE))
    if kind == "none":
        people = [
            c for key, c, _ in _pairs(slots, _OF_EVERYONE) if key not in _NEVER_NONE
        ]
        people += [slots[key] for key in _PLACE_COUNTS if _is_int(slots.get(key))]
        return 0 in people
    if kind == "most":
        return any(2 * c > t for c, t in pairs)
    if kind == "minority":
        return any(0 < 2 * c < t for c, t in pairs)
    if kind == "share":
        return any(t > 0 and d * c == k * t for c, t in pairs)
    return False


# -- the check -------------------------------------------------------------------------------------------------------

_N_OF_M = re.compile(r"\s+(?:out\s+)?of\s+(?:the\s+)?", re.IGNORECASE)
_SILENCE = re.compile(_BEFORE + r"silen(?:t|ce|ces)" + _AFTER, re.IGNORECASE)
_OPPOSE = re.compile(_BEFORE + r"oppos\w*", re.IGNORECASE)
_UP_TO = re.compile(_BEFORE + r"up\s+to\s*$", re.IGNORECASE)
_NOT_YET = "not yet confirmed"


def _flat(text: str) -> str:
    return " ".join(text.casefold().split())


def _mask(text: str, phrases: Iterable[str]) -> str:
    """``text`` with every phrase (whole words, case, spacing and hyphens aside) replaced by a separator, the longest
    first."""
    for phrase in sorted(set(phrases), key=len, reverse=True):
        pattern = _phrase(phrase)
        if pattern is not None:
            text = pattern.sub(" ; ", text)
    return text


def _quotes(span: str, quotation: str) -> bool:
    """Whether ``span`` is, verbatim (``squash``), the whole quotation or a run of at least ``_EXCERPT_WORDS`` whole
    words of it."""
    said, quoted = squash_text(span), squash_text(quotation)
    if not said:
        return False
    if said == quoted:
        return True
    if len(words(said)) < _EXCERPT_WORDS:
        return False
    return re.search(_BEFORE + re.escape(said) + _AFTER, quoted) is not None


@dataclass
class _Checker:
    """One answer's check: what it is checked against, and what it has worked out once."""

    records: dict[str, Finding]
    ground: Ground
    ids: frozenset[str] = frozenset()
    known: list[re.Pattern[str]] = field(default_factory=list)
    people: list[re.Pattern[str]] = field(default_factory=list)
    exclude: list[tuple[str, tuple[str, ...]]] = field(default_factory=list)
    rechecked: dict[str, bool] = field(default_factory=dict)
    bounds: dict[str, bool] = field(default_factory=dict)

    def __post_init__(self) -> None:
        held = self.ground.categories.categories
        self.ids = frozenset(c.id for c in held)
        names = {n for c in held for n in (c.label, c.id)}
        self.known = [p for p in map(_phrase, sorted(names)) if p is not None]
        self.people = [
            p for p in map(_phrase, self.ground.table.people()) if p is not None
        ]
        long = {t for t in self.ground.exclude if len(words(t)) >= _CONTRIBUTOR_WORDS}
        self.exclude = [(_flat(t), words(t)) for t in sorted(long)]

    def rechecks(self, record: Finding) -> bool:
        if record.id not in self.rechecked:
            g = self.ground
            try:
                self.rechecked[record.id] = recheck(
                    record, g.table, g.seed, g.categories
                )
            except Exception:  # a fault of the kind's own: the answer fails, with nothing of its message
                raise RecheckFault(FAULT) from None
        return self.rechecked[record.id]

    def is_bound(self, record: Finding) -> bool:
        if record.id not in self.bounds:
            self.bounds[record.id] = bounded(record, self.ground)
        return self.bounds[record.id]

    def reason(self, text: str, record: Finding | None) -> str | None:
        """Why ``text`` is dropped, at the first rule it fails (the module docstring), or None."""
        if record is None:
            return NOT_TRIGGERED
        if not self.rechecks(record):
            return NOT_RECHECKED
        slots = record.text_slots
        allowed = self.ground.quotations(sorted(_strings(slots) & self.ids))
        carried: list[Quotation] = []
        quoted = _QUOTE_MARK.search(_QUOTED.sub(" | ", text)) is None
        for match in _QUOTED.finditer(text):
            span = next(group for group in match.groups() if group is not None)
            found = next((q for q in allowed if _quotes(span, q.text)), None)
            quoted = quoted and found is not None
            carried += [found] if found is not None else []
        bare = _QUOTED.sub(" | ", text)
        citations = [q.work for q in carried] + [q.passage for q in carried]
        masked = _mask(bare, [*_strings(slots), *citations])
        numbers, claims = _read(masked)
        ints = {key: value for key, value in slots.items() if _is_int(value)}
        if any(n.value is None or n.value not in ints.values() for n in numbers):
            return NUMBER
        if not all(_holds(claim, slots) for claim in claims):
            return QUANTIFIER
        if any(pattern.search(masked) for pattern in self.known):
            return LABEL
        if not quoted:
            return QUOTATION
        if self.contributes(bare):
            return CONTRIBUTOR
        if any(pattern.search(bare) for pattern in self.people):
            return PERSON
        return self.wording(record, masked, numbers, ints, bare)

    def contributes(self, bare: str) -> bool:
        flat, said = _flat(bare), words(bare)
        return any(
            text in flat or shares_run(run, said, len(run))
            for text, run in self.exclude
        )

    def wording(
        self,
        record: Finding,
        masked: str,
        numbers: list[_Number],
        ints: dict[str, str | int],
        bare: str,
    ) -> str | None:
        kind, slots = record.kind, record.text_slots
        joined = any(
            _N_OF_M.fullmatch(masked[a.end : b.start])
            for a, b in zip(numbers, numbers[1:])
        )
        if kind == "silences" and joined:
            return SILENCE_N_OF_M
        if kind != "silences" and _SILENCE.search(masked):
            return SILENCE
        for n in numbers:
            holding = [key for key, value in ints.items() if value == n.value]
            if holding == ["pending"] and _NOT_YET not in _flat(bare):
                return PENDING
        if (
            kind == "lone_dissent"
            and slots.get("opposed") != 1
            and _OPPOSE.search(masked)
        ):
            return OPPOSES
        if self.is_bound(record):
            both = slots["both"]
            if any(
                n.value == both and not _UP_TO.search(masked[: n.start])
                for n in numbers
            ):
                return BOUND
        return None


def verdicts(
    sentences: Sequence[tuple[str, str]], records: Sequence[Finding], ground: Ground
) -> list[tuple[str, str, str | None]]:
    """Each sentence ``(text, finding id)`` with the reason it is dropped, or None when it is kept, in order (the module
    docstring). ``RecheckFault`` when a finding's recheck raises."""
    checker = _Checker({r.id: r for r in records}, ground)
    stated: set[str] = set()
    out: list[tuple[str, str, str | None]] = []
    for text, fid in sentences:
        reason = checker.reason(text, checker.records.get(fid))
        if reason is None and fid in stated:
            reason = REPEATED
        if reason is None:
            stated.add(fid)
        out.append((text, fid, reason))
    return out


def check(
    sentences: Sequence[tuple[str, str]], records: Sequence[Finding], ground: Ground
) -> tuple[list[str], list[tuple[str, str]]]:
    """The sentences kept, and the ones dropped with their reason, each in order (``verdicts``)."""
    found = verdicts(sentences, records, ground)
    kept = [text for text, _, reason in found if reason is None]
    dropped = [(text, reason) for text, _, reason in found if reason is not None]
    return kept, dropped
