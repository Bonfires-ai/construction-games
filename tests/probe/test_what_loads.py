"""What "anything that loads into the engine" admits in practice (spec 5.1; the A/B of 5.7 rests on the last-but-one).

Each probe tries one kind of construction and records what happened: it loads, or it does not load with the message
of whatever refused it (the kernel's compiler, its teaching, its registry, or the engine), or it was not run here. A
"does not load" is a finding, never a test failure; only a bug in the probe itself fails a test. The findings note is
``docs/findings/05-what-loads.md``.

Every runtime probe runs on the office (its ten verbs, ``office-catalogue.json``) over an empty graph, on the kernel's
runtime engine; the extraction probe runs on the kernel's extraction engine armed with the pinned PropBank image.
"""

from __future__ import annotations

import asyncio
import copy
import json
from typing import Any

import pytest

from construction_games.probe.report import ProbeResult

pytestmark = pytest.mark.needs_fcg

TEACHER = "Ana"
OTHER = "Milo"
CHAT = "c-office"
#: the taught phrase the runtime probes share: a new form over the office's ``make`` verb
FILE = (["file {X}"], ["make a ticket from {X}"])
#: a sentence the PropBank image reads (the pyfcg demo's give.01), the control of the extraction probe
IMAGE_SENTENCE = "I gave flowers to my mother."
#: a verb the image has no construction for; the probe teaches it a frame of its own name
NEW_VERB_SENTENCE = "Ana blorfed the report."
NEW_VERB_UNSEEN = "Milo blorfed the invoice."
NEW_ROLESET = "blorfe.01"
#: the probe's PropBank annotation of NEW_VERB_SENTENCE, in the CoNLL columns pyfcg's demo uses (the lemma is the
#: parser's: spaCy lemmatises "blorfed" as "blorfe")
NEW_VERB_CONLL = (
    "/    0   0   Ana       /     /         -          -    (ARG0*)\n"
    "/    0   1   blorfed   /     /    blorfe   blorfe.01    (V*)\n"
    "/    0   2   the       /     /         -          -    (ARG1*\n"
    "/    0   3   report    /     /         -          -     *)\n"
    "/    0   4   .         /     /         -          -     *\n\n"
)


# -- helpers ---------------------------------------------------------------------------------------------------------


def _turn(text: str, speaker: str = TEACHER) -> Any:
    from memory_kernel.runtime.executor import Turn

    return Turn(
        text=text, speaker=speaker, addressee=None, participants=(TEACHER, OTHER), chat_id=CHAT, message_id=None
    )


def _plan(runtime: Any, text: str, speaker: str = TEACHER) -> Any:
    return asyncio.run(runtime.plan(_turn(text, speaker)))


def _plan_text(plan: Any) -> str:
    """A plan as a detail shows it: status, then its pending tool steps, else its diagnostics."""
    if plan.tool_steps:
        steps = ", ".join(f"{s['tool']}({_args(s['args'])})" for s in plan.tool_steps)
        return f"{plan.status}: {steps}"
    why = "; ".join(plan.diagnostics) or "no diagnostic"
    return f"{plan.status} ({why})"


def _args(args: dict[str, Any]) -> str:
    return ", ".join(f"{k}={v!r}" for k, v in args.items())


def _teach(runtime: Any, forms: list[str], body: list[Any]) -> Any:
    from memory_kernel.runtime.teach import TeachRequest, teach

    return teach(runtime.store, runtime.engine, TeachRequest(forms, body, {}, TEACHER, CHAT), registry=runtime.registry)


def _comprehend(engine: Any, text: str) -> tuple[Any, Any]:
    from memory_kernel.runtime.normalise import normalise

    norm = normalise(text)
    return norm, engine.comprehend(norm.text)


def _predicates(meaning: Any) -> list[tuple[str, ...]]:
    """A meaning's predicates with its variables blanked (the engine renames them): name and constants only."""
    return sorted(
        tuple("?" if isinstance(a, str) and a.startswith("?") else str(a).lower() for a in p) for p in meaning
    )


def _hand_root(cxn_id: str, form: list[Any], meaning: list[list[str]]) -> Any:
    from memory_kernel.runtime.constructions import CxnSpec

    return CxnSpec(id=cxn_id, kind="hand", unit="root", form=form, meaning=meaning, status="live")


def _tool_meaning(tool: str, *args: str) -> list[list[str]]:
    """The one-step procedure a catalogue card's meaning is (``runtime.catalogue._cards``)."""
    return [["procedure", "?p", tool], ["seq", "?p", "1", "?s1"], [tool, "?s1", *args]]


