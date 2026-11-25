# A grammar of argument that a bonfire installs, and that learns its own order from picks

Design, 2026-11-24. Status: approved by the operator on 2026-11-24 ("ok on the rest"), then amended the same day to two
things he said afterwards: one grammar, not a second one read at analysis time, and the argument laid over the live
reading, which is kept. The amendment is 2a, 2b, 2g, 1e's last point and "One grammar, two layers", and it awaits his
word. Part 3 stands as rewritten to his definition. Nothing here is built. A throwaway spike and a follow-up probe sit
behind it (`.superpowers/sdd/2026-11-18-qualitative-interview-grammar/spike-compose/report.md` and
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
6. On reading with a second grammar at analysis time: "should the live grammar be extended instead?", and then "i dont
   want to do like a half measure and then have to change it again".
7. "can both analysis be complimentary to each other? meaning we dont discard the live one but overlap the frames".

The audience is the team, internally. The standing words hold: fluid and simple; functionally elegant; not a rabbit
hole.

## Goals

1. **A bonfire can install a grammar wholesale.** One file of constructions goes in through a kernel door, checked by
   the kernel, all of it or none of it.
2. **A construction's rank is its entrenchment.** A row carries a score; the score moves with how often the
   construction's reading was the one chosen over a rival's.
3. **The kernel can show its other readings.** For one text it returns every distinct analysis, so something can choose
   among them.
4. **The bonfire's one grammar reads each statement's argument.** The argument constructions are installed into the
   interview's grammar; there is no second grammar. Every counted statement gets its polarity, modality, hedges and
   inner relations. Where the grammar has more than one reading, Jev picks, and the picks entrench.
5. **The reading is visible.** Cards on my view and on the group page show it, the group agent is given it, and the
   report says how often the grammar's first reading was the one picked.
6. **The two readings are layers over the same words.** What the interview records today (a statement's state and its
   exact words) is kept as it is. The argument is read over those words and never replaces them.
7. **Teach can make and modify any part of a construction.** Its form, with as many fillers as it needs, its meaning
   and its affordance; a root or a filler, taught as a singleton, starting at a neutral rank and earning its place.

## Not goals

- **What the interview records does not change.** A form's reading keeps its state and its words. The fold, the member
  check, the table and the categories are untouched. The grammar's relations do not become entries in a person's
  view: what no form reads is still noted by the interviewer, whose judgement of what is a statement stays.
- **The category phrasings stay grammars of their own,** built to read statements into categories, as today.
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
- A statement, a member check's answer or a category that moves because the argument constructions were installed.
- An interview in which a person waits noticeably longer for the next question.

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
- Every plan reports frames: what read which words, from each analysis of the turn, each slot's words as written. The
  kernel's own note on them: a root that reads anything completes every message and silences the partial frames.

**Demo:**

- The interview's grammar is built in memory at every start: the seed's ten forms and the grown ones, each taught
  through the kernel. A reader reads each sentence of a turn with it. A reading's tool steps are its effects (a state,
  what it is about, the words). A sentence no form reads is unread, and the interviewer notes what it holds.
- A replay reads a saved session again under the grammar in hand, so a reading always comes from the present grammar;
  what a person said, what the interviewer noted and what a member check answered are inputs and never move.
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

Where the argument constructions live was a second choice, made after the first draft:

- **A second grammar, built at analysis time.** The first draft. Nothing live is touched. Dropped: the operator called
  it a half measure that would have to be changed again.
- **One grammar, and the argument takes over.** A connective makes the head clause the recorded words and the
  grammar's relations become entries in a person's view. It changes words that member checks were given against, the
  fold and the growth loop, and it replaces the interviewer's judgement of what is a statement.
