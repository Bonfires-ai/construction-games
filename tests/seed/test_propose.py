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
from construction_games.seed import propose, texts
from construction_games.seed.build import build_grammar
from construction_games.seed.model import (
    Category,
    Form,
    Seed,
    Step,
    Term,
    dump_seed,
    load_seed,
    quote_sha256,
    structural_problems,
)
from construction_games.seed.propose import Dropped, ModelProposer, chunks, propose_seed
from construction_games.seed.texts import SeedError, Work, load_bibliography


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
NOT_FOUND = "the quotation is not found in the work"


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
            work="w-alpha",
            passage="the first page",
            quote=LEDGER,
            quote_sha256=quote_sha256(LEDGER),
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
            "the quotation is longer than 300 characters",
        ),
        Dropped("w-alpha", 1, "category", "another work", NOT_FOUND),
    ]


@pytest.mark.parametrize(
    ("fields", "reason"),
    [
        ({"topic": "gardening"}, "the topic is not one of"),
        (
            {"topic": "ethereum"},
            "the topic is not one of",
        ),  # a known topic, but not asked for
        ({"state": "belief"}, "the state is not one of"),
        ({"label": ""}, "label is not a non-empty string"),
        ({"claim": None}, "claim is not a non-empty string"),
        ({"passage": 7}, "passage is not a non-empty string"),
        ({"quote": ["a", "list"]}, "quote is not a non-empty string"),
        ({"key": 5}, "key is not a non-empty string"),
        ({"key": {"a": 1}}, "key is not a non-empty string"),
        ({"topic": ["decentralization"]}, "the topic is not one of"),
        ({"opposes": "c9"}, "opposes is not a list of keys"),
        ({"opposes": [1, 2]}, "opposes is not a list of keys"),
        ({"label": "?!…"}, "the label gives no id"),
    ],
)
def test_a_category_with_a_bad_field_is_dropped(fields: dict[str, Any], reason: str):
    row = cat("c1", LEDGER, label="the ledger")
    row.update(fields)
    seed, dropped = run(proposal(row), topics=("decentralization", "cosmolocalism"))
    assert seed.categories == ()
    [drop] = dropped
    assert (drop.work, drop.chunk, drop.kind) == ("w-alpha", 1, "category")
    assert drop.reason.startswith(reason), drop.reason
    assert drop.what == (row["label"] if isinstance(row["label"], str) else "")


def test_a_category_missing_a_field_is_dropped():
    for field in ("key", "topic", "state", "label", "claim", "passage", "quote"):
        row = cat("c1", LEDGER, label="the ledger")
        del row[field]
        seed, [drop] = run(proposal(row))
        assert seed.categories == () and field in drop.reason, field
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
    reason = "its key is used by more than one category of the chunk"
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
    assert (ledger.label, ledger.claim, ledger.quote) == (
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
    assert [(c.id, c.quote) for c in seed.categories] == [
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
            "step 1 cites the key 'gone', which names no kept category",
        ),
        Dropped(
            "w-alpha",
            1,
            "form",
            "{X} is in the ledger",
            "step 1 cites the key 'nowhere', which names no kept category",
        ),
    ]


