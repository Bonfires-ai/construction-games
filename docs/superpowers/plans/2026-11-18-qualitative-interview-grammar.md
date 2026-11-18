# Qualitative Interview Grammar Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An interviewing agent (Hermes in the end) run inside a symbolic harness: a construction grammar seeded from five written works fills a per-person state graph where it can read, bounds and records what the agent fills where it cannot, grows in batches from what the agent had to read itself, and ends in one agent that can only say what the graph supports.

**Architecture:** A new `construction_games.interview` family of packages on the pinned kernel runtime (memory-kernel 2.0.1): a catalogue of seven state-change tools, a reader that turns a turn into effects with receipts, a harness that tells the agent what is open and accepts or refuses the fills it proposes, a state fold over an append-only input log, then seed building, batch growth, analysis, the agent's harness and a small web page. Kernel defects found on the way are fixed in a kernel worktree and bridged in the demo by named shims until the pin moves.

**Tech Stack:** Python 3.12, memory-kernel 2.0.1, pyfcg 3.3, the pinned FCG Go engine, pytest, httpx (OpenRouter, wording only), numpy, FastAPI + uvicorn (web extra), `pdftotext`.

**Spec:** `docs/superpowers/specs/2026-11-18-qualitative-interview-grammar-design.md`. Read it first; this plan argues from it.

The spec covers several subsystems. They are kept in one plan as seven units, each ending in software that runs on its own, so work can stop after any unit. Unit K (kernel) runs beside the others.

## Global Constraints

- The demo runs on memory-kernel `v2.0.1` as pinned in `pyproject.toml`. Demo code never patches the kernel in place; every workaround lives in `src/construction_games/interview/kernel_shims.py`.
- Construction reading uses no model. Every test of `Reader` runs inside `construction_games.guards.no_chat_calls()`.
- The interview is run by an agent, which is a model. It reaches the state graph only through the harness: it may ask about a state the harness names, and it may fill a state only through `Harness.propose_fill`, which refuses a state that is not open and a span that is not verbatim in the person's last turn. An agent-read fill is an input event, is marked `source="agent"`, and counts in the table only once the person confirms it.
- Models are allowed in exactly five places: the interviewing agent, proposing seed entries, proposing batch entries, proposing categories, wording the group agent's answer. Each sits behind a protocol with a scripted fake for tests.
- Engine port `9771` (the probes own 9761, 9762, 9861). One engine at a time, stopped in a `finally`. Engine tests carry `@pytest.mark.needs_fcg` and are run with `-m needs_fcg`.
- Turns are parsed on `en_core_web_sm` in tests (`MK_TURN_SPACY_MODEL`).
- Interview data is private. Everything under `data/interview/` is git-ignored; no transcript text, span or person id enters the repo, a test fixture, a commit message or a log line at INFO.
- No source text of the bibliography in the repo: a quotation of at most 300 characters and its sha256 only.
- Nobody is named. People are opaque ids (`p-` + 8 hex). The agent never quotes a contributor.
- Growth is additive: a batch never changes or removes a live construction.
- Spec values used verbatim: batch every 3 sessions; a trial form goes live after confirmations from 2 different people, at least 1 elaborated, with no correction or rejection; growth stops after 2 batches in a row with no new category; reflection copy is `You said “{span}”. Is that right?`.
- Every "Commit" step uses the repo's `/commit` skill. Nothing is pushed; pushes and kernel releases are Carlos's.
- Per task, after the edits: `ruff format` and `ruff check` on the touched files only, then one `basedpyright` run on them.
- Before editing a kernel symbol, run GitNexus impact on it and report the blast radius. If the GitNexus server is down, say so and trace callers with grep.

## Review Focus

1. A turn that is empty, only whitespace, longer than a slot can hold (the filler pattern stops at 200 characters), or holding characters the compiler refuses in literals (`+ ( ) \ ^ "`) or a sentinel: it is logged, read as a gap, and nothing raises. Tests in Task 3.
2. The agent proposes a fill whose span is a paraphrase, comes from an earlier turn, or targets a state that is not open: the harness refuses it with the reason and the state graph is unchanged. Tests in Task 5.
3. A bare "no" to a reflection, repeated: the state returns to open, the interviewer does not reflect the same fill again, and the probe budget still ends the topic. Test in Task 5.
4. The engine dies mid-session: the turn is already in the input log, the person is told to try again, and a later replay fills the state. Test in Task 5.
5. A confirmed fill whose turn reads differently under a newer grammar: the table keeps the confirmed version and shows the new reading as proposed. Test in Task 10.

---

## Files

```
src/construction_games/interview/   schema.py catalogue.json log.py reader.py state.py grade.py
                                    policy.py harness.py agent.py chat.py kernel_shims.py
src/construction_games/hermes/      (Task H1, if the fit holds)
src/construction_games/seed/        texts.py model.py build.py propose.py bibliography.toml seed.json
src/construction_games/growth/      batch.py versions.py
src/construction_games/analysis/    categories.py table.py findings.py
src/construction_games/agent/       answer.py harness.py
src/construction_games/web/         app.py pages/*.html
tests/interview/ tests/seed/ tests/growth/ tests/analysis/ tests/agent/ tests/web/
docs/findings/07-kernel-ledger.md   08-interview-demo.md
```

---

## Unit K: kernel work

### Task K0: The ledger, the shim module and the kernel worktree

**Files:**
- Create: `docs/findings/07-kernel-ledger.md`, `src/construction_games/interview/kernel_shims.py`, `tests/interview/test_kernel_shims.py`, `tests/interview/conftest.py`
- Modify: `.gitignore` (add `data/interview/`)

