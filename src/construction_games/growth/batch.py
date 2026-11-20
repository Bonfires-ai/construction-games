"""The batch: after every three sessions, with no human in the loop, the grammar grows from what it did not read.

``run_batch(log, head, seed, proposer, engine, categories, category_proposer)`` gives the child version, a report and
the category set grown under it, in this order:

1. The head is built (``versions.build_version``) and checked (``versions.drop_refused``; see "Builds" below). Every
   session of ``log`` is replayed under it (``replay.replay``), standing is the fold of the grades the harness logged
   when they were given (``grade.fold_grades``, into a fresh ledger: no stored tally is read, nothing is read or graded
   again, and no replay credits or debits a construction; a log from before grades were logged gives no standing) and
   each trial form is judged
   (``versions.promote``: trial to live, trial to withdrawn). Live and seed forms whose recomputed standing is failing
   are ``flagged``, never withdrawn. Only the harness's grades move standing, and of those only a recap line's yes
   credits a construction (``harness.answered``): no new rule is needed here. A reply that lacks grades on the log
   is counted in ``ungraded_replies`` and the count logged: a turn whose ``answered`` record (a carried
   reading's or a recap's reply) has more answers than its turn has ``graded`` events, and a session's last turn
   that answers a move that put something to the person and has no record yet (``_ungraded``; what a reply answered
   is taken from its record, never from the head's reading of it, so the count is the same under every head). There
   is none unless the process stopped, or the log could not be written, between a turn and its record or grades (or
   its ``failed`` marker) and the session was not resumed. A trial form
   is not promoted to live over one: when the names such a reply's missing grades could carry include one of the
   form's constructions, the form stays on trial in this batch (``held_back``); it is still withdrawn when its standing
   is failing, and the agent's reading (no names) holds nothing back.
2. Requests, from the head's replay. Growth follows the member check: first, for each agent-read fill no
   construction also read (an entry whose source is the agent, placed or unattached) that stood through its session's
   member check (``_stood``: a recap listed it, the person's reply answered a line of that recap, and the fill is
   still proposed or confirmed, so not rejected or corrected there), the proposer gets the sentence that holds the
   fill's span (the turn split by ``reader.split_sentences``), the state asked before its turn, the states open once
   that turn was read (``replay.open_states``) and the example ``(state, target, span)``: the fill's state, its ``about`` (the topic for a
   meaning; a link's ``to`` is not passed) and its words. A fill whose span is not within one sentence is not asked
   about (``skipped``). Then, for each unread sentence of a turn read with an asked state (a gap) that no example came
   from, the proposer gets the sentence, the asked state and the open states, with no example. An agent fill no
   member check put to the person (no recap, or a recap no reply answered) is never an example. Requests go out in
   log order, examples first, each distinct request once. A proposer that raises, or gives something that is not a
   ``Form``, is logged (its type only) and counted in ``proposer_errors``, and the batch goes on.
3. Each proposed form is checked on its own (``model.form_problems``; a form the check raises on is refused as
   ``CHECK_FAILED``, the error's type alone logged) and only then offered to ``versions.extend``. A refused form
   changes nothing and is counted in ``refused`` by its fixed reason: ``FORM_PROBLEMS``, ``CHECK_FAILED``, ``extend``'s
   (``ALREADY_KNOWN``, ``WITHDRAWN_EARLIER``, ``MALFORMED``) or, at build time, ``KERNEL_REFUSED``.
4. The child is one version whose parent is the head, holding the forms ``promote`` and ``extend`` left (``head``
   itself when that is the head's forms), so ``Versions.save`` takes it as the head's child. It is built and checked
   before any read with it: a trial form the kernel refused is withdrawn into a new child of the head, which is built
   again, so every receipt names the version returned.
5. Every session is replayed under the child and guarded (below); the report is computed from the last replay (see
   ``BatchReport``).
6. Categories (``analysis.categories.add_categories``), from the child's replay, once every read under the interview
   grammar is done: the ``category_proposer`` is offered the uncategorised fills of each topic and state, and the
   categories it makes that pass the checks grow the head of ``categories`` (read before anything else, so a broken
   store ends the batch before any engine work) into the category set returned beside the child (``source="batch"``,
   ``since`` the child's hash). A category grammar may be built on ``engine`` for that, so the child's grammar may be
   stale when ``run_batch`` returns: build it again before reading. Categories read fills, not turns: no turn reads
   otherwise for them, and the guard below does not see them.

The caller saves, in this order: the child (``Versions.save``), then the category set (``Categories.save``), so every
category's ``since`` names a saved version. A caller that drops the child drops its categories with it, and the next
batch offers those fills again.

Guard: a form this batch adds may read only what no construction read before (a batch only adds). On the pinned kernel
a form with more literal words takes a sentence from any form that reads it, a seed or a live one included; and a form
that reads only a gap can still change an earlier entry through the fold, when its reading has that entry's identity
and arrives first (the merge rule keeps its receipt) or comes from an earlier turn (the repeat rule drops the later
one). So the child's replay is compared with the head's twice: unit by unit (``replay.changed_readings``: every unit
the head read, a reply included) and entry by entry (``replay.changed_entries``: every entry a construction read, by
identity, status, receipt names and provisional flag). Wherever the child differs, the forms this batch added that
the child's receipt names are withdrawn (the receipt of the reading or entry that took the place), or every form this
batch added when it names none of them; each counts in ``refused`` as ``CHANGES_READING``, and ``extend`` refuses it
later as withdrawn earlier. The child is built and replayed again and compared again, at most ``REBUILDS`` more times;
then, or when no added form is left to take out, the batch stops (``BatchError``, the head unchanged). An effect or an entry the head made through a trial
form this batch withdrew is not compared (that effect or entry alone), and the head's own trial forms are never judged
here: they were in the head's readings.

Builds. A build in which the kernel raised while teaching a form (``drop_refused``'s "build again") is built again, at
most ``REBUILDS`` more times; then the batch stops. All reads under one grammar finish, and its reader is closed,
before the next grammar is built on ``engine``.

Faults. An engine fault (``reader.EngineUnavailable``, ``kernel_shims.StaleGrammar``, the kernel's
``RuntimeEngineError``, a ``SeedError`` from a build), or a changed reading the guard could not undo
(``EarlierReadingChanged``), ends the batch with ``BatchError``, whose message names the fault's type alone; nothing is
returned and nothing written, so the head is unchanged. So does such a fault while categorising, and a category store
whose head does not load (``SeedError``). A category proposer that raises is counted (``category_errors``) and the
batch goes on. ``run_batch`` writes neither a versions directory nor a category store (saving both is the caller's);
its only write is the fresh standing ledger, a scratch file beside the log (under the caller's private data
directory), removed before it returns or raises.

Privacy. Log lines and exception messages hold no interview text and no form; ``BatchReport`` holds hashes, counts,
state names, session ids and turn numbers, and names a flagged form by its place (``seed:<n>``, ``live:<n>``), because
a grown form's text, and the construction names the kernel derives from it, can hold a person's words.

When. ``due(log, batched)``: a batch is due once at least ``DUE_AFTER`` sessions of the log have a ``closed`` event
(the harness logs one when it gives the closing line) and are not in ``batched``. A batch replays every session, closed
or not (an open session's turns are data too: ``BatchReport.sessions``), and names those that were closed when it ran
in ``BatchReport.closed_sessions``, from which the caller keeps ``batched``: so a session open at one batch counts
toward the next once it closes. A session a person abandons never closes and never counts. An empty log builds no
grammar: the head comes back with a report of zeros.

Sessions an older version logged. A session that holds a ``reflected`` event (a check, which this version never
gives and the fold does not read) is left out of the batch before any grammar is built: its turns are not replayed,
its grades are not folded, it is in neither ``sessions`` nor ``closed_sessions``, and ``due`` does not count it. The
batch logs how many it left out (a count, in a fixed line) and batches the rest. Nothing migrates such a session.

``should_stop(reports)``: growth stops when the last two batches added no new category (``new_categories``: the
categories over fills step 6 added).
"""