@pytest.mark.parametrize(
    ("bad", "reason"),
    [
        (form("{X} is planted", step("plant")), "step 1: unknown tool 'plant'"),
        (
            form("{X} is slow", {"tool": "hold", "args": {"about": "{X}"}}),
            "step 1: the args name ['about'], but the tool 'hold' takes ['about', 'text']",
        ),
        (
            form("{X} is slow for {Y}", step("hold", text="slow")),
            "no step uses the text's slot {Y}",
        ),
        (
            form("{X} is slow", step("hold", text="{Z}")),
            "step 1: the args use the slot {Z}, which the text does not have",
        ),
        (
            form("{X} is owned by nobody", step("hold", text="owned", category="r")),
            f"step 1: '{CHANNEL_ID}' is a reason category, but the tool 'hold' fills position",
        ),
        (form("{X} is slow"), "has no steps"),
        (
            form(
                "because {Y}", step("ground", about="{X}", text="{Y}"), answers="reason"
            ),
            "its about argument must be the literal 'asked'",
        ),
        (
            form(
                "tied to {Y}",
                step("link", about=ASKED_ABOUT, text="{Y}", to="{Y}"),
                answers="link",
            ),
            "the tool 'link' takes ['about', 'text', 'to'], but an answer form gives only about and text",
        ),
        (form("", step("hold")), "text is not a non-empty string"),
        (form(["{X} is slow"], step("hold")), "text is not a non-empty string"),
        ({"text": "{X} is slow", "steps": "hold"}, "steps is not a list of steps"),
        (form("{X} is slow", "hold"), "steps is not a list of steps"),
        (form("{X} is slow", step(["hold"])), "step 1: tool is not a string"),
        (
            form("{X} is slow", {"tool": "hold", "args": ["{X}", "slow"]}),
            "step 1: args is not an object of strings",
        ),
        (
            form("{X} is slow", step("hold", text=3)),
            "step 1: args is not an object of strings",
        ),
        (
            form("{X} is slow", step("hold", category=["v"])),
            "step 1: category is not a key or null",
        ),
        (
            form("{X} is slow", step("hold"), answers=["reason"]),
            "answers is not a state or null",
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
    assert reason in drop.reason, drop.reason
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
    same = "is one form to the kernel with a form already kept (the same literals once normalised)"
    assert dropped == [
        Dropped("w-long", 2, "form", "{Y} Is too  slow", same),
        Dropped("w-long", 2, "form", "{X} are too slow", same),
        Dropped("w-long", 2, "form", "Because of {Z}", same),
        Dropped(
            "w-long",
            2,
            "form",
            "because of {Y}",
            "shares its text with a kept answer form",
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
        (term("ledger", "v"), f"'{LEDGER_ID}' is a position category, not a meaning"),
        (term("cosmo-local", "nowhere"), "the key 'nowhere' names no kept category"),
        (term("cosmo-local", "gone"), "the key 'gone' names no kept category"),
        (term("cosmo-local"), "names no meaning category"),
        (term("peer to peer", "m"), "is not one word"),
        (term("cosmo-local", "m", topic="ethereum"), "the topic is not one of"),
        (term("cosmo-local", "m", topic="gardening"), "the topic is not one of"),
        (term(7, "m"), "text is not a non-empty string"),
        (
            {"text": "cosmo-local", "topic": "cosmolocalism", "categories": "m"},
            "categories is not a list of keys",
        ),
        ({"text": "cosmo-local", "categories": ["m"]}, "the topic is not one of"),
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
    assert reason in drop.reason, drop.reason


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
            "the same term is already kept under the topic 'cosmolocalism'",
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
        Dropped("w-long", 1, "chunk", "", "the proposer failed (RuntimeError)"),
        Dropped("w-long", 2, "chunk", "", "the proposal is not a JSON object"),
    ]


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        ("a string", "the proposal is not a JSON object"),
        (None, "the proposal is not a JSON object"),
        (
            {"categories": [], "forms": []},
            "the proposal's terms is missing or not a list",
        ),
        (
            {"categories": {}, "forms": [], "terms": []},
            "the proposal's categories is missing or not a list",
        ),
        (
            {"categories": [], "forms": ["{X} is slow"], "terms": []},
            "an entry of the proposal's forms is not an object",
        ),
        (
            {"categories": [], "forms": [], "terms": [], "extra": {1, 2}},
            "the proposal is not JSON data",
        ),
        (propose.ProposalError("the reply is not JSON"), "the reply is not JSON"),
        (ValueError(SECRET), "the proposer failed (ValueError)"),
        (TimeoutError(SECRET), "the proposer failed (TimeoutError)"),
    ],
)
def test_a_proposal_not_of_the_shape_drops_its_chunk(reply: Any, reason: str):
    seed, dropped = run(
        reply, proposal(cat("c", VILLAGE, label="kept")), works=(ALPHA, BETA)
    )
    assert [c.work for c in seed.categories] == ["w-beta"]  # the next chunk is read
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
    assert (
        json.loads((tmp_path / "w-long" / "1.json").read_text(encoding="utf-8"))
        == CACHED_REPLIES[0]
    )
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
    assert dropped == [
        Dropped("w-long", 2, "chunk", "", "the proposer failed (TimeoutError)")
    ]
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
    third = Scripted()
    _, dropped = propose_seed([LONG_WORK], third, None, texts=TEXTS, cache_dir=tmp_path)
    assert third.calls == []
    assert dropped == [
        Dropped(
            "w-long",
            3,
            "chunk",
            "",
            f"the cached proposal {broken} cannot be read as JSON",
        )
    ]


# -- the returned seed -----------------------------------------------------------------------------------------------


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
    with pytest.raises(SeedError, match="unknown tool 'plant'"):
        _ = run(proposal(forms=[form("{X} is planted", step("plant"))]))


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
        Dropped("w-alpha", 1, "chunk", "", "the proposer failed (HTTPStatusError 401)"),
        Dropped("w-beta", 1, "chunk", "", "the proposer failed (ReadTimeout)"),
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
            f'[[work]]\nid = "{id}"\ntitle = "{id}, invented"\npath = "{path}"\nsha256 = "{digest}"\n'
            + 'licence = "invented"\n'
        )
    manifest = tmp_path / "bibliography.toml"
    _ = manifest.write_text("\n".join(rows), encoding="utf-8")
    return manifest


def test_without_texts_each_work_is_read_from_its_file(tmp_path: Path):
    works = load_bibliography(bibliography(tmp_path))
    proposer = Scripted(proposal(cat("c", LEDGER, label="ledger")), *[proposal()] * 3)
    seed, dropped = propose_seed(works, proposer, None)
    assert [c.work for c in seed.categories] == ["w-alpha"] and dropped == []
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


def test_dry_run_prints_what_would_be_sent_and_sends_nothing(
    cli: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], offline: list[str]
):
    out = tmp_path / "seed.json"
    requested = len(offline)
    alpha, long_ = len(ALPHA_TEXT), sum(len(c) for c in LONG_CHUNKS)
    assert propose.main(["--out", str(out), "--dry-run"]) == 0
    printed = capsys.readouterr().out.splitlines()
    assert printed[:2] == [
        f"w-alpha: 1 chunks, {alpha} characters to send",
        f"w-long: 3 chunks, {long_} characters to send",
    ]
    assert printed[2].startswith(f"total: 4 chunks, {alpha + long_} characters to send")
    assert not out.exists() and len(offline) == requested
    # the limit, the works asked for, and what the cache already holds
    _ = (cli / "w-long").mkdir(parents=True)
    _ = (cli / "w-long" / "1.json").write_text(json.dumps(proposal()), encoding="utf-8")
    assert (
        propose.main(
            ["--out", str(out), "--dry-run", "--works", "w-long", "--limit-chunks", "2"]
        )
        == 0
    )
    printed = capsys.readouterr().out.splitlines()
    assert (
        printed[0]
        == f"w-long: 1 chunks, {len(LONG_CHUNKS[1])} characters to send (1 more cached)"
    )
    assert printed[1].startswith(
        f"total: 1 chunks, {len(LONG_CHUNKS[1])} characters to send"
    )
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


