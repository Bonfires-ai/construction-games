"""Grammar versions and trial forms: the version record, ``extend`` and ``promote``, the ``Versions`` directory, and
(``needs_fcg``) what a built version reads. Seeds, forms, persons and sentences are invented."""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from memory_kernel.runtime.constructions import spec_id
from memory_kernel.runtime.teach import FORM

from construction_games.growth.versions import (
    ALREADY_KNOWN,
    MALFORMED,
    WITHDRAWN_EARLIER,
    GrammarVersion,
    Versions,
    build_version,
    drop_refused,
    extend,
    promote,
    root,
    standing_names,
    version_hash,
)
from construction_games.interview.grade import Grade, Standing
from construction_games.interview.log import Event
from construction_games.interview.reader import ASKED_ABOUT
from construction_games.interview.state import Fill, SessionState, fold
from construction_games.seed.build import (
    KERNEL_RAISED,
    Grammar,
    build_grammar,
    grammar_hash,
)
from construction_games.seed.model import (
    Category,
    Form,
    Seed,
    Source,
    Step,
    structural_problems,
)
from construction_games.seed.texts import SeedError, squash

TOPIC = "decentralization"
SESSION = "s-test"
PERSON = "p-00000000"


def category(id: str, state: str) -> Category:
    quote = f"an invented passage for {id}"
    return Category(
        id=id,
        topic=TOPIC,
        state=state,
        label=f"label of {id}",
        claim=f"the claim of {id}",
        sources=(
            Source(
                work="w-invented",
                passage="chapter one",
                quote=quote,
                quote_sha256=hashlib.sha256(squash(quote).encode("utf-8")).hexdigest(),
            ),
        ),
    )


SLOW_VIEW = category("c-slow", "position")
CATEGORIES = (SLOW_VIEW,)
#: the seed's one form, citing a category
SLOW = Form(
    "{X} is too slow", (Step("hold", {"about": "{X}", "text": "too slow"}, "c-slow"),)
)
#: forms that grow the seed (none cites a category)
MEANS = Form("{X} means {Y}", (Step("mean", {"about": "{X}", "text": "{Y}"}),))
BECAUSE = Form(
    "{X} is too slow because of {Y}",
    (
        Step("hold", {"about": "{X}", "text": "too slow"}),
        Step("ground", {"about": "{X}", "text": "{Y}"}),
    ),
)
ANSWER = Form(
    "because of {Y}",
    (Step("ground", {"about": ASKED_ABOUT, "text": "{Y}"}),),
    answers="reason",
)
SEED = Seed(categories=CATEGORIES, forms=(SLOW,), terms=())
MEANS_SENTENCE = "decentralization means nobody owns it"
SLOW_SENTENCE = "onboarding is too slow"


def form(word: str) -> Form:
    """An invented form, never built: only its record matters."""
    return Form(f"{{X}} is {word}", (Step("hold", {"about": "{X}", "text": word}),))


A, B, C, D = form("alpha"), form("beta"), form("gamma"), form("delta")


def renamed(f: Form, slot: str) -> Form:
    """``f`` with its slot ``{X}`` renamed: another text, the same form to the kernel."""
    steps = tuple(
        replace(s, args={k: a.replace("{X}", f"{{{slot}}}") for k, a in s.args.items()})
        for s in f.steps
    )
    return Form(f.text.replace("{X}", f"{{{slot}}}"), steps, f.answers)


def grown(v: GrammarVersion, forms: Iterable[Form]) -> GrammarVersion:
    """``extend`` of SEED's version ``v`` with forms it must all accept."""
    child, refused = extend(v, SEED, forms)
    assert refused == ()
    return child


def version(
    parent: str | None,
    trial: tuple[Form, ...] = (),
    live: tuple[Form, ...] = (),
    withdrawn: tuple[Form, ...] = (),
    seed_hash: str | None = None,
) -> GrammarVersion:
    """A version with these fields and the hash they give."""
    seed = grammar_hash(SEED) if seed_hash is None else seed_hash
    return GrammarVersion(
        hash=version_hash(parent, seed, trial, live, withdrawn),
        parent=parent,
        seed_hash=seed,
        trial=trial,
        live=live,
        withdrawn=withdrawn,
    )


# -- the record ---------------------------------------------------------------------------------------------------


def test_root_has_no_parent_and_no_forms():
    start = root(SEED)
    assert (start.parent, start.trial, start.live, start.withdrawn) == (
        None,
        (),
        (),
        (),
    )
    assert start.seed_hash == grammar_hash(SEED)
    assert start.hash == version_hash(None, grammar_hash(SEED), (), (), ())
    assert len(start.hash) == 64 and int(start.hash, 16) >= 0
    assert root(SEED) == start


def test_hash_depends_on_order_and_on_status():
    seed = grammar_hash(SEED)
    h = version_hash(None, seed, (A, B), (), ())
    assert (
        version_hash(None, seed, iter([A, B]), (), ()) == h
    )  # any iterable, read once
    assert version_hash(None, seed, (B, A), (), ()) != h  # order
    assert version_hash(None, seed, (), (A, B), ()) != h  # the same forms live
    assert version_hash(None, seed, (), (), (A, B)) != h  # the same forms withdrawn
    assert version_hash(None, seed, (), (A, B), ()) != version_hash(
        None, seed, (), (), (A, B)
    )
    assert version_hash(None, seed, (A,), (B,), ()) != version_hash(
        None, seed, (B,), (A,), ()
    )
    assert version_hash(root(SEED).hash, seed, (A, B), (), ()) != h  # the parent
    assert version_hash(None, "another seed", (A, B), (), ()) != h  # the seed
    # every part of a form counts
    step = A.steps[0]
    for changed in (
        replace(A, text="{X} is alpha!"),
        replace(A, steps=(replace(step, tool="ground"),)),
        replace(A, steps=(replace(step, args={"about": "{X}", "text": "other"}),)),
        replace(A, steps=(replace(step, category="c-slow"),)),
        replace(A, answers="reason"),
    ):
        assert version_hash(None, seed, (changed, B), (), ()) != h, changed


