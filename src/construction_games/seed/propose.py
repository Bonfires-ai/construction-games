"""The seed proposer: a model reads each chunk of each work and proposes categories, forms and terms; this module keeps
only what can be verified and reports everything it drops, with the reason. The model is not trusted: it proposes, and
this code checks.

``propose_seed(works, proposer, engine)`` cuts each work's text into ``chunks`` (about 6,000 characters, on paragraph
breaks) and asks ``proposer.propose(work, chunk, topics)`` for each one's proposal (``PROPOSAL_SHAPE``). What it keeps:

* a category whose topic is asked for, whose state is known, whose label, claim, passage and quote are non-empty
  strings, and whose quotation is in the whole work's text (``texts.verify_quote``); its id is
  ``<work>.<topic>.<state>.<slug of label>``, with ``-2``, ``-3`` … only for the same id with another quotation; the
  same id with the same squashed quotation is the same category proposed again (the first kept, oppositions joined);
* the oppositions between kept categories of one chunk, marked ``inferred``, made symmetric (a key naming a dropped,
  unknown or ambiguous category is removed without a word);
* a form whose steps cite kept categories (or none), that has no problem on its own (``model.form_problems``) and is
  not one form to the kernel with a form already kept (``model.skeleton``), nor shares its text with a kept form of
  the other kind (main or answer);
* a term that is one word, whose topic is asked for and whose keys name kept meaning categories; the same term again
  (``model.lookup_key``) adds its categories;
* with an engine, only the forms the kernel accepts (``build.build_grammar``; a refused form is dropped with the
  kernel's reason).

Keys are local to a chunk's proposal. A chunk whose proposal is not of the shape, or whose proposer raises, is dropped
whole and the run goes on. Chunks are numbered from 1 within each work. The returned seed has no problem
(``Seed.problems``); anything else is a bug here and raises ``SeedError``. With a ``cache_dir`` each chunk's raw
proposal is kept as ``<work id>/<chunk>.json`` and read back instead of asking again.

Nothing here logs a work's text, a quotation, a claim or a model's reply; a dropped entry names a label, a form's text
or a term's text, never a quotation.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import unicodedata
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal, Protocol, cast

import httpx
from memory_kernel.runtime.engine import RuntimeEngine, RuntimeEngineError

from construction_games.interview.reader import ASKED_ABOUT
from construction_games.interview.schema import (
    STATES,
    TOOL_STATE,
    TOPICS,
    load_catalogue,
)
from construction_games.seed.build import build_grammar
from construction_games.seed.model import (
    Category,
    Form,
    Seed,
    Step,
    Term,
    dump_seed,
    form_problems,
    lookup_key,
    quote_sha256,
    skeleton,
    term_problems,
)
from construction_games.seed.texts import (
    MAX_QUOTE,
    SeedError,
    Work,
    load_bibliography,
    load_text,
    squash,
    verify_quote,
)

Kind = Literal["category", "form", "term", "chunk"]


class Proposer(Protocol):
    """Reads one chunk of a work and proposes what it says, as ``PROPOSAL_SHAPE``. A proposer signals a proposal it
    cannot give by raising; only a ``ProposalError``'s message is reported, so it must hold no text of the work."""

    def propose(
        self, work: Work, chunk: str, topics: Sequence[str]
    ) -> Mapping[str, Any]: ...


class ProposalError(ValueError):
    """A proposal that cannot be used. Its message says why and holds no text of the work or of a model's reply."""


@dataclass(frozen=True)
class Dropped:
    """An entry, or a whole chunk, that was not kept: the work's id, the chunk's number (from 1 within the work), the
    kind, what it was (a label, a form's text, a term's text; empty for a chunk) and why."""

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
                 "quote": "<copied character for character from the chunk, at most 300 characters>",
                 "opposes": ["c2"]}],
 "forms": [{"text": "{X} is a means, not an end",
            "steps": [{"tool": "hold", "args": {"about": "{X}", "text": "a means, not an end"}, "category": "c1"}],
            "answers": null}],
 "terms": [{"text": "stigmergy", "topic": "<topic>", "categories": ["c3"]}]}"""


def check_proposal(raw: object) -> dict[str, list[dict[str, Any]]]:
    """``raw`` as a proposal: an object whose ``categories``, ``forms`` and ``terms`` are lists of objects (other keys
    are ignored). ``ProposalError`` otherwise. The entries' fields are checked one entry at a time by ``propose_seed``."""
    if not isinstance(raw, dict):
        raise ProposalError("the proposal is not a JSON object")
    data = cast(dict[str, object], raw)
    out: dict[str, list[dict[str, Any]]] = {}
    for field in ("categories", "forms", "terms"):
        value = data.get(field)
        if not isinstance(value, list):
            raise ProposalError(f"the proposal's {field} is missing or not a list")
        entries = cast(list[object], value)
        if not all(isinstance(entry, dict) for entry in entries):
            raise ProposalError(f"an entry of the proposal's {field} is not an object")
        out[field] = cast(list[dict[str, Any]], entries)
    return out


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


