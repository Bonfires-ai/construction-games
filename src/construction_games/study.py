"""A study, between interview rounds: the analysis of the whole corpus, and how the study went.

    python -m construction_games.study analyse [--model ID] [--max-cost DOLLARS] [--picker model|jev]   # grow, code, build
    python -m construction_games.study report                 # how the study went

**Analyse** (``analyse``) reads every session the server logged under the data directory (``logs/<session>.jsonl``)
while no interview runs: it refuses while the engine's port (``chat.PORT``) is in use, which it is while the server is
up. A session an older version logged (a ``reflected`` event) is left out and counted. A session left open that holds
at least one answer is closed first, as the harness closes one at an ordinary end (``_close_left_open``; one line says
how many), so the person's words are analysed; one with no answer is still open, left out and counted. The analysis
covers the finished ones:

1. When it has nothing new to read (no finished session it has not covered, no event of a covered one after what it
   read: a member check, most often) and the last snapshot left no reading uncoded, it says so and leaves the snapshot
   as it is. When no session has finished, it writes a snapshot that covers none, and says so. Otherwise it runs at
   least one pass: the operator's running the command is what makes an analysis due, and a member check the last
   analysis has not read is something new, and so are readings left uncoded, readings with no argument kept (or one
   left unpicked: ``Snapshot.unargued``), readings whose argument was kept under another argument file than the one
   a build installs now, and pairs folded by another rule than the current one (``Snapshot.fold``,
   ``argument.read.FOLD``) unless the kept picks explain them and fold alike by the current one
   (``_argument_changed``: the analysis folds them again, asking nothing). When they do, only the rule's number is out
   of date: the snapshot is written again with ``fold`` set to the current rule and nothing else changed, and it
   stands. A snapshot of an older
   shape (one that does not read) stands for nothing read: replaced.
2. Passes of the batch (``growth.batch.run_batch``) over one log of the covered sessions (a scratch file under the data
   directory, removed after), each grown from the head of the saved versions (``versions/``: the seed's root saved
   first when there is none) and of the category store (``categories/``), each child saved, the version first, then
   its category set (``run_batch``'s docstring). It runs to saturation: until a pass adds no form and no category, or
   ``should_stop`` (the last two added no category). A pass can take many minutes (one model request per sentence
   the forms do not read, then the category grammars), so each says when it begins and, when it ends, what it sent,
   added, refused and failed (each failure's cause in fixed words: ``_reason``). A request a later pass of the same
   run makes again (its sentence still unread) is answered from the first reply, not sent again (``_Once``); one that
   failed fails again from memory, unsent (the next run asks it again). A request an earlier run answered is answered
   from the answers kept under the data directory (``answers.json``, ``roles.Answers``: the reply as received, parsed
   again; never a failed one), with nothing sent or tallied, and counts as a success below. A pass that sent requests
   when every request of the run so far has failed (a wrong model id, a bad key) is no saturation: the analysis stops
   there (``ModelFailed``), with no snapshot written; once a request of the run has succeeded, a pass whose requests
   all fail is an ordinary pass that added nothing. In each pass's category step the category pick comes first (``_Coder``, by the ``--picker``): a counted reading no category
   reads is picked, once, among its topic and state's categories (seed or grown so far) and "none of these"; one filed
   under a category is that category's and is never offered to the category proposer, which is offered only the
   readings picked "none of these" (a single text may make a category). Readings a pass's new forms make are picked in
   that pass's category step, before the proposer, by the same rule.
3. The final grammar is built and the covered sessions replayed under it. Each member check's correction no reading
   holds yet (``recap.corrections``) goes to the analyst (``roles.ModelNoter``): what it notes is
   held to an interviewer's bounds (a quote found word for word in the correction, not a bare yes or no, a reachable
   key with an ``about``) and logged on the session's own log as an ``agent_fill`` that names the correction's turn
   (``turn``), so the fold reads it against that turn whatever came after. The record of the member check is not
   moved: a correction only the analyst reads keeps its grade (``rejection``).
   Then, on that grammar while the engine holds it, each counted reading's argument (``_argue``, spec 2b at analysis,
   2d, 2e): every pair kept for the grammar's argument file whose reading still counts is folded into the grammar
   (``Grammar.entrench``); each counted reading with no argument kept under that file, or one left unpicked, is read
   through the statement root and kept (``argument.read.read_statement``: a question to the ``--picker`` only when the
   grammar has two readings to offer; two readings with the same words are read for their argument and asked once,
   each keeping its own ``Kept``), every one under the same scores; ``argument.json`` is saved (also when an engine
   failure or the cost limit stops the step: what was read is not read again); then, when a new pick was kept or the
   picks that count or the folded pairs changed since the last analysis, the new pairs are folded and each pick's
   statement is read once more, with no model call, for the figure "now" (else it is carried over). A kept argument
   whose reading no longer counts stays in the file and is in no figure and no pair. Two lines say how many statements
   it reads and what they got (counts only).
4. Every reading the table tallies gets its sentiment picked (``analysis.codes``, by the ``--picker``), and a reading
   the passes never met (an analyst's note) that no category reads gets its category pick too. Each pick is made once
   per reading and kept in ``codes.json`` (saved whatever stops the analysis). It says what it coded, the passes'
   category picks included (``_coding_line``: counts only).
5. The table is built with every fill categorised by the categories the final set holds (``categories.categorise``,
   each topic and state's category grammar built on the engine once every read is done, else the reading's code), and
   the snapshot written (``analysis.snapshot``): the findings, their ground, the grammar, the covered sessions with the
   last ``seq`` read of each, how many passes ran and what the last added, how much of what people said this grammar's
   forms and the interviewer read (``VersionRead``, after the earlier analyses' rows), and each counted reading with
   its words, category and sentiment.

**Report** (``report``) prints how the study went from the logs, the saved versions and the snapshot (below). Counts
and opaque ids only, never a word of an interview.

The model roles (``roles``) are behind ``--model``, an OpenRouter model id; the key is read from
``OPENROUTER_API_KEY``, checked before the engine starts and never printed. ``analyse`` needs it (one plain line
without it); there is no model-less mode (``roles.NoForms`` and the like are test doubles the tests inject into
``analyse``). Every path pins the parser model as ``chat.py`` does. Output lines hold counts, version hashes (cut to
12 characters) and fixed words; a fault is named by its type.
"""

from __future__ import annotations

import argparse
import logging
import os
import signal
import socket
import sys
import uuid
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NamedTuple, Protocol, cast

from memory_kernel.pipeline.llm import JevSender
from memory_kernel.runtime.engine import RuntimeEngine, RuntimeEngineError
from memory_kernel.runtime.grammar import GrammarError

