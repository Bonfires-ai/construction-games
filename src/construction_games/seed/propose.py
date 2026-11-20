"""The seed proposer: a model reads each chunk of each work and proposes categories, forms and terms; this module keeps
only what can be verified and reports everything it drops, with the reason. The model is not trusted: it proposes, and
this code checks.

**Superseded** (2026-11-19) by the synthesis: the demo's seed (``seed.model.SEED_FILE``) is converted from a set of
categories readers synthesised from whole works on the topic × state grid (``scripts/convert_seed.py``), with generic
capture forms that no work supplies. Chunk-by-chunk proposals gave forms specific to one article. This module is kept,
not deleted; nothing on the demo's path imports it. Its categories cite one work each (one ``Source``) and hang under
nothing, so the tree rule of ``Seed.problems`` refuses its reasons, objections, conditions, links and examples: the
tests that keep one are expected failures.

``propose_seed(works, proposer, engine)`` cuts each work's text into ``chunks`` (about 6,000 characters, on paragraph
breaks) and asks ``proposer.propose(work, chunk, topics)`` for each one's proposal (``PROPOSAL_SHAPE``). What it keeps:

* a category whose topic is asked for, whose state is known, whose label, claim, passage and quote are non-empty
  strings within their caps (``model.MAX_LABEL``, ``MAX_PASSAGE``, ``MAX_CLAIM``; ``texts.MAX_QUOTE``), whose
  quotation is in the whole work's text (``texts.verify_quote``) and substantial (``texts.quote_is_substantial``), and
  whose label, passage and claim, joined, hold no run of ``texts.COPY_RUN`` (12) or more consecutive words of the work
  (``texts.copies_text``). The quotation is where the work's words belong; a shorter run in another field passes this
  check, and what such runs add up to is bounded per chunk (``MAX_COVERED``, below). Its id is ``<work>.<topic>.<state>.<slug of label>``, with ``-2``, ``-3`` … only for the same id with
  another quotation; the same id with the same squashed quotation is the same category proposed again (the first kept,
  oppositions joined);
* the oppositions between kept categories of one chunk, marked ``inferred``, made symmetric (a key naming a dropped,
  unknown or ambiguous category is removed without a word);
* a form whose steps cite kept categories (or none), that has no problem on its own (``model.form_problems``, caps
  included) and is not one form to the kernel with a form already kept (``model.skeleton``), nor shares its text with a
  kept form of the other kind (main or answer);
* a term that is one word within ``model.MAX_TERM``, whose topic is asked for and whose keys name kept meaning
  categories; the same term again (``model.lookup_key``) adds its categories;
* with an engine, only the forms the kernel accepts (``build.build_grammar``).

Keys are local to a chunk's proposal. A chunk whose proposal is not of the shape, or whose proposer raises, is dropped
whole and the run goes on. Chunks are numbered from 1 within each work. The returned seed has no problem
(``Seed.problems``); anything else is a bug here and raises ``SeedError``.

What is dropped says why in one of the fixed sentences of ``REASONS``: none holds a key, a name, a value or any other
string a model or a work wrote, and the kernel's own words are not kept either. ``Dropped.what`` (a label, a form's text
or a term's text) is cut to ``MAX_WHAT`` characters. Nothing here logs a work's text, a quotation, a claim or a model's
reply.

Each work's text is cleaned (``clean_text``) of the characters a proposal may not hold before it is chunked, hashed for
the cache and sent, so a model that copies faithfully cannot be made to emit one: a control character becomes a space
(a form feed too), so no two words are glued, and a format character is deleted. Quotations are
still verified against the text as given (``squash`` reads a form feed as whitespace and drops format characters on
both sides; a quotation across a NUL, an ESC or another control character that is not whitespace does not verify and is
dropped: the safe direction). A proposal is first checked for its characters (``allowed_characters``:
every string encodes to UTF-8 and holds no control character but tab and line breaks, and no format character), then
for its shape; at most ``MAX_PER_CHUNK``
categories, forms and terms of one chunk are looked at, the rest dropped. A category is dropped when its label,
passage and claim, joined, hold ``texts.COPY_RUN`` (12) consecutive words of the work; a form when its text or a literal
argument holds ``FORM_COPY_RUN`` (8); a form has at most ``model.MAX_STEPS`` steps.

Before the first request, and before any cache file is read, the costly local checks are run once on a built-in sample
(``_preflight``: the skeleton of a form, which loads the parser, and the four checks of ``texts``); when any of them
raises, nothing is asked and no file is touched: ``SeedError``, ``CHECKS_CANNOT_RUN`` with the error's type only.

Every cap (label, passage, claim, quotation, form text, literal argument, term, steps, entries per chunk) is checked
before anything that normalises text, runs the parser, searches the work or touches the kernel. Each chunk is assembled
in its own ``try``: whatever raises while one chunk's entries are checked or kept takes that chunk back whole
(``UNPROCESSABLE``) and leaves every other chunk's entries as they were. When ``BREAKER_RUN`` (3) chunks in a row are
taken back this way, the fault is not in a proposal: the run stops with ``SeedError`` (``BREAKER``) and asks for nothing
more. A chunk that assembles starts the count again; a chunk dropped because its proposer failed or its proposal was
not acceptable data neither counts nor starts it again. After its entries have passed their own checks,
a chunk is weighed as a whole: when the words its kept entries put into the seed (labels, passages, claims, form texts,
literal arguments, terms) cover more than ``MAX_COVERED`` word positions of the work with runs of ``texts.COVER_RUN``
(5) shared words, the whole chunk is dropped (``CHUNK_COPIES``). The command line prints, per work, how many word
positions of it the kept seed covers outside quotations.

What this is and is not. These checks bound accidental or careless copying by a model that is trying to follow its
instructions: long runs, fragments spread over many entries, and copies disguised by format characters or by hyphenated
line breaks. They do not defend against a model deliberately encoding a text, for example with look-alike letters from
another script or by changing one word in every five, and they need not: the seed is read by a person before it is
committed.

The cache. With a ``cache_dir``, each chunk's proposal is kept as ``<work id>/<chunk>.json`` beside the model id that
made it, the sha256 of the chunk's text and the sha256 of the instructions it was asked with, once the chunk has been
assembled without an exception (a chunk whose entries were dropped by the ordinary checks is kept). A proposal that
could not be assembled is quarantined, never deleted: a fresh one is written, in the same format, as
``<work id>/<chunk>.unprocessable.json``, and one read from the cache is renamed to that (a name already taken is left
alone: ``<chunk>.unprocessable-2.json`` and so on; a file that cannot be renamed stays where it is). A quarantined file
is never read back, so a resume asks for that chunk again. A later run reads a proposal back instead of asking again
when all three match (anything else, a file that cannot be parsed for any reason included, is asked again and
replaced). A cache that cannot be written, for any reason, loses no proposal: the run goes on and logs
``CACHE_WARNING`` once.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import sys
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Protocol, cast

import httpx
from memory_kernel.runtime.engine import RuntimeEngine, RuntimeEngineError

from construction_games.interview.reader import ASKED_ABOUT, UNKNOWN_SLOT_KIND
from construction_games.interview.schema import (
    STATES,
    TOOL_STATE,
    TOPICS,
    load_catalogue,
)
from construction_games.seed.build import KERNEL_RAISED, build_grammar
from construction_games.seed.model import (
    MAX_CLAIM,
    MAX_FORM_TEXT,
    MAX_LABEL,
    MAX_LITERAL,
    MAX_PASSAGE,
    MAX_STEPS,
    MAX_TERM,
    Category,
    Form,
    Seed,
    Source,
    Step,
    Term,
    dump_seed,
    form_problems,
    lookup_key,
    quote_sha256,
    skeleton,
    step_slot,
    term_problems,
)
from construction_games.seed.texts import (
    CONTENT_LETTERS,
    MAX_QUOTE,
    MIN_CONTENT_WORDS,
    MIN_QUOTE_CHARS,
    MIN_QUOTE_WORDS,
    WORK_ID,
    SeedError,
    Work,
    copies_text,
    covered_words,
    load_bibliography,
    load_text,
    quote_is_substantial,
    squash,
    verify_quote,
)

log = logging.getLogger(__name__)

Kind = Literal["category", "form", "term", "chunk"]
#: the longest ``Dropped.what`` is, an ellipsis included
MAX_WHAT = 80

# -- the reasons an entry or a chunk is dropped: fixed sentences, none holding anything a model or a work wrote --------

# a chunk
PROPOSER_FAILED = "the proposer failed"
KEY_REFUSED = "the proposer failed: the key was refused (HTTP 401 or 403)"
PAYMENT_REQUIRED = "the proposer failed: payment is required (HTTP 402)"
MODEL_NOT_FOUND = "the proposer failed: the model was not found (HTTP 404)"
RATE_LIMITED = "the proposer failed: rate limited (HTTP 429)"
OTHER_HTTP_ERROR = "the proposer failed: another HTTP error"
NO_RESPONSE = "the proposer failed: no response (a timeout or a connection error)"
WRONG_SHAPE = "the proposal has the wrong shape"
NOT_JSON_DATA = "the proposal is not JSON data"
BAD_CHARACTERS = "the proposal holds characters that are not allowed"
RESPONSE_NOT_JSON = "the response is not JSON"
NO_MESSAGE = "the response has no message"
MODEL_REFUSED = "the model refused"
CUT_OFF = "the model's reply was cut off at its length limit"
NO_TEXT = "the model's reply has no text"
REPLY_NOT_JSON = "the model's reply is not valid JSON"
# a category
FIELD_MISSING = "a field is missing, empty or of the wrong type"
TOO_LONG = "a field is too long"
UNKNOWN_TOPIC = "unknown topic"
UNKNOWN_STATE = "unknown state"
KEY_TWICE = "its key is used by more than one category of the chunk"
NO_ID = "the label gives no id (it has no letter or digit)"
QUOTE_TOO_LONG = f"the quotation is longer than {MAX_QUOTE} characters"
NOT_FOUND = "the quotation is not found in the work"
NOT_SUBSTANTIAL = "the quotation is too short or cuts a word"
COPIES = "the label, claim or passage copies the work"
# a form
STEP_KEY = "a step cites a key that names no kept category"
NO_STEPS = "the form has no steps"
UNKNOWN_TOOL = "unknown tool"
ARGUMENTS = "the arguments do not match the tool's parameters"
SLOT = "a slot is unused or unknown"
STEP_STATE = "a step's category belongs to another state"
ANSWER_FORM = "the answer form is malformed"
FORM_PROBLEM = "the form has another problem"
SAME_FORM = "duplicates a kept form"
TOO_MANY_STEPS = f"the form has more than {MAX_STEPS} steps"
FORM_COPIES = "the form copies the work"
OTHER_KIND = "shares its text with a kept form of the other kind"
KERNEL_REFUSED = "the kernel refused the form"
KERNEL_ERROR = "the kernel raised an error on the form"
# a term
NOT_ONE_WORD = "the term is not one word"
TERM_KEY = "a term's key names no kept category"
TERM_EMPTY = "the term names no category"
NOT_A_MEANING = "a term's category is not a meaning"
OTHER_TOPIC = "the term is already kept under another topic"
TERM_PROBLEM = "the term has another problem"
# any entry
TOO_MANY = "too many entries in one chunk"
# a chunk, after its entries
UNPROCESSABLE = "the proposal could not be processed"
CHUNK_COPIES = "the proposal copies the work"

#: every reason a ``Dropped`` may give; ``Dropped.reason`` is always one of them
REASONS: tuple[str, ...] = (
    PROPOSER_FAILED,
    KEY_REFUSED,
    PAYMENT_REQUIRED,
    MODEL_NOT_FOUND,
    RATE_LIMITED,
    OTHER_HTTP_ERROR,
    NO_RESPONSE,
    WRONG_SHAPE,
    NOT_JSON_DATA,
    BAD_CHARACTERS,
    RESPONSE_NOT_JSON,
    NO_MESSAGE,
    MODEL_REFUSED,
    CUT_OFF,
    NO_TEXT,
    REPLY_NOT_JSON,
    FIELD_MISSING,
    TOO_LONG,
    UNKNOWN_TOPIC,
    UNKNOWN_STATE,
    KEY_TWICE,
    NO_ID,
    QUOTE_TOO_LONG,
    NOT_FOUND,
    NOT_SUBSTANTIAL,
    COPIES,
    STEP_KEY,
    NO_STEPS,
    UNKNOWN_TOOL,
    ARGUMENTS,
    SLOT,
    STEP_STATE,
    ANSWER_FORM,
    FORM_PROBLEM,
    SAME_FORM,
    TOO_MANY_STEPS,
    FORM_COPIES,
    OTHER_KIND,
    KERNEL_REFUSED,
    KERNEL_ERROR,
    NOT_ONE_WORD,
    TERM_KEY,
    TERM_EMPTY,
    NOT_A_MEANING,
    OTHER_TOPIC,
    TERM_PROBLEM,
    TOO_MANY,
    UNPROCESSABLE,
    CHUNK_COPIES,
)
#: the one warning a run may give (the command line prints it): a proposal received is never lost to the cache
CACHE_WARNING = "the proposal cache could not be written; the run goes on without it"
#: what the command line says, and why it writes no seed, when the kernel raised an error on every form it checked
ENGINE_FAILED = "the kernel raised an error on every form (its engine may have stopped), so no seed was written"
#: what the command line says, after writing the seed, when the kernel raised an error on some forms but not all
KERNEL_WARNING = "the kernel raised an error on some forms, which were dropped; the seed was written without them"
#: why a run asks for nothing (``SeedError``, followed by the error's type): a local check raised on the built-in sample
CHECKS_CANNOT_RUN = "the local checks cannot run"
#: this many chunks in a row that could not be assembled stop the run (``SeedError``, ``BREAKER``, which says the number)
BREAKER_RUN = 3
BREAKER = "three chunks in a row could not be processed; stopping"
#: the model id the cache records for a proposer that has none
UNNAMED_PROPOSER = "a proposer with no model id"


class Proposer(Protocol):
    """Reads one chunk of a work and proposes what it says, as ``PROPOSAL_SHAPE``. A proposer signals a proposal it
    cannot give by raising; a ``ProposalError`` whose message is one of ``REASONS`` is reported with that sentence, any
    other exception as ``PROPOSER_FAILED`` (or the fixed sentence of its HTTP failure). A proposer with a ``model``
    attribute (a string) has its proposals cached under that model id."""

    def propose(
        self, work: Work, chunk: str, topics: Sequence[str]
    ) -> Mapping[str, Any]: ...


class ProposalError(ValueError):
    """A proposal that cannot be used. Its message is one of ``REASONS``: it holds no text of the work or of a reply."""


@dataclass(frozen=True)
class Dropped:
    """An entry, or a whole chunk, that was not kept: the work's id, the chunk's number (from 1 within the work), the
    kind, what it was (a label, a form's text, a term's text, cut to ``MAX_WHAT`` characters; empty for a chunk) and
    why (one of ``REASONS``)."""

    work: str
    chunk: int
    kind: Kind
    what: str
    reason: str


# -- chunks ----------------------------------------------------------------------------------------------------------

#: a paragraph break: a line holding nothing but spaces, with the whitespace around it
_PARAGRAPH_BREAK = re.compile(r"\n[^\S\n]*\n\s*")
#: where an oversize paragraph is cut first: the whitespace after a sentence's final mark
_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+")


def _pieces(paragraph: str, size: int) -> list[tuple[str, str]]:
    """``paragraph`` as ``(separator, piece)`` pairs of at most ``size`` characters each: whole when it fits, else its
    sentences, a sentence too long for ``size`` its words, a word too long for it cut every ``size`` characters. The
    separator is what stood between a piece and the one before (a space, or nothing inside a cut word)."""
    if len(paragraph) <= size:
        return [("", paragraph)]
    out: list[tuple[str, str]] = []
    for sentence in _SENTENCE_END.split(paragraph):
        if len(sentence) <= size:
            out.append((" ", sentence))
            continue
        for word in sentence.split():
            out.extend(
                (" " if at == 0 else "", word[at : at + size])
                for at in range(0, len(word), size)
            )
    return out


def chunks(text: str, size: int = 6000) -> list[str]:
    """``text`` in pieces of at most ``size`` characters, cut on paragraph breaks (blank lines). Paragraphs are packed
    together while they fit, a paragraph that fits is never cut, and one longer than ``size`` is cut on sentence ends,
    then between words, then anywhere. Removing all whitespace from the joined chunks gives ``text`` without its
    whitespace; a chunk never starts or ends with whitespace, and blank text gives no chunk."""
    if size < 1:
        raise ValueError(f"a chunk size must be positive, got {size}")
    out: list[str] = []
    current = ""
    for paragraph in _PARAGRAPH_BREAK.split(text):
        for n, (separator, piece) in enumerate(_pieces(paragraph.strip(), size)):
            if not piece:
                continue
            joint = "\n\n" if n == 0 else separator
            if current and len(current) + len(joint) + len(piece) <= size:
                current += joint + piece
            else:
                if current:
                    out.append(current)
                current = piece
    if current:
        out.append(current)
    return out


# -- the proposal's shape --------------------------------------------------------------------------------------------

#: what a proposer returns for one chunk; ``key`` is local to the chunk, and ``opposes``, a step's ``category`` and a
#: term's ``categories`` name keys of the same proposal
PROPOSAL_SHAPE = """{"categories": [{"key": "c1", "topic": "<topic>", "state": "<state>", "label": "<a short name>",
                 "claim": "<what the work says, compressed>", "passage": "<chapter, page or section>",
                 "quote": "<copied character for character from the chunk>",
                 "opposes": ["c2"]}],
 "forms": [{"text": "{X} is a means, not an end",
            "steps": [{"tool": "hold", "args": {"about": "{X}", "text": "a means, not an end"}, "category": "c1"}],
            "answers": null}],
 "terms": [{"text": "stigmergy", "topic": "<topic>", "categories": ["c3"]}]}"""


def check_proposal(raw: object) -> dict[str, list[dict[str, Any]]]:
    """``raw`` as a proposal: an object whose ``categories``, ``forms`` and ``terms`` are lists of objects (other keys
    are ignored). ``ProposalError(WRONG_SHAPE)`` otherwise. The entries' fields are checked one entry at a time by
    ``propose_seed``."""
    if not isinstance(raw, dict):
        raise ProposalError(WRONG_SHAPE)
    data = cast(dict[str, object], raw)
    out: dict[str, list[dict[str, Any]]] = {}
    for name in ("categories", "forms", "terms"):
        value = data.get(name)
        if not isinstance(value, list) or not all(
            isinstance(entry, dict) for entry in cast(list[object], value)
        ):
            raise ProposalError(WRONG_SHAPE)
        out[name] = cast(list[dict[str, Any]], value)
    return out


@lru_cache(maxsize=1)
def _forbidden() -> dict[int, str | None]:
    """The characters a proposal may not hold and a chunk is cleaned of, defined once for both, as a ``str.translate``
    table: every control character but tab, line feed and carriage return (``Cc``) becomes a space, so that removing it
    never glues two words (a form feed too: ``pdftotext`` ends a page with a line feed and a form feed, and a page
    break is no paragraph break); every format character (``Cf``: soft
    hyphens, zero-width marks, bidirectional marks, the byte-order mark) and every surrogate (``Cs``, which no UTF-8
    can encode) is deleted, since it sits inside or between words. Built once."""
    table: dict[int, str | None] = {}
    for point in range(sys.maxunicode + 1):
        char = chr(point)
        kind = unicodedata.category(char)
        if kind == "Cc" and char not in "\t\n\r":
            table[point] = " "
        elif kind in ("Cf", "Cs"):
            table[point] = None
    return table


def clean_text(text: str) -> str:
    """``text`` without the characters a proposal may not hold (``_forbidden``): a control character becomes a
    space, a format character or a surrogate is deleted. It is what a work's text becomes before it is chunked,
    hashed for the cache and sent, so that a model copying faithfully cannot emit one. A quotation copied across a
    former form feed or a deleted format character still verifies against the work's text (``squash`` reads a form feed
    as whitespace and drops format characters); one across a former NUL, ESC or other control character that is not
    whitespace does not, and is dropped: the safe direction."""
    return text.translate(_forbidden())


def _allowed_string(value: str) -> bool:
    return value.translate(_forbidden()) == value


def allowed_characters(value: object) -> bool:
    """True when every string in ``value`` (keys and values, at any depth) encodes to UTF-8 and holds no control
    character but tab, line feed and carriage return, and no Unicode format character (category ``Cf``: zero-width
    marks, bidirectional controls, the byte-order mark): none of the characters ``clean_text`` removes."""
    if isinstance(value, str):
        return _allowed_string(value)
    if isinstance(value, dict):
        items = cast(dict[object, object], value).items()
        return all(allowed_characters(k) and allowed_characters(v) for k, v in items)
    if isinstance(value, list):
        return all(allowed_characters(item) for item in cast(list[object], value))
    return True


def _received(raw: object) -> dict[str, list[dict[str, Any]]]:
    """A proposal as first received: ``ProposalError(BAD_CHARACTERS)`` for a string it may not hold (before anything
    reads or writes it), then the shape (``check_proposal``)."""
    if not allowed_characters(raw):
        raise ProposalError(BAD_CHARACTERS)
    return check_proposal(raw)


# -- what is kept ----------------------------------------------------------------------------------------------------


def _slug(label: str) -> str:
    """``label`` as an id part: ASCII letters and digits, lowercased, every other run one hyphen, none at the ends."""
    ascii_only = unicodedata.normalize("NFKD", label).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_only.lower()).strip("-")


def _text(value: object) -> str | None:
    """``value`` stripped when it is a string with more than whitespace, else None."""
    if not isinstance(value, str):
        return None
    return value.strip() or None


def _keys(value: object) -> list[str] | None:
    """``value`` as a list of keys (None or absent is none), or None when it is not a list of strings."""
    if value is None:
        return []
    if not isinstance(value, list):
        return None
    items = cast(list[object], value)
    return (
        cast(list[str], items) if all(isinstance(item, str) for item in items) else None
    )


def _what(value: object) -> str:
    """``value`` as ``Dropped.what``: a string cut to ``MAX_WHAT`` characters with an ellipsis, anything else empty."""
    if not isinstance(value, str):
        return ""
    return value if len(value) <= MAX_WHAT else value[: MAX_WHAT - 1] + "…"


#: what each of ``model.form_problems``'s sentences means, read after the sentence's ``form '<text>'`` and matched at
#: its start (an answer form's own sentences, ``answer form '<text>' …``, are ``ANSWER_FORM``); a sentence of no known
#: kind is ``FORM_PROBLEM``. Only the fixed sentence is kept, never the problem's text.
_FORM_SENTENCES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"has no steps\Z"), NO_STEPS),
    (re.compile(r"has \d+ steps; a form has at most \d+\Z"), TOO_MANY_STEPS),
    (re.compile(r"is longer than \d+ characters\Z"), TOO_LONG),
    (re.compile(r"step \d+: a literal argument is longer than "), TOO_LONG),
    (re.compile(r"step \d+: unknown tool "), UNKNOWN_TOOL),
    (re.compile(r"step \d+: the args name "), ARGUMENTS),
    (re.compile(r"step \d+: unknown category "), STEP_KEY),
    (
        re.compile(r"step \d+: .* is an? \w+ category, but the tool ", re.DOTALL),
        STEP_STATE,
    ),
    (re.compile(r"step \d+: the args use the slot "), SLOT),
    (re.compile(r"step \d+: the args write a kind in the slot "), SLOT),
    (re.compile(r"no step uses the text's slot "), SLOT),
    (re.compile(re.escape(UNKNOWN_SLOT_KIND) + r"\Z"), SLOT),
)
#: the same for ``model.term_problems``, read after ``term '<text>'``
_TERM_SENTENCES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"is not one word\Z"), NOT_ONE_WORD),
    (re.compile(r"is longer than \d+ characters\Z"), TOO_LONG),
    (re.compile(r"unknown topic "), UNKNOWN_TOPIC),
    (re.compile(r"unknown category "), TERM_KEY),
    (re.compile(r".* is an? \w+ category, not a meaning\Z", re.DOTALL), NOT_A_MEANING),
)


def _reason_of(
    sentence: str,
    name: str,
    sentences: Sequence[tuple[re.Pattern[str], str]],
    other: str,
) -> str:
    """The fixed reason of a ``model`` problem ``sentence`` about the entry ``name`` (``form '<text>'``)."""
    if not sentence.startswith(name):
        return other
    rest = sentence[len(name) :].lstrip(",: ")
    return next((reason for pattern, reason in sentences if pattern.match(rest)), other)


def _form_reason(sentence: str, form: Form) -> str:
    if sentence.startswith(f"answer form {form.text!r}"):
        return ANSWER_FORM
    return _reason_of(sentence, f"form {form.text!r}", _FORM_SENTENCES, FORM_PROBLEM)


def _term_reason(sentence: str, term: Term) -> str:
    return _reason_of(sentence, f"term {term.text!r}", _TERM_SENTENCES, TERM_PROBLEM)


_CAPS = (("label", MAX_LABEL), ("passage", MAX_PASSAGE), ("claim", MAX_CLAIM))


def _over_a_cap(form: Form) -> str | None:
    """The fixed reason when ``form`` is over a cap (its text, its number of steps, a literal argument), checked before
    anything that normalises, parses or searches it; else None."""
    if len(form.text) > MAX_FORM_TEXT:
        return TOO_LONG
    if len(form.steps) > MAX_STEPS:
        return TOO_MANY_STEPS
    if any(
        len(value) > MAX_LITERAL and step_slot(value) is None
        for step in form.steps
        for value in step.args.values()
    ):
        return TOO_LONG
    return None


def _strings(form: Form) -> list[str]:
    """What of ``form`` enters the seed as words: its text and its literal arguments."""
    return [form.text] + [
        v for step in form.steps for v in step.args.values() if step_slot(v) is None
    ]


#: the most categories, forms and terms kept from one chunk, in the order proposed (the rest are ``TOO_MANY``)
MAX_PER_CHUNK = 12
#: a form whose text or literal argument holds this many consecutive words of the work copies it
FORM_COPY_RUN = 8
#: the most word positions of the work the entries kept from one chunk may cover with runs of ``texts.COVER_RUN``
#: shared words, outside quotations; above it, the whole chunk is ``CHUNK_COPIES``
MAX_COVERED = 60


class _Assembly:
    """What ``propose_seed`` has kept so far, across chunks, and what it dropped."""

    def __init__(self, texts: Mapping[str, str], topics: Sequence[str]) -> None:
        self.texts: Mapping[str, str] = texts
        self.topics: tuple[str, ...] = tuple(topics)
        self.categories: dict[str, Category] = {}
        # a kept category's id -> its squashed quotation, and the ids it opposes
        self.squashed: dict[str, str] = {}
        self.opposes: dict[str, set[str]] = {}
        self.forms: list[Form] = []
        # a kept form's text -> (work id, chunk); the skeletons and texts of the kept forms, by "is an answer form"
        self.origins: dict[str, tuple[str, int]] = {}
        self.skeletons: dict[bool, set[tuple[str, ...]]] = {True: set(), False: set()}
        self.texts_of: dict[bool, set[str]] = {True: set(), False: set()}
        # the kept terms by lookup key, and the works that proposed each
        self.terms: dict[str, Term] = {}
        self.term_works: dict[str, list[str]] = {}
        self.dropped: list[Dropped] = []
        # the words a chunk's newly kept entries put into the seed (its coverage budget is measured on them)
        self.chunk_strings: list[str] = []

    def drop(
        self, work: str, chunk: int, kind: Kind, what: object, reason: str
    ) -> None:
        if reason not in REASONS:
            raise AssertionError(
                "a dropped entry's reason is not one of REASONS (a bug)"
            )
        self.dropped.append(Dropped(work, chunk, kind, _what(what), reason))

    def add(
        self, work: Work, chunk: int, proposal: Mapping[str, list[dict[str, Any]]]
    ) -> str | None:
        """Keep what the chunk's proposal can keep: at most ``MAX_PER_CHUNK`` entries of each kind are looked at, in the
        order proposed, and the rest are dropped as ``TOO_MANY``. Then the entries kept from it are weighed together:
        when the words they put into the seed cover more than ``MAX_COVERED`` word positions of the work
        (``texts.covered_words``), ``CHUNK_COPIES`` is returned and the caller takes the whole chunk back
        (``restore``); else None."""
        self.chunk_strings = []
        keys = self._categories(work, chunk, proposal["categories"])
        self._forms(work, chunk, proposal["forms"][:MAX_PER_CHUNK], keys)
        self._too_many(work, chunk, "form", proposal["forms"], "text")
        self._terms(work, chunk, proposal["terms"][:MAX_PER_CHUNK], keys)
        self._too_many(work, chunk, "term", proposal["terms"], "text")
        if covered_words(self.texts[work.id], self.chunk_strings) > MAX_COVERED:
            return CHUNK_COPIES
        return None

    def snapshot(self) -> tuple[Any, ...]:
        """What ``restore`` brings back: everything kept and dropped so far (taken before each chunk)."""
        return (
            dict(self.categories),
            dict(self.squashed),
            {id: set(ids) for id, ids in self.opposes.items()},
            list(self.forms),
            dict(self.origins),
            {kind: set(found) for kind, found in self.skeletons.items()},
            {kind: set(found) for kind, found in self.texts_of.items()},
            dict(self.terms),
            {key: list(works) for key, works in self.term_works.items()},
            len(self.dropped),
        )

    def restore(self, state: tuple[Any, ...]) -> None:
        """Take back everything one chunk kept or dropped, to ``state`` (a ``snapshot``)."""
        (
            self.categories,
            self.squashed,
            self.opposes,
            self.forms,
            self.origins,
            self.skeletons,
            self.texts_of,
            self.terms,
            self.term_works,
            dropped,
        ) = state
        del self.dropped[dropped:]

    def _too_many(
        self, work: Work, chunk: int, kind: Kind, rows: list[dict[str, Any]], name: str
    ) -> None:
        for row in rows[MAX_PER_CHUNK:]:
            self.drop(work.id, chunk, kind, row.get(name), TOO_MANY)

    # -- categories ---------------------------------------------------------------------------------------------------

    def _categories(
        self, work: Work, chunk: int, rows: list[dict[str, Any]]
    ) -> dict[str, str]:
        """Keep each verifiable category of the chunk; the chunk's keys mapped to the kept ids."""
        counts = Counter(
            row.get("key") for row in rows if isinstance(row.get("key"), str)
        )
        keys: dict[str, str] = {}
        opposed: list[tuple[str, list[str]]] = []
        for row in rows[:MAX_PER_CHUNK]:
            reason = self._category_problem(work, row, counts)
            if reason is not None:
                self.drop(work.id, chunk, "category", row.get("label"), reason)
                continue
            kept = self._keep(work, row)
            keys[cast(str, row["key"])] = kept
            opposed.append((kept, _keys(row.get("opposes")) or []))
        for kept, named in opposed:
            for key in named:
                other = keys.get(key)
                if other is not None and other != kept:
                    self.opposes.setdefault(kept, set()).add(other)
                    self.opposes.setdefault(other, set()).add(kept)
        self._too_many(work, chunk, "category", rows, "label")
        return keys

    def _category_problem(
        self, work: Work, row: Mapping[str, Any], counts: Counter[Any]
    ) -> str | None:
        if (
            any(
                _text(row.get(name)) is None
                for name in (
                    "key",
                    "topic",
                    "state",
                    "label",
                    "claim",
                    "passage",
                    "quote",
                )
            )
            or _keys(row.get("opposes")) is None
        ):
            return FIELD_MISSING
        if any(len(cast(str, row[name])) > cap for name, cap in _CAPS):
            return TOO_LONG
        if len(cast(str, row["quote"])) > MAX_QUOTE:
            return QUOTE_TOO_LONG
        topic, state, quote = (
            row.get("topic"),
            row.get("state"),
            cast(str, row["quote"]),
        )
        text = self.texts[work.id]
        if topic not in self.topics:
            return UNKNOWN_TOPIC
        if state not in STATES:
            return UNKNOWN_STATE
        if counts[row["key"]] > 1:
            return KEY_TWICE
        if not _slug(cast(str, row["label"])):
            return NO_ID
        if not verify_quote(text, quote):
            return NOT_FOUND
        if not quote_is_substantial(text, quote):
            return NOT_SUBSTANTIAL
        # the three joined, so that a copy split across them is found too
        if copies_text(text, " ".join(cast(str, row[name]) for name, _ in _CAPS)):
            return COPIES
        return None

    def _keep(self, work: Work, row: Mapping[str, Any]) -> str:
        """The id of the category ``row`` proposes: an earlier one's when it has its id and squashed quotation (the
        first kept stays), else a new one with the first free id of ``base``, ``base-2``, ``base-3`` …"""
        topic, state, label, quote = (
            cast(str, row[name]) for name in ("topic", "state", "label", "quote")
        )
        base = f"{work.id}.{topic}.{state}.{_slug(label)}"
        squashed = squash(quote)
        candidate, n = base, 1
        while candidate in self.categories:
            if self.squashed[candidate] == squashed:
                return candidate
            n += 1
            candidate = f"{base}-{n}"
        self.categories[candidate] = Category(
            id=candidate,
            topic=topic,
            state=state,
            label=label.strip(),
            claim=cast(str, row["claim"]).strip(),
            sources=(
                Source(
                    work=work.id,
                    passage=cast(str, row["passage"]).strip(),
                    quote=quote,
                    quote_sha256=quote_sha256(quote),
                ),
            ),
        )
        self.squashed[candidate] = squashed
        self.chunk_strings.extend(
            (
                label.strip(),
                cast(str, row["passage"]).strip(),
                cast(str, row["claim"]).strip(),
            )
        )
        return candidate

    # -- forms and terms ----------------------------------------------------------------------------------------------

    def _forms(
        self,
        work: Work,
        chunk: int,
        rows: list[dict[str, Any]],
        keys: Mapping[str, str],
    ) -> None:
        for row in rows:
            built = self._form(row, keys)
            if not isinstance(built, str):
                built = self._form_problem(work, built) or built
            if isinstance(built, str):
                self.drop(work.id, chunk, "form", row.get("text"), built)
                continue
            answer = built.answers is not None
            self.chunk_strings.extend(_strings(built))
            self.forms.append(built)
            self.origins[built.text] = (work.id, chunk)
            self.skeletons[answer].add(skeleton(built.text))
            self.texts_of[answer].add(built.text)

    @staticmethod
    def _form(row: Mapping[str, Any], keys: Mapping[str, str]) -> Form | str:
        """The form ``row`` proposes, its steps' keys resolved to kept ids, or the reason it cannot be read."""
        text, raw_steps, answers = (
            _text(row.get("text")),
            row.get("steps"),
            row.get("answers"),
        )
        if (
            text is None
            or not isinstance(raw_steps, list)
            or not all(isinstance(s, dict) for s in cast(list[object], raw_steps))
            or (answers is not None and not isinstance(answers, str))
        ):
            return FIELD_MISSING
        steps: list[Step] = []
        for raw in cast(list[dict[str, Any]], raw_steps):
            tool, args, key = raw.get("tool"), raw.get("args"), raw.get("category")
            if (
                not isinstance(tool, str)
                or not isinstance(args, dict)
                or not all(
                    isinstance(v, str) for v in cast(dict[str, object], args).values()
                )
                or (key is not None and not isinstance(key, str))
            ):
                return FIELD_MISSING
            ref = keys.get(key) if key is not None else None
            if key is not None and ref is None:
                return STEP_KEY
            steps.append(Step(tool, dict(cast(dict[str, str], args)), ref))
        return Form(text, tuple(steps), answers)

    def _form_problem(self, work: Work, form: Form) -> str | None:
        """Why ``form`` cannot be kept: a problem of its own (``model.form_problems``, the first one's fixed reason),
        its text or a literal argument copies ``FORM_COPY_RUN`` words of the work, the kernel would take it for a kept
        form of its kind, or a kept form of the other kind has its text. The caps come first: a form over one never
        reaches ``form_problems`` (and its ``skeleton``) or ``copies_text``."""
        cap = _over_a_cap(form)
        if cap is not None:
            return cap
        problems = form_problems(form, self.categories)
        if problems:
            return _form_reason(problems[0], form)
        text = self.texts[work.id]
        literals = [
            v for step in form.steps for v in step.args.values() if step_slot(v) is None
        ]
        if any(
            copies_text(text, words, FORM_COPY_RUN) for words in (form.text, *literals)
        ):
            return FORM_COPIES
        answer = form.answers is not None
        if skeleton(form.text) in self.skeletons[answer]:
            return SAME_FORM
        if form.text in self.texts_of[not answer]:
            return OTHER_KIND
        return None

    def _terms(
        self,
        work: Work,
        chunk: int,
        rows: list[dict[str, Any]],
        keys: Mapping[str, str],
    ) -> None:
        for row in rows:
            built = self._term(row, keys)
            if isinstance(built, str):
                self.drop(work.id, chunk, "term", row.get("text"), built)
                continue
            key = lookup_key(built.text)
            kept = self.terms.get(key)
            if kept is not None and kept.topic != built.topic:
                self.drop(work.id, chunk, "term", built.text, OTHER_TOPIC)
                continue
            if kept is None:
                self.terms[key] = built
                self.chunk_strings.append(built.text)
            else:
                added = tuple(
                    ref for ref in built.categories if ref not in kept.categories
                )
                self.terms[key] = replace(kept, categories=kept.categories + added)
            works = self.term_works.setdefault(key, [])
            if work.id not in works:
                works.append(work.id)

    def _term(self, row: Mapping[str, Any], keys: Mapping[str, str]) -> Term | str:
        """The term ``row`` proposes, its keys resolved to kept ids, or the reason it cannot be kept."""
        text, topic, named = (
            _text(row.get("text")),
            row.get("topic"),
            _keys(row.get("categories")),
        )
        if (
            text is None
            or named is None
            or not isinstance(topic, str)
            or not topic.strip()
        ):
            return FIELD_MISSING
        if len(text) > MAX_TERM:
            return TOO_LONG
        if topic not in self.topics:
            return UNKNOWN_TOPIC
        refs: list[str] = []
        for key in named:
            ref = keys.get(key)
            if ref is None:
                return TERM_KEY
            if ref not in refs:
                refs.append(ref)
        if not refs:
            return TERM_EMPTY
        term = Term(text, topic, tuple(refs))
        problems = term_problems(term, self.categories)
        return _term_reason(problems[0], term) if problems else term

    # -- the kernel and the seed --------------------------------------------------------------------------------------

    def kernel_check(self, engine: RuntimeEngine) -> None:
        """Build the seed kept so far on ``engine`` and drop each form the kernel refuses (``KERNEL_REFUSED``) or raised
        an error on (``KERNEL_ERROR``); the kernel's own words are not kept."""
        refused = dict(build_grammar(self.seed(), engine).refused)
        kept: list[Form] = []
        for form in self.forms:
            said = refused.get(form.text)
            if said is None:
                kept.append(form)
                continue
            work, chunk = self.origins.pop(form.text)
            reason = KERNEL_ERROR if said.startswith(KERNEL_RAISED) else KERNEL_REFUSED
            self.drop(work, chunk, "form", form.text, reason)
        self.forms = kept

    def seed(self) -> Seed:
        categories = tuple(
            replace(
                category,
                opposes=tuple(sorted(self.opposes.get(id, ()))),
                opposition="inferred" if self.opposes.get(id) else None,
            )
            for id, category in self.categories.items()
        )
        return Seed(categories, tuple(self.forms), tuple(self.terms.values()))

    def kept_per_work(self) -> dict[str, Counter[str]]:
        """Per work id, how many categories, forms and terms were kept from it (a term merged from several works
        counts for each), and under ``covered`` how many word positions of the work those entries' words cover outside
        quotations (``texts.covered_words``)."""
        kept: dict[str, Counter[str]] = {}
        words: dict[str, list[str]] = {}
        for category in self.categories.values():
            # a proposed category cites the one work it was read from
            [source] = category.sources
            kept.setdefault(source.work, Counter())["category"] += 1
            words.setdefault(source.work, []).extend(
                (category.label, source.passage, category.claim)
            )
        for form in self.forms:
            work = self.origins[form.text][0]
            kept.setdefault(work, Counter())["form"] += 1
            words.setdefault(work, []).extend(_strings(form))
        for key, works in self.term_works.items():
            for work in works:
                kept.setdefault(work, Counter())["term"] += 1
                words.setdefault(work, []).append(self.terms[key].text)
        for work, counts in kept.items():
            counts["covered"] = covered_words(self.texts[work], words.get(work, []))
        return kept


