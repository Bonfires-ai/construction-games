"""Grammar versions: which forms a grammar holds beyond its seed and the status of each, and the directory that keeps
them.

A ``GrammarVersion`` grows from one seed (``seed_hash``: ``seed.build.grammar_hash(seed)``) and records each form mined
since in one of three tuples: ``trial`` (taught; a fill read through one is provisional), ``live`` (taught; its fills
count) and ``withdrawn`` (not taught). A status is this project's record, not a kernel status: a trial form is taught
and confirmed like any other, so it reads for everyone.

Order and identity. In a version a form is identified by its ``text``: no text is in two tuples, or twice in one;
``extend`` compares a new form by its kernel ``skeleton``, as the build does. Every tuple keeps the order in which its
forms arrived. ``extend`` appends new forms to ``trial``; ``promote`` and ``drop_refused`` append the forms they move to
the end of ``live`` or ``withdrawn``, in their trial order, so a parent's live forms are the start of its child's and
are taught in the same order. ``version_hash`` depends on that order.

* ``root(seed)``: the version with no parent and no forms.
* ``extend(v, seed, forms)``: a child with the acceptable forms appended to ``trial`` (``v`` itself when none is), and
  the refused ones with a fixed reason: ``ALREADY_KNOWN`` (one form, to the kernel, with a seed, trial or live form or
  an earlier accepted candidate), ``WITHDRAWN_EARLIER`` (a withdrawn form does not come back, even with its slots
  renamed) or ``MALFORMED`` (it adds a structural problem). So a version ``extend`` made always builds.
* ``promote(v, standing, names)``: each trial form is judged over all its names together (summed grade counts, the
  union of the persons), with the ledger's one rule (``grade.failing_counts``, ``grade.ready_counts``): withdrawn when
  failing, else live when ready, else it stays on trial. Live, withdrawn and seed forms are never touched. ``v`` itself
  when nothing moved. ``standing_names`` gives ``names``.
* ``build_version(seed, v, engine)``: the grammar that teaches the seed's forms, then the live ones, then the trial
  ones (a trial form never comes before a live one in teaching order); its hash is the version's, so every receipt
  names the version, and its ``trial`` holds the spec ids of the forms on trial. ``SeedError`` for another seed, and
  (with a fixed sentence) for structural problems. Like every grammar it is valid until another grammar is built on
  ``engine`` (building a child after its parent makes the parent's grammar stale: ``build.build_grammar``).
* ``drop_refused(v, grammar)``: a trial form the kernel examined and refused at build time (not in ``grammar.forms``,
  its reason the kernel's problems) is withdrawn, so it cannot stay on trial forever. A form the kernel raised on
  while teaching it (a reason beginning with ``build.KERNEL_RAISED``), or missing with no reason, means the build did
  not finish: ``SeedError`` and nothing withdrawn, since a fault is never a verdict on a form. A live form the kernel
  refuses is a fault too (``SeedError``).

The directory. ``Versions(dir)`` keeps one file per version, ``<hash>.json``, and ``HEAD``, which holds the head's
hash. Each is written atomically (a temporary file in the same directory, flushed and fsynced, renamed, then the
directory fsynced), the version file before ``HEAD``. History is linear: a version is saved only as a child of the head
that keeps it (the parent's live and withdrawn forms start the child's, every form of the parent is in the child, the
seed is the same). No version file is ever rewritten or removed, and nothing is written outside ``dir``. In real use
``dir`` is under the git-ignored ``data/interview/``, because a trial form can hold an interviewee's words; for the
same reason an error names a version by its hash and never quotes a form, and a refusal's reason is a fixed sentence.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import cast

from memory_kernel.runtime.constructions import spec_id
from memory_kernel.runtime.engine import RuntimeEngine

from construction_games.interview.grade import (
    GRADES,
    Grade,
    Standing,
    failing_counts,
    ready_counts,
)
from construction_games.seed.build import (
    DEFAULT,
    KERNEL_RAISED,
    ArgumentFile,
    Grammar,
    build_grammar,
    grammar_hash,
)
from construction_games.seed.model import (
    Form,
    Seed,
    Step,
    skeleton,
    structural_problems,
)
from construction_games.seed.texts import SeedError

#: the file in a versions directory that names the head
HEAD = "HEAD"
#: what a version's hash looks like, and so the name of its file
_HASH = re.compile(r"[0-9a-f]{64}")
_STATUSES = ("trial", "live", "withdrawn")
_FIELDS = frozenset({"hash", "parent", "seed_hash", *_STATUSES})
_FORM_FIELDS = frozenset({"text", "steps", "answers"})
_STEP_FIELDS = frozenset({"tool", "args", "category"})
#: why ``extend`` refused a form: fixed sentences that quote nothing from it
ALREADY_KNOWN = "already known"
WITHDRAWN_EARLIER = "withdrawn earlier"
MALFORMED = "malformed"
#: why ``build_version`` and ``drop_refused`` stop: fixed sentences that quote no form (``build_grammar``'s own
#: message quotes forms, and a trial form can hold an interviewee's words)
UNBUILDABLE = "cannot be built with its seed: a form of it has structural problems"
LIVE_REFUSED = "a live form is no longer accepted by the kernel"
BUILD_UNFINISHED = (
    "the build did not finish: the kernel raised while teaching a form; build again"
)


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


def _check_seed(seed: Seed, v: GrammarVersion) -> None:
    if grammar_hash(seed) != v.seed_hash:
        raise SeedError(f"version {v.hash} grows from another seed than the one given")


def _adds_problems(seed: Seed, taught: tuple[Form, ...], candidate: Form) -> bool:
    """Whether ``structural_problems`` over the seed's forms, ``taught`` and ``candidate`` reports a problem that the
    same check without ``candidate`` does not."""
    without = Counter(structural_problems(replace(seed, forms=(*seed.forms, *taught))))
    found = Counter(
        structural_problems(replace(seed, forms=(*seed.forms, *taught, candidate)))
    )
    return bool(found - without)


def extend(
    v: GrammarVersion, seed: Seed, forms: Iterable[Form]
) -> tuple[GrammarVersion, tuple[tuple[Form, str], ...]]:
    """A child of ``v`` with the acceptable ``forms`` appended to ``trial`` (``v`` itself when none is), and the forms
    refused, each with its reason. Candidates are judged in the order given, by their kernel ``skeleton``: one equal to
    a seed form's, a trial or live form's, or an earlier accepted candidate's of this call is ``ALREADY_KNOWN`` (a
    refused candidate holds nothing); one equal to a withdrawn form's is ``WITHDRAWN_EARLIER``; one that adds a
    structural problem to the seed's forms, the live and trial forms and the candidates accepted so far is
    ``MALFORMED``. So the build of the child never fails for a structural reason. ``SeedError`` when ``seed`` is not
    the seed ``v`` grows from."""
    _check_seed(seed, v)
    known = {skeleton(form.text) for form in (*seed.forms, *v.trial, *v.live)}
    gone = {skeleton(form.text) for form in v.withdrawn}
    accepted: list[Form] = []
    refused: list[tuple[Form, str]] = []
    for form in forms:
        shape = skeleton(form.text)
        reason: str | None = None
        if shape in known:
            reason = ALREADY_KNOWN
        elif shape in gone:
            reason = WITHDRAWN_EARLIER
        elif _adds_problems(seed, (*v.live, *v.trial, *accepted), form):
            reason = MALFORMED
        if reason is None:
            known.add(shape)  # only an accepted candidate is known
            accepted.append(form)
        else:
            refused.append((form, reason))
    if not accepted:
        return v, tuple(refused)
    child = _version(v.hash, v.seed_hash, (*v.trial, *accepted), v.live, v.withdrawn)
    return child, tuple(refused)


def drop_refused(v: GrammarVersion, grammar: Grammar) -> GrammarVersion:
    """A child of ``v`` with every trial form the kernel examined and refused in ``grammar`` (its text is not a key of
    ``grammar.forms``, and its reasons in ``grammar.refused`` are the kernel's problems) moved to the end of
    ``withdrawn``, in trial order; ``v`` itself when there is none. Live forms never move.

    ``ValueError`` when ``grammar`` is not this version's build (``grammar.hash != v.hash``). ``SeedError``, with
    nothing withdrawn, when a trial or live form missing from ``grammar.forms`` has a reason that begins with
    ``build.KERNEL_RAISED`` or no entry in ``grammar.refused`` (``BUILD_UNFINISHED``: a fault is something to stop on
    and build again after, never a verdict on a form), and when a live form the kernel examined is refused
    (``LIVE_REFUSED``: a live form the kernel no longer accepts is a fault to stop on)."""
    if grammar.hash != v.hash:
        raise ValueError(f"the grammar is not the build of version {v.hash}")
    reasons: dict[str, list[str]] = {}
    for text, reason in grammar.refused:
        reasons.setdefault(text, []).append(reason)
    for form in (*v.trial, *v.live):
        if form.text in grammar.forms:
            continue
        found = reasons.get(form.text, [])
        if not found or any(reason.startswith(KERNEL_RAISED) for reason in found):
            raise SeedError(f"version {v.hash}: {BUILD_UNFINISHED}")
    if any(form.text not in grammar.forms for form in v.live):
        raise SeedError(f"version {v.hash}: {LIVE_REFUSED}")
    dropped = [form for form in v.trial if form.text not in grammar.forms]
    if not dropped:
        return v
    kept = [form for form in v.trial if form.text in grammar.forms]
    return _version(v.hash, v.seed_hash, kept, v.live, (*v.withdrawn, *dropped))


def promote(
    v: GrammarVersion, standing: Standing, names: Mapping[str, tuple[str, ...]]
) -> GrammarVersion:
    """A child of ``v`` in which each trial form is judged over all its names together (``names``: form text to the
    construction names that stand for it in the ledger): the four grade counts summed over them and the union of the
    persons who said yes. Withdrawn when ``failing_counts`` holds for the sums, else live when ``ready_counts`` holds,
    else it stays on trial (so does a form with no names). A moved form is appended to its new tuple. Only trial forms
    move. ``v`` itself when nothing moved."""
    trial: list[Form] = []
    live, withdrawn = list(v.live), list(v.withdrawn)
    for form in v.trial:
        # a name given twice counts once
        held = tuple(dict.fromkeys(names.get(form.text, ())))
        tallies = [standing.tally(name) for name in held]
        counts: dict[Grade, int] = {
            grade: sum(tally[grade] for tally in tallies) for grade in GRADES
        }
        people = {person for name in held for person in standing.people(name)}
        if failing_counts(counts):
            withdrawn.append(form)
        elif ready_counts(counts, people):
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


def build_version(
    seed: Seed,
    v: GrammarVersion,
    engine: RuntimeEngine,
    *,
    argument: ArgumentFile = DEFAULT,
) -> Grammar:
    """The grammar of ``v`` on ``engine``: ``build_grammar`` with the live forms, then the trial forms, after the
    seed's, and the argument grammar file ``argument`` installed first (``build.DEFAULT``: the shipped one; None:
    none); its ``hash`` is ``v.hash`` (which covers the forms alone) and its ``trial`` the spec ids the trial forms were
    taught as. ``SeedError``, before the engine is touched, when ``seed`` is not the seed ``v`` grows from, and when the
    build finds structural problems (a version ``extend`` made never has them): then with the fixed sentence
    ``UNBUILDABLE``, carrying no trace of the build's own message, which quotes forms."""
    _check_seed(seed, v)
    built: Grammar | None = None
    try:
        built = build_grammar(
            seed, engine, trial=(*v.live, *v.trial), argument=argument
        )
    except SeedError:
        pass  # raised below, outside this block, so the build's error is neither cause nor context
    if built is None:
        raise SeedError(f"version {v.hash} {UNBUILDABLE}") from None
    grammar = built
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