def test_extend_appends_new_forms_to_trial():
    start = root(SEED)
    child, refused = extend(start, SEED, iter([A, B]))
    assert (child, refused) == (version(start.hash, trial=(A, B)), ())
    grandchild, refused = extend(child, SEED, [C, MEANS, BECAUSE, ANSWER])
    assert refused == ()
    assert grandchild == version(child.hash, trial=(A, B, C, MEANS, BECAUSE, ANSWER))
    assert extend(grandchild, SEED, []) == (grandchild, ())


def test_the_reasons_are_fixed_sentences():
    assert (ALREADY_KNOWN, WITHDRAWN_EARLIER, MALFORMED) == (
        "already known",
        "withdrawn earlier",
        "malformed",
    )


#: a version of SEED with one form of each status
HELD = version(root(SEED).hash, trial=(A,), live=(B,), withdrawn=(MEANS,))


@pytest.mark.parametrize(
    "candidate, reason",
    [
        (SLOW, ALREADY_KNOWN),  # the seed form's own text
        (renamed(SLOW, "Y"), ALREADY_KNOWN),  # one form with the seed's, to the kernel
        (A, ALREADY_KNOWN),
        (renamed(A, "Z"), ALREADY_KNOWN),
        (B, ALREADY_KNOWN),
        (renamed(B, "Z"), ALREADY_KNOWN),
        (MEANS, WITHDRAWN_EARLIER),
        (  # a withdrawn form does not come back with its slots renamed
            Form("{A} means {B}", (Step("mean", {"about": "{A}", "text": "{B}"}),)),
            WITHDRAWN_EARLIER,
        ),
        (
            Form("{X} is planted", (Step("plant", {"about": "{X}", "text": "x"}),)),
            MALFORMED,
        ),  # an unknown tool
        (Form("{X} is bare", (Step("hold", {"about": "{X}"}),)), MALFORMED),
        (Form("{X} is empty", ()), MALFORMED),
        (
            Form(
                "{X} is cited",
                (Step("hold", {"about": "{X}", "text": "x"}, "c-nowhere"),),
            ),
            MALFORMED,
        ),
        (replace(D, answers="reason"), MALFORMED),  # an answer form hold cannot be
        (replace(ANSWER, text="because of {Z} and {W}"), MALFORMED),
    ],
    ids=[
        "seed-text",
        "seed-skeleton",
        "trial-text",
        "trial-skeleton",
        "live-text",
        "live-skeleton",
        "withdrawn-text",
        "withdrawn-renamed-slots",
        "unknown-tool",
        "args",
        "no-steps",
        "unknown-category",
        "answer-tool",
        "answer-slots",
    ],
)
def test_extend_refuses_what_the_build_would_refuse(candidate: Form, reason: str):
    assert extend(HELD, SEED, [candidate]) == (HELD, ((candidate, reason),))


def test_extend_judges_candidates_in_order():
    child, refused = extend(
        HELD, SEED, [D, renamed(D, "Q"), C, D, renamed(SLOW, "W"), renamed(C, "R")]
    )
    assert child.trial == (A, D, C)
    assert refused == (
        (renamed(D, "Q"), ALREADY_KNOWN),  # the second of two equal candidates
        (D, ALREADY_KNOWN),
        (renamed(SLOW, "W"), ALREADY_KNOWN),
        (renamed(C, "R"), ALREADY_KNOWN),
    )
    assert (child.parent, child.live, child.withdrawn) == (HELD.hash, (B,), (MEANS,))
    # only an accepted candidate is known: a refused one holds nothing
    broken = replace(D, steps=(Step("plant", {"about": "{X}", "text": "x"}),))
    child, refused = extend(HELD, SEED, [broken, D])
    assert refused == ((broken, MALFORMED),)
    assert child == version(HELD.hash, trial=(A, D), live=(B,), withdrawn=(MEANS,))
    # so a second renamed copy of a withdrawn form is withdrawn earlier too, not already known
    copies = [
        Form("{A} means {B}", (Step("mean", {"about": "{A}", "text": "{B}"}),)),
        Form("{P} means {Q}", (Step("mean", {"about": "{P}", "text": "{Q}"}),)),
    ]
    assert extend(HELD, SEED, copies) == (
        HELD,
        tuple((copy, WITHDRAWN_EARLIER) for copy in copies),
    )


def test_extend_of_another_seed_raises():
    other = replace(SEED, forms=(SLOW, BECAUSE))
    with pytest.raises(SeedError, match="seed"):
        _ = extend(HELD, other, [D])


def test_after_extend_the_build_finds_no_structural_problem():
    """Whatever is offered, what a version teaches after ``extend`` is buildable: ``build_version`` never raises
    ``SeedError`` for structural reasons."""
    offered = [
        D,
        renamed(SLOW, "Y"),
        renamed(D, "Q"),
        Form("{X} is planted", (Step("plant", {"about": "{X}", "text": "x"}),)),
        ANSWER,
        renamed(ANSWER, "Z"),  # no {X}: the same text, refused as known
        Form(
            "because of {Z}",
            (Step("ground", {"about": ASKED_ABOUT, "text": "{Z}"}),),
            answers="reason",
        ),
        Form("{A} means {B}", (Step("mean", {"about": "{A}", "text": "{B}"}),)),
        BECAUSE,
        replace(C, answers="reason"),
        C,
    ]
    child, refused = extend(HELD, SEED, offered)
    assert len(refused) + len(child.trial) - len(HELD.trial) == len(offered)
    taught = (*SEED.forms, *child.live, *child.trial)
    assert structural_problems(replace(SEED, forms=taught)) == []


# -- promote --------------------------------------------------------------------------------------------------------

#: the names that stand for A in the ledger: two alternates of one construction
A_NAMES = ("alpha.t0000000001.0#v0", "alpha.t0000000001.0#v1")


def ledger(tmp_path: Path, *records: tuple[str, Grade, str]) -> Standing:
    standing = Standing(tmp_path / "interview" / "standing.json")
    for name, grade, person in records:
        standing.record([name, "np-bare"], grade, person)
    return standing


READY: tuple[tuple[str, Grade, str], ...] = (
    (A_NAMES[0], "elaborated_yes", "p-1"),
    (A_NAMES[0], "bare_yes", "p-2"),
)