from __future__ import annotations

import logging
import uuid
from collections import Counter
from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field, replace
from typing import Protocol, cast

from memory_kernel.runtime.constructions import spec_id
from memory_kernel.runtime.engine import RuntimeEngine, RuntimeEngineError

from construction_games.analysis.categories import (
    Categories,
    CategoryProposer,
    CategorySet,
    add_categories,
    category_base,
)
from construction_games.growth.replay import (
    Replayed,
    cached,
    changed_entries,
    changed_readings,
    open_states,
    replay,
    sessions,
)
from construction_games.growth.versions import (
    BUILD_UNFINISHED,
    GrammarVersion,
    build_version,
    drop_refused,
    extend,
    promote,
    standing_names,
    version_hash,
)
from construction_games.interview.grade import (
    GRADES,
    Grade,
    Standing,
    failing_counts,
    fold_grades,
)
from construction_games.interview.kernel_shims import StaleGrammar
from construction_games.interview.log import Event, InputLog
from construction_games.interview.reader import EngineUnavailable, split_sentences
from construction_games.interview.recap import identity_of
from construction_games.interview.state import (
    Fill,
    Identity,
    Read,
    ReadFn,
    identity,
    paired,
    put,
    records,
    squash,
    undecided,
)
from construction_games.seed.build import Grammar, grammar_hash
from construction_games.seed.model import Form, Seed, form_problems
from construction_games.seed.texts import SeedError