**Interfaces:**
- Produces: `kernel_shims.unmark_term_filler(cxn: pyfcg.Construction, term: str) -> pyfcg.Construction`; `kernel_shims.SHIMS: dict[str, str]` (shim name → ledger id); the `interview_engine` fixture (a started `RuntimeEngine` on port 9771, package-scoped, stopped at teardown) and `make_runtime(catalogue, *rows)` fixture in `tests/interview/conftest.py`, modelled on `tests/probe/conftest.py` (`MemoryWriter`, `NoGraph`).

- [ ] **Step 1: Create the kernel worktree.** `git -C /home/at0x/Vaults/Bonfires/memory_kernel worktree add /home/at0x/Vaults/Bonfires/mk-oss-2-0-2 -b fix/2.0.2-interview-runtime release/2.0.1`. Run its runtime tests unchanged and record the command that works and the pass count in the ledger: `cd /home/at0x/Vaults/Bonfires/mk-oss-2-0-2 && PYTHONPATH=src /home/at0x/Vaults/Bonfires/mk-oss/.venv/bin/python -m pytest tests/unit/runtime -q`. If that interpreter does not run them, find the one that does before going on.
- [ ] **Step 2: Write the ledger.** A table with columns `id | symptom | repro (test name) | verdict | shim | kernel commit | status`, and two rows: `K1` (one-word filler never applies when the word alone is tagged a verb) and `K2` (clause slot binds both roles, reading incomplete). Below the table, the rule in Step 6.
- [ ] **Step 3: Write the failing tests.**

```python
@pytest.mark.needs_fcg
def test_term_filler_applies_with_shim(make_runtime, interview_engine):
    rt = make_runtime(CATALOGUE)                       # teaches "{X} is too slow" -> hold
    cxn = unmark_term_filler(compile_spec(term_filler("stigmergy")).cxn, "stigmergy")
    interview_engine.add(cxn)
    reading = interview_engine.comprehend(normalise("stigmergy is too slow").text)
    assert "concept.stigmergy" in reading.applied and reading.complete

def test_filler_shim_still_needed():
    patterns = {json.dumps(c.conditional_pole, ensure_ascii=False) for c in compiled(term_filler("stigmergy"))}
    assert not any('\\"stigmergy\\"' in p for p in patterns), "kernel now compiles the unmarked word: delete the shim"
```

- [ ] **Step 4: Run them.** `pytest tests/interview/test_kernel_shims.py -m "needs_fcg or not needs_fcg" -v`. Expected: the first FAILS (no `unmark_term_filler`), the second PASSES.
- [ ] **Step 5: Implement `unmark_term_filler`.** It rewrites the filler's one `#form` sequence pattern to the lowercased term, quoted, and returns the construction. Re-run: both PASS.
- [ ] **Step 6: Write the standing rule into the ledger**, verbatim: "When a task meets kernel behaviour that blocks it: add a row; write the smallest failing test in the kernel worktree; if the fix stays inside one file of `src/memory_kernel/runtime/` and changes no public signature, fix it there and add a shim here with a `*_still_needed` test; otherwise stop and bring it to Carlos. A shim is deleted in the commit that moves the pin."
- [ ] **Step 7: Commit.** `feat(interview): kernel ledger, shim module and engine fixtures`

### Task K1: One-word fillers compile an as-written alternate (kernel)

**Files (in `/home/at0x/Vaults/Bonfires/mk-oss-2-0-2`):**
- Modify: `src/memory_kernel/runtime/constructions.py` (the alternates code around `_marked_as_written`), its module docstring line "A filler is normalised bare only", `CHANGELOG.md`
- Test: `tests/unit/runtime/test_constructions.py`

- [ ] **Step 1: Impact.** GitNexus impact on `_marked_as_written` and `compile_spec`; report it.
- [ ] **Step 2: Write the failing test.**

```python
def test_one_word_filler_also_reads_the_word_as_written():
    spec = CxnSpec(id="t.stigmergy", kind="mined", unit="filler", fills="np", status="live",
                   form=["stigmergy"], meaning=[["name-span", "?x", "?l", "?r"]])
    patterns = [json.dumps(c.conditional_pole, ensure_ascii=False) for c in compiled(spec)]
    assert any("⟪stigmergy⟫" in p for p in patterns)       # the bare reading, kept
    assert any('\\"stigmergy\\"' in p for p in patterns)    # the word as written, added
```

- [ ] **Step 3: Run it.** Expected: FAIL on the second assertion.
- [ ] **Step 4: Implement.** Extend the alternate that one-word parts already get to one-word literal fillers: when the bare normalisation of the single literal is a marked verb, add an alternate whose pattern is the word as written, lowercased. No alternate when they are equal ("ethereum").
- [ ] **Step 5: Run** the new test, then `tests/unit/runtime -q`. Expected: all PASS, same count as Task K0 plus one.
- [ ] **Step 6: Commit in the kernel worktree** with a `CHANGELOG.md` line under 2.0.2. Record the commit in the ledger; status "fixed, unreleased".

### Task K2: The clause slot that does not complete

**Files:**
- Create: `tests/interview/test_kernel_repros.py`
- Modify: `docs/findings/07-kernel-ledger.md`

- [ ] **Step 1: Write the repro.** A `needs_fcg` test that stores the mined row `[{"slot":"x","fills":"np"}, "is too slow because", {"slot":"y","fills":"clause"}]` → `ground(?x, ?y)` and reads three turns: "the onboarding is too slow because nobody owns it", "…because the team is small", "…because Ana left". It records for each: `complete`, `applied`, the bound slots, `left`.
- [ ] **Step 2: Find the cause.** Read how a clause slot is filled (`base.py` clause fillers, `constructions.py` on fillers that must consume their whole span). State in the ledger which of these it is: no clause filler reads that text; a filler leaves text in the root; the reference "it" has no window; other.
- [ ] **Step 3: Decide by the standing rule.** A kernel defect → failing kernel test and fix as in K1. By design → write the rule the seed must follow into the ledger (for example "a reason slot is an np slot, or the form ends with a slot that takes the rest of the sentence through `np-bare`") and pin it with a passing test in `test_kernel_repros.py`.
- [ ] **Step 4: Commit.** `docs(interview): clause-slot finding and its rule`