@pytest.mark.parametrize(
    "records, names, where",
    [
        (READY, {A.text: A_NAMES}, "live"),
        (((A_NAMES[1], "rejection", "p-1"),), {A.text: A_NAMES}, "withdrawn"),
        (((A_NAMES[0], "bare_yes", "p-1"),), {A.text: A_NAMES}, "trial"),
        (
            (
                *READY,
                (A_NAMES[1], "rejection", "p-3"),
                (A_NAMES[1], "correction", "p-4"),
            ),
            {A.text: A_NAMES},
            "trial",
        ),
        (
            (
                (A_NAMES[0], "bare_yes", "p-1"),
                *((A_NAMES[1], "rejection", p) for p in ("p-2", "p-3")),
            ),
            {A.text: A_NAMES},
            "withdrawn",
        ),
        (READY, {}, "trial"),
        (READY, {A.text: ()}, "trial"),
    ],
    ids=[
        "ready",
        "failing",
        "neither",
        "a-ready-name-and-a-failing-name-judged-together",
        "failing-over-both-names",
        "no-entry-in-names",
        "no-names",
    ],
)
def test_promote_decides_each_trial_form(
    tmp_path: Path,
    records: tuple[tuple[str, Grade, str], ...],
    names: dict[str, tuple[str, ...]],
    where: str,
):
    standing = ledger(tmp_path, *records)
    v = version(root(SEED).hash, trial=(A, B))
    moved = promote(v, standing, names)
    placed = {
        "trial": moved.trial,
        "live": moved.live,
        "withdrawn": moved.withdrawn,
    }
    assert A in placed[where]
    assert moved.trial[-1] == B  # B has no standing: it stays on trial
    if where == "trial":
        assert moved is v
    else:
        assert moved.parent == v.hash
        assert moved.hash == version_hash(
            v.hash, v.seed_hash, moved.trial, moved.live, moved.withdrawn
        )


#: one form's two names, as the reviewer's sequence has them
T_NAMES = ("t.t1.0", "t.t1.0#v1")


@pytest.mark.parametrize(
    "records, where",
    [
        (
            (
                (T_NAMES[0], "elaborated_yes", "p-1"),
                (T_NAMES[0], "bare_yes", "p-2"),
                (T_NAMES[1], "rejection", "p-3"),
                (T_NAMES[1], "bare_yes", "p-4"),
            ),
            "trial",  # one name is ready on its own, but somebody rejected the form
        ),
        (
            ((T_NAMES[0], "elaborated_yes", "p-1"), (T_NAMES[1], "bare_yes", "p-2")),
            "live",  # two persons, each under one name
        ),
        (
            (
                (T_NAMES[0], "bare_yes", "p-1"),
                (T_NAMES[1], "bare_yes", "p-2"),
                *((T_NAMES[1], "rejection", p) for p in ("p-3", "p-4", "p-5")),
            ),
            "withdrawn",  # the failures on one name outnumber the yeses on both
        ),
        (
            (
                (T_NAMES[0], "rejection", "p-1"),
                (T_NAMES[1], "elaborated_yes", "p-2"),
                (T_NAMES[1], "bare_yes", "p-3"),
            ),
            "trial",  # one name fails on its own, the form does not
        ),
    ],
    ids=[
        "ready-name-with-a-rejection-on-the-other",
        "yeses-spread-over-names",
        "failures-outnumber-all-yeses",
        "failing-name-outweighed-by-the-other",
    ],
)
def test_promote_judges_a_form_over_all_its_names_together(
    tmp_path: Path, records: tuple[tuple[str, Grade, str], ...], where: str
):
    standing = Standing(tmp_path / "standing.json")
    for name, grade, person in records:
        standing.record([name], grade, person)
    v = version(root(SEED).hash, trial=(A,))
    moved = promote(v, standing, {A.text: T_NAMES})
    placed = {"trial": moved.trial, "live": moved.live, "withdrawn": moved.withdrawn}
    assert placed[where] == (A,)


def test_promote_moves_only_trial_forms(tmp_path: Path):
    """Live and withdrawn forms never move, whatever the ledger says; a seed form is in no tuple and stays in none."""
    standing = ledger(
        tmp_path,
        ("live.t1.0", "rejection", "p-1"),  # the live form is failing
        ("gone.t2.0", "elaborated_yes", "p-1"),  # the withdrawn form is ready
        ("gone.t2.0", "bare_yes", "p-2"),
        ("seed.t3.0", "rejection", "p-1"),  # so is a seed form failing
        *READY,
    )
    names = {
        B.text: ("live.t1.0",),
        C.text: ("gone.t2.0",),
        SLOW.text: ("seed.t3.0",),
        A.text: A_NAMES,
    }
    v = version(root(SEED).hash, trial=(A,), live=(B,), withdrawn=(C,))
    moved = promote(v, standing, names)
    assert (moved.trial, moved.live, moved.withdrawn) == ((), (B, A), (C,))
    assert all(
        SLOW.text != f.text for f in (*moved.trial, *moved.live, *moved.withdrawn)
    )


def test_promote_returns_v_when_nothing_moves(tmp_path: Path):
    standing = ledger(tmp_path, (A_NAMES[0], "bare_yes", "p-1"))
    v = version(root(SEED).hash, trial=(A, B), live=(C,))
    assert promote(v, standing, {A.text: A_NAMES, C.text: A_NAMES}) is v
    empty = root(SEED)
    assert promote(empty, ledger(tmp_path, *READY), {A.text: A_NAMES}) is empty


def test_child_is_a_superset_of_parent_live_forms(tmp_path: Path):
    """root, extend, promote, extend, promote: every earlier live form stays live, in order (a parent's live forms are
    the start of its child's), and each child names its parent."""
    names = {
        A.text: ("a.t1.0#v0",),
        B.text: ("b.t2.0",),
        C.text: ("c.t3.0",),
        D.text: ("d.t4.0",),
    }
    standing = Standing(tmp_path / "standing.json")

    def yes(name: str) -> None:
        standing.record([name], "elaborated_yes", "p-1")
        standing.record([name], "bare_yes", "p-2")

    chain = [root(SEED)]
    chain.append(grown(chain[-1], [A, B, C]))
    yes("c.t3.0")
    yes("a.t1.0#v0")
    chain.append(promote(chain[-1], standing, names))
    assert chain[-1].live == (A, C)  # in the order they were added, not graded
    chain.append(grown(chain[-1], [D]))
    yes("b.t2.0")
    standing.record(["d.t4.0"], "rejection", "p-3")
    chain.append(promote(chain[-1], standing, names))
    assert (chain[-1].trial, chain[-1].live, chain[-1].withdrawn) == (
        (),
        (A, C, B),
        (D,),
    )
    for parent, child in zip(chain, chain[1:], strict=False):
        assert child.parent == parent.hash
        assert child.live[: len(parent.live)] == parent.live
        assert {f.text for f in parent.live} <= {f.text for f in child.live}