# -- the run ---------------------------------------------------------------------------------------------------------


def _requests(
    works: Sequence[Work], text_of: Callable[[Work], str], limit: int | None
) -> Iterator[tuple[Work, int, str]]:
    """Each chunk a run asks about, as ``(work, chunk number from 1, chunk)``, in order, at most ``limit`` in all; a
    work's text is read (``text_of``) only when a chunk of it may still be asked about. The run and the dry run both
    walk this, so they cannot count differently."""
    left = limit
    for work in works:
        if left is not None and left <= 0:
            return
        for number, chunk in enumerate(chunks(text_of(work)), start=1):
            if left is not None:
                if left <= 0:
                    return
                left -= 1
            yield work, number, chunk


def _model_id(proposer: object) -> str:
    """What the cache records as the maker of a proposer's proposals: its ``model`` when that is a string."""
    model = getattr(proposer, "model", None)
    return model if isinstance(model, str) and model else UNNAMED_PROPOSER


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _write(path: Path, text: str) -> None:
    """Write ``text`` to ``path`` whole or not at all (a temporary file renamed into place)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".partial")
    _ = partial.write_text(text, encoding="utf-8")
    os.replace(partial, path)


@dataclass
class _Cache:
    """The proposals kept under ``directory``, each beside the model id that made it, its chunk's sha256 and the
    sha256 of the instructions it was asked with."""

    directory: Path
    model: str
    instructions_sha256: str
    failed: bool = field(default=False)

    def _path(self, work: Work, number: int) -> Path:
        return self.directory / work.id / f"{number}.json"

    def _quarantine_path(self, work: Work, number: int) -> Path:
        """The first free quarantine name for this chunk: ``<number>.unprocessable.json``, then
        ``<number>.unprocessable-2.json`` and so on, so that a proposal quarantined earlier is never written over."""
        folder = self.directory / work.id
        path, n = folder / f"{number}.unprocessable.json", 1
        while path.exists():
            n += 1
            path = folder / f"{number}.unprocessable-{n}.json"
        return path

    def _entry(self, chunk: str, proposal: Mapping[str, Any]) -> str:
        """A file's content: ``proposal`` beside what made it."""
        entry = {
            "model": self.model,
            "chunk_sha256": _sha256(chunk),
            "instructions_sha256": self.instructions_sha256,
            "proposal": proposal,
        }
        return json.dumps(entry, ensure_ascii=False)

    def _warn(self) -> None:
        if not self.failed:
            log.warning(CACHE_WARNING)
        self.failed = True

    def read(
        self, work: Work, number: int, chunk: str
    ) -> dict[str, list[dict[str, Any]]] | None:
        """The proposal kept for this chunk by this model with these instructions, or None (absent, another model,
        chunk or instructions, characters not allowed, not of the shape, or a file that cannot be read or parsed for
        any reason, one nested too deeply included). Only ``<number>.json`` is read: never a quarantined file."""
        try:
            data: object = json.loads(
                self._path(work, number).read_text(encoding="utf-8")
            )
            if not isinstance(data, dict):
                return None
            entry = cast(dict[str, object], data)
            if (
                entry.get("model") != self.model
                or entry.get("chunk_sha256") != _sha256(chunk)
                or entry.get("instructions_sha256") != self.instructions_sha256
            ):
                return None
            return _received(entry.get("proposal"))
        except (
            Exception
        ):  # whatever a file on disk holds, it is a miss and never a failed run
            return None

    def write(
        self, work: Work, number: int, chunk: str, proposal: Mapping[str, Any]
    ) -> None:
        """Keep ``proposal``; on any failure, log ``CACHE_WARNING`` once and go on (the proposal is not lost)."""
        try:
            _write(self._path(work, number), self._entry(chunk, proposal))
        except Exception:  # a cache is a convenience: no failure of it may stop a run
            self._warn()

    def quarantine(
        self,
        work: Work,
        number: int,
        chunk: str,
        proposal: Mapping[str, Any],
        fresh: bool,
    ) -> None:
        """Set aside a proposal that could not be assembled, under a name ``read`` never opens: a ``fresh`` one is
        written there (the format of a cache file), one that was read from the cache is renamed. Nothing is deleted:
        on any failure the cached file stays where it is, and ``CACHE_WARNING`` is logged once."""
        try:
            target = self._quarantine_path(work, number)
            if fresh:
                _write(target, self._entry(chunk, proposal))
            else:
                os.replace(self._path(work, number), target)
        except Exception:  # as for a write: no failure of the cache may stop a run
            self._warn()