def _keeps(parent: GrammarVersion, child: GrammarVersion) -> None:
    """``ValueError`` unless ``child`` keeps ``parent``: the parent's live forms start the child's, so do its withdrawn
    forms, every form of the parent is somewhere in the child, and the seed is the same."""
    if child.seed_hash != parent.seed_hash:
        raise ValueError(
            f"version {child.hash} grows from another seed than its parent {parent.hash}"
        )
    kept = (
        child.live[: len(parent.live)] == parent.live
        and child.withdrawn[: len(parent.withdrawn)] == parent.withdrawn
        and set(_texts(parent)) <= set(_texts(child))
    )
    if not kept:
        raise ValueError(
            f"version {child.hash} does not keep the forms of its parent {parent.hash}"
        )


class Versions:
    """The versions directory ``dir`` (see the module docstring). Reading never writes; a missing directory holds no
    version."""

    def __init__(self, dir: Path) -> None:
        self._dir: Path = Path(dir)

    def save(self, v: GrammarVersion) -> None:
        """Write ``v`` and make it the head. ``ValueError`` when ``v.hash`` is not the hash of its fields, a form is in
        it twice, the directory's head is broken, ``v`` is not a child of the head (``v.parent`` must be the head's
        hash, or None when there is no head), or it does not keep its parent (``_keeps``). Saving the head again does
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
        if head is not None:
            _keeps(head, v)
        self._dir.mkdir(parents=True, exist_ok=True)
        path = self._file(v.hash)
        if path.exists():
            # Kept, never rewritten: ``load`` proves the file parses and hashes to its name, and ``v`` hashes to the
            # same name (``_check``), so the file holds ``v``. A file that does not load raises here.
            _ = self.load(v.hash)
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
    # the rename itself is durable only once the directory is: so HEAD can never outlive the version file it names
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


#: the same atomic write for the category store (``analysis.categories``), which keeps the disciplines of ``Versions``
write_atomically = _write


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
