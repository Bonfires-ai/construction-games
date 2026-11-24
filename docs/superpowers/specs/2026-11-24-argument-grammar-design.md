# A grammar of argument that a bonfire installs, and that learns its own order from picks

Design, 2026-11-24. Status: approved by the operator on 2026-11-24 ("ok on the rest") except two points he raised,
both answered below and awaiting his word: what teach must be able to change (part 3, rewritten to his definition),
and whether the live grammar should be extended instead (see "The live grammar"). Nothing here is built. A throwaway spike and a
follow-up probe sit behind it (`.superpowers/sdd/2026-11-18-qualitative-interview-grammar/spike-compose/report.md` and
`report-entrenchment.md`); their code is not kept.

## Why

The demo shows qualitative research done with a bonfire's grammar. Today that grammar is flat. Ten capture forms such
as `because {Y:clause}` each call one tool, and 564 whole-sentence phrasings each name one category. In the last
analysis the forms read 17 of 51 sentences; the interviewing model noted the rest. Nothing reads what a qualitative
researcher codes first in a statement: whether it is negated, how firmly it is held (would, might, must), whether it is
hedged (I think, in practice), and how its clauses hang together (a reason for which clause, on what condition).

Three findings shape this design.

- The kernel's own PropBank image cannot give this. On the 51 real sentences it found negation in 0 of 16, modality in
  0 of 16, cause in 0 of 8 and condition in 0 of 5, at 7.4 s a sentence. The operator ruled the image sealed: "what we
  can do is have our own grammar".
- The kernel can already compose. A filler may hold slots of its own, so a connective (`{X} because {Y}`) is a clause
  filler with two clause slots and they nest. On the same 51 sentences a grammar built that way found negation in 16
  of 16, modality in 16 of 16, hedges in 8 of 8, cause in 7 of 8 and condition in 5 of 5, at about 1 s a sentence.
  That run was the controller's, with the spike's four kernel patches, after the spike's report was written; it is
  recorded in the run ledger, not in the reports. Most of those sentences were the ones the spike was tuned on, and a
  count says the feature was found where its marker word is, not that it was attached rightly. Read them as "it
  works", not as accuracy.
- Which construction takes a slot is decided today by load order (kind, then how many letters the literal has), not by
  anything about the language. A newly taught term outranked "because" and the reason was lost. The engine already
  searches by a score per construction, which the kernel pins at one constant.

The operator's decisions, in his words:

1. Two doors into a bonfire's grammar: "teach can be used for a singleton and we can just load them wholesale".
2. "teach should be able to teach any part of the cxn".
3. Order by entrenchment: "what about using entrenchment".
4. "we can also have jev pick the read from the comprehend output", and "yes jev picks would be the main entrenchment
   engine".
5. On teach, after reading this design: "the definition of the construction is the form, meaning, affordance the form
   can have multiple fillers teach should be able to modify any part."

The audience is the team, internally. The standing words hold: fluid and simple; functionally elegant; not a rabbit
hole.

## Goals

1. **A bonfire can install a grammar wholesale.** One file of constructions goes in through a kernel door, checked by
   the kernel, all of it or none of it.
2. **A construction's rank is its entrenchment.** A row carries a score; the score moves with how often the
   construction's reading was the one chosen over a rival's.
3. **The kernel can show its other readings.** For one text it returns every distinct analysis, so something can choose
   among them.
4. **The demo reads each statement's argument.** At analysis time every counted statement gets its polarity, modality,
   hedges and inner relations. Where the grammar has more than one reading, Jev picks, and the picks entrench.
5. **The reading is visible.** Cards on my view and on the group page show it, the group agent is given it, and the
   report says how often the grammar's first reading was the one picked.
6. **Teach can make and modify any part of a construction.** Its form, with as many fillers as it needs, its meaning
   and its affordance; a root or a filler, taught as a singleton, starting at a neutral rank and earning its place.

## Not goals

- **The interview's live grammar does not change in this unit.** The ten capture forms, the grown forms and the
  category phrasings stay as they are. The argument grammar is read at analysis time. Installing the same file into
  the live grammar is the next unit: see "The live grammar".