def _failure(exc: Exception) -> str:
    """The fixed reason for what a proposer raised: a ``ProposalError`` its sentence when that is one of ``REASONS``,
    an HTTP error by its status, a timeout or a lost connection as no response, anything else ``PROPOSER_FAILED``.
    Never its message, which may hold the chunk's text."""
    if isinstance(exc, ProposalError):
        said = str(exc)
        return said if said in REASONS else PROPOSER_FAILED
    if isinstance(exc, httpx.HTTPStatusError):
        return {
            401: KEY_REFUSED,
            402: PAYMENT_REQUIRED,
            403: KEY_REFUSED,
            404: MODEL_NOT_FOUND,
            429: RATE_LIMITED,
        }.get(exc.response.status_code, OTHER_HTTP_ERROR)
    if isinstance(exc, httpx.TransportError):
        return NO_RESPONSE
    return PROPOSER_FAILED


def _ask(
    proposer: Proposer, work: Work, chunk: str, topics: Sequence[str]
) -> dict[str, list[dict[str, Any]]]:
    """``proposer``'s proposal for ``chunk`` as plain JSON values of the shape; ``ProposalError`` when it is not JSON
    data, holds characters that are not allowed or is not of the shape, and what the proposer raises is raised."""
    answer: object = proposer.propose(work, chunk, topics)
    try:
        dumped = json.dumps(answer, ensure_ascii=False)
    except (TypeError, ValueError):
        raise ProposalError(NOT_JSON_DATA) from None
    return _received(json.loads(dumped))


