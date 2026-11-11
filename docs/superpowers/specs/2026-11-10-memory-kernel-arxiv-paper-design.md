# An arXiv paper on the memory kernel: design

Date: 2026-11-10. Status: draft for approval.

This document describes a paper and the experiment that supports it, in enough detail that someone could plan the
work without going back to the people who conceived it. It is a design, not a schedule: the plan comes after it is
approved.

Throughout, **[decided]** marks something Carlos said, **[call]** marks a choice made while writing this that he has
not yet agreed to, and **[found]** marks a fact read from a repo or a web source on 2026-11-10.

## 1. What the paper is for

The memory kernel's 2.0 release shows that it works. It does not yet show why it is interesting. The paper is how that
gets said, to researchers, in a form they can cite and check.

A reader should finish it believing two things **[decided]**:

1. There is a new method of extracting memory from conversation.
2. A construction is a functional unit of knowledge, and constructions can be the control units of agents.

Both build on the naming-game line of work in Fluid Construction Grammar (FCG) **[decided]**.

The idea that joins them **[decided]**: take the LLM out of memory extraction and put it into construction making.
An extracted fact is used once. A construction is an endurant artifact: once made it keeps working without a model,
and it can be read, shared and revised.

## 2. The argument

### 2.1 The definition

A construction is a form → meaning → effect triple. The wording comes from the Memento Mori construction control
design (June 2026), which also says the set of constructions is the agent's tool palette **[found]**. Using it in the
paper is a **[call]**.

### 2.2 Three parts of evidence

| Part | Claim | Evidence | State today |
|---|---|---|---|
| Memory | Extraction needs no generative model in the write path, and stays competitive | LoCoMo, 86% | Measured (see 3) |
| Control | Constructions govern what an agent does, at a fraction of the inference cost | kernel-turns teaching, the office, Memento Mori | Built; needs writing up and a measured cost comparison (see 4) |
| Emergence | A population of agents grows a shared world out of speech, and that world then bounds what they can do | The office world experiment | To be built (see 5) |
| Maturation | A learned grammar grows into one that is usable for retrieval | An A/B against the fixed PropBank grammar | To be built (see 5.7) |

The fourth row is what joins memory to control. Without it the memory result rests on a grammar nobody on the team
made, and the made constructions only control.

### 2.3 Memory as common ground, not a list of facts

The example Carlos gave **[decided]**:

1. "Help me carry this box." A box is introduced to the world, and agents can interact with it.
2. "What was in the box you were carrying yesterday?" A box is introduced by presupposition. Whether it exists now is
   unknown; agents can interact with it only in the past.
   - 2a. "I had clothes in it." The box is taken up and becomes a physical object.
   - 2b. "I was not carrying anything." The offer is refused. The box is only a thought: either the first speaker is
     mistaken or the second is lying.
3. So lying is also an entity, and it is verifiable only against a world state.

The reading of that example the paper would make **[call]**:

- Speech puts entities into memory, each with a standing (proposed, taken up, refused, contested) and a record of who
  said what to whom.
- Only a construction that has an effect moves something into the world.
- A lie or a mistake is a claim in memory that the world's own record contradicts.

Memento Mori already separates the two: an authoritative store for what is true in the world, and the kernel for what
was said, with every change to the world logged against the construction that caused it **[found]**. It has nothing on
lying or presupposition, so this part is new.

An extractor that reads message 2 and stores "the user carried a box yesterday" as a fact has made the error this
account avoids. That is a difference between systems that can be measured (see 5.4).

Standing has to be decided the way the rest of the write path is: by constructions and Jev choices, with no
generative model **[call]**. Otherwise the experiment puts LLM extraction back into the write path and the comparison
in 5.5 against an LLM-extraction memory is circular. This makes it research, not plumbing (presupposition triggers,
uptake and denial across turns), and the riskiest item in the plan.

### 2.4 What the paper does not claim

- **Both directions.** FCG constructions work for comprehension and production. The kernel uses comprehension only
  **[found]**, so "one unit, both directions" is future work **[call]**.