- **No change to the PropBank image**, and nothing read from it.
- **Terms stay out.** The bibliography's vernacular (34 terms were mined in the spike) is not installed as
  constructions here, and the seed still holds no terms. Terms as fillers need one more kernel change and they
  multiply the readings the picker has to look at. This is the natural next unit.
- **The growth loop does not propose fillers.** It keeps proposing roots.
- **The table and the findings do not change.** No new kind of finding from polarity or modality in this unit.
- **No new button on my view.** A person judges a statement as they do now.
- **No new HTTP route.** Install is a library call and a command; a running `mk serve` picks an installed grammar up
  on its next runtime load. Alternatives and recorded choices are library calls only. The one change to `mk serve` is
  that its teach body accepts the new fields of a teach (part 3).
- **Nothing is pushed or released.** The kernel work stays on a local branch until the operator releases it.

## What would make this a failure even if it works

- A row reaching a bonfire's grammar by any way other than a kernel door (the operator's rule: no bypass of the
  kernel).
- A bonfire that never installs a grammar and never records a choice reading anything differently from today.
- An analysis that takes minutes longer every time it runs, or that asks a model again for something it already asked.
- A picker shown a menu of near-identical options.
- A card that shows machinery (construction ids, scores) to a person.
- A number in the report that flatters: every count is of things actually compared.

## What exists today

**Kernel** (memory-kernel 2.0.2; local line `/home/at0x/Vaults/Bonfires/mk-oss-2-0-2`, branch
`fix/2.0.2-interview-runtime`):

- A construction is a row (`CxnSpec`): a root spans the whole text, a filler fills a slot of one kind (np, name,
  clause, time, verb), a part is any other phrasal construction. A filler may hold slots of its own.
- A store holds a bonfire's rows (`ConstructionStore`); `update(puts=, removes=)` is one all-or-nothing write. Rows
  load in ascending `precedence`: kind (base, mined, hand, taught), then literal characters, then standing. The last
  loaded wins a tie.
- Every construction is compiled with the same score, 0.5 (`constructions.py`, `SCORE`). The engine searches
  best-first on the sum of the scores along a path, so it is greedy: at each choice the highest score wins.
- A clause slot is filled by a generated filler that keeps the clause as written. A clause filler of the store's own
  loads after it and wins the tie.
- `teach` makes roots only. Its body is a list of tool steps. A draft is read back before it is confirmed.
- `mk catalogue install BONFIRE_ID FILE` validates a tool catalogue and sets it, refusing a bad file whole. There is
  no such door for constructions.
- `comprehend_all` returns at most one analysis per root, so a grammar with one root shows one reading.

**Demo:**

- `study analyse` grows the grammar, replays the sessions, categorises, and codes each counted reading: a category
  pick and a sentiment pick, each made once by a picker (`analysis.codes.Picker`: the chat model's or Jev's) and kept
  in `codes.json` under a key that identifies the reading across runs (`codes.key`).
- The snapshot (`analysis.json`) carries each counted reading with its words; the server reads it and never analyses.
- `card(row, words)` in `web/page.js` draws a statement on my view and on the group page.

## Constraints

- Kernel changes are made in a new local worktree of the kernel repository, on a new branch from
  `fix/2.0.2-interview-runtime`, as version 2.1.0. The installed package in the demo's `.venv` and the existing
  worktrees are not edited. Nothing is pushed.
- The demo runs on that build only after the operator agrees to install it into `.venv` from the local worktree (a
  local path; nothing is downloaded). `pyproject.toml` keeps its pin until a released tag exists.
- People's words are private: they stay under the data directory, they reach a model without any id, and logs carry
  counts only. Tests and examples use made-up sentences.
- One engine at a time on a machine that has overheated before; the local server's engine port is 9771, scratch engines
  use 97xx.
- Model calls are Jev's or GLM's through OpenRouter, inside the spending cap in force. Tests call no model.
- No download and no other install without asking.

## Approaches

**A. Our own grammar, installed wholesale; the grammar proposes readings, Jev picks, picks entrench.** Chosen. The
structure comes from constructions the bonfire holds, so every reading has a receipt and costs no model call when the
grammar is sure. The model is asked only where the grammar itself sees two readings, and each answer makes the next
question less likely. It needs kernel work: a door, a score, and a way to see the alternatives.