- **One grammar, two layers.** Chosen (decisions 6 and 7). The constructions are in the interview's grammar; what the
  interview records is kept; the argument is read over the same words. See "One grammar, two layers".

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
    {"id": "cx.reason.mid.because", "unit": "filler", "fills": "clause", "score": 0.65,
     "form": [{"slot": "h", "fills": "clause"}, "because", {"slot": "d", "fills": "clause"}],
     "meaning": [["clause-span", "?w", "?l", "?r"], ["const", "?k", "reason"],
                 ["const", "?c", "because"], ["relation", "?g", "?k", "?c", "?w", "?h", "?d"]]}
  ],
  "examples": [
    {"text": "I support it because it is open.",
     "steps": [{"tool": "statement", "args": {"text": "I support it because it is open"}},
               {"tool": "relation", "args": {"kind": "reason", "word": "because",
                                             "whole": "I support it because it is open",
                                             "head": "I support it", "text": "it is open"}}]}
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

Amended 2026-11-25, with teach's modify (Part 3): the examples are read on the grammar as it will be after the
install. An example whose reading went through a row of this grammar that someone has since taught over is not judged
against its stated steps; the result lists it (`through_taught`) and the install goes on. Any other failing example
still refuses the file. So one local change to an installed row never makes its grammar file impossible to install
again, and the door never certifies a reading the live grammar will not give. A row that replaces a grammar's row, by
modify or by replace, keeps the grammar in its provenance and the record of what it replaced; a choice recorded
against a replaced id counts on the live row its chain leads to.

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

Amended 2026-11-24 after the stop rule tripped in the build (6 of 1388 readings of the kernel's engine tests changed:
five diagnostics name another op index, one partial reading binds less; 394 more list the same predicates in another
order). The test is on only for a grammar that loads a filler holding a clause slot, which is what composes and what
no bonfire before 2.1 can hold. Every other grammar is searched exactly as on 2.0.2. A grammar that does compose may
list a reading's predicates in another order, name another op index in a diagnostic, and bind fewer roles in a partial
reading of a turn it does not read.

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
- it never returns a reading that applied someone else's draft;
- the caller may name the root the alternatives must go through. The first is then the first reading through that
  root (a grammar with other roots may read the same words through one of them first).

**1f. The search is offered only the constructions whose words are in the text.** Added 2026-11-25. The runtime's
text grammar offered every construction at every step of the search, which was unnoticed at ten forms and cost about
16 to 20 ms a step at 140 rows (a 30-word sentence: 5 to 11 s). The engine's other grammars do not do this: PropBank's
33,000 constructions and the kernel's own unit grammar are both supplied by a hash of the words in front of them. The
text grammar gets the same: a compiled construction carries its literals, and for one text the search is offered, in
the order it was offered them before, only the constructions every one of whose literals occurs in that text. A
construction with no literal is always offered. A literal that is not in the text cannot match, so no reading can
change: the proof is the same dump of every engine test's readings as 1c, with nothing different, and it holds for
every grammar, composing or not. See the stop rule in the plan (Task 5b): if the measured gain is small, the time is
going somewhere else and the task reports where instead of building.

### Part 2. Demo: the argument constructions in the interview's grammar

**2a. The grammar.** `src/construction_games/argument/grammar.json`, a `kernel-grammar/v1` file named `argument`. It
is installed into the interview's grammar, the one grammar the bonfire has. Every build of that grammar (the server's
at its start, an analysis's, a replay's) installs the file into the fresh store first and then teaches the seed's
forms and the grown ones as it does today. So the file's examples are checked against the file alone, and what the
forms are does not decide whether it installs.

Its tools are three of its own, added to the interview's catalogue:

- `statement(text)`, for the root;
- `relation(kind, word, whole, head, text)`, for a connective: the kind (reason, condition, objection, example), the
  person's connective word, the whole clause it spans, its head clause and its dependent clause, each as written;
- `mark(kind, word, clause, scope, rest)`, for an operator.

No argument row calls one of the seven state-change tools, and no form calls one of these three. So a form's steps
and an argument's steps can never be taken for each other.

Its rows:

- one statement root, `{S:clause}`, which reads any statement. It has the lowest score in the file, so a form with any
  literal of its own is preferred to it. Amended 2026-11-25: there is no second root for a statement before a final
  mark. The build found that such a root takes every sentence that ends in a mark from a form that ends in a literal
  ("onboarding is too slow." from `{X} is too slow`): the kernel reads a text again without its final mark only when
  no root reads it with the mark, and that root always does. Without it the kernel's own second read does the work,
  and there the form is preferred. The cost is that a statement ending in a mark is read twice;
- connectives as clause fillers with two clause slots: because, since, so, if, unless, only if, as long as, when,
  until, but, although, for example, for instance, and the frames "the reason is", "an example is", "it depends on
  whether";
- operators as clause fillers that emit a `mark`: negation (not, n't with a straight and a curly apostrophe, never,
  no, nobody, nothing, none), modals (can, could, may, might, must, should, would), hedges (I think, I believe, I
  guess, maybe, perhaps, probably, in practice, sort of, kind of).

**Every argument filler refers to its own whole span.** (The spike's connectives referred to their head clause; its
operators already referred to their span.) So a slot holds the same words whoever fills it: `because {Y:clause}`
records the clause as written, with or without a connective inside it. This one rule is what keeps the two layers
apart. The outline is built from the spans the steps name: a relation hangs under the relation whose head or text is
its `whole`.

Starting scores state the order the spike found to work: the comma-led "but" highest, then the other connectives,
then operators, all between 0.6 and 0.75; the statement root at 0.2. Its examples are the spike's 24 control sentences
and those of the five nesting sentences that this order reads right at first sight. The nesting sentences no order
reads right first (the same two connectives nested opposite ways; one connective used twice) are not examples: they
are the fixtures of the pick tests. Words the probes found missing (when, the three frames) are in from the start.

**2b. Reading.** One grammar reads in two places.

*At the turn,* live and in every replay. The reader walks a sentence's plan as it does today and sorts the steps by
their tool:

- state-change steps are the reading's effects, exactly as today. An answer form's gate (it counts only when its state
  was asked) looks at those steps alone;
- argument steps are not effects. They say what the grammar noticed in the sentence (2g);
- a sentence whose reading has argument steps only (the statement root read it and no form did) is unread for the
  session, as it is today: it is in the interviewer's list of unread sentences, and the growth loop still sees it as
  a gap.

So every reading, entry, receipt's grammar and member check comes out as it does now. A receipt names the forms in
`constructions`, as before, and the argument rows that applied inside a form's slot in a field of their own,
`argument_constructions` (the operator's decision, 2026-11-25; the reader tells the two apart by the installed file's
row ids). So the table's and the findings' construction names, the group page's activation record, a member check's
grades and the growth guard's comparison see the forms alone, as before this unit. The table and the findings carry the
argument rows beside them (an older snapshot reads with none), and the group page's "How it was read" shows them on a
line of their own, "Argument", only when there are any.

A long sentence is read in pieces (the operator, 2026-11-24: "can we split long sentences into statements?"). The
grammar's search slows steeply with a sentence's length: a 70-word statement passed the engine's timeout in the probe
and cost the whole turn. So a sentence of more than 240 characters is cut at the clause mark nearest its middle (a
comma, semicolon, colon or dash), again until each piece fits, and each piece is read as a sentence of its own. Up to
240 characters a sentence is read whole, so what a form records from it does not change: 240 is past the longest
sentence a one-slot form can read today. The reader also reads the first analysis only, and engines start with a
longer timeout.

*At analysis,* for the argument that is kept and shown. `study analyse` gains one step, on the head grammar it has
already built, after the sessions are replayed:

1. For each counted reading (the reading that stands for each counted statement: the same selection the codes use)
   that has no argument kept under this grammar file's hash, read its words, as the person wrote them, through the
   statement root, and ask for the alternatives through that root.
