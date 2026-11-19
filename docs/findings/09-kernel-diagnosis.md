Made on 2026-11-19 against memory-kernel 2.0.1 (the demo's pinned `.venv`; source read in the worktree `mk-oss-2-0-2`, which is 2.0.1 plus the two K1 commits), and copied here unchanged from the git-ignored task workspace.
# Kernel diagnosis: six places the interview demo works around the kernel

Date: 2026-11-19. Scope: root causes only. No kernel or demo file was changed.

## How this was done

- **Kernel source read:** the worktree `/home/at0x/Vaults/Bonfires/mk-oss-2-0-2`, branch `fix/2.0.2-interview-runtime`.
  This is release 2.0.1 plus the two K1 commits `99a01271` and `92b2ba3e`. File:line references below are into
  `src/memory_kernel/` of that worktree.
- **Kernel the probes ran on:** the demo's pinned 2.0.1 in `.venv`, unless a probe says otherwise.
  - `diff -rq` of `runtime/` shows that the only file differing between the two kernels is `constructions.py`, which
    holds the K1 fix: an extra reading for one-word fillers.
  - So every probe result below holds on both kernels, except where a one-word filler is involved. Only p5a involves
    one, and it was run on both kernels.
- **Probe scripts:** in `/tmp/claude-1000/-home-at0x-Vaults-Bonfires/be8e7234-6f42-4cf6-b83e-3c37574fd5f6/scratchpad/kernel-diagnosis/`.
  - Each script has an `.out` file beside it.
  - The scratchpad is volatile, so the inputs and outputs that matter are quoted here.
- **Probe setup:**
  - Engine: one FCG Go engine at a time, on port 9771 only. Each probe checked that 9771 was free before it started
    and after it finished.
  - Runtimes: in-memory stores (`InProcessWriter`, `NoGraph`) with `record_standing=False`.
  - Catalogue: the tools `hold(about, text)`, `ground(about, text)` and `reply_to(value, text)`.
  - Parser: spaCy `en_core_web_sm` (`MK_TURN_SPACY_MODEL`), as in the demo's tests.
- **What depends on the spaCy model:** K9, and anything that depends on whether a word is tagged as a verb. Each such
  place says so.

## The verdicts in brief

- **K3, final `.` / `!`:** a defect. Found alongside it, **K3b**: the kernel's own `" ?"` retry lands in a trailing
  slot. One change to `api.py` fixes both.
- **K4, later tool steps:** intended, and the demo is misusing it. No kernel change.
- **K5, one engine, one grammar:** intended. No kernel change; one runtime suffices.
- **Yes / no replies:** work for a bare reply. A reply followed by a clause is a design limit.
- **K9 (with K1, K7), lexical fillers:** a design limit. One change to `constructions.py` would close most of it.
- **K2/K8, clause slots:** a design limit that needs the owner's decision.

The summary table and the recommended order of work are at the end of this report.

---

## 1. K3: final punctuation

### Mechanism

- **Where the mark comes from: the normaliser, not the compiler.**
  - `normalise()` (`runtime/normalise.py:172-194`) writes every spaCy token, the final mark included, as its own
    token. It then wraps the text in the sentinels `⟦ … ⟧` (`normalise.py:175`, `:192`). Tokens are joined by single
    spaces.
  - So "onboarding is too slow." becomes `⟦ onboarding be too slow . ⟧`, with the mark's POS `PUNCT`.
  - The sentinels exist so that a root can anchor an edge (docstring, `normalise.py:16-19`).
- **What a taught root's pattern looks like.** A root's anchors are its literals, with a sentinel on each edge
  (`constructions.py:750`, `_anchors` `:673-702`). `{X} is too slow` compiles to two sequences, `"⟦ "` and
  `" be too slow ⟧"`. Nothing in that pattern can match the ` . ` before `⟧`.
- **What happens with a trailing slot.** `{X} is too slow because of {Y}` compiles to `"⟦ "`,
  `" be too slow because of "` and `" ⟧"`. The slot spans everything up to `⟧`, the mark included.
  - `np-the`'s `.{1,200}` consumes `the docs .`.
  - The NP cut returns the surface of every covered token (`normalise.py:89-105`), so the value is `docs.`.
- **How the kernel copes with a final mark today.** There are three places, none of them for taught roots:
  1. **Base data, one row per mark.** `reply.yes.period`, `reply.yes.exclaim`, `reply.no.period` and
     `reply.no.exclaim` (`data/runtime-grammar/en/base.json:28-31`) were added in commit `a507d71f` ("Reply roots
     with a final mark"). The question roots write `?` into their form.
  2. **The retry mark.** A turn with no final mark that draws no root is read again with `" ?"` appended
     (`api.py:61-62`, `:185`, `:712-716`). The kernel assumes a question's `?` belongs to the root.
  3. **Compositions.** A follow-up fragment drops its final marks before it is rendered into an open frame
     (`api.py:645-647`, `_without_final_mark` `:1138-1152`). The kernel's own test states the principle:
     `tests/unit/runtime/test_frames.py:612`, "the answer's final mark is the turn's, not the slot's: it never lands
     mid-sentence in the rendering".
- **The intended place where marks are absorbed is `api.py`.** Today it absorbs them on the composition path only.

**Probe p1_final_mark.py:**

| input | result |
|---|---|
| `onboarding is too slow` | `needs_tools`, `hold(onboarding, "too slow")` |
| `onboarding is too slow.` / `!` | `unread`: no construction read the turn |
| `onboarding is too slow because of the docs.` | `ground(onboarding, "docs.")` |
| `…the docs!` | `ground(onboarding, "docs!")` |
| `yes` / `Yes.` / `no!` | the reply rows (`reply.yes`, `reply.yes.period`, `reply.no.exclaim`) |
| `yes!!`, `Yes...` | `unread`: the base data's enumeration does not cover them either |

**K3b, found during the probes (p8_retry_mark.py).** `onboarding is too slow because` has no reason. The turn draws no
root and has no final mark, so the kernel retries it with `" ?"`. The trailing slot then takes `?` as its whole text.

| input | normalised | result |
|---|---|---|
| `onboarding is too slow because` | `⟦ onboarding be too slow because ? ⟧`, `retried: true` | `needs_tools`, `ground(onboarding, "?")` |
| `onboarding is too slow because.` | | `ground(onboarding, ".")` |

The demo's reader would accept both: it strips the `.` and then plans the retried text, and `"?"` is a non-empty
string. So the interview records the reason `?`. This hazard is live today.

### Verdict

**Defect.**
- The swallowed mark (and K3b) breaks a principle the kernel states and tests on its other path
  (`test_frames.py:612`).
- The unread case is a gap. The base data needed one row per mark for replies (`a507d71f`), and taught roots get
  nothing equivalent. Teach gives a form exactly the literals written.

### The smallest sound kernel change

**Recommended: A, in `runtime/api.py`, `Runtime._read` (`:698-726`).**
- One file. No public signature change. Roughly 35 lines and about 6 tests.
- **The principle, which covers K3 and K3b:** a final mark belongs to the sentence or to a root's literal, never to a
  slot. This applies both to a mark the speaker wrote and to the `" ?"` the retry appends.
- **Rule 1, no slot takes a final mark.** No reading is accepted in which a slot's span (`Reading.slots`) reaches into
  the turn's final-mark tokens.
- **Rule 2, read once more without the marks.** When the as-written reading is refused by rule 1, or draws no complete
  root, read *stripped*: the text without its final marks (reuse `_without_final_mark`).
  - Do this only when the run of final marks holds no `?`. A `?` stays meaning-bearing: questions are roots ending in
    `?`.
  - Use the stripped reading when it is complete and passes rule 1 itself. Its spans are the stripped text's, and
    `turn.text` stays as written. The composition path already works this way (`api.py:40-46`).
- **Rule 3, K3b.** Accept the `" ?"` retry only when it passes rule 1: the appended `?` must be consumed by a root's
  literal. A retry that only feeds a slot is dropped.
- **Where it applies:** only to the turn's own read (the `retry_mark=True` path). `_slot_frames` and the composition
  reads also go through `_read`, and they stay as they are.
- **Worked case:** "onboarding is too slow because." reads as written with `Y = "."`. Rule 1 refuses that reading.
  The stripped read "onboarding is too slow because" draws no complete root, and its retry puts `?` alone in the slot,
  which rule 3 drops. The turn is unread, which is correct.
- **What it covers:** any run of `.`/`!`, including `...` and `!!`. A form that teaches a literal mark (`yes.`, or a
  taught `{X} is done.`) still reads first as written. It also covers the replies `yes!!` and `Yes...`.
- **Effect on other users:**
  - Every bonfire: turns ending in `.`/`!` that were unread may now read through a root (they become `needs_tools` or
    `answered` instead of falling to the agent).
  - A trailing-slot value loses its final mark.
  - Each such turn costs one extra engine read.
  - The base `reply.*.period` / `.exclaim` rows become redundant but harmless.
  - Tests to re-run: `test_frames.py:373` (the reply rows; they still pass, since they read as written first),
    `test_plan_api.py:166` (the retry mark), and the composition tests.

**Alternative: B, in `runtime/constructions.py`.**
- For a non-base root, compile two more alternates whose last anchor is `… . ⟧` and `… ! ⟧`.
- **Probe p7_followups.py (3)**, with the alternates hand-built as `<id>#v0..#v2` and loaded in that order:
  - `.` and `!` read through `#v1` and `#v2`;
  - the trailing slot then holds `the docs`, not `the docs .`;
  - `…the docs...` still falls to `#v0` and is swallowed.
- **Costs:**
  - It triples every taught root. The engine's latency grows with the number of constructions (`lexicon.py`
  docstring).
  - It covers only the marks enumerated.
  - It must exclude base roots, or `test_base_roots_and_fillers_have_no_alternates` breaks and the `reply.*` rows
    get duplicated.
- B is second best.

### What the demo would then do

- **With A:** delete `reader._strip_final_mark` and its `*_still_needed` test. The reader's `?` rule (a question is
  never planned) is the demo's own choice and stays.
