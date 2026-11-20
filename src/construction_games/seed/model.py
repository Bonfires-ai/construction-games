"""The seed as data: categories synthesised from the bibliography, the forms that read a turn and the terms they
define, with its JSON form and the checks that keep each citation attached to the category that carries it.

A ``Category`` is one view the literature holds, citing one or more works: each ``Source`` is a work, a passage (where
in the work: a locator) and a verbatim quotation of it, checked against that work's text by ``Seed.problems``. It hangs
in the tree of states (``under``: a reason, objection, condition or link under a position, an example under a reason, a
position under a meaning or nothing, a meaning under nothing), a link names the ``other_topic`` it links to, and its
``says`` are the everyday phrasings the category grammar is taught (``analysis.categories.seed_categories``). A
``Form`` is a sentence pattern taught as one construction whose body runs its ``Step``s in order; a step may express a
category. A form with ``answers`` is an answer form (read only when that state was asked), with one step whose
``about`` is the reader's ``ASKED_ABOUT`` literal. A ``Term`` is a word (or a hyphenated one) defined by meaning
categories (two works that define it differently give two); it is no construction: its categories are cited when it
occurs in an entry's words, by ``seed.build.terms_in``, which compares texts as ``lookup_key`` gives them.

``Seed.problems(texts)`` lists every problem in a plain sentence each; ``structural_problems`` is the part of them that
makes a build meaningless (``seed.build.build_grammar`` raises for those). ``literal_problems(form)`` is a separate
check of a form's literal arguments (words the person says), not part of either. The JSON is
``{"categories": [...], "forms": [...], "terms": [...]}``, a category's sources being ``[{"work", "passage", "quote",
"quote_sha256"}]`` and a form ``{"text", "steps": [{"tool", "args", "category"}], "answers"}``. ``load_seed`` refuses a
missing, mistyped or unknown field; ``dump_seed`` writes canonical JSON (sorted keys, 2-space indent, trailing
newline). The demo's seed is the file ``SEED_FILE``, written by ``scripts/convert_seed.py``.
"""

from __future__ import annotations

import functools
import hashlib
import json
import re
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast

from memory_kernel.runtime.constructions import CompileError, CxnSpec, normalised_form

from construction_games.interview.reader import (
    ASKED_ABOUT,
    SLOT,
    UNKNOWN_SLOT_KIND,
    unknown_slot_kind,
)
from construction_games.interview.schema import (
    PARENT,
    STATES,
    TOOL_STATE,
    TOPICS,
    load_catalogue,
)
from construction_games.seed.texts import (
    COPY_RUN,
    MAX_QUOTE,
    SeedError,
    copies_text,
    quote_is_substantial,
    squash,
    verify_quote,
)

#: a slot in a form's text, ``{Name}`` or ``{Name:kind}``, as the kernel's teach finds them (``reader.SLOT``)
_SLOT = SLOT
#: a step's argument that names a slot: ``{Name}``, with no kind (the kernel's body writes none)
_ARG_SLOT = re.compile(r"\{([^{}:]*)\}")
#: one word: letters or digits, which a hyphen or an apostrophe may join ("cosmo-local")
_WORD = re.compile(r"[^\W_]+(?:[-'’][^\W_]+)*")
#: what the term lookup reads as one space: runs of whitespace, hyphens (ASCII, U+2010, U+2011) and en dashes
_JOINS = re.compile(r"[\s\-\u2010\u2011\u2013]+")
OPPOSITIONS = ("cited", "inferred")
#: the demo's seed, beside the bibliography it cites
SEED_FILE = Path(__file__).with_name("seed.json")
#: the longest a category's label, a source's passage and a category's claim, a form's text, a step's literal argument
#: and a term may be, in characters, and the most steps a form may have: only a quotation carries a work's words, and
#: it is capped by ``texts.MAX_QUOTE`` (a passage is a locator, capped and never checked for copying)
MAX_LABEL = 80
MAX_PASSAGE = 120
MAX_CLAIM = 400
MAX_FORM_TEXT = 120
MAX_LITERAL = 80
MAX_TERM = 40
MAX_STEPS = 3
#: the fields of a category checked for their cap and for copying the works it cites
_CATEGORY_CAPS = (("label", MAX_LABEL), ("claim", MAX_CLAIM))