def _problem_kind(sentence: str) -> str:
    """What a ``Seed.problems`` sentence is about (category, form, term), without anything it quotes."""
    if sentence.startswith("category"):
        return "category"
    if sentence.startswith(("form", "answer form", "the forms", "a main form")):
        return "form"
    if sentence.startswith(("term", "the terms")):
        return "term"
    return "other"


#: what the preflight runs the local checks on: an invented sentence, a quotation of it and a form
_SAMPLE_TEXT = (
    "The gardeners count every basket twice before the market opens in the morning."
)
_SAMPLE_QUOTE = "count every basket twice before the market"
_SAMPLE_FORM = "{X} counts every basket"


def _preflight() -> None:
    """Run the costly local checks once on the built-in sample: the skeleton of a form (which loads the parser), and
    ``verify_quote``, ``quote_is_substantial``, ``copies_text`` and ``covered_words``. ``SeedError`` when any of them
    raises, with ``CHECKS_CANNOT_RUN`` and the error's type, never its message: a fault of the environment (a parser
    that cannot load) would otherwise fail every chunk after it was paid for."""
    try:
        _ = skeleton(_SAMPLE_FORM)
        _ = verify_quote(_SAMPLE_TEXT, _SAMPLE_QUOTE)
        _ = quote_is_substantial(_SAMPLE_TEXT, _SAMPLE_QUOTE)
        _ = copies_text(_SAMPLE_TEXT, _SAMPLE_QUOTE)
        _ = covered_words(_SAMPLE_TEXT, [_SAMPLE_QUOTE])
    except Exception as exc:
        raise SeedError(f"{CHECKS_CANNOT_RUN}: {type(exc).__name__}") from None