# -- names, provisional fills and the seed check, without the engine -----------------------------------------------


def grammar_with(forms: dict[str, tuple[str, ...]], **fields: Any) -> Grammar:
    """A grammar for the record alone (its runtime is never touched unless ``fields`` gives one)."""
    given: dict[str, Any] = {
        "hash": "v-test",
        "runtime": None,
        "cited": {},
        "refused": [],
        "terms": (),
        "categories": {},
        **fields,
    }
    return Grammar(forms=forms, **given)


def test_standing_names_ties_each_form_to_its_names_in_the_ledger(tmp_path: Path):
    standing = Standing(tmp_path / "standing.json")
    for name in (
        "x.t1.0#v1",
        "x.t1.0",
        "x.t1.0#v0",
        "np-bare",
        "y.t2.0x",
        "z.t3.0#v2",
    ):
        standing.record([name], "bare_yes", "p-1")
    grammar = grammar_with(
        {
            A.text: ("x.t1.0",),
            B.text: ("y.t2.0",),
            C.text: (),
            D.text: ("w.t4.0", "z.t3.0"),
        }
    )
    assert standing_names(grammar, standing) == {
        A.text: ("x.t1.0", "x.t1.0#v0", "x.t1.0#v1"),
        B.text: (),
        C.text: (),
        D.text: ("z.t3.0#v2",),
    }


def test_trial_fill_is_provisional():
    """A grammar's reader marks a reading by a construction on trial; the fill it becomes is provisional, and the same
    reading by a construction not on trial is not. (A stub runtime: its reading applies ``taught.t0``.)"""
    from tests.interview.test_reader import HOLD_STEP, StubRuntime, Walk, claimed

    events = [Event("said", SESSION, PERSON, TOPIC, 1, text=SLOW_SENTENCE)]

    def fill_under(trial: frozenset[str]) -> Fill:
        runtime = claimed(StubRuntime(walk=Walk(HOLD_STEP)))
        reader = grammar_with({}, runtime=runtime, trial=trial).reader()
        try:
            state = fold(events, reader.read)
        finally:
            reader.close()
        [fill] = state.unattached  # a position waits for the topic's meaning
        return fill

    fill = fill_under(frozenset({"taught.t0"}))
    assert fill.receipt is not None and fill.receipt.trial
    assert (fill.source, fill.receipt.grammar, fill.provisional) == (
        "construction",
        "v-test",
        True,
    )
    assert fill_under(frozenset({"taught.t1"})).provisional is False
    assert fill_under(frozenset()).provisional is False


class UntouchableEngine:
    """An engine any use of which fails the test."""

    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"the engine was touched ({name})")


def test_build_version_refuses_another_seed_before_the_engine():
    v = grown(root(SEED), [MEANS])
    other = replace(SEED, forms=(SLOW, BECAUSE))
    with pytest.raises(SeedError, match="seed"):
        _ = build_version(other, v, UntouchableEngine())  # pyright: ignore[reportArgumentType]


def test_build_version_refuses_a_broken_version_without_quoting_it():
    """A version ``extend`` could not have made (hand-made here): the build's refusal is passed on as a fixed sentence,
    carrying no trace of the build's message, which quotes forms."""
    words = "an interviewee's own words"
    broken = Form(f"{{X}} is {words}", (Step("plant", {"about": "{X}", "text": "x"}),))
    for v in (
        version(root(SEED).hash, trial=(broken,)),
        version(root(SEED).hash, live=(renamed(SLOW, "Y"),)),
    ):
        with pytest.raises(SeedError) as raised:
            _ = build_version(SEED, v, UntouchableEngine())  # pyright: ignore[reportArgumentType]
        message = str(raised.value)
        assert v.hash in message
        assert words not in message and "slow" not in message and "{" not in message
        assert (raised.value.__cause__, raised.value.__context__) == (None, None)


# -- drop_refused ------------------------------------------------------------------------------------------------------


#: what the kernel reports for a form it examined and refused (an ordinary refusal), and a kernel fault
EXAMINED = "the form has no literal word"
FAULT = f"{KERNEL_RAISED}TimeoutError"


def test_drop_refused_withdraws_a_trial_form_the_kernel_refused():
    v = version(root(SEED).hash, trial=(A, B, D), live=(C,), withdrawn=(MEANS,))
    built = grammar_with(
        {SLOW.text: ("s",), A.text: ("a",), C.text: ("c",), D.text: ("d",)},
        hash=v.hash,
        refused=[(B.text, EXAMINED)],
    )
    child = drop_refused(v, built)
    assert (child.parent, child.trial, child.live, child.withdrawn) == (
        v.hash,
        (A, D),
        (C,),
        (MEANS, B),
    )
    assert child.hash == version_hash(v.hash, v.seed_hash, (A, D), (C,), (MEANS, B))
    # two refused: appended in trial order
    both = drop_refused(
        v,
        grammar_with(
            {C.text: ("c",), A.text: ("a",)},
            hash=v.hash,
            refused=[(D.text, EXAMINED), (B.text, EXAMINED)],
        ),
    )
    assert both.withdrawn == (MEANS, B, D) and both.trial == (A,)