@dataclass(frozen=True)
class Source:
    work: str  # a Work id from the bibliography
    # where in the work (page, chapter or post title), free text: a locator
    passage: str
    quote: str  # verbatim, at most 300 characters
    quote_sha256: str  # sha256 of squash(quote), hex


@dataclass(frozen=True)
class Category:
    id: str  # slug, unique
    topic: str  # one of TOPICS
    state: str  # one of STATES
    label: str  # short name, written by a model or a person
    claim: str  # the compressed statement of the view the works hold
    # one or more: each work it cites, with a passage and a quotation
    sources: tuple[Source, ...]
    says: tuple[str, ...] = ()  # everyday phrasings, taught to the category grammar
    # the id of the category it hangs under, or "" (a meaning; a position may)
    under: str = ""
    other_topic: str = ""  # a link's other topic; "" for every other state
    opposes: tuple[str, ...] = ()  # category ids
    opposition: Literal["cited", "inferred"] | None = (
        None  # required when opposes is not empty
    )


@dataclass(frozen=True)
class Step:
    tool: str  # a catalogue tool
    args: dict[
        str, str
    ]  # every parameter of the tool: "{Name}" for a slot, anything else a literal
    category: str | None = None  # the category this step expresses, if any


@dataclass(frozen=True)
class Form:
    text: str  # e.g. "{X} is a means, not an end"; slots written {Name}, {Name:np} or {Name:clause}
    steps: tuple[Step, ...]  # one or more, taught in order as the body
    answers: str | None = (
        None  # a state: an answer form for that state; exactly one step
    )


@dataclass(frozen=True)
class Term:
    text: str  # one word, e.g. "stigmergy"
    topic: str
    categories: tuple[
        str, ...
    ]  # the meaning categories that define it (two works defining it differently = two)


@dataclass(frozen=True)
class Seed:
    categories: tuple[Category, ...]
    forms: tuple[Form, ...]
    terms: tuple[Term, ...]

    def problems(self, texts: Mapping[str, str]) -> list[str]:
        """Every problem of the seed, one plain sentence each, in the order categories, forms, terms; ``texts`` maps a
        work id to that work's text. Never raises."""
        return [sentence for _, sentence in _checks(self, texts)]


def structural_problems(seed: Seed) -> list[str]:
    """The problems that make building ``seed`` meaningless: a form with no steps, an unknown tool, a step's args not
    naming the tool's parameters, an unknown topic or state, a duplicate category id, a step or term naming an unknown
    category, an answer form that is not what ``teach_answer_forms`` teaches (not one step or one slot, its tool not
    answering ``answers`` or taking more than ``about`` and ``text``, its ``about`` not ``ASKED_ABOUT``, its ``text``
    not the form's slot), forms of one runtime that are one form to the kernel (``skeleton``: the kernel would keep
    whichever is taught first), a main form and an answer form with one text, and terms that are one term to the lookup
    (``lookup_key``). Quotations are never checked here."""
    return [sentence for structural, sentence in _checks(seed, None) if structural]


def form_problems(form: Form, categories: Mapping[str, Category]) -> list[str]:
    """Every problem of ``form`` taken on its own, structural or not, one plain sentence each: no steps or more than
    ``MAX_STEPS``, a text longer than ``MAX_FORM_TEXT`` or a literal argument longer than ``MAX_LITERAL``, a slot of
    another kind than ``np`` or ``clause`` (``reader.UNKNOWN_SLOT_KIND``: the kernel's teach refuses the form), an unknown
    tool, args not naming the tool's parameters, an unknown category or one of another state than its step's tool, a
    slot used but not written or written but not used, and the answer-form rules. ``categories`` maps the ids its
    steps may name. Whether it duplicates another form is not checked here."""
    return [sentence for _, sentence in _form_checks([form], categories)]