logger = logging.getLogger(__name__)

#: why a proposed form did not go on trial, beside ``extend``'s reasons: fixed sentences that quote nothing from it
FORM_PROBLEMS = "has problems of its own"
KERNEL_REFUSED = "refused by the kernel at build time"
CHANGES_READING = "changes an earlier reading"
#: a proposed form the check itself raised on (a fault of the check, not a problem it found): refused, counted apart
CHECK_FAILED = "could not be checked"
#: how many more times a build the kernel raised in is built again before the batch stops
REBUILDS = 2
#: a batch is due once this many closed sessions were not in a batch yet
DUE_AFTER = 3


class EarlierReadingChanged(RuntimeError):
    """A reading the head made still changed once the guard had taken out what it could (module docstring). It never
    leaves ``run_batch``, which raises ``BatchError`` in its place; its message holds counts only."""


#: the faults that end a batch with the head unchanged
_FAULTS = (
    EngineUnavailable,
    StaleGrammar,
    RuntimeEngineError,
    SeedError,
    EarlierReadingChanged,
)


class GapProposer(Protocol):
    """Proposes a form that would read ``text`` (one sentence): with ``example`` (state, target, span of an agent
    fill that stood through its member check) the form for that state change, without it the form for the state change the person was making;
    ``asked`` is the state asked before the turn, ``states`` the states open then. None for no proposal."""

    def propose(
        self,
        text: str,
        asked: str | None,
        states: Sequence[str],
        example: tuple[str, str, str] | None = None,
    ) -> Form | None: ...


@dataclass(frozen=True)
class BatchReport:
    """One batch, from the replay of every session under the child (``version``). ``construction_read_share``: of the
    entries not withdrawn (placed or unattached, any source: construction, agent, reply), the share a construction read,
    by a trial or a live form alike (``trial_read`` and ``live_read`` count them apart; ``live_read`` includes the seed's
    forms); it can fall as the grammar grows, when a reread turns a construction entry into a reply entry beside a
    proposed sibling. ``turns_read`` and ``sentences_read`` count what people said on the topic, never a bare reply: a
    unit is a sentence the reader returned, not a reply token alone (``yes``, ``no``); ``turns_read`` is, of the turns
    with at least one unit, the share with none unread, and ``sentences_read`` the share of units not unread. Each share
    is 0.0 when there is nothing to count. ``new_forms``: forms this batch put on trial that are on trial in the child.
    ``new_categories``: the categories over fills this batch added (``add_categories``); ``category_errors``: the
    offers to the category proposer that raised or gave no list. ``rereads``: ``(session, turn, state)`` of each
    construction reading under the child, proposed, that was not an entry under the head and sits under a key holding a confirmed entry (the
    confirmed version stays, and stays current for its turn: ``SessionState.current``). ``flagged``: live and seed
    forms whose recomputed standing is failing, by place
    (``seed:<n>`` in the seed's forms, ``live:<n>`` in the head's live forms). ``proposed``: requests made;
    ``proposer_errors``: of them, the ones that raised or gave no form; ``skipped``: agent fills that stood through
    their member check whose span is not within one sentence; ``refused``: proposed forms that did not go on trial (or were taken off it by the guard,
    ``CHANGES_READING``), by fixed reason. ``sessions``: the
    ids of the sessions this batch replayed (every session of the log, closed or not), in log order;
    ``closed_sessions``: of them, those that had a ``closed`` event when it ran, which is what the caller keeps as
    ``due``'s ``batched``. ``ungraded_replies``: the replies that lack grades on the log (a reply with fewer ``graded``
    events than its ``answered`` record has answers; a session's last turn whose reply has no record yet), counted
    and logged, never silently accepted; 0 unless the process stopped, or the log could not be written, between a turn
    and its record or grades (or its ``failed`` marker) and the session was not resumed. ``held_back``: the trial forms the logged grades would have made live that stay on trial
    in this batch because one of their constructions is among the names such a reply's missing grades could carry."""

    version: str
    construction_read_share: float
    turns_read: float
    sentences_read: float
    new_forms: int
    new_categories: int
    rereads: list[tuple[str, int, str]]
    flagged: list[str]
    proposed: int = 0
    proposer_errors: int = 0
    skipped: int = 0
    refused: dict[str, int] = field(default_factory=dict)
    trial_read: int = 0
    live_read: int = 0
    sessions: tuple[str, ...] = ()
    closed_sessions: tuple[str, ...] = ()
    ungraded_replies: int = 0
    held_back: int = 0
    category_errors: int = 0


