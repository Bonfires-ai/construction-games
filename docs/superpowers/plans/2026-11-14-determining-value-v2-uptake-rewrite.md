# Determining Value v2: Uptake Rewrite Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rewrite the mechanism of the v2 whitepaper in `paper-value/` around uptake between Bonfires, as set out
in section 19 and 19.1 of the design, and close the presentation faults of the 2026-11-14 critique.

**Architecture:** The paper keeps its build, its one-file-per-section layout and its sources. The lint target is the
test: Task 1 adds two checks to it (wording of the old mechanism must be absent; the terms of the new one must be
present), which fail until the sections are rewritten. Each later task rewrites the sections that share a rule and
clears its part of those checks. One new section file (`adoption.tex`) and one renamed figure.

**Tech Stack:** LaTeX (article, natbib numeric, TikZ), `.tools/tectonic` or latexmk, GNU make, grep and awk.

**Spec:** `docs/superpowers/specs/2026-11-13-determining-value-v2-design.md`, sections 19 and 19.1. They supersede
section 18 where they differ. Sections 1 to 17 still hold for style, scope and sources.

## Global Constraints

- All constraints of the first plan (`docs/superpowers/plans/2026-11-13-determining-value-v2-whitepaper.md`,
  "Global Constraints") still hold, except its vocabulary, its symbols and its page range, which this plan replaces.
- 9 to 15 pages (`MINPAGES`, `MAXPAGES` unchanged).
- No sentence says what the paper does not do, and there is no "what changed" section.
- A rule the design marks open is written as open. The paper proposes a default only where this plan gives one.
- Determinism of the engine is stated everywhere as a requirement on the implementation, never as an observed fact.
- Fixed vocabulary, spelled exactly so: Bonfire, member, stakeholder, node, agent, host chain, construction,
  grammar, signal, inventory, encounter, receipt, gap, lookup, trial, adoption, uptake, breadth, lineage, standing,
  bond, pledge, originator, epoch, epoch budget.
- Words that leave the paper: "user" as a role (write "member" or "person"), "own node", "paid use", "independent
  node", "exchange".
- Fixed symbols: `n` breadth of a construction in an epoch (the number of independent Bonfires in whose discourse it
  did necessary work); `n_0` the breadth below which a construction earns nothing; `g(n)` credit as a function of
  breadth; `m` minimum bond for a Bonfire to count toward breadth; `q` the fixed pledge of one node to one Bonfire;
  `k` the number of nodes pledged to a Bonfire; `c` ceiling rate; `s` published share passed to nodes; `lambda`
  lineage share; `r` cost of capital per epoch; `p` probability per epoch that one party posing as several
  Bonfires is challenged and slashed; `phi` challenger's fraction. `b` is no longer used.
- Commits: use the `/commit` skill, stage files by name, never push.

## Review Focus

- **Old mechanism surviving in passages no task rewrites.** The closing sentences of each paragraph of
  `prior.tex`, the glossary and both figure captions name old rules. Task 1's `STALE` check covers the wording;
  the reviewer reads those passages for meaning.
- **The worked epoch does not add up.** Task 4's table is checked by hand against the numbers given there.
- **A claim stated as fact that the design holds open:** determinism, lineage payment without declared parents,
  loss of node pledges. The reviewer greps "is deterministic" and reads each hit.
- **A symbol used with two meanings** (`n`, `k`, `m` are new; `b` is retired). Task 1's check bans `$b$`.
- **A citation left with no sentence, or a sentence with no ledger row.** Task 7 reconciles `refs.bib` and
  `claims.csv` and the build's undefined-citation check runs in every task.

---

### Task 1: Lint checks for the old and the new mechanism

**Files:**
- Modify: `paper-value/Makefile` (variables after `REPLACED`; two checks inside `lint`)
- Modify: `paper-value/main.tex` (header comment: vocabulary and symbols lines only)

**Interfaces:**
- Produces: `make -C paper-value lint` fails with `lint: wording of the superseded mechanism:` and
  `lint: missing term:` lines. Later tasks clear them.

- [ ] **Step 1: Add the two variables**