def term_problems(term: Term, categories: Mapping[str, Category]) -> list[str]:
    """Every problem of ``term`` taken on its own, one plain sentence each: not one word, an unknown topic, a category
    that is unknown or not a meaning. ``categories`` maps the ids it may name."""
    return [sentence for _, sentence in _term_checks([term], categories)]


def literal_problems(form: Form) -> list[str]:
    """Each literal argument of ``form``'s steps that is not words of the form's text, one plain sentence each. A
    literal (an argument that names no slot and is not the reader's ``ASKED_ABOUT``) must occur in the text outside its
    slots, as whole words, case and spacing aside: the words a reading records must be words the person said, or the
    table cannot find them in the sentence (a form's literal found nowhere in its turn miscounts). This check is not
    part of ``Seed.problems`` or ``form_problems``: the conversion of the synthesised seed and its tests run it on the
    shipped forms."""
    literals: list[str] = []
    at = 0
    for match in _SLOT.finditer(form.text):
        literals.append(form.text[at : match.start()])
        at = match.end()
    literals.append(form.text[at:])
    out: list[str] = []
    for number, step in enumerate(form.steps, start=1):
        for value in step.args.values():
            words = value.split()
            if (
                not words
                or value == ASKED_ABOUT
                or _SLOT.fullmatch(value.strip()) is not None
            ):
                continue
            run = re.compile(
                r"(?<![^\W_])" + r"\s+".join(map(re.escape, words)) + r"(?![^\W_])",
                re.IGNORECASE,
            )
            if not any(run.search(literal) for literal in literals):
                out.append(
                    f"form {form.text!r}, step {number}: the literal {value!r} is not words of the form's text"
                )
    return out


def quote_sha256(quote: str) -> str:
    """What a category's ``quote_sha256`` must be: the sha256 (hex) of ``squash(quote)``."""
    return _sha256(quote)


def lookup_key(text: str) -> str:
    """``text`` as the term lookup compares it: lowercased, every run of whitespace, hyphens and en dashes one space,
    ends trimmed ("Re-use" and "re  use" are both "re use")."""
    return _JOINS.sub(" ", text.lower()).strip()


@functools.lru_cache(maxsize=4096)
def skeleton(text: str) -> tuple[str, ...]:
    """A form's literal skeleton as the kernel compares forms at teach time: each literal normalised by the kernel's
    public ``normalised_form`` (lowercased, verbs as marked lemmas, spacing as tokens), every slot ``{}`` whatever its
    name, so "{X} is too slow", "{Y} Is too  slow" and "{X} are too slow" are one skeleton. A text the kernel's
    compiler refuses, or one longer than ``MAX_FORM_TEXT`` (never handed to the kernel's normaliser and its parser),
    falls back to the text with its slots renamed."""
    if len(text) > MAX_FORM_TEXT:
        return (_SLOT.sub("{}", text),)
    parts: list[str | dict[str, str]] = []
    at = 0
    for match in [*_SLOT.finditer(text), None]:
        literal = text[at : match.start() if match else len(text)].strip()
        if literal:
            parts.append(literal)
        if match is None:
            break
        parts.append({"slot": f"s{len(parts)}", "fills": "np"})
        at = match.end()
    try:
        shell = CxnSpec(
            id="skeleton",
            kind="taught",
            unit="root",
            form=parts,
            meaning=[["answer", "?_"]],
        )
        form = normalised_form(shell)
    except CompileError:
        return (_SLOT.sub("{}", text),)
    return tuple("{}" if isinstance(part, dict) else part for part in form)


def slots(text: str) -> list[str]:
    """The slot names of a form's text, in order, stripped, each without the kind it may write (``{Y:clause}`` gives
    ``Y``)."""
    return [match.group(1).strip() for match in _SLOT.finditer(text)]


