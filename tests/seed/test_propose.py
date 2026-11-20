"""The seed proposer: chunking a work, keeping only what can be verified from a proposer's readings, the cache, the
model proposer (scripted through ``httpx.MockTransport``: no test makes a network call) and the command line. Works,
quotations and sentences are invented; ``texts`` is always given, so no work in the bibliography is opened.

The package's chat guard (``guards.no_chat_calls``, autouse through ``tests/seed/conftest.py``) patches
``httpx.HTTPTransport``, which ``httpx.MockTransport`` is not: a scripted ``/chat/completions`` request goes to the mock
and is never sent or recorded (``test_model_proposer_sends_one_request_per_chunk`` checks)."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import traceback
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import httpx
import pytest

from construction_games.interview.reader import ASKED_ABOUT
from construction_games.interview.schema import STATES, TOPICS, load_catalogue
from construction_games.seed import build, propose, texts
from construction_games.seed.build import build_grammar
from construction_games.seed.model import (
    Category,
    Form,
    Seed,
    Source,
    Step,
    Term,
    dump_seed,
    load_seed,
    quote_sha256,
    structural_problems,
)
from construction_games.seed.propose import Dropped, ModelProposer, chunks, propose_seed
from construction_games.seed.texts import (
    SeedError,
    Work,
    load_bibliography,
    verify_quote,
)


def _no_space(text: str) -> str:
    return re.sub(r"\s", "", text)


def paragraph(n: int, words: int) -> str:
    """An invented paragraph of ``words`` words in sentences of six."""
    out = [f"orchard{n}w{i}" for i in range(words)]
    for i in range(5, words, 6):
        out[i] += "."
    return " ".join(out)


# -- chunks ----------------------------------------------------------------------------------------------------------


LONG = "\n\n".join(
    [paragraph(1, 40), paragraph(2, 120), paragraph(3, 15), paragraph(4, 900)]
)


def test_chunks_join_back_up_to_whitespace():
    text = "  A first line\nof one paragraph.\n\n\n   \nA second.\n \nA third.  \n"
    assert _no_space("".join(chunks(text, 30))) == _no_space(text)
    assert _no_space("".join(chunks(LONG, 500))) == _no_space(LONG)
    assert chunks("", 10) == [] and chunks(" \n\n \n", 10) == []


def test_chunks_respect_size():
    for size in (50, 500, 2000, 6000):
        found = chunks(LONG, size)
        assert found and all(0 < len(chunk) <= size for chunk in found), size
    assert len(LONG) > 6000 and len(chunks(LONG)) > 1
    assert chunks("a.\n\nb.") == ["a.\n\nb."]  # all of it fits the default 6,000


def test_chunks_never_split_a_paragraph_that_fits():
    paragraphs = LONG.split("\n\n")
    found = chunks(LONG, 2000)
    for p in paragraphs[:3]:  # the fourth is longer than 2,000 characters
        assert len(p) <= 2000
        assert sum(p in chunk for chunk in found) == 1
    # two short paragraphs share a chunk when they fit together
    assert chunks("one.\n\ntwo.\n\nthree.", 11) == ["one.\n\ntwo.", "three."]


def test_chunks_split_an_oversize_paragraph_on_sentence_ends_then_hard():
    big = paragraph(4, 900)
    found = chunks(big, 400)
    assert len(found) > 1 and all(len(chunk) <= 400 for chunk in found)
    assert all(chunk.endswith(".") for chunk in found[:-1])  # cut after a sentence
    assert _no_space("".join(found)) == _no_space(big)
    # a sentence longer than the size is cut between words, a word longer than it anywhere
    sentence = " ".join(f"word{i}" for i in range(60))
    assert all(len(c) <= 50 and not c.startswith(" ") for c in chunks(sentence, 50))
    assert " ".join(chunks(sentence, 50)).split() == sentence.split()
    word = "x" * 25
    assert chunks(word, 10) == ["x" * 10, "x" * 10, "x" * 5]


# -- the invented works and a scripted proposer ----------------------------------------------------------------------


def work(id: str) -> Work:
    """A work whose text the tests pass in ``texts``: its path and sha256 are never read."""
    return Work(
        id,
        f"{id}, an invented work",
        Path(f"/nonexistent/{id}.txt"),
        "0" * 64,
        "invented",
    )


ALPHA, BETA, LONG_WORK = work("w-alpha"), work("w-beta"), work("w-long")
WALNUT = (
    " ".join(
        ["Every season the growers meet under the old walnut tree to settle the ledger"]
        * 5
    )
    + "."
)
ALPHA_TEXT = (
    "The orchard cooperative keeps one ledger for every grower.\n\n"
    "A grower who shares her ladders gains more than she lends.\n\n"
    "Cosmo-local means designing together across the world and building close to home.\n\n"
    "Nobody should own the irrigation channels, because water belongs to the valley.\n\n"
    "Central depots make every repair slow.\n\n" + WALNUT
)
BETA_TEXT = (
    "In the river towns, cosmo-local names the habit of copying a neighbour's tool and improving it.\n\n"
    "A depot in every village keeps repairs quick."
)
LONG_TEXT = (
    ALPHA_TEXT + "\n\n" + paragraph(9, 1200)
)  # three chunks of at most 6,000 characters
TEXTS = {ALPHA.id: ALPHA_TEXT, BETA.id: BETA_TEXT, LONG_WORK.id: LONG_TEXT}
LEDGER = "keeps one ledger for every grower"
LADDERS = "A grower who shares her ladders gains more than she lends."
CHANNELS = "Nobody should own the irrigation channels"
DEPOTS = "Central depots make every repair slow."
COSMO_A = (
    "Cosmo-local means designing together across the world and building close to home."
)
COSMO_B = "cosmo-local names the habit of copying a neighbour’s tool and improving it"
VILLAGE = "A depot in every village keeps repairs quick."
NOT_FOUND = propose.NOT_FOUND


class Scripted:
    """A proposer that answers each call with the next scripted reply (a proposal, any other value, or an exception to
    raise) and records each call as ``(work id, chunk, topics)``."""

    def __init__(self, *replies: Any) -> None:
        self.replies: list[Any] = list(replies)
        self.calls: list[tuple[str, str, tuple[str, ...]]] = []

    def propose(self, work: Work, chunk: str, topics: Sequence[str]) -> Any:
        self.calls.append((work.id, chunk, tuple(topics)))
        if not self.replies:
            raise AssertionError(f"no reply scripted for call {len(self.calls)}")
        reply = self.replies.pop(0)
        if isinstance(reply, BaseException):
            raise reply
        return reply


def cat(
    key: Any,
    quote: Any,
    *,
    label: Any = None,
    topic: Any = "decentralization",
    state: Any = "position",
    opposes: Any = (),
    **fields: Any,
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "key": key,
        "topic": topic,
        "state": state,
        "label": f"label {key}" if label is None else label,
        "claim": f"the claim of {key}",
        "passage": "the first page",
        "quote": quote,
        "opposes": list(opposes) if isinstance(opposes, (list, tuple)) else opposes,
    }
    row.update(fields)
    return row


def proposal(
    *categories: Any, forms: Sequence[Any] = (), terms: Sequence[Any] = ()
) -> dict[str, Any]:
    return {"categories": list(categories), "forms": list(forms), "terms": list(terms)}


def run(
    *replies: Any, works: Sequence[Work] = (ALPHA,), **options: Any
) -> tuple[Seed, list[Dropped]]:
    return propose_seed(list(works), Scripted(*replies), None, texts=TEXTS, **options)


def cid(
    work: Work, label: str, topic: str = "decentralization", state: str = "position"
) -> str:
    return f"{work.id}.{topic}.{state}.{label}"


# -- categories ------------------------------------------------------------------------------------------------------


def test_a_verified_category_is_kept_with_its_work_and_a_deterministic_id():
    seed, dropped = run(proposal(cat("c1", LEDGER, label="One ledger, every grower!")))
    assert dropped == []
    assert seed.categories == (
        Category(
            id="w-alpha.decentralization.position.one-ledger-every-grower",
            topic="decentralization",
            state="position",
            label="One ledger, every grower!",
            claim="the claim of c1",
            sources=(
                Source(
                    work="w-alpha",
                    passage="the first page",
                    quote=LEDGER,
                    quote_sha256=quote_sha256(LEDGER),
                ),
            ),
        ),
    )


def test_entry_with_unverifiable_quote_is_dropped():
    assert WALNUT in ALPHA_TEXT and len(WALNUT) > 300
    seed, dropped = run(
        proposal(
            cat("c1", "the orchard keeps a ledger for each grower", label="paraphrase"),
            cat("c2", WALNUT, label="too long"),
            cat("c3", VILLAGE, label="another work"),  # in w-beta's text, not w-alpha's
            cat("c4", LADDERS, label="kept"),
        ),
        proposal(),
        works=(ALPHA, BETA),
    )
    assert [c.label for c in seed.categories] == ["kept"]
    assert dropped == [
        Dropped("w-alpha", 1, "category", "paraphrase", NOT_FOUND),
        Dropped(
            "w-alpha",
            1,
            "category",
            "too long",
            propose.QUOTE_TOO_LONG,
        ),
        Dropped("w-alpha", 1, "category", "another work", NOT_FOUND),
    ]


@pytest.mark.parametrize(
    ("fields", "reason"),
    [
        ({"topic": "gardening"}, propose.UNKNOWN_TOPIC),
        (
            {"topic": "ethereum"},
            propose.UNKNOWN_TOPIC,
        ),  # a known topic, but not asked for
        ({"state": "belief"}, propose.UNKNOWN_STATE),
        ({"label": ""}, propose.FIELD_MISSING),
        ({"claim": None}, propose.FIELD_MISSING),
        ({"passage": 7}, propose.FIELD_MISSING),
        ({"quote": ["a", "list"]}, propose.FIELD_MISSING),
        ({"key": 5}, propose.FIELD_MISSING),
        ({"key": {"a": 1}}, propose.FIELD_MISSING),
        ({"topic": ["decentralization"]}, propose.FIELD_MISSING),
        ({"opposes": "c9"}, propose.FIELD_MISSING),
        ({"opposes": [1, 2]}, propose.FIELD_MISSING),
        ({"label": "?!…"}, propose.NO_ID),
    ],
)
def test_a_category_with_a_bad_field_is_dropped(fields: dict[str, Any], reason: str):
    row = cat("c1", LEDGER, label="the ledger")
    row.update(fields)
    seed, dropped = run(proposal(row), topics=("decentralization", "cosmolocalism"))
    assert seed.categories == ()
    [drop] = dropped
    assert (drop.work, drop.chunk, drop.kind) == ("w-alpha", 1, "category")
    assert drop.reason == reason, drop.reason
    assert drop.what == (row["label"] if isinstance(row["label"], str) else "")


def test_a_category_missing_a_field_is_dropped():
    for field in ("key", "topic", "state", "label", "claim", "passage", "quote"):
        row = cat("c1", LEDGER, label="the ledger")
        del row[field]
        seed, [drop] = run(proposal(row))
        assert seed.categories == () and drop.reason == propose.FIELD_MISSING, field
    row = cat("c1", LEDGER, label="the ledger")
    del row["opposes"]  # opposes may be left out
    seed, dropped = run(proposal(row))
    assert len(seed.categories) == 1 and dropped == []


def test_topics_outside_the_schema_and_works_without_text_are_refused_before_any_call():
    proposer = Scripted(proposal())
    with pytest.raises(SeedError, match="gardening"):
        _ = propose_seed([ALPHA], proposer, None, texts=TEXTS, topics=("gardening",))
    with pytest.raises(SeedError, match="w-gamma"):
        _ = propose_seed([ALPHA, work("w-gamma")], proposer, None, texts=TEXTS)
    with pytest.raises(SeedError, match="w-alpha"):
        _ = propose_seed([ALPHA, ALPHA], proposer, None, texts=TEXTS)  # one work twice
    assert proposer.calls == []


def test_a_key_used_twice_in_one_chunk_drops_both_categories():
    seed, dropped = run(
        proposal(
            cat("c1", LEDGER, label="the ledger"),
            cat("c1", LADDERS, label="the ladders"),
            cat("c2", CHANNELS, label="the channels", opposes=["c1"]),
        )
    )
    assert [c.label for c in seed.categories] == ["the channels"]
    assert seed.categories[0].opposes == ()  # the ambiguous key names nothing
    reason = propose.KEY_TWICE
    assert dropped == [
        Dropped("w-alpha", 1, "category", "the ledger", reason),
        Dropped("w-alpha", 1, "category", "the ladders", reason),
    ]


def test_duplicate_categories_are_merged_by_id():
    seed, dropped = run(
        proposal(
            cat("p", LEDGER, label="One ledger", opposes=["q"]),
            cat("q", LADDERS, label="ladders"),
        ),
        proposal(
            # the same id (label, topic, state) and the same quotation once squashed: the same category
            cat(
                "x",
                "keeps one  ledger\nfor every grower",
                label="one ledger",
                opposes=["y"],
                claim="a second claim",
            ),
            cat("y", CHANNELS, label="channels"),
        ),
        proposal(),
        works=(LONG_WORK,),
    )
    assert dropped == []
    ledger, ladders, channels = seed.categories
    assert ledger.id == cid(LONG_WORK, "one-ledger")
    assert (ledger.label, ledger.claim, ledger.sources[0].quote) == (
        "One ledger",
        "the claim of p",
        LEDGER,
    )  # the first kept
    assert ledger.opposes == tuple(sorted((ladders.id, channels.id)))  # the union
    assert (ladders.opposes, channels.opposes) == ((ledger.id,), (ledger.id,))


def test_the_same_label_with_a_different_quote_gets_a_suffixed_id():
    seed, dropped = run(
        proposal(
            cat(
                "a", CHANNELS, label="one ledger 2"
            ),  # its own slug is what a suffix would give
            cat("b", LEDGER, label="One ledger"),
        ),
        proposal(cat("c", LADDERS, label="one ledger")),  # same id, another quotation
        proposal(
            cat(
                "d",
                "A grower who shares her ladders  gains more than she lends.",
                label="ONE LEDGER",
            )
        ),
        works=(LONG_WORK,),
    )
    assert dropped == []
    assert [(c.id, c.sources[0].quote) for c in seed.categories] == [
        (cid(LONG_WORK, "one-ledger-2"), CHANNELS),
        (cid(LONG_WORK, "one-ledger"), LEDGER),
        (
            cid(LONG_WORK, "one-ledger-3"),
            LADDERS,
        ),  # -2 was taken; and "d" is "c" proposed again
    ]


def test_oppositions_are_inferred_symmetric_and_drop_dangling_keys():
    seed, dropped = run(
        proposal(
            cat("a", LEDGER, label="one ledger", opposes=["b", "gone", "nowhere", "a"]),
            cat("b", LADDERS, label="sharing ladders"),
            cat("c", CHANNELS, label="no owners", opposes=["a"]),
            cat("gone", "a sentence the work never says", label="unverified"),
            cat("d", DEPOTS, label="slow depots", opposes=["e"]),
            cat(
                "e", DEPOTS, label="slow depots"
            ),  # "d" proposed twice under two keys: no self-opposition
        )
    )
    by = {c.label: c for c in seed.categories}
    a, b, c, d = (
        by["one ledger"],
        by["sharing ladders"],
        by["no owners"],
        by["slow depots"],
    )
    assert a.opposes == tuple(sorted((b.id, c.id)))
    assert (b.opposes, c.opposes) == ((a.id,), (a.id,))
    assert {x.opposition for x in (a, b, c)} == {"inferred"}
    assert (d.opposes, d.opposition) == ((), None)
    assert dropped == [Dropped("w-alpha", 1, "category", "unverified", NOT_FOUND)]


def test_an_opposition_never_crosses_chunks():
    seed, _ = run(
        proposal(cat("a", LEDGER, label="one ledger")),
        proposal(
            cat("b", LADDERS, label="ladders", opposes=["a"])
        ),  # "a" is a key of the first chunk only
        proposal(),
        works=(LONG_WORK,),
    )
    assert [c.opposes for c in seed.categories] == [(), ()]


# -- forms -----------------------------------------------------------------------------------------------------------


def step(
    tool: Any, about: Any = "{X}", text: Any = "fine", category: Any = None, **args: Any
) -> dict[str, Any]:
    return {
        "tool": tool,
        "args": {"about": about, "text": text, **args},
        "category": category,
    }


def form(text: Any, *steps: Any, answers: Any = None) -> dict[str, Any]:
    return {"text": text, "steps": list(steps), "answers": answers}


def term(text: Any, *keys: Any, topic: Any = "cosmolocalism") -> dict[str, Any]:
    return {"text": text, "topic": topic, "categories": list(keys)}


LEDGER_VIEW = cat("v", LEDGER, label="one ledger")
CHANNEL_REASON = cat("r", CHANNELS, label="no owners", state="reason")
LEDGER_ID = cid(ALPHA, "one-ledger")
CHANNEL_ID = cid(ALPHA, "no-owners", state="reason")
#: the superseded proposer keeps a reason category that hangs under nothing, which the tree rule refuses: its final
#: check raises (S1 rulings 3 and 7; the proposer is kept, not repaired)
SUPERSEDED = pytest.mark.xfail(
    strict=True,
    raises=SeedError,
    reason="S1 rulings 3 and 7: the superseded proposer's reason category hangs under nothing",
)


@SUPERSEDED
def test_a_kept_form_cites_the_kept_categories_its_keys_name():
    seed, dropped = run(
        proposal(
            LEDGER_VIEW,
            CHANNEL_REASON,
            forms=[
                form(
                    "{X} keeps one ledger because {Y}",
                    step("hold", text="one ledger", category="v"),
                    step("ground", text="{Y}", category="r"),
                ),
                form("{X} is too slow", step("hold", text="too slow")),
                form(
                    "because of {Y}",
                    step("ground", about=ASKED_ABOUT, text="{Y}", category="r"),
                    answers="reason",
                ),
            ],
        )
    )
    assert dropped == []
    assert seed.forms == (
        Form(
            "{X} keeps one ledger because {Y}",
            (
                Step("hold", {"about": "{X}", "text": "one ledger"}, LEDGER_ID),
                Step("ground", {"about": "{X}", "text": "{Y}"}, CHANNEL_ID),
            ),
        ),
        Form("{X} is too slow", (Step("hold", {"about": "{X}", "text": "too slow"}),)),
        Form(
            "because of {Y}",
            (Step("ground", {"about": ASKED_ABOUT, "text": "{Y}"}, CHANNEL_ID),),
            "reason",
        ),
    )


def test_a_form_citing_a_dropped_category_is_dropped():
    seed, dropped = run(
        proposal(
            LEDGER_VIEW,
            cat("gone", "a sentence the work never says", label="unverified"),
            forms=[
                form(
                    "{X} keeps one ledger",
                    step("hold", text="one ledger", category="v"),
                ),
                form(
                    "{X} keeps no ledger",
                    step("hold", text="no ledger", category="gone"),
                ),
                form(
                    "{X} is in the ledger",
                    step("hold", text="in the ledger", category="nowhere"),
                ),
            ],
        )
    )
    assert [f.text for f in seed.forms] == ["{X} keeps one ledger"]
    assert dropped[1:] == [
        Dropped(
            "w-alpha",
            1,
            "form",
            "{X} keeps no ledger",
            propose.STEP_KEY,
        ),
        Dropped(
            "w-alpha",
            1,
            "form",
            "{X} is in the ledger",
            propose.STEP_KEY,
        ),
    ]


@SUPERSEDED
@pytest.mark.parametrize(
    ("bad", "reason"),
    [
        (form("{X} is planted", step("plant")), propose.UNKNOWN_TOOL),
        (
            form("{X} is slow", {"tool": "hold", "args": {"about": "{X}"}}),
            propose.ARGUMENTS,
        ),
        (
            form("{X} is slow for {Y}", step("hold", text="slow")),
            propose.SLOT,
        ),
        (
            form("{X} is slow", step("hold", text="{Z}")),
            propose.SLOT,
        ),
        (
            form("{X} is slow because {Y:verb}", step("ground", text="{Y}")),
            propose.SLOT,
        ),
        (
            form("{X} is slow because {Y:clause}", step("ground", text="{Y:clause}")),
            propose.SLOT,
        ),
        (
            form("{X} is owned by nobody", step("hold", text="owned", category="r")),
            propose.STEP_STATE,
        ),
        (form("{X} is slow"), propose.NO_STEPS),
        (
            form(
                "because {Y}", step("ground", about="{X}", text="{Y}"), answers="reason"
            ),
            propose.ANSWER_FORM,
        ),
        (
            form(
                "tied to {Y}",
                step("link", about=ASKED_ABOUT, text="{Y}", to="{Y}"),
                answers="link",
            ),
            propose.ANSWER_FORM,
        ),
        (form("", step("hold")), propose.FIELD_MISSING),
        (form(["{X} is slow"], step("hold")), propose.FIELD_MISSING),
        ({"text": "{X} is slow", "steps": "hold"}, propose.FIELD_MISSING),
        (form("{X} is slow", "hold"), propose.FIELD_MISSING),
        (form("{X} is slow", step(["hold"])), propose.FIELD_MISSING),
        (
            form("{X} is slow", {"tool": "hold", "args": ["{X}", "slow"]}),
            propose.FIELD_MISSING,
        ),
        (
            form("{X} is slow", step("hold", text=3)),
            propose.FIELD_MISSING,
        ),
        (
            form("{X} is slow", step("hold", category=["v"])),
            propose.FIELD_MISSING,
        ),
        (
            form("{X} is slow", step("hold"), answers=["reason"]),
            propose.FIELD_MISSING,
        ),
    ],
)
def test_a_form_with_a_structural_problem_is_dropped_with_that_reason(
    bad: dict[str, Any], reason: str
):
    seed, dropped = run(proposal(LEDGER_VIEW, CHANNEL_REASON, forms=[bad]))
    assert seed.forms == ()
    [drop] = dropped
    assert (drop.work, drop.chunk, drop.kind) == ("w-alpha", 1, "form")
    assert drop.what == (bad["text"] if isinstance(bad["text"], str) else "")
    assert drop.reason == reason, drop.reason
    if drop.what:
        assert (
            repr(drop.what) not in drop.reason
        )  # the text is in ``what``, so reasons group


def test_a_form_duplicating_a_kept_forms_skeleton_is_dropped():
    seed, dropped = run(
        proposal(forms=[form("{X} is too slow", step("hold", text="too slow"))]),
        proposal(
            forms=[
                form(
                    "{Y} Is too  slow", step("hold", about="{Y}", text="slow")
                ),  # one form to the kernel
                form(
                    "{X} are too slow", step("hold", text="too slow")
                ),  # so is this: verbs as lemmas
                form(
                    "because of {Y}",
                    step("ground", about=ASKED_ABOUT, text="{Y}"),
                    answers="reason",
                ),
                form(
                    "Because of {Z}",
                    step("ground", about=ASKED_ABOUT, text="{Z}"),
                    answers="reason",
                ),
                form(
                    "because of {Y}", step("ground", about="{Y}", text="{Y}")
                ),  # a main form, an answer form's text
                form(
                    "{X} is too slow because of {Y}",
                    step("hold", text="too slow"),
                    step("ground", text="{Y}"),
                ),
            ]
        ),
        proposal(),
        works=(LONG_WORK,),
    )
    assert [f.text for f in seed.forms] == [
        "{X} is too slow",
        "because of {Y}",
        "{X} is too slow because of {Y}",
    ]
    same = propose.SAME_FORM
    assert dropped == [
        Dropped("w-long", 2, "form", "{Y} Is too  slow", same),
        Dropped("w-long", 2, "form", "{X} are too slow", same),
        Dropped("w-long", 2, "form", "Because of {Z}", same),
        Dropped(
            "w-long",
            2,
            "form",
            "because of {Y}",
            propose.OTHER_KIND,
        ),
    ]


# -- terms -----------------------------------------------------------------------------------------------------------


def meaning(key: str, quote: str, label: str = "cosmo-local") -> dict[str, Any]:
    return cat(key, quote, label=label, topic="cosmolocalism", state="meaning")


def test_two_definitions_of_one_term_are_two_categories():
    alpha = cid(ALPHA, "cosmo-local", "cosmolocalism", "meaning")
    beta = cid(BETA, "cosmo-local", "cosmolocalism", "meaning")
    seed, dropped = run(
        proposal(meaning("m", COSMO_A), terms=[term("cosmo-local", "m")]),
        proposal(
            meaning("m", COSMO_B), terms=[term("Cosmo-local", "m")]
        ),  # the same term to the lookup
        works=(ALPHA, BETA),
    )
    assert dropped == []
    assert [c.id for c in seed.categories] == [alpha, beta]
    assert seed.terms == (Term("cosmo-local", "cosmolocalism", (alpha, beta)),)
    # two passages of one work, under one label: two categories, the second suffixed
    seed, dropped = run(
        proposal(
            meaning("m1", COSMO_A),
            meaning("m2", "building close to home"),
            terms=[term("cosmo-local", "m1", "m2"), term("COSMO-LOCAL", "m2")],
        )
    )
    assert dropped == []
    assert seed.terms == (Term("cosmo-local", "cosmolocalism", (alpha, f"{alpha}-2")),)


@pytest.mark.parametrize(
    ("bad", "reason"),
    [
        (term("ledger", "v"), propose.NOT_A_MEANING),
        (term("cosmo-local", "nowhere"), propose.TERM_KEY),
        (term("cosmo-local", "gone"), propose.TERM_KEY),
        (term("cosmo-local"), propose.TERM_EMPTY),
        (term("peer to peer", "m"), propose.NOT_ONE_WORD),
        (term("cosmo-local", "m", topic="ethereum"), propose.UNKNOWN_TOPIC),
        (term("cosmo-local", "m", topic="gardening"), propose.UNKNOWN_TOPIC),
        (
            term("cosmo-local", "m", topic=""),
            propose.FIELD_MISSING,
        ),  # as for a category
        (term(7, "m"), propose.FIELD_MISSING),
        (
            {"text": "cosmo-local", "topic": "cosmolocalism", "categories": "m"},
            propose.FIELD_MISSING,
        ),
        ({"text": "cosmo-local", "categories": ["m"]}, propose.FIELD_MISSING),
    ],
)
def test_a_term_is_kept_only_with_kept_meaning_categories(
    bad: dict[str, Any], reason: str
):
    seed, dropped = run(
        proposal(
            LEDGER_VIEW,
            meaning("m", COSMO_A),
            cat(
                "gone",
                "a sentence the work never says",
                label="unverified",
                state="meaning",
                topic="cosmolocalism",
            ),
            terms=[bad],
        ),
        topics=("decentralization", "cosmolocalism"),
    )
    assert seed.terms == ()
    *_, drop = dropped
    assert (drop.kind, drop.what) == (
        "term",
        bad["text"] if isinstance(bad["text"], str) else "",
    )
    assert drop.reason == reason, drop.reason


def test_a_term_again_under_another_topic_is_dropped():
    seed, dropped = run(
        proposal(
            meaning("m1", COSMO_A),
            cat("m2", LEDGER, label="the ledger", state="meaning"),
            terms=[
                term("cosmo-local", "m1"),
                term("Cosmo-Local", "m2", topic="decentralization"),
            ],
        )
    )
    [kept] = seed.terms
    assert kept.categories == (cid(ALPHA, "cosmo-local", "cosmolocalism", "meaning"),)
    assert dropped == [
        Dropped(
            "w-alpha",
            1,
            "term",
            "Cosmo-Local",
            propose.OTHER_TOPIC,
        )
    ]


# -- chunks that fail, the limit and the cache -----------------------------------------------------------------------

SECRET = "Zanzibar marmalade"
LONG_CHUNKS = chunks(LONG_TEXT)


def test_a_bad_chunk_does_not_stop_the_run():
    assert len(LONG_CHUNKS) == 3
    seed, dropped = run(
        RuntimeError(f"the chunk said {SECRET}"),
        ["not", "a", "mapping"],
        proposal(cat("c", LEDGER, label="kept")),
        works=(LONG_WORK,),
    )
    assert [c.label for c in seed.categories] == ["kept"]
    assert dropped == [
        Dropped("w-long", 1, "chunk", "", propose.PROPOSER_FAILED),
        Dropped("w-long", 2, "chunk", "", propose.WRONG_SHAPE),
    ]


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        ("a string", propose.WRONG_SHAPE),
        (None, propose.WRONG_SHAPE),
        ({"categories": [], "forms": []}, propose.WRONG_SHAPE),
        ({"categories": {}, "forms": [], "terms": []}, propose.WRONG_SHAPE),
        (
            {"categories": [], "forms": ["{X} is slow"], "terms": []},
            propose.WRONG_SHAPE,
        ),
        (
            {"categories": [], "forms": [], "terms": [], "extra": {1, 2}},
            propose.NOT_JSON_DATA,
        ),
        (propose.ProposalError(propose.REPLY_NOT_JSON), propose.REPLY_NOT_JSON),
        (
            propose.ProposalError(f"not a fixed sentence: {SECRET}"),
            propose.PROPOSER_FAILED,
        ),
        (ValueError(SECRET), propose.PROPOSER_FAILED),
        (TimeoutError(SECRET), propose.PROPOSER_FAILED),
    ],
)
def test_a_proposal_not_of_the_shape_drops_its_chunk(reply: Any, reason: str):
    seed, dropped = run(
        reply, proposal(cat("c", VILLAGE, label="kept")), works=(ALPHA, BETA)
    )
    assert [c.sources[0].work for c in seed.categories] == [
        "w-beta"
    ]  # the next chunk is read
    assert dropped == [Dropped("w-alpha", 1, "chunk", "", reason)]


def test_odd_values_in_entries_are_dropped_never_raised():
    odd: list[Any] = [None, 3, 2.5, True, [], {}, ["x"], {"a": "b"}, [{"a": "b"}], ""]
    rows: list[dict[str, Any]] = []
    forms: list[dict[str, Any]] = []
    terms: list[dict[str, Any]] = []
    for n, value in enumerate(odd):
        for field in (
            "key",
            "topic",
            "state",
            "label",
            "claim",
            "passage",
            "quote",
            "opposes",
        ):
            row = cat(
                f"c{n}{field}", LEDGER, label=f"odd {n} {field}", opposes=["c0key"]
            )
            row[field] = value
            rows.append(row)
        for field in ("text", "steps", "answers"):
            row = form(f"{{X}} is odd {n} {field}", step("hold", text="odd"))
            row[field] = value
            forms.append(row)
        for field in ("tool", "args", "category"):
            row = form(f"{{X}} is odder {n} {field}", step("hold", text="odder"))
            row["steps"][0][field] = value
            forms.append(row)
        forms.append(form(f"{{X}} is oddest {n}", step("hold", text=value)))
        for field in ("text", "topic", "categories"):
            row = term(f"odd{n}{field}", "c0key")
            row[field] = value
            terms.append(row)
    seed, dropped = run(proposal(*rows, forms=forms, terms=terms))
    assert seed.problems(TEXTS) == []
    assert dropped and all(d.reason for d in dropped)


def test_limit_chunks_is_respected():
    for limit, expected in [
        (0, []),
        (2, [("w-long", LONG_CHUNKS[0]), ("w-long", LONG_CHUNKS[1])]),
        (4, [("w-long", c) for c in LONG_CHUNKS] + [("w-alpha", ALPHA_TEXT)]),
        (None, [("w-long", c) for c in LONG_CHUNKS] + [("w-alpha", ALPHA_TEXT)]),
    ]:
        proposer = Scripted(*[proposal()] * 6)
        _ = propose_seed(
            [LONG_WORK, ALPHA], proposer, None, texts=TEXTS, limit_chunks=limit
        )
        assert [(work, chunk) for work, chunk, _ in proposer.calls] == expected, limit
        assert all(topics == TOPICS for _, _, topics in proposer.calls)
    proposer = Scripted(proposal())
    _ = propose_seed([ALPHA], proposer, None, texts=TEXTS, topics=("cosmolocalism",))
    assert proposer.calls[0][2] == ("cosmolocalism",)


CACHED_REPLIES: list[dict[str, Any]] = [
    proposal(
        cat("a", LEDGER, label="ledger"),
        forms=[
            form("{X} keeps one ledger", step("hold", text="one ledger", category="a"))
        ],
    ),
    proposal(cat("bad", "not in the work", label="unverified")),
    proposal(
        cat("b", LADDERS, label="ladders", opposes=["c"]),
        cat("c", DEPOTS, label="depots"),
    ),
    proposal(meaning("m", COSMO_B), terms=[term("cosmo-local", "m")]),
]


def test_cache_makes_a_second_run_call_nothing(tmp_path: Path):
    first = Scripted(*CACHED_REPLIES)
    seed, dropped = propose_seed(
        [LONG_WORK, BETA], first, None, texts=TEXTS, cache_dir=tmp_path
    )
    assert len(first.calls) == 4 and len(seed.categories) == 4 and len(dropped) == 1
    files = sorted(
        path.relative_to(tmp_path).as_posix()
        for path in tmp_path.rglob("*")
        if path.is_file()
    )
    assert files == ["w-beta/1.json", "w-long/1.json", "w-long/2.json", "w-long/3.json"]
    assert json.loads((tmp_path / "w-long" / "1.json").read_text(encoding="utf-8")) == {
        "model": propose.UNNAMED_PROPOSER,
        "chunk_sha256": hashlib.sha256(LONG_CHUNKS[0].encode("utf-8")).hexdigest(),
        "instructions_sha256": hashlib.sha256(
            propose.instructions(TOPICS).encode("utf-8")
        ).hexdigest(),
        "proposal": CACHED_REPLIES[0],
    }
    second = Scripted()  # any call fails the run's chunks, and is recorded
    assert propose_seed(
        [LONG_WORK, BETA], second, None, texts=TEXTS, cache_dir=tmp_path
    ) == (seed, dropped)
    assert second.calls == []


def test_an_interrupted_run_resumes_from_the_cache(tmp_path: Path):
    first = Scripted(
        proposal(cat("a", LEDGER, label="ledger")), TimeoutError("slow"), proposal()
    )
    _, dropped = propose_seed([LONG_WORK], first, None, texts=TEXTS, cache_dir=tmp_path)
    assert dropped == [Dropped("w-long", 2, "chunk", "", propose.PROPOSER_FAILED)]
    assert not (tmp_path / "w-long" / "2.json").exists()  # a failure is not cached
    second = Scripted(proposal(cat("b", LADDERS, label="ladders")))
    seed, dropped = propose_seed(
        [LONG_WORK], second, None, texts=TEXTS, cache_dir=tmp_path
    )
    assert [chunk for _, chunk, _ in second.calls] == [
        LONG_CHUNKS[1]
    ]  # only the chunk that failed
    assert [c.label for c in seed.categories] == ["ledger", "ladders"] and dropped == []
    broken = tmp_path / "w-long" / "3.json"
    _ = broken.write_text("{not json", encoding="utf-8")
    third = Scripted(proposal(cat("c", DEPOTS, label="depots")))
    seed, dropped = propose_seed(
        [LONG_WORK], third, None, texts=TEXTS, cache_dir=tmp_path
    )
    assert [chunk for _, chunk, _ in third.calls] == [
        LONG_CHUNKS[2]
    ]  # a corrupt file is a miss
    assert [c.label for c in seed.categories] == [
        "ledger",
        "ladders",
        "depots",
    ] and dropped == []
    assert (
        json.loads(broken.read_text(encoding="utf-8"))["proposal"]["categories"][0][
            "key"
        ]
        == "c"
    )


# -- the returned seed -----------------------------------------------------------------------------------------------


@SUPERSEDED
def test_the_returned_seed_has_no_problems(tmp_path: Path):
    seed, dropped = run(
        proposal(
            LEDGER_VIEW,
            CHANNEL_REASON,
            meaning("m", COSMO_A),
            cat("d", DEPOTS, label="slow depots", opposes=["v"]),
            forms=[
                form(
                    "{X} keeps one ledger because {Y}",
                    step("hold", text="one ledger", category="v"),
                    step("ground", text="{Y}", category="r"),
                ),
                form(
                    "because {Y}",
                    step("ground", about=ASKED_ABOUT, text="{Y}", category="r"),
                    answers="reason",
                ),
                form("{X} means {Y}", step("mean", text="{Y}", category="m")),
            ],
            terms=[term("cosmo-local", "m")],
        ),
        proposal(
            meaning("m", COSMO_B),
            terms=[term("cosmo-local", "m")],
            forms=[form("{X} means {Y}", step("mean", text="{Y}"))],
        ),
        works=(ALPHA, BETA),
    )
    assert seed.categories and seed.forms and seed.terms
    assert seed.problems(TEXTS) == [] and structural_problems(seed) == []
    assert [d.what for d in dropped] == [
        "{X} means {Y}"
    ]  # the second work's copy of a kept form
    dump_seed(seed, tmp_path / "seed.json")
    assert load_seed(tmp_path / "seed.json") == seed


def test_a_seed_with_problems_is_a_bug_and_raises(monkeypatch: pytest.MonkeyPatch):
    def no_problems(form: Form, categories: object) -> list[str]:
        return []  # a form check that lets everything through

    monkeypatch.setattr(propose, "form_problems", no_problems)
    with pytest.raises(
        SeedError, match=r"1 problem\(s\) of these kinds: form"
    ) as raised:
        _ = run(proposal(forms=[form("{X} is planted", step("plant"))]))
    assert "plant" not in str(
        raised.value
    )  # model.py's sentences can quote what a model wrote


# -- the model proposer ----------------------------------------------------------------------------------------------

MODEL = "vendor/model-for-tests"
GOOD = proposal(
    cat("c1", LEDGER, label="one ledger"),
    forms=[
        form("{X} keeps one ledger", step("hold", text="one ledger", category="c1"))
    ],
    terms=[],
)


class ScriptedModel:
    """A scripted OpenRouter: each request gets the next reply (a JSON body, an ``httpx.Response``, or an exception
    to raise); every request is recorded."""

    def __init__(self, *replies: Any) -> None:
        self.replies: list[Any] = list(replies)
        self.requests: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/chat/completions")
        self.requests.append(request)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, httpx.Response):
            return reply
        return httpx.Response(200, json=reply)

    def bodies(self) -> list[dict[str, Any]]:
        return [json.loads(request.content) for request in self.requests]

    def proposer(self) -> ModelProposer:
        client = httpx.Client(
            transport=httpx.MockTransport(self.handle),
            base_url="https://openrouter.test/api/v1",
        )
        return ModelProposer(MODEL, client)


def replying(content: Any, finish: str = "stop", **message: Any) -> dict[str, Any]:
    return {
        "choices": [
            {
                "message": {"role": "assistant", "content": content, **message},
                "finish_reason": finish,
            }
        ]
    }


def test_model_proposer_sends_one_request_per_chunk(offline: list[str]):
    model = ScriptedModel(replying(json.dumps(GOOD)), replying(json.dumps(proposal())))
    proposer = model.proposer()
    assert proposer.propose(ALPHA, "The first invented chunk.", TOPICS) == GOOD
    assert (
        proposer.propose(ALPHA, "The second invented chunk.", ("cosmolocalism",))
        == proposal()
    )
    first, second = model.bodies()
    assert first["model"] == MODEL
    [system, user] = first["messages"]
    assert (system["role"], user["role"]) == ("system", "user")
    assert (
        "The first invented chunk." in user["content"]
        and ALPHA.title in user["content"]
    )
    assert "The second invented chunk." in second["messages"][1]["content"]
    prompt = system["content"]
    assert propose.PROPOSAL_SHAPE in prompt
    assert all(word in prompt for word in (*TOPICS, *STATES))
    assert all(
        f"{tool.name}({', '.join(tool.args)})" in prompt
        for tool in load_catalogue().tools
    )
    assert "300 characters" in prompt and "JSON" in prompt
    # the caps, the copy rule and the substantial quotation, as the checks apply them
    assert all(f"at most {n} characters" in prompt for n in (80, 120, 400, 40))
    assert "in your own words" in prompt and "at least 4 whole words" in prompt
    assert (
        "at least 20 characters" in prompt
        and "3 of them of 4 letters or more" in prompt
    )
    assert "at most 3 steps" in prompt and "a literal argument at most 80" in prompt
    assert "at most 12 categories, 12 forms and 12 terms" in prompt
    assert (
        "ethereum" not in second["messages"][0]["content"]
    )  # only the topics asked for
    assert all(
        "authorization" not in request.headers for request in model.requests
    )  # no key of its own
    assert not any(
        url.endswith("/chat/completions") for url in offline
    )  # the guard let the mock through


def test_model_proposer_parses_a_reply_in_a_code_fence():
    model = ScriptedModel(replying("```json\n" + json.dumps(GOOD) + "\n```"))
    assert model.proposer().propose(ALPHA, "An invented chunk.", TOPICS) == GOOD


@pytest.mark.parametrize(
    "reply",
    [
        replying("not JSON at all"),
        replying(json.dumps({"categories": "none", "forms": [], "terms": []})),
        replying(json.dumps([GOOD])),
        replying(None),
        replying(json.dumps(GOOD), finish="length"),
        replying(None, refusal="I cannot."),
        replying(json.dumps(GOOD), finish="content_filter"),
        {"error": {"message": "no choices"}},
        {"choices": [{"finish_reason": "stop"}]},
        httpx.Response(200, content=b"not json"),
    ],
    ids=[
        "not-json",
        "wrong-shape",
        "not-an-object",
        "no-content",
        "cut-off",
        "refusal",
        "filtered",
        "no-choices",
        "no-message",
        "body-not-json",
    ],
)
def test_model_proposer_raises_on_a_bad_reply(reply: Any):
    model = ScriptedModel(reply)
    with pytest.raises(ValueError):
        _ = model.proposer().propose(ALPHA, "An invented chunk.", TOPICS)
    assert len(model.requests) == 1  # no retry


@pytest.mark.parametrize(
    "failure",
    [
        httpx.Response(500, json={"error": {"message": "upstream"}}),
        httpx.Response(429),
        httpx.ReadTimeout("slow"),
        httpx.ConnectError("no route"),
    ],
    ids=["http-500", "http-429", "timeout", "connect"],
)
def test_model_proposer_raises_on_an_http_error(failure: Any):
    model = ScriptedModel(failure)
    with pytest.raises(httpx.HTTPError):
        _ = model.proposer().propose(ALPHA, "An invented chunk.", TOPICS)
    assert len(model.requests) == 1  # no retry


def test_model_proposer_never_logs_or_raises_with_the_chunk(
    caplog: pytest.LogCaptureFixture,
):
    caplog.set_level(logging.DEBUG)
    chunk = f"An invented chunk about the {SECRET} cooperative."
    echoes = [
        replying(f"{SECRET} is all I will say"),
        replying(json.dumps({"categories": SECRET, "forms": [], "terms": []})),
        replying(None, refusal=SECRET),
        httpx.Response(400, json={"error": {"message": f"bad request: {chunk}"}}),
        httpx.Response(200, content=chunk.encode()),
    ]
    for echo in echoes:
        with pytest.raises((ValueError, httpx.HTTPError)) as raised:
            _ = ScriptedModel(echo).proposer().propose(ALPHA, chunk, TOPICS)
        shown = "".join(traceback.format_exception(raised.value))
        assert SECRET not in shown, shown
    good = ScriptedModel(replying(json.dumps(GOOD)))
    assert good.proposer().propose(ALPHA, chunk, TOPICS) == GOOD
    assert (
        SECRET in good.requests[0].content.decode()
    )  # the chunk was sent, and only sent
    assert SECRET not in caplog.text


def test_an_http_error_drops_its_chunk_with_its_status():
    model = ScriptedModel(
        httpx.Response(401, json={"error": {"message": f"bad key: {SECRET}"}}),
        httpx.ReadTimeout(SECRET),
    )
    seed, dropped = propose_seed([ALPHA, BETA], model.proposer(), None, texts=TEXTS)
    assert seed.categories == ()
    assert dropped == [
        Dropped("w-alpha", 1, "chunk", "", propose.KEY_REFUSED),
        Dropped("w-beta", 1, "chunk", "", propose.NO_RESPONSE),
    ]


# -- the command line ------------------------------------------------------------------------------------------------

KEY = "sk-or-invented-secret-value"
REAL_CLIENT = httpx.Client


def bibliography(tmp_path: Path) -> Path:
    """A manifest of two invented works written under ``tmp_path``."""
    rows: list[str] = []
    for id, text in (("w-alpha", ALPHA_TEXT), ("w-long", LONG_TEXT)):
        path = tmp_path / f"{id}.txt"
        _ = path.write_text(text, encoding="utf-8")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        rows.append(
            f'[[work]]\nid = "{id}"\ntitle = "{work(id).title}"\npath = "{path}"\nsha256 = "{digest}"\n'
            + 'licence = "invented"\n'
        )
    manifest = tmp_path / "bibliography.toml"
    _ = manifest.write_text("\n".join(rows), encoding="utf-8")
    return manifest


def test_without_texts_each_work_is_read_from_its_file(tmp_path: Path):
    works = load_bibliography(bibliography(tmp_path))
    proposer = Scripted(proposal(cat("c", LEDGER, label="ledger")), *[proposal()] * 3)
    seed, dropped = propose_seed(works, proposer, None)
    assert [c.sources[0].work for c in seed.categories] == ["w-alpha"] and dropped == []
    assert [work for work, _, _ in proposer.calls] == ["w-alpha", *["w-long"] * 3]
    _ = (tmp_path / "w-long.txt").write_text("a changed work", encoding="utf-8")
    with pytest.raises(SeedError, match="sha256"):
        _ = propose_seed(works, Scripted(*[proposal()] * 4), None)


class Untouchable:
    """A stand-in for ``RuntimeEngine`` or ``httpx.Client`` that fails the test when it is built."""

    def __init__(self, *_: object, **__: object) -> None:
        raise AssertionError("the command line built an engine or an HTTP client")


@pytest.fixture
def cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The command line on an invented bibliography, its cache under ``tmp_path``, with no engine, no HTTP client and
    no key; returns the cache directory."""
    monkeypatch.setattr(texts, "MANIFEST", bibliography(tmp_path))
    monkeypatch.setattr(propose, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(propose, "RuntimeEngine", Untouchable)
    monkeypatch.setattr(httpx, "Client", Untouchable)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    return tmp_path / "cache"


def sent(work: Work, text: str) -> tuple[int, int]:
    """What one request for ``text`` sends: the chunk's characters, and the rest of its messages' characters."""
    whole = sum(len(m["content"]) for m in propose.request_messages(work, text, TOPICS))
    return len(text), whole - len(text)


def counted(name: str, pairs: list[tuple[int, int]]) -> str:
    text, rest = sum(p[0] for p in pairs), sum(p[1] for p in pairs)
    return (
        f"{name}: {len(pairs)} chunks to send, {text} characters of text and {rest} of instructions, "
        + f"{text + rest} in all"
    )


def test_dry_run_counts_everything_a_run_would_send_and_sends_nothing(
    cli: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], offline: list[str]
):
    out = tmp_path / "seed.json"
    requested = len(offline)
    alpha = [sent(ALPHA, ALPHA_TEXT)]
    long_ = [sent(LONG_WORK, c) for c in LONG_CHUNKS]
    assert alpha[0][1] > len(
        propose.instructions(TOPICS)
    )  # the instructions are counted, per request
    assert propose.main(["--out", str(out), "--dry-run"]) == 0
    printed = capsys.readouterr().out.splitlines()
    assert printed[:2] == [counted("w-alpha", alpha), counted("w-long", long_)]
    assert printed[2].startswith(counted("total", alpha + long_))
    assert not out.exists() and len(offline) == requested
    # the limit, the works asked for, and what the cache holds for the model named
    entry = {
        "model": MODEL,
        "chunk_sha256": hashlib.sha256(LONG_CHUNKS[0].encode("utf-8")).hexdigest(),
        "instructions_sha256": hashlib.sha256(
            propose.instructions(TOPICS).encode("utf-8")
        ).hexdigest(),
        "proposal": proposal(),
    }
    _ = (cli / "w-long").mkdir(parents=True)
    _ = (cli / "w-long" / "1.json").write_text(json.dumps(entry), encoding="utf-8")
    args = ["--out", str(out), "--dry-run", "--works", "w-long", "--limit-chunks", "2"]
    assert propose.main([*args, "--model", MODEL]) == 0
    printed = capsys.readouterr().out.splitlines()
    assert (
        printed[0] == counted("w-long", long_[1:2]) + " (1 more cached for this model)"
    )
    assert printed[1].startswith(counted("total", long_[1:2]))
    assert propose.main(args) == 0  # without a model, nothing in the cache can match
    assert capsys.readouterr().out.splitlines()[0] == counted("w-long", long_[:2])
    assert propose.main(["--out", str(out), "--dry-run", "--works", "w-gamma"]) == 2
    assert "w-gamma" in capsys.readouterr().err