def _propose(
    works: Sequence[Work],
    proposer: Proposer,
    engine: RuntimeEngine | None,
    texts: Mapping[str, str] | None = None,
    topics: Sequence[str] = TOPICS,
    limit_chunks: int | None = None,
    cache_dir: Path | None = None,
) -> tuple[Seed, list[Dropped], dict[str, Counter[str]]]:
    """``propose_seed``, and per work how many categories, forms and terms were kept (for the command line)."""
    unknown = [topic for topic in topics if topic not in TOPICS]
    if unknown:
        raise SeedError(f"unknown topics {unknown}: the topics are {list(TOPICS)}")
    bad = [w.id for w in works if not WORK_ID.fullmatch(w.id)]
    if bad:
        raise SeedError(
            f"work ids must be lowercase letters, digits and hyphens: {bad}"
        )
    twice = sorted(id for id, n in Counter(w.id for w in works).items() if n > 1)
    if twice:
        raise SeedError(f"works listed more than once: {twice}")
    if texts is not None:
        missing = [w.id for w in works if w.id not in texts]
        if missing:
            raise SeedError(f"no text is given for the works {missing}")
    if limit_chunks is not None and limit_chunks < 0:
        raise ValueError(f"limit_chunks must not be negative, got {limit_chunks}")
    _preflight()  # before any request and before any cache file is read
    read: dict[str, str] = {}

    def text_of(work: Work) -> str:
        # quotations are verified against the work's text as given; what is chunked and sent is cleaned
        read[work.id] = texts[work.id] if texts is not None else load_text(work)
        return clean_text(read[work.id])

    assembly = _Assembly(read, topics)
    cache = (
        _Cache(cache_dir, _model_id(proposer), _sha256(instructions(topics)))
        if cache_dir is not None
        else None
    )
    in_a_row = 0  # the chunks just before this one that could not be assembled
    for work, number, chunk in _requests(works, text_of, limit_chunks):
        proposal = cache.read(work, number, chunk) if cache is not None else None
        fresh = proposal is None
        if proposal is None:
            try:
                proposal = _ask(proposer, work, chunk, topics)
            # the proposer is not trusted: nothing it raises stops the run
            except Exception as exc:
                assembly.drop(work.id, number, "chunk", "", _failure(exc))
                continue
        state = assembly.snapshot()
        try:
            reason = assembly.add(work, number, proposal)
        # nothing in one chunk's proposal may stop the run or touch another chunk's entries; a proposal that cannot be
        # assembled is quarantined (never deleted, never read back), so a resume asks for it again
        except Exception:
            assembly.restore(state)
            assembly.drop(work.id, number, "chunk", "", UNPROCESSABLE)
            if cache is not None:
                cache.quarantine(work, number, chunk, proposal, fresh)
            in_a_row += 1
            if in_a_row >= BREAKER_RUN:
                # the same failure chunk after chunk is a fault here, not in the proposals: ask for nothing more
                raise SeedError(BREAKER) from None
            continue
        in_a_row = 0
        if reason is not None:
            assembly.restore(state)
            assembly.drop(work.id, number, "chunk", "", reason)
        if fresh and cache is not None:
            cache.write(work, number, chunk, proposal)
    if engine is not None:
        assembly.kernel_check(engine)
    seed = assembly.seed()
    problems = seed.problems(read)
    if problems:
        kinds = sorted(set(map(_problem_kind, problems)))
        raise SeedError(
            f"propose_seed built a seed with {len(problems)} problem(s) of these kinds: {', '.join(kinds)} (a bug)"
        )
    return seed, assembly.dropped, assembly.kept_per_work()