def step_slot(value: str) -> str | None:
    """The slot an argument names (``"{X}"`` gives ``X``), or None for a literal. An argument writes no kind, so
    ``"{X:clause}"`` names no slot here; a main form's checks refuse it with its cause (``_slot_checks``)."""
    match = _ARG_SLOT.fullmatch(value.strip())
    return match.group(1).strip() if match else None


@functools.cache
def _tool_params() -> dict[str, tuple[str, ...]]:
    return {tool.name: tool.args for tool in load_catalogue().tools}


def _sha256(quote: str) -> str:
    return hashlib.sha256(squash(quote).encode("utf-8")).hexdigest()


# -- the checks: (structural, sentence) ------------------------------------------------------------------------------


def _checks(seed: Seed, texts: Mapping[str, str] | None) -> Iterator[tuple[bool, str]]:
    """Every problem as ``(structural, sentence)``; the quotation checks only when ``texts`` is given."""
    known = {category.id: category for category in seed.categories}
    yield from _category_checks(seed.categories, known, texts)
    yield from _form_checks(seed.forms, known)
    yield from _term_checks(seed.terms, known)


def _duplicates(values: Sequence[str]) -> list[tuple[str, int]]:
    return [(value, n) for value, n in Counter(values).items() if n > 1]


def _category_checks(
    categories: Sequence[Category],
    known: Mapping[str, Category],
    texts: Mapping[str, str] | None,
) -> Iterator[tuple[bool, str]]:
    for value, n in _duplicates([c.id for c in categories]):
        yield True, f"category id {value!r} is declared {n} times"
    for c in categories:
        name = f"category {c.id!r}"
        if c.topic not in TOPICS:
            yield True, f"{name}: unknown topic {c.topic!r}"
        if c.state not in STATES:
            yield True, f"{name}: unknown state {c.state!r}"
        for field, cap in _CATEGORY_CAPS:
            if len(getattr(c, field)) > cap:
                yield False, f"{name}: its {field} is longer than {cap} characters"
        if not c.sources:
            yield False, f"{name} cites no source"
        for number, source in enumerate(c.sources, start=1):
            yield from _source_checks(f"{name}, source {number}", source, texts)
        if texts is not None:
            for work in dict.fromkeys(s.work for s in c.sources if s.work in texts):
                for field, _ in _CATEGORY_CAPS:
                    if copies_text(texts[work], getattr(c, field)):
                        yield (
                            False,
                            f"{name}: its {field} copies {COPY_RUN} or more consecutive words of the work {work!r}",
                        )
        yield from _tree_checks(c, known)
        for other in c.opposes:
            if other == c.id:
                yield False, f"{name} opposes itself"
            elif other not in known:
                yield False, f"{name} opposes {other!r}, which is not a category"
        if c.opposes and c.opposition is None:
            yield (
                False,
                f"{name} opposes other categories but gives no opposition (cited or inferred)",
            )
        if c.opposition is not None and not c.opposes:
            yield False, f"{name} gives an opposition but opposes nothing"


def _source_checks(
    where: str, source: Source, texts: Mapping[str, str] | None
) -> Iterator[tuple[bool, str]]:
    """One source's checks: its passage's cap; with ``texts``, its work among them, its quotation within
    ``MAX_QUOTE``, found in that work and substantial, and its ``quote_sha256``. A passage is a locator (a post or
    essay title can be twelve words of the work and more), never checked for copying."""
    if len(source.passage) > MAX_PASSAGE:
        yield False, f"{where}: its passage is longer than {MAX_PASSAGE} characters"
    if texts is None:
        return
    if source.work not in texts:
        yield False, f"{where}: the work {source.work!r} is not among the texts"
    elif len(source.quote) > MAX_QUOTE:
        yield False, f"{where}: the quotation is longer than {MAX_QUOTE} characters"
    elif not verify_quote(texts[source.work], source.quote):
        yield (
            False,
            f"{where}: the quotation is not found in the work {source.work!r}",
        )
    elif not quote_is_substantial(texts[source.work], source.quote):
        yield False, f"{where}: the quotation is too short or cuts a word"
    if source.quote_sha256 != _sha256(source.quote):
        yield (
            False,
            f"{where}: quote_sha256 is not the sha256 of the squashed quotation",
        )


