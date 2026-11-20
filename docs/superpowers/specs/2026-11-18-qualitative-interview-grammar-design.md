# Qualitative interview grammar: design

Date: 2026-11-18. Status: draft for approval. Audience of the demo: the Bonfires team.

## Amendment 2, 2026-11-20: two phases

Decided by the operator: "to simplify this whole thing just like in qualitative research we should have 2 clearly
defined phases. the interview is trying to get the data out through elicitation where the agent will use the grammar
to navigate the conversation the user is proposing. then when thats finished we do a analyisis phase where we extract
insights from the corpus as a whole"; "what i want is to simplify the build".

This section wins over everything below it, including the amendment that follows.

### Phase 1: the interview (elicitation)

A person talks about a topic and leads the conversation. The interviewer uses the grammar to navigate it: the
grammar's forms read each turn, and the interviewer may note a reading they missed, for one purpose only — to know
where the conversation is on the map of the topic (which states are touched, thin or empty) and decide where to go
next. A question may carry the person's own words. Nothing is put back to the person for approval, no reply is
interpreted as a judgement of a reading, and the person does not see an analysis of themselves while they talk. The
session ends when there is nothing left to ask, the budget is used, or the person says they are done. The transcript
is the data.

### Phase 2: analysis (the corpus as a whole)

After interviews, one analysis step reads all the sessions together: it grows the grammar from what the forms could
not read, until a pass adds nothing new; sorts the readings into the literature's categories and the ones the group
adds; builds the findings; and gives the group agent the material for its account. Asking the group reads the
latest analysis and says when it was made.

### The member check comes after analysis

Each person can open their view — how we have understood them, in their own words — and mark any line "not quite",
with what they would say instead. That is recorded on their sessions; the next analysis leaves out what they
rejected, reads their corrections, and learns from it which constructions read people well.

## Amendment, 2026-11-20: the purpose is qualitative research

Decided by the operator: "we dont need the interviewee to parrot back the statements but understand whats the
understanding of the topics starting from the context we've built"; "this needs to be functionally elegant not
encoumber ourselves with arbitrary goals"; "the purpose of this is to do qualitative research".

It amends "Interview loop", both "The agent and the harness" sections, "Findings" and "Evaluation of the final
agent" below. Where a section below and this amendment differ, this amendment wins.

### What the demo is for

A team learns how a group of people understand a set of topics. The bibliography gives the starting context: what
can be held about each topic (categories under seven states). The interviews find out what each person means, where
they stand, why, under what conditions, and how it links — and the result is an interpretive account of the group's
viewpoints, with their depth and their tensions, that a reader can trace back to what people said.

Trust comes the way it does in qualitative research: an audit trail (every reading keeps the person's own words it
came from), one member check (the person sees their view at the end and corrects it), and description thick enough
to judge. Not from asking people to confirm sentences, and not from counting.

### Interview

1. The agent explores; it does not verify. It uses the seed's map — topics × states, and the categories under them —
   to decide what to ask next: what is not yet said, what is thin, where the person's view sits against what the
   literature holds. It follows the person's thread and brings their own words into the next question (uptake).
2. No check moves. The kernel's forms and the agent read each turn silently. A reading is a state, a place in the
   person's tree, and the exact span of their words.
3. One member check, at the end: the person sees their view as a tree in their own words and says what is wrong.
   What they reject is removed or corrected; nothing else is asked of them.
4. A reading stands on its source span. It is part of the person's view from the moment it is read, unless they
   reject it at the member check.
5. Growth is unchanged in purpose: what the person accepts or rejects at the member check grades the constructions
   that read it; the batches propose forms from what the agent had to read itself.

### The account of the group

1. The group agent writes prose about understanding: for a topic, the viewpoints present, how each reasons, where
   they follow the literature's categories and where they depart, what conditions and links people draw, what
   nobody addresses. Numbers are support, not the point; a small group is described, not tallied.
2. Every paragraph points at the records it rests on. A record is one exact, harness-rendered statement of a
   finding (what Task 13 built), and behind each record are the readings and their spans. The page shows the prose,
   and under it, on request, the records and the trail.