- **No LLM anywhere.** The answer step is a generative model (gpt-4.1-mini) **[found]**. The claim is about the write
  path.
- **Retrieval planned by grammar.** Ranking is dense cosine similarity over embedded keys **[found]**. The public
  README says otherwise and should be corrected before the paper points at the repo (see 6).

## 3. Part one: memory

### 3.1 What exists

- **The write path** in 2.0.1 **[found]**: a local parser (spaCy, benepar), then FCG comprehension over a third-party
  PropBank grammar through PyFCG, then projection into a typed graph. Jev decides five things along the way: episode
  boundaries, pronoun antecedents, event type (twice: per roleset and per message), and whether a mention reuses a
  stored entity.
- **Jev** is TypeSafe's closed, non-generative decision model; the kernel pins `typesafe/jev-1.13` on OpenRouter
  **[found]**.
- **No chat completion in the build since 1.8** **[found]**: the only caller of the chat endpoint is the answer step.
- **The result**: 86% on LoCoMo **[decided]**. Carlos believes the run was on kernel 1.8 **[decided]**. 2.0.1 changed
  nothing in retrieval; the team checked **[decided]**. The changelog records search keys as byte-identical across the
  1.7 to 1.8 change, 5,882 of 5,882 **[found]**.
- **The harness** is private (`memory-kernel-bench`): locomo10, gpt-4.1-mini as both answerer and judge,
  non-adversarial questions reported separately from category 5 **[found]**. The 86% figure was not found in its
  READMEs; the run outputs were not read.
- **Cost**: the ten reference conversations cost $2.36 to build on 1.8 against $8.21 on 1.7 **[found]**. The demo page
  cites $4.82 for Mem0 and $5.49 for Graphiti as measured by KTH (arXiv 2601.07978), on a different answer model, and
  says the kernel's own figure is calculated from kept stages, not measured in one run **[found]**.

### 3.2 How the result is stated

The 86% is reported with the 2.0.1 release **[decided]**. The sentence in the paper is "measured on 1.8; the same
build and retrieval path ships in 2.0.1", supported by the byte-identical search keys **[call]**. A fresh run on 2.0.1
would let the paper say "measured on 2.0.1" outright; it is optional.

The headline is the category, not the rank: Carlos's claim is that this is one of the most performant memory systems
built on a decision model **[decided]**. No published comparison of systems without LLM extraction was found, so the
paper defines the category itself and reports what makes it matter, which is write cost and latency per message
beside accuracy **[call]**.

Context the paper has to handle honestly **[found]**: Mem0, Zep and ZeroMemory self-report 92–96% on LoCoMo, while
independent reruns place the first two 20 to 30 points lower; judges differ from paper to paper; one paper reports
that 444 of 446 category-5 questions have no gold answer. The group's notes say the team used Zep's prompts for a
head-to-head comparison; that is unverified here and worth confirming, because it is the strongest answer to "is this
comparable?".

### 3.3 Additions a reviewer will ask for

All of these are **[call]**, are new measurements on top of the existing run, and can each be cut.

- A second judge that is not the answer model.
- Three runs, with variance.
- Jev's option order shuffled. TypeSafe documents a lean toward the first option **[found]**.
- An open model in Jev's place, so the result does not rest on a closed API.
- Baselines on the same answer model as the kernel.
- Per-category accuracy, with category 5 reported separately and its gold-answer problem stated.
- Cost and latency per message, measured in one run, with local compute named (about 8 GB of RAM).

## 4. Part two: control

### 4.1 What exists

- **The runtime grammar** in the kernel **[found]**: 50 base constructions whose meanings are small programs over a
  closed set of keywords. A turn is comprehended into a plan; when a plan reaches a tool step, the agent runs the tool
  and resumes. The kernel never runs a tool itself. Every plan carries a tool licence, and unknown calls are refused.
- **Teaching** in kernel-turns (private `hermes-kernel` repo, `service/src/kernel_turns/teaching.py`) **[found]**:
  the chat model drafts a phrase, the service reads it back in plain words, the teacher says yes, and it goes live.
  After that the kernel reads the phrase with no model involved. Only a draft's teacher can confirm it. In the Hermes
  version a phrase can only read, not act.