- **Today, with no kernel change:** teach each form with its mark variants as extra forms of one request, for example
  `["{X} is too slow", "{X} is too slow.", "{X} is too slow!"]`.
  - p1 shows this is accepted, with three specs and no competition problem.
  - It reads `.` and `!`. In the trailing-slot form the variant with the mark wins: it has more literal characters,
    so it loads later (`constructions.py:270-283`). The value is then `docs`.
  - It does not cover `...`, and the grammar grows threefold.
- **K3b is open for the demo either way** until the kernel change lands. A demo-side guard would refuse an effect
  whose text is only marks.

### Confidence

High on the mechanism and on both symptoms (probed). Option A is not probed as code, but its parts are: the stripped
text reads (p1), and a slot's span is visible in `Reading.slots` (p7). Option B is probed with hand-built alternates.

---

## 2. K4: arguments of later tool steps

### Mechanism

- **The executor suspends at the first tool step whose inputs are bound.** The module docstring (`executor.py:1-7`)
  says so: "The kernel never executes a tool… The agent runtime runs the tool and calls `execute` again with
  `resumed`". `seq` order is "a contract: the first unresolved step of a procedure blocks every later step of it"
  (`executor.py:9-11`).
- **`execute` returns at most one pending step.** It builds exactly one `ToolStep` and breaks (`executor.py:823-838`).
- **`TurnPlan.tool_steps` is that pending step only** (`api.py:796`). `Runtime.resume` (`api.py:843-893`) replays the
  program with the results so far and moves to the next step.