from construction_games import argument as argument_grammar
from construction_games import roles
from construction_games.analysis.categories import (
    Categories,
    Category,
    CategoryProposer,
    CategorySet,
    categorise,
    category_base,
    seed_categories,
)
from construction_games.analysis.category_grammar import (
    CategoryReader,
    build_categories,
)
from construction_games.analysis.codes import (
    SENTIMENTS,
    Code,
    Coded,
    Picker,
    key,
    load_codes,
    options,
    pick_category,
    pick_sentiment,
    save_codes,
)
from construction_games.analysis.statements import counts
from construction_games.analysis.snapshot import (
    OLDER,
    SNAPSHOT,
    THICK,
    ArgumentSummary,
    Snapshot,
    VersionRead,
    load,
    make,
    places,
    spoken,
    write,
)
from construction_games.analysis.table import (
    Categorise,
    Place,
    cell_entries,
    sessions_of,
)
from construction_games.argument import read as argument_read
from construction_games.argument.outline import Clause, bare
from construction_games.growth.batch import (
    BatchError,
    BatchReport,
    GapProposer,
    run_batch,
    should_stop,
)
from construction_games.growth.replay import Replayed, cached, replay
from construction_games.growth.replay import sessions as logged
from construction_games.growth.versions import (
    GrammarVersion,
    Versions,
    build_version,
    root,
)
from construction_games.interview.chat import DATA_DIR as ENGINE_DATA
from construction_games.interview.chat import INTERVIEW_DIR
from construction_games.interview.chat import PORT as ENGINE_PORT
from construction_games.interview.harness import REPLY_WORDS
from construction_games.interview.kernel_shims import ENGINE_TIMEOUT_S
from construction_games.interview.log import Event, InputLog
from construction_games.interview.reader import EngineUnavailable, Reader
from construction_games.interview.recap import corrections, identity_of, showings
from construction_games.interview.schema import TOPICS
from construction_games.interview.state import (
    Fill,
    Identity,
    admit_agent_fill,
    closed,
    paired,
    records,
    squash,
)
from construction_games.seed.build import Grammar
from construction_games.seed.model import SEED_FILE, Seed, load_seed
from construction_games.seed.texts import SeedError
from construction_games.usage import CostLimit, ModelError, Tally, Used, figures

__all__ = ["THICK", "Analysis", "Noter", "analyse", "main", "report", "said"]

_log = logging.getLogger(__name__)

#: the faults that end an analysis with what it saved so far kept (``GrammarError``: the argument grammar file was
#: refused; the line names the type alone)
_FAULTS = (BatchError, EngineUnavailable, GrammarError, RuntimeEngineError, SeedError)


class Noter(Protocol):
    """The analyst: of a member check's correction no form read, the words that are the corrected line's reading (and
    a link's target), or None (``roles.ModelNoter``)."""

    def note(
        self, topic: str, state: str, about: str, replaced: str, correction: str
    ) -> tuple[str, str | None] | None: ...


@dataclass(frozen=True)
class Analysis:
    """What one ``analyse`` did: the finished sessions it covered and their people, the sessions it left out (still
    open; logged by an older version), each pass's report, the corrections by who reads them now (the grammar's forms,
    the analyst's note, none), and the snapshot it wrote (None when it had nothing new to read: ``standing`` is then
    the one that stands)."""

    covered: int
    people: int
    open: int
    older: int
    passes: tuple[BatchReport, ...] = ()
    corrections: tuple[int, int, int] = (0, 0, 0)
    snapshot: Snapshot | None = None
    standing: Snapshot | None = None


def _sessions(data_dir: Path) -> dict[str, tuple[Path, tuple[Event, ...]]]:
    """Every session logged under ``data_dir/logs``, by id: the file that holds it and its events in ``seq`` order."""
    found: dict[str, tuple[Path, tuple[Event, ...]]] = {}
    for path in sorted((data_dir / "logs").glob("*.jsonl")):
        for sid, events in logged(InputLog(path)).items():
            found[sid] = (path, events)
    return found


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _silent(line: str) -> None:
    del line


def analyse(
    data_dir: Path,
    seed: Seed,
    engine: RuntimeEngine,
    forms: GapProposer,
    grouper: CategoryProposer,
    noter: Noter,
    picker: Picker,
    model: str = "",
    say: Callable[[str], None] = _silent,
    tally: Tally | None = None,
    answers: roles.Answers | None = None,
) -> Analysis:
    """The analysis of the sessions under ``data_dir`` (see the module docstring) on ``engine``, which nothing else
    uses meanwhile, with the batch's proposers ``forms`` and ``grouper``, the analyst ``noter`` (``model`` names it on
    the notes it logs) and the ``picker`` that codes the readings; ``say`` is told, as it goes, what takes time (counts
    only). It touches no engine when it has nothing new to read. ``ModelFailed`` when every model call of a pass
    failed: no snapshot is written. ``tally`` counts the run's requests (``usage.Tally``); ``usage.CostLimit`` from it
    ends the analysis the same way (the codes made so far are kept). ``answers`` are the proposers' answers kept
    across runs (``roles.Answers``, the ones ``forms`` and ``grouper`` were given), for ``_grow`` to count."""
    tally = tally if tally is not None else Tally()
    held = _sessions(data_dir)
    older = {
        sid
        for sid, (_, events) in held.items()
        if any(e.kind == "reflected" for e in events)
    }
    left = _close_left_open(held, older)
    if left:
        say(
            f"{_plural(left, 'session left open with an answer was', 'sessions left open with an answer were')} "
            + f"closed, so this analysis reads {'it' if left == 1 else 'them'}."
        )
        held = _sessions(data_dir)
    finished = {
        sid: held[sid] for sid in held if sid not in older and closed(held[sid][1])
    }
    counted = Analysis(
        covered=len(finished),
        people=len({events[0].person for _, events in finished.values()}),
        open=len(held) - len(older) - len(finished),
        older=len(older),
    )
    try:
        previous = load(data_dir)
    except (
        ValueError
    ):  # an older shape (or a broken file): it stands for nothing read, and is replaced
        previous = None
    versions = Versions(data_dir / "versions")
    store = Categories(data_dir / "categories")
    if not finished:
        head = versions.head() or root(seed)
        nothing = make({}, lambda fill, topic: None, seed, category_base(store, seed), made=_now(), grammar=head.hash)  # fmt: skip
        _ = write(nothing, data_dir)
        return replace(counted, snapshot=nothing)
    read_before = previous.sessions if previous is not None else {}
    new = [
        sid
        for sid, (_, events) in finished.items()
        if sid not in read_before or events[-1].seq > read_before[sid]
    ]
    if not new and not (
        previous is not None
        and (
            previous.uncoded
            or previous.unargued
            or _argument_changed(previous, data_dir)
        )
    ):
        if previous is not None and previous.fold != argument_read.FOLD:
            # the kept picks fold now as they did (``_argument_changed``): only the rule's number is brought up to date
            previous = replace(previous, fold=argument_read.FOLD)
            _ = write(previous, data_dir)
        return replace(counted, standing=previous)
    codes = load_codes(data_dir)
    coder = _Coder(codes, picker, seed, say)
    try:  # the codes made so far are kept, whatever stops the analysis
        head, reports = _grow(
            data_dir,
            finished,
            seed,
            engine,
            versions,
            store,
            forms,
            grouper,
            say,
            tally,
            coder,
            answers,
        )
        grammar = build_version(seed, head, engine)
        replays, notes = _read(finished, grammar, noter, model)
        argued = _argue(
            _spoken(replays), grammar, picker, data_dir, previous, say, tally
        )
        categories = category_base(store, seed)
        say("Categorising every reading with the category grammars: this takes a few minutes.")  # fmt: skip
        spent = tally.total()
        categorised, felt, made_codes = _categorised(
            replays, grammar, categories, engine, seed, picker, codes, coder.made, say
        )
    finally:
        save_codes(data_dir, codes)
    say(_coding_line(made_codes, tally.total().minus(spent)))
    made = _now()
    snapshot = make(
        sessions_of(replays),
        categorised,
        seed,
        categories,
        made=made,
        grammar=head.hash,
        covered={sid: found.events[-1].seq for sid, found in replays.items()},
        passes=len(reports),
        added=(reports[-1].new_forms, reports[-1].new_categories),
        read=(
            *(previous.read if previous is not None else ()),
            _version_read(head, made, replays),
        ),
        sentiment=felt,
        uncoded=made_codes.failed,
        argue=argued.outline,
        argument=argued.summary,
        unargued=argued.unargued,
        choices=argued.choices,
        fold=argument_read.FOLD,  # the rule ``_argue`` folded ``choices`` by
    )
    _ = write(snapshot, data_dir)
    return replace(counted, passes=tuple(reports), corrections=notes, snapshot=snapshot)