### Task K3: Move the pin (only after Carlos publishes 2.0.2)

- [ ] Change `pyproject.toml` to the published tag, reinstall, run `pytest tests/interview/test_kernel_shims.py`. Each `*_still_needed` test that now fails names a shim to delete; delete it and its callers' use, re-run everything, update the ledger, commit.

---

## Unit 1: the interview core

### Task 1: States and catalogue

**Files:**
- Create: `src/construction_games/interview/schema.py`, `src/construction_games/interview/catalogue.json`
- Test: `tests/interview/test_schema.py`

**Interfaces:**
- Produces:
  - `TOPICS = ("ethereum", "decentralization", "cosmolocalism")`
  - `STATES = ("meaning", "position", "reason", "objection", "example", "condition", "link")`
  - `PARENT: dict[str, str | None]` = meaning→None, position→meaning, reason/objection/condition/link→position, example→reason
  - `TOOL_STATE` = mean→meaning, hold→position, ground→reason, object→objection, exemplify→example, qualify→condition, link→link
  - `Status = Literal["not_asked", "open", "asked_empty", "proposed", "confirmed", "declined", "withdrawn", "reopened"]`
  - `load_catalogue() -> Catalogue` (kernel `parse_catalogue` over `catalogue.json`)
  - Every tool takes `about: str, text: str`; `link` also takes `to: str`. All `x-side-effect: true`, `x-consent: "speaker_turn"`, no `x-forms`.

- [ ] **Step 1: Tests.** `test_catalogue_loads` (seven tools, names equal `set(TOOL_STATE)`); `test_every_state_reaches_a_root` (following `PARENT` from any state ends at `None` in at most 3 steps); `test_tool_state_covers_states`.
- [ ] **Step 2: Run, expect FAIL. Step 3: Implement. Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit.** `feat(interview): state schema and catalogue`

### Task 2: The input log and the state fold

**Files:**
- Create: `src/construction_games/interview/log.py`, `src/construction_games/interview/state.py`
- Test: `tests/interview/test_state.py`

**Interfaces:**
- Consumes: `schema`.
- Produces:
  - `Event(kind: Literal["said", "asked", "agent_fill"], session: str, person: str, topic: str, seq: int, text: str | None = None, state: str | None = None, about: str | None = None, span: tuple[int, int] | None = None, model: str | None = None)`. An `agent_fill` names a state, a target and a span of the preceding `said` event's text.
  - `InputLog(path: Path)` with `append(event) -> None` (fsync before return) and `events(session: str | None = None) -> list[Event]`; JSONL.
  - `Receipt(constructions: tuple[str, ...], grammar: str, span: tuple[int, int], asked: str | None)`
  - `Effect(tool: str, about: str, text: str, to: str | None, receipt: Receipt)`
  - `Read(sentence: str, effects: tuple[Effect, ...], reply: Literal["yes", "no"] | None, unread: bool)`
  - `ReadFn = Callable[[str, tuple[str, str] | None], list[Read]]`
  - `Fill(state: str, about: str, text: str, version: int, status: Status, receipt: Receipt | None, same_as: str | None, source: Literal["construction", "agent"], model: str | None)`
  - `Refused(reason: Literal["state_not_open", "span_not_in_turn", "no_turn"])`; `admit_agent_fill(state: SessionState, last_said: Event | None, fill_state: str, about: str, span: tuple[int, int]) -> Refused | None`
  - `SessionState` with `fills: dict[tuple[str, str], list[Fill]]` (versions, oldest first), `unattached: list[Effect]`, `gaps: list[tuple[int, str | None]]` (seq, asked state), `focus: tuple[str, str] | None`, `current(state, about) -> Fill | None`, `status(state, about) -> Status`, `open() -> list[tuple[str, str]]`
  - `fold(events: Iterable[Event], read: ReadFn) -> SessionState`

- [ ] **Step 1: Tests**, each with a fake `read` built from a dict of text → `Read`s:
  - `test_fill_opens_children`: a `hold` on `ethereum` makes reason, objection, condition, link `open`.
  - `test_fill_before_parent_is_unattached_then_attached`: a `ground` before any `hold` sits in `unattached`; after the `hold` it is a `reason` fill.
  - `test_correction_adds_a_version`: two `hold`s on one target give `version == 2`, the first kept.
  - `test_yes_confirms_only_that_version`: `asked` + "yes" confirms v1; a later v2 is `proposed`.
  - `test_bare_no_reopens`: "no" alone makes the status `reopened`.
  - `test_reason_under_two_positions_is_two_nodes`: the second carries `same_as` naming the first.
  - `test_unread_answer_is_a_gap_with_the_asked_state`.
  - `test_fold_is_pure`: folding the same events twice gives equal states.
  - `test_agent_fill_is_proposed_and_marked`: an `agent_fill` on an open state gives a `proposed` fill with `source == "agent"`, `receipt is None`, and its text equal to the span of the turn.
  - `test_agent_fill_on_a_closed_state_is_ignored_by_the_fold` and `admit_agent_fill` returns `Refused("state_not_open")`.
  - `test_agent_fill_span_outside_the_turn_is_refused`.
  - `test_agent_fill_survives_replay_under_another_reader`: it is an input, so a fold with a reader that reads nothing still has it.