@pytest.mark.parametrize(
    "forms, refused",
    [
        ({A.text: ("a",), C.text: ("c",)}, [(B.text, FAULT)]),  # a trial form: a fault
        (  # one ordinary refusal and one fault: nothing is withdrawn
            {C.text: ("c",)},
            [(A.text, EXAMINED), (B.text, FAULT)],
        ),
        ({A.text: ("a",), C.text: ("c",)}, []),  # absent from forms and refused alike
        ({A.text: ("a",), B.text: ("b",)}, [(C.text, FAULT)]),  # a live form: a fault
        ({A.text: ("a",), B.text: ("b",)}, []),  # a live form absent from both
    ],
    ids=[
        "trial-fault",
        "a-refusal-and-a-fault",
        "trial-absent-from-both",
        "live-fault",
        "live-absent-from-both",
    ],
)
def test_drop_refused_stops_when_the_build_did_not_finish(
    forms: dict[str, tuple[str, ...]], refused: list[tuple[str, str]]
):
    """A fault is something to stop on and build again after, never a verdict on a form."""
    v = version(root(SEED).hash, trial=(A, B), live=(C,))
    with pytest.raises(SeedError) as raised:
        _ = drop_refused(v, grammar_with(forms, hash=v.hash, refused=refused))
    message = str(raised.value)
    assert "build again" in message and v.hash in message
    assert not any(word in message for word in ("alpha", "beta", "gamma", "{"))


class _Draft:
    """What the kernel's ``teach`` gives for a form it accepts (no problems)."""

    def __init__(self, text: str) -> None:
        self.problems: list[str] = []
        self.draft_id: str = f"draft-{text}"


class _Spec:
    def __init__(self, id: str) -> None:
        self.id: str = id


def test_an_engine_fault_while_teaching_a_trial_form_withdraws_nothing(
    monkeypatch: pytest.MonkeyPatch,
):
    """The reviewer's sequence: teaching raises ``TimeoutError`` once on one trial form. ``drop_refused`` stops and the
    version keeps the form on trial; after a clean rebuild, ``drop_refused`` returns the version itself."""
    from contextlib import nullcontext

    from construction_games.seed import build

    faults = [D.text]  # the teaching of D raises once

    def teach(_store: object, _engine: object, request: Any, **_: object) -> _Draft:
        [text] = request.forms
        if text in faults:
            faults.remove(text)
            raise TimeoutError("the engine was slow")
        return _Draft(text)

    def confirm(
        _store: object, _engine: object, draft_id: str, **_: object
    ) -> list[_Spec]:
        return [_Spec(f"{draft_id}.0")]

    def unlocked(_runtime: object) -> nullcontext[None]:
        return nullcontext()

    monkeypatch.setattr(build, "claim_engine", unlocked)
    monkeypatch.setattr(build, "teach", teach)
    monkeypatch.setattr(build, "confirm", confirm)
    v = grown(root(SEED), [A, D])
    # argument=None: a fake engine cannot read the argument file's examples; this test is about teach's faults
    faulty = build_version(SEED, v, object(), argument=None)  # pyright: ignore[reportArgumentType]
    assert faulty.refused == [(D.text, f"{KERNEL_RAISED}TimeoutError")]
    assert D.text not in faulty.forms
    with pytest.raises(SeedError, match="build again"):
        _ = drop_refused(v, faulty)
    assert v.trial == (A, D) and v.withdrawn == ()
    clean = build_version(SEED, v, object(), argument=None)  # pyright: ignore[reportArgumentType]
    assert clean.refused == [] and D.text in clean.forms
    assert drop_refused(v, clean) is v


def test_drop_refused_returns_v_when_the_kernel_refused_none():
    v = version(root(SEED).hash, trial=(A,), live=(C,))
    assert (
        drop_refused(v, grammar_with({A.text: ("a",), C.text: ("c",)}, hash=v.hash))
        is v
    )
    start = root(SEED)
    assert (
        drop_refused(start, grammar_with({SLOW.text: ("s",)}, hash=start.hash)) is start
    )


def test_drop_refused_needs_this_versions_build():
    v = version(root(SEED).hash, trial=(A,))
    with pytest.raises(ValueError, match="build"):
        _ = drop_refused(v, grammar_with({}, hash=root(SEED).hash))


def test_drop_refused_stops_on_a_live_form_the_kernel_no_longer_accepts():
    v = version(root(SEED).hash, trial=(A,), live=(C,))
    with pytest.raises(SeedError) as raised:
        _ = drop_refused(
            v, grammar_with({A.text: ("a",)}, hash=v.hash, refused=[(C.text, EXAMINED)])
        )
    assert "gamma" not in str(raised.value) and "live" in str(raised.value)


# -- the directory ----------------------------------------------------------------------------------------------------


def chain_of(*steps: Iterable[Form]) -> list[GrammarVersion]:
    """root, then one extend per step."""
    out = [root(SEED)]
    for forms in steps:
        out.append(grown(out[-1], forms))
    return out


def listing(directory: Path) -> list[str]:
    return sorted(os.listdir(directory))


def test_save_and_load_round_trip(tmp_path: Path):
    store = Versions(tmp_path / "versions")
    v0, v1 = chain_of([A, ANSWER, BECAUSE])
    for v in (v0, v1):
        store.save(v)
        loaded = store.load(v.hash)
        assert loaded == v
        assert isinstance(loaded.trial, tuple)
    again = Versions(tmp_path / "versions")
    assert again.load(v1.hash) == v1 and again.head() == v1
    assert listing(tmp_path / "versions") == sorted(
        ["HEAD", f"{v0.hash}.json", f"{v1.hash}.json"]
    )


def test_old_version_loads_after_a_new_one_is_saved(tmp_path: Path):
    store = Versions(tmp_path / "versions")
    v0, v1, v2 = chain_of([A, B], [C])
    store.save(v0)
    store.save(v1)
    first = (tmp_path / "versions" / f"{v1.hash}.json").read_bytes()
    store.save(v2)
    assert store.load(v1.hash) == v1
    assert store.load(v0.hash) == v0
    assert (tmp_path / "versions" / f"{v1.hash}.json").read_bytes() == first


def test_head_follows_each_save(tmp_path: Path):
    directory = tmp_path / "versions"
    store = Versions(directory)
    assert store.head() is None
    assert not directory.exists()  # reading writes nothing
    for v in chain_of([A], [B], [C]):
        store.save(v)
        assert store.head() == v
        assert (directory / "HEAD").read_text(encoding="utf-8").strip() == v.hash