def _unprefixed(sentence: str, name: str) -> str:
    """A problem sentence of ``model`` without the name it starts with (``form '…'``), which a ``Dropped`` holds in
    ``what``, so that reasons group."""
    return (
        sentence.removeprefix(name).lstrip(",: ")
        if sentence.startswith(name)
        else sentence
    )


#: the reason a form is dropped when the kernel would take it for a form already kept
SAME_FORM = "is one form to the kernel with a form already kept (the same literals once normalised)"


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
        # the kept terms by lookup key
        self.terms: dict[str, Term] = {}
        self.dropped: list[Dropped] = []

    def drop(self, work: str, chunk: int, kind: Kind, what: str, reason: str) -> None:
        self.dropped.append(Dropped(work, chunk, kind, what, reason))

    def add(
        self, work: Work, chunk: int, proposal: Mapping[str, list[dict[str, Any]]]
    ) -> None:
        keys = self._categories(work, chunk, proposal["categories"])
        self._forms(work, chunk, proposal["forms"], keys)
        self._terms(work, chunk, proposal["terms"], keys)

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
        for row in rows:
            label = row.get("label")
            reason = self._category_problem(work, row, counts)
            if reason is not None:
                self.drop(
                    work.id,
                    chunk,
                    "category",
                    label if isinstance(label, str) else "",
                    reason,
                )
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
        return keys

    def _category_problem(
        self, work: Work, row: Mapping[str, Any], counts: Counter[Any]
    ) -> str | None:
        for field in ("key", "label", "claim", "passage", "quote"):
            if _text(row.get(field)) is None:
                return f"{field} is not a non-empty string"
        topic, state, quote = (
            row.get("topic"),
            row.get("state"),
            cast(str, row["quote"]),
        )
        if not isinstance(topic, str) or topic not in self.topics:
            return f"the topic is not one of {list(self.topics)}"
        if not isinstance(state, str) or state not in STATES:
            return f"the state is not one of {list(STATES)}"
        if _keys(row.get("opposes")) is None:
            return "opposes is not a list of keys"
        if counts[row["key"]] > 1:
            return "its key is used by more than one category of the chunk"
        if not _slug(cast(str, row["label"])):
            return "the label gives no id (it has no letter or digit)"
        if len(quote) > MAX_QUOTE:
            return f"the quotation is longer than {MAX_QUOTE} characters"
        if not verify_quote(self.texts[work.id], quote):
            return "the quotation is not found in the work"
        return None

    def _keep(self, work: Work, row: Mapping[str, Any]) -> str:
        """The id of the category ``row`` proposes: an earlier one's when it has its id and squashed quotation (the
        first kept stays), else a new one with the first free id of ``base``, ``base-2``, ``base-3`` …"""
        topic, state, label, quote = (
            cast(str, row[f]) for f in ("topic", "state", "label", "quote")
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
            work=work.id,
            passage=cast(str, row["passage"]).strip(),
            quote=quote,
            quote_sha256=quote_sha256(quote),
        )
        self.squashed[candidate] = squashed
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
            text = row.get("text")
            built = self._form(row, keys)
            if not isinstance(built, str):
                built = self._form_problem(built) or built
            if isinstance(built, str):
                what = text if isinstance(text, str) else ""
                self.drop(work.id, chunk, "form", what, built)
                continue
            answer = built.answers is not None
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
        if text is None:
            return "text is not a non-empty string"
        if not isinstance(raw_steps, list) or not all(
            isinstance(s, dict) for s in cast(list[object], raw_steps)
        ):
            return "steps is not a list of steps"
        if answers is not None and not isinstance(answers, str):
            return "answers is not a state or null"
        steps: list[Step] = []
        for number, raw in enumerate(cast(list[dict[str, Any]], raw_steps), start=1):
            tool, args, key = raw.get("tool"), raw.get("args"), raw.get("category")
            if not isinstance(tool, str):
                return f"step {number}: tool is not a string"
            if not isinstance(args, dict) or not all(
                isinstance(v, str) for v in cast(dict[str, object], args).values()
            ):
                return f"step {number}: args is not an object of strings"
            if key is not None and not isinstance(key, str):
                return f"step {number}: category is not a key or null"
            ref = keys.get(key) if key is not None else None
            if key is not None and ref is None:
                return (
                    f"step {number} cites the key {key!r}, which names no kept category"
                )
            steps.append(Step(tool, dict(cast(dict[str, str], args)), ref))
        return Form(text, tuple(steps), answers)

    def _form_problem(self, form: Form) -> str | None:
        """Why ``form`` cannot be kept: a problem of its own (``model.form_problems``), or the kernel would take it
        for a kept form of its kind, or a kept form of the other kind has its text."""
        problems = form_problems(form, self.categories)
        if problems:
            name = (
                f"{'answer form' if form.answers is not None else 'form'} {form.text!r}"
            )
            return "; ".join(_unprefixed(problem, name) for problem in problems)
        answer = form.answers is not None
        if skeleton(form.text) in self.skeletons[answer]:
            return SAME_FORM
        if form.text in self.texts_of[not answer]:
            return f"shares its text with a kept {'main' if answer else 'answer'} form"
        return None

    def _terms(
        self,
        work: Work,
        chunk: int,
        rows: list[dict[str, Any]],
        keys: Mapping[str, str],
    ) -> None:
        for row in rows:
            text = row.get("text")
            built = self._term(row, keys)
            if isinstance(built, str):
                self.drop(
                    work.id, chunk, "term", text if isinstance(text, str) else "", built
                )
                continue
            key = lookup_key(built.text)
            kept = self.terms.get(key)
            if kept is None:
                self.terms[key] = built
            elif kept.topic != built.topic:
                reason = f"the same term is already kept under the topic {kept.topic!r}"
                self.drop(work.id, chunk, "term", built.text, reason)
            else:
                added = tuple(
                    ref for ref in built.categories if ref not in kept.categories
                )
                self.terms[key] = replace(kept, categories=kept.categories + added)

    def _term(self, row: Mapping[str, Any], keys: Mapping[str, str]) -> Term | str:
        """The term ``row`` proposes, its keys resolved to kept ids, or the reason it cannot be kept."""
        text, topic, named = (
            _text(row.get("text")),
            row.get("topic"),
            _keys(row.get("categories")),
        )
        if text is None:
            return "text is not a non-empty string"
        if not isinstance(topic, str) or topic not in self.topics:
            return f"the topic is not one of {list(self.topics)}"
        if named is None:
            return "categories is not a list of keys"
        refs: list[str] = []
        for key in named:
            ref = keys.get(key)
            if ref is None:
                return f"the key {key!r} names no kept category"
            if ref not in refs:
                refs.append(ref)
        if not refs:
            return "names no meaning category"
        term = Term(text, topic, tuple(refs))
        problems = term_problems(term, self.categories)
        if problems:
            return "; ".join(
                _unprefixed(problem, f"term {text!r}") for problem in problems
            )
        return term

    # -- the kernel and the seed --------------------------------------------------------------------------------------

    def kernel_check(self, engine: RuntimeEngine) -> None:
        """Build the seed kept so far on ``engine`` and drop each form the kernel refuses, with the kernel's reason."""
        refused = dict(build_grammar(self.seed(), engine).refused)
        kept: list[Form] = []
        for form in self.forms:
            reason = refused.get(form.text)
            if reason is None:
                kept.append(form)
                continue
            work, chunk = self.origins.pop(form.text)
            self.drop(
                work, chunk, "form", form.text, f"refused by the kernel: {reason}"
            )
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