class BatchError(RuntimeError):
    """An engine fault, or a changed reading the guard could not undo, ended the batch; the head is unchanged. The
    message names the fault's type alone."""


def due(log: InputLog, batched: AbstractSet[str]) -> bool:
    """Whether a batch is due: at least ``DUE_AFTER`` sessions of ``log`` have a ``closed`` event and are not in
    ``batched``: the ``closed_sessions`` of the earlier batches' reports (not their ``sessions``, which hold sessions
    still open then, whose close must still count). A session an older version logged (one holding a ``reflected``
    event) is never batched, so it is not counted."""
    events = log.events()
    closed = {event.session for event in events if event.kind == "closed"}
    older = {event.session for event in events if event.kind == "reflected"}
    return len(closed - older - set(batched)) >= DUE_AFTER


def should_stop(reports: Sequence[BatchReport]) -> bool:
    """Whether growth stops: the last two batches added no new category (Guest, Namey and Chen 2020)."""
    return len(reports) >= 2 and all(r.new_categories == 0 for r in reports[-2:])


def run_batch(
    log: InputLog,
    head: GrammarVersion,
    seed: Seed,
    proposer: GapProposer,
    engine: RuntimeEngine,
    categories: Categories,
    category_proposer: CategoryProposer,
) -> tuple[GrammarVersion, BatchReport, CategorySet]:
    """One batch over every session of ``log``, grown from ``head`` (see the module docstring): the child, the report,
    and the head of ``categories`` grown with the categories ``category_proposer`` makes (that head itself, or the
    seed's root when the store is empty, if it makes none). It saves neither: the caller saves the child, then the
    category set. ``SeedError``, before the engine is touched, when ``seed`` is not the seed ``head`` grows from;
    ``BatchError`` on an engine fault or a broken category store. The child's grammar may be stale when it returns:
    build it again before reading."""
    if grammar_hash(seed) != head.seed_hash:
        raise SeedError(
            f"version {head.hash} grows from another seed than the one given"
        )
    scratch = log.path.with_name(f".{log.path.name}.batch-{uuid.uuid4().hex}.json")
    fault: str | None = None
    try:
        return _run(
            log,
            head,
            seed,
            proposer,
            engine,
            Standing(scratch),
            categories,
            category_proposer,
        )
    except _FAULTS as exc:
        fault = type(exc).__name__
    finally:
        scratch.unlink(missing_ok=True)
    # raised outside the except, so the fault (whose message may quote a form) is neither cause nor context
    logger.warning("batch: %s ended the batch; the head is unchanged", fault)
    raise BatchError(f"{fault} ended the batch; the head is unchanged")