3. A paraphrase can drift from its records. That is an accepted limit; the trail is how a reader checks.
4. Privacy is unchanged: no names, opaque ids, no contributor's words in the group account; a person's own words
   appear only in their own view.

### Evaluation

The questions are a qualitative researcher's: does each person recognise their view (member check: right / partly
/ wrong); does the account of the group cover the viewpoints present and their reasoning; can a reader follow any
claim to its records; did the grammar grow to read more of what people say.

## Intent

Show, inside the team, that sensemaking over qualitative material can be fluid and simple when a grammar does the
structural work. People talk to an interviewer, which is an agent such as Hermes. A construction grammar is that agent's symbolic
harness: constructions that fire on what a person says fill a per-person graph of states, bring cited meaning into
the agent's context, and set which questions the agent may ask and which states it may fill. The grammar is written as a seed before the first
interview and grows automatically in batches. At the end, one agent represents the group's different viewpoints,
knows how developed each is, and can only say what the graph supports.

The demo's subject is what people think about Ethereum, decentralization and cosmolocalism. Carlos has no prior view
on what it should find; the requirement is that the method be principled, meaning each design choice traces to a
source. The design is therefore topic-agnostic, and the subject supplies only the three topics and the first forms.

What counts as success is left loose on purpose (Carlos: "catching qualia is quite undefined on purpose"). The one
stated test: an agent wearing the findings as ground truth should feel deeper than a surface-level understanding of
the subject. Beyond talk, the same grammar should organise written material on the subject, such as books or
Vitalik Buterin's blog posts.

## Goals

0. An agent given the grammar and its findings feels deeper on the subject than the same model without them.
1. Parse unstructured talk into relevant structure. The grammar reads what it can, replayably; the agent reads the
   rest inside limits the grammar sets, and every such reading is recorded and confirmed by the person.
2. Produce one agent that represents the group's range of viewpoints.
3. Make the grammar the verifiable harness for that agent: what it may ask, what it may claim.
4. Grow the grammar automatically from a seed, with no human review of intermediate rounds.
5. Extract findings (consensus, divides, viewpoints and the other types in "Findings") by query, not by a model.
6. Organise written material on the subject with the same grammar, so the agent can place a text's positions beside
   the group's and point to the passage.

## Non-goals

- The network: nodes, stake, chain, adoption between Bonfires. One Bonfire; receipts are plain records.
- Voice. Text first.
- Interpretive analysis. The system finds patterns; deciding which matter stays with the team.
- Changing the kernel. The build runs on memory-kernel 2.0.1 as pinned in this repo.

## Anti-goals

- An agent that states a view nobody gave, a count that is not in the data, or a quote nobody said.
- Simulated participants. Every position comes from a person's own words.
- A form to fill in. Order is free; the person talks.
- Raw transcripts leaving the Bonfire. Outside, only what constructions afford is visible.
- Pressing people for depth. Depth is reported, never optimised.

## Constraints found

From `docs/findings/05-what-loads.md` and a throwaway spike run on 2026-11-18 (kernel 2.0.1, runtime engine, a
two-tool catalogue, no model):

- `teach` then `confirm` stages a phrase and makes it live. Taught forms take noun-phrase slots only.
- An effect must call a catalogue tool. New verbs enter only through the catalogue.
- Slot kinds are closed to five: np, name, clause, time, verb.
- `{X} is too slow` and the two-slot `{X} is too slow because of {Y}` both went live; the second compiled to two steps.
- A turn planned a tool step whose arguments were the slot texts; applied to a state record, it filled a position and
  opened its reason.
- Replayed against an inventory without the construction, the same turn was `unread`.
- A turn nothing reads returns `unread`: the gap record exists already.
- The store keeps `uses_ok` and `uses_failed` per construction and counted a failed use on its own.
- Slots are greedy: "I think the review process is too slow" bound the target as "I think the review process".
- A mined row with a clause slot bound both roles on "…because nobody owns it" but the reading was incomplete. Cause
  unknown.
- A taught row cannot be removed from a store, only replaced. Replay runs against a second inventory.
- The agent cannot speak through the grammar (formulation renders only a normalised form).
- The runtime engine turns random construction order off (`runtime/engine.py`), so reading is deterministic.