# -- propose_seed ----------------------------------------------------------------------------------------------------


def _write(path: Path, text: str) -> None:
    """Write ``text`` to ``path`` whole or not at all (a temporary file renamed into place)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".partial")
    _ = partial.write_text(text, encoding="utf-8")
    os.replace(partial, path)


def _failure(exc: Exception) -> str:
    """What a reason may show of what a proposer raised: its type, and an HTTP error's status code (a bad key or model
    id is then told from a rate limit), never its message, which may hold the chunk's text."""
    if isinstance(exc, httpx.HTTPStatusError):
        return f"{type(exc).__name__} {exc.response.status_code}"
    return type(exc).__name__


def _proposal(
    proposer: Proposer,
    work: Work,
    chunk: int,
    text: str,
    topics: Sequence[str],
    cache_dir: Path | None,
) -> dict[str, list[dict[str, Any]]]:
    """The chunk's proposal: read from the cache when it holds it, else asked of ``proposer`` (and then cached), always
    as plain JSON values. ``ProposalError`` for one that is not JSON data or not of the shape; what the proposer
    raises is raised."""
    path = cache_dir / work.id / f"{chunk}.json" if cache_dir is not None else None
    if path is not None and path.is_file():
        try:
            raw: object = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError):
            raise ProposalError(
                f"the cached proposal {path} cannot be read as JSON"
            ) from None
        return check_proposal(raw)
    answer: object = proposer.propose(work, text, topics)
    try:
        dumped = json.dumps(answer, ensure_ascii=False)
    except (TypeError, ValueError):
        raise ProposalError("the proposal is not JSON data") from None
    if path is not None:
        _write(path, dumped)
    return check_proposal(json.loads(dumped))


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
    chunks in all are read. ``SeedError`` for a topic outside ``TOPICS``, a work listed twice or a work with no text,
    before any chunk is read."""
    unknown = [topic for topic in topics if topic not in TOPICS]
    if unknown:
        raise SeedError(f"unknown topics {unknown}: the topics are {list(TOPICS)}")
    twice = sorted(id for id, n in Counter(w.id for w in works).items() if n > 1)
    if twice:
        raise SeedError(f"works listed more than once: {twice}")
    if texts is not None:
        missing = [w.id for w in works if w.id not in texts]
        if missing:
            raise SeedError(f"no text is given for the works {missing}")
    if limit_chunks is not None and limit_chunks < 0:
        raise ValueError(f"limit_chunks must not be negative, got {limit_chunks}")
    read: dict[str, str] = {}
    assembly = _Assembly(read, topics)
    left = limit_chunks
    for work in works:
        if left is not None and left <= 0:
            break
        read[work.id] = texts[work.id] if texts is not None else load_text(work)
        for number, text in enumerate(chunks(read[work.id]), start=1):
            if left is not None:
                if left <= 0:
                    break
                left -= 1
            try:
                proposal = _proposal(proposer, work, number, text, topics, cache_dir)
            except ProposalError as exc:
                assembly.drop(work.id, number, "chunk", "", str(exc))
                continue
            # the proposer is not trusted: nothing it raises stops the run
            except Exception as exc:
                reason = f"the proposer failed ({_failure(exc)})"
                assembly.drop(work.id, number, "chunk", "", reason)
                continue
            assembly.add(work, number, proposal)
    if engine is not None:
        assembly.kernel_check(engine)
    seed = assembly.seed()
    problems = seed.problems(read)
    if problems:
        raise SeedError(
            f"propose_seed built a seed with problems (a bug): {'; '.join(problems)}"
        )
    return seed, assembly.dropped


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
  from the chunk, at most 300 characters, from within one paragraph. Its key is yours (c1, c2, ...); opposes names the
  keys of categories in this reply that it stands against.
- A form's text is a short whole-sentence pattern a person might actually say, with its slots in braces ({{X}}, {{Y}}).
  Each step's args give each parameter of its tool: a slot of the text ("{{X}}") or literal words. Every slot of the
  text is used by a step. A form that gives a reason ends in its reason slot ("{{X}} is too slow because {{Y}}"). A
  step's category is the key of a category of the state its tool fills, or null. answers is null, or, for a short
  reply to a question about one state ("because {{Y}}"), that state, with one step whose about is "{ASKED_ABOUT}" and
  whose text is the form's one slot.
- A term is one word or one hyphenated word the work defines; its categories are keys of meaning categories.
- Leave out anything you are unsure of. An empty list is a good answer."""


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
        raise ProposalError("the response has no message")
    body = cast(dict[str, object], message)
    if choice.get("finish_reason") == "content_filter" or body.get("refusal"):
        raise ProposalError("the model refused")
    if choice.get("finish_reason") == "length":
        raise ProposalError("the model's reply was cut off at its length limit")
    content = body.get("content")
    if not isinstance(content, str) or not content.strip():
        raise ProposalError("the model's reply has no text")
    return content