def _frames(frames: Any) -> str:
    if not frames:
        return "no frame"
    return "; ".join(
        f"{f['roleset']}(" + ", ".join(f"{role}={text!r}" for role, text, _ in f["roles"]) + ")" for f in frames
    )


def _rolesets(frames: Any) -> list[str]:
    return [f["roleset"] for f in frames or []]


#: the raw construction's turn and meaning: the office's look, at a place no card names
RAW_TEXT = "look around the whole office"
RAW_MEANING = [*_tool_meaning("look", "?place"), ["const", "?place", "office"]]


def _raw_construction(normalised_text: str) -> Any:
    """A root ``pyfcg.Construction`` written by hand: one literal sequence over the whole normalised text (FCG Go's
    regex characters written as one-character classes, as the kernel's compiler writes them), and ``RAW_MEANING``."""
    import pyfcg

    pattern = json.dumps("".join(f"[{c}]" if c in ".?|*[]{}$" else c for c in normalised_text), ensure_ascii=False)
    return pyfcg.Construction(
        "raw.look-around",
        conditional_pole=[
            ["?raw-unit", {"#meaning": copy.deepcopy(RAW_MEANING)}, {"#form": [["sequence", pattern, "?l", "?r"]]}]
        ],
        contributing_pole=[["?raw-unit", {"boundaries": ["?l", "?r"]}]],
        attributes={"score": 0.5, "label": "root"},
    )


# -- the probes ------------------------------------------------------------------------------------------------------


def test_taught_phrase_over_existing_verb(office_runtime, record):
    """A new phrase over an office verb, through ``teach`` then ``confirm``; then another user's turn uses it."""
    from memory_kernel.runtime.teach import confirm

    runtime = office_runtime()
    draft = _teach(runtime, *FILE)
    if draft.problems:
        record(ProbeResult("taught_phrase_over_existing_verb", False, f"teach refused: {draft.problems}"))
        return
    live = confirm(runtime.store, runtime.engine, draft.draft_id, by=TEACHER)
    plan = _plan(runtime, "file broken printer", speaker=OTHER)
    tools = [s["tool"] for s in plan.tool_steps]
    loads = bool(live) and all(s.status == "live" for s in live) and plan.status == "needs_tools" and tools == ["make"]
    record(
        ProbeResult(
            "taught_phrase_over_existing_verb",
            loads,
            f"teach 'file {{X}}' = 'make a ticket from {{X}}' staged {[s.id for s in draft.specs]}; confirm returned "
            f"{[(s.id, s.status) for s in live]}; 'file broken printer', said by another user, plans "
            f"{_plan_text(plan)}",
        )
    )


def test_new_slot_type(office_runtime, record):
    """A slot of kind ``colour`` (outside np, name, clause, time, verb): through the kernel's compiler, then the same
    construction compiled as an np slot and rewritten to ``colour`` by hand, with a ``colour`` filler, on the engine."""
    from memory_kernel.runtime.constructions import CONSUME, CompileError, CxnSpec, compile_spec

    def paint(fills: str) -> CxnSpec:
        form: list[Any] = ["paint", {"slot": "x", "fills": fills}]
        return CxnSpec(id="probe.paint", kind="hand", unit="root", form=form, meaning=[["paint", "?x"]], status="live")

    colour = CxnSpec(
        id="probe.colour",
        kind="hand",
        unit="filler",
        fills="np",
        form=[CONSUME],
        meaning=[["colour-span", "?x", "?l", "?r"]],
        status="live",
    )
    try:
        compile_spec(paint("colour"))
    except CompileError as exc:
        kernel = f"the kernel's compiler refuses it: {exc}"
        compiled = False
    else:
        kernel, compiled = "the kernel's compiler accepts it", True

    runtime = office_runtime()
    by_hand = [
        compile_spec(paint("np")).cxn,
        compile_spec(colour).cxn,
    ]
    for cxn in by_hand:
        _retype(cxn.conditional_pole, "np", "colour")
        _retype(cxn.contributing_pole, "np", "colour")
        runtime.engine.add(cxn)
    _, reading = _comprehend(runtime.engine, "paint teal")
    engine_reads = reading is not None and reading.complete and {"probe.paint", "probe.colour"} <= set(reading.applied)
    seen = "no reading" if reading is None else f"complete={reading.complete}, applied={list(reading.applied)}"
    record(
        ProbeResult(
            "new_slot_type",
            compiled and engine_reads,
            f"{kernel}. On the engine, the same root and a consuming filler, compiled as np and retyped to 'colour' "
            f"by hand, {'load and comprehend' if engine_reads else 'do not comprehend'} 'paint teal' ({seen})"
            + (
                ": the closed set of slot kinds is the kernel's (constructions.Fills), not the engine's"
                if engine_reads
                else ""
            ),
        )
    )