**B. Read the kernel's PropBank frames.** No kernel work. Measured: no negation, modality, cause or condition at all,
and seven times slower. The image is sealed, so it cannot be taught these.

**C. Ask a model for each statement's structure.** The least to build. Nothing is learned, nothing is reusable by
another bonfire, there is no receipt, the cost recurs for every statement for ever, and it shows a model at work, not
a bonfire's grammar.

**D. Keep load order as the only ranking.** No score, no picks. On 71 test sentences the present order already puts
the right reading first in 60 of the 64 where the grammar has it at all. But a newly taught construction has no way to
find its rank, and nothing can correct a sentence the order gets wrong.

The operator chose A step by step (decisions 1 to 4 above). What the probe adds: one global order can reach 62 of
those 64, so the pick for the sentence in hand does the essential work, and entrenchment's real job is ranking what is
newly taught and making the pick needed less often.

## The design

Three parts, in this order. Part 3 needs the score from part 1; nothing in part 2 waits on part 3.

### Part 1. Kernel: the install door, entrenchment, alternatives

**1a. A grammar file and the door that installs it.**

A grammar file is JSON, `kernel-grammar/v1`:

```json
{
  "schema": "kernel-grammar/v1",
  "name": "argument",
  "rows": [
    {"id": "cx.ground.mid.because", "unit": "filler", "fills": "clause", "score": 0.65,
     "form": [{"slot": "x", "fills": "clause"}, "because", {"slot": "y", "fills": "clause"}],
     "meaning": [["clause-span", "?yt", "?b0-r", "?r"], ["ground", "?g", "?x", "?yt", "?y"]]}
  ],
  "examples": [
    {"text": "I support it because it is open.",
     "steps": [{"tool": "hold", "args": {"about": "-", "text": "I support it"}},
               {"tool": "ground", "args": {"about": "I support it", "text": "it is open", "core": "it is open"}}]}
  ]
}
```

- A row is a construction as the kernel already stores it (id, unit, fills, form, meaning, answer shape), any unit,
  plus an optional `score`. The file does not state kind, status, standing or provenance: the door sets them. Installed
  rows are live rows whose provenance names the grammar and the file's hash, and which teach may modify (part 3).
  Whether that is a kind of their own or an existing one is the builder's.
- An example is a text and the tool steps its first reading must give, in order, under the file's own scores. So an
  example is a sentence the grammar is meant to read right at first sight; a sentence that needs a pick is not an
  example. The expected steps may be recorded from the engine once and then reviewed by hand.