class ModelProposer:
    """A ``Proposer`` that asks ``model`` through the OpenRouter chat-completions API on ``client``: one request per
    chunk, no retry. The caller builds the client with the base URL and the bearer key; this class never reads the key
    and logs nothing. A reply that is not JSON of ``PROPOSAL_SHAPE`` raises ``ProposalError`` (a ``ValueError``) whose
    message holds no text of the chunk or of the reply; an HTTP error or a timeout raises httpx's error."""

    def __init__(self, model: str, client: httpx.Client) -> None:
        self._model: str = model
        self._client: httpx.Client = client

    def propose(
        self, work: Work, chunk: str, topics: Sequence[str]
    ) -> Mapping[str, Any]:
        body = {
            "model": self._model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": instructions(topics)},
                {
                    "role": "user",
                    "content": f"The work: {work.title}\n\nThe chunk:\n\n{chunk}",
                },
            ],
        }
        response = self._client.post(COMPLETIONS, json=body)
        _ = response.raise_for_status()
        try:
            data: object = response.json()
        except ValueError:
            raise ProposalError("the response is not JSON") from None
        content = _content(data).strip()
        fenced = _FENCE.match(content)
        try:
            raw: object = json.loads(fenced.group(1) if fenced else content)
        except ValueError:
            raise ProposalError("the model's reply is not valid JSON") from None
        return check_proposal(raw)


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
        "--model", help="an OpenRouter model id (needs OPENROUTER_API_KEY)"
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