- **This was intended from the start.** The executor's first commit is `ab6a2197`, "executor — value predicates, tool
  steps suspend and resume".
- **Why the kernel cannot list every step's arguments up front:** a later step may read an earlier tool's result.

**Probe p2_later_steps.py.** The form is `{X} is too slow because of {Y}`, with the two-step body
`hold(about={X}, text="too slow")`, `ground(about={X}, text={Y})`.

| case | result |
|---|---|
| plan | `needs_tools`, `tool_steps` = `[hold(onboarding, "too slow")]` only. `program` holds both tool ops. |
| plan, then resume each pending step as `{"verdict": "committed", "value": None}` | steps `hold(onboarding, "too slow")`, then `ground(onboarding, "docs")`, final status `answered`, 2 resumes |
| the same loop: environment | a `NoGraph` reader and no memory ops; nothing is written (standing unchanged) |
| a body whose 2nd step reads the 1st step's result (`"it"`) | the 2nd step's argument is `None` until the 1st step's result is given. It is unknowable at plan time. |
| `plan(committed=[…])` | resolves a step only when the caller already knows its exact arguments, so it does not help here |

### Verdict

**Intended, and the demo is misusing it.** Step at a time is the design. Asking for every step up front reimplements
the executor outside the kernel. The shim's test (`test_later_step_arguments_still_needed`) can never fail: the kernel
will always list one pending step.

### The smallest sound kernel change

**None.** A "list every step" call would be wrong in general, because of dependent steps. The supported way is
already public: `plan`, then `resume`.

### What the demo would then do

- **Replace `Reader._calls` and `Reader._tool_order` with a loop:**
  - plan;
  - while the status is `needs_tools`, record the pending step's tool and arguments, then resume it as `committed`
    (value `None`);
  - the read counts when the plan ends `answered`.
- **What the loop needs:**
  - no memory backend: the demo's forms have no memory ops;
  - no engine: `resume` never touches the engine (`api.py:91-94`), so it needs no `reading_with`;
  - no extra writes: `record_standing=False` already stops standing writes.
- **What the loop gives the demo:**
  - it handles `distribute`, which `_calls` refuses today;
  - a step whose argument is an earlier result comes back as `None`, and stays unread under the demo's own rules, as
    it is today.
- **What goes:** the K4 shim and its test.
- **What stays demo-side:** the reader's checks on each argument (non-empty `about` and `text`).
- **What it costs:** one executor replay per step. That is in-process and needs no engine call.

### Confidence

High (code, history, probe).

---

## 3. K5: one engine, one grammar

### Mechanism

- **The engine holds one grammar.** Its docstring says "one grammar" (`engine.py:1`). `load` clears the grammar and
  adds the constructions given (`engine.py:883-904`).
- **A runtime loads its grammar once.** `Runtime.start` loads the store (`load_store`) and then is a no-op once
  `_started` is set (`api.py:441-454`). It never checks whether someone else reloaded the engine.
- **The lock is per runtime, not per engine.** Every engine access holds `Runtime._grammar`, which is created per
  runtime (`api.py:430`; docstring `:91-94`). Two runtimes on one engine therefore do not even exclude each other.
- **`mk serve` gives each bonfire its own runtime and its own engine.** When the engine cap is reached, it stops the
  least recently used idle bonfire's engine. That bonfire's `Runtime.stop` resets `_started`, so its next `start`
  reloads (`serve/runtime.py:8-15`, `:641-661`).
- So the kernel never shares an engine between live runtimes.

**Probe p3_one_engine.py:**

| step | result |
|---|---|
| runtime A reads its form | `needs_tools` |
| runtime B started on the same engine | A now reads `unread`. A's `_started` is True; A and B hold distinct locks. |
| `load_store(A)` | 56 ms for 51 specs, and A reads again |
| one engine's resident memory | about 71 MB (`VmRSS`) with this small grammar |

### Verdict