```make
STALE    := own nodes?|its own user|per node per epoch|three parties|independent nodes?|joins? by (staking|locking)|price of a grammar|\bpaid uses?|\$$b\$$
REQUIRED := signals its grammar|lookup|adoption|breadth|governing stake|stakeholder|n_0
```

- [ ] **Step 2: Add the two checks to `lint`, before the final `if [ $$fail -eq 0 ]`**

`STALE`: `grep -rniE` over `main.tex sections figures`, comment lines excluded as the `BANNED` check does; any hit
prints under `lint: wording of the superseded mechanism:` and sets `fail=1`. `REQUIRED`: split on `|`; for each
term, `grep -rqiE` over `main.tex sections`; a term with no hit prints `lint: missing term: <term>` and sets
`fail=1`.

- [ ] **Step 3: Replace the vocabulary and symbols lines of the header comment in `main.tex`** with the lists in
Global Constraints.

- [ ] **Step 4: Run it and see it fail**

Run: `make -C paper-value pdf check lint`
Expected: build and `check` pass; `lint` exits 1 with at least one line under each of the two new headings.

- [ ] **Step 5: Commit** `paper-value: lint for the uptake rewrite (fails until the sections are rewritten)`

### Task 2: Roles, receipts and the three agreements

**Files:**
- Modify: `paper-value/sections/constructions.tex`, `paper-value/sections/encounters.tex`,
  `paper-value/sections/agreements.tex`

**Interfaces:**
- Produces: labels `sec:constructions`, `sec:encounters`, `sec:agreements`, `tab:agreements` (unchanged names); the
  definitions of member, stakeholder, node, pledge, signal, receipt, gap and independence that later tasks cite.

- [ ] **Step 1: `encounters.tex`, "Participants".** Two roles and the people in them. A Bonfire: anyone who takes
part in its discourse is a member, at no cost; a stakeholder is a member who holds stake in it, earned through
contribution or locked; stake weighs in what enters the grammar, shares in earnings and is what is lost. A newcomer
joins a Bonfire or starts one. A node: serves grammars, issues receipts, re-executes others', and commits a fixed
pledge `q` to each Bonfire it serves; it need not be independent of that Bonfire. Independence is defined between
Bonfires only: two are independent when no party controls the governing stake of both; members in common are
expected, since a person in two Bonfires is how a construction travels.
- [ ] **Step 2: `encounters.tex`, receipt.** Add that a receipt fixes by hash the inventory it was read against
(the removal test needs it), and names the Bonfire in whose discourse the encounter took place. Keep attestation
chains, the epoch root, the three rules and gaps. Replace the claim that any node sees the turns of a challenged
receipt with: a challenge discloses the turns of that encounter to the challenger, which is a cost of the design
(Task 6 lists it as open).
- [ ] **Step 3: `constructions.tex`.** Move nothing a reader needs later than its first use: "node", "inventory"
and "Bonfire" are introduced in one sentence each where first used, with a forward reference. "The grammar as a
product" gains the signal: a Bonfire publishes its grammar with a statement of what it is for. Shorten "Standing"
to the rule's shape and its one job (what an inventory keeps, Section adoption); keep the citation and the numbers
in one sentence. Add one concrete construction, with a text it reads and the reading, taken from the companion
paper `paper/sections/` if one fits, else a schematic one labelled a thought experiment.
- [ ] **Step 4: `agreements.tex`.** Third row and its paragraph become: whether the Bonfires that hold a
construction are independent of its originator and of one another; cannot be re-executed; anchored in stake that
can be lost and in a reward that small groups do not reach. Remove "once per node per epoch".
- [ ] **Step 5: Verify**

Run: `make -C paper-value pdf check && grep -niE 'own nodes?|its own user|per node per epoch|three parties' paper-value/sections/{constructions,encounters,agreements}.tex`
Expected: build and check pass; grep prints nothing.

- [ ] **Step 6: Commit**

### Task 3: Adoption and lineage

**Files:**
- Create: `paper-value/sections/adoption.tex` (label `sec:adoption`), `paper-value/figures/fig-adoption.tex`
- Delete: `paper-value/figures/fig-lineage.tex` (with `git rm`)
- Modify: `paper-value/sections/lineage.tex`, `paper-value/main.tex` (`\input{sections/adoption}` before lineage)