- `install` checks the whole file before it writes anything, and reports every problem at once:
  - each row parses and compiles by the kernel's own compiler, with nothing lighter;
  - each tool a row's meaning names is in the bonfire's catalogue, with that many arguments;
  - ids are unique in the file, none is a base construction's, and none is held by a row that this grammar did not
    install (a taught row, a mined row, another grammar's row). One case is not a clash: a row of this grammar that
    teach has since modified. The taught row stays, the file's row for it is left out, and the result says so;
  - every example reads as stated, on the engine, with the store as it would be after the install and the file's own
    scores. At least one example is required.
- Then one write: the file's rows are put, and rows this grammar installed before that the file no longer holds are
  removed. A row that stays keeps its counters. If any check fails nothing is written and the engine holds the grammar
  it held before.
- Installing a file of the same name again replaces that grammar and nothing else.
- The result names the grammar, its hash, how many rows were added, replaced and removed, how many examples passed,
  and how many rows no example applied (a count, not a refusal).
- The door is a library function over a store and an engine, and a command `mk grammar install BONFIRE_ID FILE` beside
  `mk catalogue install`, with the same refusals.

**1b. A score on a row, moved by choices.**

- A row may state `score`, a number from 0.2 to 0.8. Absent, it is 0.5, as now, and such a row is stored byte for
  byte as today.
- A row's standing gains two counters: how many choices its construction won and how many it lost. The store gains one
  call that records a list of (winner, loser) pairs in one write; either side may be a construction with no stored
  standing (the generated clause filler, a base row), which is then skipped.
- The score a construction is compiled with is

  `start + 0.2 × (won − lost) / (won + lost + 4)`

  where `start` is the row's `score` or 0.5. It depends on the counters only, so it is the same whatever order the
  choices arrived in and whichever process counted them. It never leaves the range 0 to 1, and it moves slowly on
  purpose: one choice moves a new row by 0.04, and no number of them moves any row by more than 0.2. A row that
  starts at 0.6 or above therefore needs five straight losses and no win before it falls below the neutral point.
- Load order is unchanged: among equal scores the last loaded still wins.
- 0.5 is the neutral point because the generated clause filler stays at 0.5 and loads first. A clause filler above 0.5
  is preferred to leaving the clause whole; one that has fallen below is no longer the first reading, but it is still
  among the alternatives, so a later pick can raise it again.
- A bonfire that never records a choice and holds no scored row compiles, loads and reads exactly as it does today.

**1c. The search fills the leftmost open slot first.** Today the search builds every order of filling the same slots,
which is why long composed sentences ran out of budget. A node test keeps only the child that fills the leftmost open
slot. Every analysis stays reachable; the other orders are never built (worst probe sentence: 8.06 s to 1.89 s). The
order in which a reading lists its applied constructions changes. See the stop rule.

**1d. A filler's slot may not be named `l` or `r`.** Such a slot silently binds the span's edge. Both doors (install
and teach) refuse it. A row already stored with such a slot still loads, with one warning naming its id: a bonfire
that holds one must not stop opening.

**1e. Alternatives.** The runtime gains a call that returns, for one text, every distinct analysis, the first being
the one `plan` gives:

- two analyses whose programs are the same, variable names aside, are one;
- each alternative is a plan the caller walks exactly as it walks a plan today, and it names its path: each
  construction applied and the slot it filled;
- an option drops an analysis that leaves to the generated clause filler a piece another filler in the same slot can
  read (on by default: it took the menu for the controls from 7.2 readings a sentence to 2.6). It never drops the
  first alternative: that is always `plan`'s reading, whatever it leaves whole (in the spike the filter covered the
  first search too; here it does not);
- it is bounded by a count, a node cap and a deadline of its own, restores the grammar's settings afterwards, and says
  whether it was cut short;
- it never returns a reading that applied someone else's draft.

### Part 2. Demo: the argument grammar, read at analysis time

**2a. The grammar.** `src/construction_games/argument/grammar.json`, a `kernel-grammar/v1` file named `argument`, and
`argument/catalogue.json`, the tools it calls:

- the seven tools of the interview's catalogue, the relation tools with one more argument, `core` (the head clause of
  what a relation's text says, so a nested relation knows what it attaches to);
- `mark(kind, word, clause, scope, rest)`, for an operator.

Its rows:

- one statement root, `{S:clause}`, which holds the statement, and the same before a final mark;
- connectives as clause fillers with two clause slots, the slot named `x` being the head: because, since, so, if,
  unless, only if, as long as, when, until, but, although, for example, for instance, and the frames "the reason is",
  "an example is", "it depends on whether";
- operators as clause fillers that emit a `mark`: negation (not, n't with a straight and a curly apostrophe, never,
  no, nobody, nothing, none), modals (can, could, may, might, must, should, would), hedges (I think, I believe, I
  guess, maybe, perhaps, probably, in practice, sort of, kind of).

Starting scores state the order the spike found to work: the comma-led "but" highest, then the other connectives,
then operators, all between 0.6 and 0.75. Its examples are the spike's 24 control sentences and those of the five
nesting sentences that this order reads right at first sight. The nesting sentences no order reads right first (the
same two connectives nested opposite ways; one connective used twice) are not examples: they are the fixtures of the
pick tests. Words the probes found missing (when, the three frames) are in from the start.

**2b. Reading.** `study analyse` gains one step, after the passes and the coding, when nothing more will read the
interview's grammar:

1. Build the argument grammar on the analysis's engine: a fresh in-memory store, the argument catalogue, `install`
   the file.
2. Fold what earlier analyses learned (2d) into the store's counters.
3. For each counted reading (the reading that stands for each counted statement: the same selection the codes use)
   that has no argument kept under this grammar file's hash, read its words, as the person wrote them, and ask for the
   alternatives.
4. Turn each alternative into an outline: the statement, its marks, its relations, nested, in the person's own words.
5. One outline: keep it. More than one: the picker chooses (2c).
6. Keep the result in `argument.json` under the data directory, written whole and atomically, under the same key as
   the reading's codes.