def _tree_checks(
    c: Category, known: Mapping[str, Category]
) -> Iterator[tuple[bool, str]]:
    """Where ``c`` hangs and what it links to: a meaning under nothing; a position under a meaning of its topic or
    nothing; a reason, objection, condition or link under a position of its topic; an example under a reason of its
    topic (``schema.PARENT``). A link names its other topic, one of ``TOPICS`` and not its own; no other state names
    one. A category of an unknown state is reported as that (a structural problem) and not here."""
    name = f"category {c.id!r}"
    if c.state not in PARENT:
        return
    parent_state = PARENT[c.state]
    if parent_state is None:
        if c.under:
            yield False, f"{name}: a meaning hangs under nothing, not {c.under!r}"
    elif not c.under:
        if c.state != "position":
            yield (
                False,
                f"{name} hangs under nothing; {_a(c.state)} hangs under {_a(parent_state)}",
            )
    else:
        parent = known.get(c.under)
        wanted = "a meaning or nothing" if c.state == "position" else _a(parent_state)
        if parent is None:
            yield False, f"{name} hangs under {c.under!r}, which is not a category"
        elif parent.state != parent_state:
            yield (
                False,
                f"{name} hangs under {c.under!r}, {_a(parent.state)} category; {_a(c.state)} hangs under {wanted}",
            )
        elif parent.topic != c.topic:
            yield (
                False,
                f"{name} hangs under {c.under!r}, a category of another topic",
            )
    if c.state == "link":
        if c.other_topic not in TOPICS or c.other_topic == c.topic:
            yield (
                False,
                f"{name}: a link names its other topic (other_topic), one of {list(TOPICS)} and not its own",
            )
    elif c.other_topic:
        yield False, f"{name}: only a link names an other topic, not {_a(c.state)}"


def _a(word: str) -> str:
    """``word`` after its indefinite article: "an example", "a reason"."""
    return f"{'an' if word[:1] in 'aeiou' else 'a'} {word}"


def _form_checks(
    forms: Sequence[Form], known: Mapping[str, Category]
) -> Iterator[tuple[bool, str]]:
    params = _tool_params()
    for form in forms:
        name = f"form {form.text!r}"
        if len(form.text) > MAX_FORM_TEXT:
            yield False, f"{name} is longer than {MAX_FORM_TEXT} characters"
        if unknown_slot_kind(form.text):
            yield False, f"{name}: {UNKNOWN_SLOT_KIND}"
        if len(form.steps) > MAX_STEPS:
            yield (
                False,
                f"{name} has {len(form.steps)} steps; a form has at most {MAX_STEPS}",
            )
        if not form.steps:
            yield True, f"{name} has no steps"
            continue
        for number, step in enumerate(form.steps, start=1):
            where = f"{name}, step {number}"
            if any(
                step_slot(value) is None and len(value) > MAX_LITERAL
                for value in step.args.values()
            ):
                yield (
                    False,
                    f"{where}: a literal argument is longer than {MAX_LITERAL} characters",
                )
            tool_params = params.get(step.tool)
            if tool_params is None:
                yield True, f"{where}: unknown tool {step.tool!r}"
            elif set(step.args) != set(tool_params):
                yield (
                    True,
                    f"{where}: the args name {sorted(step.args)}, but the tool {step.tool!r} takes "
                    f"{sorted(tool_params)}",
                )
            if step.category is not None:
                category = known.get(step.category)
                tool_state = TOOL_STATE.get(step.tool)
                if category is None:
                    yield True, f"{where}: unknown category {step.category!r}"
                elif tool_state is not None and category.state != tool_state:
                    yield (
                        False,
                        f"{where}: {step.category!r} is a {category.state} category, but the tool "
                        f"{step.tool!r} fills {tool_state}",
                    )
        if form.answers is None:
            yield from _slot_checks(form)
        else:
            yield from _answer_checks(form)
    yield from _duplicate_form_checks(forms)