**Interfaces:**
- Consumes: gap, signal, node, stakeholder, standing from Task 2.
- Produces: `sec:adoption`, `fig:adoption`; the definition "a Bonfire holds a construction in an epoch when its
  stakeholders have confirmed it by reference to the originator's registration and it did necessary work in that
  Bonfire's discourse in the epoch". Task 4 counts breadth with it.

- [ ] **Step 1: `adoption.tex`.** Five paragraphs, one per step: signal; lookup (a gap becomes a network query,
routed by signals into other grammars; it runs on the asking Bonfire's node because published grammars are open, so
the text is not disclosed; signals cost nothing, so each Bonfire ranks grammars by its own record of which answered
it); trial (the constructions necessary to the foreign reading enter by reference, with their effects off);
selection (standing; where several grammars answer, they compete and hosts may settle differently, which is the
naming game between Bonfires, citing `steels1995spatial,baronchelli2006sharp`); adoption (confirmation by the
local stakeholders, a signed attestation that references the registration; the definition of "holds" above).
Close with: adoption is free, is never pushed, and unanswered lookups grouped by use are the network's demand.
- [ ] **Step 2: `lineage.tex`.** Keep origin, joint registration, the copy rule and the lineage share. A changed
construction is a variant registered with its parent. State plainly that the share reaches only declared parents
and that declaring is not yet enforceable. Remove the node from the repair paragraph.
- [ ] **Step 3: `fig-adoption.tex`.** Left to right: construction in Bonfire A; a gap in Bonfire B; lookup (arrow
B to A); trial and adoption in B; a dashed arrow "counts toward A's breadth" back to A; below B, a variant with
"parent" arrow to A's construction and a dashed "share lambda". Reuse the styles of the old figure.
- [ ] **Step 4: Verify**

Run: `make -C paper-value pdf check && grep -c 'fig-lineage' paper-value/main.tex paper-value/sections/*.tex`
Expected: build and check pass; every count is 0.

- [ ] **Step 5: Commit**

### Task 4: Reward and stake

**Files:**
- Modify: `paper-value/sections/reward.tex`, `paper-value/sections/bond.tex`

**Interfaces:**
- Consumes: "holds" (Task 3); independence, pledge `q` (Task 2).
- Produces: `sec:reward`, `sec:bond`, `eq:ceiling`, `tab:faults`, `tab:epoch`; the rules Task 5 argues from.