- **Standing** **[found]**: each construction keeps a tally of good and failed uses, and load order depends on it.
  A "mined" kind exists in the types, but nothing writes it.
- **A model dependence** **[found]**: teaching worked end to end on claude-sonnet-4.5 and failed on gpt-4o-mini, which
  called the wrong tool three times and then told the user the phrase was set up.
- **The office** **[found]**: ten verbs (look, take, put, give, comment, make, archive, write, read, search) over
  tickets, an inbox, board lanes, desks and a notepad. The office asks kernel-turns to admit each call.
- **Memento Mori** **[found]**: an executor, a turn router, an event-sourced log and four constructions (move, attack,
  take, look), with tests. Its design states that the old pipeline spent 8–12 LLM calls on one move or attack, and the
  construction path spends none, or one shared comprehension call per turn.

### 4.2 What the paper says with it

The cost thesis, in Memento Mori's words: inference scales with novelty, not with action volume, and entrenchment is
amortization at the grammar level **[found]**. Using it as the control section's thesis is a **[call]**.

The 8–12 calls figure comes from a design document. The paper needs it measured: the same set of actions run through
the old pipeline and the construction path, counting calls, tokens and time **[call]**. The old pipeline's code is
still in the Memento Mori engine at 359655c (`round_controller.py`, `flows/event_detection.py`) **[found]**; whether
it still runs was not checked. If it does not, the comparison falls back to the office against plain tool calling,
and this measurement becomes part of the experiment in section 5.

The teaching result on two chat models is reported as it stands. It is a real limit and says something about where
the LLM's remaining job is hard.

## 5. Part three: the office world experiment

### 5.1 The idea

The office becomes a world that is built by talking **[decided]**. As the grammar is expanded, the space is shaped by
speech, and the grammar then bounds what is possible: an endless tabletop game where the table's talk becomes the
rules and the rules then bind the table.

Memento Mori's design lists this as future work under two names **[found]**: generative composition (agents minting
new constructions from primitives under the grammar's constraints) and entrenchment (usage deciding which
constructions are promoted). This experiment builds both in the office **[call]**. Teaching through kernel-turns is
the minting; the kernel's standing tallies are the entrenchment.

**What a construction may be** **[decided]**: the broadest reading of FCG theory. It can be anything the work needs
it to be, as long as it loads into the engine. That includes new kinds of object, new verbs and new rules, not only
new phrases over the ten existing verbs. Loading into the engine is the one structural limit.

What follows from that **[call]**: the office's world model has to be able to grow, and a rule that nobody wrote
still has to pass the office's existing licence and consent checks before it has an effect. What "loads into the
engine" admits in practice (which FCG features the Go engine and PyFCG support) is the first thing to find out.

The naming game is the smallest case of the same thing, and it ties the experiment to the FCG literature. PyFCG
(arXiv 2505.12920) ships a runnable canonical naming game in which agents start with an empty grammar and converge on
one construction per object **[found]**.

### 5.2 Conditions

Carlos left the choice of who confirms a new phrase open. The **[call]**:

- **Agents confirm on their own.** This is the true naming game and the main condition.
- **A person confirms.** This is how the product works today. The gap between the two is a finding: whether a human
  gate slows convergence, and whether it catches bad phrases.

How each works **[call]**:

- Every agent holds its own grammar. "Distinct phrases per task" means nothing otherwise.
- In the agent condition, adoption is a fixed rule, as in the canonical game: on a failed round the hearer adopts the
  speaker's phrase. No chat model judges whether to accept. The chat model's only job is drafting the phrase, so the
  teaching failure in 4.1 shows up as a drafting failure rate, which is reported.
- In the person condition, team members confirm, on a small capped run (fewer agents, fewer rounds). No outside
  participants, so no recruitment or ethics process. It is reported as a small comparison, not a matched one.

Baselines **[call]**:

- Plain LLM tool calling over the same ten verbs, with no constructions.
- A replication of PyFCG's canonical naming game, as a check that the setup reproduces a published result.

### 5.3 The naming game in the office