def _argument_changed(previous: Snapshot, data_dir: Path) -> bool:
    """Whether ``previous``'s readings were argued under another argument file than the one a build installs now (the
    shipped one): each of its readings then lacks its argument; or its pairs were folded by another rule than the
    current one (``Snapshot.fold``) and cannot be taken for the current rule's: ``previous.fold`` is no rule
    (``argument.read.FOLDS``); or the picks kept under ``data_dir`` for that file do not explain its pairs (each pair,
    as a multiset, a pair of some kept pick's by ``previous.fold``: the picks that counted are some of those kept, so
    no replay is needed; a missing or torn ``argument.json``, or no pick kept under the file, explains none); or some
    kept pick folds otherwise by the current rule (its pairs by ``previous.fold`` are not its pairs by
    ``argument.read.FOLD``). Never for a snapshot with no reading, nor one with no pair folded (no counted pick has a
    pair to fold otherwise). The pairs themselves are folded again in ``_argue``."""
    if not previous.readings:
        return False
    shipped = argument_grammar.load()
    held = previous.argument.sha256 if previous.argument is not None else None
    if held != shipped.sha256:
        return True
    if not previous.choices or previous.fold == argument_read.FOLD:
        return False
    if previous.fold not in argument_read.FOLDS:
        return True
    families = argument_grammar.families(shipped.rows)
    picks = [
        k
        for k in argument_read.load(data_dir).values()
        if k.grammar == shipped.sha256 and k.how == "picked"
    ]
    given = Counter(
        pair for k in picks for pair in argument_read.folded(k, families, previous.fold)
    )
    if not Counter(previous.choices) <= given:  # pairs no kept pick explains
        return True
    return any(
        argument_read.folded(k, families, previous.fold)
        != argument_read.folded(k, families)
        for k in picks
    )


def _close_left_open(
    held: Mapping[str, tuple[Path, tuple[Event, ...]]], older: Iterable[str]
) -> int:
    """Close each session of ``held`` (but the ``older`` ones) that holds at least one answer and no close, as the
    harness closes one at an ordinary end: a ``closed`` event on its log with the next ``seq`` and the grammar of the
    session's last event that names one (the reader it was asked under). The server and the analysis never run at once
    (one engine), so no live interview is cut. How many were closed."""
    skipped = set(older)
    count = 0
    for sid, (path, events) in held.items():
        if (
            sid in skipped
            or closed(events)
            or not any(e.kind == "said" for e in events)
        ):
            continue
        grammar = next((e.grammar for e in reversed(events) if e.grammar), None)
        first = events[0]
        end = Event("closed", sid, first.person, first.topic, events[-1].seq + 1, grammar=grammar)  # fmt: skip
        InputLog(path).append(end)
        count += 1
    return count


class ModelFailed(RuntimeError):
    """Every request of one pass to the proposers failed, and no request of the run had succeeded before it (a wrong
    model id, a bad key, an outage): that is no saturation. Nothing of that pass is kept and no snapshot is written. A
    fixed message of counts."""

    def __init__(self, passno: int, calls: int) -> None:
        super().__init__(f"every model call of pass {passno} failed ({calls} calls)")
        self.passno: int = passno
        self.calls: int = calls


class _Once:
    """A proposer each distinct request reaches once in a run: a later pass that makes the same request again (a
    sentence its forms still do not read, a group still uncategorised) gets the first reply, and a request that raised
    raises again, from memory, without being sent (the next run asks it again). It counts the requests sent on, those
    answered from earlier in the run, and those sent that raised; ``why`` counts every failure met (sent or
    remembered) by its cause (``_reason``)."""

    def __init__(self, inner: object) -> None:
        self._inner: Any = inner
        self._kept: dict[object, object] = {}
        self._failed: dict[object, tuple[Exception, str]] = {}
        self.sent: int = 0
        self.remembered: int = 0
        self.failed: int = 0
        self.why: Counter[str] = Counter()

    def propose(self, *given: Any, **named: Any) -> Any:
        key = (given, tuple(sorted(named.items())))
        if key in self._failed:
            self.remembered += 1
            error, reason = self._failed[key]
            self.why[reason] += 1
            raise error
        if key in self._kept:
            self.remembered += 1
            return self._kept[key]
        self.sent += 1
        try:
            found = cast(object, self._inner.propose(*given, **named))
        except Exception as exc:
            self.failed += 1
            self._failed[key] = (exc, _reason(exc))
            self.why[self._failed[key][1]] += 1
            raise
        self._kept[key] = found
        return found

    def counts(self) -> tuple[int, int, int]:
        return self.sent, self.remembered, self.failed


def _reason(exc: Exception) -> str:
    """The cause a proposer's request raised ``exc``, in fixed words: a model error's fixed message (the reply cut off
    by the output limit, no JSON in it, a refusal, a field malformed: ``usage.ModelError`` messages never hold a reply's
    words), else the exception's class name."""
    return str(exc) if isinstance(exc, ModelError) else type(exc).__name__


def _grow(
    data_dir: Path,
    finished: Mapping[str, tuple[Path, tuple[Event, ...]]],
    seed: Seed,
    engine: RuntimeEngine,
    versions: Versions,
    store: Categories,
    forms: GapProposer,
    grouper: CategoryProposer,
    say: Callable[[str], None] = _silent,
    tally: Tally | None = None,
    coded: _Coder | None = None,
    answers: roles.Answers | None = None,
) -> tuple[GrammarVersion, list[BatchReport]]:
    """Passes of the batch over the ``finished`` sessions until one adds no form and no category, or ``should_stop``;
    each child saved, the version first, then its category set (the stores' roots first when they are empty). Each
    proposer reaches a distinct request once in the run (``_Once``: a failed one is not sent again). Each pass says
    when it begins and what it did (``say``: counts only). ``ModelFailed`` when a pass sent requests to the proposers
    and every request of the run so far has failed (a wrong key or model id), before anything of it is saved; once one
    has succeeded, a pass whose requests all fail is an ordinary pass that added nothing. ``tally`` is what the run's
    requests are counted in (a pass says what its own used; ``CostLimit`` from it abandons the pass in hand, nothing of
    it saved). ``coded`` (the category pick, ``_Coder``) goes to each batch, so a reading coded to a category is not
    offered to the category proposer; it says when a pass's picks begin and what they filed. ``answers`` are the
    answers the proposers keep across runs (``roles.Answers``, given to them too): a request answered from them was
    not sent, and counts as a success for ``ModelFailed``; a pass says how many it remembered. The final head and the
    passes' reports."""
    tally = tally if tally is not None else Tally()
    head = versions.head()
    if head is None:
        head = root(seed)
        versions.save(head)
    if store.head() is None:
        store.save(seed_categories(seed))
    once_forms, once_groups = _Once(forms), _Once(grouper)
    log = InputLog(data_dir / f".analysis-{uuid.uuid4().hex}.jsonl")
    reports: list[BatchReport] = []
    try:
        log.extend([event for _, events in finished.values() for event in events])
        while True:
            passno = len(reports) + 1
            say(
                f"Pass {passno} begins over {_plural(len(finished), 'finished session', 'finished sessions')}; "
                + "a pass builds the category grammars, which takes a few minutes."
            )
            before = (once_forms.counts(), once_groups.counts())
            why_before = once_forms.why + once_groups.why
            recalled = (
                answers.recalled.copy() if answers is not None else Counter[str]()
            )
            spent = tally.total()
            if coded is not None:
                coded.start(passno)
            child, report, grown = run_batch(
                log, head, seed, once_forms, engine, store, once_groups, coded
            )
            (sent, remembered, _), (groups, kept, _) = (
                tuple(now - then for now, then in zip(after, earlier, strict=True))
                for after, earlier in zip(
                    (once_forms.counts(), once_groups.counts()), before, strict=True
                )
            )
            # a request answered from an earlier run reached the proposer and never fails, but was not sent
            stored = (
                (answers.recalled - recalled) if answers is not None else Counter[str]()
            )
            sent, groups = sent - stored["forms"], groups - stored["categories"]
            run_sent = once_forms.sent + once_groups.sent
            if sent + groups and once_forms.failed + once_groups.failed == run_sent:
                raise ModelFailed(passno, sent + groups)
            versions.save(child)
            store.save(grown)
            head = child
            reports.append(report)
            picked = coded.done(passno) if coded is not None else None
            if picked is not None:
                say(picked)
            say(
                _pass_line(
                    passno,
                    report,
                    sent,
                    groups,
                    remembered + kept,
                    tally.total().minus(spent),
                    once_forms.why + once_groups.why - why_before,
                    stored.total(),
                )
            )
            if (report.new_forms, report.new_categories) == (0, 0) or should_stop(
                reports
            ):
                return head, reports
    finally:
        log.path.unlink(missing_ok=True)