**Intended.** The model is one engine per runtime (grammar). Sharing an engine is unsupported, and nothing refuses
it. The missing piece is not a staleness check in a design that supports sharing. At most it is a guard that refuses
the unsupported use.

### Is there a kernel-native "these forms apply only in this context"?

**Yes, partly: follow-up compositions** (`plan(context=[frame])`, `api.py:37-51`, `frames.compositions` `:308-355`).
A turn that reads as a bare fragment is read again inside the open frame's own form.

**Probe p3_one_engine.py and p8_retry_mark.py.** One runtime holds `{X} is too slow` and
`{X} is too slow because {Y}`. The open frame is that phrase, with `x="onboarding"` bound and `y` open.

| input | without context | with context |
|---|---|---|
| `nobody owns it` | `unread` | composed as "onboarding is too slow because nobody owns it": `ground(onboarding, "nobody owns it")` |
| `nobody owns it.` | `unread` | the same reading: the kernel drops the final mark |
| `because nobody owns it` | `unread` | composed as "…because because nobody owns it": text `"because nobody owns it"` |
| `the handoffs are too slow` | read on its own by `{X} is too slow` | the same: a complete turn is never composed (the demo's rule too) |
| `legal ignores us` (with `{X} ignores {Y} daily` taught) | | `unread`, not composed: the fragment has a frame of its own (the "ignore" phrase, partial) |

The documented rule (C11) holds.

**What compositions cannot do:** a fragment fills the open slot exactly as said. So an answer form with its own
literals (the demo's `because {Y}`) cannot be expressed this way. A reply that repeats the form's connective keeps it.

**The simpler option, which works: probe p7_followups.py (1).**
- Teach the answer form in the main runtime, with its literal `about="asked"`.
- The demo then treats an effect whose `about` is `asked` as unread unless a question was asked.
- Compared with the demo's two-runtime design (main grammar first; the answers runtime only for what the main grammar
  left unread):

| input | result | same in both designs? |
|---|---|---|
| `because nobody owns it` | `ground(asked, "nobody owns it")` | yes |
| `because the team is small` | `ground(asked, "team is small")` | yes |
| `Because Ana left` | `ground(asked, "Ana left")` | yes |
| `onboarding is too slow` | `hold(onboarding, "too slow")` | yes |
| `onboarding is too slow because nobody owns it` | `ground(onboarding, "nobody owns it")` | yes |
| `because the handoffs are too slow` | `hold("because the handoffs", "too slow")`: the main form wins on literal characters | yes |
| `nobody owns it` | nothing | yes |

- This works because a root spans sentinel to sentinel. `because {Y}` can never read a sentence that starts with a
  topic, and a main form whose slot comes first wins any tie on literal length.
- **Residual difference** (reasoned, not probed): in one runtime, an answer form with *more* literal characters than
  a main form that reads the same sentence would win it. With nothing asked, that sentence becomes unread. The two
  runtimes give it to the main form. This needs a sentence that starts with the answer form's literal, which is
  rare.

### The smallest sound kernel change

**None needed for the demo.**

If wanted for safety, a guard:
- A `RuntimeEngine` keeps a public load generation, incremented on each completed `load`.
- `Runtime` records it after `start`, `teach` and `confirm`. Before a read, under one engine-wide lock, it either
  reloads or raises when the generation moved.
- Two files (`engine.py`, `api.py`), roughly 30 lines. One additive property; no signature change. Nobody else is
  affected, since `mk serve` never shares.
- Its value is turning a silent misread into an error, not enabling sharing.

### What the demo would then do

- **Collapse to one runtime:** teach the answer forms in the main grammar, and gate them in the reader.
  - Gate on the applied root's spec id, not on the literal `about`. The demo already maps form texts to spec ids
    (`Grammar.forms`), and receipts carry construction names (`spec_id`).
  - The probe used `about == "asked"` for brevity. Gating on `about` would wrongly hold back a main form whose topic is
    literally "asked".
- **What goes:** `kernel_shims.reading_with`, the second runtime in `seed.build`, and the reader's second block.
- **Alternatives:**
  - keep two runtimes on two engines (a second port, about 70 MB, no shim);
  - or keep `reading_with` as it is. It uses only public calls, and it is in effect what `mk serve` does on a swap.
- **What stays demo-side, legitimately:** the gate itself ("answers count only when asked"), and the check that the
  answering tool fills the asked state.

### Confidence

- High on the model and the mechanism.
- High that one runtime matches two on the probed sentences.
- The residual precedence difference is reasoned, not probed.

---

## 4. Yes / no replies

### Mechanism

- **The kernel has a native reply notion.**
  - The base data ships the reply roots `yes`, `no`, `yes.`, `yes!`, `no.` and `no!`
    (`base.json:26-31`, meaning `(reply ?reply yes)`).
  - `api.py` turns a reading whose root is a reply into an `unread` plan. The plan carries the diagnostic "the turn
    is a reply (yes): it answers the turn before" and a frame of kind `reply` (`api.py:34-35`, `:565-567`;
    `frames.reply_of` `:189-193`, `_root_frame` `:388-391`).
  - Nothing runs: a reply answers the turn before.
