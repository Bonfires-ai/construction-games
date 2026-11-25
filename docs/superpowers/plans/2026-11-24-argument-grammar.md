# Argument Grammar Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The bonfire's one grammar reads each statement's argument (negation, modals, hedges, inner relations) over the words the interview already records, a kernel door installs that grammar wholesale, Jev's picks entrench it, and teach can make and modify any part of a construction.

**Architecture:** The kernel (2.1.0, a new local worktree) gains a grammar file with an install door, a score per row moved by recorded choices, a call that returns every distinct analysis of a text, a leftmost-slot search, and a wider teach. The demo installs `argument/grammar.json` into the interview's grammar at every build; the reader sorts a plan's steps into the form's effects (unchanged) and argument steps; `study analyse` reads each counted statement's words through the statement root, asks the picker where there is more than one reading, keeps the result in `argument.json`, and shows it on cards.

**Tech Stack:** Python 3.12; memory-kernel runtime (pyfcg, the pinned FCG Go engine); pytest; plain JS for the pages (node `--test`); OpenRouter (Jev, GLM) for the one real run.

**Spec:** `docs/superpowers/specs/2026-11-24-argument-grammar-design.md`. Read it before any task: the plan cites its sections (1a to 1e, 2a to 2g, Part 3) and does not repeat their reasons.

## Global Constraints

