# Memory Kernel arXiv Paper: Master Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Post an arXiv paper that argues a construction is a functional unit of knowledge, backed by four pieces of evidence: the LoCoMo memory result, a measured control cost comparison, the office world experiment, and the grammar maturation A/B.

**Architecture:** This is a programme, not one program. It has five workstreams (gates, memory, control, experiment, paper) that meet in one place: every number in the paper is generated from a results file committed to this repo. The three software sub-projects in the experiment workstream each get their own implementation plan, written after Task 5 reports what the FCG engine will load, because that answer fixes their interfaces.

**Tech Stack:** Python 3.12, `memory-kernel` 2.0.1 (from its git tag; it is not on PyPI), `pyfcg` 3.3, pytest, LaTeX with latexmk.

**Spec:** `docs/superpowers/specs/2026-11-10-memory-kernel-arxiv-paper-design.md`. Read it first. Section numbers below (for example "spec 5.7") refer to it.

## Global Constraints

- LoCoMo is CC BY-NC 4.0. No benchmark conversation, question, answer, or anything derived from them is committed to this repo or any public tree.
- Every result names the Jev version. New runs use `typesafe/jev-1.13`. If 1.13 is withdrawn, re-measure the headline on its replacement before anything else.
- No generative model in any write path, including entity standing (spec 2.3). The LLM's only write-side job is making constructions.
- The 86% is stated as "measured on 1.8; the same build and retrieval path ships in 2.0.1", unless Task 3 re-runs it on 2.0.1.
- The paper names a released version of everything it ran.
- No comparison against another system on an unmatched answer model or judge is presented as like for like.
- Third-party terms are documented and permission asked where needed; components are not swapped to get around them.
- Anything outward-facing (email to a third party, a GitHub repo, a pull request to a public repo, the arXiv submission) is drafted here and sent by Carlos.
- Any run that spends money has a spend cap agreed with Carlos before it starts.
- **Green light.** Until Carlos gives it, nothing in this plan calls a paid API (OpenRouter, Jev, Voyage, any chat model). Work before the green light is preparation only: reading, writing, scaffolding, tests that run offline, and the local FCG engine. Each task below is marked **[prep]**, **[run]**, or split by step.

## Prep phase (before the green light)

Decided by Carlos on 2026-11-10: subagents do the preparation, and experiments run only after he gives a green light, to avoid overspending credits. The prep phase also produces an internal preprint that describes the kernel and the experiments, to share inside the team.

| Task | Before the green light | Waits for the green light |
|---|---|---|
| 1 Third-party terms | All of it | |
| 2 Record of the 86% run | All of it (local search and recomputation) | |
| 3 LoCoMo additions | Step 1 (agree the list and cap), step 2 (version assertion, dry run only) | Steps 3–5 |
| 4 Public reproduction script | Steps 1–5 with `--plan` and offline tests | A real run |
| 5 Scaffold, guards, probes | All of it, if the probes need only the local engine; a probe that needs a paid key is written and skipped | Any skipped probe |
| 6 Control cost | Read both paths and write the measurement script | Sending actions through the old pipeline |
| 7, 8, 9 Experiment sub-plans | Writing the plans | Executing them |
| 10 Internal preprint | All of it | |
| 11 Numbers from results | All of it | |

The green light is asked for once, with: the preprint, the terms table, the run record, the probe findings, and a costed list of the runs that are waiting.

## Review Focus

Failure modes the spec implies that no single task would otherwise catch. Each is pinned by a test or check in the task named.