def propose_seed(
    works: Sequence[Work],
    proposer: Proposer,
    engine: RuntimeEngine | None,
    texts: Mapping[str, str] | None = None,
    topics: Sequence[str] = TOPICS,
    limit_chunks: int | None = None,
    cache_dir: Path | None = None,
) -> tuple[Seed, list[Dropped]]:
    """The seed ``proposer`` proposes from ``works`` (see the module docstring), and what was dropped, in the order
    met. ``texts`` maps a work's id to its text (when None, ``load_text`` reads each work); at most ``limit_chunks``
    chunks in all are read. ``SeedError`` for a topic outside ``TOPICS``, a work id that is not lowercase letters,
    digits and hyphens, a work listed twice or a work with no text, before any chunk is read; when the local checks
    cannot run on a built-in sample (``CHECKS_CANNOT_RUN``), before any request and before any cache file is read; and
    when ``BREAKER_RUN`` chunks in a row could not be assembled (``BREAKER``), with no further request."""
    seed, dropped, _ = _propose(
        works, proposer, engine, texts, topics, limit_chunks, cache_dir
    )
    return seed, dropped


# -- the model proposer ----------------------------------------------------------------------------------------------

#: the chat-completions path under the client's base URL
COMPLETIONS = "/chat/completions"
#: what each state holds, for a model reading a work
STATE_NOTES: dict[str, str] = {
    "meaning": "what a term, or the topic, means in the work",
    "position": "a view the work holds on the topic",
    "reason": "why the work holds a position",
    "objection": "what the work raises against a position, its own or another's",
    "example": "a concrete example the work gives for a reason",
    "condition": "when a position holds, or does not, according to the work",
    "link": "how the work connects a position on the topic to another topic",
}
_FENCE = re.compile(r"\A```[A-Za-z]*\s*\n(.*)\n\s*```\Z", re.DOTALL)