def _pass_line(
    passno: int,
    report: BatchReport,
    sentences: int,
    groups: int,
    remembered: int,
    used: Used,
    why: Counter[str] | None = None,
    stored: int = 0,
) -> str:
    """What a pass did, said when it ends: what it sent to the proposers, what it answered from earlier in the run and
    what it remembered from earlier runs (``stored``), what it added, the forms and the categories it refused (each by
    fixed reason) and what failed (with each cause in fixed words: ``why``, ``_reason``), and what its requests used
    (``used``: requests, tokens in and out, dollars). Counts and a version hash only."""
    refused = (
        "; ".join(f"{why} {n}" for why, n in sorted(report.refused.items())) or "none"
    )
    groups_refused = f"{sum(report.category_refused.values())}"
    if report.category_refused:
        reasons = ", ".join(f"{r} {n}" for r, n in sorted(report.category_refused.items()))  # fmt: skip
        groups_refused += f" ({reasons})"
    failed = f"{report.proposer_errors + report.category_errors}"
    reasons = "; ".join(f"{r} {n}" for r, n in sorted((why or Counter()).items()) if n)
    if reasons:
        failed += f" ({reasons})"
    return (
        f"Pass {passno} done, version {report.version[:12]}: {_plural(sentences, 'sentence', 'sentences')} and "
        f"{_plural(groups, 'group', 'groups')} sent to the proposers, {remembered} more answered from earlier in "
        f"this run, {stored} remembered from earlier runs; {_plural(report.new_forms, 'new form', 'new forms')} and "
        f"{_plural(report.new_categories, 'new category', 'new categories')}; refused: {refused}; "
        f"category refused: {groups_refused}; failed: {failed}; this pass used {figures(used)}."
    )


def _read(
    finished: Mapping[str, tuple[Path, tuple[Event, ...]]],
    grammar: Grammar,
    noter: Noter,
    model: str,
) -> tuple[dict[str, Replayed], tuple[int, int, int]]:
    """Every finished session replayed under ``grammar``, after the analyst's notes of the corrections no reading held
    are logged (each on its session's own log), and the corrections by who reads them now: the forms, a note, none."""
    reader = grammar.reader()
    try:
        read = cached(reader.read)
        replays: dict[str, Replayed] = {}
        for sid, (path, events) in finished.items():
            found = replay(events, read)
            notes = [
                note
                for asked, turn, held in corrections(found.events, found.state)
                if not held
                for note in [_note(found, asked, turn, noter, model)]
                if note is not None
            ]
            if notes:
                log = InputLog(path)
                after = found.events[-1].seq + 1
                log.extend(
                    [replace(note, seq=after + at) for at, note in enumerate(notes)]
                )
                found = replay(log.events(sid), read)
            replays[sid] = found
    finally:
        reader.close()
    return replays, _readers(replays)


def _note(
    found: Replayed, asked: Event, turn: Event, noter: Noter, model: str
) -> Event | None:
    """The analyst's note of the correction ``turn`` (answering ``asked``, the corrected line's place), held to the
    bounds of an interviewer's note, or None: none given, refused, or the analyst failed (logged by its type)."""
    state, about, text = asked.state or "", asked.about or "", turn.text or ""
    try:
        given = noter.note(found.state.topic, state, about, asked.text or "", text)
    except Exception as exc:  # a model's failure leaves the correction unread
        _log.warning(
            "analyse: the analyst failed (%s); a correction stays unread",
            type(exc).__name__,
        )
        return None
    if given is None:
        return None
    quote, to = given
    start = text.find(quote) if quote else -1
    if start < 0 or "".join(ch for ch in quote.lower() if ch.isalnum()) in REPLY_WORDS:
        return None
    span = (start, start + len(quote))
    if admit_agent_fill(found.state, turn, state, about, span) is not None:
        return None
    if state != "meaning" and not squash(about):
        return None
    return Event(
        "agent_fill",
        turn.session,
        turn.person,
        turn.topic,
        0,  # numbered when logged
        state=state,
        about=about,
        span=span,
        model=model or None,
        to=to if state == "link" else None,
        turn=turn.seq,
    )


def _readers(replays: Mapping[str, Replayed]) -> tuple[int, int, int]:
    """The corrections of every member check, by who reads them now: a form's reading from the correction's turn at
    its place, else a note of it, else none."""
    forms = notes = unread = 0
    for found in replays.values():
        for asked, turn, held in corrections(found.events, found.state):
            topic = found.state.topic
            place = (
                asked.state or "",
                topic if asked.state == "meaning" else squash(asked.about or ""),
            )
            sources = {
                f.source
                for f in found.state.fills.get(place, [])
                if f.turn == turn.seq and f.status in ("proposed", "confirmed")
            }
            if not held:
                unread += 1
            elif "construction" in sources:
                forms += 1
            else:
                notes += 1
    return forms, notes, unread


class Argued(NamedTuple):
    """What ``_argue`` kept and measured: every argument kept (``argument.json``, entries whose reading no longer
    counts included), the summary over the readings that count (None with no argument file), how many of those have
    no argument kept under the file or one left unpicked, and the pairs folded for the file (the kept picks that count,
    this run's new ones included)."""

    kept: dict[str, argument_read.Kept]
    summary: ArgumentSummary | None
    unargued: int
    choices: tuple[tuple[str, str], ...]

    def outline(self, at: str) -> Clause | None:
        """The outline kept for the reading whose codes key is ``at`` under the summary's file, or None."""
        held = self.kept.get(at)
        if self.summary is None or held is None or held.grammar != self.summary.sha256:
            return None
        return held.outline


def _spoken(replays: Mapping[str, Replayed]) -> dict[str, str]:
    """Each counted reading of ``replays`` (``snapshot.spoken``: the selection the codes use), by its codes key
    (``codes.key``): its words, as the person wrote them."""
    return {
        key(sid, fill): words for sid, _, _, fill, words in spoken(sessions_of(replays))
    }


