# Determining Value in the Space of Ideas v2 Whitepaper Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Write the v2 whitepaper as a LaTeX document in `paper-value/` that builds to a 9 to 12 page PDF and
specifies the protocol the design describes.

**Architecture:** A standalone LaTeX paper beside the companion paper, with the same preamble and build tooling but no
generated numbers. One file per section. A `lint` target stands in for tests: it fails the build on undefined
references, unverified bibliography entries, banned wording, leftover markers and a page count outside the range.

**Tech Stack:** LaTeX (article class, natbib numeric, TikZ), built with latexmk when on PATH and otherwise
`.tools/tectonic`; GNU make; grep and awk for the lint.

**Spec:** `docs/superpowers/specs/2026-11-13-determining-value-v2-design.md`. Read it whole before any task. Section
numbers below written "spec 5.6" refer to it. Version 1 is at
`/mnt/ssd/at0x_relocated/Downloads/Determining_Value_In_The_Space_Of_Ideas(1).pdf`.

## Global Constraints

- Title: "Determining Value in the Space of Ideas", marked as version 2. Author: Carlos A. Vera, M.D., Bonfires.ai.
  No other author. v1's authors are credited by citing v1.
- A whitepaper in the vein of the Bitcoin whitepaper: short, linear, each section one job. No experiment, no test
  plan section, no survey of related work.
- 9 to 12 pages including references and appendix.
- Every rule is stated in plain words before any formula. A formula appears only where it defines a rule.
- Examples are thought experiments and are labelled so. No real community, customer or person is named as an example.
- No marketing language, no product claims, no token sale, no supply figures, no issuance schedule. The paper says
  once that issuance is specified in a separate token model document, and otherwise says "the epoch budget".
- Every status is explicit: built, proposed, or untested.
- Not claimed: that the protocol is sybil-proof; that paying on reuse has been shown to fix earlier systems; that the
  security statement is a theorem. It is "Proposition", with assumptions listed.
- Not claimed: a published link between Snowball-style consensus and the naming game.
- A source is cited only after the writer has opened its primary text. An entry that cannot be opened is dropped and
  the sentence that needed it is reworded or removed.
- Outside-service searches contain only the cited works' titles and authors, as the companion's `refs.bib` header says.
- Fixed vocabulary, spelled exactly so: Bonfire, agent, backer, checker, host chain, construction, grammar, encounter,
  receipt, lineage, gap, standing, bond, originator, reader, epoch, epoch budget, paid use.
- Fixed symbols, used only in the security section and the reward section: `b` bond of one Bonfire, `c` ceiling rate
  (most a Bonfire can earn per epoch per unit of bond), `r` cost of capital per epoch, `p` probability per epoch that
  a ring is challenged and slashed, `k` ring size, `M` pair cap per epoch, `R` epoch budget.
- Commit after each task with the repo's `/commit` skill. Do not push.

## Review Focus

The ways this paper is most likely to fail a reader that no single task's lint catches. Each has a check in the task
named.

1. A rule appears as a formula with no plain statement before it. Reader expects the sentence first. Checked in
   Tasks 4 and 5, step "plain-words pass".
2. A term is used before it is defined, or under a second name (adopter for reader, stake for bond). Checked in
   Task 7 by the vocabulary grep.
3. An overclaim slips in: "sybil-proof", "prevents", "guarantees", "solves". Checked by `make lint` from Task 1 on.
4. A statement of what exists reads as built when it is proposed. Checked in Task 6, step "status pass".
5. The worked bound is asserted but its assumptions are not all listed beside it. Checked in Task 5.

---

## File Structure

```
paper-value/
  Makefile             build, check, lint
  main.tex             preamble, title block, abstract, \input of each section, bibliography
  refs.bib             only works the text cites; every entry has a `verified` field
  sections/
    intro.tex          1  Introduction
    constructions.tex  2  Constructions
    encounters.tex     3  Encounters and receipts
    agreements.tex     4  Three agreements
    lineage.tex        5  Lineage
    reward.tex         6  Reward
    bond.tex           7  The bond
    security.tex       8  Security
    prior.tex          9  Relation to prior systems and to the scientific process
    open.tex           10 Open problems
    conclusion.tex     11 Conclusion
    appendix.tex       A  Glossary; B  What is built today
  figures/
    fig-life.tex       the life of a construction (spec 5.4)
    fig-lineage.tex    a lineage with a shared repair (spec 5.6)
```