def test_saving_the_head_again_is_a_no_op(tmp_path: Path):
    directory = tmp_path / "versions"
    store = Versions(directory)
    v0, v1 = chain_of([A])
    store.save(v0)
    store.save(v1)

    def files() -> dict[str, tuple[int, int]]:
        stats = {name: (directory / name).stat() for name in listing(directory)}
        return {name: (s.st_ino, s.st_mtime_ns) for name, s in stats.items()}

    before = files()
    store.save(v1)
    assert files() == before
    assert store.head() == v1


def test_a_save_that_is_not_a_child_of_the_head_raises(tmp_path: Path):
    directory = tmp_path / "versions"
    store = Versions(directory)
    v0, v1, v2 = chain_of([A], [B])
    with pytest.raises(ValueError, match="head"):
        store.save(v1)  # the directory has no head: only a version with no parent
    assert not directory.exists()
    store.save(v0)
    store.save(v1)
    before = {name: (directory / name).read_bytes() for name in listing(directory)}
    sibling = grown(v0, [C])
    for refused in (sibling, v0, grown(v2, [D])):
        with pytest.raises(ValueError, match="head"):
            store.save(refused)
    # a hash that is not its content's, and a child growing from another seed
    with pytest.raises(ValueError, match="hash"):
        store.save(replace(v2, trial=(*v2.trial, D)))
    with pytest.raises(ValueError, match="seed"):
        store.save(version(v1.hash, trial=(A, B), seed_hash="another seed"))
    assert {
        name: (directory / name).read_bytes() for name in listing(directory)
    } == before
    store.save(v2)
    assert store.head() == v2


def test_a_child_keeps_every_form_of_its_parent(tmp_path: Path):
    """The parent's live and withdrawn forms start the child's, every form of the parent is in the child, and the seed
    is the parent's."""
    directory = tmp_path / "versions"
    store = Versions(directory)
    start = root(SEED)
    store.save(start)
    parent = version(start.hash, trial=(B,), live=(A,), withdrawn=(MEANS,))
    store.save(parent)
    before = {name: (directory / name).read_bytes() for name in listing(directory)}
    for broken in (
        version(
            parent.hash, trial=(B, MEANS)
        ),  # drops a live form, brings a withdrawn one back
        version(
            parent.hash, trial=(B,), live=(D, A), withdrawn=(MEANS,)
        ),  # live not a prefix
        version(parent.hash, live=(A,), withdrawn=(B, MEANS)),  # withdrawn not a prefix
        version(parent.hash, live=(A,), withdrawn=(MEANS,)),  # a trial form vanished
    ):
        with pytest.raises(ValueError, match="parent"):
            store.save(broken)
    assert {
        name: (directory / name).read_bytes() for name in listing(directory)
    } == before
    promoted = version(parent.hash, trial=(D,), live=(A, B), withdrawn=(MEANS,))
    store.save(promoted)
    assert store.head() == promoted
    other = Versions(tmp_path / "other")
    withdrawn = version(parent.hash, live=(A,), withdrawn=(MEANS, B))
    for v in (start, parent, withdrawn):
        other.save(v)
    assert other.head() == withdrawn