- [ ] **Step 2: Run, expect FAIL. Step 3: Implement** `log.py` then `state.py`. The fold applies events in `seq` order; an `asked` event sets what the next `said` is read against. **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit.** `feat(interview): input log and state fold`

### Task 3: The reader

**Files:**
- Create: `src/construction_games/interview/reader.py`
- Test: `tests/interview/test_reader.py`

**Interfaces:**
- Consumes: `Read`, `Effect`, `Receipt` (Task 2); `make_runtime`, `interview_engine` (K0).
- Produces: `Reader(runtime: Runtime, grammar: str)` with `read(text: str, asked: tuple[str, str] | None = None) -> list[Read]`; `split_sentences(text: str) -> list[tuple[str, tuple[int, int]]]` (a fixed rule: split on `.`, `!`, `?` followed by whitespace, and on newlines; spans index the turn).

- [ ] **Step 1: Tests** (`needs_fcg`, all inside `guards.no_chat_calls()`), on a runtime taught `{X} is too slow` → `hold(about={X}, text="too slow")` and `{X} is too slow because of {Y}` → `hold` then `ground(about={X}, text={Y})`:
  - `test_reads_a_position`: one `Effect("hold", "onboarding", "too slow", …)`; the receipt names the taught construction and the grammar hash.
  - `test_two_steps_give_two_effects` (the kernel plans one pending step at a time: read the effects from `plan.program`, not only `plan.tool_steps`).
  - `test_two_sentences_two_reads`.
  - `test_unread_turn`: "honestly the docs are a mess" → one `Read` with `unread=True`, no effects.
  - `test_replay_without_the_construction_is_unread`: a second runtime without the first form.
  - `test_same_turn_same_receipt`: reading twice gives equal `Read`s.
  - `test_yes_and_no_are_replies`: "yes" → `reply == "yes"`, no effects.
  - `test_empty_whitespace_and_oversize_turns` (Review Focus 1): `""`, `"   "`, and a 5,000-character run each return without raising; the last is `unread`.
  - `test_refused_characters_do_not_raise` (Review Focus 1): `'it is (very) slow + "bad" \\ ^'` and a turn containing `⟦`.
- [ ] **Step 2: Run, expect FAIL. Step 3: Implement.** One `runtime.plan` per sentence; map each tool op in the program to an `Effect`, the slot text coming from the plan's bound spans; any exception from normalising or planning a sentence becomes an unread `Read` and is logged at WARNING without the text. **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit.** `feat(interview): reader with receipts`

### Task 4: Short answers, grading and standing

**Files:**
- Create: `src/construction_games/interview/grade.py`
- Modify: `src/construction_games/interview/reader.py`
- Test: `tests/interview/test_grade.py`, `tests/interview/test_reader.py`

**Interfaces:**
- Produces:
  - Answer forms: a form registered with `answers: <state>` is read only when `asked[0] == <state>`, and its `about` is `asked[1]`. `Receipt.asked` carries the state.
  - `Grade = Literal["elaborated_yes", "bare_yes", "correction", "rejection"]`
  - `grade(reads: list[Read]) -> Grade | None`: yes + any effect → elaborated_yes; yes alone → bare_yes; no + an effect for the asked state → correction; no alone → rejection; otherwise `None`.
  - `Standing(path: Path)` with `record(constructions: Iterable[str], grade: Grade, person: str) -> None`, `tally(cxn: str) -> dict[Grade, int]`, `people(cxn: str) -> set[str]`, `ready(cxn: str) -> bool` (≥2 people confirmed, ≥1 elaborated, 0 corrections and 0 rejections), `failing(cxn: str) -> bool` (failures > successes).

- [ ] **Step 1: Tests.** `test_because_reads_only_when_reason_was_asked` (`needs_fcg`): "because of the handoffs" is unread with `asked=None` and a `ground` on the asked target with `asked=("reason", "onboarding")`. The four `grade` cases. `test_ready_needs_two_people_one_elaborated`; `test_one_rejection_blocks_ready`; `test_standing_survives_reload`.
- [ ] **Step 2–4: FAIL, implement, PASS.** The answer forms are a second small runtime store loaded only for a read that has `asked`; say so in the module docstring.
- [ ] **Step 5: Commit.** `feat(interview): short answers, reply grades and standing`

### Task 5: The harness, the agent and a terminal chat

**Files:**
- Create: `src/construction_games/interview/policy.py`, `harness.py`, `agent.py`, `chat.py`
- Test: `tests/interview/test_policy.py`, `tests/interview/test_harness.py`, `tests/interview/test_agent.py`

**Interfaces:**
- Produces:
  - `next_probe(state: SessionState, asked_counts: Mapping[tuple[str, str], int], budget: int = 4) -> tuple[str, str] | None`: among `state.open()`, the one whose parent is `state.focus`, else the shallowest; never one already asked twice; `None` once `budget` probes were asked on the topic.
  - `reflection(span: str) -> str` returning exactly `You said “{span}”. Is that right?`
  - `TurnContext(fills: list[Fill], cited: list[Category], open: list[tuple[str, str]], ask: tuple[str, str] | None, reflect: str | None, unread: list[str], done: bool)`. `cited` is empty until Task 7 supplies categories.
  - `Harness(person: str, topic: str, reader: Reader, log: InputLog, standing: Standing)` with:
    - `start() -> TurnContext`
    - `turn(text: str) -> TurnContext`: logs the turn, then reads it; grades a reply to a reflection and records standing.
    - `propose_fill(state: str, about: str, quote: str, model: str) -> Fill | Refused`: finds `quote` verbatim in the last turn, applies `admit_agent_fill`, logs an `agent_fill` event.
    - `asked(state: str, about: str) -> None`: logs what the agent asked; refuses (raises `HarnessError`) a state not in `open`.
    - `state() -> SessionState`
  - `class Agent(Protocol): def reply(self, context: TurnContext, person_text: str | None, harness: Harness) -> str`
  - `TemplateAgent` (no model: says `context.reflect` if set, else a fixed question for `context.ask`, else a closing line; never proposes fills).
  - `ModelAgent(model: str, client: httpx.Client)`: a tool-calling loop over OpenRouter (`OPENROUTER_API_KEY`, `INTERVIEW_MODEL`) with two tools, `propose_fill(state, about, quote)` and `ask(state, about)`, and a system block rendered from `TurnContext`. If `context.reflect` is set, the reply must contain it exactly; otherwise the agent's own wording is replaced by it. On any API failure it behaves as `TemplateAgent`.
  - `python -m construction_games.interview.chat --topic decentralization [--model …]`

