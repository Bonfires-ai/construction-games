# Determining Value v2: Literature Rewrite Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rewrite the v2 whitepaper in `paper-value/` so that its argument starts from how constructions are
transmitted and from the difference between a person who reads once and an agent that recalls every time, treats
the construction as a self-sufficient unit of knowledge, replaces the ceiling by a multiplier (a Bonfire's credit
is multiplied by the stake pledged to it and the whole epoch budget is paid), and is strengthened throughout by
the literature gathered on 2026-11-21 and 2026-11-22.

**Architecture:** The paper keeps its build and its one-file-per-section layout. One rule of the protocol changes:
stake multiplies credit, and the ceiling and the ceiling rate go. The security condition is derived again for that
rule. Everything else is the order of the argument, the account of the unit and of the receipt, one new figure,
and about twenty sources placed where each carries a point. The lint target is the test: Task 1 adds checks that
fail until the sections are rewritten, and each later task clears its part of them.

**Tech Stack:** LaTeX (article, natbib numeric, TikZ), `construction-games/.tools/tectonic` (or latexmk on PATH),
GNU make, grep and awk.

**Spec:** `docs/superpowers/specs/2026-11-13-determining-value-v2-design.md`, section 20. Section 19 and 19.1
still hold for the mechanism except the ceiling, and sections 1 to 17 for style and scope. Section 20 lists five
questions as open for Carlos; where this plan needs an answer it states one and marks it **Default**.

## Global Constraints

- All constraints of the two earlier plans still hold (`2026-11-13-determining-value-v2-whitepaper.md` and
  `2026-11-14-determining-value-v2-uptake-rewrite.md`, "Global Constraints"), except the items this section
  replaces: the page range, the rule against a survey of related work, the vocabulary and the symbols.
- 9 to 20 pages (`MAXPAGES` rises from 15 to 20). Carlos does not mind extending the paper. If a build exceeds
  20 pages, stop and report; cut nothing on your own.
- The literature strengthens the argument. A source appears in the sentence whose point it carries. `prior.tex`
  may hold one paragraph per body of literature, each of at most four sentences, and each ends by saying what
  the paper takes from that literature or where it departs from it. A paragraph that only lists work is removed.
- A source is cited only after the writer has opened its primary text. The files are in
  `paper-value/sources/pdf/` (run `sh paper-value/sources/fetch.sh` if the folder is empty; the index is
  `paper-value/sources/README.md`). A sentence the opened text does not support is reworded or removed, and its
  entry is dropped.
- Where section 20 marks a question open, the paper states it as open.
- Pledges are never described as wagers. The words "bet", "odds" and "race" are not used of a pledge. They may
  appear where `prior.tex` describes earlier work on markets for scientific claims.