2. Turn each alternative into an outline: the statement, its marks, its relations, nested, in the person's own words.
3. One outline: keep it. More than one: the picker chooses (2c).
4. Keep the result in `argument.json` under the data directory, written whole and atomically, under the same key as
   the reading's codes.

The words of a statement are read on their own, and not taken from the turn's reading, for two reasons: most
statements are the interviewer's notes, a span of a sentence that no form read; and the pick needs the alternatives,
which the turn's one reading does not hold.

A reading is read once per grammar file. An analysis with nothing new to read asks no model and reads nothing on the
engine for this step. A reading left unpicked because the pick failed is tried again next time, as an uncoded reading
is; one cut short by the deadline is not (it would be cut short again), nor one that cannot be read (2d). A reading missing its argument counts as work,
so the first analysis after this lands reads every statement.

A grammar version's hash still covers its forms alone, so the versions already saved under a data directory stay
valid; the argument file is named beside it by its own hash (2e).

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
  connective used twice: no score can split it, which is why the pick itself is kept). As built (2026-11-25): two
  paths part ways at the deepest slot that is, or holds, every slot where they differ, and the pair is the
  construction each has there. Read literally, "the first slot that differs" can never hold one construction on both
  sides, and on a connective used twice it would set the connective against the generated filler; this reading gives
  nothing there, as intended. Two readings that differ in two separate branches under one shared construction give
  nothing either. An offered option stands for every reading merged into its outline (readings that differ only in
  how operators nest). So against each other offered option, the pair is taken from the two readings, one of each
  option, that part ways deepest; a tie goes to the grammar's order. Otherwise a pick of "but" over "because" in a
  sentence that opens with a hedge could credit the hedge, an order the picker never chose between.
- **A construction the picked reading itself uses does not lose.** Amended 2026-11-25, from the real run. When the
  two readings part ways over which of two constructions is outermost, the picked reading usually still applies the
  other one deeper in ("because" outermost with "can" inside its clause, against "can" over the whole). The pick then
  says where that construction goes, not that it is wrong, so the winner gains one and nobody loses. As first built,
  the other lost one each time: on the present data eleven picks took "can" below the generated filler, the search
  then left its clause whole, and the grammar's first reading matched the pick for 4 of 11 statements where it had
  matched 10 of 11 before any pick was folded. With this rule it stays at 10 of 11. A construction loses only when
  the picked reading does not use it at all, or when "keep the statement whole" is picked. The rule is applied when
  the kept picks are folded, so picks already kept are folded the new way without asking again. Its cost: a
  construction can pass a rival that both readings use only by its own wins, so a taught one (0.5, at most 0.7)
  passes an installed one only where that one started at 0.65 or lower.
- **Nor does one of a family the picked reading uses.** Amended 2026-11-25 by the final review. A family is a kind and
  a word: the rows of one connective or one operator in each of their shapes and positions ("if" as `{h} if {d}`,
  `if {d}, {h}` and `if {d}`; "can" in the middle of a clause, at its start, at its end). Where two readings use the
  same word in two shapes, the pick says where it attaches, not that the word is wrong, so the other shape does not
  lose either. As built: the picked side's families are the (kind, word) of every mark and relation of the kept
  outline, at every depth (already on disk, so kept picks fold the new way with no question); a loser's family is read
  from the installed file's own row (the constants its meaning binds the kind and the word to), not from the table
  that writes the shipped file and not from its id, so any file works; both are compared lowercase. A loser that is no
  row of the file (a taught row, the generated filler) is its own family: it is spared only when the picked reading's
  path holds it. A pick of "keep the statement whole" holds no mark and no relation, and folds as recorded. The rule's
  number is 3 (`argument.read.FOLD`: 1, every loser loses, as first built; 2, a loser on the picked path does not).
  A snapshot folded by another rule makes the next analysis due only when the kept picks fold otherwise by the current
  one; when they fold alike, the snapshot's rule number alone is brought up to date.