def test_a_missing_key_or_model_is_reported_without_a_secret(
    cli: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    out = tmp_path / "seed.json"
    assert propose.main(["--out", str(out), "--model", MODEL]) == 2
    err = capsys.readouterr().err
    assert "OPENROUTER_API_KEY" in err and "not set" in err
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
    assert propose.main(["--out", str(out)]) == 2
    printed = capsys.readouterr()
    assert "--model" in printed.err
    assert KEY not in printed.out + printed.err
    assert not out.exists()


class FakeEngine:
    """An engine that records that it was started and stopped."""

    built: list[FakeEngine] = []

    def __init__(self, port: int, data_dir: Path, *, out: Path | None = None) -> None:
        self.port: int = port
        self.started: int = 0
        self.stopped: int = 0
        FakeEngine.built.append(self)

    def start(self) -> None:
        self.started += 1

    def stop(self) -> None:
        self.stopped += 1


class NoRefusals:
    """What ``build_grammar`` gives the kernel check when nothing is refused (the engine is fake)."""

    refused: list[tuple[str, str]] = []


def scripted_cli(monkeypatch: pytest.MonkeyPatch, model: ScriptedModel) -> None:
    """The command line with a key, a fake engine, no kernel refusal, and ``model`` behind its HTTP client."""

    def client(**options: Any) -> httpx.Client:
        return REAL_CLIENT(transport=httpx.MockTransport(model.handle), **options)

    FakeEngine.built = []
    monkeypatch.setattr(propose, "RuntimeEngine", FakeEngine)
    monkeypatch.setattr(propose, "build_grammar", lambda seed, engine: NoRefusals())
    monkeypatch.setattr(httpx, "Client", client)
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)