def _retype(pole: Any, old: str, new: str) -> None:
    """Every ``slot`` feature of a compiled pole that names ``old``, renamed ``new`` (in place)."""
    for unit in pole:
        for features in unit[1:]:
            if isinstance(features, dict) and features.get("slot") == old:
                features["slot"] = new


def test_new_meaning_keyword(office_runtime, record):
    """A meaning op outside the closed keyword set (and outside the catalogue): taught as a structured step, then as
    a hand row whose meaning uses it, then a turn that reads through that row."""
    taught = _teach(office_runtime(), ["beam {X}"], [{"call": "teleport", "args": {"item": "{X}"}}])
    row = _hand_root("probe.beam", ["beam", {"slot": "x", "fills": "np"}], _tool_meaning("teleport", "?x"))
    runtime = office_runtime(row)
    plan = _plan(runtime, "beam the stapler")
    tools = [s["tool"] for s in plan.tool_steps]
    record(
        ProbeResult(
            "new_meaning_keyword",
            plan.status == "needs_tools" and tools == ["teleport"],
            f"teach refuses the structured step: {taught.problems}; a hand row whose meaning uses 'teleport' compiles "
            f"and loads (the compiler checks only the meaning's shape), and 'beam the stapler' plans "
            f"{_plan_text(plan)}",
        )
    )


def test_raw_pyfcg_construction(office_runtime, record):
    """A ``pyfcg.Construction`` written by hand (no ``CxnSpec``, no compiler) added straight to the runtime grammar
    (``RuntimeEngine.add`` after the office loads), matched against the normalised text; then planned."""
    from memory_kernel.runtime.normalise import normalise

    runtime = office_runtime()
    norm = normalise(RAW_TEXT)
    runtime.engine.add(_raw_construction(norm.text))
    reading = runtime.engine.comprehend(norm.text)
    returns = reading is not None and reading.complete and _predicates(reading.meaning) == _predicates(RAW_MEANING)
    seen = "no reading" if reading is None else f"complete={reading.complete}, meaning={reading.meaning}"
    plan = _plan(runtime, RAW_TEXT)
    record(
        ProbeResult(
            "raw_pyfcg_construction",
            returns,
            f"added to the runtime grammar with RuntimeEngine.add over the normalised text {norm.text!r}; "
            f"comprehension {'returns' if returns else 'does not return'} its meaning ({seen}); the runtime then plans "
            f"{RAW_TEXT!r} as {_plan_text(plan)} (reading applied {plan.reading.get('applied')})",
        )
    )


def test_new_object_kind(office_runtime, record):
    """A construction whose slot carries an entity kind the office does not have (``Plant``, beside the store's
    Person, Organisation, Artifact and Place), over the office's ``put``; then a turn that names a plant."""
    from memory_kernel.runtime.constructions import CxnSpec, compile_spec

    form = ["water", {"slot": "x", "fills": "np", "kind": "Plant"}]
    row = _hand_root("probe.water", form, [*_tool_meaning("put", "?x", "?place"), ["const", "?place", "windowsill"]])
    compile_spec(CxnSpec.from_json(row.to_json()))  # a CompileError here would be a probe bug: kind is a slot note
    runtime = office_runtime(row)
    plan = _plan(runtime, "water the fern")
    named = any("fern" in json.dumps(s["args"]) for s in plan.tool_steps)
    typed = "plant" in json.dumps(plan.tool_steps).lower()
    checks = [s.get("checks") for s in plan.tool_steps]
    record(
        ProbeResult(
            "new_object_kind",
            named and typed,
            f"the slot's kind note 'Plant' compiles (the compiler ignores slot notes); 'water the fern' plans "
            f"{_plan_text(plan)} with checks {checks}: the plan {'names' if named else 'does not name'} the fern, "
            "and the kind Plant "
            + ("reaches its tool steps" if typed else "reaches neither its tool steps nor their checks")
            + " (in the kernel's docs a kind lives in the catalogue's parameters and the store's four labels, not in a "
            "construction)",
        )
    )