## Approaches

**A. An interview world on the kernel runtime (chosen).** An interview catalogue; taught and mined constructions
whose effects fill and open states; standing moved by the person's reply. Reading is model-free and replayable.
Limited by the five slot kinds and by surface forms.

**B. The engine's own learner.** A model annotates frames per batch and the engine's PropBank learner makes
constructions beside the base grammar. Closest to grammar learning in the FCG sense and without the slot limit, but
untested at scale, with no rule for which competing reading wins, and no effects.

**C. A model extracts opinions into a store.** Fastest, but a model checks a model, which is the prior art.

Carlos chose A, built around the state model below, with the spike first. Within A he chose surface forms grown
from a written seed over reading with the PropBank grammar. B is the fallback if coverage stays low (see Risks).

## The agent and the harness

Carlos, correcting an earlier draft that had no model reading the interviews: "this would be run with an agent like
hermes using the grammar as a symbolic harness the grammar by itself doesn't get us all the way".

The interview is run by an agent. The grammar does not replace the agent's understanding; it bounds and records it.
There are two ways a state gets filled:

| | Construction-read | Agent-read |
|---|---|---|
| Who reads | a construction fires on the turn | the agent, on a turn or part of one that no construction read |
| Allowed when | always | only for a state the grammar has open, and only with a span copied verbatim from the person's turn |
| Recorded as | a receipt: constructions, grammar hash, span | a ledger entry: the agent's model, the state, the span |
| Replay | recomputed from the turn and the grammar | not recomputed; it is an input, like a person's "yes" |
| Counts in the table | on reading (confirmed when the person agrees, at a check or at the recap) | only once the person confirms it, at its check or at the recap |
| Feeds growth | its reply moves the construction's standing | a confirmed one is a labelled example: this text made this state change |

This is the rule of the protocol paper applied here: "Where a model settled a choice the grammar left open, the
choice is recorded in the receipt, or the use is not counted."

What the harness gives the agent on every turn: the fills constructions made; the cited meaning of the constructions
that fired; the open states; the state to ask about next; the person's own words to carry into that question; when
an explicit check is due; and, at the end, the lines of the recap. What the harness refuses:
a fill for a state that is not open; a span that is not in the person's turn; a question about a state that is not
open. What the agent adds: understanding of talk the grammar cannot read yet, natural wording, and judgement about
tone and when to stop.

The measure of the grammar maturing is the share of fills that were construction-read, per batch. It starts low and
should rise as agent-read fills are mined into forms.

The target runtime is Hermes with the kernel plugin (`/home/at0x/Vaults/Bonfires/hermes-kernel`), where a taught
phrase is read out of a message, its steps run as Hermes tools, and each step is written to a ledger. One thing in
that plugin conflicts with this design and must be handled: it keeps one memory for the whole install, recallable by
anyone who can talk to that Hermes. Interview talk must not enter that shared memory.

## The unit

A construction pairs a form (a pattern over what is said), a meaning (what it brings into the context window) and an
effect (what it makes available). A construction that matches does not act; it makes an action available. This is
the definition in `paper-value/sections/constructions.tex`. The demo uses three layers of construction:

| Layer | Reads | Effect |
|---|---|---|
| Capture | a person's turn | fill a state, open its children |
| Category | a fill's text | assign the fill to a shared category |
| Finding | a question to the agent | bring one finding into context; allow the agent to state it |

## Works compressed into constructions

Carlos: "mine constructions that compress the works as cited meaning in the construction object … the construction
as a functional unit". A work enters the grammar as a set of constructions, each a small publication of one thing
the work says:

- **Form**: the phrasings by which that claim or term is expressed.
- **Meaning**: the compressed statement of what the work says, written by a model, held in the construction object
  with its citation: the work, the passage, and the hash of the verifying quotation.
- **Effect**: the state change it makes when a person says it (fill a position, a reason, a meaning) and, for the
  agent, permission to state the cited claim.

What this gives:

- When a person's words fire such a construction, the receipt names it, and the work's cited meaning enters the
  agent's context. The agent then knows which work the person is echoing, whether or not the person does.
- Two works that define one term differently are two constructions with the same form. That is a contested term,
  visible as data.
- Each construction's origin is its work, so counting which constructions fire in the interviews measures which
  works' ideas are alive in the group's talk. This is the uptake measure of the paper, applied to a bibliography.

What a second throwaway spike showed (kernel 2.0.1):

- A construction whose meaning holds the claim as a constant compiles, and the spec's `provenance` field stores the
  citation.
- Claim-level constructions are roots, and roots fire (first spike). The cited meaning can ride on them now.
- A term-level construction is a filler for one word. It fires when the word, taken alone, is tagged as a noun:
  fillers for "ethereum" and "decentralization" applied inside "{X} is too slow" and were named in the reading.
- It does not fire when the word alone is tagged as a verb. The kernel normalises a filler's literal in isolation,
  and on the small spaCy model "stigmergy", "cosmolocalism", "localism" and "rollups" alone come out verb-marked
  (`⟪stigmergy⟫`), while inside a sentence they are plain nouns, so the pattern never matches. With the compiled
  pattern rewritten to the unmarked word and added to the engine, the "stigmergy" filler applied.
- The kernel gives one-word parts a second, as-written reading for this case and gives fillers none. The build
  therefore rewrites a term filler's pattern to the unmarked word after compiling and adds it to the engine after
  each load. The proper fix is the kernel's and is out of scope here.
- A term filler matches only when the slot's text is exactly the term. "the ethereum" went to the determiner filler,
  and a modified term ("Ethereum's roadmap") will not match. Those cases fall back to matching the bound text
  against the seed's terms outside the engine.

## The seed

Written before the first interview and compile-checked. Its structure is fixed here; its content comes from a
bibliography (Carlos: "using bibliography as a way to structure the seed grammar"). Q methodology draws its
statement pool from the literature and directed content analysis takes its first codes from prior research; this
follows both.

- **States**, per person and topic: `meaning` → `position` → `reason` → `example`; beside `reason`, `objection`;
  under `position`, `condition` and `link` (to a position on another topic). An `objection` is a person's objection
  to a position category, whether they hold that position or not.
- **Catalogue**: one tool per state change (`mean`, `hold`, `ground`, `object`, `exemplify`, `qualify`, `link`), each
  taking the topic or target and the filling text.
- **From the bibliography, by synthesis and not by extraction** (amended 2026-11-19). A first run asked a model for
  constructions chunk by chunk; it returned accurate summaries of each chunk ("Stage 2 means {X}"), which no
  interviewee would say and which no two works share. The method is now top-down, as Q methodology builds a
  structured sample from a concourse:
  1. *Read whole.* A reader takes a whole work (or a large part) and answers one question per cell of the grid,
     topic × state: what does this work hold here? At most three per cell; an empty cell is an answer. Each entry is
     a view people could hold or reject in conversation, in the reader's words, with one verbatim quotation and two
     or three ways a person might say it aloud.
  2. *Verify.* Every quotation is checked against the text by exact match; an entry whose quotation fails is dropped.
  3. *Merge across works.* The same view in several works becomes one category citing each; the set is cut to a
     comparable size per topic; every reason, objection, condition and link hangs under a position kept; thin cells
     are reported as gaps in the literature, never filled by invention.
  Carlos, 2026-11-19: "why don't we do it ourselves, let's send out a fleet of readers and come up with the grammar
  in this session" — the readers and the merge were run in the working session, not through an outside model.
- **The bibliography supplies what can be held; people supply how it is said.** Sentence forms are not mined from
  books. The forms that read a turn are a small generic set tied to the states (`{X} means {Y}`,
  `{X} matters because {Y}`), and a category carries spoken phrasings that the category grammar matches against a
  fill's words. Both grow from the interviews.
- Every seed category cites at least one passage, and each quotation is verified against the text by exact match. A
  category may cite several works.
- Every seed construction records the work or works it came from as its origin.
- The seed declares which position categories oppose each other, each pair citing where the literature sets them
  against one another.