def _argue(
    statements: Mapping[str, str],
    grammar: Grammar,
    picker: Picker,
    data_dir: Path,
    previous: Snapshot | None = None,
    say: Callable[[str], None] = _silent,
    tally: Tally | None = None,
) -> Argued:
    """The argument of each counted reading (``statements``: its codes key -> its words), on ``grammar`` (the engine
    holds it), under its argument file (``Grammar.argument``; none: nothing is done, nothing is read) — see step 3 of
    the module docstring. Every pair is folded by ``argument.read``'s rule (``choices``, ``folded``: a construction
    the picked reading itself uses does not lose, nor one of a family it uses, the families being the installed file's,
    ``Grammar.argument_families``), the kept picks' and this run's new ones', so what the engine ends with is
    ``Argued.choices``. Read again: a reading with no argument kept under the file, or one left unpicked
    (``Kept.failed``, cut short or not); never one cut short and kept. Two readings with the same words are read for
    their argument, and asked, once in a run, each key keeping its own ``Kept`` (the re-read for "now" is per key). The scores do not move while the statements are read: the
    kept pairs are folded before, the new ones after. "Now" compares the outline of the menu's option that holds the
    grammar's first reading (``argument.read.first_outline``) with the kept outline (never the paths); a statement whose
    first reading the reader left out, or whose read again is cut short with no reading, is not first now. Raises what the reader raises (``EngineUnavailable``), what
    ``Grammar.entrench`` raises and what the picker lets out (``usage.CostLimit``), ``argument.json`` saved first.
    ``say``: counts only; ``tally``: what the picks used, said after."""
    sha = grammar.argument
    if sha is None:
        return Argued({}, None, 0, ())
    tally = tally if tally is not None else Tally()
    kept = argument_read.load(data_dir)
    counting = frozenset(statements)
    families = grammar.argument_families
    grammar.entrench(argument_read.choices(kept, counting, sha, families))
    todo = [
        at
        for at in statements
        if (held := kept.get(at)) is None or held.grammar != sha or held.failed
    ]
    if todo:
        say(f"Reading the argument of {_plural(len(todo), 'statement', 'statements')}.")  # fmt: skip
    spent = tally.total()
    new: list[argument_read.Kept] = []
    asked: dict[
        str, argument_read.Kept
    ] = {}  # one read, and one question, per wording in a run
    reader = grammar.reader()
    try:
        try:
            for at in todo:
                words = statements[at]
                if words not in asked:
                    asked[words] = argument_read.read_statement(
                        reader, words, picker, sha
                    )
                kept[at] = asked[words]
                new.append(kept[at])
        finally:
            if todo:
                argument_read.save(data_dir, kept)
        held = {at: kept[at] for at in statements if at in kept and kept[at].grammar == sha}  # fmt: skip
        picks = {at: k for at, k in held.items() if k.how == "picked"}
        folded = tuple(argument_read.choices(kept, counting, sha, families))
        fresh = [k for k in new if k.how == "picked"]
        when = (sum(1 for k in picks.values() if k.first), len(picks))
        last = previous.argument if previous is not None else None
        carried = (
            not fresh
            and previous is not None
            and last is not None
            and last.sha256 == sha
            and previous.choices == folded
            and last.first_when_read == when
            and last.first_now[1] == len(picks)
        )
        again = 0
        if carried and last is not None:
            now = last.first_now[0]
        else:
            grammar.entrench(
                pair for k in fresh for pair in argument_read.folded(k, families)
            )
            now = sum(
                1
                for at, k in picks.items()
                if _first_now(reader, statements[at], k.outline)
            )
            again = len(picks)
    finally:
        reader.close()
    summary = ArgumentSummary(
        name=grammar.argument_name or "",
        sha256=sha,
        read=len(held),
        plural=sum(1 for k in held.values() if k.offered > 0),
        picked=len(picks),
        unpicked=sum(1 for k in held.values() if k.failed),
        cut_short=sum(1 for k in held.values() if k.cut_short),
        first_when_read=when,
        first_now=(now, len(picks)),
    )
    if todo or again:
        say(
            f"Arguments read: {len(todo)}; {len(fresh)} picked, {sum(1 for k in new if k.failed)} left unpicked, "
            f"{sum(1 for k in new if k.cut_short)} cut short; {_plural(again, 'pick', 'picks')} read again for the figure now; this used "
            f"{figures(tally.total().minus(spent))}."
        )
    unargued = len(counting) - len(held) + summary.unpicked
    return Argued(kept, summary, unargued, folded)


def _first_now(reader: Reader, words: str, kept: Clause) -> bool:
    """Whether the grammar's first reading of ``words`` now (read again, the kept pairs folded) has the outline
    ``kept``, as the menu shows it (``argument.read.first_outline``: with the longer connective when one is read inside
    another): no reading (not cut short) is the bare statement; a first reading left out, or a read cut short with no
    reading, is not."""
    found = reader.argument(words)
    if found.first_left_out:
        return False
    if found.readings:
        return argument_read.first_outline(found.readings, words) == kept
    return not found.cut_short and bare(words) == kept


def _categorised(
    replays: Mapping[str, Replayed],
    grammar: Grammar,
    categories: CategorySet,
    engine: RuntimeEngine,
    seed: Seed,
    picker: Picker,
    codes: dict[str, Code],
    made: Coded | None = None,
    say: Callable[[str], None] = _silent,
) -> tuple[Categorise, Categorise, Coded]:
    """The table's categorise callable and the readings' sentiments, as lookups: each entry the table will categorise
    (``cell_entries``) categorised now, one topic and state's category grammar at a time (built only where the set
    holds phrasings), and coded by ``picker`` where ``codes`` lacks a pick of it: its category when none reads it and
    the passes did not pick one (a reading they never met: an analyst's note), then its sentiment. Each pick is kept in
    ``codes``, and a reading's category is the one read, else its code's (``categorise``'s last step). What was coded,
    as counts, added to ``made`` (the passes' category picks). ``say`` is told, before the picks, how many readings
    need a sentiment (the coding line says, after, what they got)."""
    entries: dict[Place, list[tuple[str, Fill]]] = {}
    for sid, session in sessions_of(replays).items():
        for place, fills in cell_entries({sid: session}).items():
            entries.setdefault(place, []).extend((sid, fill) for fill in fills)
    todo = sum(
        1
        for pairs in entries.values()
        for sid, fill in pairs
        if (c := codes.get(key(sid, fill))) is None or c.sentiment is None
    )
    if todo:
        say(f"Sentiment picks begin: {_plural(todo, 'reading', 'readings')}.")
    source = {c.id: c.source for c in categories.categories}
    found: dict[tuple[str, Fill], str | None] = {}
    felt: dict[tuple[str, Fill], str | None] = {}
    made = made if made is not None else Coded()
    for (topic, state), pairs in sorted(entries.items()):
        taught = [
            c
            for c in categories.categories
            if (c.topic, c.state) == (topic, state) and c.forms
        ]
        reader: CategoryReader | None = None
        if taught:
            built = build_categories(taught, engine)
            if built.refused:
                raise SeedError("a stored category is no longer taught by the kernel")
            reader = built.reader()
        try:
            read = [categorise(fill, topic, grammar, reader) for _, fill in pairs]
        finally:
            if reader is not None:
                reader.close()
        choices = options(categories.categories, seed, topic, state)
        for (sid, fill), category in zip(pairs, read, strict=True):
            at = key(sid, fill)
            held = codes.get(at)
            if held is None and category is None:
                held = pick_category(fill.text, topic, state, choices, picker)
                if held is not None:
                    codes[at] = held
                    _count_pick(made, held.category, source)
            elif held is None:  # a category reads it: no category pick
                held = codes[at] = Code(None, None)
            if held is not None and held.sentiment is None:
                sentiment = pick_sentiment(fill.text, topic, picker)
                if sentiment is not None:
                    held = codes[at] = replace(held, sentiment=sentiment)
                    made.sentiments[sentiment] += 1
            if held is None or held.sentiment is None:
                made.failed += 1
            found[(topic, fill)] = category or (held.category if held else None)
            felt[(topic, fill)] = held.sentiment if held else None
    return (
        lambda fill, topic: found.get((topic, fill)),
        lambda fill, topic: felt.get((topic, fill)),
        made,
    )