def _run(
    log: InputLog,
    head: GrammarVersion,
    seed: Seed,
    proposer: GapProposer,
    engine: RuntimeEngine,
    standing: Standing,
    categories: Categories,
    category_proposer: CategoryProposer,
) -> tuple[GrammarVersion, BatchReport, CategorySet]:
    # a broken store ends the batch before any engine work
    grown_from = category_base(categories, seed)
    logged = sessions(log)
    older = [sid for sid, events in logged.items() if _older(events)]
    if older:  # a check from an older version: the fold does not read it, and nothing migrates it
        logger.warning(
            "batch: %d sessions hold a check from an older version and are left out",
            len(older),
        )
        logged = {sid: logged[sid] for sid in logged if sid not in older}
    if not logged:  # nothing to read: no grammar is built
        return head, BatchReport(head.hash, 0.0, 0.0, 0.0, 0, 0, [], []), grown_from
    fold_grades((event for events in logged.values() for event in events), standing)
    base, grammar = _built(seed, head, engine)
    head_forms = grammar.forms
    reader = grammar.reader()
    try:
        read = cached(reader.read)
        before = {sid: replay(events, read) for sid, events in logged.items()}
        requests, skipped = _requests(logged, before, read)
    finally:
        reader.close()
    ungraded, touched = _ungraded(before)
    names = standing_names(grammar, standing)
    flagged = _flagged(seed, base, standing, names)
    promoted, held_back = _held_back(
        base, promote(base, standing, names), head_forms, touched
    )
    if ungraded:
        logger.warning(
            "batch: %d replies the fold applied have no grade on the log; standing does not hold them, and %d "
            + "trial forms they touched are held back from going live",
            ungraded,
            held_back,
        )

    forms, errors = _ask(proposer, requests)
    refused: Counter[str] = Counter()
    known = {category.id: category for category in seed.categories}
    candidates: list[Form] = []
    for form in forms:
        try:
            problems = bool(form_problems(form, known))
        except Exception as exc:  # the check failed (a bug, or a malformed form): its message can quote the form
            logger.warning(
                "batch: the form check raised %s; the form is refused",
                type(exc).__name__,
            )
            refused[CHECK_FAILED] += 1
            continue
        if problems:
            refused[FORM_PROBLEMS] += 1
        else:
            candidates.append(form)
    extended = promoted
    if candidates:
        extended, refusals = extend(promoted, seed, candidates)
        refused.update(reason for _, reason in refusals)
    added = extended.trial[len(promoted.trial) :]  # extend appends what it accepts

    child = _child_of(head, extended)
    after = before  # the head's forms: the head's reads
    built = grammar
    taken: list[str] = []
    if child is not head:
        child, built, after, taken = _guarded(
            seed, head, child, engine, logged, before, head_forms, added
        )
    kept = {form.text for form in child.trial}
    new = [form for form in added if form.text in kept]
    refused[CHANGES_READING] += len(taken)
    refused[KERNEL_REFUSED] += len(added) - len(new) - len(taken)
    # every read under the interview grammar is done: a category grammar may now be built on the engine
    categorised = add_categories(
        after, built, grown_from, category_proposer, engine, child.hash
    )
    report = replace(
        _report(child, before, after, flagged, refused),
        new_forms=len(new),
        new_categories=categorised.new,
        category_errors=categorised.errors,
        proposed=len(requests),
        proposer_errors=errors,
        skipped=skipped,
        ungraded_replies=ungraded,
        held_back=held_back,
        sessions=tuple(logged),
        closed_sessions=tuple(
            sid
            for sid, events in logged.items()
            if any(event.kind == "closed" for event in events)
        ),
    )
    logger.info(
        "batch: version %s, %d new forms, %d new categories, %d requests, %d proposer errors, %d refused",
        child.hash,
        report.new_forms,
        report.new_categories,
        report.proposed,
        report.proposer_errors,
        sum(report.refused.values()),
    )
    return child, report, categorised.categories


def _older(events: Sequence[Event]) -> bool:
    """Whether a session holds a ``reflected`` event: a check, which an older version logged (``harness.OlderLog``)."""
    return any(event.kind == "reflected" for event in events)


# -- builds ------------------------------------------------------------------------------------------------------------


def _built(
    seed: Seed, v: GrammarVersion, engine: RuntimeEngine
) -> tuple[GrammarVersion, Grammar]:
    """``drop_refused`` of ``v`` by its build on ``engine``, and that build. A build ``drop_refused`` finds unfinished
    (``BUILD_UNFINISHED``) is built again, at most ``REBUILDS`` more times; then its ``SeedError`` is raised."""
    faults = 0
    while True:
        grammar = build_version(seed, v, engine)
        try:
            return drop_refused(v, grammar), grammar
        except SeedError as exc:
            faults += 1
            if BUILD_UNFINISHED not in str(exc) or faults > REBUILDS:
                raise


def _settled(
    seed: Seed, head: GrammarVersion, v: GrammarVersion, engine: RuntimeEngine
) -> tuple[GrammarVersion, Grammar]:
    """``v`` (a child of ``head``) and its build, once the build refuses no trial form: while it does, the forms are
    withdrawn into a new child of ``head``, which is built again. Each round withdraws a form, so it ends."""
    while True:
        dropped, grammar = _built(seed, v, engine)
        if dropped is v:
            return v, grammar
        v = _child_of(head, dropped)