- The bibliography is a research decision. The list is recorded as part of the Bonfire's purpose.

## Bibliography

**Core, fixed by Carlos, held locally in `/mnt/ssd/at0x_relocated/Downloads`:**

- *Ethereum Localism*, essays collated by the Open Machine with support from Kevin Owocki and Gitcoin, dated 21.2.25
  (`ethereum-localism.pdf`). No public licence statement was found; its colophon is the authority.
- Heather Marsh, *Binding Chaos* (2013 edition, CC BY-NC-SA 3.0; `Binding Chaos.pdf`). Quotations cite this edition.
- Heather Marsh, *The Creation of Me, Them and Us* (epub).
- Vitalik Buterin's blog (`Vitalik -Blockchain- Blogs.txt`, `Vitalik _General_ blogs.txt`; newest post seen July 2025).
- Vitalik Buterin, *Proof of Stake* (2022). It holds essays that were never on the blog, including "The Meaning of
  Decentralization" and "Credible Neutrality".

**What the core lacks** (from `/home/at0x/Vaults/Bonfires/reports/Seed grammar bibliography.md`): it is five
advocates. It has almost no critics; none of the production-sense cosmolocalism the term was borrowed from; and
nothing after mid-2025, when Ethereum's institutions largely replaced "decentralization" with "trustless", the
"walkaway test", "sovereignty" and CROPS. Marsh has no published critic, and she opposes peer-to-peer trade and
Bitcoin, so she already stands against parts of the other core works.