**[call]** throughout. About ten agents share the office and its ten verbs. In each round two agents meet. One phrases
a task its own way; the other tries to plan it with its grammar. On success both tallies go up. On failure the phrase
is taught and adopted, and competing phrases for the same task lose standing. The round repeats until the population
settles.

### 5.4 The open world

**[call]** throughout. The same agents, with no fixed task list. Agents introduce things by speaking; others take them
up or refuse them; taught phrases with effects change the office itself. Seeded into the conversation are false
presuppositions and denials, as in the box example.

### 5.5 What is measured

**[call]** throughout.

| Question | Measure |
|---|---|
| Do agents converge? | Communicative success per round; number of distinct phrases per task over time |
| Does inference fall? | Model calls and tokens per task over time, against the tool-calling baseline |
| Does the world grow coherently? | Size of the grammar over time; share of new phrases that survive |
| Does speech bound action? | Share of attempted actions refused for want of a licence, before and after a phrase is taught |
| Is the box stored as a fact? | For seeded false presuppositions: share stored as taken up, proposed, or contested, against an LLM-extraction memory on the same conversations |
| Does the human gate matter? | All of the above, compared across the two confirmation conditions |

### 5.6 What has to be built

- **Adoption between agents.** Today only a draft's teacher can confirm it.
- **Competition between phrases** for the same task, driven by standing.
- **Phrases that act.** The Hermes version of kernel-turns is read-only; the office's verbs change things.
- **Standing for entities** (proposed, taken up, refused, contested). The kernel records sender, addressee, speech
  act, modality and two times, but no such status was found.
- **A harness** that runs a population, logs every round, and replays at no cost.

- **A small public office and teaching layer** in this repo, so that outsiders can rerun the experiment
  **[decided, "ideally"]**. kernel-turns and the office service are private; the experiment should not depend on
  them. If the public version cannot be finished, the fallback is to release tagged versions of the private services
  or to describe them without code, and to say so in the paper.

The experiment repo holds the office, the teaching layer, the harness, the scenarios and the analysis. It depends on
the public memory-kernel. Changes the kernel itself needs land upstream or in a fork, at the builder's choice, with
one rule: the paper must be able to name a released version of everything it ran. Jev stays a closed dependency; the
open stand-in from 3.3 is what lets an outsider run the experiment without it.

### 5.7 Grammar maturation: the A/B that joins memory to control

The tension, in Carlos's words **[decided]**: PropBank cannot be changed, and hand-made constructions are not good
for extracting natural speech until they reach a saturation. So the A/B is: how does a learned grammar mature into
being usable for retrieval?

The design **[call]**:

- **A, fixed:** the PropBank grammar as shipped. This is the 86% system.
- **B, learned:** a grammar that starts small and grows. The LLM makes extraction constructions from conversation it
  has seen; the kernel then extracts with them, with no model in the write path.
- **What is measured:** retrieval and answer quality for B as a function of how much conversation it has learned
  from, plotted against A as a flat line. Beside it: coverage (share of clauses the learned grammar can read), the
  number of constructions, and the LLM spend on making them, which is paid once and then amortised.
- **What counts as a result:** the curve itself. Where B crosses a usable threshold, whether it approaches A, and
  what it costs to get there. B falling short of A is still a finding, because it measures the saturation Carlos
  describes.
- **Data:** learning and testing must use different conversations, and neither may leak LoCoMo into a public tree.

This needs constructions made by the LLM to load into the extraction engine, which is the same capability as 5.1's
"anything that loads into the engine", pointed at the write path instead of at control.

## 6. Constraints

- **LoCoMo is CC BY-NC 4.0** and must not be committed to any public tree **[found]**. The public repo forbids
  benchmark conversations, questions, answers, and anything derived from them.
- **Jev is closed.** Version 1.14 shipped on 2026-10-14 while the kernel pins 1.13 **[found]**. Every result names
  the version. New runs stay on 1.13 so they sit beside the 86% **[call]**. If 1.13 is withdrawn, the headline is
  re-measured on its replacement before anything else.