- **The longest connective is one option.** Amended 2026-11-25 by the final review. "Only if it is open" is read as
  `only if {d}` and as `{h} if {d}` with "only" as the head, whose outlines differ only in the connective's word. Two
  outlines are one option when they differ only so: a relation of one kind in each, over the same clause, one's word
  holding the other's as whole words ("only if" and "if"). The option shows the outline with the longer connective,
  whichever the grammar read first, so no question is asked for the pair and no pair parts the two (the menu does it,
  2c, before any pair is taken); a statement kept with no question, or left unpicked, keeps that option's outline, and
  "now" compares the option the grammar's first reading is in. Nor does the fold debit one connective for the other
  (part of rule 3, completed after the re-review): a loser whose family has the kind of a mark or relation of the
  picked outline, and a word that holds that one's or is held by it as whole words, does not lose. So a pick of a
  third outline over such an option, whose pair is taken from the option's earliest member (which may be the "if"
  reading), leaves the "if" row whole, and so does a pick kept before the menu merged the two, either way round.
- **A statement that cannot be read gives nothing.** When the reader's search for a statement's readings raises
  anything but an engine fault, or the reader leaves out the grammar's first reading, the statement is kept bare as a
  cut-short read is: not picked (kept as the grammar's first, bare), no pair, not read again under the same file (it
  would fail again), and counted with the cut-short ones in the report, not with the unpicked ones. The type of what was raised is logged, never its message (it can quote the
  statement). An engine fault still ends the analysis, with what was read kept.
- **One question per wording.** Two counted readings with the same words in one analysis (two people, or one person in
  two sessions) are read for their argument once and asked once; each key keeps its own pick, counts as a pick of its
  own and folds its pairs. The re-read for "now" (2e), in a run that learned something, is per key: a picked wording
  two keys share is read again once for each.
- **Agreement counts too.** When the picked reading is the grammar's first, it still beats the others it was offered
  against. So a construction that usually wins builds up standing, and one stray pick does not sink it.
- **A person outranks the picker.** Pairs are folded only from readings that still count. A statement the person
  rejected or corrected at their member check gives nothing.
- **Reproducible.** Every build of the grammar, the server's as well as an analysis's, starts from the file's scores
  and folds every kept pair for this grammar file. So the scores are a function of the file and the kept picks, and
  the interview reads with what the picks have taught. Scores do not move during a run: every new reading in one
  analysis is read under the same scores, and that run's pairs count from the next build. As built (2026-11-25): an
  analysis replays the sessions on the file's scores, because which statements count is known only after the replay,
  and folds the kept pairs before it reads arguments; the server folds the pairs the last analysis's snapshot
  carries. What the interview records cannot differ between the two (no pair names a root, and a slot holds the same
  words whoever fills it); the construction names in a receipt and the notices can.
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

**2g. What the interviewer is told.** After each turn the interviewer's context gains what the grammar noticed in the
person's sentences, beside the list of unread sentences it already gets: for each sentence, the kinds found and the
person's own word for each (a negation; "would"; "I think"; a condition after "if"). One sentence of instruction: it
may ask about a hedge or a condition when that serves the interview. There is no new move and no new state, and
nothing more is logged: any replay computes the same notice from the turn. The interview page does not show it.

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
- **A taught filler refers to its own whole span,** which its body may name (`{X}`), beside the words of each of its
  slots. A filler's slot may not be named X. So a taught filler keeps the rule of 2a: a slot holds the same words
  whoever fills it.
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
- **Rank.** A taught row has no stated score, so it starts at 0.5: below every filler the argument grammar installs, and,
  loading after the generated filler, still tried before leaving the clause whole. It earns its rank through choices,
  up to 0.7 at most, so it can pass an installed row only where that row started low or has been losing.
- The teach body of `mk serve` accepts the new fields.

### One grammar, two layers