- **A reply followed by a clause cannot be read as two parts.** A root spans sentinel to sentinel
  (`constructions.py:13-14`, `:750`). A reading has exactly one root (`api._root`, `:1116-1124`). Only fillers fill
  slots, and no unit type consumes a prefix and leaves the rest for another root. The base reply root `⟦ yes ⟧`
  cannot match "yes, onboarding is too slow".
- **Teach cannot write a reply frame.** A taught body is clauses or tool calls (`teach.py` docstring), and `reply` is
  not an op a body can produce. A form that is exactly a base reply is refused: "base constructions change only with
  a kernel release" (`teach.py:616-650`, `:640`).

**Probe p4_replies.py.** `{X} is too slow` was taught first.

| input or teach | result |
|---|---|
| `yes`, `No.`, `yes!` | `unread`, frame `("yes"/"no", "reply")`, the reply diagnostic |
| `yes, onboarding is too slow` (no reply form taught) | **misread**: `hold("yes, onboarding", "too slow")`. The greedy np slot takes the reply word. This is why the demo peels first. |
| `yes onboarding is too slow` | misread the same way: `hold("yes onboarding", "too slow")` |
| teach `yes` / `Yes.` | refused: competes with base `reply.yes` / `reply.yes.period` |
| teach `sure` (one word, no slot, body `reply_to(yes, sure)`) | accepted. `sure` gives `reply_to(yes, "sure")`. `sure.` is unread (K3). |
| teach `yes {X}` | accepted, but `yes onboarding is too slow` still goes to `{X} is too slow` (more literal characters load later). `yes {X}` appears only as a competing frame. |
| teach `yes, {X}` and `no, {X}` | `yes, nobody owns it` gives `reply_to(yes, "nobody owns it")`. The rest is text: one root per reading, so it is not read by any other form. `no nobody owns it` (no comma) is unread: the comma is a literal token. `No, nobody owns it.` gives the text `nobody owns it.` (K3). |
| teach `yes, {X} is too slow` (body `reply_to` + `hold`) | wins `yes, onboarding is too slow`: one combined root covers both parts |
| `No-one owns it` | not a reply anywhere: good |

### Verdict

- **Bare reply: works, and the demo need not bypass the kernel for it.** Base data plus the plan's reply frame cover
  `yes` and `no`, with or without a final `.` or `!`.
- **Reply followed by a clause: design limit.**
  - A reading has one root, spanning the whole turn.
  - The kernel can carry such a turn only through combined forms (one per main form × reply × comma variant), which
    is combinatorial.
  - A reply-prefix form (`yes, {X}`) records the rest as text and loses to any longer main form.
- **Other reply words:** "yeah", "nope" and similar can be taught only as phrases with a tool body, not as reply
  frames.

### The smallest sound kernel change

**None recommended now.**
- If wanted later: in `Runtime._read`, a reply prefix taken from the reply rows' own literals (data, not code),
  followed by a comma or a space, is split off, and the rest is planned as its own text.
- The plan would need a new field (for example `TurnPlan.reply`). That is an additive public signature change in
  `api.py`, so it does not fit the one-file rule.
- Roughly 50 lines and 5 tests. It would affect `mk serve` clients, which would see a reply and a plan on one turn.

### What the demo would then do

- **Keep the peel of a leading "yes"/"no" followed by more words.** That is turn segmentation, which the kernel does
  not do. The same is true of sentence splitting.
- **For a sentence that is only a reply, the demo may ask the kernel instead:** plan the sentence and look for the
  `reply` frame. That makes the base data the authority for the reply words. It gains no coverage over today's rule:
  `yes!!` and `Yes...` are unread until K3 is fixed with option A.

### Confidence

High (probed). The reply-prefix design is not probed.

---

## 5. K9 (with K1 and K7): lexical fillers and the tagger's context

### Mechanism, one level deeper

**Where the two normalisations diverge.**
- **The filler side.** A filler is normalised under the bare rendering only (`constructions.py:60-62`,
  `_rendered` `:474-479`). For a filler made only of literals, that is the literal by itself: a "sentence" of one or
  two words.
- **The turn side.** The turn is normalised in its sentence.
- **Where they part.** Both go through `_written` (`normalise.py:153-157`), which:
  - lowercases everything, on both sides;
  - writes an AUX token as its lemma;
  - writes a token that `is_marked_verb` (`normalise.py:145-150`: POS VERB, or a non-AUX token governing an `aux`)
    as `⟪lemma⟫`.

  Only that last decision depends on context. spaCy's tokeniser splits hyphens and punctuation per whitespace chunk,
  regardless of the surrounding words.

**Probe p5a_divergence.py.** 23 terms × 6 carriers = 138 cases, on both kernels. The carriers are: sentence-initial,
capitalised, after "I think", after "the", as an object, and as the subject of "matters".

- **The only divergence kind found was the verb mark (and with it the lemma).** Tokenisation never diverged (equal
  token counts), case never diverged, and no AUX case appeared.
- **On `en_core_web_sm`, a word alone is usually tagged as a verb.** 18 of the 23 isolated readings carry a mark,
  sometimes with a wrong lemma:
  - `stigmergy` becomes `⟪stigmergy⟫`; `onboarding` becomes `⟪onboarde⟫`; `meetings` becomes `⟪meeting⟫`;
  - `co-create` becomes `⟪co⟫ ⟪-⟫ ⟪create⟫`; `tech debt` becomes `⟪tech⟫ debt`.

  In a sentence the same words are mostly plain.