Section labels, fixed so that tasks can cross-reference: `sec:intro`, `sec:constructions`, `sec:encounters`,
`sec:agreements`, `sec:lineage`, `sec:reward`, `sec:bond`, `sec:security`, `sec:prior`, `sec:open`,
`sec:conclusion`, `app:glossary`, `app:built`. Figure labels: `fig:life`, `fig:lineage`. Table label for the three
agreements: `tab:agreements`. Proposition label: `prop:service`. Equation labels: `eq:ceiling`, `eq:ring`.

---

### Task 1: Scaffold that builds and lints

**Files:**
- Create: `paper-value/Makefile`, `paper-value/main.tex`, `paper-value/refs.bib`, the twelve files under
  `paper-value/sections/`, the two under `paper-value/figures/`
- Modify: `.gitignore` (add the `paper-value/*.aux` family, mirroring the `paper/*` lines)

**Interfaces:**
- Produces: `make -C paper-value` (build then check then lint), `make -C paper-value lint`, the labels above, and the
  macros `\cnst{}` and `\code{}` copied from `paper/main.tex`.

- [ ] **Step 1: Write the Makefile with the lint that will fail**

Copy `paper/Makefile` and remove the `numbers` and `strict` targets and every dependency on them. Keep `pdf`, `check`
and `clean` as they are. Add `lint`, and make `all` run `pdf`, `check`, `lint` in that order. `lint` fails when any of
these holds, printing which:

- `main.log` lacks a line matching `Output written on main.pdf \(([0-9]+) pages` or the number is below 9 or above 12.
- Any `@` entry in `refs.bib` has no `verified` field.
- `grep -rniE` over `main.tex sections figures` finds any of:
  `sybil-?proof|\bguarantee|\bprevents\b|\bsolves\b|\\begin\{theorem\}|revolutionary|seamless|cutting-edge|`
  `game-chang|\bunlock|TODO|TBD|\[call\]|\[decided\]|\[found\]|Crypto Mondays|Genesis|\bNFT\b|mint\.bonfires`.
  One exception is allowed by an end-of-line comment `% lint: allow`, for the sentence that says the protocol is
  "not sybil-proof".
- `grep -rnwE "adopter|adopters|staker|stakers"` over `sections` finds anything (the fixed words are reader, backer).

- [ ] **Step 2: Write `main.tex` and empty section files**

Preamble copied from `paper/main.tex` lines 14 to 55 (through `\pagestyle{plain}`), minus the `\input{numbers}` line.
Add `\newtheorem{proposition}{Proposition}` (needs `amsthm`). `pdftitle` is the title above, `pdfauthor` as above.
Title block in the companion's style: title, "Version 2", author, "Bonfires.ai", "Draft, 2026-11-13". An `abstract`
environment with one sentence for now. Then `\input{sections/...}` in the order of the file structure,
`\bibliographystyle{plainnat}`, `\bibliography{refs}`, `\appendix`, `\input{sections/appendix}`. Each section file
holds only its `\section{...}\label{...}` line. Header comment of `main.tex`: the Global Constraints, as rules for the
document. `refs.bib` starts with a header comment stating the verification rule and no entries.

- [ ] **Step 3: Run the build and see lint fail on page count only**

Run: `make -C paper-value`
Expected: PDF builds, `check` passes, `lint` FAILS with the page-count message (1 or 2 pages) and nothing else.

- [ ] **Step 4: Commit**

Message: `paper-value: scaffold for the v2 whitepaper (builds; lint fails on length until written)`.

---

### Task 2: The bibliography, verified

**Files:**
- Modify: `paper-value/refs.bib`