The operator asked for one grammar ("i dont want to do like a half measure and then have to change it again") and for
both analyses to stay ("we dont discard the live one but overlap the frames"). This is how they fit.

- **Layer one, the view.** What a form or the interviewer records: a state, what it is about, the exact words. The
  fold, the member check, the table and the categories are built on it. Nothing in it changes.
- **Layer two, the argument.** What the grammar reads inside those words: marks and inner relations. New.
- **They meet on the words.** A statement is the same span of a turn in both layers. The argument never changes a
  statement's words or its state, so a member check still holds against the exact words it was given for.
- **One grammar gives both.** The forms and the argument constructions are rows of the same store, read by the same
  engine in the same search. A form reads "because it only works if people run their own nodes" as a reason, with the
  clause as written; the connective inside that clause applies in the same reading.
- **In the kernel's terms these are frames over the same words.** A plan already reports a frame for each analysis of
  a turn, with each slot's words as written. The form's frame and the argument inside its slot overlap; neither
  replaces the other.

Why this does not cost what the first draft said going live would cost. That list (every form with a clause slot
taught again, the fold changed, the growth guard refusing, member checks orphaned) came from letting a connective
change what a form records. With every argument filler referring to its whole span (2a), a slot holds the same words
whoever fills it, and nothing recorded moves.

Two things stay apart, knowingly:

- **The argument that is kept is read from a statement's own words, at analysis.** Most statements are the
  interviewer's notes, and the pick needs the alternatives (2b). It is the same grammar; it is a second read.
- **The category phrasings** are grammars of their own, as today.

One thing to know about the statement root. It reads any sentence, and the kernel warns that such a root silences the
partial frames of a turn. In the demo nothing uses those partial frames, the forms are preferred to the root, and a
sentence only the root read is still unread for the session. A bonfire whose agent relies on partial frames would
install its argument constructions without that root.

What can be added later without changing any of this: the grammar's relations placed as entries in a person's view
where the interviewer notes them today, and the marks shown during the interview.

## Proof

1. **Kernel suite.** The kernel's runtime tests pass on the new branch, with and without an engine, with new tests
   for each of 1a to 1e and for part 3: a filler made, and a live construction's form, meaning and affordance each
   modified alone.
2. **Nothing moved.** On the kernel's engine tests and on the demo's engine set, every reading has the same program
   and the same diagnostics as before part 1. And with the argument file installed, the demo's made-up sessions and
   (the controller's run, counts only) every saved session replay to the same readings and the same entries as without
   it: the same state, about, words, status and member-check answers, by the comparison the growth guard already makes.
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
8. **The interview.** A made-up turn with a hedge and a condition: the interviewer's context names both, and the
   turn's entries are what they are today. The time a turn's read takes, before and after, is measured and reported.

## Stop rules

- If filling the leftmost slot first changes any reading's program or diagnostics in the kernel's engine tests or the
  demo's engine set, stop and bring it to the operator. A changed order of applied constructions alone is expected.
- If a stated affordance cannot be honoured by the kernel's existing frame parts without a change to the engine
  itself, stop: part 3 then covers form and meaning, and affordance comes back as a question.
- If the install's self-test cannot run without a second engine, stop.
- If the real run's argument step would pass five minutes or $0.10, stop before running it whole.
- If, with the argument file installed, a sentence that a form or a reply row read before reads differently (another
  state, other words, or unread), and neither the statement root's score nor the order of loading restores it, stop.
- If reading a turn takes more than two seconds a sentence at the median on the made-up interview set, or ordinary
  sentences would have to be cut short by a deadline to stay under that, stop and bring the numbers.

The last two are checked first, on the spike's patched copy of the kernel, before anything else is built.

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
- How the kernel's further reads of every turn (`comprehend_all`'s three analyses, and its read of each bound role on
  its own), which took most of the spike's run time, are bounded now that the statement root is in the grammar every
  turn is read with.