- **How much each kernel misses:**

  | kernel | (term, carrier) cases the compiled filler misses |
  |---|---|
  | pinned 2.0.1 | 83 of 138 |
  | K1-fixed | 22 of 138 |

  - All 22 remaining misses are multi-token: `co-create`, `re-use`, `follow-up`, `sign-off`, `pull request` and
    `tech debt`.
  - 18 of the 22 are plain in context. 4 are partly marked in context: `the co-create…` gives `co - ⟪create⟫`, and
    `re-use is too slow` gives `⟪re⟫ - use`.
- **Classes of words affected:**
  - nouns that can be read as verbs (`release`, `review`, `scope`, `backlog`, `handoff`);
  - -ing and plural forms (`writing`, `meetings`);
  - hyphenated compounds whose first part is a verb or prefix;
  - noun-noun compounds whose first word can be a verb (`pull request`, `tech debt`).
- **All of this depends on the model.** A different model shifts which words flip, but not the mechanism.

**A filler fills only a whole slot (probe p5b_mark_tolerant.py).** A hand-built filler `docs`:

| slot text | filler applied |
|---|---|
| `docs` | the `docs` filler |
| `the docs` | `np-the` |
| `old docs` | `np-bare` |

The filler's pattern spans the slot's edges (`constructions.py:764-782`). So a term inside a longer slot text, such
as most reasons, can never be a filler match.

### Verdict

**Design limit for lexical fillers.** The isolated normalisation is a deliberate choice: "inside a slot a determiner
context is never real". K1 patched it for one word. The deeper limit, whole-slot matching, is FCG's slot model, and
it is not a defect.

### Design options

1. **Recommended: mark-tolerant alternate, in `constructions.py` only.**
   - **What it compiles.** For a filler made only of literals whose bare reading holds a marked token, add one
     alternate. Each token of the isolated parse is written as its surface, lowercased, between optional marks:
     `[⟪]{0,1}re[⟫]{0,1} [⟪]{0,1}-[⟫]{0,1} [⟪]{0,1}use[⟫]{0,1}`. The bare reading stays as `#v0`.
   - **The engine honours this pattern (probe p5b_mark_tolerant.py):**

     | pattern | `re - use` | `⟪re⟫ - use` | `⟪re⟫ ⟪-⟫ ⟪use⟫` | `reuse` |
     |---|---|---|---|---|
     | `[⟪]{0,1}…[⟫]{0,1}` | matches | matches | matches | rejected (correctly) |
     | `[⟪]?…[⟫]?` | no | no | matches | no |
     | `(a|b)` alternation | no | no | no | no |

     The `{0,1}` form works; the other two do not.
   - **What it subsumes:** K1's plain alternate (`_plain_as_written`, `:524-535`).
   - **K7, verb-slot fillers.** For a filler of `fills="verb"`, the alternate is the bare reading with its marks
     stripped (the lemma: `gave` becomes `give`), because a verb slot binds the lemma between marks.
   - **Size:** no public signature change; roughly 40 lines in `_variants` / `_filler_poles` (the generated pattern
     must bypass `_escape`); about 5 tests.
   - **Tests and data it changes:**
     - it intentionally changes `tests/unit/runtime/test_constructions.py:293`
       (`test_filler_of_more_than_one_bare_word_gains_no_alternate`, which pins `swap fees` to `⟪swap⟫ fees` only);
     - the K1 tests' `#v1` pattern assertions change;
     - `test_base_roots_and_fillers_have_no_alternates` (`:280`) still holds. No base filler's literal carries a mark
       alone (probe p9: `the`, `my`, `'s`, `that one`, `last week` and the rest are all plain).
   - **Who else is affected:** mined and hand concept fillers in any bonfire gain one construction each. Teach writes
     no fillers.
   - **Limit:** a token marked *in context* holds its lemma, not its surface. If the tagger marks `onboarding` in a
     sentence, the text holds `⟪onboard⟫`, which only an alternate holding that lemma matches.
2. **Carrier contexts** (compile the literal inside several sentences and take the union). p5a shows that positions
   disagree for the same term (`re-use is too slow` vs `the re-use is too slow`). It is heuristic and strictly weaker
   than option 1.
3. **A surface-token layer beside the normalised one.** The engine matches one string. Keeping surfaces would mean
   writing both into the text (for example `⟪leave|left⟫`). That changes the verb-slot anchors
   (`constructions._anchors`), `marked_lemma` (`normalise.py:123-136`), `frames.anchor`, every compiled pattern, and
   therefore every bonfire's grammar on reload. It is large. Not recommended.
4. **A context-free normalisation for fillers on both sides.** The turn side cannot become context-free without
   dropping verb marks for everything, so it reduces to option 3.

### Does the kernel have a native "this word is a known term"?

Not for "occurs anywhere in the text". The runtime grammar's lexical notions are:
- **fillers:** they fill a whole slot;
- **frame parts:** they apply anywhere, but a reading holding a part is partial and therefore unread (`frames.py`
  docstring `:3-16`);