**The seed uses the core alone.** Carlos expects the critics to arrive through the interviews ("the critics are
going to be plentiful on the interview side"). Critical positions will therefore land outside the seed's categories,
be reported as outside the literature, and enter the grammar through batch growth; opposition pairs will come mostly
from people's own objections. Two gaps the interviews will not fill are the production sense of "cosmo-local" and
Ethereum's vocabulary after mid-2025.

**Supplement, not included, available if those gaps matter**, ranked in that report: Buterin's posts after mid-2025; the
Trustless Manifesto with the Ethereum Foundation Mandate; Schneider 2019; Kostakis et al. 2015; Robra et al. 2020;
Freeman; Schismenos et al. 2020; Walch 2019; Siddarth, Allen and Weyl 2022; Ostrom's Nobel lecture; Heylighen 2016;
Marlinspike with White; *The Cosmolocal Reader*. Eleven of the thirteen have legally free full text.

Rules for using it:

- A work enters the seed only when its full text is held, and each seed category's quotation is checked against that
  text by exact match. Quotations in the research notes that came through a summarising tool are not evidence.
- "Cosmo-local" enters the seed as two meaning categories: the production sense (open designs global, manufacturing
  local) and the coordination sense of *Ethereum Localism* (protocols and capital global, communities local).
- "Trustless", "walkaway test", "sovereignty" and CROPS enter as successor terms to "decentralization".
- An opposition pair that rests on comparing two authors who never answered each other is marked inferred.
- Several works carry non-commercial or no-derivatives terms. That is fine for an internal demo and is a decision
  for Carlos if the seed is ever published or sold.

## State model

- A state's status is one of: not asked, open, asked and empty, proposed, confirmed, declined, withdrawn, reopened.
- A state opens when its parent is filled. A fill that arrives before its parent is held unattached until the parent
  is filled.
- One reason belongs to one position. The same reason under a second position is a second node marked same-as.
- Fills are append-only and versioned. A correction adds a version; it does not erase.
- Two logs. The input log holds what cannot be recomputed: the person's turns, their replies to reflections, and
  which state the interviewer asked about before each turn. The derived log (fills, statuses) is recomputed by
  replaying the input log against a grammar version.
- A confirmation binds to one fill version. A new version starts as proposed. If a later grammar reads a confirmed
  turn differently, the confirmed version stays in the table and the new reading is shown beside it as proposed.
- Every fill carries a receipt: the constructions necessary to the reading, the grammar version's hash, the span,
  and the asked state when it supplied the target.
- **Short answers.** Most replies to a follow-up do not name their topic ("because nobody owns it"). The state just
  asked supplies the target, and answer forms such as `because {Y}` are read only when a matching state was asked.
  This is the expectation agenda of RavenClaw (Bohus and Rudnicky).
- A reply to an asked state that nothing reads does not fill it. It is logged as a gap labelled with the state that
  was asked, which tells the next batch which state change the person was making.
- A turn is split into sentences by a fixed rule before reading, because a form must read a whole unit. The share
  read is reported per sentence and per turn.

## Interview loop

1. The person says something. The grammar reads it. Effects fill states and open children. One turn may fill several.
   For what no construction read, the agent may propose a fill for an open state with a verbatim span.
2. The set of open states with filled parents is what the interviewer may ask about.
3. The interviewer picks the open state nearest the current focus (the state last filled), within a probe budget per
   topic. When the budget is spent or the person declines, it moves on.
4. The agent words the question. It may only ask for the state picked.
5. A fill is not echoed back as a turn of its own (amended 2026-11-19: Carlos found the repeat-back awkward). The
   reading reaches the person three ways, always in their own words (the bound span), never a paraphrase:
   - **Carried in the next question.** "When you say the people who use something should run it, what makes you hold
     that?" A person who answers has let the reading stand; a person who says "no, I meant…" has corrected it. This
     is uptake: it moves the conversation and a correction is acted on at once, but uptake alone confirms nothing.
   - **An explicit check, only when the reading most needs one**: an agent-read fill, or a fill read by a form still
     on trial. Seed and live forms do not ask.
   - **The recap at the end of the session.** The interviewer lists what it took from the session, one line per
     fill, and the person confirms or fixes each. This is the session's one confirmation moment and it is also the
     contributor's check on their own view.
6. Replies are graded by the grammar, with no model: a bare yes is the kernel's yes reply alone; an elaborated yes
   is a yes with a further fill read in the same turn; a correction is a no with a new fill for the same state; a
   rejection is a no alone. The grades are kept in a ledger of their own, beside the kernel's use counters, and that
   ledger is what "standing" means in this design. A correction or rejection counts against the constructions used
   wherever it happens (in the flow, at a check or at the recap). **Only the recap counts in a construction's
   favour** (Carlos, 2026-11-19: "recap only counts"): a line confirmed at the recap is a yes for the constructions
   that read it, elaborated when the person adds to it there. Uptake in the flow and a yes to a mid-session check
   confirm the fill for the table but credit no construction. A session that ends without its recap confirms
   nothing in any construction's favour.
7. A turn no construction reads is logged as a gap, whether or not the agent then fills a state from it. The
   interviewer continues; it does not ask about the grammar.

## Growth in batches

Each topic is its own short session, so about ten people give about thirty sessions. After every three sessions,
with no human in the loop:

- A confirmed agent-read fill is the best input: the text, the state change and the person's confirmation are all
  known. A model proposes a form that would have read it. The kernel's `teach` accepts or refuses it.
- For each remaining gap, a model answers one question: which existing state change was this person making? It
  proposes a new form for that effect, accepted or refused the same way.
- An accepted form is on trial: it reads, and its fill gets an explicit check in the session, but its fills do not
  count in the table. Its standing moves in its favour only on lines confirmed at a recap.
  It goes live after confirmations from two different people, at least one of them elaborated, with no correction or
  rejection. A trial form with more failures than successes is withdrawn. Live and seed constructions are never
  withdrawn in the demo; one that keeps failing is flagged in the batch record.
- When a live construction reads an earlier session on replay, nobody is there to confirm. That fill counts as
  "holds", unconfirmed. The contributor's check at the end (see Evaluation) is where it can be confirmed.
- Gaps that recur and fit no state change become unattached nodes. A recurring group of them is proposed as a new
  state. This is the rare case.
- A batch only adds. It never changes or drops a live construction, so an earlier confirmation is never orphaned.
- Earlier transcripts are replayed against the new grammar. Old grammar versions stay retrievable.
- Three counters per batch: the share of fills that were construction-read, the share of turns read, and the number
  of new categories. Growth stops when two batches
  in a row add no new category (Guest, Namey and Chen 2020), or when the people run out.

## Written material

Written material enters twice. First, the bibliography supplies the seed (see "The seed"): there a model reads the
works and every category it proposes is verified by its quotation. Second, and optional once the interviews work,
the grown grammar reads a text directly:

- A text is read sentence by sentence with the same capture constructions. Its author is a row in the table like a
  person, marked as a written source.
- Each fill keeps the passage it came from. Written sources here are public, so the agent may quote and cite them,
  unlike interview text.
- Nobody can be asked to confirm, so a written fill stays proposed and never moves a construction's standing. Only
  constructions already live from the interviews read written material.
- The same category constructions apply, so a text's positions line up with the group's: where an author agrees with
  a viewpoint, where the group holds something no text says, and where a text holds something nobody said.
- Organising a text means indexing its passages under the states they fill: per topic, the author's meaning,
  positions, reasons, objections, conditions and examples, each with its passages.
- Sentences nothing reads are that text's gaps and feed the next batch like interview gaps.

## Categories and the table

- Category constructions read fills and assign a shared category. A model proposes them per batch from the fills;
  membership is then replayable. Category names are labels a model wrote; membership is symbolic.
- The table has one row per person and one column per topic, state and category. A cell is one of: holds, holds and
  confirmed, objects, asked and empty, not asked.
- The group graph keeps every person's edges. No threshold and no collapsing of redundant links.
- Disagreement between people is a separate relation over nodes, outside the graph, so the graph stays acyclic.
- Opposition exists as data before any query runs. It has three sources: pairs the seed declares, a person's
  `objection` fill against a category, and pairs a model proposes for categories added in a batch. The third is a
  model-written artefact, like category labels, and is marked as such.
- Definitions the queries use. Two people agree on a column when both hold the same category there. Consensus is a
  category held by everyone who filled that state, reported with the count. A viewpoint follows Q methodology: people
  are correlated over the columns both filled and grouped by a fixed clustering rule; with too few shared columns the
  system reports that viewpoints could not be separated instead of forcing them.
- A row may be a person or a written source. Findings can compare the two: a canonical position held for a different
  reason, what the group says that no text says, and literature positions nobody in the group holds.

## Findings

Each is a query over the table and graph:

consensus; divide (opposing categories on one state, with each side's reasons); viewpoint (people whose rows align,
and what distinguishes them); same position with different meanings; grounded versus bare positions; conditions;
links between topics; silences (asked and empty); unanticipated themes (grouped gaps); lone dissent; uptake per work
(which works' constructions fire in the group's talk, and which never do); positions outside the literature.

A viewpoint is reported as existing with its shape and the people who hold it, counted as "n of the m who spoke
here", never as a share of a wider population. Depth is the longest filled chain under a position and breadth the
number of independent branches; both are reported as description.

## The agent and the harness

- Each finding is a finding construction. A question to the agent triggers the findings it concerns; their records
  enter the context; the agent may state only those.
- The answer is assembled from the triggered records, one sentence per record. A model may order and connect them
  and smooth the wording. Before it is shown, each sentence must name its record, and every number, category label
  and quotation in it must appear in that record; a sentence that fails, or that maps to no record, is dropped.
- This check cannot rule out a paraphrase that drifts in meaning while keeping the labels. That limit is stated to
  the team; it is why the contributor's check exists.
- Nobody is named (Carlos: "no need to name names its more about the collective unconscious awareness of the subject
  matter"). Rows in the table carry an opaque id. The agent speaks of the group: "three of the ten who spoke here
  hold X". It never attributes a view to a person and never quotes a contributor's words. It may quote and cite the
  written works.
- The agent answers with findings and, on request, the activation record (which constructions fired, on how many
  contributions, under which grammar hash). No transcript text.
- A contributor can see their own graph and the spans behind it, through a private link to their own sessions.

## Evaluation of the final agent

- Depth against a baseline: the team asks the same questions of the agent with the grammar and of the same model
  without it, blind to which is which, and says which answer shows the deeper understanding and why. This is the
  stated test of success.
- Each contributor reads the agent's account of their own view and marks it right, partly right or wrong. Who did not
  respond is reported. A disagreement is recorded as a finding about the agent, not corrected silently.
- Leave-out: the agent is rebuilt without two contributors, who rate that version; it should rate worse.
- The share of turns read and the new-category count, per batch.
- The share of agent sentences dropped by the harness.

## Decided by Carlos

Internal audience; fluid and simple; fully automatic growth, judged on the final output; group intent parsing with
one agent; grounding in Beuls and Van Eecke (arXiv 2309.00135) and Q methodology; the purpose as seed; the
interviewer asks follow-ups, driven by constructions; reflect back and use the reply as the success signal (amended
2026-11-19: no stand-alone echo; the reading is carried in the next question, checked outright only for agent-read
and trial-form fills, and confirmed at a recap at the end, and only the recap counts in a construction's favour); the
form, meaning, effect unit and the protocol's terms; approach A with the state model, spike first; a seed written
beforehand; the subject; open-ended findings, principled method; the interview run by an agent like Hermes with the grammar as its symbolic harness, not by the grammar alone;
success as an agent that feels deeper than surface
understanding; written material (books, Vitalik's blogs) organised by the same grammar; the bibliography as the
structure of the seed, with the five core works; works compressed into constructions that carry cited meaning; no
names, the group as a whole; critics expected from the interviews, so the core alone seeds the grammar.

## Claude's calls (correct any of these)

The state list, including `objection`; the status list; one reason per position; own-words reflection and graded
confirmation; versioned fills and the two logs; additive-only batches; batch size three; the trial rule (two people,
no failure); the stop rule; no thresholds in the group graph; the probe budget and focus rule; the harness check on
numbers, labels and spans; written material as a second stage, its fills unconfirmed and its authors as rows; the
blind baseline comparison; about ten participants from the team and invited people; a plain web chat page; the
evaluation set; the name "state machine" inside the team and "a replayable case model driven by a grammar" in writing.

## Risks

- Coverage of surface forms after a few batches is unknown. The agent-read path keeps the interview working while
  coverage is low, so this is now a risk to how much is replayable, not to whether the demo runs. If the
  construction-read share stays low, approach B's PropBank reading is the fallback and needs its own design.
- Agent-read fills are not replayable and rest on a model's reading. The verbatim span, the open-state rule and the
  person's confirmation are the guards; the share of them is reported.
- The Hermes kernel plugin keeps one shared memory per install. Running interviews on it needs memory capture and
  recall off for interview chats, or a separate install; this is unverified.
- Reasons arrive as sentences and the clause slot did not read completely in the spike. Until that is understood,
  reasons are captured by forms that end in a noun phrase or by a form that takes the rest of the turn.
- Greedy slots will misread. Reflection is the only guard.
- The kernel shows a draft only to its teacher in its chat. The trial rule needs drafts to read for everyone; the
  builder must check whether a mined row can carry trial status instead.
- Category constructions over fill text are untested.
- Written prose is the hardest input for surface forms. A form must read a whole sentence, and book sentences are
  longer and more nested than chat turns, so the share read may be very low. If it is, written material needs the
  PropBank reading of approach B, which the kernel's build pipeline already runs on documents.
- A seed taken from the literature pulls findings toward the literature (Hsieh and Shannon 2005). Fills that fit no
  category must stay reachable, and "outside the literature" is reported as a finding.
- With about thirty sessions and batches of three there are about ten rounds of growth. That may be too few for
  trial forms to go live and for the share read to rise visibly.
- "Feels deeper" is a judgement. The blind comparison makes it checkable but not objective.
- With about ten people, viewpoints may not separate.
- Evidence that reflecting back biases answers is theoretical; no experiment was found either way.

## Left to the builder

The model used for wording and for batch proposals; the web page; where state records are stored; the exact probe
budget; the wording of the seed forms; how the two logs are persisted.

## Sources

- `/home/at0x/Vaults/Bonfires/reports/Qualitative theory for group intent.md`
- `/home/at0x/Vaults/Bonfires/reports/State machines and knowledge DAGs.md`
- `paper-value/sections/constructions.tex`, `encounters.tex`, `adoption.tex`
- `docs/findings/05-what-loads.md`
- Spike script (throwaway): not kept in the repo.