def _count_pick(made: Coded, category: str | None, source: Mapping[str, str]) -> None:
    """Count one category pick in ``made``: into a seed category, a grown one (by ``source``), or "none of these"."""
    picked = source.get(category or "")
    if picked is None:
        made.none += 1
    elif picked == "seed":
        made.seed += 1
    else:
        made.grown += 1


class _Coder:
    """The category pick in a growth pass's category step (``categories.CodedAs``): asked, for a reading no category
    reads, before the category proposer is offered it, it gives the category the reading is coded to. The first time,
    for a reading that counts (the table's selection), it picks it among the reading's group's categories and "none
    of these" (``analysis.codes.pick_category``) and keeps the pick in ``codes``, counted in ``made``: it is never made
    again, and a reading filed under a category is never offered to the proposer. A failed pick keeps nothing: the
    reading is offered, and picked again later in the run. Its sentiment is picked after the passes. Progress, counts
    only (``say``): when a pass's category step begins (``begin``) it says how many readings its picks are for, and
    ``done`` is what they filed."""

    def __init__(
        self,
        codes: dict[str, Code],
        picker: Picker,
        seed: Seed,
        say: Callable[[str], None] = _silent,
    ) -> None:
        self.codes: dict[str, Code] = codes
        self.picker: Picker = picker
        self.seed: Seed = seed
        self.made: Coded = Coded()
        self._say: Callable[[str], None] = say
        self._passno: int = 0
        self._pass: Coded = Coded()

    def start(self, passno: int) -> None:
        """Pass ``passno`` begins."""
        self._passno = passno
        self._pass = Coded()

    def begin(self, fills: Sequence[tuple[str, Fill]]) -> None:
        """The pass's category step begins, over ``fills`` (each with its session), which no category reads: says how
        many readings it will pick (those that count and have no code yet), when there are any."""
        todo = {key(sid, fill) for sid, fill in fills if counts(fill)} - set(self.codes)
        if todo:
            self._say(
                f"Pass {self._passno}: category picks begin: {_plural(len(todo), 'reading', 'readings')}."
            )

    def done(self, passno: int) -> str | None:
        """What the picks of the pass filed (None when it made none)."""
        p = self._pass
        tried = p.seed + p.grown + p.none + p.failed
        if not tried:
            return None
        return (
            f"Pass {passno} category picks done: {_plural(tried, 'reading', 'readings')} picked: {p.seed} filed under "
            f"a seed category, {p.grown} under a grown one, {p.none} none of these; {p.failed} failed."
        )

    def __call__(
        self, sid: str, fill: Fill, topic: str, held: Sequence[Category]
    ) -> str | None:
        at = key(sid, fill)
        if at not in self.codes and counts(fill):
            choices = options(held, self.seed, topic, fill.state)
            picked = pick_category(fill.text, topic, fill.state, choices, self.picker)
            if picked is None:
                self._pass.failed += 1
            else:
                self.codes[at] = picked
                source = {c.id: c.source for c in held}
                _count_pick(self.made, picked.category, source)
                _count_pick(self._pass, picked.category, source)
        found = self.codes.get(at)
        return found.category if found is not None else None


def _coding_line(made: Coded, used: Used) -> str:
    """What the coding did, said when it ends, its two tallies apart: the readings whose sentiment was picked this run,
    by sentiment; and this run's category picks (the passes' and those after them), by where they filed the reading (a
    seed category, a grown one, "none of these"); then the picks that failed and what the picks used. Counts only."""
    sentiments = ", ".join(f"{s} {made.sentiments[s]}" for s in SENTIMENTS)
    coded = sum(made.sentiments.values())
    return (
        f"Sentiment picked for {_plural(coded, 'reading', 'readings')}: {sentiments}; category picks: {made.seed} "
        f"seed, {made.grown} grown, {made.none} none of these; {_plural(made.failed, 'pick', 'picks')} failed; "
        f"this used {figures(used)}."
    )


def _version_read(
    head: GrammarVersion, made: str, replays: Mapping[str, Replayed]
) -> VersionRead:
    """How much of what people said ``head`` read over ``replays`` (``VersionRead``). An agent's entry from a turn after
    the session's close (a member check's correction) is the analyst's note; one from before, the interviewer's."""
    entries: list[
        tuple[Fill, bool]
    ] = []  # each entry not withdrawn, and whether its turn came after the close
    for found in replays.values():
        end = next((e.seq for e in found.events if e.kind == "closed"), None)
        entries += [
            (f, end is not None and f.turn > end)
            for f in found.entries()
            if f.status != "withdrawn"
        ]
    noted = [after for f, after in entries if f.source == "agent"]
    units = [
        unit
        for found in replays.values()
        for turn in found.turns
        for unit in turn.reads
        if not (unit.reply is not None and not unit.effects)
    ]
    return VersionRead(
        version=head.hash,
        made=made,
        sessions=len(replays),
        sentences=len(units),
        read=sum(1 for unit in units if not unit.unread),
        forms=sum(1 for f, _ in entries if f.source == "construction"),
        interviewer=noted.count(False),
        analyst=noted.count(True),
        member_check=sum(1 for f, _ in entries if f.source == "reply"),
    )


# -- what the command says ---------------------------------------------------------------------------------------------


def _plural(n: int, one: str, more: str) -> str:
    return f"{n} {one if n == 1 else more}"


def _when(made: str) -> str:
    """When an analysis was made (``Snapshot.made``), said plainly."""
    at = datetime.fromisoformat(made)
    return f"{at.day} {at:%B %Y at %H:%M} UTC"


def said(analysis: Analysis, data_dir: Path) -> list[str]:
    """What ``study analyse`` prints of ``analysis``: plain lines, counts and version hashes only."""
    out = [
        f"Read {_plural(analysis.covered, 'finished session', 'finished sessions')} of "
        f"{_plural(analysis.people, 'person', 'people')}."
    ]
    if analysis.open:
        out.append(
            f"{_plural(analysis.open, 'session is', 'sessions are')} still open: left for the next analysis."
        )
    if analysis.older:
        out.append(
            f"{_plural(analysis.older, 'session', 'sessions')} logged by an older version left out."
        )
    if analysis.snapshot is None:
        made = (
            f"the analysis made on {_when(analysis.standing.made)}"
            if analysis.standing
            else "the last analysis"
        )
        out.append(
            f"Nothing new since {made}: no session has finished and no member check was given since."
        )
        out.append("The snapshot stands as it was.")
        return out
    if not analysis.covered:
        out.append("Nothing to analyse yet: the snapshot says so.")
    if analysis.passes:  # each pass said what it did as it ended (``_pass_line``)
        last = analysis.passes[-1]
        if (last.new_forms, last.new_categories) == (0, 0):
            out.append(
                f"The grammar stopped finding anything new after {_plural(len(analysis.passes), 'pass', 'passes')}."
            )
        else:
            out.append(
                f"Growth stopped after {_plural(len(analysis.passes), 'pass', 'passes')}: the last two added no new "
                + "category."
            )
        forms, notes, unread = analysis.corrections
        out.append(
            f"Corrections: {forms} read by the grammar's forms, {notes} noted by the analyst, {unread} left unread."
        )
    snapshot = analysis.snapshot
    out.append(
        f"The analysis covers {_plural(snapshot.people, 'person', 'people')}: "
        f"{_plural(len(snapshot.findings), 'finding', 'findings')}. Saved in {data_dir / SNAPSHOT}, "
        f"made {_when(snapshot.made)}."
    )
    return out