1. **Benchmark data lands in the repo.** Someone copies a run report that quotes LoCoMo text. Expected: the commit is blocked. Pinned in Task 5 (`test_no_benchmark_data`).
2. **A number in the paper has no source.** A figure is typed by hand and drifts from the results. Expected: the paper does not build. Pinned in Task 11 (`numbers.tex` is generated; hand-typed results fail a check).
3. **The Jev alias moves.** A run asks for 1.13 and the provider answers with another version. Expected: the run stops. Pinned in Task 3 (run record asserts the response's `model` field).
4. **A generative call slips into a write path.** An experiment build calls a chat endpoint. Expected: the build fails. Pinned in Task 5 (`test_write_path_makes_no_chat_call` guard, reused by every sub-plan).
5. **Learning and testing overlap in the A/B.** The learned grammar is tested on conversations it learned from. Expected: the run refuses to start. Pinned in Task 9 (split manifest check).

---

## Repo layout

```
construction-games/
  pyproject.toml
  README.md
  src/construction_games/
    guards.py            data and network guards shared by every experiment
    probe/               what loads into the engine (Task 5)
    office/              small public office (sub-plan A)
    teaching/            public teaching layer (sub-plan A)
    games/               naming game, open world (sub-plans A, B)
    maturation/          grammar maturation A/B (sub-plan C)
  tests/
  results/               committed result summaries; never benchmark text
  docs/findings/         one written report per research task
  docs/superpowers/      spec and plans
  paper/                 LaTeX source; numbers.tex is generated from results/
  scripts/
```

---

## Workstream 0: Gates

### Task 1: Third-party terms

Nothing is re-measured until this task says no component has to change (spec 6, spec 9 step 1).

**Files:**
- Create: `docs/findings/01-third-party-terms.md`
- Create: `docs/findings/01-permission-requests.md` (drafts only)

- [ ] **Step 1: Build the table.** One row per component: FCG Go binary; PropBank grammar image `pb-en-no-single-role-frames.fci`; PropBank frames (commit c66e0ccf28b5) and the 24-roleset annex; `benepar_en3`; `en_core_web_trf` and spacy-curated-transformers; WordNet; NLTK stopwords; Jev 1.13; Voyage `voyage-3`; LoCoMo. Columns: where it is fetched from, stated terms with a link, what a paper and a public repo may do with it, action needed.
- [ ] **Step 2: Sort each row** into "clear", "document only", "ask permission", or "cannot be used as is".
- [ ] **Step 3: Draft a permission request** for each "ask permission" row in `01-permission-requests.md`, addressed to the distributor, saying what the paper will do. Do not send.
- [ ] **Step 4: Gate.** If any row is "cannot be used as is", stop the programme and report to Carlos: replacing a write-path component invalidates the 86% and every measurement built on it.
- [ ] **Step 5: Commit.** `git commit -m "docs: third-party terms for the paper"`

### Task 2: The record of the 86% run

**Files:**
- Create: `docs/findings/02-locomo-run-record.md`
- Create: `results/locomo/headline.json`

Where to look: `~/Vaults/Bonfires/memorybench/data/runs/` (run reports), `~/Vaults/Bonfires/mk-bench/` (harness; `scripts/proofs/locomo_eval.py` names gpt-4.1-mini as answerer and judge), `~/Vaults/Bonfires/mk-oss-1-8-ref/` (the 1.8 tree). Ask Carlos for the run id if the search does not settle it.

- [ ] **Step 1: Find the run** whose report gives 86%. Record its run id and path.
- [ ] **Step 2: Recompute the number** from the report's per-question rows. Expected: it matches to the reported precision. If it does not, stop and report.
- [ ] **Step 3: Write the record:** kernel commit, Jev version (from the response `model` field in the ledger), answer model, judge model, the prompts and whether they are Zep's, which categories are included, question count per category, accuracy per category, number of runs, build cost.
- [ ] **Step 4: Write `results/locomo/headline.json`** with keys `run_id`, `kernel_version`, `jev_model`, `answer_model`, `judge_model`, `categories`, `n`, `correct`, `accuracy`, `per_category`. Numbers only; no question or answer text.
- [ ] **Step 5: Commit.** `git commit -m "docs: record of the LoCoMo headline run"`

---

## Workstream 1: Memory

### Task 3: The additions a reviewer will ask for

Runs happen in the private harness (`mk-bench`); only numeric summaries come here. Each addition in spec 3.3 is one run configuration and can be cut by Carlos before it is run.

**Files:**
- Create: `results/locomo/<addition>.json`, one per addition, same keys as `headline.json` plus `seed` and `cost_usd`
- Create: `docs/findings/03-locomo-additions.md`

**Interfaces:**
- Consumes: `results/locomo/headline.json` (Task 2).
- Produces: `results/locomo/*.json`, read by Task 11's number generator.

- [ ] **Step 1: Agree the list and the spend cap** with Carlos: second judge; three runs with variance; shuffled Jev option order; open model in Jev's place; baselines (Mem0, Graphiti) on the kernel's answer model; per-category with category 5 separate; cost and latency per message measured in one run.
- [ ] **Step 2: Add the version assertion** to the harness run record: a run stops if any Jev response's `model` field is not the pinned model. Verify by pointing a dry run at a different model id. Expected: the run stops with the two ids in the message.
- [ ] **Step 3: Run each agreed configuration** and write its summary file.
- [ ] **Step 4: Write the findings note:** one table across all runs, and one paragraph per addition saying what it shows. State category 5's empty-gold problem (444 of 446) and how it is handled.
- [ ] **Step 5: Commit.** `git commit -m "results: LoCoMo additions"`

### Task 4: A public way to rerun the LoCoMo number

**Files:**
- Create: `scripts/reproduce_locomo.py`
- Create: `docs/reproduce-locomo.md`
- Test: `tests/test_reproduce_locomo.py`

**Interfaces:**
- Produces: `python scripts/reproduce_locomo.py --locomo PATH --out DIR [--plan]`. The reader supplies their own `locomo10.json`; the script checks its sha256 against the pin the harness uses (`u4_conv.LOCOMO_SHA` in `mk-bench`), builds with `memory-kernel` 2.0.1, answers, judges, and writes a summary with the `headline.json` keys.

- [ ] **Step 1: Write failing tests:** `test_refuses_wrong_sha` (a file with other content exits non-zero and names both hashes); `test_plan_mode_spends_nothing` (`--plan` prints the stage list and estimated cost and makes no network call); `test_summary_has_headline_keys`.
- [ ] **Step 2: Run them.** `pytest tests/test_reproduce_locomo.py -v`. Expected: FAIL, script missing.
- [ ] **Step 3: Implement** the script as a thin driver over the public `mk` build and ask commands plus a judge call. No harness code is copied from the private repo without Carlos's say.
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit.** `git commit -m "feat: public LoCoMo reproduction script"`

---

## Workstream 2: Control

Task 5 is in the experiment workstream below. Task 6 does not depend on it.

### Task 6: The control cost comparison

**Files:**
- Create: `docs/findings/06-control-cost.md`
- Create: `results/control/cost.json`

Source: `~/Vaults/Bonfires/memento-mori` at 359655c. The old pipeline is in `engine/src/memento/round_controller.py` and `engine/src/memento/flows/event_detection.py`; the construction path is in `engine/src/memento/cxn/`.

- [ ] **Step 1: Check the old pipeline runs.** Start the engine per the repo's `local-dev` instructions and send one MOVE through the old path. Record whether it completes.
- [ ] **Step 2: If it runs,** send the same 30 actions (10 each of MOVE, ATTACK, TAKE, fixed seed and world) through both paths. Count LLM calls, input and output tokens, and wall time per action.
- [ ] **Step 3: If it does not run,** record why, and move this measurement into sub-plan A as "office verbs through plain tool calling against the construction path" (spec 4.2 fallback).
- [ ] **Step 4: Write `results/control/cost.json`** with per-action-type means and ranges for both paths, and the findings note.
- [ ] **Step 5: Commit.** `git commit -m "results: control cost comparison"`

---

## Workstream 3: Experiment

### Task 5: Repo scaffold, guards, and what loads into the engine

Both the open world and the A/B depend on what "anything that loads into the engine" admits in practice (spec 5.1). This task answers that and builds the guards every later experiment uses.

**Files:**
- Create: `pyproject.toml`, `README.md`, `src/construction_games/__init__.py`
- Create: `src/construction_games/guards.py`
- Create: `src/construction_games/probe/report.py`
- Test: `tests/test_guards.py`, `tests/probe/test_what_loads.py`
- Create: `docs/findings/05-what-loads.md` (generated)

**Interfaces:**
- Consumes: `memory_kernel.runtime.teach.teach(store, engine, req, *, registry) -> Draft` and `confirm(store, engine, draft_id, by) -> list[CxnSpec]`; `memory_kernel.runtime.store.load_store(store, engine) -> int`; `pyfcg.Grammar`, `pyfcg.Construction`, `pyfcg.Agent`, `pyfcg.PropBankAgent`.
- Produces:
  - `guards.benchmark_data_in(root: Path) -> list[Path]`: files under `root` that look like benchmark data. A file matches if its name matches `locomo*.json` or its text contains any of `"dia_id"`, `"session_1_date_time"`, `"sample_id": "conv-`.
  - `guards.no_chat_calls() -> ContextManager[list[str]]`: inside it, any HTTP request to a URL ending `/chat/completions` raises `ChatCallInWritePath`; the yielded list records every URL requested.
  - `probe.report.ProbeResult(name: str, loads: bool, detail: str)` and `probe.report.write_report(results: list[ProbeResult], path: Path) -> None`.

- [ ] **Step 1: Scaffold.** `pyproject.toml` with `requires-python = ">=3.12"`, dependencies `memory-kernel @ git+https://github.com/Bonfires-ai/memory-kernel@v2.0.1` and `pyfcg==3.3`, dev dependency `pytest`, and a `needs_fcg` pytest marker. Confirm the `v2.0.1` tag exists with `git ls-remote --tags`; if it does not, pin commit `f001500`.
- [ ] **Step 2: Write failing guard tests.**

```python
def test_no_benchmark_data():
    assert guards.benchmark_data_in(REPO_ROOT) == []

def test_benchmark_data_is_found(tmp_path):
    (tmp_path / "x.json").write_text('{"dia_id": "D1:3"}')
    assert guards.benchmark_data_in(tmp_path) == [tmp_path / "x.json"]

def test_write_path_makes_no_chat_call():
    with pytest.raises(guards.ChatCallInWritePath):
        with guards.no_chat_calls():
            httpx.post("https://openrouter.ai/api/v1/chat/completions", json={})
```

- [ ] **Step 3: Run them.** `pytest tests/test_guards.py -v`. Expected: FAIL, module missing.
- [ ] **Step 4: Implement `guards.py`.** Skip `.git` and anything git-ignored. Patch at the `httpx` transport level so the kernel's own client is covered.
- [ ] **Step 5: Run them.** Expected: PASS.
- [ ] **Step 6: Write the probes** in `tests/probe/test_what_loads.py`, each marked `needs_fcg`, each appending a `ProbeResult` and never failing the suite on "does not load" (the answer is the deliverable):

| Probe name | What is tried | "Loads" means |
|---|---|---|
| `taught_phrase_over_existing_verb` | A phrase over an office verb, through `teach` then `confirm` | `confirm` returns a live `CxnSpec` and a turn using the phrase plans to that verb |
| `new_slot_type` | A construction whose form uses a slot type outside np, name, clause, time, verb | It compiles and comprehends |
| `new_meaning_keyword` | A meaning that uses a keyword outside the closed set in the kernel's `docs/keywords.md` | It is accepted, or the refusal message is recorded |
| `raw_pyfcg_construction` | A `pyfcg.Construction` added straight to a runtime `Grammar`, bypassing `CxnSpec` | Comprehension of its form returns its meaning |
| `new_object_kind` | A construction that introduces an entity kind the office does not have | A turn that names it produces a plan that refers to it |
| `extraction_side_construction` | A construction added to a `PropBankAgent` grammar alongside the image | A sentence it covers yields its frame in `comprehend-and-extract-frames` output |
| `formulation` | Production from a meaning with a taught construction | A string is produced; recorded for the paper's limits section |

- [ ] **Step 7: Run the probes.** `pytest tests/probe -m needs_fcg -v`. Expected: all tests pass (they record, they do not judge) and `docs/findings/05-what-loads.md` is written with one row per probe.
- [ ] **Step 8: Add two paragraphs to the findings note by hand:** what this means for the open world (which of new verbs, new objects, new rules are reachable now), and what it means for the A/B (whether LLM-made extraction constructions can sit beside the PropBank image).
- [ ] **Step 9: Gate.** If `extraction_side_construction` does not load, the A/B in spec 5.7 has no engine to run on: stop and bring the options to Carlos before Task 9.
- [ ] **Step 10: Commit.** `git commit -m "feat: guards and engine load probes"`

### Task 7: Sub-plan A, the naming game

Covers spec 5.2, 5.3, 5.5 and the first three and last two items of 5.6: a small public office with the ten verbs, a public teaching layer over the kernel's `/teach` and `/plan` routes, adoption between agents as a fixed rule, competition by standing, a population harness that logs every round and replays at no cost, the PyFCG canonical replication, the plain tool-calling baseline, and the small person-confirmed run.

**Files:**
- Create: `docs/superpowers/plans/<date>-naming-game.md`
- Create: `results/naming-game/*.json`, `docs/findings/07-naming-game.md`

- [ ] **Step 1: Write the plan** with the writing-plans skill, using Task 5's findings for the interfaces. It must reuse `guards.no_chat_calls()` around every comprehension and adoption step, and report the drafting failure rate per chat model.
- [ ] **Step 2: Carlos reviews the plan.**
- [ ] **Step 3: Execute it.**
- [ ] **Step 4: Check the replication first.** The PyFCG canonical game must converge to one construction per object before any office result is trusted. Expected: communicative success reaches 1.0 and distinct names per object reaches 1.
- [ ] **Step 5: Write the findings note and commit the result summaries.**

### Task 8: Sub-plan B, entity standing and the open world

Covers spec 2.3, 5.4, 5.5 and the fourth item of 5.6. This is the riskiest item in the programme; Task 7's result stands on its own if this runs long.

**Files:**
- Create: `docs/superpowers/plans/<date>-open-world.md`
- Create: `results/open-world/*.json`, `docs/findings/08-open-world.md`

- [ ] **Step 1: Write a short design** for deciding standing (proposed, taken up, refused, contested) with constructions and Jev choices only: which presupposition triggers are covered, how uptake and denial are read across turns, and what is out of scope. Carlos reviews it before the plan is written.
- [ ] **Step 2: Write the plan,** including the seeded scenario set (false presuppositions and denials, with the box example as the first case) and the LLM-extraction memory it is compared against.
- [ ] **Step 3: Carlos reviews the plan.**
- [ ] **Step 4: Execute it.**
- [ ] **Step 5: Write the findings note and commit the result summaries.**

### Task 9: Sub-plan C, grammar maturation A/B

Covers spec 5.7. Needs Task 5's `extraction_side_construction` probe to have loaded.

**Files:**
- Create: `docs/superpowers/plans/<date>-grammar-maturation.md`
- Create: `results/maturation/*.json`, `docs/findings/09-maturation.md`

- [ ] **Step 1: Write the plan.** It must fix: the learning and test conversation sets and a split manifest; the check that refuses to start a run when the two sets share a conversation id; the exposure steps on the x-axis; the measures (retrieval and answer quality for B against A as a flat line, coverage, construction count, LLM spend on construction making).
- [ ] **Step 2: Carlos reviews the plan,** including the spend cap.
- [ ] **Step 3: Execute it.**
- [ ] **Step 4: Write the findings note and commit the result summaries.** A learned grammar that falls short of PropBank is reported as the finding it is.

---

## Workstream 4: Paper

### Task 10: Internal preprint [prep]

A preprint that describes the kernel and the experiments, to share inside the team before anything is run (decided by Carlos, 2026-11-10). It is the arXiv paper's first draft with the results sections written as designs: what will be run, what will be measured, and what would count as a result. It is the document the green light is given on.

**Files:**
- Create: `paper/main.tex`, `paper/refs.bib`, `paper/sections/{intro,background,construction,memory,control,experiment,maturation,limits,related,conclusion}.tex`
- Create: `paper/Makefile`

**Rules for this draft:**
- Every page carries "Internal draft, not for distribution" and the date.
- It states only what was measured. The 86% appears with the full record from Task 2; if Task 2 has not found the run, it appears as "reported by the team, record being located", never as a verified figure.
- Each planned experiment is written in the future tense under a "Planned" heading, with its conditions, baselines and measures from spec 5.2–5.5 and 5.7. No expected numbers are invented.
- The kernel is described from the public repo at 2.0.1 (`f001500`): the write path stage by stage, the five Jev decisions, the runtime grammar, teaching, standing. Private services (kernel-turns, the office) are described at the level of the spec, since this draft is internal; a note marks which passages must change before a public version.
- The limits section carries spec 2.4 in full.

- [ ] **Step 1: Scaffold** with the working title from spec 8 and the ten sections. `make -C paper` runs latexmk. Expected: a PDF with section headings and no undefined references.
- [ ] **Step 2: Fill `refs.bib`** with the sources in the spec's last section plus: Steels's naming game papers, the FCG reference works by Steels, Beuls and Van Eecke, PropBank, LoCoMo, Mem0, Zep and Graphiti, A-Mem, LangMem, and Stalnaker on common ground. Every entry is checked against the publisher's or arXiv's page, not written from memory; an entry that cannot be checked is left out and listed in a TODO comment.
- [ ] **Step 3: Draft the sections that describe what exists:** background, the construction as form → meaning → effect (spec 2.1), the memory method (spec 3.1), the control machinery (spec 4.1), memory as common ground with the box example (spec 2.3), and limits.
- [ ] **Step 4: Draft the planned sections:** LoCoMo additions (spec 3.3), control cost comparison (spec 4.2), the office world experiment (spec 5.1–5.6), grammar maturation A/B (spec 5.7).
- [ ] **Step 5: Draft the introduction and a one-page summary** that a teammate can read on its own.
- [ ] **Step 6: Build.** `make -C paper`. Expected: PDF builds with no undefined references or citations.
- [ ] **Step 7: Commit.** `git commit -m "paper: internal preprint draft"`

### Task 11: Numbers come from results

**Files:**
- Create: `scripts/make_numbers.py`
- Create: `scripts/check_numbers.py`
- Test: `tests/test_numbers.py`
- Generated: `paper/numbers.tex`

**Interfaces:**
- Consumes: every `results/**/*.json`.
- Produces: `paper/numbers.tex`, one `\newcommand` per number, named from the file and key (for example `\locomoHeadlineAccuracy`). `scripts/check_numbers.py` exits non-zero if any `.tex` file under `paper/sections/` contains a percentage or a dollar amount that is not a macro.

- [ ] **Step 1: Write failing tests:** `test_macro_per_result_key`; `test_hand_typed_percentage_fails` (a section containing `86\%` makes `check_numbers` exit 1); `test_macro_passes`.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement both scripts** and make `paper/Makefile` run them before latexmk.
- [ ] **Step 4: Run them.** Expected: PASS, and `make -C paper` still builds.
- [ ] **Step 5: Commit.** `git commit -m "paper: generate numbers from results"`

### Task 12: Results sections

- [ ] **Step 1: Write each results section** as its findings note lands: memory (Tasks 2, 3), control (Task 6), experiment (Tasks 7, 8), maturation (Task 9). Each claim cites a macro from `numbers.tex`.
- [ ] **Step 2: Write the introduction and conclusion last.**
- [ ] **Step 3: Commit after each section.**

### Task 13: Review against the anti-goals

- [ ] **Step 1: Check each anti-goal in spec 7** and write one line per anti-goal in `docs/findings/13-anti-goal-review.md` saying how the paper avoids it, with section references.
- [ ] **Step 2: Check the thread.** Read the paper start to finish for the "two unrelated results" failure: every evidence section must refer back to the form → meaning → effect definition.
- [ ] **Step 3: Carlos and co-authors read the draft.**

### Task 14: Repo hygiene before the paper points at the kernel

Changes to the public `memory-kernel` repo. Prepared as patches here; Carlos opens the pull request.

- [ ] **Step 1: Correct the README's retrieval sentence** (lines 16–17: ranking is dense cosine similarity; the grammar picks the answer directive and the timeline layer).
- [ ] **Step 2: Correct NOTICE:** add `en_core_web_trf` and spacy-curated-transformers, remove sentence-transformers, and apply whatever Task 1 found.
- [ ] **Step 3: Confirm the released version** the paper names, and that this repo's `pyproject.toml` pins it.

### Task 15: Post

- [ ] **Step 1: Settle authors and order** with Carlos, and whether any author needs an endorser for cs.CL.
- [ ] **Step 2: Choose the arXiv licence.**
- [ ] **Step 3: Final build** from a clean clone: `make -C paper`. Expected: PDF builds, `check_numbers` passes, guard tests pass.
- [ ] **Step 4: Package the source** for arXiv (cs.CL primary; cross-list cs.AI and cs.MA) and hand it to Carlos to submit.
- [ ] **Step 5: Tag this repo** at the commit the paper was built from.

---

## Order and dependencies

```
Task 1 (terms) ──gate──> Task 3 (LoCoMo additions)
Task 2 (run record) ───> Task 3, Task 4
Task 5 (probes) ──gate─> Task 7 ──> Task 8
                └──────> Task 9
Task 6 (control cost)    independent
Task 10, 11 (paper)      start at once
Task 12 follows each result; Tasks 13, 14, 15 last
```

Start now, in parallel: Tasks 1, 2, 5, 6, 10.

## Still open with Carlos

These do not block starting, and each has a task that needs the answer: where the 86% run's outputs are (Task 2); authors and arXiv history (Task 15); a posting date (sets how much of spec 3.3 and Task 8 is kept); whether Memento Mori is a second system in the paper or only the source of the definition (Tasks 6, 12).