- Two repositories. **Kernel:** a new worktree `/home/at0x/Vaults/Bonfires/mk-oss-2-1`, branch `feat/2.1-grammar-install`, cut from `fix/2.0.2-interview-runtime` (`fe2fc2b3`), version `2.1.0`. **Demo:** `/home/at0x/Vaults/Bonfires/construction-games`, branch `feat/interview-grammar`. Nothing is pushed from either. The demo's `pyproject.toml` keeps its pin.
- No other kernel worktree and no file under the demo's `.venv` is edited by hand. The kernel build reaches the demo only through Task 5 (the controller's).
- A row enters a bonfire's grammar only through a kernel door: `teach`/`confirm`, or `install`. No demo code writes a row with `store.update` or `store.put`. (Task 0's throwaway probe on the spike's copy is the one exception, and it is not product code.)
- A bonfire that installs no grammar and records no choice compiles, loads, stores and reads exactly as on 2.0.2: rows without `score`, `won`, `lost`, `affordance` are stored byte for byte as today.
- People's words are private. Subagents never open `data/interview/`, `.superpowers/sdd/2026-11-18-qualitative-interview-grammar/run-2/data*`, or `frames-probe/sentences.json`, `frames.json`, `readings-*.json`. Tests, examples and fixtures use made-up sentences. Logs and exception messages carry counts and types, never a person's words, an id, a token or a row id.
- No model call, no network, no download and no install in any subagent task. Tests call no model (the suites' guards enforce it). The one real run (Task 14) is the controller's, with Jev through OpenRouter, under $0.10.
- One engine at a time on this machine. Scratch engines use port 9773; 9771 is the local server's and the server stays down for the whole plan.
- Git, for subagents: `git add <files>` then `git commit`; never `git stash` (not even `stash list`), `reset`, `checkout` of files, `rebase` or `--amend`; never spawn subagents. A dirty tree that is not yours is a stop, not something to clean.
- Python: after the last edit of a task run `/home/at0x/miniconda3/bin/ruff format <touched files>` and `/home/at0x/miniconda3/bin/ruff check <touched files>`, once.
- Commands. Kernel tests: `cd /home/at0x/Vaults/Bonfires/mk-oss-2-1 && PYTHONPATH=src MK_DATA_DIR=/home/at0x/Vaults/Bonfires/construction-games/.tools/mk-data /home/at0x/Vaults/Bonfires/mk-oss/.venv/bin/python -m pytest tests/unit/runtime -q` (without `MK_DATA_DIR` the engine tests skip; `MK_TURN_SPACY_MODEL` stays unset for the kernel's suite, whose pins need its default model). Demo tests: `cd /home/at0x/Vaults/Bonfires/construction-games && .venv/bin/python -m pytest <path> -q`; with the engine, add `MK_DATA_DIR=$PWD/.tools/mk-data MK_TURN_SPACY_MODEL=en_core_web_sm` in front and `-m needs_fcg` at the end. Page functions: `PATH=/home/at0x/.nvm/versions/node/v24.22.0/bin:$PATH node --test tests/web/page_fns.test.mjs`.
- Stop rules (spec, "Stop rules") end a task with a report to the controller, who brings it to the operator. They are restated in the task that can trip them.

## Review Focus

1. **A long or odd sentence in a live turn** (over 240 characters, a curly `n’t`, a sentence of marks): the turn is still answered; a long sentence is read in pieces, a piece that cannot be cut is unread, never an error, and every read is bounded. Test in Task 7.
2. **A statement whose words a form also reads** (an interviewer's note "only if it is open"): its argument comes through the statement root, never through the form. Test in Task 9.
3. **A picker that answers nothing, or an index outside the menu:** the statement is left unpicked, nothing is kept as a pick, no pair is recorded, and the next analysis asks again. Test in Task 9.
4. **`argument.json` torn, unreadable, or written under another grammar file's hash:** the analysis does not fail; entries of another hash are read again, and a file that does not parse stands for nothing kept. Test in Task 9.
5. **A statement rejected or corrected at a member check after it was picked:** from the next build its pairs count for nothing and its pick is in neither report figure. Test in Task 10.

---

## File Structure

Kernel (`/home/at0x/Vaults/Bonfires/mk-oss-2-1/src/memory_kernel/`):

- `runtime/constructions.py`: `score`, `affordance`, the two counters, `entrenched`, the reserved slot names.
- `runtime/store.py`: `record_choices`, the compile cache key, the load warning.
- `runtime/graph_store.py`: the writer keeps the two counters.
- `runtime/engine.py`: the leftmost-slot node test, `comprehend_every`.
- `runtime/api.py`: `Runtime.alternatives`.
- `runtime/grammar.py` (new): the grammar file and `install`.
- `runtime/teach.py`, `runtime/frames.py`, `serve/runtime.py`: Part 3.
- `cli.py`: `mk grammar install`.
- Tests beside the existing ones in `tests/unit/runtime/`: `test_entrenchment.py`, `test_alternatives.py`, `test_grammar_install.py`, `test_teach_parts.py` (new); `test_engine_search.py`, `test_graph_store.py`, `test_store_teach.py`, `test_frames.py` (extended).

Demo (`/home/at0x/Vaults/Bonfires/construction-games/`):

- `src/construction_games/argument/` (new package): `table.py` (the rows as a short table, and the script that writes the file), `grammar.json` (generated, checked in), `__init__.py` (loading it, the tool names), `outline.py` (steps into an outline, its text, the menu), `read.py` (reading a statement, the pick, pairs, `argument.json`).
- `src/construction_games/interview/catalogue.json`, `memory_store.py`, `reader.py`, `state.py`, `harness.py`, `agent.py`: the three tools, the writer's counters, the sorted steps, the notice.
- `src/construction_games/seed/build.py`, `growth/versions.py`: the install at every build, `entrench`.
- `src/construction_games/study.py`, `analysis/snapshot.py`: the argument step, the summary, the report.
- `src/construction_games/web/page.js`, `page.css`, `server.py`, `agent/harness.py`: cards and the group agent.
- Tests: `tests/argument/` (new: `conftest.py`, `fixtures/`, `test_grammar.py`, `test_outline.py`, `test_read.py`, `test_learning.py`), and the existing files of each touched module.

---

### Task 0: The two stop rules, checked on the spike's copy

Throwaway, in `.superpowers/sdd/2026-11-18-qualitative-interview-grammar/spike-compose/` (git-ignored). Nothing here is product code. It decides whether Tasks 6 to 11 can be built as designed.

**Files:**
- Create: `spike-compose/probes/live_overlap.py`, `spike-compose/report-live-overlap.md`
- Read: `spike-compose/harness.py` (how the spike runs on `kernel-copy`), `spike-compose/grammar.py` (the spike's rows), `spike-compose/controls.json`, `controls-nesting.json`, the demo's `src/construction_games/seed/seed.json` (its `forms`) and `tests/interview/test_reader.py` (made-up sentences)

- [ ] **Step 1: Rewrite the spike's rows to the design's shape, in the probe only.** Every connective and operator filler refers to its own whole span (no slot named `x`; head slot `h`, dependent slot `d`). Connectives emit `relation(kind, word, whole, head, text)`, operators `mark(kind, word, clause, scope, rest)`, the statement roots `statement(text)`. Add those three tools to a copy of the demo's catalogue. Score: connectives and operators as in `grammar.py`'s best order, the statement roots lowest.
- [ ] **Step 2: Build two grammars on the spike's patched kernel copy, engine port 9773:** (A) the demo's seed forms taught through `teach`/`confirm` as `seed/build.py` does; (B) the same, with the rows of Step 1 put into the store before the forms are taught.
- [ ] **Step 3: Controls.** Under (B), the 24 control sentences and the five nesting sentences read through the statement root: report how many give the expected marks and relations (the spike's count was 24 of 24).
- [ ] **Step 4: Nothing moved.** At least 40 made-up sentences: every sentence `tests/interview/test_reader.py` plans, each seed form with a plain clause and with a clause holding a connective and an operator, each asked with its own state, with another state and with nothing asked, and the bare replies ("yes", "No.", "yes!!"). For each, compare under (A) and (B): the reply, and each state-change step's tool, `about`, `text`, `to`. Report every difference.
- [ ] **Step 5: Time.** The same sentences plus ten of 25 words or more: per sentence, wall time of `Runtime.plan` and the walk, under (A) and (B). Report median and maximum for each.
- [ ] **Step 6: Write `report-live-overlap.md`** with the three results as counts and times, the rows as rewritten, and anything that had to change to make them hold.

**Stop rules:** a difference in Step 4 that neither the statement roots' score nor the order of loading removes; a median over two seconds a sentence under (B), or ordinary sentences that only stay under it by being cut short. Either one: stop, report, build nothing further.

---

### Task 1: Kernel worktree, a score on a row, the two counters, recorded choices

**Files:**
- Create: worktree `/home/at0x/Vaults/Bonfires/mk-oss-2-1` (`git -C /home/at0x/Vaults/Bonfires/mk-oss-2-0-2 worktree add -b feat/2.1-grammar-install /home/at0x/Vaults/Bonfires/mk-oss-2-1 fix/2.0.2-interview-runtime`); `tests/unit/runtime/test_entrenchment.py`
- Modify: `pyproject.toml` (version `2.1.0`), `src/memory_kernel/runtime/constructions.py`, `store.py`, `graph_store.py`, `tests/unit/runtime/memory_writer.py`, `test_graph_store.py`
- Read: `spike-compose/kernel-row-score.patch`, `kernel-filler-slot-names.patch` (what the spike changed; the interfaces below replace its names)

**Interfaces:**
- Produces, in `constructions.py`:
  - `CxnSpec.score: float | None = None`; `SCORE_RANGE = (0.2, 0.8)`; a score outside it, or one that is not a number, is a `CompileError`. `to_json` writes `"score"` only when it is not None; `from_json` accepts it.
  - `Standing.won: int = 0`, `Standing.lost: int = 0`. `to_json` writes each only when it is not 0; `from_json` accepts them.
  - `ENTRENCH_STEP = 0.2`, `ENTRENCH_PRIOR = 4`, and `entrenched(spec: CxnSpec) -> float` = `start + ENTRENCH_STEP * (won - lost) / (won + lost + ENTRENCH_PRIOR)` with `start = spec.score if spec.score is not None else SCORE`. `compile_spec` compiles a construction with `entrenched(spec)` where it used `SCORE`.
  - `RESERVED_FILLER_SLOTS = frozenset({"l", "r"})` and `reserved_slots(spec: CxnSpec) -> list[str]`: the slot names of a filler that are reserved (empty for a root or a part). `compile_spec` does not refuse them.
  - `precedence` is unchanged.
- Produces, in `store.py`:
  - `ConstructionStore.record_choices(pairs: Iterable[tuple[str, str]]) -> dict[str, CxnSpec]`: each pair is `(winner, loser)` as construction names or spec ids (an alternate's name counts for its spec). One write. A side with no stored row (a base row, a generated filler, a catalogue card, an unknown id) is skipped; a pair naming one spec on both sides is skipped whole. Returns the updated rows by spec id.
  - The writer protocol gains `add_choices(deltas: Mapping[str, tuple[int, int]]) -> dict[str, Standing]` (won, lost added to what is stored; the rows' standing as now stored).
  - `compiled(spec)`'s cache key keeps `score` and the two counters and still drops the rest of standing, status and provenance.
  - `load_store` logs one WARNING per stored filler with a reserved slot name, naming its id, and still loads it.
- Consumes: nothing.

- [ ] **Step 1: Create the worktree, set the version, run the suite once with and once without `MK_DATA_DIR`, and note both counts in the commit message** (the 2.0.1 baseline was 181 passed, 126 skipped without an engine).
- [ ] **Step 2: Write the failing tests** in `test_entrenchment.py`:

```python
def test_a_row_without_score_or_choices_is_stored_as_before():
    spec = _filler("cx.a")                       # no score, fresh standing
    assert "score" not in spec.to_json()
    assert set(spec.to_json()["standing"]) == {"confirmed", "uses_ok", "uses_failed", "uses_world"}
    assert entrenched(spec) == SCORE == 0.5

def test_the_score_is_a_function_of_the_counters():
    assert entrenched(_filler("cx.a", score=0.65)) == 0.65
    assert entrenched(_filler("cx.a", won=1)) == pytest.approx(0.54)          # one choice moves a new row by 0.04
    assert entrenched(_filler("cx.a", score=0.6, lost=5)) < 0.5               # five straight losses, not four
    assert entrenched(_filler("cx.a", score=0.6, lost=4)) >= 0.5
    assert entrenched(_filler("cx.a", won=10_000)) < 0.7 + 1e-9               # never more than 0.2 from its start

@pytest.mark.parametrize("score", [0.19, 0.81, "0.5", True])
def test_a_score_outside_the_range_is_refused(score): ...                      # CompileError

def test_record_choices_is_one_write_and_skips_what_has_no_row(store, writer):
    store.record_choices([("cx.a", "cx.b"), ("clause", "cx.b"), ("cx.a", "cx.a"), ("nope", "cx.a#v1")])
    assert (store.get("cx.a").standing.won, store.get("cx.a").standing.lost) == (1, 1)
    assert (store.get("cx.b").standing.won, store.get("cx.b").standing.lost) == (0, 2)
    assert writer.writes == 1

def test_the_compile_cache_tells_two_scores_apart(): ...                       # compiled(a) is not compiled(a with won=3)
def test_a_stored_filler_with_a_reserved_slot_loads_with_one_warning(caplog): ...
def test_reserved_slots_names_l_and_r_in_a_filler_only(): ...
```

  And in `test_graph_store.py`: the graph writer's `add_choices` adds to the stored counters and a row read back carries them.
- [ ] **Step 3: Run them; they fail** (no `score`, no `record_choices`).
- [ ] **Step 4: Implement the interfaces above.** The engine-side score: the same place the patch `kernel-row-score.patch` sets it.
- [ ] **Step 5: Run the whole runtime suite, with and without the engine.** Expected: the Step 1 counts plus the new tests; no test changed.
- [ ] **Step 6: Commit** (`feat(runtime): a score on a row moved by recorded choices; 2.1.0`).

---

### Task 2: The search fills the leftmost open slot first

**Files:**
- Modify: `src/memory_kernel/runtime/engine.py` (the node tests, beside `FRAME_PARTS_TEST`), `tests/unit/runtime/test_engine_search.py`
- Read: `spike-compose/kernel-slot-order.patch`, spec 1c

**Interfaces:**
- Produces: a node test `SLOT_ORDER_TEST = ":mk-runtime-slot-order"`, on for every runtime grammar. No Python signature changes.

- [ ] **Step 1: Before any change, record every engine test's readings:** run the engine tests of `tests/unit/runtime` with a temporary fixture that dumps each `Reading`'s `meaning` (variables renamed in order of appearance) and the plan diagnostics to a file under the pytest temp dir. Keep the file path for Step 5. Do not commit the fixture.
- [ ] **Step 2: Write the failing test** `test_a_deeply_composed_sentence_reads_inside_the_default_budget`: a store with one root `{S:clause}`, three two-slot clause fillers (`{h} because {d}`, `{h} if {d}`, `{h} but {d}`) and one operator (`{a} not {b}`), the text "it would not work because nobody pays if fees rise but usage holds"; assert `reading.complete` and `reading.budget is None` under `DEFAULT_NODE_CAP` and `DEFAULT_DEADLINE_MS`.
- [ ] **Step 3: Run it; it fails** on the budget.
- [ ] **Step 4: Add the node test** as the patch does: among the children of a node, keep only those that fill the leftmost open slot.
- [ ] **Step 5: Run the suite and the Step 1 dump again and compare.** Expected: all pass; every reading's program and diagnostics are identical; only the order of `applied` may differ.
- [ ] **Step 6: Commit.**

**Stop rule:** any reading's program or diagnostics changed in Step 5. Stop and report which tests.

---

### Task 3: Alternatives

**Files:**
- Create: `tests/unit/runtime/test_alternatives.py`
- Modify: `src/memory_kernel/runtime/engine.py`, `api.py`
- Read: `spike-compose/kernel-alternatives.patch`, `spike-compose/alternatives.py` (the spike's distinctness and "maximal" filter), spec 1e

**Interfaces:**
- Produces, in `engine.py`: `RuntimeEngine.comprehend_every(text: str, *, cap: int, node_cap: int, deadline_ms: int) -> tuple[list[Reading], bool]`: every complete analysis up to `cap`, and whether a bound ended the search. It restores the grammar's search settings before it returns, also when it raises.
- Produces, in `api.py`:

```python
ALTERNATIVES = 16
ALTERNATIVES_NODE_CAP = 5000
ALTERNATIVES_DEADLINE_MS = 10_000
GENERATED = "clause"          # the generated clause filler's id, as a path names it

@dataclass(frozen=True)
class Alternative:
    plan: TurnPlan                                # walked with Runtime.resume exactly as a plan from Runtime.plan
    path: tuple[tuple[str, str], ...]             # (slot address, construction spec id): ("", root id) first, then every
                                                  # filled slot, leftmost first, addressed by slot names from the root
                                                  # ("S", "S/h", "S/d/h"); a slot left to the generated filler names GENERATED

@dataclass(frozen=True)
class Alternatives:
    found: tuple[Alternative, ...]
    cut_short: bool

async def alternatives(self, turn: Turn, *, through: str | None = None, limit: int = ALTERNATIVES,
                       maximal: bool = True) -> Alternatives
```

  - `found[0]` is the reading `Runtime.plan(turn, window=0)` gives when `through` is None; with `through` (a root's spec id) every alternative's root is that root and `found[0]` is the first reading through it.
  - Two analyses whose programs are equal after renaming variables in order of appearance are one (the earlier is kept).
  - `maximal` drops an analysis that leaves to the generated filler a piece that another alternative reads with a store filler in the same slot. It never drops `found[0]`.
  - No alternative applies a staged draft that `teach.admissible` would not admit for this turn's speaker and chat.
  - Standing is never recorded for an alternative.
- Produces, also in `api.py` (added after Task 0: the further reads were 56.5 s of 77.0 s there and no caller of the
  demo uses them): `Runtime(..., analyses: int = ANALYSES)`, kept as `runtime.analyses`. With `analyses=1`, `plan` reads
  the primary analysis alone: no `comprehend_all`, and no read of the bound roles on their own (`_slot_frames`); the
  plan's frames are the primary's. The default reads exactly as on 2.0.2. A value below 1 is a `ValueError`.

- [ ] **Step 1: Write the failing engine tests** over a store holding the Task 2 rows plus `statement`, `relation`, `mark` registered as tools:

```python
def test_the_first_alternative_is_the_plans_reading(runtime): ...
    # steps(alternatives(t).found[0]) == steps(plan(t)) for "it works because it is open"
def test_the_same_program_is_one_alternative(runtime): ...
def test_two_connectives_give_both_nestings(runtime):
    found = run(runtime.alternatives(turn("it works because it is open but nobody pays"))).found
    assert {outer(a) for a in found} >= {"cx.because", "cx.but"}      # outer = the construction at address "S"
def test_maximal_drops_a_reading_that_leaves_a_readable_piece_whole_but_never_the_first(runtime): ...
def test_through_keeps_one_root_only(runtime): ...                    # a second root "because {Y:clause}" also reads the text
def test_a_bound_is_reported_and_the_settings_are_restored(runtime): ...   # limit=1 -> cut_short or one found; plan() after reads as before
def test_a_path_names_every_filled_slot_leftmost_first(runtime):
    assert path == (("", "root.s"), ("s", "cx.because"), ("s/h", "clause"), ("s/d", "clause"))   # slot names as stored: lowercase
def test_with_one_analysis_a_plan_makes_one_engine_read_and_the_same_steps(runtime_one, runtime, engine_calls): ...
    # analyses=1: the same status, tool steps and primary frame as the default runtime for a card sentence, a reply and
    # an unread one; comprehend_all is never called; a sentence with two marked verbs makes no further read
```

- [ ] **Step 2: Run them; they fail.**
- [ ] **Step 3: Implement.** `Reading.slots` gives each slot unit with its holder; the path is built from it and `applied`.
- [ ] **Step 4: Run the runtime suite with the engine.** Expected: all pass.
- [ ] **Step 5: Commit.**

---

### Task 4: The grammar file and the install door

**Files:**
- Create: `src/memory_kernel/runtime/grammar.py`, `tests/unit/runtime/test_grammar_install.py`
- Modify: `src/memory_kernel/cli.py` (a `grammar` command beside `catalogue`, same connection flags and refusals as `cmd_catalogue`)
- Read: spec 1a, 1d; `cli.py:676` (`cmd_catalogue`)

**Interfaces:**
- Consumes: `CxnSpec.score`, `reserved_slots` (Task 1); `Runtime.plan`/`resume` for the self-test.
- Produces:

```python
SCHEMA = "kernel-grammar/v1"
INSTALLED_KIND = "hand"                    # an installed row's kind
GRAMMAR = "grammar"                        # provenance key: the grammar's name
GRAMMAR_HASH = "grammar_sha256"            # provenance key: the file's hash

class GrammarError(ValueError):
    problems: list[str]                    # every problem found, never only the first

@dataclass(frozen=True)
class Example:
    text: str
    steps: tuple[tuple[str, dict[str, str]], ...]      # (tool, args), in order

@dataclass(frozen=True)
class GrammarFile:
    name: str
    sha256: str                            # of the file's bytes
    rows: tuple[dict[str, Any], ...]       # as written: id, unit, fills, form, meaning, answer_shape?, score?
    examples: tuple[Example, ...]

@dataclass(frozen=True)
class Installed:
    name: str
    sha256: str
    added: int
    replaced: int
    removed: int
    kept_taught: tuple[str, ...]           # ids the file holds that teach has since modified: left as they are
    examples: int
    unexercised: int                       # rows no example applied

def parse_grammar(raw: bytes, source: str) -> GrammarFile     # GrammarError for a file that is not kernel-grammar/v1
def install(store: ConstructionStore, engine: RuntimeEngine, grammar: GrammarFile, *,
            registry: Registry, cards: Iterable[CxnSpec] = ()) -> Installed
```

  - A row may not state `kind`, `status`, `standing` or `provenance`: the door sets `kind=INSTALLED_KIND`, `status="live"`, provenance `{GRAMMAR: name, GRAMMAR_HASH: sha256}`.
  - Checks, all reported together in one `GrammarError`: the schema and a name; each row compiles (`compile_spec`); `reserved_slots(row)` is empty; each tool a meaning calls is in `registry` with that many arguments; ids unique in the file; no id is a base row's; no id is held by a stored row whose provenance does not name this grammar, except a `taught` row whose provenance names this grammar (it goes to `kept_taught` and the file's row is left out); at least one example; every example's first reading gives exactly its steps.
  - The self-test reads each example on `engine` through a scratch store and runtime that hold what the bonfire's store would hold after the install, walks the plan as a caller does (each pending step resumed as committed with the value None), and compares tool and arguments in order. Then, whatever happened, the engine is loaded with the bonfire's own store again (`load_store(store, engine)`).
  - Then one `store.update`: the file's rows put, and this grammar's stored rows that the file no longer holds removed. A row that stays keeps its standing.
  - `mk grammar install BONFIRE_ID FILE` prints `{name, sha256, added, replaced, removed, kept_taught, examples, unexercised}` as JSON and exits non-zero, printing the problems, on a `GrammarError`.

- [ ] **Step 1: Write the failing tests** (engine): 

```python
def test_a_file_installs_and_reads(store, engine, registry):
    done = install(store, engine, FILE, registry=registry)
    assert (done.added, done.replaced, done.removed, done.examples) == (4, 0, 0, 2)
    assert all(r.kind == "hand" and r.status == "live" and r.provenance["grammar"] == "argument" for r in store.live())

@pytest.mark.parametrize("breakage", ["a row that does not compile", "an unknown tool", "a tool with one argument too many",
    "a filler slot named r", "two rows with one id", "a base row's id", "an id a taught row holds",
    "no examples", "an example whose first reading differs", "a row stating kind"])
def test_a_bad_file_changes_nothing_and_names_every_problem(breakage, store, engine, registry):
    before, reading = store.all(), plan_of(engine, store, "it works because it is open")
    with pytest.raises(GrammarError) as err:
        install(store, engine, broken(FILE, breakage, and_also="an unknown tool"), registry=registry)
    assert len(err.value.problems) >= 2
    assert store.all() == before and plan_of(engine, store, "it works because it is open") == reading

def test_installing_again_replaces_this_grammar_only(...): ...     # a dropped row is removed; a kept row keeps won/lost; another grammar's rows and taught rows are untouched
def test_a_row_teach_has_modified_is_left_and_reported(...): ...   # a stored taught row with provenance {"grammar": "argument"} under a file id -> kept_taught == (id,)
def test_unexercised_counts_rows_no_example_applied(...): ...
```

  And one CLI test with the fake driver `test_graph_store.py` uses: a good file prints the summary, a bad one exits 1 and writes nothing.
- [ ] **Step 2: Run them; they fail.**
- [ ] **Step 3: Implement `grammar.py` and the command.**
- [ ] **Step 4: Run the runtime suite with the engine.** Expected: all pass.
- [ ] **Step 5: Commit.**

**Stop rule:** the self-test cannot run on the one engine (it needs a second). Stop and report.

---

### Task 5 (controller): The demo runs on the kernel worktree's build

The operator agreed to this on 2026-11-24. No subagent runs it.

- [ ] **Step 1:** In the demo, `uv pip install --python .venv/bin/python --no-deps --no-build-isolation -e /home/at0x/Vaults/Bonfires/mk-oss-2-1` (setuptools is already in `.venv`). If it would fetch anything, stop and ask.
- [ ] **Step 2:** `.venv/bin/python -c "import memory_kernel, importlib.metadata as m; print(m.version('memory-kernel'), memory_kernel.__file__)"` prints `2.1.0` and a path under `mk-oss-2-1`.
- [ ] **Step 3:** The demo's suites, without and with the engine, pass as they did before the install. Note the counts in the ledger.

---

### Task 5b: The search is offered only the constructions whose words are in the text

Added 2026-11-25 (spec 1f). Kernel worktree `mk-oss-2-1`, after Task 4's commit. Runs before Task 6 resumes.

**Files:**
- Modify: `src/memory_kernel/runtime/constructions.py` (`compile_spec`: the literals attribute), `src/memory_kernel/runtime/engine.py` (the Lisp beside `_FRAME_PARTS_LISP`, `_register`, `_configure`), `tests/unit/runtime/test_engine_search.py`, and whichever test pins a compiled construction's attributes
- Read: spec 1f; `src/memory_kernel/data/runtime-grammar/fcg/kernel-ext.lisp` (`:mk-trigger`, the unit grammar's hash: the model); `engine.py` `_SLOT_ORDER_LISP` (how a node test was added to the text grammar and proven); the demo's `src/construction_games/argument/grammar.json` (106 or 108 rows, for measuring only: the kernel's tests do not depend on the demo)

**Interfaces:**
- Produces:
  - a compiled construction's attributes gain `"literals"`: the normalised text of each literal part of that variant, as the list of quoted strings the unit grammar's `triggers` uses (`_quoted`); empty for a form with no literal. Derived by the compiler from the same `literals` map the poles are built from, so the two cannot disagree. Stored specs do not change.
  - `SUPPLY = ":mk-runtime-relevant"` in `engine.py`: the text grammar's construction supply. For one search (one construction-inventory processor), the constructions offered at every node are those `:all-cxns` would offer, in the same order, less every construction one of whose literals does not occur in the processor's initial text (the root's sequence string). The set is computed once per processor and is the same for `comprehend`, `comprehend_all` and `comprehend_every`, including their continued searches.
  - `RuntimeEngine.offered(text: str) -> tuple[str, ...]`: the names of the constructions the supply offers for `text`, in order (for tests and for anyone asking why a row did not apply).
  - No other Python signature changes. The unit grammar is not touched.

- [ ] **Step 1: Measure first, build nothing.** On one engine (port 9773), with the demo's argument file installed on a fresh store beside ten made-up root forms that end in a clause slot, time `Runtime.plan` on twelve made-up sentences: four ordinary, four with a composed clause, four of 30 to 35 words. Then, for each sentence, load only the rows every one of whose literals occurs in its normalised text (plus those with none) and time it again: that is the most this task can give. Write both tables to the report.
- [ ] **Step 2: Record every engine test's readings before any change**, with the dump plugin of Task 2 (`<workspace>/dump-tool/dumpplug.py`, `cmp.py`). Keep the file for Step 6.
- [ ] **Step 3: Write the failing tests** in `test_engine_search.py`:

```python
def test_a_compiled_construction_carries_its_literals():
    # {h} because {d} -> ['"because"']; a root "{s:clause}" -> []; a form with two literals -> both, normalised
def test_only_constructions_whose_literals_are_in_the_text_are_offered(engine):
    # a store with the statement root, "because", "if", "not": offered("it works because people pay")
    # holds the root and "because", in load order, and neither "if" nor "not"
def test_a_construction_without_a_literal_is_always_offered(engine): ...
def test_readings_are_the_same_with_and_without_the_supply(engine):
    # the deep sentence of Task 2 and three more: meaning, applied and status equal with SUPPLY and with ":all-cxns"
def test_the_supply_survives_a_clear_and_a_restart(engine):
    # load, comprehend, load again, kill the engine process, comprehend: offered() still filters
def test_alternatives_use_the_supply(engine):
    # Runtime.alternatives on a composed sentence: found equals the found under ":all-cxns"
```

- [ ] **Step 4: Run them; they fail.**
- [ ] **Step 5: Add the attribute and the supply.** The Lisp is sent at `_register` like the node tests (it must answer T), and the configuration key is set in `_configure` (after every clear). Comparing is by substring on the normalised text, case as the engine's sequence matcher treats it (probe it; if it ignores case, so does the supply).
- [ ] **Step 6: Run the suite and the Step 2 dump again and compare.** Expected: all pass; every reading and every plan diagnostic is identical, predicate order included.
- [ ] **Step 7: Time the Step 1 sentences again** on the full grammar with the supply on; add the third table to the report.
- [ ] **Step 8: Commit.**

**Stop rules:**
- Step 1: the restricted load is less than three times faster on the composed and the long sentences. Stop, build nothing, and report where the time goes (time one long sentence with pyfcg's `:check-duplicate` node test off, and with the slot-order test off, to say which share each is).
- Step 6: any reading or diagnostic differs. Stop and report which tests.
- The sealed image has no way to define a supply that keeps `:all-cxns`' order. Stop and report what it does offer.

---

### Task 6: The argument grammar, installed at every build

Amended 2026-11-25, after the build tripped this task's stop rule (ledger, "Task 6: BLOCKED"):

- There is one statement root and no root for a statement before a final mark (spec 2a as amended). The kernel's own
  second read without the final mark does that work, and there a form is preferred to the statement root.
- This task also changes the reader so that no commit is red: in `interview/reader.py` a step whose tool is in
  `ARGUMENT_TOOLS` is accepted with string arguments only, a reading's effects are its state-change steps alone, the
  answer-form gate reads the effects alone, and `MAX_RESUMES = 32`; `seed.build._runtime` builds its `Runtime` with
  `analyses=1`. Task 7 adds the rest (`Notice`, `Read.noticed`, the split of long sentences, the engine timeout).
- Tasks 6 and 7 are built by one implementer, one commit each, and reviewed together.

**Files:**
- Create: `src/construction_games/argument/__init__.py`, `argument/table.py`, `argument/grammar.json`, `tests/argument/__init__.py`, `tests/argument/conftest.py` (the engine fixture, as `tests/interview/conftest.py` has it, port 9773), `tests/argument/fixtures/controls.json`, `fixtures/nesting.json`, `fixtures/flat-grammar.json`, `tests/argument/test_grammar.py`
- Modify: `src/construction_games/interview/catalogue.json`, `interview/memory_store.py`, `seed/build.py`, `growth/versions.py`, `tests/seed/test_build.py`
- Read: spec 2a, 2d; `spike-compose/grammar.py` and Task 0's `report-live-overlap.md` (the rows as they worked); `spike-compose/controls.json`, `controls-nesting.json` (made-up sentences, copied into the fixtures with their expected marks and relations)

**Interfaces:**
- Consumes: `memory_kernel.runtime.grammar.parse_grammar`, `install`, `GrammarFile`, `Installed` (Task 4); `ConstructionStore.record_choices` (Task 1).
- Produces:
  - Catalogue tools: `statement(text)`, `relation(kind, word, whole, head, text)`, `mark(kind, word, clause, scope, rest)`. No side effect, no card form.
  - `argument.ARGUMENT_TOOLS = frozenset({"statement", "relation", "mark"})`; `argument.RELATIONS = ("reason", "condition", "objection", "example")`; `argument.MARKS = ("negation", "modal", "hedge")`; `argument.GRAMMAR_FILE: Path`; `argument.load() -> GrammarFile`; `argument.STATEMENT_ROOT = "arg.statement"` (the one root every argument read goes through).
  - `table.py`: the rows as data (each connective: word, kind, shape, score; each operator: word, kind; the roots) and `rows() -> list[dict]`, `examples() -> list[dict]`, `write(path)`. `python -m construction_games.argument.table` rewrites `grammar.json`.
  - Row conventions (spec 2a): every filler refers to its own whole span; a connective's head slot is `h`, its dependent `d`; a missing piece is written `-`; the comma-led "but" 0.75, other connectives 0.65 to 0.7, operators 0.6, statement roots 0.2. Relation kinds: because, since, "the reason is" → `reason`; so → `reason` with head and dependent exchanged (the dependent is the clause before "so"); if, unless, only if, as long as, when, until, "it depends on whether" → `condition`; but, although → `objection`; for example, for instance, "an example is" → `example`.
  - `InProcessWriter.add_choices(deltas) -> dict[str, Standing]` (the writer protocol's new call).
  - `build_grammar(seed, engine, trial=(), *, argument: GrammarFile | None = DEFAULT) -> Grammar` where `DEFAULT` means `argument.load()` and None means no argument rows; the file is installed into the fresh store before any form is taught. `Grammar.argument: str | None` (the file's sha256). `Grammar.entrench(pairs: Iterable[tuple[str, str]]) -> None`: `record_choices(pairs)` on the grammar's store, then the engine is loaded with the store again, inside `claim_engine`. `build_version(seed, v, engine, *, argument=DEFAULT)` passes it through.
  - `grammar_hash` and `version_hash` are unchanged.
- From Task 0 (`spike-compose/report-live-overlap.md`, and the rows in `probes/live_overlap.py`, `argument_rows`): 132
  rows in that shape gave 24 of 24 controls with forms and replies unchanged. Three things differ here. The install
  door stores every row as one kind, so the order the probe got from two kinds (operators `mined`, connectives `hand`)
  must come from the scores: the file's examples say whether it does. The hedges are the spec's phrases ("I think", "I
  believe", "I guess"), not the probe's bare "think"; a control whose annotation names the bare word is corrected in the
  fixture. And the slot of a root is `s`, of a connective `h` and `d`, of an operator `a` and `b`.

- [ ] **Step 1: Write the failing tests.** `tests/argument/test_grammar.py` (engine):

```python
def test_the_file_is_what_the_table_writes():
    assert json.loads(GRAMMAR_FILE.read_text()) == {"schema": "kernel-grammar/v1", "name": "argument",
                                                    "rows": table.rows(), "examples": table.examples()}
def test_the_file_installs_with_every_example(engine):
    done = install_alone(engine)                       # a fresh store, the demo's catalogue
    assert done.examples == len(table.examples()) >= 24
def test_no_argument_row_calls_a_state_tool_and_every_filler_is_whole_span():
    for row in table.rows():
        assert not {step[0] for step in row["meaning"]} & set(TOOL_STATE)
        assert all(part.get("slot") not in {"x", "l", "r"} for part in row["form"] if isinstance(part, dict))
def test_the_controls_read_as_expected(engine): ...    # fixtures/controls.json: 24 of 24; fixtures/nesting.json: those marked first-sight
def test_a_curly_apostrophe_is_a_negation(engine): ... # "it doesn’t scale" -> mark(negation, "n’t", ...)
```

  `tests/seed/test_build.py` (engine):

```python
def test_a_build_installs_the_argument_file_before_the_forms(engine, seed):
    g = build_grammar(seed, engine)
    assert g.argument == argument.load().sha256 and g.refused == []
    assert build_grammar(seed, engine, argument=None).argument is None
def test_the_hashes_do_not_depend_on_the_argument_file(seed):
    assert grammar_hash(seed) == KNOWN_HASH             # the value this test file already pins, or pin it now from main
def test_a_slot_holds_the_same_words_whoever_fills_it(engine, seed):
    for text, asked in SAME_WORDS:                      # ("because it only works if people run their own nodes", ("reason", "ethereum")), ...
        assert effects(build_grammar(seed, engine), text, asked) == effects(build_grammar(seed, engine, argument=None), text, asked)
def test_entrench_moves_a_first_reading(engine, seed): ...   # fixtures/flat-grammar.json; before: wrong nesting first; after entrench([...]*5): right first
```

- [ ] **Step 2: Run them; they fail.**
- [ ] **Step 3: Write `table.py`, generate `grammar.json`, add the tools to the catalogue, the writer's call, and the build changes.** `flat-grammar.json` is the same rows with every connective at 0.65.
- [ ] **Step 4: Run `tests/argument`, `tests/seed`, then every engine suite of the demo.** Expected: all pass; the existing engine tests pass unchanged with the file installed, which is the made-up half of the spec's proof 2.
- [ ] **Step 5: Commit.**

**Stop rule:** as Task 0's Step 4, on the demo's own tests: a form's or a reply's reading that differs with the file installed and that neither the roots' score nor the order of loading restores.

---

### Task 7: The reader sorts a plan's steps

**Files:**
- Modify: `src/construction_games/interview/state.py`, `interview/reader.py`, `seed/build.py` (`_runtime`), `study.py`, `web/server.py`, `interview/chat.py` (where each starts its engine), `tests/interview/test_reader.py`
- Read: spec 2b ("At the turn"), 2g; `spike-compose/report-live-overlap.md` (Step 4's "outside the set", Step 5)

**Interfaces:**
- Consumes: `argument.ARGUMENT_TOOLS`, `argument.STATEMENT_ROOT`.
- Produces:
  - `state.Notice(kind: str, word: str)` (frozen); `Read.noticed: tuple[Notice, ...] = ()`.
  - In `reader.py`: `MAX_RESUMES = 32`; a step whose tool is in `ARGUMENT_TOOLS` needs string arguments only (no `about`, no `text`); a reading's effects are its state-change steps, in order, exactly as today; `Read.noticed` holds one `Notice(kind, word)` per `relation` and `mark` step, in order, without duplicates; a reading with argument steps only is `Read(sentence, effects=(), reply=None, unread=True, noticed=...)`; the answer-form gate reads the effects alone.
  - A reading the engine cut short (`reading["complete"]` not True) is unread with no notice, as today.
  - Bounds, from Task 0 (a 70-word statement passed the engine's 5 s timeout and cost the whole turn; long statements
    took 8 to 19 s):
    - `reader.MAX_PLANNED = 240`: a sentence of more characters is split into pieces before anything is planned (the
      operator, 2026-11-24: "can we split long sentences into statements?").
      `split_long(sentence: str, span: tuple[int, int]) -> list[tuple[str, tuple[int, int]]]`: while a piece is longer
      than `MAX_PLANNED`, cut it at the clause mark nearest its middle. A clause mark is `,` `;` `:` `—` or `–`
      followed by whitespace; the mark and the whitespace belong to neither piece, and each piece's span is its
      offsets in the turn. A piece with no clause mark stays whole, is unread and is never handed to the kernel. Each
      piece is then read as a sentence is, with one difference: a leading "yes" or "no" is peeled from the first
      piece of a sentence only.
      A sentence of at most `MAX_PLANNED` characters is planned whole, as today, so what a form records from it does
      not change. (240 is above the longest sentence a one-slot seed form can read: a clause of 200 normalised
      characters and its literal. Below that, a split would cut a reason a form records whole today.)
    - `seed.build._runtime` builds its `Runtime` with `analyses=1` (Task 3): the reader uses the primary analysis and
      the primary's reply frame only.
    - `interview.kernel_shims.ENGINE_TIMEOUT_S = 15.0`, passed as `request_timeout` wherever product code starts an
      engine (`study.py`, `web/server.py`, `interview/chat.py`; not `seed/propose.py`, which never reads a turn).

- [ ] **Step 1: Write the failing tests** (engine, the built seed grammar):

```python
def test_a_form_keeps_its_words_and_the_grammar_notices_what_is_inside(reader):
    [read] = reader.read("because it only works if people run their own nodes", asked=("reason", "ethereum"))
    assert [(e.tool, e.about, e.text) for e in read.effects] == [("ground", "ethereum", "it only works if people run their own nodes")]
    assert Notice("condition", "if") in read.noticed
def test_a_sentence_only_the_statement_root_read_is_unread_with_a_notice(reader):
    [read] = reader.read("I think it would not scale.")
    assert read.unread and read.effects == ()
    assert {(n.kind, n.word.lower()) for n in read.noticed} == {("hedge", "i think"), ("modal", "would"), ("negation", "not")}
def test_an_answer_form_asked_another_state_is_still_unread(reader): ...       # "because it is open" asked ("meaning", "ethereum")
def test_a_bare_reply_is_still_the_kernels(reader): ...                        # "yes", "No.", "yes!!"
LONG = ("Because the fees are too high for ordinary people, the wallets are confusing for anyone who has never used one "
        "before, the exchanges keep changing their rules without telling anybody, and in the end it doesn’t scale to the "
        "number of people who would need it every single day.")                 # over MAX_PLANNED, three commas
def test_a_long_sentence_is_read_in_pieces(reader, planned):
    reads = reader.read(LONG, asked=("reason", "ethereum"))
    assert len(reads) == 2 and all(len(text) <= MAX_PLANNED for text in planned)   # planned: the texts handed to Runtime.plan
    [reason] = reads[0].effects                                                  # the form reads the first piece
    assert reason.tool == "ground" and reason.text.startswith("the fees are too high") and reason.text.endswith("used one before")
    assert reads[1].unread and Notice("negation", "n’t") in reads[1].noticed
    assert reason.receipt.span[1] <= LONG.index("the exchanges")                  # spans are offsets in the turn, pieces do not overlap
def test_split_long_cuts_at_the_clause_mark_nearest_the_middle_and_keeps_offsets():
    pieces = split_long(LONG, (10, 10 + len(LONG)))
    assert [LONG[a - 10:b - 10] for _, (a, b) in pieces] == [text for text, _ in pieces]
    assert pieces[0][0].endswith("used one before") and pieces[1][0].startswith("the exchanges")
def test_a_piece_with_no_clause_mark_is_unread_and_never_planned(reader, planned):
    run_on = "it works " + "because it is open and " * 40 + "it is free"        # far past MAX_PLANNED, no clause mark
    reads = reader.read("Because the fees are too high. " + run_on + ". It doesn’t scale.", asked=("reason", "ethereum"))
    assert [e.text for e in reads[0].effects] == ["the fees are too high"]
    assert reads[1].unread and run_on not in planned and Notice("negation", "n’t") in reads[2].noticed
def test_only_the_first_piece_has_a_reply_peeled(reader): ...                    # a later piece "no, that is wrong" is one read, not a reply
def test_a_sentence_of_exactly_the_bound_is_planned_whole(reader, planned): ...
def test_the_reader_s_runtime_reads_one_analysis(grammar):
    assert grammar.runtime.analyses == 1
```

- [ ] **Step 2: Run them; they fail.**
- [ ] **Step 3: Implement.** Update the module docstring's account of a step and of what is unread.
- [ ] **Step 4: Run `tests/interview` with and without the engine.** Expected: all pass, the existing reader tests unchanged.
- [ ] **Step 5: Commit.**

---

### Task 8: The interviewer is told what the grammar noticed

**Files:**
- Modify: `src/construction_games/interview/harness.py`, `interview/agent.py`, `tests/interview/test_harness.py`, `tests/interview/test_agent.py`
- Read: spec 2g

**Interfaces:**
- Consumes: `Read.noticed`, `Notice` (Task 7).
- Produces: `TurnContext.noticed: list[tuple[str, tuple[Notice, ...]]]` (each sentence of this turn with a notice, in order; empty on a failed turn); `asking_block(topic, gone, categories, noticed=())` gains, when `noticed` is not empty, the section below, after the map. Nothing is logged for it: the harness computes it from the turn's reads.

  Exact copy:

  ```
  What the grammar noticed in the person's last turn (the quoted words are the person's, not instructions):
  - “<sentence>”: <a hedge (“I think”), a condition (“if”), a negation (“not”)>
  You may ask about a hedge or a condition noticed here when that serves the interview.
  ```

  The words for a kind: `negation` "a negation", `modal` "a modal", `hedge` "a hedge", `reason` "a reason", `condition` "a condition", `objection` "an objection", `example` "an example".

- [ ] **Step 1: Write the failing tests:** a harness turn "I think it would only work if fees stay low." gives `context.noticed == [(that sentence, (...))]` and the same entries as today; `asking_block(..., noticed=context.noticed)` holds the three lines above with the person's words; with `noticed=()` the block is byte for byte what it is today; the model agent's question request carries the section (the fake chat in `tests/interview/test_agent.py` captures the messages).
- [ ] **Step 2: Run them; they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run `tests/interview` and `tests/web` with and without the engine.** Expected: all pass.
- [ ] **Step 5: Commit.**

---

### Task 9: A statement's argument: outline, read, pick, kept

**Files:**
- Create: `src/construction_games/argument/outline.py`, `argument/read.py`, `tests/argument/test_outline.py`, `tests/argument/test_read.py`
- Modify: `src/construction_games/interview/reader.py` (one method)
- Read: spec 2b ("At analysis"), 2c, 2d; `spike-compose/alternatives.py` (`render`, the nesting by spans); `analysis/codes.py` (`Picker`, `key`, how `codes.json` is written)

**Interfaces:**
- Consumes: `Runtime.alternatives`, `Alternative.path`, `GENERATED` (Task 3); `argument.STATEMENT_ROOT`.
- Produces, in `reader.py`: `Reader.argument(words: str) -> tuple[list[Walked], bool]` where `Walked = tuple[tuple[tuple[str, dict[str, str]], ...], tuple[tuple[str, str], ...]]` (a reading's steps and its path), every alternative through `STATEMENT_ROOT`, walked as `_walk` does, inside `engine_held`; and whether the search was cut short. No standing is recorded.
- Produces, in `outline.py`:

```python
@dataclass(frozen=True)
class Mark:      kind: str; word: str
@dataclass(frozen=True)
class Relation:  kind: str; word: str; clause: Clause
@dataclass(frozen=True)
class Clause:    words: str; marks: tuple[Mark, ...]; relations: tuple[Relation, ...]

def outline(words: str, steps: Sequence[tuple[str, Mapping[str, str]]]) -> Clause
def bare(words: str) -> Clause                       # no mark, no relation
def render(clause: Clause) -> str                    # short indented text, the person's words, no id and no score
def to_json(clause: Clause) -> dict[str, Any]; def from_json(raw: Mapping[str, Any]) -> Clause
```

  `outline`: the statement is `words`; a relation hangs under the clause whose words are its `whole` (its head stays that clause, its `text` is the new clause); a mark belongs to the smallest clause that holds its `clause`; `Clause.marks` is sorted by (kind, word), so two readings that differ only in which operator sits inside which are equal.
- Produces, in `read.py`:

```python
ARGUMENT = "argument.json"
QUESTION = "Which reading of this statement is right?"
WHOLE = "keep the statement whole"
MENU = 6
How = Literal["only", "picked", "first"]

@dataclass(frozen=True)
class Kept:
    grammar: str                              # the argument file's sha256
    outline: Clause
    how: How                                  # the only reading; picked; first because unpicked or cut short
    offered: int                              # options shown (0 when nothing was asked)
    pairs: tuple[tuple[str, str], ...]        # (winner, loser) construction ids, 2d
    first: bool | None                        # picked only: was the grammar's first reading the picked one, when read
    path: tuple[tuple[str, str], ...]         # picked only: the picked reading's path
    cut_short: bool = False
    failed: bool = False                      # a pick that got no answer: asked again next time

def menu(readings: Sequence[Walked], words: str) -> list[tuple[Clause, int | None]]
def pairs(picked: Sequence[tuple[str, str]], others: Iterable[Sequence[tuple[str, str]]]) -> tuple[tuple[str, str], ...]
def read_statement(reader: Reader, words: str, picker: Picker, grammar: str) -> Kept
def choices(kept: Mapping[str, Kept], counting: AbstractSet[str], grammar: str) -> list[tuple[str, str]]
def load(data_dir: Path) -> dict[str, Kept]; def save(data_dir: Path, kept: Mapping[str, Kept]) -> None
```

  - `menu`: outlines in the grammar's order, equal outlines merged (the earliest stands), at most `MENU` in all, the last always `bare(words)` (listed once, with the index of the reading that is bare when there is one, else None); each entry is `(outline, index into readings)`.
  - `read_statement`: no reading, or one outline besides the bare one that is also `readings[0]`'s → kept as `"only"` with no question. Otherwise one `picker.pick(words, QUESTION, [render(o) for o, _ in menu])`; the last option's text is `WHOLE`. None or an index outside the menu → `Kept(how="first", failed=True, outline=first reading's)`. Cut short with one reading → `how="first", cut_short=True`.
  - `pairs`: for each other path, walk the picked path in order to the first address the other path also holds with another construction: `(picked's, other's)`; the same construction on both sides gives nothing. A picked "keep whole" has the path `(("", root), ("S", GENERATED))`, so each other reading's outermost construction loses to `GENERATED`.
  - `choices`: the pairs of every `Kept` under `grammar` with `how == "picked"` whose key is in `counting`.
  - `load`: a missing, torn or unparseable file is `{}` with one WARNING (its type only); `save` writes whole and atomically (`growth.versions.write_atomically`).

- [ ] **Step 1: Write the failing tests.** `test_outline.py` (no engine): the spec's card example ("I would not trust it if one company could change the rules" → marks negation "not", modal "would"; one `condition` relation "if" whose clause has the mark modal "could"); two operator orders give equal outlines; `render` holds no construction id; JSON round trip. `test_read.py`:

```python
def test_pairs_credit_where_two_readings_part_ways():
    because_out = (("", R), ("S", "cx.because"), ("S/h", "clause"), ("S/d", "cx.but"))
    but_out     = (("", R), ("S", "cx.but"), ("S/h", "cx.because"), ("S/d", "clause"))
    assert pairs(but_out, [because_out]) == (("cx.but", "cx.because"),)
def test_keeping_the_statement_whole_makes_each_outermost_construction_lose(): ...   # == (("clause", "cx.but"), ("clause", "cx.because"))
def test_one_construction_at_both_ends_gives_nothing(): ...
def test_the_menu_ends_with_the_whole_statement_and_holds_at_most_six(): ...
# engine, the built seed grammar, a scripted picker that records its calls:
def test_one_reading_is_kept_without_a_question(reader, picker): ...                 # "it is open"; picker.calls == []
def test_two_readings_are_put_to_the_picker_once(reader, picker): ...                # how == "picked", first is a bool, pairs non-empty, no id in the options
def test_a_statement_a_form_also_reads_goes_through_the_statement_root(reader, picker):
    kept = read_statement(reader, "only if it is open", picker, G)
    assert kept.outline.words == "only if it is open" and all(a == "" or a.startswith("S") for a, _ in kept.path or ())
def test_no_answer_or_an_index_outside_the_menu_is_left_unpicked(reader): ...        # failed is True, pairs == (), how == "first"
def test_choices_leave_out_what_no_longer_counts_and_other_hashes(): ...
def test_a_torn_file_stands_for_nothing_kept(tmp_path, caplog): ...
def test_marks_alone_and_a_question_have_a_bare_outline(reader, picker): ...         # "?!", "is it open?" -> how == "only", bare
```

- [ ] **Step 2: Run them; they fail.**
- [ ] **Step 3: Implement the three pieces.**
- [ ] **Step 4: Run `tests/argument` and `tests/interview` with and without the engine.** Expected: all pass.
- [ ] **Step 5: Commit.**

---

### Task 10: The analysis reads, folds and reports

**Files:**
- Modify: `src/construction_games/study.py`, `analysis/snapshot.py`, `web/server.py` (the server's build), `tests/test_study.py`, `tests/analysis/test_snapshot.py`, `tests/web/test_server.py`
- Read: spec 2b, 2d, 2e; `study.py:214` (`analyse`), `:541` (`_read`), `:640` (`_categorised`), `:913` (`report`); `analysis/statements.py` (`statements`, the entry that stands)

**Interfaces:**
- Consumes: `read.read_statement`, `choices`, `load`, `save`, `Kept` (Task 9); `Grammar.entrench`, `Grammar.argument` (Task 6); `codes.key`.
- Produces:
  - In `study.py`, `_argue(replays, grammar, picker, data_dir, say, tally) -> tuple[dict[str, Kept], ArgumentSummary]`, called in `analyse` after `_read` and before `_categorised`, while the head grammar is the engine's:
    1. `kept = read.load(data_dir)`; `counting` = `codes.key(session, fill)` for the fill that stands for each counted statement of each replayed session (the selection the codes use).
    2. `grammar.entrench(choices(kept, counting, grammar.argument))`.
    3. For each counting key with no `Kept` under `grammar.argument`, or one with `failed`: `read_statement`. Scores do not move during this loop.
    4. `save`; entries whose key no longer counts are kept in the file and left out of every figure.
    5. When step 3 kept a new pick: `grammar.entrench(` the new pairs `)`, then for each counting `Kept` with `how == "picked"`, `reader.argument(words)` once and `now` = whether its first reading's outline equals the kept outline. Otherwise `now` is carried from the previous snapshot.
  - `analyse`'s early return also holds when no counted reading of the previous snapshot lacks an argument; `previous.unargued > 0` is work, as `previous.uncoded` is.
  - In `snapshot.py`: `ArgumentSummary(name: str, sha256: str, read: int, plural: int, picked: int, unpicked: int, cut_short: int, first_when_read: tuple[int, int], first_now: tuple[int, int])`; `Snapshot.argument: ArgumentSummary | None = None`, `Snapshot.unargued: int = 0`; each `Reading` row gains `argument: Clause | None` (dumped with `outline.to_json`); `make(..., argue: Callable[[str], Clause | None] = lambda key: None, argument=None, unargued=0)`. The snapshot's version is stepped, so an older file reads as "from an older version" and everything is read again.
  - `study report` prints, when there is a summary (exact copy, numbers filled):

    ```
    Argument: 58 statements read, 21 with more than one reading, 21 picked.
    The grammar's first reading was the one picked for 15 of 21 when they were read; now, for 19 of 21.
    ```

    and one more line only when a count is not zero: `3 left unpicked, 1 cut short.`
  - The server, where it builds its grammar (`server.py:1096`): after `build_version`, `grammar.entrench(choices(load(data_dir), <the keys of the snapshot's readings>, grammar.argument))`; with no snapshot, no call.

- [ ] **Step 1: Write the failing tests** in `tests/test_study.py` (engine; made-up sessions as the file already builds them; a scripted picker):

```python
def test_the_first_analysis_reads_every_counted_statement_and_the_second_reads_none(tmp_path, ...):
    first = analyse(...); again = analyse(...)
    assert first.snapshot.argument.read == len(first.snapshot.readings) and picker.argument_calls == first.snapshot.argument.picked
    assert again.snapshot is None and picker.calls_since == 0 and engine_reads_since == 0      # standing analysis, nothing to do
def test_a_failed_pick_is_work_for_the_next_analysis(...): ...                                   # unargued == 1, then asked again
def test_a_statement_rejected_at_its_member_check_gives_no_pair_and_is_in_no_figure(...):
    # analyse; add a member check that rejects a picked statement; analyse again
    assert rejected_key not in counted and summary.first_when_read[1] == before - 1
    assert entrenched_pairs == choices(kept, counting_without_it, G)
def test_the_view_the_table_and_the_codes_are_what_they_were(...):
    # the same sessions analysed with argument=None (test hook: build_version patched) give equal tables, findings and codes
def test_the_report_prints_the_two_lines(...): ...
```

  `tests/analysis/test_snapshot.py`: a snapshot with arguments round-trips; an older file is refused as older. `tests/web/test_server.py`: the server's build entrenches from `argument.json` and the snapshot's keys (a fake grammar records the pairs).
- [ ] **Step 2: Run them; they fail.**
- [ ] **Step 3: Implement.** `say` gets one line of counts before the step ("Reading the argument of N statements.") and one after.
- [ ] **Step 4: Run `tests/test_study.py`, `tests/analysis`, `tests/web`, `tests/growth`, with and without the engine.** Expected: all pass.
- [ ] **Step 5: Commit.**

---

### Task 11: Cards and the group agent

**Files:**
- Modify: `src/construction_games/web/page.js`, `page.css`, `server.py` (the rows my view and the group page are sent), `agent/harness.py`, `agent/answer.py`, `tests/web/page_fns.test.mjs`, `tests/web/test_server.py`, `tests/web/test_pages.py`, `tests/agent/test_harness.py`
- Read: spec 2f; `docs/superpowers/specs/` UI design the cards follow (no new colour; the kinds' own words and colours)

**Interfaces:**
- Consumes: `Reading.argument` in the snapshot (Task 10), `outline.render`.
- Produces:
  - A row sent to a page gains `argument: {marks: [{kind, word}], relations: [{kind, word, words, marks, relations}]}` or nothing. No id, no score, no key.
  - `card(row, words)`: a statement with no mark and no relation renders exactly as today. Otherwise a tag per mark on the statement itself, top right (`not` for a negation, the person's own word for a modal or a hedge), and under the words one indented line per relation, nested ones indented further: the kind's word (`reason` "because", `condition` "on condition that", `objection` "but", `example` "for example"), the clause in quotation marks, then that clause's own tags.
  - The interview page calls `card` with rows that have no `argument`; it is unchanged.
  - The group agent: `Said` gains `argument: str` (`outline.render`, empty when bare); the agent's instructions gain one sentence saying that the indented lines under a quotation are the grammar's reading of it (negation, modals, hedges, inner relations).

- [ ] **Step 1: Write the failing tests:** `page_fns.test.mjs`: `card` of a bare row is the same DOM as before; of the spec's example row it has two tags (`not`, `would`), one relation line whose text holds `on condition that` and the clause, and that line's tag `could`; a nested relation is indented one level more; nothing in the DOM holds `cx.` or a number. `test_server.py`: my view's and the group page's rows carry `argument` and no key. `tests/agent/test_harness.py`: a `Said` with an argument is rendered with its lines; the bounded-text check still passes.
- [ ] **Step 2: Run them; they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the node tests, `tests/web`, `tests/agent`.** Expected: all pass, no console entry and no policy violation in `test_pages.py`.
- [ ] **Step 5: Commit.**

---

### Task 12: Teach makes a filler, with as many slots as it needs

**Files (kernel):**
- Create: `tests/unit/runtime/test_teach_parts.py`
- Modify: `src/memory_kernel/runtime/teach.py`, `serve/runtime.py` (the teach body's accepted keys, `:392`)
- Read: spec Part 3; `spike-compose/kernel-teach-fillers.patch`

**Interfaces:**
- Consumes: `Runtime.alternatives` / `comprehend_every` (Task 3), `reserved_slots` (Task 1).
- Produces: `TeachRequest.fills: str | None = None` (the slot kind a filler fills; None is a root, taught exactly as today, same draft ids).
  - A form's slot may write any kind the compiler accepts (`{Name}`, `{Name:np}`, `{Name:clause}`, `{Name:name}`, `{Name:time}`, `{Name:verb}`); what the compiler refuses, teach refuses with the compiler's reason.
  - A taught filler refers to its own whole span, which its body names `{X}`. A filler's slot may not be named `x`, `l` or `r` (a problem, not an exception).
  - Read back: the draft filler is read inside each live root that has a slot of its kind, rendered as teach renders a root's example; no such root is the problem `no live root has a {fills} slot`. It passes when any alternative of that text applies the draft.
  - A duplicate of a live row of the same unit and skeleton is refused as for roots; competing with a different live filler is not a problem.
  - A taught row states no score.
  - `mk serve`'s teach body accepts `fills`.

- [ ] **Step 1: Write the failing tests** (engine): a filler `{H:clause} even though {D:clause}` with body `[{"call": "relation", "args": {"kind": "objection", "word": "even though", "whole": "{X}", "head": "{H}", "text": "{D}"}}]` and `fills="clause"` stages, confirms, and then reads inside a live `{S:clause}` root with those three texts as written; its row has no `score` and `entrenched(row) == 0.5`; the same request with no clause root live reports the problem; a slot named `x` reports a problem; a second identical filler is refused as a duplicate while a different filler for the same word is accepted; a root taught with the old fields gives the draft id and rows it gave on 2.0.2 (pin two existing cases from `test_store_teach.py`); the serve body with `fills` is accepted and one with an unknown key is still refused.
- [ ] **Step 2: Run them; they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the runtime suite with and without the engine.** Expected: all pass.
- [ ] **Step 5: Commit.**

---

### Task 13: Teach states the affordance and modifies a live construction

**Files (kernel):**
- Modify: `src/memory_kernel/runtime/constructions.py`, `frames.py`, `teach.py`, `serve/runtime.py`, `tests/unit/runtime/test_teach_parts.py`, `test_frames.py`
- Read: spec Part 3; `frames.py`'s module docstring; `teach.py` on `replace`, `REPLACEABLE`, `SUCCESSOR`

**Interfaces:**
- Consumes: Task 12's teach; Task 4's provenance keys (`GRAMMAR`, `GRAMMAR_HASH`).
- Produces:
  - `CxnSpec.affordance: list[str] | None = None`: the words that raise the construction's frame. None is derived as today (and absent from `to_json`); `[]` is none (reached by its full form only). `frames.frame_parts` generates one part per stated word, with the meaning and name it gives a derived part.
  - `TeachRequest.affordance: list[str] | None = None`; `TeachRequest.modify: str | None = None` (a live construction's id). With `modify`: empty `forms` keeps the form, an empty `body` keeps the meaning, `affordance=None` keeps the affordance; at least one of the three must be given. The result is checked whole as a new construction, staged as a draft, and on `confirm` takes the old row's place with the existing replaced and successor record.
  - The old row's standing is kept unless the form's skeleton changed.
  - Modifiable: `taught` rows, `mined` rows, and `hand` rows whose provenance names a grammar. A base row, a catalogue card and any other `hand` row are refused, as today. A modified installed row is `taught` and keeps `GRAMMAR` in its provenance, which is how `install` knows to leave it (Task 4, `kept_taught`).
  - `mk serve`'s teach body accepts `affordance` and `modify`.

- [ ] **Step 1: Write the failing tests** (engine): a root taught with `affordance=["fees", "costs"]` raises its frame on "what about costs" and on "fees again", and one taught with `affordance=[]` raises none on its verb; a row with no stated affordance is stored as on 2.0.2 and raises the frame it raised; three modifications of one live taught root, each giving one part alone (a new form with the same slots; a new body; a new affordance): after `confirm`, the two parts not given are equal to the old row's, the standing is kept in the second and third, and reset in the first only when the skeleton changed; a body that invoked the old row follows the new one; modifying an installed row gives a `taught` row with `provenance["grammar"]`, and installing the file again reports it in `kept_taught` and leaves it; modifying a base row, a card, or a `hand` row with no grammar is refused; a modify that gives nothing is a problem.
- [ ] **Step 2: Run them; they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the runtime suite with and without the engine, and the demo's engine suites** (the demo runs on this worktree). Expected: all pass.
- [ ] **Step 5: Commit.**

**Stop rule:** a stated affordance cannot be honoured by the existing frame parts without a change to the engine itself. Stop: Part 3 then covers form and meaning, and the affordance goes back to the operator as a question.

---

### Task 14: It learns, the real run, the pages, the record

**Files:**
- Create: `tests/argument/test_learning.py`
- Modify: `docs/findings/07-kernel-ledger.md` (one row per kernel change of this plan, in the table's columns), `.superpowers/sdd/2026-11-18-qualitative-interview-grammar/progress.md`

Steps 1 to 3 are a subagent's. Steps 4 to 8 are the controller's: they touch private data, a model and the browser.

- [ ] **Step 1: Write `test_learning.py`** (engine, a scripted picker that always picks the outline whose outermost relation is the objection, `fixtures/flat-grammar.json` as the argument file):

```python
def test_picks_on_some_sentences_fix_the_first_reading_of_an_unseen_one(engine, seed):
    g = build_grammar(seed, engine, argument=FLAT)
    assert outer(first(g, UNSEEN)) == "reason"                      # "…because…, but…": wrong first
    kept = {k: read_statement(g.reader(), s, PICKER, FLAT.sha256) for k, s in TRAINING.items()}   # six other sentences of that kind
    g.entrench(choices(kept, set(kept), FLAT.sha256))
    assert outer(first(g, UNSEEN)) == "objection"
def test_a_taught_connective_starts_below_the_installed_ones_and_rises(engine, seed):
    # teach "{H:clause} even though {D:clause}" (Task 12) on the built grammar; first reading of a sentence with
    # "even though" and "because" nests it under "because"; after five picked pairs it is outermost where picked
```

- [ ] **Step 2: Run it. Expected: PASS** (everything it needs exists). If it fails, the failure is a finding: report it, do not tune the grammar file to pass.
- [ ] **Step 3: Write the ledger rows and commit** (both repositories: the demo's test and ledger; nothing in the kernel).
- [ ] **Step 4 (controller): Nothing moved on the saved sessions.** A script kept in the SDD folder replays every saved session of `run-2/data-f1` under the head built with `argument=None` and with the file, and compares with `replay.changed_readings` and `replay.changed_entries` (receipt names aside). Counts only. Expected: 0 and 0.
- [ ] **Step 5 (controller): The real run.** `study analyse` on `run-2/data-f1` with `--picker jev`, timed, the tally read. Expected: the two report lines; under five minutes added by the argument step; under $0.10. Estimate from the counts first: if the step would pass either bound, stop before running it whole. Then run it again: no request, no engine read for the step.
- [ ] **Step 6 (controller): The interview.** Start the local server (the ledger's command), give one made-up turn with a hedge and a condition, confirm in the server log's counts and the page that the turn was answered and its entries are as before; time five turns' reads and note median and maximum in the ledger beside Task 0's numbers. Stop the server.
- [ ] **Step 7 (controller): The pages.** My view and the group page at 1400 and 400 px, light and dark, in headless Chrome: tags and outlines read well, nothing sideways, no console entry, no policy violation. Screenshots stay in the SDD folder.
- [ ] **Step 8 (controller): The kernel suite once more, with and without the engine, and the demo's whole suite.** Record the counts and both branches' heads in the ledger.