def test_a_run_writes_the_seed_prints_counts_and_stops_the_engine(
    cli: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    seed, dropped = run(
        proposal(
            LEDGER_VIEW,
            cat("gone", "a sentence the work never says", label="unverified"),
            forms=[
                form(
                    "{X} keeps one ledger",
                    step("hold", text="one ledger", category="v"),
                )
            ],
        )
    )
    dropped.append(
        Dropped(
            "w-alpha",
            1,
            "form",
            "{X}!",
            "refused by the kernel: it has no literal word",
        )
    )
    seen: dict[str, Any] = {}

    def proposed(
        works: Sequence[Work], proposer: Any, engine: Any, **options: Any
    ) -> tuple[Seed, list[Dropped]]:
        seen.update(
            works=[w.id for w in works], proposer=proposer, engine=engine, **options
        )
        return seed, dropped

    FakeEngine.built = []
    monkeypatch.setattr(propose, "RuntimeEngine", FakeEngine)
    monkeypatch.setattr(httpx, "Client", REAL_CLIENT)
    monkeypatch.setattr(propose, "propose_seed", proposed)
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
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
    assert load_seed(out) == seed
    assert (seen["works"], seen["limit_chunks"], seen["cache_dir"]) == (
        ["w-alpha"],
        3,
        cli,
    )
    assert isinstance(seen["proposer"], ModelProposer)
    [engine] = FakeEngine.built
    assert seen["engine"] is engine and (
        engine.port,
        engine.started,
        engine.stopped,
    ) == (9771, 1, 1)
    printed = capsys.readouterr()
    assert KEY not in printed.out + printed.err
    assert LEDGER not in printed.out  # counts and labels, never a quotation
    assert "1  category: the quotation is not found in the work" in printed.out
    assert "1  form: refused by the kernel: it has no literal word" in printed.out

    def failing(*_: object, **__: object) -> tuple[Seed, list[Dropped]]:
        raise RuntimeError("the run broke")

    monkeypatch.setattr(propose, "propose_seed", failing)
    with pytest.raises(RuntimeError):
        _ = propose.main(["--out", str(out), "--model", MODEL])
    assert FakeEngine.built[-1].stopped == 1  # stopped in a finally


# -- on the engine ---------------------------------------------------------------------------------------------------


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
        d.reason.startswith("refused by the kernel: ") and "no literal" in d.reason
        for d in dropped
    )
    assert seed.problems(TEXTS) == []
    grammar = build_grammar(seed, interview_engine)
    assert grammar.refused == [] and grammar.answers is None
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