def _slot_checks(form: Form) -> Iterator[tuple[bool, str]]:
    """A main form's slots: every slot a step uses is in the text, every slot of the text is used, and no step writes a
    kind in a slot (the kernel's body parser reads ``{Y:clause}`` as a slot named ``Y:clause``, in no form, and refuses
    the form; the slot then counts as used, so only that problem is reported)."""
    name = f"form {form.text!r}"
    written = slots(form.text)
    used: set[str] = set()
    for number, step in enumerate(form.steps, start=1):
        for value in step.args.values():
            kinded = _SLOT.fullmatch(value.strip())
            if kinded is not None and kinded.group(2) is not None:
                slot = kinded.group(1).strip()
                used.add(slot)
                yield (
                    False,
                    f"{name}, step {number}: the args write a kind in the slot {value.strip()}; a step writes the slot "
                    + f"as {{{slot}}}",
                )
                continue
            slot = step_slot(value)
            if slot is None:
                continue
            used.add(slot)
            if slot not in written:
                yield (
                    False,
                    f"{name}, step {number}: the args use the slot {{{slot}}}, which the text does not have",
                )
    for slot in written:
        if slot not in used:
            yield False, f"{name}: no step uses the text's slot {{{slot}}}"


def _answer_checks(form: Form) -> Iterator[tuple[bool, str]]:
    """An answer form is what ``teach_answer_forms`` teaches: one step of a tool answering ``answers`` that takes only
    ``about`` (the ``ASKED_ABOUT`` literal) and ``text`` (the form's one slot)."""
    name = f"answer form {form.text!r}"
    written = slots(form.text)
    if len(written) != 1:
        yield True, f"{name} has {len(written)} slots; an answer form has one slot"
    if len(form.steps) != 1:
        yield True, f"{name} has {len(form.steps)} steps, not exactly one step"
        return
    step = form.steps[0]
    tool_params = _tool_params().get(step.tool)
    if tool_params is None:
        return  # reported as an unknown tool
    tool_state = TOOL_STATE.get(step.tool)
    if tool_state != form.answers:
        yield (
            True,
            f"{name}: the tool {step.tool!r} fills {tool_state}, so it does not answer {form.answers!r}",
        )
    if set(tool_params) != {"about", "text"}:
        yield (
            True,
            f"{name}: the tool {step.tool!r} takes {sorted(tool_params)}, but an answer form gives only about and "
            + "text",
        )
    if step.args.get("about") != ASKED_ABOUT:
        yield True, f"{name}: its about argument must be the literal {ASKED_ABOUT!r}"
    if len(written) == 1 and step_slot(step.args.get("text", "")) != written[0]:
        yield (
            True,
            f"{name}: its step's text argument must be the form's slot {{{written[0]}}}",
        )


def _duplicate_form_checks(forms: Sequence[Form]) -> Iterator[tuple[bool, str]]:
    """Forms of one kind (the main forms; the answer forms) that are one form to the kernel (``skeleton``): the kernel
    keeps whichever is taught first. And a main form and an answer form with one text: their constructions could share
    an id in the citation map. A main form and an answer form of one skeleton but other texts are not a structural
    problem: all forms are taught in one runtime, and the kernel refuses the answer form, taught second, at build time
    (``build.build_grammar`` records it in ``refused``)."""
    main = [form.text for form in forms if form.answers is None]
    answers = [form.text for form in forms if form.answers is not None]
    for texts in (main, answers):
        by_skeleton: dict[tuple[str, ...], list[str]] = {}
        for text in texts:
            by_skeleton.setdefault(skeleton(text), []).append(text)
        for same in by_skeleton.values():
            if len(same) == 1:
                continue
            if len(set(same)) == 1:
                yield True, f"form text {same[0]!r} is declared {len(same)} times"
            else:
                yield (
                    True,
                    f"the forms {sorted(set(same))} are one form to the kernel (the same literals once normalised, "
                    + "whatever their slots' names)",
                )
    for text in sorted(set(main) & set(answers)):
        yield True, f"a main form and an answer form share the text {text!r}"