- **Third-party terms are unsettled** **[found]**: the FCG Go binary and PropBank grammar image are fetched under
  their distributor's unstated terms; benepar_en3 states no licence and was trained on the Penn Treebank. The public
  NOTICE omits the default spaCy transformer model and still lists a removed dependency. Settling means documenting
  the terms and asking permission where needed, not replacing components **[call]**. It is checked first, because a
  component that had to be replaced would invalidate the 86% and every measurement built on it.
- **The README's retrieval sentence** contradicts the ranking code and needs correcting.
- **Reproducibility.** The evaluation harness is private. The paper needs a public way to rerun the LoCoMo result
  that ships no LoCoMo data.
- **Private sources.** kernel-turns, the benchmark harness and the office service are private. Anything the paper
  describes from them is either released or described without code.

## 7. Goals, non-goals, anti-goals

**Goals**

- A paper on arXiv that makes the two claims in section 1 and supports each with evidence a reader can check.
- The office world experiment, run and reported, in a form outsiders can rerun.
- The grammar maturation A/B, run and reported.
- A public route to reproducing the LoCoMo number.

**Non-goals**

- Topping the LoCoMo leaderboard.
- Production (formulation) with FCG.
- A peer-reviewed venue. arXiv first; a venue is a later decision.
- A general evaluation of Jev.

**Anti-goals**

- A number in the paper that someone outside the team cannot reproduce or that is attributed to a version it was not
  measured on.
- A comparison against other systems on unmatched answer models or judges, presented as like for like.
- A paper that reads as two unrelated results (a benchmark score and a game) with no common thread.

## 8. The paper itself

All **[call]**.

- **Working title:** "Constructions as Functional Units of Knowledge: Memory and Control for Agents without
  Generative Extraction".
- **Shape:** introduction; background (FCG, the naming game, PropBank, decision models, agent memory systems);
  the construction as form → meaning → effect; memory (method, LoCoMo, cost); control (runtime grammar, teaching, the
  cost comparison); the office world experiment; limits; related work; conclusion.
- **Related work to cover:** FCG and language games (Steels, Beuls, Van Eecke, the Syntax Game, PyFCG); agent memory
  (Mem0, Zep and Graphiti, A-Mem, LangMem); decision models and constrained decoding; skill and tool learning for
  agents; common ground and presupposition in pragmatics.
- **arXiv:** cs.CL primary, cross-listed to cs.AI and cs.MA. A first-time submitter in a category needs an endorser.

## 9. Order of work

1. Check the third-party terms in section 6. Nothing is re-measured until this says no component has to change.
2. Document the existing LoCoMo run, and run the additions in 3.3 that survive review of this document.
3. Measure the control cost comparison (4.2).
4. Find out what loads into the engine (5.1). Both the open world and the maturation A/B depend on the answer.
5. Build the pieces in 5.6, then run the naming game, then the open world. The naming game needs none of the
   entity-standing work, so it comes first and stands on its own if that work runs long.
6. Run the grammar maturation A/B (5.7).
7. Write, starting with the sections that need no new results (background, the definition, memory method).
8. Settle the remaining constraints in section 6.
9. Post.

Steps 2, 3, 5 and 6 are independent of each other once step 4 is done. Step 7 can begin at once.

## 10. Left to the builder

- Population size, round counts, and the task and scenario sets for the experiment.
- Which chat models the agents use, given the teaching result in 4.1.
- The second judge and the open stand-in for Jev.
- Harness design and analysis code.
- Whether kernel and kernel-turns changes land upstream or in a fork, under the rule in 5.6.
- The LaTeX template and figures.

## 11. Open questions for Carlos

A reviewer's read of this document raised three questions that Carlos answered on 2026-11-10; the answers are in
2.2, 5.1, 5.6 and 5.7. These remain, and none blocks planning:

1. Where are the outputs of the 86% run, which kernel version and judge produced it, does it cover all categories or
   only the non-adversarial ones, and were Zep's prompts used?
2. Who are the authors, and has any of them submitted to arXiv before?
3. Is there a date this needs to be posted by?
4. Is Memento Mori in the paper as a second system, or only as the source of the definition?

## Sources