- [ ] **Step 1: `reward.tex`, the rule in words, then symbols.** A construction's breadth `n` in an epoch is the
number of Bonfires, independent of its originator and each bonded at least `m`, that hold it. Its credit is
`g(n)`: zero below `n_0`, rising with `n` above it; the shape is open. A Bonfire is counted once however often it
uses a construction, and again in every epoch in which it still holds it. Use inside the originating Bonfire
counts nothing. A share `lambda` of a construction's credit passes to its declared parents. A Bonfire's credit is
the sum over its constructions after those transfers. Keep the paragraphs on why uptake alone is not paid
(`tarrade2024position`, `luo2019bleaching` now support the threshold and persistence), on repetition
(`altmann2011niche`) and on failure.
- [ ] **Step 2: `reward.tex`, division.** A fraction is set aside for spot checks. The rest is divided in
proportion to credit, each Bonfire's payment capped by `eq:ceiling`. The Bonfire passes share `s` to its nodes in
proportion to pledge; the rest goes to stakeholders. Registration names the members whose contributions yielded
a construction, and a published part of what it earns vests to them as stake.
- [ ] **Step 3: `reward.tex`, worked epoch (`tab:epoch`), labelled a thought experiment.** `n_0 = 3`, illustrative
`g(n) = n - 2`, `lambda = 0.1`, budget after spot checks 1000, `c = 0.01`, `q = 10000`, `s = 0.4`. Bonfire A:
construction x held by 6 (credit 4), y held by 2 (credit 0), 5 nodes (ceiling 500). Bonfire B: z held by 4
(credit 2), declares x as parent, 4 nodes (ceiling 400). After lineage: A 4.2, B 1.8. Shares of 1000: A 700, B
300. Paid: A 500 (nodes 200, stakeholders 300), B 300 (nodes 120, stakeholders 180); 200 unpaid.
- [ ] **Step 4: `bond.tex`.** Bond: the stake its stakeholders hold in a Bonfire; at least `m` for the Bonfire to
count toward anyone's breadth. Pledge: each node serving a Bonfire commits `q`, usable for one Bonfire only. One
ceiling, `e <= c k q`: uptake fills it and stake adds nothing to credit; the empirical reason for a ceiling
(`lui2025bittensor`, The Graph) stays. A new Bonfire serves itself and its ceiling is its own pledge. Replace
"The price of a grammar" by two sentences: pledges flow to grammars whose uptake exceeds their ceiling and leave
those that cannot fill it. Faults table: receipts (the node's pledge; re-execution, then a vote) and one party
posing as several Bonfires (the bonds of the Bonfires found to be one party and the pledges of nodes that party
runs; judged vote). Proposed and marked open: a node's pledge to a Bonfire found at fault is lost in part, which
gives nodes a reason to examine a Bonfire before serving it. Keep the challenger's fraction and the lock.
- [ ] **Step 5: Verify**

Run: `make -C paper-value pdf check && grep -niE 'price of a grammar|paid uses?|per node per epoch|\$b\$' paper-value/sections/{reward,bond}.tex`
Expected: build and check pass; grep prints nothing. Check the table of Step 3 by hand: 4.2 + 1.8 = 6;
700 + 300 = 1000; 200 + 300 = 500; 120 + 180 = 300.

- [ ] **Step 6: Commit**

### Task 5: Security

**Files:**
- Modify: `paper-value/sections/security.tex`

**Interfaces:**
- Consumes: `g`, `n_0`, `m`, `q`, `k`, `c`, `s`, `tab:faults` (Task 4).
- Produces: `sec:security`, `prop:service`, `tab:attacks`, `eq:ring` (label kept).

- [ ] **Step 1: Proposition.** To earn, a Bonfire's constructions must be held by at least `n_0` independent
Bonfires. The one way to earn without that is for one party to pose as several, which is a fault, and what it
earns is bounded by the capital at risk.
- [ ] **Step 2: Assumptions.** Keep (1) to (3). (4) becomes: one party posing as several Bonfires is challenged and
slashed with probability at least `p` per epoch. Add: `p` depends on someone looking, and the parties with a reason
to look are nodes whose pledges are exposed and challengers paid `phi`.
- [ ] **Step 3: Attack table.** Rows: repeating a use (counted once per Bonfire per epoch); a Bonfire using its own
grammar (counts nothing); a few Bonfires adopting one another's constructions (below `n_0` earns nothing);
registering many constructions (each needs its own breadth); copying or renaming a form (earliest registration);
false receipt; self-challenge; borrowed stake; one party posing as several Bonfires (bounded, below); many
independent Bonfires colluding (accepted: at that scale it is not told from uptake, and costs as much);
a committed minority capturing a convention (accepted).
- [ ] **Step 4: The bound, words first.** A party that poses as `n_0` Bonfires and serves its originating Bonfire
with its own `k` nodes earns at most `c k q` an epoch on stake `n_0 m + k q`, all of which it holds at cost `r` and
may lose. It does not profit when `c k q <= (r + (1 - phi) p)(n_0 m + k q)`, for which `c <= r + (1 - phi) p` is
enough, and the sham bonds add margin. An honest node profits when `s c > r`. Equation `eq:ring`:
`r / s < c <= r + (1 - phi) p`. Keep the list (a) to (f) of what the bound uses, restated for these parties.
- [ ] **Step 5: Limits.** `p` unmeasured and endogenous; honest nodes serving a sham Bonfire carry the ceiling
while only the sham bonds are surely at risk, so the bound then rests on the open rule of Task 4 Step 4; evidence
that Bonfires are one party is their histories (members, discourse, gaps, trials, other adoptions); the budget is
shared; the judged vote is opinion at one point; reward that rises with breadth favours what is already widely
held; comparison with earlier systems is a hypothesis.
- [ ] **Step 6: Verify**

Run: `make -C paper-value pdf check && grep -niE 'own nodes?|its own user|independent nodes?|\$b\$' paper-value/sections/security.tex`
Expected: build and check pass; grep prints nothing.

- [ ] **Step 7: Commit**

### Task 6: Frame: abstract, introduction, prior work, open problems, conclusion, appendix, life figure

**Files:**
- Modify: `paper-value/main.tex` (abstract), `paper-value/sections/{intro,prior,open,conclusion,appendix}.tex`,
  `paper-value/figures/fig-life.tex`, the caption of `fig:life` in `agreements.tex`

- [ ] **Step 1: Abstract and introduction.** Open on the problem as Carlos states it: discourse does not turn into
something of value, for three reasons (no persistent object; an object anyone can copy has no price; the work is
joint). One sentence may use "knowledge supply chain" with Bonfires at its start. Objective: how people who take
part in sensemaking come to hold a share of what it produces, and how collaborative work accrues to the community.
Proposal: the life of section 19.1 in one paragraph. Every statement of determinism is a requirement. Lineage is
"to the parents it declares".
- [ ] **Step 2: `prior.tex`.** Rewrite each paragraph's closing sentence for the new rules. Guild: membership is
open, and mastery (stake) is earned by work. Add two or three sentences on why transmission is not paid, using
only sources Task 7 verifies; without them, the sentences rest on `li2019steem`, `yang2025farcaster`. "One ledger,
many languages": remove the comparison of the 10% committed minority with the one-third Byzantine bound; state
each on its own. "The scientific process": remove the replication-market sentence; keep the three counterparts,
with priority and citation as the counterpart of registration and lineage.
- [ ] **Step 3: `open.tex`.** The list of section 19.1 "Deliberately open", plus from the critique: who maintains
and funds the base grammar; what a node's compute costs and who pays it beyond the share; disclosure of turns on
challenge; whether payment from downstream use stands behind issuance. Keep determinism, necessity and granularity,
declaring parents, learning without teaching. The closing simulation sentence names adoption between Bonfires and
a party posing as several.
- [ ] **Step 4: `conclusion.tex`, glossary and "What is built today"** restated in the new vocabulary. The glossary
loses Own node, Paid use, User; gains Adoption, Breadth, Lookup, Signal, Stakeholder, Trial, Uptake.
- [ ] **Step 5: `fig-life.tex`.** Stages: 1. Make, 2. Serve, 3. Look up, 4. Adopt, 5. Count, 6. Pay; the return
arrow reads "a variant, registered with its parent".
- [ ] **Step 6: Verify the whole paper**

Run: `make -C paper-value`
Expected: `main.log: no undefined references or citations`, `lint: N pages` with N from 9 to 15, `lint: clean`.

- [ ] **Step 7: Commit**

### Task 7: Sources, ledger and record

**Files:**
- Modify: `paper-value/refs.bib`, `paper-value/claims.csv`,
  `docs/superpowers/specs/2026-11-13-determining-value-v2-design.md` (one line under 19.1)

- [ ] **Step 1: Verify up to three sources on rewards paid along referral chains** (search by title and authors
only: "On Bitcoin and Red Balloons"; "Mechanisms for Multi-Level Marketing"; "Time-Critical Social Mobilization").
Open the primary text of each. Add an entry with a `verified` field only for one that was opened and supports the
sentence; otherwise remove the sentence from `prior.tex`.
- [ ] **Step 2: Reconcile.** Every `\cite` key has an entry; list entries no sentence cites and delete them.

Run: `cd paper-value && comm -13 <(grep -oh 'cite[pt]\?{[^}]*}' main.tex sections/*.tex | sed 's/.*{//;s/}//' | tr ',' '\n' | tr -d ' ' | sort -u) <(sed -nE 's/^@[a-z]+\{([^,]+),/\1/p' refs.bib | sort -u)`
Expected: prints nothing after the deletions.

- [ ] **Step 3: `claims.csv`.** Remove rows whose sentence is gone (C41, C54, C55 and any other); correct the
`section` of rows that moved; add rows for the breadth rule, the bound of Task 5 and the worked epoch, each with
source `none` and "the paper's own derivation".
- [ ] **Step 4: Design record.** Under 19.1 add: "Written into the paper on <date>, <N> pages, commit <hash>."
- [ ] **Step 5: Verify**

Run: `make -C paper-value`
Expected: as Task 6 Step 6.

- [ ] **Step 6: Commit**