- "Host" means the host chain and nothing else. A Bonfire is never called a host.
- Additions to the fixed vocabulary, spelled exactly so: recall (one application of a construction by an agent in
  a reading), transmission (the passage of a construction from one Bonfire to another), carrier (a member of two
  Bonfires, or an agent of one that meets an agent of another, through whom a form arrives where it cannot yet be
  read), weight (a Bonfire's credit multiplied by the number of nodes pledged to it).
- Words that leave the paper: "ceiling" and "ceiling rate".
- Symbols. New: `C_B` a Bonfire's credit in an epoch after lineage transfers; `w_B = C_B k_B` its weight; `R` the
  epoch budget after the part set aside for spot checks; `y = R / (q \sum_B C_B k_B)`, what an epoch pays per
  unit of pledged stake per unit of credit. Retired: `c`. Unchanged: `n`, `n_0`, `g(n)`, `m`, `q`, `k`, `s`,
  `lambda`, `r`, `p`, `phi`.
- No supply figure, issuance schedule or token sale. Stake is called stake.
- Examples are thought experiments and are labelled so. No real community is named.
- Work on a new branch, `paper/v2-literature`, cut from the current tip (the tree is on `feat/interview-grammar`,
  which is other work). Commits: use the `/commit` skill, stage files by name, never push. Do not copy anything to
  `../determining-value/`.

## Review Focus

- **The security condition claims more than the derivation gives.** Under a multiplier a party's payment is the
  product of the breadth it fakes and the stake it pledges, and the rate `y` is not set by the protocol. The
  reviewer derives Task 8's inequalities independently and checks that both limits are in the text.
- **The ceiling surviving in a passage no task rewrites.** Task 1's `STALE` check covers the word and the retired
  symbol; the reviewer reads the abstract, both figure captions and the glossary for the old rule in other words.
- **The worked epoch not adding up.** Task 7 gives every number; the reviewer recomputes the table by hand.
- **A statement about agents written as an observed fact.** That every recall leaves a receipt holds only where
  the engine is deterministic and the node commits its receipts. The reviewer greps `recall` and reads each hit.
- **A citation stretched past what its row in Task 2 says, or a paragraph of `prior.tex` that only lists work.**
  The reviewer reads each new `\citep` against its row. Task 10 reconciles `refs.bib` and `claims.csv`.

---

### Task 1: Lint checks for this rewrite

**Files:**
- Modify: `paper-value/Makefile` (variables `MAXPAGES`, `STALE`, `STALESYM`, `REQUIRED`; one new variable and check)
- Modify: `paper-value/main.tex` (header comment: vocabulary and symbols lines only)

**Interfaces:**
- Produces: `make -C paper-value lint` fails with `lint: wording of the superseded mechanism:` and
  `lint: missing term:` lines. Tasks 3 to 9 clear them.

- [ ] **Step 1: Change the variables**

```make
MAXPAGES := 20
```

Append to `STALE`: `|\bceilings?\b|capital follows uptake|does not direct it|earns nothing by it`

Append to `STALESYM`: `|\$$c\$$|c\\,k\\,q`

Append to `REQUIRED`: `;self-sufficient unit of knowledge;micropublication;reads it once;on every recall;carrier;sec:transmission;states its priorities;multiplied by the stake`

- [ ] **Step 2: Add the variable and the check for "host"**

```make
# "host" names the host chain only; a Bonfire is never a host.
HOSTWORD := \bhosts?\b
```

Inside `lint`, before the final `if [ $$fail -eq 0 ]`: `grep -rniE '$(HOSTWORD)'` over `main.tex sections figures`,
drop comment lines as the `BANNED` check does, drop lines that match `host chain`; any line left prints under
`lint: host names the host chain only:` and sets `fail=1`.

- [ ] **Step 3: Header comment of `main.tex`.** Add `recall, transmission, carrier, weight` to the vocabulary
line, and replace the symbols line's entry for `c` by the four new symbols of Global Constraints.

- [ ] **Step 4: Run it and see it fail**

Run: `make -C paper-value pdf check lint`
Expected: build and check pass at 15 pages; `lint` exits 1. The stale list has lines from `main.tex` and from
`intro`, `reward`, `bond`, `security`, `prior`, `open`, `conclusion` and `appendix`; there are eight
`lint: missing term:` lines and no `host` line.

- [ ] **Step 5: Commit**

### Task 2: Sources

**Files:**
- Modify: `paper-value/refs.bib`, `paper-value/claims.csv`
- Read: `paper-value/sources/README.md`, `paper-value/sources/pdf/`

**Interfaces:**
- Produces: the citation keys below, each with a `verified` field, and one `claims.csv` row per key. Tasks 3 to 9
  cite these keys and no others that are new.

| Key | File | The one sentence it may carry | Cited in |
|---|---|---|---|
| `arrow1962welfare` | `01-` | Information, once produced, can be reproduced at little or no cost, so it resists sale. | intro, prior |
| `romer1990endogenous` | `02-` | Ideas are non-rival and only partly excludable. | prior |
| `hirshleifer1971private` | `35-` | A discoverer can gain by taking a position on what the discovery will change and then publishing it. | prior |
| `kremer1998buyouts` | `05-` (scanned: read the page images) | A discovery can be bought out at an appraised value and placed in the public domain. | prior |
| `boldrin2008competitive` | `06-` | Innovation can be rewarded under competition, without a monopoly on copies. | prior |
| `strevens2003priority` | `10-` | Science gives the credit for a discovery to whoever makes it first. | prior |
| `kleinberg2011credit` | `12-` | Credit allocated out of proportion to a project's importance can lead a community to a better division of its effort. | bond, prior |
| `clark2014micropublications` | `57-` | The minimal form of a micropublication is a statement with its attribution. | constructions |
| `kuhn2015publishing` | `58-` | Small attributed units of scientific data have been published through a network of servers with no central publisher. | prior |
| `kuhn2014trusty` | `59-` | An identifier derived from a hash makes a published unit verifiable and unchangeable. | prior |
| `bettencourt2006power` | `51-` | Epidemic models have been fitted to the spread of an idea (Feynman diagrams) among physicists. | adoption |
| `lewis2020rag` | `54-` | Keeping knowledge outside a model's parameters and fetching it at the moment of use is an established design. | encounters |
| `simon1971designing` | `20-` | A wealth of information makes attention the scarce resource. | prior |
| `wu2007novelty` | `22-` | Attention to a new item decays within hours of its appearance. | reward |
| `hanson1995gambling` | `33-` (HTML) | A funder can pay for answers to questions it chooses without choosing who does the work. | prior, open |
| `dreber2015markets` | `41-` | Markets on whether published studies would replicate called 71% of 41 correctly, against 58% for a survey of the same participants. | prior |
| `buterin2019flexible` | `08-` | A funding rule can weigh the number of contributors above the size of their contributions. | open |
| `cong2021tokenomics` | `23-` | A token's value has been modelled as following from the demand of those who need it to take part. | bond (only if Task 7 Step 5 runs) |
| `budish2018limits` | `26-` | What a network pays those who secure it in each period must be large beside what one attack would gain. | security |

- [ ] **Step 1: Open each file and find the passage.** For each row, read the file until a passage supports the
sentence. If none does, note the nearest claim the text does support and use that wording in the task that cites
it. If the file cannot be read (the scanned `05-`), drop the row. Record page or section.
- [ ] **Step 2: Add the entries to `refs.bib`.** Authors, title, venue, year, pages and DOI are taken from the
opened file's own first page or publisher line, never from memory. Each entry has
`verified = {paper-value/sources/pdf/<file> (<page or section read>), 2026-11-22}`.
- [ ] **Step 3: Add one row per key to `claims.csv`**, continuing the id sequence, with the section that will
cite it, the sentence, `what_was_opened`, `support`, and `human_verified = no`.
- [ ] **Step 4: Verify**

Run: `make -C paper-value pdf check; make -C paper-value lint 2>&1 | grep 'verified field'; grep -c 2026-11-22 paper-value/refs.bib`
Expected: build and check pass (an entry not yet cited is not an error); the lint grep prints nothing; the count
equals the number of rows kept.

- [ ] **Step 5: Commit**

### Task 3: Introduction and abstract

**Files:**
- Modify: `paper-value/sections/intro.tex`, `paper-value/main.tex` (abstract only)

**Interfaces:**
- Consumes: `arrow1962welfare`.
- Produces: the phrases `reads it once`, `on every recall`, `self-sufficient unit of knowledge`,
  `multiplied by the stake`, `states its priorities`. Later sections develop each; none redefines it.

- [ ] **Step 1: `intro.tex`, second paragraph.** Keep it. Add the sentence from the `arrow1962welfare` row after
"structured knowledge is a public good", cited.
- [ ] **Step 2: `intro.tex`, a new third paragraph, four sentences.** A person who meets a piece of knowledge
reads it once and then carries it, and no later use can be seen. An agent built on a grammar holds nothing of the
kind: it applies a construction on every recall. The protocol requires that application to be a computation
anyone can repeat. So the use of a construction by agents is a fact that can be counted while access stays open.
- [ ] **Step 3: `intro.tex`, Proposal.** First sentence becomes: the unit is the construction of Fluid
Construction Grammar, a self-sufficient unit of knowledge that pairs a form with a meaning and an effect and
carries its origin and the parents it was made from. Keep the sentences on determinism, the grammar as a harness,
the Bonfire, lookup and adoption, breadth, issuance and lineage. Replace the sentence on nodes and the ceiling
with two: nodes supply the computation and pledge stake to the Bonfire they serve; when the epoch budget is
divided, each Bonfire's credit is multiplied by the stake pledged to it, so where the pledges sit is how the
network states its priorities, and a Bonfire with no credit is paid nothing. The closing sentence becomes: under
the assumptions of Section `sec:security` posing as many does not pay where what a pledge earns for each unit of
credit stays below the cost of capital plus the expected loss from being caught, which depends on how much stake
is pledged.
- [ ] **Step 4: Abstract.** After the sentence on determinism add one: an agent applies a construction on every
recall, so its use can be counted while access stays open. Replace the sentence on nodes and the ceiling, and the
closing clause on the ceiling rate, with the wording of Step 3, shortened to two sentences.
- [ ] **Step 5: Verify**

Run: `make -C paper-value pdf check && make -C paper-value lint 2>&1 | grep 'missing term'; grep -c ceiling paper-value/sections/intro.tex`
Expected: build and check pass; the missing terms left are `micropublication`, `carrier` and
`sec:transmission`; the count is 0.

- [ ] **Step 6: Commit**

### Task 4: The unit

**Files:**
- Modify: `paper-value/sections/constructions.tex`, `paper-value/sections/appendix.tex` (glossary)

**Interfaces:**
- Consumes: `clark2014micropublications`.
- Produces: the definition "a construction is a self-sufficient unit of knowledge: a form, a meaning and an
  effect, registered with its origin and its parents".

- [ ] **Step 1: "The unit".** Open with the definition above. Keep the three sentences on form, meaning and
effect. Add: its registration gives it an origin, a time and the parents it was made from, so it can be cited and
reused on its own; in this it resembles a micropublication, with the sentence from the
`clark2014micropublications` row, cited.
- [ ] **Step 2: The paragraph on generality.** Order the examples from largest to smallest: an abstract schema for
stating a claim with its evidence, a fixed phrase that stands for a settled argument, a pattern with open slots, a
coined term. Keep the citation and the closing sentence.
- [ ] **Step 3: The built example.** Keep "file $X$" unchanged, introduced as the smallest kind and the one that
exists today.
- [ ] **Step 4: Glossary.** Add in alphabetical place. Carrier: a member of two Bonfires, or an agent of one
that meets an agent of another, through whom a form arrives where it cannot yet be read. Construction: a
self-sufficient unit of knowledge: a form, a meaning and an effect, registered with its origin and its parents.
Recall: one application of a construction by an agent in a reading.
- [ ] **Step 5: Verify**

Run: `make -C paper-value pdf check && make -C paper-value lint 2>&1 | grep 'missing term'`
Expected: build and check pass; the only missing term left is `sec:transmission`.

- [ ] **Step 6: Commit**

### Task 5: Transmission

**Files:**
- Modify: `paper-value/sections/adoption.tex`, `paper-value/main.tex` (order of `\input` lines),
  `paper-value/sections/reward.tex` (one sentence)
- Create: `paper-value/figures/fig-transmission.tex`

**Interfaces:**
- Consumes: `bettencourt2006power`, `wu2007novelty`; the existing keys `dallasta2006nonequilibrium`,
  `lu2009naming`; "carrier".
- Produces: `sec:transmission` (a second label on the section that keeps `sec:adoption`), `fig:transmission`.

- [ ] **Step 1: `main.tex`.** Move `\input{sections/adoption}` to the line after `\input{sections/encounters}`,
ahead of `agreements`.
- [ ] **Step 2: `adoption.tex`, title and opening.** `\section{Transmission}\label{sec:adoption}\label{sec:transmission}`.
The opening paragraph becomes: a construction passes between Bonfires the way an infection passes between people,
and it is taken up only by a Bonfire that needs it. The carrier is a member of two Bonfires, or an agent of one
that meets an agent of another: a form is used where the inventory cannot read it. The protocol gives that
passage five steps; Figure `fig:adoption` shows one passage and Figure `fig:transmission` shows many.
- [ ] **Step 3: `adoption.tex`, the five steps.** Unchanged.
- [ ] **Step 4: `adoption.tex`, a new paragraph "What is counted".** Epidemiology separates how many are newly
infected in a period from how many are infected at one time, and models of that kind have been fitted to the
spread of an idea, cited `bettencourt2006power`. The protocol counts the second: breadth is the number of Bonfires
that hold a construction in an epoch, and nothing is counted for the passage itself (Section `sec:reward`).
- [ ] **Step 5: `adoption.tex`, a new paragraph "Many Bonfires".** Where two constructions answer the same need
and start in different groups of Bonfires, each spreads through its own group; where the groups meet, both can
last, cited `dallasta2006nonequilibrium,lu2009naming`. One sentence points to Section `sec:prior` for what that
means for consensus. Keep the existing closing paragraph ("Adoption is free...") last.
- [ ] **Step 6: `fig-transmission.tex`.** Three groups of five Bonfires, left to right, each group a ring of small
circles joined to its neighbours; two links join each pair of neighbouring groups. Two constructions: $x$,
originated in the left group, drawn in `cxnnavy`; $z$, originated in the right group, drawn in `okgreen`. A
Bonfire that holds a construction is a filled circle in its colour; one that has it on trial is a white circle
with a thick border in its colour; one not yet reached is a white circle with a thin `black!40` border; an
originator has a double border. The left group all hold $x$, the right group all hold $z$; in the middle group
two hold $x$, two hold $z$ and one has $z$ on trial. An arrow (the `desc` style of `fig-adoption`) in the
construction's colour runs to each Bonfire from the one it took the construction from. A legend line under the
drawing names the three states. Width at most `\textwidth`, height about 4 cm. Input it in `adoption.tex` after
"Many Bonfires" with the caption: "Transmission across Bonfires (thought experiment). Two constructions that
answer the same need start in different groups. Each spreads through its own group, and the middle group holds
both. Breadth counts the filled circles other than the originator."
- [ ] **Step 7: `reward.tex`, "Why holding, and not spread".** Add the sentence from the `wu2007novelty` row,
cited, after the sentence on fashions.
- [ ] **Step 8: Verify**

Run: `make -C paper-value pdf check && make -C paper-value lint 2>&1 | grep -E 'missing term|host names'`
Expected: build and check pass with no undefined reference; grep prints nothing.

- [ ] **Step 9: Commit**

### Task 6: Recall and reporting

**Files:**
- Modify: `paper-value/sections/encounters.tex`, `paper-value/sections/security.tex` (one limit)

**Interfaces:**
- Consumes: `lewis2020rag`; "recall"; the tally of `app:built`.
- Produces: the paragraphs `Recall` and `Why a Bonfire reports` in `sec:encounters`.

- [ ] **Step 1: `encounters.tex`, a new paragraph "Recall" after "The receipt".** A person who has read a thing
uses it afterwards from memory, and those uses leave nothing behind. An agent that reads through an inventory
applies its constructions on every recall, and the protocol requires each application to end in a receipt; keeping
knowledge outside a model and fetching it at the moment of use is an established design, cited `lewis2020rag`. A
receipt names the constructions a reading needed and where they were registered, which is the work a citation
does, and it is produced by the reading itself.
- [ ] **Step 2: `encounters.tex`, a new paragraph "Why a Bonfire reports".** Three reasons, one sentence each. A
Bonfire's agent already keeps a tally of how each construction in its inventory served, because standing depends
on it (Appendix `app:built`). Use is free, so withholding a receipt avoids no charge. A node commits to all of an
epoch's receipts under one root, so leaving some out is a separate act with nothing to gain. Close with: whether
receipts should also feed a score at the level of the network is open (Section `sec:open`).
- [ ] **Step 3: `security.tex`, the limit "Breadth can be bought".** The second sentence becomes: a Bonfire needs
one reading an epoch to hold a construction, so an originator can pay independent Bonfires, outside the protocol,
to hold what they do not need. Keep the rest.
- [ ] **Step 4: Verify**

Run: `make -C paper-value pdf check && grep -n 'earns nothing by it' paper-value/sections/*.tex; grep -c 'protocol requires' paper-value/sections/encounters.tex`
Expected: build and check pass; the first grep prints nothing; the count is at least 2.

- [ ] **Step 5: Commit**

### Task 7: Stake multiplies credit

**Files:**
- Modify: `paper-value/sections/reward.tex`, `paper-value/sections/bond.tex`,
  `paper-value/sections/agreements.tex` (one clause), `paper-value/sections/conclusion.tex`,
  `paper-value/sections/appendix.tex` (glossary)

**Interfaces:**
- Consumes: `kleinberg2011credit`, optionally `cong2021tokenomics`.
- Produces: `eq:weight` (replaces `eq:ceiling`), `tab:epoch` with the numbers below, the symbols `C_B`, `w_B`,
  `R`. Task 8 argues from them.

- [ ] **Step 1: `reward.tex`, "Division".** A fixed fraction of the epoch budget is set aside for spot checks, and
$R$ is the rest. $R$ is divided among Bonfires in proportion to weight. A Bonfire's weight is its credit
multiplied by the stake pledged to it: with $C_B$ its credit after lineage transfers and $k_B$ the number of nodes
pledged to it,

```latex
\begin{equation}\label{eq:weight}
  w_B \;=\; C_B\,k_B , \qquad e_B \;=\; R\,\frac{w_B}{\sum_j w_j} .
\end{equation}
```

The whole of $R$ is paid. A Bonfire with no credit has no weight, whatever is pledged to it. Keep the sentences on
the share $s$ and on competing for nodes. Open the section's first sentence without the word "ceiling".
- [ ] **Step 2: `reward.tex`, the worked epoch.** Parameters: $n_0 = 3$, $g(n) = n - 2$ for illustration,
$\lambda = 0.1$, $s = 0.4$, $R = 1{,}000$; the sentence on the ceiling rate and the pledge size goes. Bonfire $A$
has four nodes pledged to it and Bonfire $B$ has six. The table's rows, in order:

| | Bonfire $A$ | Bonfire $B$ |
|---|---|---|
| Credit from breadth | $x$: 4, $y$: 0 | $z$: 2 |
| After the lineage share (0.2 from $z$ to $x$) | 4.2 | 1.8 |
| Share of 1,000 by credit alone | 700 | 300 |
| Nodes pledged | 4 | 6 |
| Weight | 16.8 | 10.8 |
| Paid | 609 | 391 |
| to nodes (share $s$) | 244 | 156 |
| to stakeholders | 365 | 235 |

Caption: "A worked epoch (thought experiment), rounded to whole units. The whole budget is paid. $B$ has less
credit than $A$ and more stake pledged to it, and is paid 391 where credit alone would bring it 300.
Construction $y$, held by two Bonfires, earns nothing."
- [ ] **Step 3: `bond.tex`, "The ceiling" becomes "The weight".** Remove the equation and every sentence on the
ceiling. In this order: stake makes a Bonfire and a node answerable, and it weighs: a Bonfire's credit is
multiplied by the stake pledged to it when the epoch budget is divided (Equation `eq:weight`). Breadth earns the
credit, and the pledges show what those who commit stake want more of; where the pledges sit is how the network
states its priorities. As a thought experiment, a Bonfire for mathematics with committed backers and a Bonfire for
cooking with wide uptake stand to one another as $B$ to $A$ in Table `tab:epoch`: both are paid, and the pledges
bring them closer. A pledge earns nothing where there is no credit. Weight is linear in the number of pledges, so
dividing or combining nodes changes nothing. A new Bonfire serves itself, and its weight comes from its own
pledge. Stake alone has directed rewards elsewhere, and there rewards followed stake and not service (Section
`sec:prior`); here stake multiplies a quantity that stake cannot produce. Add the sentence from the
`kleinberg2011credit` row, cited.
- [ ] **Step 4: `bond.tex`, what a pledge earns.** A node receives its part of the share $s$: a pledge behind
Bonfire $B$ earns $s\,y\,C_B\,q$ in an epoch, where $y$ is what the epoch pays for each unit of pledged stake and
each unit of credit (Section `sec:security`). That amount does not fall as more nodes pledge to the same Bonfire,
so pledges that seek only the best return gather behind the Bonfires with the most credit. The multiplier raises a
Bonfire with less credit where its backers pledge for another reason, or where it passes its nodes a larger
share. Whether a node's income should stay a share of its Bonfire's payment is open (Section `sec:open`).
- [ ] **Step 5: `bond.tex`, a new paragraph "What stake is for", before "Faults".** **Default**, section 20 open
question 3; skip this step and drop `cong2021tokenomics` if Carlos has said no. Stake is held for three uses: a
bond, without which a Bonfire does not count toward anyone's breadth; a pledge, without which a node cannot serve;
and the same pledge as a statement of priority. Each is acquired and locked, so the stake committed grows with the
number of Bonfires and nodes; the sentence from the `cong2021tokenomics` row, cited. Supply and issuance are
specified in the token model document.
- [ ] **Step 6: `agreements.tex`.** "what can be earned is capped by the stake committed" becomes "what is earned
is in proportion to the stake committed".
- [ ] **Step 7: `conclusion.tex`.** The sentence on nodes becomes: nodes supply computation, and the stake they
pledge is multiplied into the credit of the Bonfire they serve, which is how the network states its priorities.
The sentence on the ceiling rate becomes: where enough stake is pledged that a pledge earns, for each unit of
credit, no more than the cost of capital plus the chance of being caught posing as many, a community that wants
to earn has one course open, and keep the rest of that sentence.
- [ ] **Step 8: Glossary.** Remove "Ceiling". Add Weight: a Bonfire's credit multiplied by the number of nodes
pledged to it; the epoch budget is divided in proportion to it. Pledge: the fixed stake a node commits to one
Bonfire it serves; pledges multiply that Bonfire's credit.
- [ ] **Step 9: Verify**

Run: `make -C paper-value pdf check && grep -nE '\bceilings?\b' paper-value/sections/{reward,bond,agreements,conclusion,appendix}.tex`
Expected: build and check pass with no undefined reference to `eq:ceiling`; grep prints nothing. By hand:
$4.2 \times 4 = 16.8$, $1.8 \times 6 = 10.8$, $1000 \times 16.8 / 27.6 = 608.7$, $1000 \times 10.8 / 27.6 = 391.3$,
$0.4 \times 609 = 243.6$, $0.4 \times 391 = 156.4$; each column of the table sums to its "Paid" row.

- [ ] **Step 10: Commit**

### Task 8: Security under the multiplier

**Default**, section 20 open question 1: the derivation below is the writer's and Carlos has not yet accepted it.
The reviewer re-derives it before the task is closed.

**Files:**
- Modify: `paper-value/sections/security.tex`, `paper-value/sections/open.tex` (the Parameters item)

**Interfaces:**
- Consumes: `eq:weight`, `C_B`, `R`; `budish2018limits`.
- Produces: `eq:ring` restated in terms of `y`; two new limits.

- [ ] **Step 1: The proposition.** Its last sentence becomes: where it does so by posing as several Bonfires, it
commits a fault, and under the assumptions and limits below it is paid only in proportion to stake it puts at
risk, at a rate that falls as honest stake is pledged.
- [ ] **Step 2: The table of attacks.** The row "One party posing as several Bonfires" answers: paid only in
proportion to stake at risk; the bonds and the chance of challenge (below). No other row changes.
- [ ] **Step 3: "Posing as many", the argument in words.** Keep the first paragraph. The second becomes: each
sham Bonfire must carry the minimum bond. The originating Bonfire is paid in proportion to its credit multiplied
by the pledges behind it, so the party must also commit pledges. All of that stake has a holding cost and all of
it may be lost in any epoch.
- [ ] **Step 4: "Posing as many", the condition.** Define $y = R / (q \sum_j C_j k_j)$, so that
$e_B = y\,C_B\,k_B\,q$. An honest node behind $B$ earns $s\,y\,C_B\,q$ on a pledge that costs $r\,q$ to hold, and
profits when $s\,y\,C_B > r$. A party that poses as $n \ge n_0$ Bonfires and serves its originating Bonfire with
$k$ nodes of its own has credit $g(n)$ and is paid at most $y\,g(n)\,k\,q$, keeping both shares; its own weight
only lowers $y$. Its stake is $n\,m + k\,q$. It does not profit when

```latex
\[
  y\,g(n)\,k\,q \;\le\; \bigl(r + (1-\varphi)\,p\bigr)\,(n\,m + k\,q),
\]
```

for which it is enough that $y\,g(n) \le r + (1-\varphi)\,p$. The displayed condition `eq:ring` becomes

```latex
\begin{equation}\label{eq:ring}
  \frac{r}{s\,C_B} \;<\; y \qquad\text{and}\qquad y\,g(n) \;\le\; r + (1-\varphi)\,p ,
\end{equation}
```

with one sentence in words: serving an honest Bonfire pays a node its cost of capital, and a party that fakes a
breadth of $n$ earns for each pledge no more than that cost plus the chance of being caught. Add the sentence
from the `budish2018limits` row, cited. Keep the paragraph on an honest Bonfire tempted to add sham holders, and
the list (a) to (f), with (a) reading "the minimum bond is enforced".
- [ ] **Step 5: Limits.** Keep all that do not mention the retired rule. Rewrite the one that begins "While stake
is locked" with $y\,g(n)$ in place of the retired symbol. Add two. First: $y$ is not set by the protocol. It is
the epoch budget divided by the weighted stake, so it is high while little stake is pledged, and in a young
network the right-hand inequality of (\ref{eq:ring}) fails until honest stake arrives. Second: a party's payment
is the product of the breadth it fakes and the stake it pledges, while its cost is their sum; the minimum bond
therefore has to be of the order of the stake pledged behind a typical Bonfire, or faking more Bonfires pays more
than it costs.
- [ ] **Step 6: `open.tex`, "Parameters".** Remove the retired rate from the list. Add "the minimum bond $m$
relative to the stake pledged behind a Bonfire".
- [ ] **Step 7: Verify**

Run: `make -C paper-value pdf check && make -C paper-value lint 2>&1 | grep -A20 superseded | grep -E 'security|open'`
Expected: build and check pass; grep prints nothing. By hand, with the worked epoch and $q = 1$: $y = 1000 / 27.6
= 36.2$; a node behind $A$ earns $0.4 \times 36.2 \times 4.2 = 60.9$, which is $244 / 4$; behind $B$,
$0.4 \times 36.2 \times 1.8 = 26.1$, which is $156 / 6$.

- [ ] **Step 8: Commit**

### Task 9: Prior work and open problems

**Files:**
- Modify: `paper-value/sections/prior.tex`, `paper-value/sections/open.tex`

**Interfaces:**
- Consumes: the keys of Task 2 marked "prior" and "open".
- Produces: the items of `sec:open` that Tasks 6, 7 and 8 point to.

Each paragraph below is at most four sentences and ends with what the paper takes or where it departs.

- [ ] **Step 1: New paragraph "Knowledge that resists sale", placed first.** The sentences from the rows
`arrow1962welfare`, `romer1990endogenous`, `hirshleifer1971private`, `kremer1998buyouts` and
`boldrin2008competitive`, grouped as the problem (the first two) and three answers that leave access open. Ends:
the protocol leaves access open as they do, and pays from issuance according to breadth.
- [ ] **Step 2: "The scientific process".** Add the sentence from the `strevens2003priority` row before "A result
is free to use", and the sentence from the `kleinberg2011credit` row after it. Ends as it does now.
- [ ] **Step 3: New paragraph "Units of publication".** The sentences from `kuhn2015publishing` and
`kuhn2014trusty`, with a back reference to Section `sec:constructions` for micropublications. Ends: a
construction adds to such a unit an effect, and a use that anyone can repeat.
- [ ] **Step 4: New paragraph "Markets on scientific claims".** The sentences from `hanson1995gambling` and
`dreber2015markets`. Ends: those markets settle on whether a claim is true and need someone to judge it; the
protocol settles each epoch on whether a construction is still held.
- [ ] **Step 5: "Paying on speech and attention".** Add the sentence from the `simon1971designing` row as the
paragraph's second sentence.
- [ ] **Step 6: "Issuance that follows opinion, stake or volume".** The closing sentence becomes: these are the
reasons the second agreement is reached by re-execution, where there is nothing to copy; that stake multiplies
credit and earns nothing without it; and that what earns credit is breadth and not volume. Add before it one
sentence that states the resemblance plainly: among Bonfires that have credit, more stake brings more reward, as
in the systems above.
- [ ] **Step 7: `open.tex`.** Extend "Payment from use" with: one form it could take is a funder that adds to the
epoch budget for constructions that answer a named group of unanswered lookups, with the sentence from the
`hanson1995gambling` row. Extend "The shape of the reward" with the sentence from the `buterin2019flexible` row as
one candidate. Add two items. *Stake that follows return.* Whether a node's income should stay a share of the
payment of the Bonfire it is pledged to, since pledges that seek only return gather behind the Bonfires with the
most credit. *A Bonfire's own score.* Whether a Bonfire's receipts feed a score at the level of the network, in
addition to the standing it keeps for itself.
- [ ] **Step 8: Verify**

Run: `make -C paper-value all`
Expected: build, check and lint all pass; `lint: clean`; the page count printed is at most 20.

- [ ] **Step 9: Commit**

### Task 10: Reconcile and record

**Files:**
- Modify: `paper-value/refs.bib`, `paper-value/claims.csv`, `paper-value/sources/README.md`,
  `docs/superpowers/specs/2026-11-13-determining-value-v2-design.md` (one line at the end of section 20)

- [ ] **Step 1: Every new key is cited, and every citation has a row.** For each key of Task 2, `grep -c` over
`sections/` and `main.tex` is at least 1; a key with no citation is removed from `refs.bib` with its row. Each
row's `section` column names the section that now cites it, and its `claim` column is the sentence as written.
- [ ] **Step 2: `sources/README.md`.** Add "(cited)" after each entry the paper now cites. Change nothing else.
- [ ] **Step 3: Read the abstract, the introduction and the conclusion in the built PDF** as one argument. They
name, in this order: the unit, transmission, recall, breadth, the weight and priorities, stake. Fix a sentence
that names them out of order or uses a word outside the fixed vocabulary for one of them.
- [ ] **Step 4: Full build**

Run: `make -C paper-value all`
Expected: `main.log: no undefined references or citations`, the page count, `lint: clean`.

- [ ] **Step 5: Record.** Append to section 20 of the design: "Written into the paper on <date>, <n> pages, from
commit <first> onward (tasks 1 to 10 of the literature rewrite plan)."
- [ ] **Step 6: Commit, and report** the commit range and the page count to Carlos. Nothing is pushed and nothing
is copied to `../determining-value/`.