def _guarded(
    seed: Seed,
    head: GrammarVersion,
    v: GrammarVersion,
    engine: RuntimeEngine,
    logged: Mapping[str, Sequence[Event]],
    before: Mapping[str, Replayed],
    head_forms: Mapping[str, tuple[str, ...]],
    added: Sequence[Form],
) -> tuple[GrammarVersion, Grammar, dict[str, Replayed], list[str]]:
    """``v`` (a child of ``head``) and its build (``_settled``), every session replayed under it, and the texts of the
    forms of ``added`` the guard took out, in trial order, once no reading of the head (``before``; ``head_forms``: the
    head's build's forms) changed (module docstring, "Guard")."""
    texts = {form.text for form in added}
    taken: list[str] = []
    rounds = 0
    while True:
        v, grammar = _settled(seed, head, v, engine)
        after = _replayed(grammar, logged)
        gone = {f.text for f in v.withdrawn} - {f.text for f in head.withdrawn}
        skip = {spec for text in gone for spec in head_forms.get(text, ())}
        changed = [
            *changed_readings(before, after, skip),
            *changed_entries(before, after, skip),
        ]
        if not changed:
            return v, grammar, after, taken
        on_trial = {f.text for f in v.trial if f.text in texts}
        culprits: set[str] = set()
        for names in changed:
            ids = {spec_id(name) for name in names}
            named = {t for t in on_trial if ids & set(grammar.forms.get(t, ()))}
            culprits |= named or on_trial
        rounds += 1
        if not culprits or rounds > REBUILDS:
            raise EarlierReadingChanged(
                f"{len(changed)} readings of the head changed after {rounds} rounds"
            )
        out = tuple(f for f in v.trial if f.text in culprits)
        taken += [f.text for f in out]
        kept = tuple(f for f in v.trial if f.text not in culprits)
        v = _from_tuples(head, kept, v.live, (*v.withdrawn, *out))


def _replayed(
    grammar: Grammar, logged: Mapping[str, Sequence[Event]]
) -> dict[str, Replayed]:
    """Every session of ``logged`` replayed under ``grammar``, its reader closed after."""
    reader = grammar.reader()
    try:
        read = cached(reader.read)
        return {sid: replay(events, read) for sid, events in logged.items()}
    finally:
        reader.close()


def _child_of(head: GrammarVersion, v: GrammarVersion) -> GrammarVersion:
    """``v``'s forms as one child of ``head`` (a batch's one version), or ``head`` itself when they are its forms."""
    return _from_tuples(head, v.trial, v.live, v.withdrawn)


def _from_tuples(
    head: GrammarVersion,
    trial: tuple[Form, ...],
    live: tuple[Form, ...],
    withdrawn: tuple[Form, ...],
) -> GrammarVersion:
    """These forms as one child of ``head``, or ``head`` itself when they are its forms."""
    held = (trial, live, withdrawn)
    if held == (head.trial, head.live, head.withdrawn):
        return head
    return GrammarVersion(
        version_hash(head.hash, head.seed_hash, *held),
        head.hash,
        head.seed_hash,
        *held,
    )


# -- requests ----------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Request:
    text: str
    asked: str | None
    states: tuple[str, ...]
    example: tuple[str, str, str] | None


def _requests(
    logged: Mapping[str, Sequence[Event]], replays: Mapping[str, Replayed], read: ReadFn
) -> tuple[list[_Request], int]:
    """The requests of step 2 (module docstring), each distinct one once, and how many agent fills that stood through
    their member check were skipped because their span is not within one sentence."""
    examples: list[_Request] = []
    gaps: list[_Request] = []
    skipped = 0
    for sid, events in logged.items():
        replayed = replays[sid]
        turns = {turn.said.seq: turn for turn in replayed.turns}
        stood = _stood(events)
        used: set[tuple[int, str]] = set()  # the (turn, sentence) an example came from
        for fill in replayed.entries():
            turn = turns.get(fill.turn)
            if fill.source != "agent" or turn is None:
                continue
            if fill.status not in ("proposed", "confirmed") or identity(fill) not in stood:  # fmt: skip
                continue
            sentence = _sentence(turn.said.text or "", _span(events, fill))
            if sentence is None:
                skipped += 1
                continue
            used.add((fill.turn, sentence))
            asked = turn.asked[0] if turn.asked is not None else None
            states = open_states(events, fill.turn, read)
            examples.append(
                _Request(sentence, asked, states, (fill.state, fill.about, fill.text))
            )
        for turn in replayed.turns:
            if turn.asked is None:
                continue
            for found in turn.reads:
                if found.unread and (turn.said.seq, found.sentence) not in used:
                    states = open_states(events, turn.said.seq, read)
                    gaps.append(_Request(found.sentence, turn.asked[0], states, None))
    return list(dict.fromkeys([*examples, *gaps])), skipped