- Whether the analysis's argument step runs before the category grammars are built on the engine, or after them on
  the head grammar built again.
- How a build is given the kept pairs (the server's start reads them from the data directory too).
- The exact arguments of `relation` and `mark`, as long as each step names the spans the outline is built from.
- The wording of the interviewer's one sentence of instruction, and how the notice is laid out in its context.

## Known limits, accepted

- An operator's scope is whatever piece the nesting gives it; it is not checked against a linguistic standard, and
  "I don't think it is decentralized" marks the negation alone, without raising it: a hedge is a phrase as written
  ("I think"), and that phrase is not in "I don't think" (corrected 2026-11-25 from "marks the hedge and the
  negation", which the build showed the phrase rows do not do).
- A statement whose right reading is a partial one ("I believe in it" is not a hedge) can only be answered "keep the
  statement whole", which drops its other marks.
- A clause piece longer than 200 normalised characters is unread.
- A statement with many marks and connectives is read bare. Every operator is a two-slot filler, so several in one
  clause nest in every bracketing, and the search runs out of its nodes before it finishes one: on made-up statements
  of 30 words with six to eight such words the first reading has no mark and no relation (about 3 s at the turn,
  about 13 s at analysis, where it is kept as cut short). On the present data no counted statement passes 20 words:
  50 statements took 10 s in all, one was cut short (measured 2026-11-25, counts only). If longer statements become
  common, the cheapest fix is in the grammar file, with one small kernel change (checked 2026-11-25 by reading the
  compiler, not run): a mid-clause operator is written `{a:clause} not {b:clause}`, and its LEFT slot being a clause
  slot is the whole blow-up. With a left slot of a kind only plain words fill (a new slot kind: `np` and `name` bring
  their own fillers), every operator is still marked and several in one clause nest one way, the leftmost outermost.
  What goes is the choice between two orders of the same operators; an operator against a connective is still a
  choice. A mark as a feature on its clause (FCG's own design) is not expressible with the compiler's three shapes: a
  root or part takes its words out of the text and a filler must consume its span whole.
- One pick is kept per statement. A statement read under a new argument file replaces what was kept under the old
  one, so going back to an earlier file reads those statements, and asks the picker, again.
- A taught connective never comes first over an installed one that both readings use. On the shipped file every
  connective starts at 0.70 or 0.75, and a taught one starts at 0.5 and stays below 0.7 however often it is picked: a
  construction the picked reading itself uses does not lose (2d), so it passes such a rival by its own wins alone. It
  can pass the operators (0.6) after three picks (two wins a pick: 0.5 + 0.2 × 6/10 = 0.62; two picks only tie at
  0.6). Goal 7 and decision 3 hold in that sense only: the kept pick still shows the reading the picker chose.
- A question is not read.
- The test sentences' right answers are our own annotations.

## Calls made in writing this up, for the operator to check

1. **Part 3, to the operator's definition.** Affordance is read as the kernel's frame: the words that raise a
   construction's frame for the agent. Modifying means naming a live construction and giving only the part that
   changes. Installed rows can be modified, and are taught rows afterwards.
2. **One grammar, two layers.** The argument constructions are rows of the interview's grammar. What a form records is
   kept, because every argument filler refers to its whole span. The grammar's relations do not become entries.
3. What is kept and shown is the argument of each counted statement's words, the same selection the codes use, read
   through the statement root at analysis: a second read by the same grammar.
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
16. The argument rows call three tools of their own, never the seven state-change tools.
17. A sentence only the statement root read stays unread for the session, so the interviewer's notes and the growth
    loop work as today.
18. The interviewer is told what the grammar noticed in each turn and may ask about it; no new move. This is the one
    thing in the amendment that changes how the interview behaves, and it can be cut without touching the rest.
19. A grammar version's hash still covers the forms alone; the argument file is named by its own hash. Saved data
    stays valid.
20. The file installs before the forms are taught, at every build, and every build folds the kept picks.