def instructions(topics: Sequence[str]) -> str:
    """The system message of a request: the topics, the states, the tools, the shape, and the rules of what may be
    proposed."""
    states = "\n".join(f"- {state}: {STATE_NOTES[state]}" for state in STATES)
    tools = "\n".join(
        f"- {tool.name}({', '.join(tool.args)}): fills {TOOL_STATE[tool.name]}"
        for tool in load_catalogue().tools
    )
    return f"""You read one chunk of a published work and propose what it says, for a grammar an interviewer uses.

Topics (use only these): {", ".join(topics)}.

States (what a category holds):
{states}

Tools (a form's steps call them; each step names every parameter of its tool):
{tools}

Reply with JSON only, no prose, in this shape:
{PROPOSAL_SHAPE}

Rules:
- A category is one thing the work says on a topic, in one state. Its quote must be copied character for character
  from the chunk, at most {MAX_QUOTE} characters, from within one paragraph, at least {MIN_QUOTE_CHARS} characters and
  at least {MIN_QUOTE_WORDS} whole words, {MIN_CONTENT_WORDS} of them of {CONTENT_LETTERS} letters or more (never part
  of a word).
  Its key is yours (c1, c2, ...); opposes names the keys of categories in this reply that it stands against.
- The quote is the only place the work's words may appear: write the label (at most {MAX_LABEL} characters), the
  passage (at most {MAX_PASSAGE} characters) and the claim (at most {MAX_CLAIM} characters) in your own words.
- A form's text is a short whole-sentence pattern a person might actually say, with its slots in braces ({{X}}, {{Y}}).
  Each step's args give each parameter of its tool: a slot of the text ("{{X}}") or literal words. Every slot of the
  text is used by a step. A form that gives a reason ends in its reason slot ("{{X}} is too slow because {{Y}}"). A
  step's category is the key of a category of the state its tool fills, or null. answers is null, or, for a short
  reply to a question about one state ("because {{Y}}"), that state, with one step whose about is "{ASKED_ABOUT}" and
  whose text is the form's one slot. A form has at most {MAX_STEPS} steps; its text is at most {MAX_FORM_TEXT} characters,
  a literal argument at most {MAX_LITERAL}, and neither repeats a run of the work's words.
- A term is one word or one hyphenated word the work defines, at most {MAX_TERM} characters; its categories are keys
  of meaning categories.
- Propose at most {MAX_PER_CHUNK} categories, {MAX_PER_CHUNK} forms and {MAX_PER_CHUNK} terms; use no control
  or invisible formatting characters.
- Leave out anything you are unsure of. An empty list is a good answer."""


def request_messages(
    work: Work, chunk: str, topics: Sequence[str]
) -> list[dict[str, str]]:
    """The messages of the one request ``ModelProposer`` sends for ``chunk``: the instructions, then the chunk with the
    work's title. The dry run counts these."""
    return [
        {"role": "system", "content": instructions(topics)},
        {"role": "user", "content": f"The work: {work.title}\n\nThe chunk:\n\n{chunk}"},
    ]


def _content(data: object) -> str:
    """The text of the first choice's message of a chat-completions response; ``ProposalError`` when there is none,
    the model refused, or its reply was cut off."""
    top = cast(dict[str, object], data) if isinstance(data, dict) else {}
    choices = top.get("choices")
    first = (
        cast(list[object], choices)[0]
        if isinstance(choices, list) and choices
        else None
    )
    choice = cast(dict[str, object], first) if isinstance(first, dict) else None
    message = choice.get("message") if choice is not None else None
    if choice is None or not isinstance(message, dict):
        raise ProposalError(NO_MESSAGE)
    body = cast(dict[str, object], message)
    if choice.get("finish_reason") == "content_filter" or body.get("refusal"):
        raise ProposalError(MODEL_REFUSED)
    if choice.get("finish_reason") == "length":
        raise ProposalError(CUT_OFF)
    content = body.get("content")
    if not isinstance(content, str) or not content.strip():
        raise ProposalError(NO_TEXT)
    return content