- **graph entities through `find-entity`:** they need a memory backend, and the demo has `NoGraph`;
- **a parameter's `constraint`:** a WordNet concept check that never blocks (`constraints.py:1-18`);
- **the verb lexicon** (`lexicon.py`).

None of them is a term list matched inside free text.

### What the demo would then do

- **Keep `seed.build.terms_in`.** Citing a term found anywhere in an entry's words is beyond slot filling, and
  citation is the demo's own concept. This is the legitimate demo-side part.
- **With option 1,** term fillers become reliable for the narrower case where a slot holds exactly the term. In that
  case the receipt could name the term's construction.

### Confidence

- High on where the readings diverge (138 cases, one kind).
- High on engine support for `{0,1}` (probed).
- Model-dependent on which words flip.

---

## 6. K2 / K8: clause slots

### What the ledger's trace leaves for this section

The ledger's trace is right. A clause slot exists as a kind (`constructions.py:101`), but no filler of that kind
ships (`base.json:32-50`), and a filler's lock is `slot <fills>` (`constructions.py:769`). Teach writes np slots only
(`teach.py:175`, `:514`).

**Probe p6_clause_cut.py: the NP cut on the four examples.**

| reason | NP cut | quantified flag | what goes wrong today |
|---|---|---|---|
| `my team left` | `my team left` | no | the cut is fine; `np-my` wins the np slot and leaves `?owner` unapplied |
| `Ana's team left` | `Ana's team left` | no | the cut is fine; `np-possessive` wins and leaves `?owner` unapplied |
| `it is broken` | `it is broken` | no | the cut is fine; only a bare `it` meets `np-it` |
| `no one owns it` | `one owns it` | yes | refused at plan time |
| `every team is busy` | `team is busy` | yes | refused at plan time |
| `the team is small` | `team is small` | no | the determiner is dropped |

So two separate things are needed:
- **A filler kind of its own.** Only clause fillers fill a clause slot, so `np-my`, `np-possessive` and `np-it` stop
  competing for it.
- **A cut without the NP rules,** for the determiner and the quantifier.

### The smallest change set

**Tier A: no new runtime code.** It keeps the NP cut, so quantified reasons are still refused and the determiner is
still dropped.
- `data/runtime-grammar/en/base.json`: one filler,
  `{"id": "clause", "unit": "filler", "fills": "clause", "form": [".{1,200}"], "meaning": [["name-span", "?x", "?l", "?r"]]}`.
- `runtime/teach.py` `_parse_form` (`:494-524`): accept a clause slot. Two options for how:
  - **(a) Form syntax, `{Y:clause}`.** Split the kind off before `_SLOT_NAME` (`:190`). The body still writes `{Y}`.
    No signature change, and `mk serve`'s teach body is unchanged. The demo's own `_SLOT` regex (`reader.py:102`)
    must strip the suffix.
  - **(b) A `TeachRequest` field,** `slot_kinds: dict[str, str] = {}`. Additive, but `mk serve`'s teach body must
    accept it.

  I recommend (a).
- What Tier A fixes: the `my …`, possessive and `it` repairs.

**Tier B: keeps the clause as written.** Everything in Tier A, plus:
- **`runtime/executor.py`:**
  - `VALUE_SPECS` gains `OpSpec("clause-span", ("left","right"), ("text",), "value")` (`:66-84`);
  - `_Run.value` cuts it with `self.spans.surface(left, right)` (beside `name-span`, `:591-596`);
  - the `SpanText` protocol (`:90-104`) gains `surface`, and the tests' `FakeSpans` must implement it.
- **`runtime/normalise.py`:** `TokenSpans.surface(left, right)` returns the original text of the covered tokens,
  with no determiner drop and no quantifier flag (beside `np`, `:89-105`).
- **`runtime/teach.py`:** `_SPAN_OPS` (`:188`) gains `clause-span`.
- **The base filler's meaning** becomes `[["clause-span", "?x", "?l", "?r"]]`.
- **Optional, `runtime/frames.py` `_cut` (`:403-409`):** cut a role by its slot kind, so that the frames the agent
  sees match the tool's argument.
- **`api.py` needs no change.** The quantifier refusal reads only `name-span` predicates (`api.py:1072-1083`), so a
  `clause-span` is never refused.

**Precedence.**
- **Within a clause slot:** only clause fillers apply, by the lock, so nothing needs deciding against np fillers.
- **Between forms:** a teach skeleton ignores the slot kind (`teach._skeleton`, where every slot is one
  placeholder). A clause-slot form and an np-slot form with the same literals therefore compete at teach time: the
  second is refused unless taught with `replace`, which then swaps it in. At most one of them is live, so no
  tie-break is needed.
- **Between different roots:** the order is unchanged (kind, then literal characters, then standing).

**What changes for a bonfire that never uses a clause slot.**
- The base set loads one more filler, which can apply only to a slot of kind `clause`. Readings are identical.
- Any hand-loaded or mined row with a clause slot, such as the spike's, starts completing. A grep of the kernel's
  `src` finds no code that writes such a row.
- Tests that change:
  - the demo's `test_no_filler_of_the_clause_kind_ships` flips;
  - the kernel's base-set test that counts rows (`tests/unit/runtime/test_base_set.py`) needs the new count.