A reading is read once per grammar file. An analysis with nothing new to read asks no model and reads nothing on the
engine for this step. A reading left unpicked because the pick failed is tried again next time, as an uncoded reading
is; one cut short by the deadline is not (it would be cut short again). A reading missing its argument counts as work,
so the first analysis after this lands reads every statement.

**2c. The pick.**

- **A tidy menu.** Outlines that differ only in which operator sits inside which are one option; the grammar's earliest
  stands for the group. At most six options are shown, in the grammar's order. The last option is always "keep the
  statement whole": the bare reading, with no mark and no relation. It is listed once, also when it is the grammar's
  own first reading (a grammar whose construction has sunk below the neutral point reads that way first).
- **No menu for one option.** When merging leaves a single reading besides "keep the statement whole", and that
  reading is the grammar's first, it is kept without asking. The picker is asked only when the grammar itself has two
  readings to offer.
- **One question** through the existing `Picker`, so `--picker` chooses Jev or the chat model as it does for codes.
  The text is the statement; the options are the outlines as short indented text. No construction id, no score, no
  person.
- **What is kept:** the outline chosen, how it was chosen (the only reading, picked, or first because unpicked or cut
  short), how many options were offered, and the pairs of 2d.

**2d. Entrenchment from picks.**

- **The rule.** The picked reading beats every reading it was offered against, at the place where the two part ways.
  Walk both paths from the root, leftmost slot first, to the first slot that holds a different construction in each:
  the picked reading's construction there wins one, the other's loses one. When "keep the statement whole" is
  picked, the outermost construction of each other offered reading loses one, and nothing wins (the generated filler
  keeps no standing). One construction at both ends of a pair is skipped (a
  connective used twice: no score can split it, which is why the pick itself is kept).
- **Agreement counts too.** When the picked reading is the grammar's first, it still beats the others it was offered
  against. So a construction that usually wins builds up standing, and one stray pick does not sink it.
- **A person outranks the picker.** Pairs are folded only from readings that still count. A statement the person
  rejected or corrected at their member check gives nothing.
- **Reproducible.** Each analysis starts from the file's scores and folds every kept pair for this grammar file, so the
  scores are a function of the file and the kept picks. Scores do not move during a run: every new reading in one
  analysis is read under the same scores, and that run's pairs count from the next.
- **Remembered.** A kept pick is what is shown for its statement from then on, whatever the scores become. That is what
  handles the sentences no single order can.

**2e. The number.** It covers every kept pick whose statement still counts, from this analysis and earlier ones, so
it does not shrink to the last run's few. Two figures:

- **when read:** whether the grammar's first reading was the picked one at the moment of the pick. Kept with the
  pick, never recomputed.
- **now:** whether it is with every kept pair counted. In a run that kept new pairs, each statement with a kept pick
  is read once more on the engine, with no model call. A run that kept none carries the figure over.

A pick of "keep the statement whole" agrees when the grammar's first reading is the bare one. The second read costs
about a second per statement with a kept pick, so it grows with the corpus; that is accepted at the demo's size, and
computing it from the kept paths instead is a later change.

The snapshot keeps, for the argument grammar: its name and hash, how many statements have an argument, how many had
more than one reading, how many were picked, how many were cut short or left unpicked, and the two figures.
`study report` prints them, for example:

    Argument: 58 statements read, 21 with more than one reading, 21 picked.
    The grammar's first reading was the one picked for 15 of 21 when they were read; now, for 19 of 21.

**2f. On the pages.** A counted reading in the snapshot carries its argument: the marks on the statement itself and
the outline beneath it. The shared card shows them on my view and on the group page:

    ┌ Where you stand ─────────────────── not · would ┐
    │ “I would not trust it if one company could      │
    │  change the rules”                              │
    │    on condition that  “one company could change │
    │                        the rules” · could       │
    └─────────────────────────────────────────────────┘

- A tag per mark on the statement itself: "not" for a negation, the person's own word for a modal or a hedge.
- Under the words, one indented line per inner relation, in the kinds' own colours and words (because, on condition
  that, but, for example), with that clause's own marks after it.