class ModelProposer:
    """A ``Proposer`` that asks ``model`` through the OpenRouter chat-completions API on ``client``: one request per
    chunk (``request_messages``), no retry. The caller builds the client with the base URL and the bearer key; this
    class never reads the key and logs nothing. A reply that is not JSON of ``PROPOSAL_SHAPE`` raises ``ProposalError``
    (a ``ValueError``) whose message is one of ``REASONS``; an HTTP error or a timeout raises httpx's error. ``model``
    is the model id, which the cache records."""

    def __init__(self, model: str, client: httpx.Client) -> None:
        self._model: str = model
        self._client: httpx.Client = client

    @property
    def model(self) -> str:
        return self._model

    def propose(
        self, work: Work, chunk: str, topics: Sequence[str]
    ) -> Mapping[str, Any]:
        body = {
            "model": self._model,
            "temperature": 0,
            "messages": request_messages(work, chunk, topics),
        }
        response = self._client.post(COMPLETIONS, json=body)
        _ = response.raise_for_status()
        try:
            data: object = response.json()
        except ValueError:
            raise ProposalError(RESPONSE_NOT_JSON) from None
        content = _content(data).strip()
        fenced = _FENCE.match(content)
        try:
            raw: object = json.loads(fenced.group(1) if fenced else content)
        except ValueError:
            raise ProposalError(REPLY_NOT_JSON) from None
        return _received(raw)


# -- the command line ------------------------------------------------------------------------------------------------

PORT = 9771
REPO_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = REPO_ROOT / ".tools" / "mk-data"
#: where the command line keeps each chunk's proposal (git-ignored); the engine's log goes under it too
CACHE_DIR = REPO_ROOT / "data" / "seed-proposals"
OPENROUTER_URL = "https://openrouter.ai/api/v1"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m construction_games.seed.propose",
        description="Propose the seed from the bibliography's works with a model, keeping only what can be verified.",
    )
    _ = parser.add_argument(
        "--out", required=True, type=Path, help="where to write the seed JSON"
    )
    _ = parser.add_argument(
        "--model",
        help="an OpenRouter model id (needs OPENROUTER_API_KEY); with --dry-run, what the cache is matched against",
    )
    _ = parser.add_argument(
        "--works", help="the ids of the works to read, comma-separated (default: all)"
    )
    _ = parser.add_argument(
        "--limit-chunks", type=int, help="read at most this many chunks in all"
    )
    _ = parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print what would be sent, and send nothing",
    )
    return parser


def _selected(works: Sequence[Work], asked: str | None) -> list[Work]:
    """The works ``asked`` names (comma-separated ids, in that order), or all of them; ``SeedError`` for an unknown id."""
    if asked is None:
        return list(works)
    by_id = {work.id: work for work in works}
    ids = [id.strip() for id in asked.split(",") if id.strip()]
    unknown = [id for id in ids if id not in by_id]
    if unknown:
        raise SeedError(f"unknown works {unknown}: the bibliography has {list(by_id)}")
    return [by_id[id] for id in ids]


def _counted(name: str, requests: int, text: int, rest: int) -> str:
    return (
        f"{name}: {requests} chunks to send, {text} characters of text and {rest} of instructions, "
        + f"{text + rest} in all"
    )


def _dry_run(works: Sequence[Work], limit: int | None, model: str | None) -> None:
    """Print, per work and in all, what a run would send: the requests, the characters of the chunks, and those of the
    rest of the messages (the instructions and the work's title), as ``request_messages`` builds them. A chunk the
    cache holds for ``model`` is not sent; without a model nothing in the cache can match."""
    cache = _Cache(CACHE_DIR, model, _sha256(instructions(TOPICS))) if model else None
    per_work: dict[str, list[int]] = {}
    for work, number, chunk in _requests(
        works, lambda work: clean_text(load_text(work)), limit
    ):
        counts = per_work.setdefault(
            work.id, [0, 0, 0, 0]
        )  # requests, text, rest, cached
        if cache is not None and cache.read(work, number, chunk) is not None:
            counts[3] += 1
            continue
        whole = sum(len(m["content"]) for m in request_messages(work, chunk, TOPICS))
        counts[0], counts[1], counts[2] = (
            counts[0] + 1,
            counts[1] + len(chunk),
            counts[2] + whole - len(chunk),
        )
    for id, (requests, text, rest, cached) in per_work.items():
        more = f" ({cached} more cached for this model)" if cached else ""
        print(_counted(id, requests, text, rest) + more)
    totals = [sum(counts[i] for counts in per_work.values()) for i in range(3)]
    print(_counted("total", *totals) + "; a dry run, so nothing was sent")


def _report(
    seed: Seed, dropped: Sequence[Dropped], kept: Mapping[str, Counter[str]], out: Path
) -> None:
    """Print what was kept and dropped, per work and per reason: counts, kinds and fixed reasons, never a quotation
    and nothing a model wrote."""
    print(
        f"wrote {out}: {len(seed.categories)} categories, {len(seed.forms)} forms, {len(seed.terms)} terms"
    )
    print("kept per work:")
    for work, counts in sorted(kept.items()):
        print(
            f"  {work}: {counts['category']} categories, {counts['form']} forms, {counts['term']} terms; "
            + f"{counts['covered']} words of the work outside quotations"
        )
    print("dropped per work:")
    for (work, kind), n in sorted(Counter((d.work, d.kind) for d in dropped).items()):
        print(f"  {work} {kind}: {n}")
    print("dropped per reason:")
    for (kind, reason), n in Counter((d.kind, d.reason) for d in dropped).most_common():
        print(f"{n:>5}  {kind}: {reason}")


def _engine_failed(seed: Seed, dropped: Sequence[Dropped]) -> bool:
    """The kernel check raised on every form it checked: none kept, none refused, at least one an error."""
    reasons = Counter(d.reason for d in dropped if d.kind == "form")
    return not seed.forms and reasons[KERNEL_ERROR] > 0 and reasons[KERNEL_REFUSED] == 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    out, model, dry_run = (
        cast(Path, args.out),
        cast(str | None, args.model),
        cast(bool, args.dry_run),
    )
    limit = cast(int | None, args.limit_chunks)
    key = None
    if not dry_run:
        if not model:
            print("a run needs --model (or use --dry-run).", file=sys.stderr)
            return 2
        key = os.environ.get("OPENROUTER_API_KEY")
        if not key:
            print(
                "a run needs OPENROUTER_API_KEY in the environment, and it is not set.",
                file=sys.stderr,
            )
            return 2
    try:
        works = _selected(load_bibliography(), cast(str | None, args.works))
        if dry_run:
            _dry_run(works, limit, model)
            return 0
    except SeedError as exc:
        print(f"the works were not read: {exc}", file=sys.stderr)
        return 2
    assert model is not None and key is not None
    _ = os.environ.setdefault("MK_TURN_SPACY_MODEL", "en_core_web_sm")
    _ = os.environ.setdefault("HF_HUB_OFFLINE", "1")
    warnings = logging.StreamHandler(
        sys.stderr
    )  # the run's one warning (CACHE_WARNING), printed as it is
    warnings.setFormatter(logging.Formatter("%(message)s"))
    log.addHandler(warnings)
    engine = RuntimeEngine(PORT, DATA_DIR, out=CACHE_DIR / ".engine")
    client: httpx.Client | None = None
    try:
        try:
            engine.start()
        except RuntimeEngineError as exc:
            print(f"the runtime engine did not start: {exc}", file=sys.stderr)
            return 1
        client = httpx.Client(
            base_url=OPENROUTER_URL,
            headers={"Authorization": f"Bearer {key}"},
            timeout=180.0,
        )
        try:
            seed, dropped, kept = _propose(
                works,
                ModelProposer(model, client),
                engine,
                limit_chunks=limit,
                cache_dir=CACHE_DIR,
            )
        except SeedError as exc:
            print(f"the seed was not proposed: {exc}", file=sys.stderr)
            return 2
        if _engine_failed(seed, dropped):
            print(ENGINE_FAILED, file=sys.stderr)
            return 1
        out.parent.mkdir(parents=True, exist_ok=True)
        dump_seed(seed, out)
        _report(seed, dropped, kept, out)
        if any(d.kind == "form" and d.reason == KERNEL_ERROR for d in dropped):
            print(KERNEL_WARNING, file=sys.stderr)
            return 3
    finally:
        log.removeHandler(warnings)
        try:
            _ = engine.stop()  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
        finally:
            if client is not None:
                client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