def _stood(events: Sequence[Event]) -> set[Identity]:
    """The identities of the lines the session's member check put to the person: every line of a recap whose reply
    answered at least one of its lines (``state.paired``, ``state.records``: a yes, which answers them all, or a no
    that named a line). A recap no turn answered, one answered by a turn that is no reply, and one answered by a no
    that named no line put nothing the person stood by. An entry among them that is still proposed or confirmed stood
    through the member check: the person saw it and did not reject or correct it."""
    if not events:
        return set()
    topic = events[0].topic
    recorded = records(events)
    found: set[Identity] = set()
    for turn, move in paired(events)[0].items():
        record = recorded.get(turn)
        if move is None or move.kind != "recap" or record is None or not record.answers:
            continue
        found.update(identity_of(line, topic) for line in move.lines or ())
    return found


def _span(events: Sequence[Event], fill: Fill) -> tuple[int, int] | None:
    """The span of the agent fill event that gave ``fill``: of its turn, its state, its words."""
    last: Event | None = None
    for event in events:
        if event.kind == "said":
            last = event
        elif (
            event.kind == "agent_fill"
            and last is not None
            and last.seq == fill.turn
            and event.state == fill.state
            and event.span is not None
        ):
            start, end = event.span
            if squash((last.text or "")[start:end]) == squash(fill.text):
                return event.span
    return None


def _sentence(text: str, span: tuple[int, int] | None) -> str | None:
    """The sentence of ``text`` (as written) that holds ``span`` whole, or None."""
    if span is None:
        return None
    start, end = span
    for sentence, (left, right) in split_sentences(text):
        if left <= start and end <= right:
            return sentence
    return None


def _ask(proposer: GapProposer, requests: Sequence[_Request]) -> tuple[list[Form], int]:
    """The forms the proposer gave, in request order, and how many requests raised or gave something not a form."""
    forms: list[Form] = []
    errors = 0
    for request in requests:
        try:
            # an object: a proposer (a model's) can break its contract, which is counted, not trusted
            found = cast(
                object,
                proposer.propose(
                    request.text, request.asked, request.states, request.example
                ),
            )
        except Exception as exc:  # one request's failure never ends the batch
            errors += 1
            logger.warning(
                "batch: the proposer raised %s; the request is skipped",
                type(exc).__name__,
            )
            continue
        if found is None:
            continue
        if not isinstance(found, Form):
            errors += 1
            logger.warning(
                "batch: the proposer gave a %s, not a form; the request is skipped",
                type(found).__name__,
            )
            continue
        forms.append(found)
    return forms, errors


# -- the report --------------------------------------------------------------------------------------------------------


def _flagged(
    seed: Seed,
    base: GrammarVersion,
    standing: Standing,
    names: Mapping[str, tuple[str, ...]],
) -> list[str]:
    """The seed and live forms of ``base`` whose standing, summed over all their names as ``promote`` sums a trial
    form's, is failing (``failing_counts``), by place."""
    out: list[str] = []
    for place, forms in (("seed", seed.forms), ("live", base.live)):
        for index, form in enumerate(forms):
            held = tuple(dict.fromkeys(names.get(form.text, ())))
            counts: dict[Grade, int] = {
                grade: sum(standing.tally(name)[grade] for name in held)
                for grade in GRADES
            }
            if failing_counts(counts):
                out.append(f"{place}:{index}")
    return out


def _ungraded(replays: Mapping[str, Replayed]) -> tuple[int, set[str]]:
    """How many replies lack grades on their session's log, over ``replays``, and the construction names those
    missing grades could have named. A reply is judged by its turn's ``answered`` record alone (``state.records``),
    never by this replay's reading of it, so the count is the same under every head. The harness records what every
    turn that answers a move with something put to the person (``state.put``) answered, then logs one grade per
    recorded answer, and marks a turn it could not read ``failed`` (such a turn answers nothing, its record ignored),
    so the count is 0 unless the process stopped, or the log could not be written, between a turn and its record or
    grades and the session was not resumed.

    * A turn with a record lacks grades when the log holds fewer ``graded`` events for it than the record has
      answers; the names are the record's.
    * A turn with no record answered nothing (the fold applies nothing to it) and lacks nothing, unless it is the log's
      last turn (``state.undecided``: the process stopped before its record; a resume decides it). Then what it
      answers is not known, so it counts, with the names on the receipts of every entry its move put to the person (a
      recap's lines, a carried reading), as this replay holds them. Grades of it already logged (a
      log from before every reply was recorded) change neither."""
    count = 0
    names: set[str] = set()
    for replayed in replays.values():
        events = replayed.events
        if not events:
            continue
        topic = events[0].topic
        graded = Counter(event.turn for event in events if event.kind == "graded")
        recorded = records(events)
        last = undecided(events, topic)
        held = {identity(fill): fill for fill in replayed.entries()}
        for turn, move in paired(events)[0].items():
            listed = put(move, topic)
            if not listed:
                continue
            record = recorded.get(turn)
            if record is not None:
                answers = record.answers or ()
                if graded[turn] < len(answers):
                    count += 1
                    names.update(name for _, _, found in answers for name in found)
                continue
            if last is None or last.seq != turn:
                continue  # no record, and not the log's last turn: it answered nothing
            count += 1
            for line in listed:
                fill = held.get(identity_of(line, topic))
                if fill is not None and fill.receipt is not None:
                    names.update(fill.receipt.constructions)
    return count, names