def test_a_run_writes_the_seed_prints_counts_per_work_and_stops_the_engine(
    cli: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    model = ScriptedModel(
        replying(
            json.dumps(
                proposal(
                    LEDGER_VIEW,
                    meaning("m", COSMO_A),
                    cat("gone", "a sentence the work never says", label="unverified"),
                    cat(
                        "s",
                        DEPOTS,
                        label="slow",
                        claim="it keeps one ledger for every grower, it says",  # five words: "grower," is not "grower.",
                    ),
                    forms=[
                        form(
                            "{X} keeps one ledger",
                            step("hold", text="one ledger", category="v"),
                        )
                    ],
                    terms=[term("cosmo-local", "m")],
                )
            )
        )
    )
    scripted_cli(monkeypatch, model)
    out = tmp_path / "out" / "seed.json"
    assert (
        propose.main(
            [
                "--out",
                str(out),
                "--model",
                MODEL,
                "--works",
                "w-alpha",
                "--limit-chunks",
                "3",
            ]
        )
        == 0
    )
    seed = load_seed(out)
    assert len(seed.categories) == 3 and len(seed.forms) == 1 and len(seed.terms) == 1
    assert (
        len(model.requests) == 1
        and model.requests[0].headers["authorization"] == f"Bearer {KEY}"
    )
    assert (cli / "w-alpha" / "1.json").is_file()  # the run's cache
    [engine] = FakeEngine.built
    assert (engine.port, engine.started, engine.stopped) == (9771, 1, 1)
    printed = capsys.readouterr()
    assert KEY not in printed.out + printed.err
    assert LEDGER not in printed.out  # counts and reasons, never a quotation
    assert (
        "  w-alpha: 3 categories, 1 forms, 1 terms; 5 words of the work outside quotations"
        in printed.out
    )
    assert f"    1  category: {NOT_FOUND}" in printed.out

    def failing(*_: object, **__: object) -> Any:
        raise RuntimeError("the run broke")

    monkeypatch.setattr(propose, "_propose", failing)
    with pytest.raises(RuntimeError):
        _ = propose.main(["--out", str(out), "--model", MODEL])
    assert FakeEngine.built[-1].stopped == 1  # stopped in a finally


# -- on the engine ---------------------------------------------------------------------------------------------------


@SUPERSEDED
@pytest.mark.needs_fcg
def test_form_the_kernel_refuses_is_dropped_with_its_reason(interview_engine: Any):
    proposer = Scripted(
        proposal(
            LEDGER_VIEW,
            CHANNEL_REASON,
            forms=[
                form(
                    "{X}!", step("hold", text="fine", category="v")
                ),  # no literal word: the kernel refuses it
                form("{X} is too slow", step("hold", text="too slow", category="v")),
                form(
                    "{Y}!",
                    step("ground", about=ASKED_ABOUT, text="{Y}", category="r"),
                    answers="reason",
                ),
            ],
        )
    )
    seed, dropped = propose_seed([ALPHA], proposer, interview_engine, texts=TEXTS)
    assert [f.text for f in seed.forms] == ["{X} is too slow"]
    assert [(d.work, d.chunk, d.kind, d.what) for d in dropped] == [
        ("w-alpha", 1, "form", "{X}!"),
        ("w-alpha", 1, "form", "{Y}!"),
    ]
    assert all(
        d.reason == propose.KERNEL_REFUSED for d in dropped
    )  # the kernel's own text is not kept
    assert seed.problems(TEXTS) == []
    grammar = build_grammar(seed, interview_engine)
    assert grammar.refused == [] and grammar.answer_specs == frozenset()
    reader = grammar.reader()
    try:
        [found] = reader.read("onboarding is too slow", None)
    finally:
        reader.close()
    [effect] = found.effects
    assert (effect.tool, effect.about, effect.text) == (
        "hold",
        "onboarding",
        "too slow",
    )
    assert grammar.categories_for(effect.receipt) == (seed.categories[0],)


# -- fix round 1: nothing a model wrote reaches a reason, caps, copies, trivial quotations, the cache's record -------

LEAK = ALPHA_TEXT[:180]  # what a model might copy from the work into a name of its own


def runs_of(text: str, size: int = 20) -> set[str]:
    return {text[at : at + size] for at in range(len(text) - size + 1)}


LEAKY = proposal(
    LEDGER_VIEW,
    forms=[
        form(
            "{X} keeps a ledger", step("hold", text="a ledger", category=LEAK)
        ),  # a step's key
        form("{X} keeps the ledger", step(LEAK, text="the ledger")),  # a tool's name
        form(
            "{X} keeps their ledger",
            {
                "tool": "hold",
                "args": {"about": "{X}", "text": "x", LEAK: "y"},
            },  # an argument's name
        ),
        form(
            "because {Y}", step("ground", about=ASKED_ABOUT, text="{Y}"), answers=LEAK
        ),  # answers
        form(
            "{" + LEAK + "} is slow", step("hold", about="{" + LEAK + "}", text="slow")
        ),  # a slot's name
    ],
    terms=[term("cosmo-local", LEAK)],  # a term's key
)


def test_nothing_a_model_wrote_reaches_a_reason_or_the_command_line(
    cli: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    leaked = runs_of(LEAK)
    _, dropped = run(LEAKY)
    assert [d.reason for d in dropped] == [
        propose.STEP_KEY,
        propose.UNKNOWN_TOOL,
        propose.ARGUMENTS,
        propose.ANSWER_FORM,
        propose.TOO_LONG,
        propose.TERM_KEY,
    ]
    assert all(d.reason in propose.REASONS for d in dropped)
    assert not any(piece in d.reason for d in dropped for piece in leaked)
    scripted_cli(monkeypatch, ScriptedModel(replying(json.dumps(LEAKY))))
    assert (
        propose.main(
            [
                "--out",
                str(tmp_path / "seed.json"),
                "--model",
                MODEL,
                "--works",
                "w-alpha",
            ]
        )
        == 0
    )
    printed = capsys.readouterr()
    lines = (printed.out + printed.err).splitlines()
    assert lines and not any(piece in line for line in lines for piece in leaked)


def test_every_reason_is_one_fixed_sentence():
    reasons = propose.REASONS
    assert isinstance(reasons, tuple) and len(set(reasons)) == len(reasons)
    for reason in reasons:
        assert (
            reason == reason.strip()
            and reason
            and not any(c in reason for c in '{}"\n')
        ), reason
    named = {
        value
        for name, value in vars(propose).items()
        if name.isupper() and value in reasons
    }
    assert named == set(reasons)  # each reason is a named sentence of the module
    with pytest.raises(AssertionError):
        propose._Assembly({}, TOPICS).drop(
            "w-alpha", 1, "chunk", "", "a sentence of no one's choosing"
        )  # pyright: ignore[reportPrivateUsage]


def test_what_is_cut_to_80_characters():
    label = "a label far too long to keep " * 4
    _, [drop] = run(proposal(cat("c1", LEDGER, label=label)))
    assert drop.reason == propose.TOO_LONG
    assert drop.what == label[:79] + "…" and len(drop.what) == 80


@pytest.mark.parametrize(
    ("field", "cap"), [("label", 80), ("passage", 120), ("claim", 400)]
)
def test_a_category_field_over_its_cap_is_dropped(field: str, cap: int):
    row = cat("c1", LEDGER, label="the ledger")
    row[field] = "a" * cap
    seed, dropped = run(proposal(row))
    assert len(seed.categories) == 1 and dropped == []
    row[field] = "a" * (cap + 1)
    seed, [drop] = run(proposal(row))
    assert seed.categories == () and drop.reason == propose.TOO_LONG


def test_a_form_or_term_over_its_cap_is_dropped():
    seed, dropped = run(
        proposal(
            meaning("m", COSMO_A),
            forms=[
                form(
                    "{X} is " + "slow " * 23 + "today", step("hold", text="slow")
                ),  # 127 characters
                form(
                    "{X} is slow", step("hold", text="s" * 81)
                ),  # a literal argument of 81
                form("{X} is fine", step("hold", text="f" * 80)),
            ],
            terms=[term("c" * 41, "m"), term("c" * 40, "m")],
        )
    )
    assert [f.text for f in seed.forms] == ["{X} is fine"]
    assert [t.text for t in seed.terms] == ["c" * 40]
    assert [(d.kind, d.reason) for d in dropped] == [
        ("form", propose.TOO_LONG),
        ("form", propose.TOO_LONG),
        ("term", propose.TOO_LONG),
    ]


COPIED_LABEL = (
    "Nobody should own the irrigation channels, because water belongs to the valley."
)


def test_a_claim_or_label_that_copies_the_work_is_dropped():
    paragraphs = (
        "The orchard cooperative keeps one ledger for every grower. "
        + "A grower who shares her ladders gains more than she lends."
    )
    paraphrase = (
        "Sharing ladders pays: a grower who shares gains more than she lends, the work says, and one ledger "
        + "serves every grower."
    )
    seed, dropped = run(
        proposal(
            cat("c1", LEDGER, label="one ledger", claim=paragraphs),
            cat("c2", CHANNELS, label=COPIED_LABEL),
            cat("c3", LADDERS, label="shared ladders", claim=paraphrase),
        )
    )
    assert [c.label for c in seed.categories] == ["shared ladders"]
    assert [(d.what, d.reason) for d in dropped] == [
        ("one ledger", propose.COPIES),
        (COPIED_LABEL, propose.COPIES),
    ]


@pytest.mark.parametrize(
    "quote",
    [
        "e",
        "the",
        "rchard cooperative keeps one ledger",
        "Cosmo-local",
        "keeps one ledger for",
    ],
    ids=["one-letter", "function-word", "mid-word", "bare-term", "two-content-words"],
)
def test_a_trivial_quotation_is_dropped(quote: str):
    assert verify_quote(ALPHA_TEXT, quote)  # each is in the work
    seed, [drop] = run(proposal(cat("c1", quote, label="trivial")))
    assert seed.categories == () and drop.reason == propose.NOT_SUBSTANTIAL


def test_a_quotation_of_four_whole_words_is_kept():
    seed, dropped = run(
        proposal(cat("c1", "depots make every repair", label="four words"))
    )
    assert [c.sources[0].quote for c in seed.categories] == [
        "depots make every repair"
    ] and dropped == []


class Named(Scripted):
    """A scripted proposer with a model id."""

    def __init__(self, model: str, *replies: Any) -> None:
        super().__init__(*replies)
        self.model: str = model


def test_the_cache_records_what_made_each_proposal(tmp_path: Path):
    assert chunks(ALPHA_TEXT) == [ALPHA_TEXT]
    entry = tmp_path / "w-alpha" / "1.json"

    def again(proposer: Scripted) -> tuple[Seed, list[Dropped]]:
        return propose_seed([ALPHA], proposer, None, texts=TEXTS, cache_dir=tmp_path)

    seed, _ = again(Named("vendor/a", proposal(cat("a", LEDGER, label="ledger"))))
    assert json.loads(entry.read_text(encoding="utf-8"))["model"] == "vendor/a"
    same = Named("vendor/a")
    assert (
        again(same)[0] == seed and same.calls == []
    )  # the same model and chunk: read back
    other = Named("vendor/b", proposal(cat("b", LADDERS, label="ladders")))
    seed, _ = again(other)  # another model: proposed again, the file replaced
    assert len(other.calls) == 1 and [c.label for c in seed.categories] == ["ladders"]
    assert json.loads(entry.read_text(encoding="utf-8"))["model"] == "vendor/b"
    data = json.loads(entry.read_text(encoding="utf-8"))
    data["chunk_sha256"] = "0" * 64  # as if the chunk had changed
    _ = entry.write_text(json.dumps(data), encoding="utf-8")
    changed = Named("vendor/b", proposal())
    _ = again(changed)
    assert len(changed.calls) == 1
    entry.unlink()
    wrong = Named("vendor/b", {"categories": "none"})
    _, dropped = again(wrong)
    assert dropped == [Dropped("w-alpha", 1, "chunk", "", propose.WRONG_SHAPE)]
    assert not entry.exists()  # a proposal of the wrong shape is never cached
    data["proposal"] = {"categories": 1}
    data["chunk_sha256"] = hashlib.sha256(ALPHA_TEXT.encode("utf-8")).hexdigest()
    _ = entry.write_text(json.dumps(data), encoding="utf-8")
    fresh = Named("vendor/b", proposal())
    _ = again(fresh)
    assert len(fresh.calls) == 1  # a cached proposal of the wrong shape is a miss


def unwritable(path: Path, text: str) -> None:
    raise OSError("the disk is full")


@pytest.mark.parametrize(
    "failure",
    [
        OSError("the disk is full"),
        UnicodeEncodeError("utf-8", "x", 0, 1, "surrogates not allowed"),
        RuntimeError("anything else"),
    ],
    ids=["os-error", "unicode-error", "any-error"],
)
def test_a_cache_that_cannot_be_written_loses_no_proposal(
    failure: Exception,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    def failing(path: Path, text: str) -> None:
        raise failure

    monkeypatch.setattr(propose, "_write", failing)
    caplog.set_level(logging.WARNING)
    proposer = Scripted(
        proposal(cat("a", LEDGER, label="ledger")), proposal(), proposal()
    )
    seed, dropped = propose_seed(
        [LONG_WORK], proposer, None, texts=TEXTS, cache_dir=tmp_path
    )
    assert [c.label for c in seed.categories] == ["ledger"] and dropped == []
    assert [r.getMessage() for r in caplog.records if r.name == propose.__name__] == [
        propose.CACHE_WARNING
    ]


def test_the_command_line_prints_one_warning_when_the_cache_cannot_be_written(
    cli: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    monkeypatch.setattr(propose, "_write", unwritable)
    scripted_cli(monkeypatch, ScriptedModel(*[replying(json.dumps(proposal()))] * 4))
    assert propose.main(["--out", str(tmp_path / "seed.json"), "--model", MODEL]) == 0
    assert capsys.readouterr().err.splitlines().count(propose.CACHE_WARNING) == 1


def test_a_form_the_kernel_raised_on_is_dropped_with_a_fixed_reason(
    monkeypatch: pytest.MonkeyPatch,
):
    class Refusing:
        refused: list[tuple[str, str]] = [
            ("{X} is too slow", build.KERNEL_RAISED + "RuntimeError"),
            ("{X} keeps one ledger", "the kernel's own words about the form"),
        ]

    monkeypatch.setattr(propose, "build_grammar", lambda seed, engine: Refusing())
    proposer = Scripted(
        proposal(
            LEDGER_VIEW,
            forms=[
                form("{X} is too slow", step("hold", text="too slow")),
                form(
                    "{X} keeps one ledger",
                    step("hold", text="one ledger", category="v"),
                ),
                form("{X} is fine", step("hold")),
            ],
        )
    )
    seed, dropped = propose_seed([ALPHA], proposer, object(), texts=TEXTS)  # pyright: ignore[reportArgumentType]
    assert [f.text for f in seed.forms] == ["{X} is fine"]
    assert [(d.what, d.reason) for d in dropped] == [
        ("{X} is too slow", propose.KERNEL_ERROR),
        ("{X} keeps one ledger", propose.KERNEL_REFUSED),
    ]


def test_a_work_id_that_is_not_a_slug_is_refused_before_any_call():
    proposer = Scripted(proposal())
    with pytest.raises(SeedError):
        _ = propose_seed(
            [work("../escape")], proposer, None, texts={"../escape": ALPHA_TEXT}
        )
    assert proposer.calls == []


def test_the_model_proposer_names_its_model_and_sends_the_counted_messages():
    model = ScriptedModel(replying(json.dumps(proposal())))
    proposer = model.proposer()
    assert proposer.model == MODEL
    _ = proposer.propose(ALPHA, "An invented chunk.", TOPICS)
    assert model.bodies()[0]["messages"] == propose.request_messages(
        ALPHA, "An invented chunk.", TOPICS
    )


# -- fix round 2: characters a proposal may hold, forms that carry the work, the limits per chunk -------------------


@pytest.mark.parametrize(
    "bad",
    ["\ud83d", "\x00", "\x1b[31m", "\u202e"],
    ids=["lone-surrogate", "nul", "escape-sequence", "right-to-left-override"],
)
@pytest.mark.parametrize("cached", [True, False], ids=["cache", "no-cache"])
def test_a_proposal_holding_characters_not_allowed_drops_its_chunk(
    bad: str, cached: bool, tmp_path: Path
):
    cache = tmp_path / "cache" if cached else None
    proposer = Scripted(
        proposal(cat("c", LEDGER, label="ledger", claim=f"the claim {bad} of c")),
        proposal(cat("v", VILLAGE, label="village")),
    )
    seed, dropped = propose_seed(
        [ALPHA, BETA], proposer, None, texts=TEXTS, cache_dir=cache
    )
    assert dropped == [Dropped("w-alpha", 1, "chunk", "", propose.BAD_CHARACTERS)]
    assert [c.label for c in seed.categories] == ["village"]  # the next chunk is read
    dump_seed(seed, tmp_path / "seed.json")
    if cache is not None:
        assert (
            not (cache / "w-alpha" / "1.json").exists()
            and (cache / "w-beta" / "1.json").is_file()
        )


def test_tabs_and_line_breaks_are_allowed_and_keys_are_checked_too():
    seed, dropped = run(
        proposal(
            cat(
                "c",
                LEDGER,
                label="ledger",
                claim="a claim\twith a tab,\r\nand two lines",
            )
        )
    )
    assert len(seed.categories) == 1 and dropped == []
    deep = proposal(cat("c", LEDGER, label="ledger", passage="p"))
    deep["categories"][0]["\u200bhidden"] = "a key with a zero-width space"
    _, dropped = run(deep)
    assert dropped == [Dropped("w-alpha", 1, "chunk", "", propose.BAD_CHARACTERS)]


def test_a_cached_proposal_holding_characters_not_allowed_is_a_miss(tmp_path: Path):
    _ = propose_seed(
        [ALPHA], Scripted(proposal()), None, texts=TEXTS, cache_dir=tmp_path
    )
    entry = tmp_path / "w-alpha" / "1.json"
    data = json.loads(entry.read_text(encoding="utf-8"))
    data["proposal"] = proposal(
        cat("c", LEDGER, label="ledger", claim="a claim \u202e reversed")
    )
    _ = entry.write_text(json.dumps(data), encoding="utf-8")
    again = Scripted(proposal(cat("v", LEDGER, label="ledger")))
    seed, dropped = propose_seed([ALPHA], again, None, texts=TEXTS, cache_dir=tmp_path)
    assert len(again.calls) == 1 and len(seed.categories) == 1 and dropped == []


def test_the_model_proposer_refuses_a_reply_holding_characters_not_allowed():
    model = ScriptedModel(
        replying(json.dumps(proposal(cat("c", LEDGER, label="\ud83d"))))
    )
    with pytest.raises(ValueError, match=propose.BAD_CHARACTERS):
        _ = model.proposer().propose(ALPHA, "An invented chunk.", TOPICS)


def test_a_form_of_47_steps_carrying_the_work_is_dropped():
    words = LONG_TEXT.split()
    literals = [" ".join(words[at : at + 10])[:80] for at in range(0, 470, 10)]
    steps = [step("hold", text=literal) for literal in literals]
    assert len(steps) == 47
    seed, dropped = run(proposal(forms=[form("{X} holds it all", *steps)]))
    assert seed.forms == () and [d.reason for d in dropped] == [propose.TOO_MANY_STEPS]
    seed, dropped = run(
        proposal(
            forms=[
                form(
                    "{X} keeps one ledger because {Y}",
                    step("hold", text="one ledger"),
                    step("ground", text="{Y}"),
                    step("qualify", text="in every season"),
                )
            ]
        )
    )
    assert len(seed.forms) == 1 and dropped == []  # three steps, short literals


def test_a_form_whose_text_or_literal_copies_eight_words_is_dropped():
    seven = "The orchard cooperative keeps one ledger for"  # seven words of the work
    eight = seven + " every"
    seed, dropped = run(
        proposal(
            forms=[
                form("{X} says a thing", step("hold", text=eight)),
                form("{X} says another thing", step("hold", text=seven)),
                form(
                    "Nobody should own the irrigation channels, because water belongs to {X}",
                    step("hold"),
                ),
            ]
        )
    )
    assert [f.text for f in seed.forms] == ["{X} says another thing"]
    assert [(d.what, d.reason) for d in dropped] == [
        ("{X} says a thing", propose.FORM_COPIES),
        (
            "Nobody should own the irrigation channels, because water belongs to {X}",
            propose.FORM_COPIES,
        ),
    ]


def test_a_copy_split_across_label_passage_and_claim_is_dropped():
    words = ALPHA_TEXT.split()
    label, passage, claim = (
        " ".join(words[at : at + 11]) for at in (0, 11, 22)
    )  # 33 words in a row, 11 a field
    assert len(label) <= 80
    seed, dropped = run(
        proposal(cat("c", LEDGER, label=label, passage=passage, claim=claim))
    )
    assert seed.categories == () and [d.reason for d in dropped] == [propose.COPIES]


def test_copies_hidden_by_a_zero_width_mark_or_a_made_up_hyphenated_break_are_dropped():
    marked = COPIED_LABEL.replace("irrigation", "irri\u2063gation")
    broken = COPIED_LABEL.replace("irrigation", "irri-\ngation")
    _, dropped = run(proposal(cat("c", LEDGER, label="one ledger", claim=marked)))
    assert [d.reason for d in dropped] == [
        propose.BAD_CHARACTERS
    ]  # a format character drops the chunk
    seed, dropped = run(proposal(cat("c", LEDGER, label="one ledger", claim=broken)))
    assert seed.categories == () and [d.reason for d in dropped] == [propose.COPIES]


def test_the_thirteenth_category_form_and_term_of_a_chunk_are_dropped():
    categories = [meaning("m", COSMO_A)] + [
        cat(f"c{n}", LEDGER, label=f"ledger {n}") for n in range(1, 13)
    ]
    forms = [
        form(f"{{X}} keeps ledger {n}", step("hold", text=f"ledger {n}"))
        for n in range(1, 14)
    ]
    terms = [term(f"word{n}", "m") for n in range(1, 14)]
    seed, dropped = run(proposal(*categories, forms=forms, terms=terms))
    assert (len(seed.categories), len(seed.forms), len(seed.terms)) == (12, 12, 12)
    assert dropped == [
        Dropped("w-alpha", 1, "category", "ledger 12", propose.TOO_MANY),
        Dropped("w-alpha", 1, "form", "{X} keeps ledger 13", propose.TOO_MANY),
        Dropped("w-alpha", 1, "term", "word13", propose.TOO_MANY),
    ]


def test_the_cache_key_covers_the_instructions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _ = propose_seed(
        [ALPHA], Scripted(proposal()), None, texts=TEXTS, cache_dir=tmp_path
    )
    same = Scripted()
    _ = propose_seed([ALPHA], same, None, texts=TEXTS, cache_dir=tmp_path)
    assert same.calls == []
    monkeypatch.setattr(
        propose, "instructions", lambda topics: "instructions that changed"
    )
    changed = Scripted(proposal())
    _ = propose_seed([ALPHA], changed, None, texts=TEXTS, cache_dir=tmp_path)
    assert len(changed.calls) == 1  # a changed prompt does not reuse old proposals


def test_the_command_line_writes_no_seed_when_the_kernel_raised_on_every_form(
    cli: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    reply = proposal(
        LEDGER_VIEW,
        forms=[
            form("{X} keeps one ledger", step("hold", text="one ledger")),
            form("{X} is fine", step("hold")),
        ],
    )
    scripted_cli(monkeypatch, ScriptedModel(replying(json.dumps(reply))))

    class Raising:
        refused: list[tuple[str, str]] = [
            ("{X} keeps one ledger", build.KERNEL_RAISED + "RuntimeEngineError"),
            ("{X} is fine", build.KERNEL_RAISED + "RuntimeEngineError"),
        ]

    monkeypatch.setattr(propose, "build_grammar", lambda seed, engine: Raising())
    out = tmp_path / "seed.json"
    assert (
        propose.main(["--out", str(out), "--model", MODEL, "--works", "w-alpha"]) == 1
    )
    assert propose.ENGINE_FAILED in capsys.readouterr().err.splitlines()
    assert not out.exists()
    assert FakeEngine.built[-1].stopped == 1


# -- fix round 2, follow-up: the text a proposer is given is cleaned first -------------------------------------------

SOFT = work("w-soft")
#: a work whose extracted text holds a soft hyphen inside a word and a zero-width space between words
SOFT_TEXT = (
    "The orchard co\u00adoperative keeps one ledger \u200bfor every grower.\n\n"
    "Central depots make every repair slow."
)
SOFT_CLEAN = SOFT_TEXT.replace("\u00ad", "").replace("\u200b", "")


def test_the_chunk_a_proposer_is_given_holds_no_control_or_format_character(
    tmp_path: Path,
):
    quote = "orchard cooperative keeps one ledger for every grower"  # as the cleaned chunk has it
    assert quote in SOFT_CLEAN and quote not in SOFT_TEXT
    proposer = Scripted(proposal(cat("c", quote, label="one ledger")))
    seed, dropped = propose_seed(
        [SOFT], proposer, None, texts={SOFT.id: SOFT_TEXT}, cache_dir=tmp_path
    )
    [(_, chunk, _)] = proposer.calls
    assert chunk == SOFT_CLEAN and "\u00ad" not in chunk and "\u200b" not in chunk
    assert [c.sources[0].quote for c in seed.categories] == [quote] and dropped == []
    assert verify_quote(
        SOFT_TEXT, quote
    )  # verified against the work's text as load_text gives it
    assert seed.problems({SOFT.id: SOFT_TEXT}) == []
    entry = json.loads((tmp_path / "w-soft" / "1.json").read_text(encoding="utf-8"))
    assert (
        entry["chunk_sha256"] == hashlib.sha256(SOFT_CLEAN.encode("utf-8")).hexdigest()
    )


def test_the_characters_a_chunk_is_cleaned_of_are_those_a_proposal_may_not_hold():
    for char in [
        "\t",
        "\n",
        "\r",
        " ",
        "a",
        "é",
        "\u2028",
        "\x00",
        "\x07",
        "\x0c",
        "\x1b",
        "\x7f",
        "\x85",
        "\u00ad",
        "\u200b",
        "\u202e",
        "\ufeff",
        "\ud83d",
        "\U000e0041",
    ]:
        assert propose.allowed_characters(char) == (propose.clean_text(char) == char), (
            repr(char)
        )
    assert propose.clean_text("a\x00b\u202ec\td\ne\rf\x0cg") == "a bc\td\ne\rf g"


def test_the_dry_run_counts_the_cleaned_text(
    cli: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    path = tmp_path / "w-soft.txt"
    _ = path.write_text(SOFT_TEXT, encoding="utf-8")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    manifest = tmp_path / "soft.toml"
    _ = manifest.write_text(
        f'[[work]]\nid = "w-soft"\ntitle = "{SOFT.title}"\npath = "{path}"\nsha256 = "{digest}"\nlicence = "invented"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(texts, "MANIFEST", manifest)
    assert propose.main(["--out", str(tmp_path / "seed.json"), "--dry-run"]) == 0
    assert capsys.readouterr().out.splitlines()[0] == counted(
        "w-soft", [sent(SOFT, SOFT_CLEAN)]
    )


GLUE = work("w-glue")


def test_a_removed_control_character_leaves_whitespace_not_a_glued_word():
    text = (
        "The ledger keeps every word\x0cnext season the growers read it aloud.\n\n"
        "The left\x00right channel is shared by every grower, and they go\x1bon sharing it."
    )
    across_the_page = (
        "keeps every word next season the growers"  # copied from the chunk
    )
    across_the_nul = "The left right channel is shared"
    across_the_escape = "they go on sharing it"
    proposer = Scripted(
        proposal(
            cat("p", across_the_page, label="pages"),
            cat("n", across_the_nul, label="nul"),
            cat("e", across_the_escape, label="escape"),
        )
    )
    seed, dropped = propose_seed([GLUE], proposer, None, texts={GLUE.id: text})
    [(_, chunk, _)] = proposer.calls
    assert "word next" in chunk and "left right" in chunk and "go on" in chunk
    assert verify_quote(text, across_the_page)  # a form feed is whitespace to squash
    assert [c.label for c in seed.categories] == ["pages"]
    # a quotation across a NUL or an ESC of the work's text does not verify: dropped, the safe direction
    assert [(d.what, d.reason) for d in dropped] == [
        ("nul", propose.NOT_FOUND),
        ("escape", propose.NOT_FOUND),
    ]


# -- fix round 3: caps before costly checks, a chunk in its own try, copying bounded per chunk -----------------------


def test_an_enormous_form_text_cannot_abort_a_run_or_its_resume(tmp_path: Path):
    huge = "{X} " + "a" * 999_999
    assert len(huge) == 1_000_003
    proposer = Scripted(
        proposal(cat("c", LEDGER, label="ledger"), forms=[form(huge, step("hold"))]),
        proposal(cat("v", VILLAGE, label="village")),
    )
    seed, dropped = propose_seed(
        [ALPHA, BETA], proposer, None, texts=TEXTS, cache_dir=tmp_path
    )
    assert [c.label for c in seed.categories] == [
        "ledger",
        "village",
    ]  # the next chunk's entries are kept
    assert [(d.kind, d.reason) for d in dropped] == [("form", propose.TOO_LONG)]
    dump_seed(seed, tmp_path / "seed.json")
    resume = Scripted()
    assert propose_seed(
        [ALPHA, BETA], resume, None, texts=TEXTS, cache_dir=tmp_path
    ) == (seed, dropped)
    assert resume.calls == []  # the chunk was cached, and reading it back completes too


def test_a_chunk_whose_checking_raises_is_dropped_alone_and_quarantined(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    real = propose.verify_quote

    def breaks_on_channels(text: str, quote: str) -> bool:
        if quote == CHANNELS:
            raise RuntimeError("a check broke")
        return real(text, quote)

    monkeypatch.setattr(propose, "verify_quote", breaks_on_channels)
    proposer = Scripted(
        proposal(
            cat("a", LEDGER, label="ledger"), cat("b", CHANNELS, label="channels")
        ),
        proposal(cat("v", VILLAGE, label="village")),
    )
    seed, dropped = propose_seed(
        [ALPHA, BETA], proposer, None, texts=TEXTS, cache_dir=tmp_path
    )
    assert [c.label for c in seed.categories] == [
        "village"
    ]  # "ledger" went with its chunk
    assert dropped == [Dropped("w-alpha", 1, "chunk", "", propose.UNPROCESSABLE)]
    assert not (tmp_path / "w-alpha" / "1.json").exists()
    first = tmp_path / "w-alpha" / "1.unprocessable.json"
    assert first.is_file()  # set aside, not lost
    assert (tmp_path / "w-beta" / "1.json").is_file()
    # a cached proposal whose checking raises is renamed (never deleted), so a resume asks again; the name taken by
    # the proposal quarantined above is left alone
    monkeypatch.setattr(propose, "verify_quote", real)
    _ = propose_seed(
        [ALPHA],
        Scripted(proposal(cat("b", CHANNELS, label="channels"))),
        None,
        texts=TEXTS,
        cache_dir=tmp_path,
    )
    assert (tmp_path / "w-alpha" / "1.json").is_file()
    cached = (tmp_path / "w-alpha" / "1.json").read_bytes()
    earlier = first.read_bytes()
    assert cached != earlier
    monkeypatch.setattr(propose, "verify_quote", breaks_on_channels)
    resume = Scripted()
    _, dropped = propose_seed([ALPHA], resume, None, texts=TEXTS, cache_dir=tmp_path)
    assert resume.calls == [] and dropped == [
        Dropped("w-alpha", 1, "chunk", "", propose.UNPROCESSABLE)
    ]
    assert not (tmp_path / "w-alpha" / "1.json").exists()
    assert first.read_bytes() == earlier
    assert (tmp_path / "w-alpha" / "1.unprocessable-2.json").read_bytes() == cached


def test_an_entry_over_a_cap_reaches_no_costly_check(monkeypatch: pytest.MonkeyPatch):
    from construction_games.seed import model

    seen: list[tuple[str, tuple[Any, ...]]] = []

    def spy(name: str, real: Any) -> Any:
        def wrapper(*args: Any) -> Any:
            seen.append((name, args))
            return real(*args)

        return wrapper

    monkeypatch.setattr(model, "skeleton", spy("skeleton", model.skeleton))
    monkeypatch.setattr(propose, "skeleton", spy("skeleton", propose.skeleton))
    monkeypatch.setattr(propose, "verify_quote", spy("verify", propose.verify_quote))
    monkeypatch.setattr(propose, "copies_text", spy("copies", propose.copies_text))
    text = "{X} " + "b" * 49_996
    long_claim = "c" * 401
    _, dropped = run(
        proposal(
            cat("c", LEDGER, label="ledger", claim=long_claim),
            forms=[form(text, step("hold"))],
        )
    )
    assert [(d.kind, d.reason) for d in dropped] == [
        ("category", propose.TOO_LONG),
        ("form", propose.TOO_LONG),
    ]
    # neither entry reached skeleton, verify_quote or copies_text: the only calls are the preflight's, on its
    # built-in sample, never on the work's text or on anything the proposal holds
    proposed = {ALPHA_TEXT, LEDGER, "ledger", long_claim, text}
    assert seen and not any(arg in proposed for _, args in seen for arg in args)
    assert all(len(arg) < 100 for _, args in seen for arg in args)


def cover_word(n: int) -> str:
    """An invented four-letter word, distinct for each ``n`` under 17,576."""
    return "".join(chr(97 + (n // 26**k) % 26) for k in range(3)) + "o"


COVER = work("w-cover")
COVER_WORDS = [cover_word(n) for n in range(1000)]
COVER_TEXT = " ".join(COVER_WORDS) + "."
COVER_QUOTE = " ".join(COVER_WORDS[990:995])


def test_fragments_spread_over_a_chunks_entries_are_dropped_as_a_chunk():
    assert chunks(COVER_TEXT) == [COVER_TEXT]

    def run_of(
        k: int,
    ) -> str:  # eleven words, at 25-word steps: no two runs adjacent in the work
        return " ".join(COVER_WORDS[25 * k : 25 * k + 11])

    rows = [
        cat(
            f"c{n}",
            COVER_QUOTE,
            label=run_of(3 * n),
            passage=run_of(3 * n + 1),
            claim=run_of(3 * n + 2),
        )
        for n in range(12)
    ]
    seed, dropped = propose_seed(
        [COVER], Scripted(proposal(*rows)), None, texts={COVER.id: COVER_TEXT}
    )
    assert seed.categories == ()
    assert dropped == [Dropped("w-cover", 1, "chunk", "", propose.CHUNK_COPIES)]


def test_honest_paraphrases_sharing_a_few_short_phrases_are_kept():
    seed, dropped = run(
        proposal(
            cat(
                "a",
                LADDERS,
                label="sharing pays",
                claim="A grower gains more than she lends, the work says.",
            ),
            cat(
                "b",
                CHANNELS,
                label="water is common",
                claim="Nobody should own the channels of the valley.",
            ),
            cat(
                "c",
                DEPOTS,
                label="central repair is slow",
                claim="Repairs take long when the depots are central.",
            ),
            cat(
                "d",
                LEDGER,
                label="one ledger",
                claim="Every grower is written in one shared ledger.",
            ),
            forms=[
                form(
                    "{X} keeps one ledger",
                    step("hold", text="one ledger", category="d"),
                )
            ],
        )
    )
    assert len(seed.categories) == 4 and len(seed.forms) == 1 and dropped == []


def test_the_sentences_that_state_a_limit_are_built_from_its_constant():
    from construction_games.seed import model

    assert propose.TOO_MANY_STEPS == f"the form has more than {model.MAX_STEPS} steps"
    assert (
        propose.QUOTE_TOO_LONG
        == f"the quotation is longer than {texts.MAX_QUOTE} characters"
    )


def test_the_command_line_warns_and_exits_3_when_the_kernel_raised_on_some_forms(
    cli: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    reply = proposal(
        LEDGER_VIEW,
        forms=[
            form("{X} keeps one ledger", step("hold", text="one ledger")),
            form("{X} is fine", step("hold")),
        ],
    )
    scripted_cli(monkeypatch, ScriptedModel(replying(json.dumps(reply))))

    class RaisingOnOne:
        refused: list[tuple[str, str]] = [
            ("{X} is fine", build.KERNEL_RAISED + "RuntimeEngineError")
        ]

    monkeypatch.setattr(propose, "build_grammar", lambda seed, engine: RaisingOnOne())
    out = tmp_path / "seed.json"
    assert (
        propose.main(["--out", str(out), "--model", MODEL, "--works", "w-alpha"]) == 3
    )
    assert propose.KERNEL_WARNING in capsys.readouterr().err.splitlines()
    assert [f.text for f in load_seed(out).forms] == [
        "{X} keeps one ledger"
    ]  # written without the form


# -- fix round 4: a preflight, quarantine instead of deletion, a circuit breaker -------------------------------------

SIX = work("w-six")
#: six paragraphs, each a chunk of its own (no two fit in 6,000 characters)
SIX_TEXT = "\n\n".join(paragraph(20 + n, 380) for n in range(6))
SIX_CHUNKS = chunks(SIX_TEXT)
SIX_TEXTS = {SIX.id: SIX_TEXT}


def opening(chunk: str) -> str:
    """The first five words of an invented chunk: a quotation no other chunk of its work holds."""
    return " ".join(chunk.split()[:5])


def readings(pieces: Sequence[str]) -> list[dict[str, Any]]:
    """One proposal per chunk: a category quoting the chunk's opening, labelled ``chunk <number>``."""
    return [
        proposal(cat("c", opening(piece), label=f"chunk {number}"))
        for number, piece in enumerate(pieces, start=1)
    ]


def breaking_on(*quotes: str) -> Any:
    """``verify_quote`` raising for ``quotes`` only (so the preflight's sample passes)."""
    real = propose.verify_quote

    def check(text: str, quote: str) -> bool:
        if quote in quotes:
            raise RuntimeError("a check broke on " + quote)
        return real(text, quote)

    return check


def files(directory: Path) -> dict[str, bytes]:
    """Every file under ``directory``, by its path relative to it."""
    return {
        path.relative_to(directory).as_posix(): path.read_bytes()
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


def never(*_: object, **__: object) -> Any:
    raise AssertionError("called, and it must not be")


def test_a_parser_that_cannot_load_stops_the_run_before_it_costs_anything(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from construction_games.seed import model

    replies = readings(LONG_CHUNKS)
    seed, dropped = propose_seed(
        [LONG_WORK], Scripted(*replies), None, texts=TEXTS, cache_dir=tmp_path
    )
    assert len(seed.categories) == 3 and dropped == []
    before = files(tmp_path)
    assert sorted(before) == ["w-long/1.json", "w-long/2.json", "w-long/3.json"]

    def cannot_load(*_: object, **__: object) -> Any:
        raise OSError("the parser's model, named in " + SECRET + ", cannot be loaded")

    monkeypatch.setattr(model, "normalised_form", cannot_load)
    monkeypatch.setattr(propose._Cache, "read", never)  # pyright: ignore[reportPrivateUsage]
    model.skeleton.cache_clear()
    resume = Scripted(*replies)
    try:
        with pytest.raises(SeedError) as raised:
            _ = propose_seed([LONG_WORK], resume, None, texts=TEXTS, cache_dir=tmp_path)
    finally:
        model.skeleton.cache_clear()
    assert str(raised.value) == "the local checks cannot run: OSError"
    assert str(raised.value) == f"{propose.CHECKS_CANNOT_RUN}: OSError"
    assert (
        raised.value.__cause__ is None and raised.value.__suppress_context__
    )  # the error's own words are not carried
    assert resume.calls == []  # nothing was requested
    assert files(tmp_path) == before  # and no cache file was read, removed or changed


@pytest.mark.parametrize(
    "name", ["verify_quote", "quote_is_substantial", "copies_text", "covered_words"]
)
def test_any_local_check_that_raises_on_the_sample_stops_the_run_first(
    name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    def broken(*_: object, **__: object) -> Any:
        raise ValueError("a check broke on " + SECRET)

    monkeypatch.setattr(propose, name, broken)
    proposer = Scripted(proposal())
    with pytest.raises(SeedError) as raised:
        _ = propose_seed([ALPHA], proposer, None, texts=TEXTS, cache_dir=tmp_path)
    assert str(raised.value) == "the local checks cannot run: ValueError"
    assert proposer.calls == [] and files(tmp_path) == {}


def test_three_unprocessable_chunks_in_a_row_stop_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    assert len(SIX_CHUNKS) == 6
    real = propose.verify_quote
    monkeypatch.setattr(
        propose, "verify_quote", breaking_on(*map(opening, SIX_CHUNKS[1:4]))
    )
    replies = readings(SIX_CHUNKS)
    proposer = Named(MODEL, *replies)
    with pytest.raises(SeedError) as raised:
        _ = propose_seed([SIX], proposer, None, texts=SIX_TEXTS, cache_dir=tmp_path)
    assert str(raised.value) == propose.BREAKER
    assert propose.BREAKER == "three chunks in a row could not be processed; stopping"
    assert propose.BREAKER_RUN == 3
    # chunks 5 and 6 were never requested
    assert [chunk for _, chunk, _ in proposer.calls] == SIX_CHUNKS[:4]
    kept = files(tmp_path)
    assert sorted(kept) == [
        "w-six/1.json",
        "w-six/2.unprocessable.json",
        "w-six/3.unprocessable.json",
        "w-six/4.unprocessable.json",
    ]
    # a quarantined proposal is whole, in the format of a cache file
    for number in (2, 3, 4):
        entry = json.loads(kept[f"w-six/{number}.unprocessable.json"])
        assert entry == {
            "model": MODEL,
            "chunk_sha256": hashlib.sha256(
                SIX_CHUNKS[number - 1].encode("utf-8")
            ).hexdigest(),
            "instructions_sha256": hashlib.sha256(
                propose.instructions(TOPICS).encode("utf-8")
            ).hexdigest(),
            "proposal": replies[number - 1],
        }
    assert json.loads(kept["w-six/1.json"])["proposal"] == replies[0]
    # once the fault is mended, a resume asks for chunks 2 to 6 only, and the quarantined files stay
    monkeypatch.setattr(propose, "verify_quote", real)
    resume = Named(MODEL, *replies[1:])
    seed, dropped = propose_seed(
        [SIX], resume, None, texts=SIX_TEXTS, cache_dir=tmp_path
    )
    assert [chunk for _, chunk, _ in resume.calls] == SIX_CHUNKS[1:]
    assert [c.label for c in seed.categories] == [f"chunk {n}" for n in range(1, 7)]
    assert dropped == []
    after = files(tmp_path)
    assert all(after[name] == data for name, data in kept.items())
    assert sorted(set(after) - set(kept)) == [f"w-six/{n}.json" for n in range(2, 7)]


def test_one_unprocessable_chunk_is_quarantined_and_a_resume_asks_only_for_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    real = propose.verify_quote
    monkeypatch.setattr(propose, "verify_quote", breaking_on(opening(LONG_CHUNKS[1])))
    replies = readings(LONG_CHUNKS)
    seed, dropped = propose_seed(
        [LONG_WORK], Scripted(*replies), None, texts=TEXTS, cache_dir=tmp_path
    )
    assert [c.label for c in seed.categories] == ["chunk 1", "chunk 3"]
    assert dropped == [Dropped("w-long", 2, "chunk", "", propose.UNPROCESSABLE)]
    kept = files(tmp_path)
    assert sorted(kept) == [
        "w-long/1.json",
        "w-long/2.unprocessable.json",
        "w-long/3.json",
    ]
    assert json.loads(kept["w-long/2.unprocessable.json"])["proposal"] == replies[1]
    monkeypatch.setattr(propose, "verify_quote", real)
    resume = Scripted(replies[1])
    seed, dropped = propose_seed(
        [LONG_WORK], resume, None, texts=TEXTS, cache_dir=tmp_path
    )
    assert [chunk for _, chunk, _ in resume.calls] == [LONG_CHUNKS[1]]
    assert [c.label for c in seed.categories] == ["chunk 1", "chunk 2", "chunk 3"]
    assert dropped == []
    after = files(tmp_path)
    assert sorted(after) == sorted([*kept, "w-long/2.json"])
    assert all(after[name] == data for name, data in kept.items())


def test_a_quarantined_file_is_never_read_as_a_hit(tmp_path: Path):
    reply = proposal(cat("a", LEDGER, label="ledger"))
    _ = propose_seed([ALPHA], Scripted(reply), None, texts=TEXTS, cache_dir=tmp_path)
    cached = tmp_path / "w-alpha" / "1.json"
    quarantined = tmp_path / "w-alpha" / "1.unprocessable.json"
    cached.rename(
        quarantined
    )  # a file a run could have read back, now under the quarantine name
    again = Scripted(reply)
    seed, dropped = propose_seed([ALPHA], again, None, texts=TEXTS, cache_dir=tmp_path)
    assert len(again.calls) == 1  # asked again: the quarantined file was not a hit
    assert [c.label for c in seed.categories] == ["ledger"] and dropped == []
    assert cached.is_file() and quarantined.is_file()


def test_a_cached_proposal_that_cannot_be_moved_to_quarantine_is_left_where_it_is(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    """Not decided by the rulings: decided so that no paid-for proposal is lost."""
    reply = proposal(cat("b", CHANNELS, label="channels"))
    _ = propose_seed([ALPHA], Scripted(reply), None, texts=TEXTS, cache_dir=tmp_path)
    before = files(tmp_path)
    assert sorted(before) == ["w-alpha/1.json"]

    def refuses(*_: object, **__: object) -> None:
        raise OSError("the file cannot be moved")

    monkeypatch.setattr(propose.os, "replace", refuses)
    monkeypatch.setattr(propose, "verify_quote", breaking_on(CHANNELS))
    caplog.set_level(logging.WARNING)
    resume = Scripted()
    _, dropped = propose_seed([ALPHA], resume, None, texts=TEXTS, cache_dir=tmp_path)
    assert resume.calls == [] and dropped == [
        Dropped("w-alpha", 1, "chunk", "", propose.UNPROCESSABLE)
    ]
    assert files(tmp_path) == before  # neither moved nor removed
    assert [r.getMessage() for r in caplog.records if r.name == propose.__name__] == [
        propose.CACHE_WARNING
    ]


def test_a_proposer_failure_between_unprocessable_chunks_neither_counts_nor_resets(
    monkeypatch: pytest.MonkeyPatch,
):
    """Not decided by the rulings: only a chunk that assembles shows the local checks work, so only it resets the
    count; a chunk the proposer failed on says nothing either way."""
    quotes = [opening(piece) for piece in SIX_CHUNKS]
    replies = readings(SIX_CHUNKS)
    monkeypatch.setattr(
        propose, "verify_quote", breaking_on(quotes[0], quotes[2], quotes[3])
    )
    proposer = Scripted(
        replies[0], RuntimeError("the proposer broke"), replies[2], replies[3]
    )
    with pytest.raises(SeedError) as raised:
        _ = propose_seed([SIX], proposer, None, texts=SIX_TEXTS)
    assert str(raised.value) == propose.BREAKER
    assert len(proposer.calls) == 4  # stopped at chunk 4: chunks 5 and 6 never asked


def test_a_chunk_that_assembles_resets_the_count_of_unprocessable_chunks(
    monkeypatch: pytest.MonkeyPatch,
):
    quotes = [opening(piece) for piece in SIX_CHUNKS]
    monkeypatch.setattr(
        propose,
        "verify_quote",
        breaking_on(quotes[0], quotes[1], quotes[3], quotes[4]),
    )
    proposer = Scripted(*readings(SIX_CHUNKS))
    seed, dropped = propose_seed([SIX], proposer, None, texts=SIX_TEXTS)
    assert len(proposer.calls) == 6  # two in a row, twice: the run completes
    assert [c.label for c in seed.categories] == ["chunk 3", "chunk 6"]
    assert dropped == [
        Dropped("w-six", n, "chunk", "", propose.UNPROCESSABLE) for n in (1, 2, 4, 5)
    ]


def test_the_command_line_exits_non_zero_and_writes_no_seed_when_the_local_checks_cannot_run(
    cli: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    def broken(*_: object, **__: object) -> Any:
        raise OSError("a check broke on " + SECRET)

    model = ScriptedModel()
    scripted_cli(monkeypatch, model)
    monkeypatch.setattr(propose, "covered_words", broken)
    out = tmp_path / "seed.json"
    assert propose.main(["--out", str(out), "--model", MODEL]) != 0
    printed = capsys.readouterr()
    assert "the local checks cannot run: OSError" in printed.err
    assert SECRET not in printed.out + printed.err
    assert model.requests == [] and not out.exists() and files(cli) == {}
    assert FakeEngine.built[-1].stopped == 1


def test_the_command_line_exits_non_zero_and_writes_no_seed_when_the_breaker_trips(
    cli: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    # w-alpha's one chunk, then w-long's first two: three in a row, across works
    pieces = [ALPHA_TEXT, *LONG_CHUNKS[:2]]
    replies = readings(pieces)
    model = ScriptedModel(*[replying(json.dumps(reply)) for reply in replies])
    scripted_cli(monkeypatch, model)
    monkeypatch.setattr(
        propose, "verify_quote", breaking_on(*[opening(piece) for piece in pieces])
    )
    out = tmp_path / "seed.json"
    assert propose.main(["--out", str(out), "--model", MODEL]) != 0
    assert propose.BREAKER in capsys.readouterr().err
    assert len(model.requests) == 3 and not out.exists()  # w-long's third: not asked
    assert sorted(files(cli)) == [
        "w-alpha/1.unprocessable.json",
        "w-long/1.unprocessable.json",
        "w-long/2.unprocessable.json",
    ]
    assert FakeEngine.built[-1].stopped == 1


@pytest.mark.parametrize(
    "name",
    [
        "MAX_QUOTE",
        "MIN_QUOTE_CHARS",
        "MIN_QUOTE_WORDS",
        "MIN_CONTENT_WORDS",
        "CONTENT_LETTERS",
        "MAX_LABEL",
        "MAX_PASSAGE",
        "MAX_CLAIM",
        "MAX_STEPS",
        "MAX_FORM_TEXT",
        "MAX_LITERAL",
        "MAX_TERM",
        "MAX_PER_CHUNK",
    ],
)
def test_the_prompt_states_each_limit_from_its_constant(
    name: str, monkeypatch: pytest.MonkeyPatch
):
    before = propose.instructions(TOPICS)
    old = getattr(propose, name)
    assert isinstance(old, int) and "7777" not in before
    monkeypatch.setattr(propose, name, 7777)
    after = propose.instructions(TOPICS)
    assert "7777" in after and after != before
    # the number is the only thing that changed
    assert after.replace("7777", str(old)) == before


def test_a_cache_file_nested_too_deeply_to_parse_is_a_miss(tmp_path: Path):
    entry = tmp_path / "w-alpha" / "1.json"
    entry.parent.mkdir(parents=True)
    _ = entry.write_text("[" * 100_000 + "]" * 100_000, encoding="utf-8")
    proposer = Scripted(proposal(cat("a", LEDGER, label="ledger")))
    seed, dropped = propose_seed(
        [ALPHA], proposer, None, texts=TEXTS, cache_dir=tmp_path
    )
    assert len(proposer.calls) == 1  # a miss: asked again
    assert [c.label for c in seed.categories] == ["ledger"] and dropped == []
    replaced = json.loads(entry.read_text(encoding="utf-8"))
    assert replaced["proposal"]["categories"][0]["label"] == "ledger"