Repos read on 2026-11-10: `Bonfires-ai/memory-kernel` at f001500 (2.0.1, public); `Bonfires-ai/hermes-kernel`
(private; README and `service/src/kernel_turns/teaching.py`); `Bonfires-ai/memory-kernel-bench` (private; READMEs and
`scripts/proofs/locomo_eval.py`); `memento-mori` local checkout at 359655c
(`docs/superpowers/specs/2026-06-19-mm-construction-control-system-design.md`).

Web:

- PyFCG: Fluid Construction Grammar in Python. https://arxiv.org/pdf/2505.12920
- Steels, Van Eecke, Beuls, the Syntax Game. https://ar5iv.labs.arxiv.org/html/2204.10201
- The Grounded Naming Game. https://www.jbe-platform.com/content/books/9789027274953-ais.3.04ste
- What Is Jev? https://openrouter.ai/blog/insights/what-is-jev/
- TypeSafe, model jaggedness, jev-1.13. https://docs.typesafe.ai/model-jaggedness/jev-1.13
- Type-Safe Is Not Error-Free. https://arxiv.org/pdf/2609.26758
- ATANT v1.1 (LoCoMo reproducibility and category 5). https://arxiv.org/pdf/2604.10981
- Mem0, State of AI Agent Memory 2026. https://mem0.ai/blog/state-of-ai-agent-memory-2026

## Decisions after the prep phase (2026-11-10)

Carlos, after reading the prep findings. These take precedence over the sections above where they differ. Sections
3.1, 3.2, 4, 5.1, 5.7 and 6 also contain statements the prep findings overtook; they are listed in the final review
and are not yet rewritten here.

- **The chat calls in the measured LoCoMo builds were not in the search path** **[decided: team statement]**. The
  team checked: the generative calls and the unused Jev steps in the pre-1.8 builds did not feed retrieval, and later
  versions removed them. The paper states this as the team's check. The record of that check still has to be located
  so the paper can cite it; until then the preprint keeps the claim marked as the team's own.
- **A kernel change for the broad reading of constructions is approved** **[decided]**. Prep found that the FCG
  engine loads more than the kernel's compiler, catalogue gate and runtime validator admit; widening that is kernel
  work, upstream or in a fork.
- **The experiment must be repeatable by outsiders** **[decided]**. No longer "ideally": the experiment repo carries
  its own public office and teaching layer.
- **LoCoMo conversation ids are fair game** **[decided]**. Ids such as `conv-26` may appear in findings notes and in
  the paper. Benchmark conversation, question and answer text still may not.
- **Grammar maturation A/B runs variant B1** **[decided]**: the learned grammar on its own, grown from nothing,
  against the shipped PropBank grammar as a flat line. B2 (learned constructions merged beside PropBank) is not
  planned.
- **The paper leads with run B: 86.9%** **[decided]** (1338/1540 on categories 1-4; gpt-4o-mini as answerer and judge;
  Zep's prompts). Run A (84.0%) is reported beside it. The conditions of the run are stated with the number.
- **The paper does not name the decision model or its vendor** **[decided]**. It speaks of "a decision model" and of
  decision models as a class. Consequence **[call]**: the paper cannot itself name the model version, so the public
  repository's pinned configuration is where a reader finds exactly what was run, and the paper says so. Internal
  records (findings notes, results files) keep the exact model ids. This replaces the earlier constraint that every
  result in the paper names the Jev version.
- **The paper is a project proposal, written straight to the point** **[decided]**, after Carlos read the first
  draft: it explains what the system does and proposes the experiments; it does not recount versions or qualify
  itself paragraph by paragraph. It talks only about kernel 2.0.1; the extra steps in earlier builds were not on the
  query path. The "summary for the team" is not part of the paper. Once the experiments are run, a Results section is
  added and nothing else changes. The internal decision material (waiting runs, what each needs, caps, open decisions)
  lives in `docs/green-light.md`.
- **The benchmark figure is stated as the kernel's, with no provenance footnote** **[decided]**. Carlos: the question
  reader was covered by the team's check too; retrieving with the kernel gave exactly the same results when the change
  was made. The record of that check is still to be located for citation.