def test_each_write_is_fsynced_and_the_directory_after_its_rename(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """So a power cut cannot keep HEAD and lose the version file it names."""
    import stat

    directory = tmp_path / "versions"
    store = Versions(directory)
    v0, v1 = chain_of([A])
    store.save(v0)
    events: list[str] = []
    real_fsync, real_replace = os.fsync, os.replace

    def fsync(fd: int) -> None:
        events.append(
            "fsync dir" if stat.S_ISDIR(os.fstat(fd).st_mode) else "fsync file"
        )
        real_fsync(fd)

    def replace_file(source: str, target: str | Path) -> None:
        events.append(f"rename {Path(target).name}")
        real_replace(source, target)

    monkeypatch.setattr(os, "fsync", fsync)
    monkeypatch.setattr(os, "replace", replace_file)
    store.save(v1)
    assert events == [
        "fsync file",
        f"rename {v1.hash}.json",
        "fsync dir",
        "fsync file",
        "rename HEAD",
        "fsync dir",
    ]


def test_a_form_in_two_tuples_is_refused(tmp_path: Path):
    store = Versions(tmp_path / "versions")
    store.save(root(SEED))
    for broken in (
        version(root(SEED).hash, trial=(A,), live=(A,)),
        version(root(SEED).hash, live=(B,), withdrawn=(replace(B, answers="reason"),)),
        version(root(SEED).hash, trial=(A, A)),
    ):
        with pytest.raises(ValueError, match="more than once"):
            store.save(broken)
    assert store.head() == root(SEED)


def write_version(directory: Path, name: str, content: dict[str, Any]) -> None:
    _ = (directory / f"{name}.json").write_text(json.dumps(content), encoding="utf-8")


def test_a_tampered_file_raises_on_load(tmp_path: Path):
    directory = tmp_path / "versions"
    store = Versions(directory)
    v0, v1 = chain_of([A])
    store.save(v0)
    store.save(v1)
    path = directory / f"{v1.hash}.json"
    original = json.loads(path.read_text(encoding="utf-8"))
    tampered = json.loads(json.dumps(original))
    tampered["trial"][0]["text"] = "{X} is something else"
    cases: list[str | dict[str, Any]] = [
        tampered,
        {**original, "trial": []},  # a form taken out, the hash field left
        {**original, "hash": "0" * 64},  # the hash field changed too
        json.loads(
            (directory / f"{v0.hash}.json").read_text(encoding="utf-8")
        ),  # another version's content
        {**original, "extra": 1},
        {k: v for k, v in original.items() if k != "withdrawn"},
        {**original, "trial": [{"text": A.text, "steps": "hold", "answers": None}]},
        {**original, "trial": [{**original["trial"][0], "answers": 3}]},
        "[]",
        "{not json",
        "\udcff",
    ]
    for content in cases:
        if isinstance(content, str):
            _ = path.write_bytes(content.encode("utf-8", "surrogateescape"))
        else:
            write_version(directory, v1.hash, content)
        with pytest.raises(ValueError, match="version"):
            _ = store.load(v1.hash)
        with pytest.raises(ValueError, match="version"):
            _ = store.head()  # the head is that version
        with pytest.raises(ValueError):
            store.save(grown(v1, [B]))  # nothing is built on it
    assert store.load(v0.hash) == v0


def test_an_unknown_hash_raises_key_error(tmp_path: Path):
    store = Versions(tmp_path / "versions")
    v0, v1 = chain_of([A])
    store.save(v0)
    outside = tmp_path / "outside.json"
    _ = outside.write_text("{}", encoding="utf-8")
    for unknown in (
        v1.hash,
        "0" * 64,
        v0.hash.upper(),
        "../outside",
        "HEAD",
        "",
        v0.hash + "\n",
    ):
        with pytest.raises(KeyError):
            _ = store.load(unknown)


def test_a_head_that_names_no_version_raises(tmp_path: Path):
    directory = tmp_path / "versions"
    store = Versions(directory)
    v0, v1 = chain_of([A])
    store.save(v0)
    for content in (f"{v1.hash}\n", "not a hash\n", ""):
        _ = (directory / "HEAD").write_text(content, encoding="utf-8")
        with pytest.raises(ValueError, match="HEAD"):
            _ = store.head()
        with pytest.raises(ValueError, match="HEAD"):
            store.save(v0)  # a broken history never starts over


def test_a_torn_temporary_file_is_ignored(tmp_path: Path):
    directory = tmp_path / "versions"
    store = Versions(directory)
    v0, v1, v2 = chain_of([A], [B])
    store.save(v0)
    store.save(v1)
    # what a crash in the middle of a write leaves: a temporary file beside the real ones
    _ = (directory / f".{v2.hash}.json.x1y2z3.tmp").write_text(
        '{"hash": "', encoding="utf-8"
    )
    _ = (directory / ".HEAD.a1b2c3.tmp").write_text(v2.hash[:10], encoding="utf-8")
    assert store.head() == v1
    assert store.load(v1.hash) == v1
    with pytest.raises(KeyError):
        _ = store.load(v2.hash)
    store.save(v2)
    assert store.head() == v2 and store.load(v2.hash) == v2


def test_a_version_file_written_before_a_crash_is_kept_not_rewritten(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """A crash after the version file and before HEAD: the head is still the parent; saving again moves HEAD and
    leaves the version file as it was."""
    directory = tmp_path / "versions"
    store = Versions(directory)
    v0, v1 = chain_of([A])
    store.save(v0)
    real = os.replace

    def crash_on_head(source: str, target: str | Path) -> None:
        if Path(target).name == "HEAD":
            raise OSError("power cut")
        real(source, target)

    monkeypatch.setattr(os, "replace", crash_on_head)
    with pytest.raises(OSError, match="power cut"):
        store.save(v1)
    monkeypatch.setattr(os, "replace", real)
    assert store.head() == v0
    assert listing(directory) == sorted(["HEAD", f"{v0.hash}.json", f"{v1.hash}.json"])
    written = (directory / f"{v1.hash}.json").stat()
    store.save(v1)
    assert store.head() == v1
    kept = (directory / f"{v1.hash}.json").stat()
    assert (kept.st_ino, kept.st_mtime_ns) == (written.st_ino, written.st_mtime_ns)


def test_nothing_is_written_outside_the_directory(tmp_path: Path):
    directory = tmp_path / "data" / "interview" / "versions"
    store = Versions(directory)
    for v in chain_of([A, B], [C]):
        store.save(v)
    written = [p for p in tmp_path.rglob("*") if p.is_file()]
    assert written and all(p.parent == directory for p in written)


# -- on the engine --------------------------------------------------------------------------------------------------


def applied(grammar: Grammar, text: str) -> tuple[str, ...]:
    """The construction names on the receipt of the one effect ``text`` reads to."""
    reader = grammar.reader()
    try:
        [found] = reader.read(text)
    finally:
        reader.close()
    [effect] = found.effects
    return effect.receipt.constructions


def taught_ids(grammar: Grammar, form: Form) -> tuple[str, ...]:
    """The spec ids of the live constructions the kernel's teach made for ``form``."""
    return tuple(
        sorted(
            s.id
            for s in grammar.runtime.store.live()
            if s.provenance.get(FORM) == form.text
        )
    )


@pytest.mark.needs_fcg
def test_spec_ids_are_stable_across_builds(interview_engine: Any):
    """The same form taught in two separately built grammars gets the same spec ids, and a sentence it reads carries
    names that map to those ids in both; taught after another form, too (what the standing ledger relies on)."""
    built: list[tuple[Grammar, tuple[str, ...]]] = []
    for trial in ([MEANS], [MEANS], [BECAUSE, MEANS]):
        grammar = build_grammar(SEED, interview_engine, trial)
        # read before the next build: a grammar is valid until another one is built on its engine
        built.append((grammar, applied(grammar, MEANS_SENTENCE)))
    (first, _), (second, _), (later, _) = built
    ids = taught_ids(first, MEANS)
    assert ids, "the form was not taught"
    assert taught_ids(second, MEANS) == ids
    assert taught_ids(later, MEANS) == ids
    for grammar, names in built:
        assert grammar.refused == []
        assert tuple(sorted(grammar.forms[MEANS.text])) == ids
        assert {spec_id(n) for n in names} & set(ids), names
    # every taught form is in ``forms``, with or without categories
    assert list(first.forms) == [SLOW.text, MEANS.text]
    assert list(later.forms) == [SLOW.text, BECAUSE.text, MEANS.text]
    assert first.forms[SLOW.text] == taught_ids(first, SLOW)


def folded(grammar: Grammar, events: list[Event]) -> SessionState:
    reader = grammar.reader()
    try:
        return fold(events, reader.read)
    finally:
        reader.close()


def every(state: SessionState) -> list[Fill]:
    return [*(f for fills in state.fills.values() for f in fills), *state.unattached]


#: one session's log, folded again under each version
LOG = [
    Event("said", SESSION, PERSON, TOPIC, 1, text=f"{MEANS_SENTENCE}."),
    Event("said", SESSION, PERSON, TOPIC, 2, text=f"{SLOW_SENTENCE}."),
]


@pytest.mark.needs_fcg
def test_a_trial_form_reads_provisionally_until_it_goes_live(
    interview_engine: Any, tmp_path: Path
):
    trial = grown(root(SEED), [MEANS])
    grammar = build_version(SEED, trial, interview_engine)
    assert (grammar.hash, grammar.refused) == (trial.hash, [])
    assert grammar.trial == frozenset(grammar.forms[MEANS.text]) != frozenset()
    state = folded(grammar, LOG)
    meaning = state.current("meaning", TOPIC)
    position = state.current("position", "onboarding")
    assert meaning is not None and meaning.receipt is not None
    assert (meaning.text, meaning.source, meaning.provisional) == (
        "nobody owns it",
        "construction",
        True,
    )
    assert meaning.receipt.grammar == trial.hash
    assert position is not None and position.provisional is False  # the seed's form

    standing = Standing(tmp_path / "interview" / "standing.json")
    standing.record(meaning.receipt.constructions, "elaborated_yes", "p-1")
    standing.record(meaning.receipt.constructions, "bare_yes", "p-2")
    names = standing_names(grammar, standing)
    assert names[MEANS.text] and all(
        spec_id(n) in grammar.forms[MEANS.text] for n in names[MEANS.text]
    )
    assert names[SLOW.text] == ()  # the seed's form was never graded here
    live = promote(trial, standing, names)
    assert (live.parent, live.trial, live.live) == (trial.hash, (), (MEANS,))

    rebuilt = build_version(SEED, live, interview_engine)
    assert (rebuilt.hash, rebuilt.trial) == (live.hash, frozenset())
    assert rebuilt.forms[MEANS.text] == grammar.forms[MEANS.text]
    again = folded(rebuilt, LOG).current("meaning", TOPIC)
    assert again is not None and again.receipt is not None
    assert (again.text, again.provisional, again.receipt.grammar) == (
        "nobody owns it",
        False,
        live.hash,
    )
    # two versions that teach the same forms with other statuses give other receipts
    assert again.receipt.constructions == meaning.receipt.constructions
    assert again.receipt != meaning.receipt


@pytest.mark.needs_fcg
def test_a_withdrawn_form_no_longer_reads(interview_engine: Any, tmp_path: Path):
    trial = grown(root(SEED), [MEANS])
    grammar = build_version(SEED, trial, interview_engine)
    meaning = folded(grammar, LOG).current("meaning", TOPIC)
    assert meaning is not None and meaning.receipt is not None
    standing = Standing(tmp_path / "standing.json")
    standing.record(meaning.receipt.constructions, "rejection", "p-1")
    withdrawn = promote(trial, standing, standing_names(grammar, standing))
    assert (withdrawn.trial, withdrawn.live, withdrawn.withdrawn) == ((), (), (MEANS,))

    rebuilt = build_version(SEED, withdrawn, interview_engine)
    assert MEANS.text not in rebuilt.forms and rebuilt.trial == frozenset()
    state = folded(rebuilt, LOG)
    assert state.current("meaning", TOPIC) is None
    assert [f.text for f in every(state)] == ["too slow"]  # the seed's form still reads
    assert state.gaps == [(1, None)]


@pytest.mark.needs_fcg
def test_a_trial_answer_form_reads_provisionally(interview_engine: Any):
    """An answer form on trial is recorded like a main form: its reading, when its state was asked, is provisional."""
    v = grown(root(SEED), [ANSWER])
    grammar = build_version(SEED, v, interview_engine)
    assert grammar.refused == []
    assert grammar.answer_specs == frozenset(grammar.forms[ANSWER.text])
    assert grammar.trial == frozenset(grammar.forms[ANSWER.text]) != frozenset()
    events = [
        Event("said", SESSION, PERSON, TOPIC, 1, text=f"{SLOW_SENTENCE}."),
        Event("asked", SESSION, PERSON, TOPIC, 2, state="reason", about="onboarding"),
        Event("said", SESSION, PERSON, TOPIC, 3, text="because of the handoffs"),
    ]
    entries = {f.state: f for f in every(folded(grammar, events))}
    assert set(entries) == {"position", "reason"}
    assert (entries["reason"].text, entries["reason"].provisional) == ("handoffs", True)
    assert entries["position"].provisional is False


@pytest.mark.needs_fcg
def test_a_trial_form_the_kernel_refuses_is_withdrawn(interview_engine: Any):
    """A form with no literal word passes ``extend`` (it is structurally sound) and the kernel refuses it at build time:
    ``drop_refused`` takes it off trial, and the next build teaches the rest."""
    no_word = Form("{X}!", (Step("hold", {"about": "{X}", "text": "fine"}),))
    v = grown(root(SEED), [no_word, MEANS])
    grammar = build_version(SEED, v, interview_engine)
    assert [text for text, _ in grammar.refused] == [no_word.text]
    assert no_word.text not in grammar.forms
    child = drop_refused(v, grammar)
    assert (child.parent, child.trial, child.withdrawn) == (
        v.hash,
        (MEANS,),
        (no_word,),
    )
    rebuilt = build_version(SEED, child, interview_engine)
    assert rebuilt.refused == [] and drop_refused(child, rebuilt) is child


def receipt_names(grammar: Grammar, text: str) -> tuple[str, ...]:
    """The construction names on the receipt ``text`` reads to (one sentence: every effect shares it)."""
    reader = grammar.reader()
    try:
        [found] = reader.read(text)
    finally:
        reader.close()
    receipts = {effect.receipt for effect in found.effects}
    assert len(receipts) == 1, text
    return receipts.pop().constructions


@pytest.mark.needs_fcg
def test_every_reading_of_a_form_names_its_own_spec_ids(interview_engine: Any):
    """Each sentence a form reads carries names that map to that form's spec ids and to no other form's: the ledger's
    grades for a form land only under its names (how many names that is, the report records)."""
    grammar = build_version(SEED, grown(root(SEED), [MEANS, BECAUSE]), interview_engine)
    assert grammar.refused == []
    sentences = {
        MEANS.text: (
            MEANS_SENTENCE,
            "ownership means control",
            "a protocol means shared rules for everyone",
        ),
        BECAUSE.text: (
            "onboarding is too slow because of the docs",
            "the review is too slow because of the handoffs",
        ),
    }
    for text, said in sentences.items():
        ids = set(grammar.forms[text])
        others = {i for t, held in grammar.forms.items() if t != text for i in held}
        for sentence in said:
            names = receipt_names(grammar, sentence)
            assert any(spec_id(n) in ids for n in names), (sentence, names)
            assert not any(spec_id(n) in others for n in names), (sentence, names)