def _dry_run(works: Sequence[Work], limit: int | None) -> None:
    """Print, per work and in all, the chunks and characters a run would send (a cached chunk is not sent)."""
    left = limit
    total_chunks = total_chars = 0
    for work in works:
        if left is not None and left <= 0:
            break
        send, chars, cached = 0, 0, 0
        for number, text in enumerate(chunks(load_text(work)), start=1):
            if left is not None:
                if left <= 0:
                    break
                left -= 1
            if (CACHE_DIR / work.id / f"{number}.json").is_file():
                cached += 1
            else:
                send, chars = send + 1, chars + len(text)
        more = f" ({cached} more cached)" if cached else ""
        print(f"{work.id}: {send} chunks, {chars} characters to send{more}")
        total_chunks, total_chars = total_chunks + send, total_chars + chars
    print(
        f"total: {total_chunks} chunks, {total_chars} characters to send; a dry run, so nothing was sent"
    )


def _report(seed: Seed, dropped: Sequence[Dropped], out: Path) -> None:
    """Print what was kept and dropped, per work and per reason: counts, kinds and reasons, never a quotation."""
    print(
        f"wrote {out}: {len(seed.categories)} categories, {len(seed.forms)} forms, {len(seed.terms)} terms"
    )
    print("kept categories per work:")
    for work, n in sorted(Counter(c.work for c in seed.categories).items()):
        print(f"  {work}: {n}")
    print("dropped per work:")
    for (work, kind), n in sorted(Counter((d.work, d.kind) for d in dropped).items()):
        print(f"  {work} {kind}: {n}")
    print("dropped per reason:")
    for (kind, reason), n in Counter((d.kind, d.reason) for d in dropped).most_common():
        print(f"{n:>5}  {kind}: {reason}")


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
            _dry_run(works, limit)
            return 0
    except SeedError as exc:
        print(f"the works were not read: {exc}", file=sys.stderr)
        return 2
    assert model is not None and key is not None
    _ = os.environ.setdefault("MK_TURN_SPACY_MODEL", "en_core_web_sm")
    _ = os.environ.setdefault("HF_HUB_OFFLINE", "1")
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
            seed, dropped = propose_seed(
                works,
                ModelProposer(model, client),
                engine,
                limit_chunks=limit,
                cache_dir=CACHE_DIR,
            )
        except SeedError as exc:
            print(f"the seed was not proposed: {exc}", file=sys.stderr)
            return 2
        out.parent.mkdir(parents=True, exist_ok=True)
        dump_seed(seed, out)
        _report(seed, dropped, out)
    finally:
        try:
            _ = engine.stop()  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
        finally:
            if client is not None:
                client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