- **Alternative to base data:** `store.load_store` could generate the clause filler only when a loaded root has a
  clause slot, as frame parts are generated. Then grammars without clause slots stay byte-identical. The filler holds
  no words, so the rule against writing words in code is not at stake.

**Size:** Tier A is about 20 lines and 3 tests. Tier B is about 60 lines and 6 tests.

**The ledger's claim holds:** it cannot be done inside one runtime file. Even Tier A needs base data plus `teach.py`.
One correction: `api.py` is not among the files, if the new op is distinct from `name-span`.

### What the demo would then do

- The "Reasons that are sentences" rule becomes `{X} is too slow because {Y:clause}`.
- **The `test_the_rules_limits` repairs that disappear:**
  - Tier A: the `my …`, possessive and bare `it` reasons;
  - Tier B: the quantified reasons, and `the team is small` keeps its determiner.
- **What stays, because a clause filler is still a `.{1,200}` consumer:** the greedy trailing slot (a second clause
  goes into the reason), the 200-character cap, and the demo's sentence split.

### Confidence

- High on the file list and on the `api.py` correction (code read).
- The behaviour of a clause filler that uses `name-span` is already pinned by the demo
  (`test_a_clause_filler_completes_the_clause_slot`).
- Tier B is not probed, since it would need a kernel edit.

---

## What I could not establish

- **Not probed as code:** K3 option A and K2/K8 Tier B, which would need kernel edits. Their parts were probed.
- **The K5 residual difference** (a longer answer form winning a sentence a main form also reads) is reasoned from
  the precedence rules, not probed.
- **One parser only:** every probe ran on `en_core_web_sm`. K9's word lists and the tagging of a fragment's anchor
  ("ignores" read as a noun in "legal ignores") may differ on the trf model.
- **Engine memory:** measured once, about 71 MB with a small grammar. Not measured with the demo's full seed.

---

## Summary table

| # | issue | verdict | kernel change | size | affects others? | demo bypass removed? |
|---|---|---|---|---|---|---|
| 1 | K3: final `.` / `!` (and K3b: the `" ?"` retry) | **defect**. Taught roots get nothing for a final mark. A trailing slot takes the mark, or the kernel's own retry `?`, against the kernel's stated principle (`test_frames.py:612`). | `api.py` `Runtime._read`, on the turn's own read: no slot may hold a final mark; read once more without the marks; refuse a retry whose `?` fed a slot. One file, no public signature change. | ~35 lines, ~6 tests | yes: every bonfire's turns ending in `.`/`!`, and dangling-connective turns | yes: `_strip_final_mark` goes. Possible today with no kernel change: teach each form with its `.`/`!` variants. K3b still needs a guard until then. |
| 2 | K4: arguments of later tool steps | **intended**; the demo is misusing it. Plans run step at a time: plan, then resume. | none | 0 | no | yes, once the demo runs a plan/resume loop (`_calls`/`_tool_order` go) |
| 3 | K5: one engine, one grammar | **intended**. One engine per runtime, as `mk serve` runs it. Sharing an engine is unsupported and unguarded. | none needed. Optional guard: `engine.py` + `api.py`. | optional ~30 lines | no | yes: one runtime holding the answer forms, gated on spec id, matched two runtimes on every probe sentence. `reading_with` and the second runtime go. |
| 4 | yes / no replies | **works** for a bare reply (base reply roots, reply frame). **Design limit** for a reply followed by a clause: one root per reading. | none recommended. Possible later: a reply-prefix split in `api.py` (adds a `TurnPlan` field). | ~50 lines if done | yes, if done | partly: a bare reply can come from the kernel; the split of "yes, …" stays in the demo |
| 5 | K9 (with K1, K7): lexical fillers | **design limit**. The only divergence found was the verb mark (with its lemma). A filler fills only a whole slot. | `constructions.py`: one mark-tolerant alternate `[⟪]{0,1}tok[⟫]{0,1}` per literal filler (the engine honours it), and the lemma for a verb slot (K7). One file, no public signature change. | ~40 lines, ~5 tests (`test_constructions.py:293` changes) | mined/hand fillers whose word reads as a verb alone; no base filler | no: `terms_in` legitimately stays in the demo |
| 6 | K2/K8: clause slot | **design limit**, needs a decision. The ledger's "not one runtime file" holds; `api.py` needs no change. | Tier A: `base.json` + `teach.py`. Tier B adds `executor.py` + `normalise.py` (a `clause-span` op). | A: ~20 lines, 3 tests. B: ~60 lines, ~6 tests | base set gains one filler, which applies only to clause slots | the my/possessive/"it" repairs go (A); determiner and quantifier kept (B) |

## Recommended order of work

1. **K4 and K5, demo changes only.** Replace `_calls`/`_tool_order` with the plan/resume loop. Teach the answer forms
   in the main runtime, gated on spec id, and delete `reading_with`.
2. **K3 + K3b, one `api.py` change.** It fixes a live hazard: "…because" records the reason `?`. Until it lands, the
   demo should refuse an effect whose text is only marks.
3. **K9, one `constructions.py` change,** if term fillers are wanted at all. The demo can stay on `terms_in`
   regardless.
4. **K2/K8, a decision for the owner:** Tier A or B, and which teach syntax (`{Y:clause}` recommended).
5. **Replies:** leave as they are.