- A statement with no mark and no inner relation looks exactly as it does today.
- The interview page is unchanged: it shows the conversation, not the analysis.
- The group agent is given each reading's marks and outline as text beside its words, and is told what they are.

### Part 3. Kernel: teach makes and modifies any part of a construction

The operator's definition: a construction is its form, its meaning and its affordance; a form can have several
fillers; teach should be able to modify any part. In the kernel's terms:

- **Form:** literals and slots. Each slot is filled by a filler, and a filler may hold slots of its own.
- **Meaning:** the program its steps run.
- **Affordance:** what the construction offers the agent before it reads completely: the frame it raises, and the
  words that raise it. Today this cannot be said. The kernel derives one trigger from the form (its first verb, else
  its first noun), and a form with neither has none.

What teach gains:

- **It makes a filler as well as a root.** A request says which slot kind the construction fills; none means a root,
  as now. Roots teach exactly as they do today, with the same draft ids.
- **A form holds as many slots as it needs,** each of any kind the compiler accepts. What the compiler refuses, teach
  refuses with the compiler's reason.
- **A filler's body can name a slot's head and, separately, that slot's whole text as written.** A filler with no slot
  named X refers to its own whole span.
- **The affordance can be stated:** the words that raise the construction's frame, any number of them, or none (it is
  then reached by its full form only). It is kept on the row, and the kernel generates the frame's parts from it.
  Unstated, it is derived as today, and such a row is stored byte for byte as today.
- **It modifies.** A teach may name a live construction and give only the part that changes: its form, its meaning or
  its affordance. The parts not given are kept as stored. The result is checked whole, as a new construction is, and
  is a draft until its teacher confirms it; then it takes the old row's place, and every body that invokes the old row
  follows it (the kernel's existing record of what replaced what).
  - It keeps the old row's standing unless the form's skeleton changed.
  - Taught, mined and installed rows may be modified. Base rows and catalogue cards may not, as today.
  - A modified installed row is a taught row from then on (1a says what a later install does with it).
- **A filler is read back before it is staged,** as a root is, inside a live root that has a slot it can fill; when
  there is none, teach refuses and says which slot kind has no root. The read passes when one of the example's
  alternatives applies the draft: a draft at a neutral score need not be the first reading.
- **Duplicates and rivals.** A duplicate of a live row of the same unit and skeleton is refused, as for roots.
  Competing with a different live filler is not a refusal: that is what entrenchment settles.
- **Rank.** A taught row has no stated score, so it starts at 0.5: below everything the argument grammar installs, and,
  loading after the generated filler, still tried before leaving the clause whole. It earns its rank through choices,
  up to 0.7 at most, so it can pass an installed row only where that row started low or has been losing.
- The teach body of `mk serve` accepts the new fields.

### The live grammar

The operator asked whether the live grammar should be extended instead of reading with a second grammar at analysis
time. The recommendation: one grammar is the right end, reached in two steps, and this unit is the first.

- **The analysis-time read is needed either way.** The live forms read about a third of what people say; the
  interviewer's notes supply the rest, and a noted statement has no construction reading at all. Only a read of each
  statement's own words reaches all of them.
- **Extending the live grammar changes what it already records.** A capture form's clause slot would be filled by a
  connective, so "because it only works if people run their own nodes" would record the reason "it only works" where
  it records the whole clause today. Every form with a clause slot would have to be taught again to name the slot's
  whole text, which needs part 3. The session fold would have to hang a nested relation under a reason. The growth
  guard would refuse it as it stands ("changes an earlier reading"). And a member check is kept against exact words.
- **It costs time in the turn.** A composed reading takes about a second a sentence, and near ten for a long one,
  while a person waits.
- **Its payoff is a different piece of work:** an interviewer that sees a hedge or a condition and asks about it. That
  deserves its own design.

What this unit does so that the second step is short: one file, one door, stable construction ids, and picks kept per
construction. The same file installs into the live grammar later, and what the picks taught goes with it.

## Proof

1. **Kernel suite.** The kernel's runtime tests pass on the new branch, with and without an engine, with new tests
   for each of 1a to 1e and for part 3: a filler made, and a live construction's form, meaning and affordance each
   modified alone.
2. **Nothing moved for others.** On the kernel's engine tests and on the demo's engine set, every reading has the same
   program and the same diagnostics as before part 1.
3. **The file installs.** `argument/grammar.json` installs with every example passing; a file with one bad row or one
   failing example changes nothing.
4. **The controls.** On the made-up control sets the grammar's readings are at least what the spike measured (24 of 24
   on the brief's controls).
5. **It learns.** With a scripted picker, made-up sentences and a test-only grammar file whose connectives all start
   at one score (the real file already ranks "but" first, so it has nothing to learn there): the first reading of a
   "…because…, but…" sentence is wrong; after picks on other sentences of that kind, an unseen one reads right first.
   And a connective taught as a singleton on top of the installed grammar starts below the installed ones and rises
   with picks.
6. **Real run.** `study analyse` on the present data with Jev picking: the report's numbers above; under five minutes
   added; a second run straight after makes no request and no engine read for this step. Under $0.10.
7. **Pages.** My view and the group page at 1400 and 400 px, light and dark: tags and outlines read well, no console
   entry, no policy violation, nothing sideways.

## Stop rules

- If filling the leftmost slot first changes any reading's program or diagnostics in the kernel's engine tests or the
  demo's engine set, stop and bring it to the operator. A changed order of applied constructions alone is expected.
- If a stated affordance cannot be honoured by the kernel's existing frame parts without a change to the engine
  itself, stop: part 3 then covers form and meaning, and affordance comes back as a question.
- If the install's self-test cannot run without a second engine, stop.
- If the real run's argument step would pass five minutes or $0.10, stop before running it whole.

## Left to the builder

- The names and shapes of the new kernel calls, and where the code sits in `runtime/`.
- How the store keeps the two new counters so that rows without them stay byte-identical, and what the compile cache
  keys on.
- How the install's self-test loads the candidate rows and restores the engine on a refusal.
- How a taught filler's body writes "this slot's whole text", and the names of a teach request's new fields.
- Whether the argument grammar file is written by hand or generated from a short table by a script kept beside it.
- How the snapshot carries a reading's argument so that my view can find its own lines' without the snapshot naming a
  person, and the snapshot's version step.
- The card's exact layout, within the look the UI design set (no new colour, the kinds' words).
- How the kernel's second read of every turn (`comprehend_all`, three analyses), which finds nothing in a one-root
  grammar and took most of the spike's run time, is bounded for the argument grammar.