def _term_checks(
    terms: Sequence[Term], known: Mapping[str, Category]
) -> Iterator[tuple[bool, str]]:
    for term in terms:
        name = f"term {term.text!r}"
        if not _WORD.fullmatch(term.text):
            yield False, f"{name} is not one word"
        if len(term.text) > MAX_TERM:
            yield False, f"{name} is longer than {MAX_TERM} characters"
        if term.topic not in TOPICS:
            yield True, f"{name}: unknown topic {term.topic!r}"
        for ref in term.categories:
            category = known.get(ref)
            if category is None:
                yield True, f"{name}: unknown category {ref!r}"
            elif category.state != "meaning":
                yield (
                    False,
                    f"{name}: {ref!r} is a {category.state} category, not a meaning",
                )
    for value, n in _duplicates([term.text for term in terms]):
        yield True, f"term {value!r} is declared {n} times"
    by_key: dict[str, list[str]] = {}
    for term in terms:
        same = by_key.setdefault(lookup_key(term.text), [])
        if term.text not in same:
            same.append(term.text)
    for texts in by_key.values():
        if len(texts) > 1:
            yield True, f"the terms {texts} are the same term to the lookup"


# -- JSON ------------------------------------------------------------------------------------------------------------


def _fields(
    row: object,
    where: str,
    required: Mapping[str, type],
    optional: Sequence[str] = (),
) -> dict[str, Any]:
    """``row`` as a dict after checking it is an object with every ``required`` field of its type and no unknown key."""
    if not isinstance(row, dict):
        raise SeedError(f"{where} is not a JSON object")
    data = cast(dict[str, Any], row)
    unknown = sorted(set(data) - set(required) - set(optional))
    if unknown:
        raise SeedError(f"{where}: unknown fields {unknown}")
    for field, kind in required.items():
        if field not in data:
            raise SeedError(f"{where}: missing field {field!r}")
        if not isinstance(data[field], kind):
            raise SeedError(f"{where}: {field!r} is not a {kind.__name__}")
    return data