- [ ] **Step 1: Tests.**
  - `test_probe_prefers_child_of_focus`, `test_budget_ends_topic`, `test_never_asks_a_closed_state`.
  - `test_context_reflects_own_words`: after a turn that fills a position, `context.reflect == reflection(<the bound span>)`.
  - `test_turn_is_logged_before_it_is_read`: a reader that raises still leaves the `said` event in the log, and `turn` returns a context whose only content is the fixed line `Something went wrong on our side. Please send that again.` (Review Focus 4).
  - `test_replay_after_failure_fills_the_state`.
  - `test_repeated_bare_no_does_not_loop` (Review Focus 3): three "no" replies never produce the same reflection twice and `done` becomes true within budget.
  - `test_propose_fill_accepts_a_verbatim_quote_on_an_open_state`: returns a `Fill` with `source == "agent"`, and the next context reflects it.
  - `test_propose_fill_refuses_a_paraphrase`, `test_propose_fill_refuses_a_quote_from_an_earlier_turn`, `test_propose_fill_refuses_a_closed_state` (Review Focus 2): each returns `Refused` with its reason and `harness.state()` is unchanged.
  - `test_asking_a_closed_state_raises`.
  - `test_agent_fill_counts_only_after_yes`: `proposed` until the person's "yes", then `confirmed`.
  - `test_model_agent_must_say_the_reflection`: a scripted client whose model omits it; the returned text is the reflection.
  - `test_model_agent_falls_back_when_the_api_fails`.
- [ ] **Step 2: Run, expect FAIL. Step 3: Implement. Step 4: Run, expect PASS.**
- [ ] **Step 5: Try it.** Run the chat twice on the two taught forms, once with `TemplateAgent` and once with `ModelAgent`, ten turns each. In `docs/findings/08-interview-demo.md` (create it) note what felt wrong, how many fills were construction-read and how many agent-read, and any fill the agent proposed that the harness refused.
- [ ] **Step 6: Commit.** `feat(interview): harness, interviewing agent and terminal chat`

---

## Unit 2: the seed from the bibliography

### Task 6: Texts and quotation checks

**Files:**
- Create: `src/construction_games/seed/texts.py`, `src/construction_games/seed/bibliography.toml`
- Test: `tests/seed/test_texts.py`