def _held_back(
    base: GrammarVersion,
    promoted: GrammarVersion,
    forms: Mapping[str, tuple[str, ...]],
    names: AbstractSet[str],
) -> tuple[GrammarVersion, int]:
    """``promoted`` (``promote`` of ``base``) with every trial form of ``base`` it made live put back on trial, in
    ``base``'s trial order, when one of the form's spec ids (``forms``: form text to spec ids, of ``base``'s build) is
    the spec id of a name in ``names`` (the constructions behind an entry an ungraded reply acted on), and how many
    forms that is. A form ``promote`` withdrew or left on trial is not touched."""
    touched = {spec_id(name) for name in names}
    was_live = {form.text for form in base.live}
    held = {
        form.text
        for form in promoted.live
        if form.text not in was_live and touched & set(forms.get(form.text, ()))
    }
    if not held:
        return promoted, 0
    on_trial = {form.text for form in promoted.trial} | held
    trial = tuple(form for form in base.trial if form.text in on_trial)
    live = tuple(form for form in promoted.live if form.text not in held)
    return _from_tuples(base, trial, live, promoted.withdrawn), len(held)


def _bare_reply(found: Read) -> bool:
    """Whether a unit the reader returned is a reply token alone (``yes``, ``no``), with no effect."""
    return found.reply is not None and not found.effects


def _share(part: int, whole: int) -> float:
    return part / whole if whole else 0.0


def _rereads(
    before: Mapping[str, Replayed], after: Mapping[str, Replayed]
) -> list[tuple[str, int, str]]:
    """``(session, turn, state)`` of each construction reading under the child, proposed, that was not an entry under
    the head and sits under a key holding a confirmed entry, in order, each once."""
    out: list[tuple[str, int, str]] = []
    for sid, replayed in after.items():
        earlier = {identity(fill) for fill in before[sid].entries()}
        entries = replayed.entries()
        confirmed = {
            (fill.state, squash(fill.about))
            for fill in entries
            if fill.status == "confirmed"
        }
        for fill in entries:
            if (
                fill.source == "construction"
                and fill.status == "proposed"
                and identity(fill) not in earlier
                and (fill.state, squash(fill.about)) in confirmed
            ):
                out.append((sid, fill.turn, fill.state))
    return list(dict.fromkeys(out))


def _report(
    child: GrammarVersion,
    before: Mapping[str, Replayed],
    after: Mapping[str, Replayed],
    flagged: list[str],
    refused: Counter[str],
) -> BatchReport:
    """The report's counters from the child's replay (``after``); the counts of the proposals are set by the caller."""
    fills = [
        fill
        for replayed in after.values()
        for fill in replayed.entries()
        if fill.status != "withdrawn"
    ]
    read = [fill for fill in fills if fill.source == "construction"]
    trial_read = sum(
        1 for fill in read if fill.receipt is not None and fill.receipt.trial
    )
    turns = [turn for replayed in after.values() for turn in replayed.turns]
    # what people said on the topic: a bare reply token is no unit, and a turn of replies alone no turn
    said = [[r for r in turn.reads if not _bare_reply(r)] for turn in turns]
    said = [units for units in said if units]
    units = [unit for units in said for unit in units]
    whole = sum(1 for units in said if not any(unit.unread for unit in units))
    return BatchReport(
        version=child.hash,
        construction_read_share=_share(len(read), len(fills)),
        turns_read=_share(whole, len(said)),
        sentences_read=_share(sum(1 for u in units if not u.unread), len(units)),
        new_forms=0,
        new_categories=0,
        rereads=_rereads(before, after),
        flagged=flagged,
        refused={reason: n for reason, n in refused.items() if n},
        trial_read=trial_read,
        live_read=len(read) - trial_read,
    )