def _strings(value: object, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(
        isinstance(v, str) for v in cast(list[object], value)
    ):
        raise SeedError(f"{where} is not a list of strings")
    return tuple(cast(list[str], value))


def _optional_string(value: object, where: str) -> str | None:
    if value is not None and not isinstance(value, str):
        raise SeedError(f"{where} is not a string or null")
    return value


_CATEGORY_TEXT = ("id", "topic", "state", "label", "claim")
_SOURCE_TEXT = ("work", "passage", "quote", "quote_sha256")


def _source(row: object, where: str) -> Source:
    data = _fields(row, where, dict.fromkeys(_SOURCE_TEXT, str))
    return Source(**{field: data[field] for field in _SOURCE_TEXT})


def _category(row: object, where: str) -> Category:
    data = _fields(
        row,
        where,
        {**dict.fromkeys(_CATEGORY_TEXT, str), "sources": list},
        ("says", "under", "other_topic", "opposes", "opposition"),
    )
    opposition = data.get("opposition")
    if opposition is not None and opposition not in OPPOSITIONS:
        raise SeedError(
            f"{where}: opposition is not one of {list(OPPOSITIONS)} or null"
        )
    for field in ("under", "other_topic"):
        if not isinstance(data.get(field, ""), str):
            raise SeedError(f"{where}: {field!r} is not a str")
    sources = cast(list[object], data["sources"])
    return Category(
        **{field: data[field] for field in _CATEGORY_TEXT},
        sources=tuple(
            _source(source, f"{where}, source {n}")
            for n, source in enumerate(sources, start=1)
        ),
        says=_strings(data.get("says", []), f"{where}: says"),
        under=cast(str, data.get("under", "")),
        other_topic=cast(str, data.get("other_topic", "")),
        opposes=_strings(data.get("opposes", []), f"{where}: opposes"),
        opposition=cast(Literal["cited", "inferred"] | None, opposition),
    )


def _step(row: object, where: str) -> Step:
    data = _fields(row, where, {"tool": str, "args": dict}, ("category",))
    args = cast(dict[object, object], data["args"])
    if not all(isinstance(k, str) and isinstance(v, str) for k, v in args.items()):
        raise SeedError(f"{where}: args do not map names to strings")
    return Step(
        tool=data["tool"],
        args=cast(dict[str, str], dict(args)),
        category=_optional_string(data.get("category"), f"{where}: category"),
    )


def _form(row: object, where: str) -> Form:
    data = _fields(row, where, {"text": str, "steps": list}, ("answers",))
    steps = cast(list[object], data["steps"])
    return Form(
        text=data["text"],
        steps=tuple(
            _step(step, f"{where}, step {n}") for n, step in enumerate(steps, start=1)
        ),
        answers=_optional_string(data.get("answers"), f"{where}: answers"),
    )


def _term(row: object, where: str) -> Term:
    data = _fields(row, where, {"text": str, "topic": str, "categories": list})
    return Term(
        text=data["text"],
        topic=data["topic"],
        categories=_strings(data["categories"], f"{where}: categories"),
    )


def load_seed(path: Path) -> Seed:
    """The seed in the JSON file ``path``. ``SeedError`` for a file that cannot be read, malformed JSON, or a missing,
    mistyped or unknown field (fields with a default may be absent)."""
    try:
        raw: object = json.loads(path.read_text(encoding="utf-8"))
    except OSError as err:
        raise SeedError(f"cannot read the seed {path}: {err}") from err
    except (json.JSONDecodeError, UnicodeDecodeError) as err:
        raise SeedError(f"the seed {path} is not valid JSON: {err}") from err
    data = _fields(raw, "the seed", {"categories": list, "forms": list, "terms": list})
    return Seed(
        categories=tuple(
            _category(row, f"categories[{n}]")
            for n, row in enumerate(cast(list[object], data["categories"]))
        ),
        forms=tuple(
            _form(row, f"forms[{n}]")
            for n, row in enumerate(cast(list[object], data["forms"]))
        ),
        terms=tuple(
            _term(row, f"terms[{n}]")
            for n, row in enumerate(cast(list[object], data["terms"]))
        ),
    )


def _category_json(c: Category) -> dict[str, Any]:
    return {
        **{field: getattr(c, field) for field in _CATEGORY_TEXT},
        "sources": [
            {field: getattr(s, field) for field in _SOURCE_TEXT} for s in c.sources
        ],
        "says": list(c.says),
        "under": c.under,
        "other_topic": c.other_topic,
        "opposes": list(c.opposes),
        "opposition": c.opposition,
    }


def _form_json(form: Form) -> dict[str, Any]:
    return {
        "text": form.text,
        "steps": [
            {"tool": step.tool, "args": dict(step.args), "category": step.category}
            for step in form.steps
        ],
        "answers": form.answers,
    }


def dump_seed(seed: Seed, path: Path) -> None:
    """Write ``seed`` to ``path`` as canonical JSON: sorted keys, 2-space indent, UTF-8, a trailing newline."""
    data = {
        "categories": [_category_json(c) for c in seed.categories],
        "forms": [_form_json(form) for form in seed.forms],
        "terms": [
            {"text": t.text, "topic": t.topic, "categories": list(t.categories)}
            for t in seed.terms
        ],
    }
    text = json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    _ = path.write_text(text, encoding="utf-8")
