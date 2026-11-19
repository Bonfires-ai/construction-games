"""Grammar versions: which forms a grammar holds beyond its seed and the status of each, and the directory that keeps
them.

A ``GrammarVersion`` grows from one seed (``seed_hash``: ``seed.build.grammar_hash(seed)``) and records each form mined
since in one of three tuples: ``trial`` (taught; a fill read through one is provisional), ``live`` (taught; its fills
count) and ``withdrawn`` (not taught). A status is this project's record, not a kernel status: a trial form is taught
and confirmed like any other, so it reads for everyone.

Order and identity. A form is identified by its ``text``: no text is in two tuples, or twice in one. Every tuple keeps
the order in which its forms arrived. ``extend`` appends new forms to ``trial``; ``promote`` appends the forms it moves
to the end of ``live`` or ``withdrawn``, in their trial order, so a parent's live forms are the start of its child's
and are taught in the same order. ``version_hash`` depends on that order.

* ``root(seed)``: the version with no parent and no forms.
* ``extend(v, forms)``: a child with the forms not yet known, by text, appended to ``trial`` (a withdrawn form does not
  come back); ``v`` itself when none is new. Forms are not checked against the seed or the kernel here.
* ``promote(v, standing, names)``: a trial form is withdrawn when any of its names is ``failing`` in the standing
  ledger, else goes live when any of them is ``ready``, else stays on trial; a form with no names stays on trial. Live,
  withdrawn and seed forms are never touched. ``v`` itself when nothing moved. ``standing_names`` gives ``names``.
* ``build_version(seed, v, engine)``: the grammar that teaches the seed's forms, then the live ones, then the trial
  ones (a trial form never comes before a live one in teaching order); its hash is the version's, so every receipt
  names the version, and its ``trial`` holds the spec ids of the forms on trial. ``SeedError`` for another seed.

The directory. ``Versions(dir)`` keeps one file per version, ``<hash>.json``, and ``HEAD``, which holds the head's
hash. Each is written atomically (a temporary file in the same directory, flushed and fsynced, then renamed), the
version file before ``HEAD``. History is linear: a version is saved only as a child of the head. No version file is
ever rewritten or removed, and nothing is written outside ``dir``. In real use ``dir`` is under the git-ignored
``data/interview/``, because a trial form can hold an interviewee's words; for the same reason an error names a version
by its hash and never quotes a form.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import cast

from memory_kernel.runtime.constructions import spec_id
from memory_kernel.runtime.engine import RuntimeEngine

from construction_games.interview.grade import Standing
from construction_games.seed.build import Grammar, build_grammar, grammar_hash
from construction_games.seed.model import Form, Seed, Step
from construction_games.seed.texts import SeedError

#: the file in a versions directory that names the head
HEAD = "HEAD"
#: what a version's hash looks like, and so the name of its file
_HASH = re.compile(r"[0-9a-f]{64}")
_STATUSES = ("trial", "live", "withdrawn")
_FIELDS = frozenset({"hash", "parent", "seed_hash", *_STATUSES})
_FORM_FIELDS = frozenset({"text", "steps", "answers"})
_STEP_FIELDS = frozenset({"tool", "args", "category"})


@dataclass(frozen=True)
class GrammarVersion:
    """One version of the grammar grown from a seed (see the module docstring)."""

    hash: str
    parent: str | None
    seed_hash: str  # grammar_hash(seed): the seed this version grows from
    trial: tuple[Form, ...]  # taught; their fills are provisional
    live: tuple[Form, ...]  # taught; their fills count
    withdrawn: tuple[Form, ...]  # not taught


def _form_json(form: Form) -> dict[str, object]:
    return {
        "text": form.text,
        "steps": [
            {"tool": step.tool, "args": dict(step.args), "category": step.category}
            for step in form.steps
        ],
        "answers": form.answers,
    }


def _content(
    parent: str | None,
    seed_hash: str,
    trial: Iterable[Form],
    live: Iterable[Form],
    withdrawn: Iterable[Form],
) -> dict[str, object]:
    """The five fields as JSON, every form whole (text, steps as tool, args and category, answers), in order."""
    return {
        "parent": parent,
        "seed_hash": seed_hash,
        "trial": [_form_json(form) for form in trial],
        "live": [_form_json(form) for form in live],
        "withdrawn": [_form_json(form) for form in withdrawn],
    }


def version_hash(
    parent: str | None,
    seed_hash: str,
    trial: Iterable[Form],
    live: Iterable[Form],
    withdrawn: Iterable[Form],
) -> str:
    """The sha256 (hex) of the canonical JSON (sorted keys, no spaces, UTF-8) of the five fields. The forms keep their
    order, so it depends on the order within each tuple and on which tuple holds a form."""
    payload = _content(parent, seed_hash, trial, live, withdrawn)
    canonical = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _version(
    parent: str | None,
    seed_hash: str,
    trial: Iterable[Form],
    live: Iterable[Form],
    withdrawn: Iterable[Form],
) -> GrammarVersion:
    held = (tuple(trial), tuple(live), tuple(withdrawn))
    return GrammarVersion(
        version_hash(parent, seed_hash, *held), parent, seed_hash, *held
    )


def root(seed: Seed) -> GrammarVersion:
    """The version of ``seed`` alone: no parent and no forms."""
    return _version(None, grammar_hash(seed), (), (), ())


def _texts(v: GrammarVersion) -> list[str]:
    return [form.text for form in (*v.trial, *v.live, *v.withdrawn)]


def extend(v: GrammarVersion, forms: Iterable[Form]) -> GrammarVersion:
    """A child of ``v`` with ``forms`` appended to ``trial``, in the order given, leaving out a form whose text ``v``
    already holds (on trial, live or withdrawn) or that was given earlier; ``v`` itself when nothing is new."""
    known = set(_texts(v))
    new: list[Form] = []
    for form in forms:
        if form.text not in known:
            known.add(form.text)
            new.append(form)
    if not new:
        return v
    return _version(v.hash, v.seed_hash, (*v.trial, *new), v.live, v.withdrawn)


def promote(
    v: GrammarVersion, standing: Standing, names: Mapping[str, tuple[str, ...]]
) -> GrammarVersion:
    """A child of ``v`` in which each trial form is withdrawn when ``standing.failing`` holds for any of its names
    (``names``: form text to the construction names that stand for it in the ledger), else goes live when
    ``standing.ready`` holds for any of them, else stays on trial; a moved form is appended to its new tuple. Only
    trial forms move. ``v`` itself when nothing moved."""
    trial: list[Form] = []
    live, withdrawn = list(v.live), list(v.withdrawn)
    for form in v.trial:
        held = names.get(form.text, ())
        if any(standing.failing(name) for name in held):
            withdrawn.append(form)
        elif any(standing.ready(name) for name in held):
            live.append(form)
        else:
            trial.append(form)
    if len(trial) == len(v.trial):
        return v
    return _version(v.hash, v.seed_hash, trial, live, withdrawn)


def standing_names(grammar: Grammar, standing: Standing) -> dict[str, tuple[str, ...]]:
    """For each form in ``grammar.forms``, the names ``standing`` holds whose spec id (the kernel's ``spec_id``) is one
    of the form's spec ids, sorted: the ``names`` argument of ``promote``."""
    held = standing.names()
    return {
        text: tuple(sorted(name for name in held if spec_id(name) in set(ids)))
        for text, ids in grammar.forms.items()
    }


def build_version(seed: Seed, v: GrammarVersion, engine: RuntimeEngine) -> Grammar:
    """The grammar of ``v`` on ``engine``: ``build_grammar`` with the live forms, then the trial forms, after the
    seed's; its ``hash`` is ``v.hash`` and its ``trial`` the spec ids the trial forms were taught as. ``SeedError``,
    before the engine is touched, when ``seed`` is not the seed ``v`` grows from."""
    if grammar_hash(seed) != v.seed_hash:
        raise SeedError(f"version {v.hash} grows from another seed than the one given")
    grammar = build_grammar(seed, engine, trial=(*v.live, *v.trial))
    trial = frozenset(
        spec for form in v.trial for spec in grammar.forms.get(form.text, ())
    )
    return replace(grammar, hash=v.hash, trial=trial)


def _check(v: GrammarVersion) -> None:
    """``ValueError`` when ``v.hash`` is not the hash of its fields, or a form text is in it more than once."""
    if v.hash != version_hash(v.parent, v.seed_hash, v.trial, v.live, v.withdrawn):
        raise ValueError(f"version {v.hash} is not the hash of its content")
    texts = _texts(v)
    if len(set(texts)) < len(texts):
        raise ValueError(f"version {v.hash} holds a form more than once")


class Versions:
    """The versions directory ``dir`` (see the module docstring). Reading never writes; a missing directory holds no
    version."""

    def __init__(self, dir: Path) -> None:
        self._dir: Path = Path(dir)

    def save(self, v: GrammarVersion) -> None:
        """Write ``v`` and make it the head. ``ValueError`` when ``v.hash`` is not the hash of its fields, a form is in
        it twice, the directory's head is broken, ``v`` is not a child of the head (``v.parent`` must be the head's
        hash, or None when there is no head), or it grows from another seed than the head. Saving the head again does
        nothing. A version file left by a save cut short before ``HEAD`` was written is kept as it is."""
        _check(v)
        head = self.head()
        if head is not None and head.hash == v.hash:
            return
        expected = head.hash if head is not None else None
        if v.parent != expected:
            raise ValueError(
                f"version {v.hash} is not a child of the head ({expected or 'none'})"
            )
        if head is not None and v.seed_hash != head.seed_hash:
            raise ValueError(
                f"version {v.hash} grows from another seed than the head {head.hash}"
            )
        self._dir.mkdir(parents=True, exist_ok=True)
        path = self._file(v.hash)
        if path.exists():
            if self.load(v.hash) != v:  # never rewritten
                raise ValueError(f"version file {path.name} holds another version")
        else:
            _write(path, _dump(v))
        _write(self._dir / HEAD, f"{v.hash}\n")

    def load(self, hash: str) -> GrammarVersion:
        """The version ``hash``. ``KeyError`` for a hash the directory does not hold (or that is no hash at all);
        ``ValueError`` for a file that does not parse as a version or whose content does not hash to its name."""
        if not _HASH.fullmatch(hash):
            raise KeyError(hash)
        try:
            raw = self._file(hash).read_bytes()
        except FileNotFoundError:
            raise KeyError(hash) from None
        return _parse(raw, hash)

    def head(self) -> GrammarVersion | None:
        """The head version, or None when the directory has no ``HEAD``. ``ValueError`` when ``HEAD`` holds no hash or
        names a version the directory does not hold, and for a head version that does not load: a broken history
        never silently starts over."""
        try:
            raw = (self._dir / HEAD).read_bytes()
        except FileNotFoundError:
            return None
        name = raw.decode("utf-8", errors="replace").removesuffix("\n")
        if not _HASH.fullmatch(name):
            raise ValueError(f"the HEAD file in {self._dir} holds no version hash")
        try:
            return self.load(name)
        except KeyError:
            raise ValueError(
                f"HEAD names version {name}, which is not in {self._dir}"
            ) from None

    def _file(self, hash: str) -> Path:
        return self._dir / f"{hash}.json"


def _dump(v: GrammarVersion) -> str:
    content = {
        "hash": v.hash,
        **_content(v.parent, v.seed_hash, v.trial, v.live, v.withdrawn),
    }
    return json.dumps(content, ensure_ascii=False, indent=1, sort_keys=True) + "\n"


def _write(path: Path, text: str) -> None:
    """Write ``text`` to ``path`` atomically: a temporary file beside it, flushed and fsynced, then renamed over it."""
    fd, temporary = tempfile.mkstemp(
        dir=path.parent, prefix=f".{path.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            _ = out.write(text)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


# -- reading a version file ----------------------------------------------------------------------------------------


def _parse(raw: bytes, name: str) -> GrammarVersion:
    """The version a file named ``<name>.json`` holds. Its messages name the file, never its content."""
    where = f"version file {name}.json"
    try:
        data = cast(object, json.loads(raw.decode("utf-8")))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError(f"{where} is not JSON") from None
    row = _object(data, _FIELDS, where)
    stored, parent, seed_hash = row["hash"], row["parent"], row["seed_hash"]
    if not (
        isinstance(stored, str)
        and isinstance(seed_hash, str)
        and (parent is None or isinstance(parent, str))
    ):
        raise ValueError(f"{where}: a hash is not a string")
    trial, live, withdrawn = (_forms(row[status], where) for status in _STATUSES)
    if (
        stored != name
        or version_hash(parent, seed_hash, trial, live, withdrawn) != name
    ):
        raise ValueError(f"{where}: its content does not hash to its name")
    v = GrammarVersion(stored, parent, seed_hash, trial, live, withdrawn)
    _check(v)
    return v


def _object(value: object, fields: frozenset[str], where: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError(f"{where} does not hold the fields {sorted(fields)}")
    row = cast(dict[str, object], value)  # parsed JSON: its keys are strings
    if frozenset(row) != fields:
        raise ValueError(f"{where} does not hold the fields {sorted(fields)}")
    return row


def _forms(value: object, where: str) -> tuple[Form, ...]:
    if not isinstance(value, list):
        raise ValueError(f"{where}: a status does not hold a list of forms")
    return tuple(_form(row, where) for row in cast(list[object], value))


def _form(value: object, where: str) -> Form:
    row = _object(value, _FORM_FIELDS, where)
    text, steps, answers = row["text"], row["steps"], row["answers"]
    if not (
        isinstance(text, str)
        and isinstance(steps, list)
        and (answers is None or isinstance(answers, str))
    ):
        raise ValueError(f"{where}: a form is not a form")
    return Form(
        text, tuple(_step(step, where) for step in cast(list[object], steps)), answers
    )


def _step(value: object, where: str) -> Step:
    row = _object(value, _STEP_FIELDS, where)
    tool, args, category = row["tool"], row["args"], row["category"]
    if not (
        isinstance(tool, str)
        and isinstance(args, dict)
        and (category is None or isinstance(category, str))
    ):
        raise ValueError(f"{where}: a step is not a step")
    pairs = cast(dict[object, object], args)
    if not all(isinstance(k, str) and isinstance(a, str) for k, a in pairs.items()):
        raise ValueError(f"{where}: a step's args do not map names to strings")
    return Step(tool, cast(dict[str, str], dict(pairs)), category)