# -- how the study went ------------------------------------------------------------------------------------------------


def report(data_dir: Path) -> list[str]:
    """How the study went, as ``study report`` prints it (counts, opaque ids and fixed words only):

    * people and sessions, from the logs (a session an older version logged left out, in one line);
    * the member check, from the records on the sessions: of the people with a finished session, who has looked over
      their view (at least one answered showing) and who has not; and of the lines put to them, how many were kept
      (left as they were), corrected (rejected with what they would say instead: a correction's turn) and rejected
      (with nothing instead);
    * the grammar: the head of the saved versions, its grown forms live, on trial and withdrawn, and how many versions
      were saved;
    * per grammar version an analysis read with (``Snapshot.read``, the earlier analyses' rows first), how much of what
      people said its forms read and how many of the readings were its forms', the interviewer's notes and a member
      check's: did it grow to read more;
    * whether the grammar stopped finding anything new (the last analysis's passes and what the last added);
    * every topic × state place, by how many people hold a reading there (``snapshot.places``, the counts the group
      page's map serves): thick (``THICK`` or more), thin (one) or empty;
    * per topic, the readings' sentiments and how many sit in seed categories, grown ones and none
      (``Snapshot.readings``);
    * how many categories the group's readings touched (the table's columns), of the seed's and of the grown;
    * the argument grammar (``Snapshot.argument``, when the analysis had one): how many statements have an argument,
      how many had more than one reading, how many were picked; of the picks, how many times the grammar's first reading
      was the one picked when they were read and is now; and, when not zero, how many were left unpicked or cut short.

    The last six come from the latest analysis (``analysis.snapshot``): computing them from the saved versions alone
    would need the engine, so the analysis measures them and keeps them."""
    held = _sessions(data_dir)
    older = {
        sid
        for sid, (_, events) in held.items()
        if any(e.kind == "reflected" for e in events)
    }
    sessions = {sid: events for sid, (_, events) in held.items() if sid not in older}
    done = {sid: events for sid, events in sessions.items() if closed(events)}
    people = {events[0].person for events in sessions.values()}
    finished_by = {events[0].person for events in done.values()}
    looked = {events[0].person for events in done.values() if showings(events)}
    out = [
        f"Sessions: {_plural(len(people), 'person', 'people')}; "
        f"{_plural(len(done), 'finished session', 'finished sessions')}, {len(sessions) - len(done)} still open."
    ]
    if older:
        out.append(
            f"Left out: {_plural(len(older), 'session', 'sessions')} logged by an older version."
        )
    left = len(finished_by - looked)
    out.append(
        f"Member check: {len(looked)} of the {_plural(len(finished_by), 'person', 'people')} with a finished session "
        f"{'has' if len(looked) == 1 else 'have'} looked over their view; {left} {'has' if left == 1 else 'have'} not."
    )
    kept, corrected, rejected = _lines_looked_over(done.values())
    out.append(
        f"Lines looked over: {kept} kept, {corrected} corrected, {rejected} rejected."
    )
    out.append(_grammar_line(Versions(data_dir / "versions")))
    try:
        snapshot = load(data_dir)
    except ValueError:  # an older version's: said plainly, and the rest of the report is what the logs give
        return [*out, OLDER]
    if snapshot is None:
        return [*out, "Analysis: nothing has been analysed yet."]
    out.append("Read per grammar version, of what people said:")
    out.append(
        "  (each row is one analysis, over the sessions finished by then: rows over different sessions are not like "
        + "for like)"
    )
    out += [
        f"  {row.version[:12]}, in the analysis of {_when(row.made)} "
        f"({_plural(row.sessions, 'session', 'sessions')}): its forms read {row.read} of "
        f"{_plural(row.sentences, 'sentence', 'sentences')} ({round(100 * row.read / row.sentences) if row.sentences else 0}%); "  # fmt: skip
        f"of the readings, {row.forms} by the forms, {row.interviewer} noted by the interviewer, "
        f"{row.analyst} noted by the analyst, {row.member_check} from a member check."
        for row in snapshot.read
    ]
    forms, categories = snapshot.added
    stopped = (
        "yes"
        if (forms, categories) == (0, 0)
        else "no, growth was stopped: the last two passes added no category"
    )
    added = (
        "nothing"
        if (forms, categories) == (0, 0)
        else f"{_plural(forms, 'form', 'forms')} and {_plural(categories, 'category', 'categories')}"
    )
    out.append(
        f"Did the grammar stop finding anything new: {stopped}; the analysis made on {_when(snapshot.made)} ran "
        f"{_plural(snapshot.passes, 'pass', 'passes')} and the last added {added}."
    )
    out.append(
        f"Places, by how many people hold a reading there (thick: {THICK} or more; thin: 1; empty: none):"
    )
    for topic, held in places(snapshot).items():
        out.append(
            f"  {topic}: "
            + ", ".join(
                f"{state} {n} {'thick' if n >= THICK else 'thin' if n == 1 else 'empty'}"
                for state, n in held.items()
            )
        )
    source = {c.id: c.source for c in snapshot.categories.categories}
    out.append(
        "Readings per topic, by sentiment and by where their category comes from:"
    )
    for topic in TOPICS:
        held = [r for r in snapshot.readings if r.topic == topic]
        felt = Counter(r.sentiment for r in held)
        sits = Counter(source.get(r.category or "", "none") for r in held)
        out.append(
            f"  {topic}: "
            + ", ".join(f"{s} {felt[s]}" for s in SENTIMENTS)
            + f", not coded {felt[None]}; {sits['seed']} in seed categories, {sits['batch']} in grown ones, "
            f"{sits['none']} in none."
        )
    seeded = {c.id for c in snapshot.categories.categories if c.source == "seed"}
    grown = {c.id for c in snapshot.categories.categories} - seeded
    touched = {column[2] for column in snapshot.table.columns}
    out.append(
        f"Categories the group's readings touched: {len(touched & seeded)} of the {len(seeded)} from the seed, "
        f"{len(touched & grown)} of the {len(grown)} grown."
    )
    return [*out, *_argument_lines(snapshot.argument)]


def _argument_lines(summary: ArgumentSummary | None) -> list[str]:
    """The report's lines on the argument grammar (``Snapshot.argument``): none without a summary; the third only when
    a statement was left unpicked or cut short."""
    if summary is None:
        return []
    (when, of), (now, now_of) = summary.first_when_read, summary.first_now
    out = [
        f"Argument: {_plural(summary.read, 'statement', 'statements')} read, {summary.plural} with more than one "
        f"reading, {summary.picked} picked.",
        f"The grammar's first reading was the one picked for {when} of {of} when they were read; now, for {now} of "
        f"{now_of}.",
    ]
    if summary.unpicked or summary.cut_short:
        out.append(f"{summary.unpicked} left unpicked, {summary.cut_short} cut short.")
    return out