**Interfaces:**
- Produces: `Work(id: str, title: str, path: Path, sha256: str, licence: str)`; `load_bibliography() -> list[Work]`; `load_text(work: Work) -> str` (`pdftotext` for PDF, `zipfile` + `html.parser` for EPUB, plain read for TXT; raises `SeedError` if the file's sha256 differs); `squash(s: str) -> str` (collapse whitespace, straighten quotes, drop soft hyphens); `verify_quote(text: str, quote: str) -> bool` (`squash(quote) in squash(text)`, quote ≤ 300 characters).
- `bibliography.toml` lists the five works with ids `ethereum-localism`, `binding-chaos-2013`, `creation-of-me-them-us`, `buterin-blog`, `proof-of-stake`, their paths under `/mnt/ssd/at0x_relocated/Downloads`, sha256, and licence as read from each work's own colophon.

- [ ] **Step 1: Tests** on tiny fixture files written by the test (not the works): `test_quote_across_a_line_break_matches`, `test_curly_and_straight_quotes_match`, `test_altered_quote_fails`, `test_quote_over_300_chars_is_refused`, `test_changed_file_is_refused`. One test marked `needs_works` (skipped when the files are absent): `verify_quote(load_text(binding_chaos), "Peer to peer trade relationships are simply decentralized capitalism")` is `True`.
- [ ] **Step 2–4: FAIL, implement, PASS.** Register the `needs_works` marker in `pyproject.toml`.
- [ ] **Step 5: Commit.** `feat(seed): bibliography manifest and quotation check`

### Task 7: Seed format and grammar build

**Files:**
- Create: `src/construction_games/seed/model.py`, `src/construction_games/seed/build.py`
- Test: `tests/seed/test_build.py`

**Interfaces:**
- Produces:
  - `Category(id: str, topic: str, state: str, label: str, claim: str, work: str, passage: str, quote: str, quote_sha256: str, opposes: tuple[str, ...], opposition: Literal["cited", "inferred"] | None)`
  - `Form(text: str, tool: str, args: dict[str, str], category: str | None, answers: str | None)`
  - `Term(text: str, topic: str, categories: tuple[str, ...])`
  - `Seed(categories, forms, terms)`; `load_seed(path) -> Seed`; `Seed.problems(texts: Mapping[str, str]) -> list[str]`
  - `Grammar(hash: str, runtime: Runtime, store: ConstructionStore, cited: dict[str, Category])`
  - `build_grammar(seed: Seed, engine: RuntimeEngine, trial: Iterable[Form] = ()) -> Grammar`; `grammar_hash(seed, trial) -> str` (sha256 of the canonical JSON of forms, terms and category ids, sorted)

- [ ] **Step 1: Tests.** `test_category_without_matching_quote_is_a_problem`; `test_unknown_work_or_state_is_a_problem`; `test_opposes_must_name_categories`; `test_hash_ignores_order_and_changes_with_a_form`; and `needs_fcg`: `test_built_grammar_reads_a_seed_form`, `test_receipt_leads_to_the_cited_category` (the effect's construction id is a key of `Grammar.cited`), `test_term_filler_fires_through_the_shim` ("stigmergy is too slow" names `concept.stigmergy`), `test_refused_form_is_reported_not_raised`.
- [ ] **Step 2–4: FAIL, implement, PASS.** Each form goes through kernel `teach` then `confirm`; a category's citation is written to the spec's `provenance`; terms are filler rows passed through `kernel_shims.unmark_term_filler` and added after `load_store`.
- [ ] **Step 5: Commit.** `feat(seed): seed format and grammar build`

### Task 8: Proposing the seed, and the first real seed

**Files:**
- Create: `src/construction_games/seed/propose.py`, `src/construction_games/seed/seed.json`
- Test: `tests/seed/test_propose.py`

**Interfaces:**
- Produces: `class Proposer(Protocol): def propose(self, work: Work, chunk: str, topics: Sequence[str]) -> dict`; `propose_seed(works, proposer, engine) -> tuple[Seed, list[str]]` (kept entries, dropped-with-reason); `python -m construction_games.seed.propose --out src/construction_games/seed/seed.json`.

- [ ] **Step 1: Tests with a fake proposer.** `test_entry_with_unverifiable_quote_is_dropped`; `test_form_the_kernel_refuses_is_dropped_with_its_reason`; `test_duplicate_categories_are_merged_by_id`; `test_two_definitions_of_one_term_are_two_categories`.
- [ ] **Step 2–4: FAIL, implement, PASS.** Chunk a work at about 6,000 characters on paragraph breaks.
- [ ] **Step 5: Produce the seed.** Run the proposer over the five works. Read the dropped list. Check by hand that "cosmo-local" has two meaning categories and that at least one opposition pair exists per topic, marked `inferred` unless a text states it. Record counts per work, state and topic in `docs/findings/08-interview-demo.md`.
- [ ] **Step 6: Run** `python -m construction_games.interview.chat --topic decentralization` on the built seed. Add what you learn to the findings note.
- [ ] **Step 7: Commit** the code and `seed.json`. `feat(seed): proposer and the first seed from the bibliography`

---

## Unit 3: growth in batches

### Task 9: Grammar versions and trial forms

**Files:**
- Create: `src/construction_games/growth/versions.py`
- Modify: `src/construction_games/interview/state.py` (a fill from a trial construction is `provisional`)
- Test: `tests/growth/test_versions.py`

**Interfaces:**
- Produces: `GrammarVersion(hash: str, parent: str | None, seed_hash: str, trial: tuple[Form, ...], live: tuple[Form, ...], withdrawn: tuple[Form, ...])`; `Versions(dir: Path)` with `save(v)`, `load(hash)`, `head()`; `promote(v: GrammarVersion, standing: Standing) -> GrammarVersion` (trial → live when `standing.ready`, trial → withdrawn when `standing.failing`; live and seed forms untouched); `Fill.provisional: bool`.

- [ ] **Step 1: Tests.** `test_old_version_loads_after_a_new_one_is_saved`; `test_promote_moves_only_trial_forms`; `test_child_is_a_superset_of_parent_live_forms`; `test_trial_fill_is_provisional`.
- [ ] **Step 2–4: FAIL, implement, PASS.** A trial form is taught and confirmed like any other so it reads for everyone; "trial" is this module's record, not a kernel status.
- [ ] **Step 5: Commit.** `feat(growth): grammar versions and trial forms`

### Task 10: The batch

**Files:**
- Create: `src/construction_games/growth/batch.py`
- Test: `tests/growth/test_batch.py`

**Interfaces:**
- Produces: `class GapProposer(Protocol): def propose(self, text: str, asked: str | None, states: Sequence[str], example: tuple[str, str, str] | None = None) -> Form | None` (`example` is state, target, span of a confirmed agent fill); `BatchReport(version: str, construction_read_share: float, turns_read: float, sentences_read: float, new_forms: int, new_categories: int, rereads: list[tuple[str, str, str]], flagged: list[str])`; `run_batch(log: InputLog, head: GrammarVersion, proposer: GapProposer, engine: RuntimeEngine) -> tuple[GrammarVersion, BatchReport]`; `should_stop(reports: Sequence[BatchReport]) -> bool` (the last 2 have `new_categories == 0`); `due(log: InputLog, last_batch_seq: int) -> bool` (3 finished sessions since).

- [ ] **Step 1: Tests with a fake proposer.**
  - `test_confirmed_agent_fill_becomes_a_trial_form`: the proposer is given the span, the state change and the turn; an unconfirmed agent fill is not used.
  - `test_replay_turns_an_agent_fill_into_a_construction_fill`: after the form exists, replay gives a construction-read fill for the same state and span, the agent fill is kept as history, and `construction_read_share` rises.
  - `test_gap_becomes_a_trial_form_for_the_asked_state`.
  - `test_refused_proposal_changes_nothing`.
  - `test_batch_is_additive`: every live form of the parent is live in the child.
  - `test_replay_fills_an_earlier_session` and the fill is unconfirmed.
  - `test_confirmed_fill_survives_a_different_reading` (Review Focus 5): a confirmed v1 stays current; the new reading is listed in `BatchReport.rereads` and shown as a proposed sibling.
  - `test_stop_after_two_batches_without_a_new_category`.
- [ ] **Step 2–4: FAIL, implement, PASS.**
- [ ] **Step 5: Commit.** `feat(growth): batch growth with replay`

---

## Unit 4: categories, table, findings

### Task 11: Categories over fills

**Files:**
- Create: `src/construction_games/analysis/categories.py`
- Test: `tests/analysis/test_categories.py`

**Interfaces:**
- Produces: `categorise(fill: Fill, grammar: Grammar) -> str | None`. Order: the category of the construction in the fill's receipt when it has one; else a category construction that reads the fill's text; else `None`. `class CategoryProposer(Protocol): def propose(self, texts: Sequence[str], state: str, topic: str) -> list[tuple[str, list[str]]]` (label, forms); `add_categories(...)` used by `run_batch`, new categories marked `source="batch"`.

- [ ] **Step 1: Probe first** (`needs_fcg`): can a root form over a fill's text ("takes forever" → `categorise("slow")`) be taught and read in a second runtime with a one-tool catalogue? If not, add a ledger row and fall back to exact match on the squashed fill text; write which path was taken in the module docstring.
- [ ] **Step 2: Tests.** `test_seed_form_fill_gets_its_category`; `test_two_phrasings_one_category`; `test_uncategorised_fill_is_none`; `test_batch_category_is_marked`.
- [ ] **Step 3–5: FAIL, implement, PASS.**
- [ ] **Step 6: Commit.** `feat(analysis): categories over fills`

### Task 12: The table and the findings

**Files:**
- Create: `src/construction_games/analysis/table.py`, `src/construction_games/analysis/findings.py`
- Test: `tests/analysis/test_table.py`, `tests/analysis/test_findings.py`

**Interfaces:**
- Produces:
  - `Cell = Literal["holds", "confirmed", "objects", "asked_empty", "not_asked"]`
  - `Table(rows: list[str], columns: list[tuple[str, str, str]], cells: dict[...], kind: dict[str, Literal["person", "work"]])`; `build_table(states: Mapping[str, SessionState], grammar: Grammar) -> Table` (provisional fills excluded).
  - `Finding(id: str, kind: str, topic: str, text_slots: dict[str, str | int], constructions: tuple[str, ...], contributions: int)`
  - One function per kind, each `(table, grammar) -> list[Finding]`: `consensus`, `divides`, `viewpoints`, `same_position_different_meaning`, `grounded_or_bare`, `conditions`, `links`, `silences`, `unanticipated`, `lone_dissent`, `uptake_per_work`, `outside_literature`. `all_findings(table, grammar) -> list[Finding]`.
  - Viewpoints, this plan's rule: similarity of two people = (agreements − disagreements) / shared, over columns both filled; average-linkage clustering cut below 0.34; if more than half the pairs share fewer than 5 columns, return one `Finding(kind="viewpoints_not_separable")`.

- [ ] **Step 1: Tests on a hand-built table of six people and one work.** One test per finding kind with its expected ids and counts; `test_counts_are_of_people_who_filled_the_state`; `test_no_edge_is_dropped_in_the_group_graph`; `test_work_rows_are_not_counted_as_people`; `test_sparse_table_reports_not_separable`; `test_findings_are_deterministic` (two runs, equal lists).
- [ ] **Step 2–4: FAIL, implement, PASS.**
- [ ] **Step 5: Commit.** `feat(analysis): table and findings`

---

## Unit 5: the agent and its harness

### Task 13: Answers assembled from findings

**Files:**
- Create: `src/construction_games/agent/answer.py`, `src/construction_games/agent/harness.py`
- Test: `tests/agent/test_harness.py`, `tests/agent/test_answer.py`

**Interfaces:**
- Produces:
  - `triggered(question: str, findings: Sequence[Finding], grammar: Grammar) -> list[Finding]`: findings whose topic or category terms the question's reading names; question forms are finding constructions built from `findings.py`'s kinds ("where does the group split on {topic}").
  - `class Answerer(Protocol): def word(self, question: str, records: Sequence[Finding]) -> list[tuple[str, str]]` (sentence, finding id)
  - `check(sentences: Sequence[tuple[str, str]], records: Sequence[Finding]) -> tuple[list[str], list[tuple[str, str]]]` (kept, dropped-with-reason). A sentence is dropped when its id is not a triggered record, or when any number, quoted span or category label in it is absent from that record.
  - `answer(question, findings, grammar, answerer) -> Answer(sentences: list[str], dropped: int, activation: dict)`; `activation` holds constructions fired, contributions, grammar hash, and no text.

- [ ] **Step 1: Tests.** `test_sentence_with_a_wrong_count_is_dropped`; `test_sentence_with_no_record_is_dropped`; `test_quote_must_be_in_the_record`; `test_contributor_text_never_appears` (no fill text of any person is a substring of any kept sentence); `test_work_quote_is_allowed`; `test_unmatched_question_says_what_can_be_asked`; `test_activation_has_no_text_fields`.
- [ ] **Step 2–4: FAIL, implement, PASS.**
- [ ] **Step 5: Commit.** `feat(agent): answers assembled from findings and checked`

---

## Unit 6: Hermes, the page and the run

### Task H1: The interview on Hermes

The target runtime is Hermes v0.23.0 with the kernel plugin in `/home/at0x/Vaults/Bonfires/hermes-kernel`. This task starts with reading, has a stop rule, and changes nothing in that repo without Carlos's word.

**Files:**
- Create: `docs/findings/09-hermes-fit.md`; then, if the fit holds, `src/construction_games/hermes/` (a Hermes plugin exposing the harness)
- Test: `tests/hermes/`

- [ ] **Step 1: Read and write down the fit** in `09-hermes-fit.md`, answering from the plugin's code (`plugin/tools.py`, `turns.py`, `ledger.py`, `provider.py`, `service/src`) and its README:
  - How a message reaches the kernel's plan, and what Hermes does with an `unread`.
  - How Hermes's tools become the kernel's catalogue, and whether a plugin of ours can add the seven state tools plus `propose_fill` and `ask`.
  - What the ledger records per step, and whether it can serve as the receipt.
  - How to put `TurnContext` into each prompt (the plugin already adds a block per prompt).
  - Whether memory capture and recall can be off for interview chats. The README says one memory serves the whole install and anyone who can talk to that Hermes can get anything it remembers; interview talk must not enter it.
  - Whether separate people get separate state (the plugin does not split by person).
- [ ] **Step 2: Stop rule.** If interview talk cannot be kept out of the shared memory, or people cannot be kept apart, stop and bring the note to Carlos with the options (a separate install per run with memory off; the turn service only, without the memory stack; the `ModelAgent` of Task 5 behind the page of Task 14).
- [ ] **Step 3: If the fit holds, write the tests first**: a Hermes tool call to `propose_fill` reaches `Harness.propose_fill` and its refusal comes back as the tool result; the prompt block equals the rendered `TurnContext`; two people in two chats have separate states; nothing from an interview chat is written to the memory spool.
- [ ] **Step 4: Implement the plugin, run the tests, hold one real conversation through Hermes**, and record it in `09-hermes-fit.md` without the conversation's text.
- [ ] **Step 5: Commit.** `feat(hermes): the interview harness as a Hermes plugin`

### Task 14: The web page (only if people will not talk to Hermes directly)

**Files:**
- Create: `src/construction_games/web/app.py`, `src/construction_games/web/pages/{interview,ask,me}.html`
- Modify: `pyproject.toml` (extra `web = ["fastapi", "uvicorn"]`)
- Test: `tests/web/test_app.py`

**Interfaces:**
- Produces: `create_app(data_dir: Path, grammar: Grammar, agent: Agent, answerer: Answerer) -> FastAPI`. Routes: `POST /api/s/{token}/say`, `GET /api/s/{token}`, `POST /api/ask`, `GET /api/me/{token}`, `POST /api/me/{token}/check` (body `right | partly | wrong`), and the three pages. A token is 32 hex characters mapped to a person id in `data/interview/tokens.json`; `python -m construction_games.web.app --new-token` prints one link per topic for a new person.

- [ ] **Step 1: Tests with `TestClient` and fakes.** `test_unknown_token_is_404`; `test_say_returns_the_interviewer_line`; `test_me_shows_only_that_person`; `test_ask_has_no_person_ids_or_spans`; `test_concurrent_says_are_serialised` (two threads, one engine lock, both logged in order); `test_check_is_recorded`.
- [ ] **Step 2–4: FAIL, implement, PASS.** One process, one engine, one lock around every read.
- [ ] **Step 5: Look at it.** Start the app locally and open the three pages at phone and desktop width.
- [ ] **Step 6: Commit.** `feat(web): interview, ask and own-view pages`

### Task 15: Evaluation tools

**Files:**
- Create: `src/construction_games/analysis/evaluate.py`
- Test: `tests/analysis/test_evaluate.py`

**Interfaces:**
- Produces: `contributor_checks(data_dir) -> dict` (right / partly / wrong / no response, by count); `leave_out(log, people: Sequence[str], …) -> list[Finding]` (findings rebuilt without those people); `blind_pairs(questions, with_grammar: Answerer, without: Answerer, seed: int) -> list[dict]` (each pair in random order with a hidden key file); `batch_curve(reports) -> list[dict]`; `harness_drop_rate(answers) -> float`.

- [ ] **Step 1: Tests.** `test_non_responders_are_counted`; `test_leave_out_changes_counts`; `test_blind_pairs_hide_which_is_which_and_key_recovers_it`; `test_drop_rate`.
- [ ] **Step 2–4: FAIL, implement, PASS.**
- [ ] **Step 5: Commit.** `feat(analysis): evaluation tools`

### Task 16: The live local run and its record

- [ ] **Step 1:** Full suite: `pytest -q`, then `pytest -m needs_fcg tests/interview tests/seed tests/growth tests/analysis -q`. Expected: all PASS.
- [ ] **Step 2:** With Carlos: issue links, run the sessions, let batches run every 3 sessions.
- [ ] **Step 3:** Run the evaluation tools. Write `docs/findings/08-interview-demo.md`: sessions and people (counts only), the construction-read share and the share of turns and sentences read per batch, agent fills proposed, refused and confirmed, forms that went live, categories added, findings by kind, the contributor checks, the leave-out result, the blind comparison, the harness drop rate, every ledger row and its status, and what did not work.
- [ ] **Step 4: Commit** the note. No interview data is committed.

---

## Self-review notes

- Spec coverage: the seed and bibliography (Tasks 6–8), works as constructions with cited meaning (7), state model and logs (2), reader and receipts (3), short answers, grading, standing (4), the agent inside the harness, agent-read fills, loop, focus, budget, own-words reflection (5), Hermes (H1), growth, trial, additive, replay, stop rule (9–10), categories and table (11–12), findings including uptake per work and outside the literature (12), agent and harness, no names (13–14), evaluation including the blind baseline (15–16), kernel defects (K0–K3).
- Not in this plan, as the spec marks them optional or later: the grown grammar reading the works directly; the end-of-interview step that puts untouched literature positions to the person; the supplement works.
- This plan's own calls, to check: probe budget 4; viewpoint rule (0.34 cut, 5 shared columns); a quotation limit of 300 characters; trial forms as live kernel rows tracked in `versions.py`; answer forms held in a second store; chunk size 6,000 characters.