def test_extraction_side_construction(extraction, tmp_path, record):
    """Constructions for a new verb learned by the engine's own PropBank learner from one annotated sentence, then
    added to the PropBank agent's grammar that holds the image: its constructions and its categorial network (links
    typed, transitive closure not recomputed), at the Lisp level (pyfcg has no route that copies a construction)."""
    import pyfcg

    agent = extraction.agent
    before = {s: agent.comprehend(s) for s in (IMAGE_SENTENCE, NEW_VERB_SENTENCE)}
    image_size = extraction.size(agent.grammar.id)

    conll = tmp_path / "blorfe.conll"
    conll.write_text(NEW_VERB_CONLL)
    learner = pyfcg.PropBankAgent("cg-learned")
    learner.learn_grammar_from_conll_file(str(conll))
    learned = sorted(learner.grammar.cxns)
    a, b = extraction.grammar(agent.grammar.id), extraction.grammar(learner.grammar.id)
    merged = extraction.lisp(
        f"(let* ((a {a}) (b {b}) (cna (categorial-network a)) (cnb (categorial-network b)) (links 0))"
        "  (dolist (cxn (constructions-list b)) (add-cxn cxn a))"
        "  (add-categories (categories cnb) cna :recompute-transitive-closure nil)"
        "  (dolist (type (link-types cnb))"
        "    (dolist (category (categories cnb))"
        "      (dolist (other (neighbouring-categories category cnb :link-type type))"
        "        (add-link category other cna :link-type type :recompute-transitive-closure nil)"
        "        (incf links))))"
        "  (list links (length (constructions-list a)) (nr-of-categories cna)))"
    )
    after = {s: agent.comprehend(s) for s in (IMAGE_SENTENCE, NEW_VERB_SENTENCE, NEW_VERB_UNSEEN)}

    covered = NEW_ROLESET in _rolesets(after[NEW_VERB_SENTENCE])
    image_kept = merged[1] == image_size + len(learned) and _rolesets(after[IMAGE_SENTENCE]) == _rolesets(
        before[IMAGE_SENTENCE]
    )
    # what the learning route does to the grammar it learns into: the image agent's own grammar, learned into
    agent.learn_grammar_from_conll_file(str(conll))
    replaced = extraction.size(agent.grammar.id)
    record(
        ProbeResult(
            "extraction_side_construction",
            covered and image_kept,
            f"image grammar: {image_size} constructions; before: {IMAGE_SENTENCE!r} -> "
            f"{_frames(before[IMAGE_SENTENCE])}, {NEW_VERB_SENTENCE!r} -> {_frames(before[NEW_VERB_SENTENCE])}. "
            f"Learned from one CoNLL sentence: {learned}; added with {merged[0]} typed links: {merged[1]} "
            f"constructions, {merged[2]} categories. After: {IMAGE_SENTENCE!r} -> {_frames(after[IMAGE_SENTENCE])}; "
            f"{NEW_VERB_SENTENCE!r} -> {_frames(after[NEW_VERB_SENTENCE])}; unseen {NEW_VERB_UNSEEN!r} -> "
            f"{_frames(after[NEW_VERB_UNSEEN])} (comprehend-and-extract-frames). Learning straight into the image "
            f"agent replaces its grammar: {image_size + len(learned)} -> {replaced} constructions",
        )
    )


def test_formulation(office_runtime, record):
    """Production: the meaning a taught phrase reads a turn as, its variables instantiated (as pyfcg's
    ``comprehend_and_formulate`` does), formulated on the runtime grammar; and, as a control, the meaning of the raw
    literal construction of ``test_raw_pyfcg_construction``. The engine's ``/fcg-formulate`` route is called through the
    runtime engine's private ``_post``: the kernel has no formulate."""
    import pyfcg
    from memory_kernel.runtime.engine import GRAMMAR_ID, RuntimeEngineError
    from memory_kernel.runtime.normalise import normalise
    from memory_kernel.runtime.teach import confirm

    runtime = office_runtime()
    draft = _teach(runtime, *FILE)
    assert draft.problems == [], draft.problems  # the first probe's phrase: a refusal here is not this probe's answer
    confirm(runtime.store, runtime.engine, draft.draft_id, by=TEACHER)
    raw = normalise(RAW_TEXT)
    runtime.engine.add(_raw_construction(raw.text))
    answers = {}
    for label, text in (("taught 'file {X}'", "file broken printer"), ("raw control", RAW_TEXT)):
        _, reading = _comprehend(runtime.engine, text)
        assert reading is not None and reading.complete, (text, reading)
        meaning = pyfcg.instantiate_variables([[str(a) for a in p] for p in reading.meaning])
        try:
            answer = runtime.engine._post(
                "/fcg-formulate", {"meaning": meaning, "grammar": GRAMMAR_ID, "package": None}
            )
        except RuntimeEngineError as exc:
            answer = f"refused: {exc}"
        answers[label] = (text, meaning, answer)
    taught_answer = answers["taught 'file {X}'"][2]
    record(
        ProbeResult(
            "formulation",
            isinstance(taught_answer, str) and bool(taught_answer.strip()) and not taught_answer.startswith("refused"),
            "; ".join(
                f"{label}: {text!r} reads as {meaning}, and /fcg-formulate answers {answer!r}"
                for label, (text, meaning, answer) in answers.items()
            ),
        )
    )
