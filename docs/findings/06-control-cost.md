# 06: Control cost, old crew pipeline against the construction path

## NOT YET MEASURED — prepared for the green light

### Limits on the comparison

1. **Different worlds.** The old path reads the Bonfires knowledge-graph world; the construction path reads the engine's
   fixture world. They match on action type and seed, not on entities.
2. **The construction column is a lower bound.** It is the Day-1 path: UUID arguments, no comprehension step. Its zero is a
   lower bound on the design's final system, which adds one comprehension call per turn. TAKE is not like for like either:
   the old path does a free-text pickup only if `player_id` and `location_uuid` are passed; the construction path moves
   the item by UUID (`transfer_item`, `cxn/definitions.py` `TAKE_CXN`) once its selection restrictions and guards
   (`item_carryable`, `same_room`, `capacity_ok`) pass, and writes nothing when one fails (the executor raises in phase 1,
   before any write: `cxn/executor.py:174-201`, `:207-287`). It takes no free text.
3. **The per-action call cap is best-effort, and it is not a spend limit.** The recorder counts a chat request only when
   it completes, so requests in flight together can pass the gate together (the art thread is started, then the memory
   step runs beside it: `round_controller.py:502-514`). Calls through a client that is not httpx are neither seen nor capped. Art-thread calls
   made after the 300 s join timeout fall outside every action's window. The smoke action's requests are extra spend
   outside `measurements`. **The only hard spend limit is a credit limit set on the provider key.**

The script prints these in `--plan` and writes them first into `cost.json` `notes`, whether the run is measured or ends
at the smoke test. A smoke MOVE that records zero chat calls is reported with one more sentence, in the status message
and in `reasons`: zero is not proof that the old pipeline cannot run, because calls made through a client other than
httpx would not be seen; check the provider's request log for the smoke action.

No request was made to produce this note. Everything below comes from reading code at memento-mori commit `359655c`
(checkout on branch `ui/typewriter-kg-map`; the work tree has six uncommitted entries: `AGENTS.md`, `CLAUDE.md`,
`client/app.js`, `engine/data/narration_cooldowns.json`, `engine/tests/state/test_kg_projection.py`, one untracked plan; none is
in a module traced here). No engine or service was started, no API key was used, and the old pipeline was not run. Line
numbers are in `engine/src/memento/` unless a path says otherwise. Statements about what a run will do are marked
**inferred**; statements about what the code says are not.

The measurement is ready in `scripts/measure_control_cost.py` (`--plan` prints it; a real run needs
`--i-have-the-green-light`). `results/control/cost.json` does not exist.

## 1. Static LLM-call count

### What counts as one call