## Known limits, accepted

- An operator's scope is whatever piece the nesting gives it; it is not checked against a linguistic standard, and
  "I don't think it is decentralized" marks the hedge and the negation without raising the negation.
- A statement whose right reading is a partial one ("I believe in it" is not a hedge) can only be answered "keep the
  statement whole", which drops its other marks.
- A clause piece longer than 200 normalised characters is unread.
- A question is not read.
- The test sentences' right answers are our own annotations.

## Calls made in writing this up, for the operator to check

1. **Part 3, to the operator's definition.** Affordance is read as the kernel's frame: the words that raise a
   construction's frame for the agent. Modifying means naming a live construction and giving only the part that
   changes. Installed rows can be modified, and are taught rows afterwards.
2. **The live grammar comes next, not instead.** This unit reads at analysis time; the same file goes live in the
   next one.
3. What is read is the words of each counted statement's standing reading, the same selection the codes use, not
   whole turns.
4. The score formula: 0.5 as the neutral point, a slow step (0.04 for a first choice, 0.2 at most), scores fixed
   during a run.
5. The picked reading beats every reading it was offered against, not only the grammar's first. This is wider than
   what was said in conversation, so that agreement builds standing.
6. The member check outranks the picker by dropping what a rejected or corrected statement taught; no new button.
7. Terms stay out of this unit.
8. An install replaces only what its own grammar installed, and leaves a row that teach has since modified.
9. An install example pins the first reading; sentences that need a pick are test fixtures, not examples.
10. The first alternative is always `plan`'s reading; "keep the statement whole" is always the menu's last option.
11. Kernel 2.1.0 on a new local branch and worktree, unpushed.
12. A menu of at most six options, operator-scope variants merged, and no question when there is one reading.
13. The report's number covers every kept pick, with one engine read per kept pick in a run that learned something.
14. A command and a library call for install; `mk serve` gains only the teach field.
15. The table and findings are unchanged; the group agent sees the marks.