**Interfaces:**
- Produces: these citation keys, which later tasks use exactly. Shared keys keep the companion's spelling; look them
  up in `paper/refs.bib` and copy those entries whole, `verified` field included.

  Protocol and consensus: `lamport1982byzantine`, `canetti2011delegation`, `luu2015verifier`,
  `teutsch2019truebit`, `ball2018useful`, `nakamoto2008bitcoin` (cited once, in section 4, as an example of a host
  chain).
  Fake identities and collusion: `stannat2021sybil`, `cao2012sybilrank`, `buterin2019pairwise`,
  `ohta2008anonymity`, `alon2011sum`.
  Prior systems: `cortes2025value` (v1, as an unpublished whitepaper), `lui2025bittensor`,
  `bittensor2026weightcopy` (the documentation page), `li2019steem`, `yang2025farcaster`, `vonwachter2022nft`
  (the LooksRare study, arXiv 2212.01225; confirm the first author's name on the page and rename the key if wrong).
  Language: `nevens2022language`, `baronchelli2006sharp`, `dallasta2006nonequilibrium`, `lu2009naming`,
  `xie2011social`, `ashery2025emergent`, `altmann2011niche`, `stewart2018fetch`, `tarrade2024position`,
  `luo2019bleaching`, `bentley2008drift`, plus the companion's keys for FCG and for PyFCG's naming game
  (`steels1995spatial`, `vaneecke2025pyfcg`, and the Beuls and Van Eecke FCG overview under its existing key).
  Science: `merton1957priorities`, `dasgupta1994economics`, `hull1988science`, `popper1959logic`,
  `lakatos1970falsification`, `kuhn1962structure`, `dreber2015markets`, `galison1997image`.
  Companion: `vera2026constructions` (in preparation), `memorykernel2026` (the public repository, version 2.0.1).

- [ ] **Step 1: Copy shared entries, then add each new entry only after opening its primary page**

For each new key: open the arXiv abstract page, the ACL Anthology page, the publisher's page or the author's hosted
PDF; take title, authors, year and venue from that page; write `verified = {<what was opened>, 2026-11-13}`. URLs the
research already opened are in spec section 11. Books (Popper, Lakatos, Kuhn, Hull, Galison) are verified against a
publisher or library catalogue page for the bibliographic record only, and `verified` says so.

- [ ] **Step 2: Record what could not be verified**

Any key that cannot be opened is left out and listed in the header comment under "left out", with the reason, in the
style of `paper/refs.bib`. Expected candidates: Cheng and Friedman 2005 (not in the key list for that reason), and
any science entry whose record cannot be confirmed. The 25% tipping figure is not used anywhere in the paper.

- [ ] **Step 3: Run lint**

Run: `make -C paper-value lint`
Expected: no "entry without verified field" message. (Page count still fails.)

- [ ] **Step 4: Commit**

Message: `paper-value: bibliography, each entry checked against its primary page`.

---

### Task 3: Sections 1 to 3 and the glossary

**Files:**
- Modify: `paper-value/sections/intro.tex`, `constructions.tex`, `encounters.tex`, `appendix.tex`

**Interfaces:**
- Consumes: citation keys from Task 2.
- Produces: the definitions every later section relies on. Later tasks use these terms without redefining them.

- [ ] **Step 1: Write the Introduction (about 1 page)**

Content, in order: the problem (paying for knowledge without paying for opinion: a vote, a price and an engagement
score are opinions, and systems that pay on them are gamed at them); the answer in one paragraph (spec section 2,
"The thesis"); one paragraph on what changes from v1, citing `cortes2025value` and giving the rows of spec section 4
as prose, without the corrections to v1's mathematics beyond one sentence; a closing paragraph listing the sections.
State here, once, that the paper is indifferent to whether discourse is produced by people or by agents, and why
(spec 5.1).

- [ ] **Step 2: Write Constructions (about 1 page)**

Content: form, meaning, effect, with the effect credited to the companion paper; the levels of generality as a short
list, each example labelled a thought experiment; the grammar as a Bonfire's product and the base grammar that is
never published and earns nothing; the unit of account is the construction and why (spec 5.2); standing and the
published entrenchment rule with its values, citing `nevens2022language`, and the authors' statement that exact
values do not change the dynamics.

- [ ] **Step 3: Write Encounters and receipts (about 1 page)**

Content: the participants (spec 5.1); an encounter as one naming-game round; what success means in a form a checker
can replay (spec 5.5, first bullet of the replay definition); what a receipt holds and that both parties sign it;
what a checker may see (spec 5.3, "What a checker may see"); the gap as a recorded failure to read. One thought
experiment, labelled, walking a single round between two agents of different Bonfires.

- [ ] **Step 4: Write Appendix A, the glossary**

One line each for the fixed vocabulary in Global Constraints, in the words the three sections used.

- [ ] **Step 5: Build and lint**

Run: `make -C paper-value`
Expected: builds; `check` passes; lint reports only the page count.

- [ ] **Step 6: Commit**

Message: `paper-value: introduction, constructions, encounters and receipts, glossary`.

---

### Task 4: Sections 4 to 6 and the two figures

**Files:**
- Modify: `paper-value/sections/agreements.tex`, `lineage.tex`, `reward.tex`, `paper-value/figures/fig-life.tex`,
  `fig-lineage.tex`

**Interfaces:**
- Consumes: terms from Task 3; `tab:agreements`, `fig:life`, `fig:lineage` labels.
- Produces: the rules the security section argues from: the four conditions of a paid use; the evidence rule; the
  vesting rule; the lineage rule. Task 5 refers to them by `\ref{sec:reward}` and `\ref{sec:lineage}`.

- [ ] **Step 1: Write Three agreements (about 1 page)**

The table of spec 5.3 as `tab:agreements`, three rows, citing `lamport1982byzantine`, `canetti2011delegation`,
`luu2015verifier`. Around it: one paragraph per row. State plainly that the first two rows are borrowed and the
third is where the difficulty lies. State that the paper does not design a host chain. Then the six steps of the
life of a construction (spec 5.4) as a numbered list, with `fig:life`.

- [ ] **Step 2: Draw `fig-life.tex`**

TikZ, in the companion's colours (`cxnnavy`, `cxngreen`). Six boxes left to right or in two rows: Publish, Adopt,
Encounter, Check, Repair, Settle. An arrow from Repair back to Publish labelled "a new construction with two
parents". Caption states that adoption is free and cannot be refused.

- [ ] **Step 3: Write Lineage (about 1 page)**

Content from spec 5.6, "Credit along a lineage": repair yields a construction shared by both sides, split equally;
each half passes up its own ancestry; an ancestor is credited for what its descendants could not do without it,
measured by replaying an encounter with and without a construction; a child earns only what its parents could not
do, so a near-copy earns nothing; use by any originator is own use, so co-originators cannot pay each other. State
the two-way case in one sentence (spec 5.4, last paragraph). Name the open detail: several constructions used in one
encounter, and say the order-independent treatment is left to section 10.

- [ ] **Step 4: Draw `fig-lineage.tex`**

TikZ. Two columns for two Bonfires, each with a parent construction. A failed encounter between them (marked), a
child below joined to both parents, and under the child a later use by a third Bonfire with credit arrows: half to
each side, then up each column. Caption states the equal split.

- [ ] **Step 5: Write Reward (about 1 page)**

Content: the four conditions of a paid use (spec 5.5); that adoption alone is unpaid, citing `tarrade2024position`,
`luo2019bleaching`; the three rules of spec 5.6 in words (evidence, failure removes a construction from where it
does not fit, vesting); that failures are never subtracted from earnings and why; that low-information use is unpaid
and not punished. At most one formula: the evidence rule, if and only if it can be stated without undefined terms;
otherwise words only, with the measure named as a parameter left to section 10.

- [ ] **Step 6: Plain-words pass (Review Focus 1)**

For every displayed formula in these three files, confirm the sentence immediately before it states the same rule
without symbols. Fix any that does not.

- [ ] **Step 7: Build and lint**

Run: `make -C paper-value`
Expected: builds; `check` passes; both figures render; lint reports at most the page count.

- [ ] **Step 8: Commit**

Message: `paper-value: three agreements, lineage, reward; two figures`.

---

### Task 5: Sections 7 and 8, with the worked bound

This is the one task that derives something the spec does not contain. The approach is fixed here so that the writer
does not have to invent it; the result is reviewed by Carlos before Task 6 starts.

**Files:**
- Modify: `paper-value/sections/bond.tex`, `security.tex`

**Interfaces:**
- Consumes: the rules of Task 4; symbols `b c r p k M R` from Global Constraints; `prop:service`, `eq:ceiling`,
  `eq:ring`.
- Produces: the proposition and the bound that the conclusion and the abstract restate.

- [ ] **Step 1: Write The bond (about 1.5 pages)**

Content from spec 5.8 and 5.7, in this order:

- What backers do, and that they share the Bonfire's rewards: they underwrite it. The stake makes a Bonfire
  answerable; it does not score it.
- The ceiling, stated in words and then as `eq:ceiling`: a Bonfire's earnings in an epoch are at most `c` times its
  bond `b`. Linear on purpose: splitting one bond across several Bonfires leaves the total ceiling unchanged. Cite
  `lui2025bittensor` for what happens when stake raises the score itself.
- How much a reader's use counts: why readers cannot be treated alike (`stannat2021sybil`); trust starts at each
  Bonfire in proportion to its bond, with no chosen seed set, and flows along checked encounters; each pair is capped
  at `M` per epoch (`buterin2019pairwise`); a reader's weight also grows with the depth and distinctness of its own
  grammar. A Bonfire's own receipts never raise its own income (`alon2011sum`).
- Slashing: the three provable faults, slashed automatically; the judged fault, faked independence, slashed by
  challenge, with the decision procedure named as a bonded vote and left open; slashed stake pays the challenger; the
  lock period and why a token bond needs one.

- [ ] **Step 2: Write Security, first half (about 1 page)**

`prop:service`, worded as spec section 6, "The proposition the paper defends", inside a `proposition` environment,
followed by a list headed "Assumptions": the host chain orders registrations honestly; at least one honest checker
examines each receipt and is paid; the text of a cross-group encounter is available on challenge; a ring is
challenged and slashed with probability `p` per epoch. Then the attack table of spec section 6, every row, each with
a reference to the rule that answers it.

- [ ] **Step 3: Write the worked bound**

In words first, then as `eq:ring`. The argument:

1. A ring is `k` Bonfires under one owner with no checked encounters with honest Bonfires. It has no trust from
   outside, so the weight of its uses comes only from its own bonds.
2. By `eq:ceiling` the ring earns at most `k c b` per epoch, whatever it reports. By the pair cap it also earns at
   most `k (k-1) M`. So its gain is at most the smaller of the two.
3. Holding the bonds costs `k b r` per epoch, and the expected slash is `k b p`.
4. So the ring loses money whenever `c <= r + p`, and an honest Bonfire that reaches its ceiling profits whenever
   `c > r`. The protocol is set so that `r < c <= r + p`: the ceiling rate sits above the cost of capital and below
   that cost plus the chance of being caught.
5. Say what this replaces: SybilRank bounds fake identities per real link from a trusted seed (`cao2012sybilrank`).
   With trust seeded by the bond, a ring with no real links holds trust only in proportion to capital it has put at
   risk, so the bound is on capital, not on identities. Real links into the honest region are where a ring gains
   more, and each is limited by `M`.

State directly beside `eq:ring` every assumption it uses, including that `p` is not known and must be measured
(Review Focus 5).

- [ ] **Step 4: Write "What is conceded"**

The three concessions of spec section 6, as a short list. The sentence "the protocol is not sybil-proof" appears here
with `% lint: allow`.

- [ ] **Step 5: Plain-words pass, build and lint**

Run: `make -C paper-value`
Expected: builds; `check` passes; lint reports at most the page count.

- [ ] **Step 6: Commit, then stop for review**

Message: `paper-value: the bond and the security argument, with the worked bound on a ring`.
Stop and show Carlos sections 7 and 8 before Task 6. The bound in step 3 is new and is his to accept or change.

---

### Task 6: Sections 9 to 11, the abstract and Appendix B

**Files:**
- Modify: `paper-value/sections/prior.tex`, `open.tex`, `conclusion.tex`, `appendix.tex`, `paper-value/main.tex`

**Interfaces:**
- Consumes: everything above.

- [ ] **Step 1: Write Relation to prior systems and to the scientific process (1.5 to 2 pages)**

Each item is tied to a rule by a `\ref`. Systems, a paragraph each, with only the findings in spec 7.1 to 7.3 and
the limits on what may be claimed that the spec states: Bittensor (`lui2025bittensor`, `bittensor2026weightcopy`);
systems that paid on speech or attention (`li2019steem`, `yang2025farcaster`), claiming only that a re-executable
reuse event is a different kind of evidence; volume-proportional rewards (the LooksRare study). Then two sentences
on naming games on community-structured networks (`dallasta2006nonequilibrium`, `lu2009naming`, `xie2011social`):
the network agrees on the ledger, not on one language. Then the table of spec 7.7, keeping only rows whose citation
survived Task 2. Proof of useful work in one sentence (`ball2018useful`): use of a construction is a paid verifiable
service, not the defence against fake identities.

- [ ] **Step 2: Write Open problems (about half a page)**

A list: the measure of new evidence; the vesting share and horizon; several constructions in one encounter; how a
judged challenge is decided; measuring `p`; that no system has paid on observed reuse, so the comparison with earlier
systems is a hypothesis. One closing paragraph naming the tests of spec section 10 as later work, with the companion
paper cited as the place for the first.

- [ ] **Step 3: Write the Conclusion and the abstract**

Conclusion: three short paragraphs restating the thesis, the three agreements and the condition `r < c <= r + p` in
words. Abstract: 120 to 160 words, no symbols, no citation, stating the question, the unit, the paid event, the role
of the bond and the main concession.

- [ ] **Step 4: Write Appendix B, What is built today**

The "Built" list of spec section 10, each item marked built and attributed to `memorykernel2026`; one sentence that
everything between Bonfires is proposed by this paper. Before writing, confirm each built item against the companion
paper's text in `paper/sections/kernel.tex` and `construction.tex`; drop any item not stated there.

- [ ] **Step 5: Status pass (Review Focus 4)**

Search all sections for "is", "records", "stores", "signs" used of the protocol between Bonfires and confirm each
such passage is introduced as proposed. Fix any that reads as built.

- [ ] **Step 6: Build and lint**

Run: `make -C paper-value`
Expected: builds; `check` passes; lint passes or reports only a page count above 12.

- [ ] **Step 7: Commit**

Message: `paper-value: prior systems and the scientific process, open problems, conclusion, abstract, what is built`.

---

### Task 7: Whole-paper pass to a clean build

**Files:**
- Modify: any file under `paper-value/`

- [ ] **Step 1: Bring the length into range**

If over 12 pages, cut from section 9 first, then from thought experiments. If under 9, do not pad: report the count
and stop for Carlos.

- [ ] **Step 2: Vocabulary check (Review Focus 2)**

Run: `grep -rnwiE "stake|staked|staking|node|validator|miner|user|member" paper-value/sections`
Expected: each hit is either the fixed word's plain-language introduction ("backers lock tokens, their stake"),
a description of another system in section 9, or is replaced by the fixed word.

- [ ] **Step 3: Read the PDF start to finish against the spec**

Check: every section of spec section 9's outline is present and in order; every row of the attack table is present;
the three concessions are present; no rule appears first as a formula; every thought experiment is labelled; no
uncited factual claim about another system.

- [ ] **Step 4: Final build**

Run: `make -C paper-value`
Expected: builds; `main.log: no undefined references or citations`; lint passes with a page count from 9 to 12.

- [ ] **Step 5: Commit**

Message: `paper-value: whole-paper pass; builds clean at N pages` with the real N. `paper-value/main.pdf` is tracked,
as `paper/main.pdf` is.