Every old-path site is a CrewAI `crew.kickoff()` or one direct `LLM.call`. A crew makes **at least one request per task**,
and an agent that holds tools makes **one more request for every tool round** (its answer after each tool result). The
tables count one request per task and no tool rounds: that is the floor. Tool rounds only add, and their number is not
bounded by the code (inferred: CrewAI's per-agent iteration cap applies, not read here).

### Where the old path starts

`RoundController._run_inner` (`round_controller.py:473`). The sites, in order:

| # | Site (file:line) | Crew / flow | LLM requests (floor) | When |
|---|---|---|---|---|
| 1 | `round_controller.py:296` `gather_context` | `make_context_crew`, 1 task, tools `search_world`, `get_entity`, `get_neighbors` (`crews/context/crew.py`) | 1 + tool rounds; the task prompt asks for 4 lookups, so tool rounds are likely (inferred) | always |
| 2 | `round_controller.py:304` `plausibility_check` | direct `LLM.call` | 1 | always |
| 2a | `round_controller.py:431` `narrate(mode="rejection")` | `make_narration_crew`, 2 tasks (`crews/narrative/narration/crew.py:84-87`) | 2 | only if the model answers "no": the turn then ends (`:479-483`), total 4 |
| 3 | `flows/event_detection.py:24` `classify` | `make_classification_crew`, 1 task, no tools | 1 | always on the accepted path |
| 4 | `flows/event_detection.py:34` | combat detector, 1 task, no tools | 1 | if the classifier returns `combat` |
| 5 | `flows/event_detection.py:37` | inventory detector, 2 tasks, 2 agents (`crews/event_detection/inventory/crew.py:75-78`) | 2 | if `inventory` |
| 6 | `flows/event_detection.py:40`, `:45` | quest detector, world-change detector, 1 task each | 1 each | if `quest` / `world_change` |
| 7 | `flows/event_detection.py:49` | `make_event_merge_crew`, 1 task | 1 | if any detector above fired |
| 8 | `flows/combat.py:37` | `make_combat_assessment_crew`, 1 task, tools | 1 + tool rounds | if `combat` (via `round_controller.py:338`) |
| 9 | `flows/combat.py:64` | attack resolution, 3 tasks, 3 agents (`crews/combat/attack/crew.py:108-111`); or ability resolution, 1 task | 3, or 1 | `combat`; the ability branch is taken when the assessment text contains "ability" or "spell" (`flows/combat.py:43-44`) |
| 10 | `flows/combat.py:75` | `make_consequence_crew`, 1 task, tools | 1 + tool rounds | `combat` |
| 11 | `flows/combat.py:90` → `flows/permadeath.py:27` | permadeath crew, 2 tasks (`crews/combat/permadeath/crew.py:83-86`) | 2 | `combat` and the consequence text contains "dead", "killed" or "slain" (`flows/combat.py:78`); a substring test, so "not dead" also triggers it |
| 12 | `round_controller.py:349` → `flows/quest.py:27,34,44` | quest flow | 3 | `quest` |
| 13 | `round_controller.py:372` | reputation crew, 1 task | 1 | `social` |
| 14 | `round_controller.py:431` `narrate(mode="action")` | narration, 2 tasks | 2 | if the 30 s per-location cooldown has passed (`:54-57`, `:492`); else `narrative=""` and rows 15-16 do not run |
| 15 | `round_controller.py:445` → `flows/episodic_memory.py:32` | memory consolidation, 1 task | 1 | if a narrative was produced (`:513`). `npc_memories` (`:68`) loops over `state.npcs`, which the controller never sets, so 0 |
| 16 | `round_controller.py:609` `request_art` (daemon thread started at `:503-510`) | scene art crew, 4 tasks (`crews/ascii_art/crew.py:200`) | 4 | if a narrative was produced and the location's art is not already cached in the KG. With `location_uuid=""` (the default) the cache check is skipped, so art is always generated |

`_resolve_inventory` (`round_controller.py:380`) makes no LLM call: it matches item names in the action text against the
room manifest and calls `pickup`. It does nothing unless the action dict carries `player_id` and the controller has a
`location_uuid` (`:385`); `matrix_listener` passes neither on this code path, so a TAKE through the old path only
changes state if the harness supplies them. `await_npc_responses` (`:263`) makes no LLM call but sleeps `npc_wait` = 15 s when
an NPC agent is registered at the location.

### Per action type (floor, expected classification)

The classifier is told to be inclusive (`crews/event_detection/classification/crew.py:21-24`), so it may flag more
categories than the expected one; each extra category adds its row. These counts assume the expected one only.

| Action | Always | If narration fires (+2 narration, +1 memory) | If scene art also fires (+4) | Permadeath (+2) | Range |
|---|---|---|---|---|---|
| MOVE | context 1 + plausibility 1 + classification 1 = **3**. `movement` has no detector in `dispatch_detectors`, so no merge | 6 | 10 | n/a | **3–10** |
| ATTACK | 3 + combat detector 1 + merge 1 + assessment 1 + attack resolution 3 + consequence 1 = **10** (**8** on the ability branch) | 13 | 17 | 19 | **8–19** |
| TAKE | 3 + inventory detector 2 + merge 1 = **6** | 9 | 13 | n/a | **6–13** |

A plausibility rejection ends any of them at **4** calls. Add tool rounds (rows 1, 8, 10 and the detectors with tools) on
top of every figure above.

### Against the design document's 8–12

The claim is in `docs/superpowers/specs/2026-06-19-mm-construction-control-system-design.md` §1.1 (lines 21-29: "A single
MOVE or ATTACK ... can cost **8–12 LLM calls** before narration") and again as a total in the §1.2 table (line 44:
"MOVE/ATTACK/TAKE ... 8–12"). §2.2 and §7.3 restate the zero; §7.3 (line 754) says the construction tools are additive and
the legacy path stays as the fallback.

**The code can neither confirm nor contradict 8–12 without running; read statically it disagrees with the document in
three places.**

1. The count is conditional, not a constant. It moves with the narration cooldown, the art cache, the classifier's output,
   the plausibility answer and the permadeath substring test, so no single range is the old pipeline's cost.
2. MOVE, before narration (the document's own scope), is 3 requests at the floor, not 8–12. It reaches 8–12 only through
   tool rounds in the context crew (inferred), or by counting narration, memory and art, which the document excludes.
3. ATTACK at the floor is already 10 before narration, inside the range, and 13–17 with narration and art, above it. The
   document's own line 24 says combat is "3 LLM calls", and its §1.2 table says "assessment + resolution = 2"; the code has
   assessment 1 + resolution 3 + consequence 1 = 5, because the attack crew has three tasks.

What a run decides: the mean and range of calls per action, with tool rounds included, with narration firing (the script
clears the cooldown before each action, see section 3).

### The construction path

`TurnRouter` is not on the Day-1 path; the document says Day-1 agents call `mm_move`, `mm_attack`, `mm_take` with UUIDs
(§7.3, line 756). The path is `gateway/src/gateway/cxn_tools.py` → `EffectExecutor.execute` (`cxn/executor.py:174`).

* **Executor.** Its docstring (lines 1-17) says "NO LLM / NO NLP / NO RNG"; the file imports no model client. Its phases
  are guard checks, `arithmetic.py` damage, repository writes, then `_phase3_memory_and_chain` (`:476`), which calls
  `MemoryClient.ingest_episode`. With the real `KernelMemoryClient` that is one HTTP POST to the graph-memory service's
  `kernel/index` (`memory/kernel_client.py`); with `CapturingMemoryClient` (what the vertical-slice test uses) it is
  an in-process list append. **Expected: 0 chat calls**, from the code; the run checks it. What the graph-memory service
  does behind `kernel/index` (it may call a model) is outside this repo and cannot be seen from the engine's client.
* **Comprehension.** `TurnRouter.handle` (`cxn/turn_router.py:144`) calls `ComprehensionClient.comprehend` first.
  `HttpComprehensionClient` (`cxn/kernel_client.py`) POSTs to `kernel/comprehend`; `NullComprehensionClient` returns
  no-match without a request. The route belongs to the graph-memory service, which the design document says "does not
  exist yet" at Day 1 (§2, line 114, pointing to §5). So whether comprehension makes an LLM call is not answerable from this repo: the
  engine side makes one HTTP request and no chat request, and the document's "one comprehension call" for Milestone 2 is
  a claim about the service. The script counts `kernel/comprehend` requests separately (`comprehension_requests`) but
  does not drive `TurnRouter`, because no kernel service is available; the construction column is the Day-1 UUID path.
* **No fallback to the old pipeline in the code.** `turn_router.py` never imports `RoundController`; on a miss it returns a
  `clarify` outcome. The "fork to `RoundController.run()`" in §7.3 is not implemented at this commit.

## 2. Does the old pipeline look runnable?

**Probably importable, not reachable from the engine, and dependent on a backend its own design document calls archived.
It was not run.**

* **Entry point.** None in live code. `matrix_listener.py` still defines `_run_turn`/`_run_batch_turn` (lines 148, 174),
  which build a `RoundController`, but nothing calls them (grep over `engine/` and `gateway/`). `_on_action` (line 127-145)
  says "The engine agent now handles mechanics via agent messaging, so we no longer run RoundController here"
  (commit `f2824de`, 2026-04-07: "agent-driven game loop — engine agent + room narrator replace crew-based
  RoundController"). The only other caller is `flows/run_turn.py` ("for manual testing"). The measurement therefore builds
  `RoundController(...)` directly, as `run_turn.py` does, rather than driving the engine. `engine/tests` has no test of it.
* **Imports.** A static walk of `memento.round_controller`'s imports (66 internal modules) finds every module present; no
  dead import. External packages needed: `crewai`, `bonfires`, `nio`, `pydantic`, `requests`, `web3`, `tracery`, `yaml`
  (`engine/pyproject.toml` pins `crewai>=0.100,<1.0`, `bonfires>=0.4.0,<1.0`). The interpreter on this machine has crewai 0.203.2, litellm
  1.74.9, bonfires 0.4.0. Importing was not tried.
* **Services and credentials (from `example.env`, `start.sh`, `tools/kg.py`, `bonfires_client.py`).**
  * `OPENROUTER_API_KEY` for the model calls.
  * The Bonfires knowledge graph: `tools/kg.py` and `bonfires_client.py` call the Bonfires SDK (`client.kg.search`,
    `get_entity`, `update_entity`, `create_entity`) for context, assessment, detectors, narration and art caching.
    `example.env` points `BONFIRE_BASE_URL` at the hosted `https://tnt-v2.api.bonfires.ai`, with `BONFIRE_API_KEY`,
    `BONFIRE_ID`, `BONFIRE_AGENT_ID`; `start.sh` also supports a local Delve backend on :8000. This is the
    "Graphiti-on-Neo4j fronted by the Delve HTTP API" stack that §1.1 of the design document says "is being **archived**".
    **The old path still depends on it for every crew that has a KG tool**, and the world it reads (locations, NPCs,
    items by name) must already exist in that graph. Whether the hosted service is still up, and the world is seeded, is
    unknown from here.
  * `await_npc_responses` constructs the NPC `AgentController` (`agent_controller.py:54`), which reads Matrix and gateway
    env (`MATRIX_HOMESERVER`, `MEMENTO_GATEWAY_URL`, `DELVE_URL` at `:494`). With no NPC registered it returns at once.
  * IPFS (`PINATA_JWT`) and chain are optional: `pin_json` failure is logged, not raised (`flows/episodic_memory.py:55-58`).
  * No Matrix client is needed: `emit_phase` returns early without one (`round_controller.py:229-235`).
* **Signs of breakage or disconnection.** The file header says LEGACY, "retained as fallback" (`round_controller.py:1-2`);
  the controller is unreachable from the Matrix listener; `run()` swallows every exception and returns `("", state)` with
  `"round_failed"` in `subsystem_warnings` (`:457-471`), so a dead KG would look like a quick, empty round, not a crash.
  The script detects exactly that on the first (smoke) MOVE.
* **Uncertainty.** I could not tell from the code whether a turn completes, only that nothing statically prevents it.
  Step 1 of the brief (one MOVE) is the first thing the real run does.
* **What must exist before the run (from the points above).** The knowledge-graph backend the old path reads, up and
  seeded with the world it names; a location, its UUID, a player and its UUID chosen from that graph (the script's
  `--old-*` flags); the Bonfires credentials and `OPENROUTER_API_KEY`; an interpreter with the engine's dependencies.
  **Inferred:** unless the backend is brought up and seeded first, the likeliest result of the smoke MOVE is
  `old_pipeline_not_runnable`, and the measurement moves to the fallback of section 4.

## 3. Measurement protocol for after the green light

**Actions.** 30: ten MOVE, ten ATTACK, ten TAKE, built by `build_plan(seed=6)` (utterance variants cycled, order shuffled by
the seed). The same list is sent to both paths.

**World.** One seeded world: Kael, a goblin (hp 9, armor 2), an iron sword (damage 8), a tattered scroll, two rooms
(the worked example of design §4.2, from the engine's own test fixtures). On the construction path it is rebuilt fresh for
every action (an ATTACK kills the goblin, a TAKE removes the scroll), so each action starts from the same state. **The old
path cannot read that world**: it reads the Bonfires knowledge graph. Defaults (`The Bleeding Lantern`, `Kael`, from
`flows/run_turn.py`) must be replaced with a location, player and UUIDs that exist in the graph that will be used
(`--old-location`, `--old-location-uuid`, `--old-player`, `--old-player-id`). The two worlds therefore match in action
type and fixed seed, not in entities; the note and the paper must say so.

**Per action, both paths.**

* LLM calls: the number of requests through httpx's sync and async transports whose URL path ends `/chat/completions`
  inside the action's window (`record_requests`, the same hook as `guards.no_chat_calls`, without blocking).
* Input and output tokens: `usage.prompt_tokens` and `usage.completion_tokens` of each JSON response, summed. A streamed
  response is counted as a call with no usage and listed in `calls_without_usage`; tokens are never estimated.
* Wall seconds: `time.perf_counter` from before the action to after it, including the old path's art thread (joined).

**Old path (`run_old_action`).** `RoundController(...).run()` in-process, with `npc_wait=0` (so the 15 s NPC sleep does not
inflate wall time), the module's narration cooldown cleared before each action (so narration and memory fire on every
accepted action, and scene art whenever the location's art is not cached; without this, actions inside 30 s of each other
at one location skip them), and `player_id`/`location_uuid` supplied (else a TAKE never reaches `pickup`, and with no
`location_uuid` the art cache check is skipped, so art fires on every action). A per-action cap of 60 chat calls is meant
to stop a runaway tool loop; it is best-effort (limit 3 above). The first MOVE is a smoke test (`run_smoke`) in its own
capped window: if it ends with `round_failed` or zero calls, the run stops, writes `status: old_pipeline_not_runnable`
with its `reasons` (zero calls carries the caveat that calls outside httpx are not seen) and the limits in `notes`, and
exits 4 (brief step 3).

**Construction path (`run_construction_action`).** The real `EffectExecutor` on `InMemoryStateRepository`, with
`CapturingMemoryClient` and `NoopChainMirror`, UUID bindings from the fixtures (as `tests/integration/test_vertical_slice.py`).
No comprehension and no kernel service: calls expected 0, and the figure is recorded, not assumed. Wall time is the
`execute` call only (microseconds to milliseconds); it excludes network I/O the production path adds (`kernel/index`).

**Output.** `results/control/cost.json`: `commit`, `models`, `seed`, and for each path and each kind `n`, then `mean`, `min`,
`max` of calls, input tokens, output tokens, wall seconds; plus the smoke MOVE's row, the 60 raw rows and the notes above
(every string at most 200 characters, the most `guards.benchmark_data_in` lets a file under `results/` hold). The model is read
from `defaults.yaml` at the checkout: `openrouter/google/gemini-2.5-flash` is the default and the target of every override.

**The checkout is never written.** The script sets `sys.dont_write_bytecode`, fingerprints the tree (path, size, mtime) before
and after, and voids the run if it changed.

**Cost.**

| Item | Estimate | Basis |
|---|---|---|
| Model | `openrouter/google/gemini-2.5-flash` | `config/defaults.yaml`; every crew resolves to it via `config/models.yaml` |
| Old-path chat calls, 30 actions | **260–420** before tool rounds: ten each of 6–10, 11–19, 9–13 | section 1's table: under the protocol narration (+2) and memory (+1) fire on every accepted action, so each floor is the "If narration fires" column (ATTACK on its ability branch, 8 + 3); the highs are the code's |
| Smoke MOVE (outside the measurements) | **6–10** before tool rounds | the same, one MOVE |
| Construction-path chat calls | 0 | executor code |
| Tokens per call | **unknown** | prompt sizes depend on KG results and on tool-loop history re-sent each round; not fixed by the code |
| Dollars | **unknown** | needs tokens and the provider's current price, which is not in the repo; cost = Σ calls × (input tokens × input price + output tokens × output price) |

Neither bound is hard. **Floor:** 260 (266 with the smoke MOVE) assumes every action is accepted and classified as
expected; a plausibility rejection ends an action at 4 calls (`round_controller.py:479-483`; the rejection narration is not
gated by the cooldown), so a run with rejections can cost less, and an inclusive classifier or tool rounds cost more.
**Ceiling:** there is no hard ceiling in calls. The script's cap would stop each of its 31 windows (the smoke MOVE and the
30 actions) at 60 chat calls, 1,860 in all, if it held; it is best-effort for the reasons in limit 3 (concurrent requests
counted only when they complete, clients other than httpx, art-thread calls after the join timeout). **The only hard spend
limit is a credit limit set on the provider key.** The cap to set there is the team's to agree.

## 4. Fallback (brief step 3)

If the old pipeline cannot run (knowledge graph gone or unseeded, credentials missing, the first MOVE ends `round_failed`),
the comparison is not made against it. The measurement moves to sub-plan A as **office verbs through plain tool calling
against the construction path** (spec 4.2): the same kind of actions, an LLM agent choosing a tool call per action instead
of the crew chain, counted with the same recorder. The script writes `status: old_pipeline_not_runnable` and does not
fabricate an old-path row.

## 5. What is untested

`--plan`, the refusal, the plan, the estimate, the summary, the call counter, the httpx-level recorder on both its sync
and its async hook (each with a canned transport, including the call cap), and `run_measurement`'s two outcomes (with
the action runners, the smoke step and the tree fingerprint replaced: the limits lead `notes` and reach the written file,
which passes the benchmark guard) are covered by `tests/test_measure_control_cost.py`, offline. **Untested against the
live engine**:

* `run_old_action` and `run_construction_action`: the import paths (`memento.round_controller`, `memento.cxn.*`,
  `memento.state.in_memory`), the fixtures loaded by path from the engine's `tests/fixtures.py`, the seeding calls, the
  `RoundController` keyword arguments, and clearing `round_controller._last_narration` were taken from reading, never executed.
* That litellm's OpenRouter route goes through httpx. litellm 1.74.9 with the `openai` SDK does; if a code path uses a
  different client (aiohttp, `requests`) its calls are invisible to the recorder and the old-path count will be too low. The
  smoke action should be cross-checked against OpenRouter's own request log.
* Whether `usage` is present in every response (OpenRouter returns it on non-streamed chat completions; streamed ones
  are listed under `calls_without_usage`).
* Joining the art thread (any non-main thread started during the action is joined, with a 300 s timeout).
* The tree fingerprint on a real checkout (the work tree is already dirty; it compares before against after, not against git).
* The static counts themselves: they are reading, and tool rounds are not in them.