def _lines_looked_over(sessions: Iterable[Sequence[Event]]) -> tuple[int, int, int]:
    """Of the lines the member checks showed people: kept, corrected (rejected with a correction: a turn with words
    after the close, answering an ``asked`` event there) and rejected with nothing instead. A showing's lines are the
    ones it showed (the first ``lines_shown`` of them; all of them in a showing logged before it said so), then the
    rivals rejected with a rejected line, which the person never saw and which are not counted. A later showing lists
    the whole view again, so each line counts once per session, by the answer the person gave it last (the showings in
    order, each answer from its ``answered`` record, keyed by the line's identity)."""
    kept = noes = corrected = 0
    for events in sessions:
        topic, recorded = events[0].topic, records(events)
        last: dict[Identity, str] = {}
        for turn, move in paired(events)[0].items():
            record = recorded.get(turn)
            if move is None or move.kind != "recap" or record is None:
                continue
            lines = move.lines or ()
            shown = len(lines) if move.lines_shown is None else min(move.lines_shown, len(lines))  # fmt: skip
            for at, grade, _ in record.answers or ():
                if 0 <= at < shown:
                    last[identity_of(lines[at], topic)] = grade
        yeses = sum(1 for grade in last.values() if grade in ("elaborated_yes", "bare_yes"))  # fmt: skip
        kept, noes = kept + yeses, noes + len(last) - yeses
        end = next(e.seq for e in events if e.kind == "closed")
        said_at = {e.seq: e for e in events if e.kind == "said"}
        corrected += sum(
            1
            for turn, move in paired(events)[0].items()
            if move is not None
            and move.kind == "asked"
            and move.seq > end
            and (said_at[turn].text or "").strip()
        )
    return kept, corrected, noes - corrected


def _grammar_line(versions: Versions) -> str:
    """The head of the saved versions, its grown forms by status, and how many versions were saved."""
    head = versions.head()
    if head is None:
        return "Grammar: the seed alone; no version saved yet."
    saved, at = 1, head
    while at.parent is not None:
        at = versions.load(at.parent)
        saved += 1
    return (
        f"Grammar: version {head.hash[:12]} ({_plural(saved, 'version', 'versions')} saved): "
        f"{_plural(len(head.live), 'grown form', 'grown forms')} live, {len(head.trial)} on trial, "
        f"{len(head.withdrawn)} withdrawn."
    )


# -- the command -------------------------------------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m construction_games.study",
        description="Analyse the interviews between rounds, or report how the study went.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    analysing = commands.add_parser(
        "analyse", help="grow the grammar, categorise, build the findings"
    )
    _ = analysing.add_argument(
        "--model",
        help="an OpenRouter model id for every model role (needs OPENROUTER_API_KEY); required",
    )
    _ = analysing.add_argument(
        "--max-cost",
        type=float,
        default=None,
        metavar="DOLLARS",
        help="stop before the next model request once the run has cost this much (the pass in hand is not saved)",
    )
    _ = analysing.add_argument(
        "--picker",
        choices=("model", "jev"),
        default="model",
        help="who codes each reading by choosing among options: the --model (default) or Jev, the kernel's decision "
        + "model (the same key)",
    )
    _ = commands.add_parser(
        "report", help="how the study went: counts, no interview text"
    )
    return parser


def _progress(line: str) -> None:
    """A line of what the analysis is doing, printed at once (a pass can take many minutes)."""
    print(line, flush=True)


def _in_use(port: int) -> bool:
    """Whether something listens on ``port`` on this machine."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(1.0)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def _terminate(signum: int, frame: object) -> None:
    """SIGTERM stops the analysis as Ctrl-C does, so the ``finally`` of ``main`` stops the engine."""
    raise KeyboardInterrupt


def main(
    argv: Sequence[str] | None = None,
    data_dir: Path = INTERVIEW_DIR,
    port: int = ENGINE_PORT,
) -> int:
    """``analyse``: refused without ``--model``; refused while ``port`` (the engine's) is in use; then the key; then
    the seed, the engine on ``port`` and the analysis, the engine stopped in ``finally``. An analysis stopped by Ctrl-C
    or SIGTERM says so in one plain line and returns 130. ``report``: no engine, no model (``report``)."""
    args = _parser().parse_args(argv)
    _ = signal.signal(signal.SIGTERM, _terminate)
    if cast(str, args.command) == "report":
        for row in report(data_dir):
            print(row)
        return 0
    model = cast(str | None, args.model)
    if not model:
        print("--model is required: the agent is the interface.", file=sys.stderr)
        return 2
    if _in_use(port):
        print(
            f"The interview server is running: the engine's port {port} is in use. Stop the server, then analyse.",
            file=sys.stderr,
        )
        return 1
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        print(
            "--model needs OPENROUTER_API_KEY in the environment, and it is not set.",
            file=sys.stderr,
        )
        return 2
    try:
        seed = load_seed(SEED_FILE)
    except SeedError as exc:
        print(f"the seed was not loaded: {exc}", file=sys.stderr)
        return 2
    _ = os.environ.setdefault("MK_TURN_SPACY_MODEL", "en_core_web_sm")
    _ = os.environ.setdefault("HF_HUB_OFFLINE", "1")
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    # the kernel's warnings can quote a slot's text (a person's words): errors only
    logging.getLogger("memory_kernel").setLevel(logging.ERROR)
    tally = Tally(cast(float | None, args.max_cost))
    on = roles.client(key, tally=tally)
    jev = JevSender(api_key=key) if cast(str, args.picker) == "jev" else None
    picker: Picker = (
        roles.ModelPicker(model, on) if jev is None else roles.JevPicker(jev, tally)
    )
    answers = roles.Answers(data_dir / roles.ANSWERS)
    engine = RuntimeEngine(
        port, ENGINE_DATA, out=data_dir / "engine", request_timeout=ENGINE_TIMEOUT_S
    )
    try:
        made = analyse(
            data_dir,
            seed,
            engine,
            roles.ModelFormProposer(model, on, answers),
            roles.ModelCategoryProposer(model, on, answers),
            roles.ModelNoter(model, on),
            picker=picker,
            model=model,
            say=_progress,
            tally=tally,
            answers=answers,
        )
    except (
        KeyboardInterrupt
    ):  # Ctrl-C, or SIGTERM (``_terminate``): stopping a long pass is an ordinary act
        print(
            "The analysis was stopped. What it saved before stands, the codes included; no snapshot was written.",
            file=sys.stderr,
        )
        return 130
    except CostLimit as limit:
        print(
            f"The analysis stopped: the cost limit of ${limit.limit:.4f} was reached ({figures(limit.spent)}). "
            + "The pass in hand was not saved; the passes before it, the codes made so far and the arguments read so "
            + "far are, and no snapshot was written.",
            file=sys.stderr,
        )
        return 1
    except ModelFailed as failed:
        print(
            f"Every model call of pass {failed.passno} failed ({failed.calls} calls): check the model id and the "
            + "key. The passes before it are saved; no snapshot was written, and the last one stands.",
            file=sys.stderr,
        )
        return 1
    except _FAULTS as exc:
        print(
            f"The analysis stopped: {type(exc).__name__}. What it saved before stands.",
            file=sys.stderr,
        )
        return 1
    finally:
        try:
            _ = engine.stop()  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
        finally:
            on.close()
            if jev is not None:
                jev.close()
    for row in said(made, data_dir):
        print(row)
    print(f"Model use of this run: {figures(tally.total())}.")
    for role, used in tally.by_role().items():
        print(f"  {role}: {figures(used)}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
