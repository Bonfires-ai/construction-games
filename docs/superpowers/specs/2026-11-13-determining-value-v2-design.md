# Determining Value in the Space of Ideas, version 2: design

Date: 2026-11-13. Status: draft for approval; all questions answered.

This document describes a paper in enough detail that someone could plan and write it without going back to the
people who conceived it. It is a design, not a schedule: the plan comes after it is approved.

Throughout, **[decided]** marks something Carlos said, **[call]** marks a choice made while writing this that he has
not yet agreed to, and **[found]** marks a fact read from a file or a web source on 2026-11-13. A **[found]** fact
carries its source in section 11; facts that were not checked against a primary text are listed there as unverified.

## 1. What the paper is for

Version 1 (Cortes, Vera and Bate, November 2025, 17 pages) proposed paying for knowledge by treating outputs as points
in an embedding space and rewarding closeness to targets and retrieval counts. It drew criticism, and the project has
since moved to Fluid Construction Grammar (FCG) as the underlying mechanism **[decided]**. Version 2 replaces v1.

A reader should finish it believing one thing **[decided]**: structuring discourse into constructions is a viable way
to accrue value from information, and there is a protocol that pays for it which is harder to game than to serve.

The paper is strictly academic **[decided]**. It argues like a consensus protocol paper: it states what must be agreed,
by whom, under which assumption, and what an adversary can gain. It does not hide the argument behind formulas
**[decided]**.

**Form [decided].** It is a whitepaper in the vein of the Bitcoin whitepaper and the Ethereum yellow paper, not an
arXiv research paper. An arXiv paper would need an experiment; this one specifies a protocol and argues for it. What
follows from that **[call]**:

- It is self-published, with the companion paper carrying the experimental work.
- It is short and linear: problem, objects, rules, incentives, security, conclusion. Each section does one job.
- Prior systems appear only where they motivate a rule, not as a survey. The reference list is short: only works a
  rule or a bound actually rests on.
- Like Bitcoin's section on attacker probability, the security section ends with one worked bound: what a ring of k
  fake Bonfires can extract against what it must bond.
- It may name memory-kernel 2.0.1 (a public repository), cite the companion paper as in preparation, and say in one
  line that issuance is specified in a separate token model document.

## 2. The thesis

A construction pairs a form with a meaning and an effect. Applying one to a text is deterministic. So a use of a
construction is a fact that a stranger can re-execute and check, where a vote, a price or an engagement score is an
opinion. The protocol pays a group when constructions it originated do checkable work for independent groups, in
contexts they were not made from. Doing that is the service itself, so the cheapest way to earn is to do the work.

The purpose **[decided]**: reward the structuring of discourse into constructions in such a way that use also yields
more data for the creation of more constructions.

## 3. Boundary

**In the paper [decided]:** the mechanism, its security argument, its relation to prior systems, and what must be
tested.

**Out of the paper [decided]:** supply figures, the issuance schedule, the token sale, token utility, and v1's
KPI-responsive minting. These belong to the separate token model document. The paper refers to "an epoch budget" and
says it is set elsewhere. Validators appear only as the paid checkers of section 5.3.

**Not claimed:** that the protocol is sybil-proof, or that paying on reuse has been shown to fix what earlier systems
got wrong. Section 6 says what is claimed instead.

## 4. What changes from version 1

The paper has a short section stating these openly. It does not read as a diff; it is a standalone paper **[call]**.

| v1 | Problem | v2 |
|---|---|---|
| A semantic surface holds pure meaning beneath language | Nothing of the kind can be measured; an embedding summarises use | Meaning lives in conventions a community shares |
| The unit is an "output" | It has no boundary, so it cannot be individuated or credited | The unit is the construction |
| Value is closeness to a target, and retrieval count | A retrieval shows fetching, not understanding or use | Value is checkable use by independent groups |
| Distance d = (1-s)/s, called a metric | It does not satisfy the triangle inequality; with f(d) = (1+d)^b the kernel is just s^b | The gravity model is removed (section 5.10) |
| Section 5 uses 1/(d+epsilon) | Contradicts section 3 and pays most for near-copies of a target | Removed |
| Mint rate "decays at least as fast as 1/t" | Necessary, not sufficient: 1/t itself diverges | Out of the boundary |
| Identity multipliers (1.5 for a PhD, 1.2 for an institution) | Credentials set by fiat | Credit attaches to the group; stake is a bond |
| Targets set by the team, then governance | One party's guess at how knowledge divides | Demand is the network's own recorded failures to read (section 5.9) |

v1 also has a typo to avoid repeating: it states s_ii = 0 where it means s_ii = 1 **[found]**.

## 5. The mechanism

### 5.1 Participants

- **Bonfire.** A group, human or agentic or mixed, that holds a conversation log and a grammar. The term is kept from
  v1 **[call]**.
- **Agent.** A speaker or hearer that carries a grammar into encounters with agents holding other grammars.
- **Backer.** Someone who locks tokens on a Bonfire **[decided]**.
- **Checker.** Anyone who re-executes a claimed use. The token model document calls the standing ones validators.
- **Host chain.** An existing ledger that orders registrations and settles disputes. The paper does not design one
  **[call]**; the protocol is a primitive on top of existing infrastructure.

The protocol is indifferent to whether discourse comes from people or from agents **[decided]**. The reason given:
discourse is becoming mostly agentic, so the protocol cannot depend on telling the two apart; it must make honest
participation pay better than gaming **[decided]**.

### 5.2 Objects

- **Construction.** Form, meaning, effect. Hashable. The effect is the companion paper's addition to FCG's
  form-meaning pair.
- **Grammar.** The product of a Bonfire **[decided]**: a versioned, published set of its own constructions. The base
  grammar that every Bonfire shares for reading ordinary language is never published and earns nothing.
- **Unit of account.** Credit is counted per construction, not per grammar **[call]**. Otherwise a publisher pads a
  grammar with idle constructions and is paid for the bundle.
- **Encounter.** One naming-game round between two agents: one produces, the other reads with its own inventory, and
  the round succeeds or fails **[decided]**.
- **Receipt.** A signed record of an encounter: the constructions used, a commitment to the text, the two parties, the
  outcome. Both sides sign **[call]**.
- **Lineage.** The record of descent between constructions. A construction born from a failed encounter has parents on
  both sides **[decided]**.
- **Gap.** A recorded failure to read something.
- **Standing.** A construction's score inside one inventory, updated by the published entrenchment rule (section 5.6).

### 5.3 Three things the network must agree on

This table is the spine of the paper **[call]**.

| What is agreed | How | Assumption |
|---|---|---|
| Which constructions exist and who registered first | Signed, hashed registration, ordered by the host chain | The host chain's. With unforgeable signatures, agreement tolerates any number of traitors (Lamport, Shostak and Pease 1982) |
| Whether a use happened | Re-execution of the construction against the committed text; paid spot checks; a fraud challenge on mismatch | One honest checker suffices (Canetti, Riva and Rothblum). Checkers must be paid or nobody checks (the verifier's dilemma, Luu et al. 2015) |
| Whether the use mattered | Cannot be re-executed. Anchored in cost: a bond that can be lost | Economic: gaming must cost more than it earns |

The paper states plainly that the third row is where the difficulty is, and that the first two are borrowed, not
invented.

**What a checker may see [decided].** Replay needs the text of an encounter and the constructions named in its
receipt. The base grammar is open source and pinned by hash, and paid constructions are published, so the text is the
only private thing. The text of an encounter between two groups is disclosed to a checker on challenge. A Bonfire's
internal log never leaves it. Paid uses are cross-group encounters, so no internal log is ever needed to check one.

### 5.4 The life of a construction

1. **Publish.** A Bonfire registers a grammar version. Each construction's hash, origin and epoch are recorded. The
   earliest registration of a hash fixes its origin.
2. **Adopt.** Agents of other Bonfires load the grammar. Adoption is free and cannot be refused. An adopted
   construction arrives as a draft and competes with what the adopter already holds for the same form.
3. **Encounter.** Agents carrying different grammars interact. Each round produces a receipt.
4. **Check.** Receipts are open to re-execution. A receipt that does not re-execute is a provable fault.
5. **Repair.** A failed round can yield a new construction descended from both sides. It is registered with both
   parents **[decided]**.
6. **Settle.** At the end of an epoch the budget is divided by the reward rule.

The interaction is two-way **[decided]**: when a descendant flows back to the Bonfire that published the ancestor,
that Bonfire is simply an adopter and the deriver an originator. No special rule is needed **[call]**.

### 5.5 What counts as a paid use

All of these **[call]**:

- The receipt re-executes.
- The reader belongs to a different Bonfire from every originator of the construction.
- The round succeeded, in a sense a checker can replay **[call]**: the speaker's grammar produces the form from a
  meaning, the reader's grammar reads the form back to a meaning, and the two meanings are the same. Both steps are
  deterministic, so success is a fact, not something the two signers assert.
- For a construction with an effect, "the world accepted the step" is a claim by the reader about a system outside the
  protocol. It cannot be replayed. It is covered by the bond, not by re-execution, and the paper says so **[call]**.
- The use adds evidence (section 5.6).

Two signers can still stage an encounter by choosing its text. That is not a false receipt; it is faked independence,
and it is bounded by section 5.7 and 5.8, not by checking.

Adoption alone is not paid. The research found adoption can be fashion, identity or loss of content as easily as
knowledge (section 7.4).

### 5.6 The reward rule

Carlos asked that repetition for profit penalise itself, and that the network reinforce the penalty without a
detector **[decided]**. Three rules do this **[call]**:

1. **Pay for evidence, not events.** A use is worth what it adds to what was already known about the construction: a
   new speaker, a new surrounding context, a new counterparty. A repeat of an earlier use adds nothing and earns
   nothing. Low-information use is unpaid, not punished, so a real group with a repetitive ritual loses nothing.
2. **Failure removes a construction from where it does not fit.** Standing is local to one inventory and follows the
   published rule of Nevens et al. 2022: a new construction starts at 0.5; a success adds 0.1 and takes 0.1 from
   competitors; a failure takes 0.4; at 0 the construction is deleted. The authors state the exact values do not
   change the dynamics. This replaces the draft's three-parameter formula. The link to payment is indirect and
   deliberate **[call]**: a failed use is unpaid, and a construction that keeps failing leaves the inventory and can
   produce no further paid use there. Failures are not subtracted from an originator's earnings, because a reader
   controls its own side of an encounter and could fail on purpose to harm a rival.
3. **Part of the reward vests through later constructions.** A share is held until the text a use occurred in gives
   rise to constructions that others take up. This is the purpose in section 2 made into a payment rule.

**Credit along a lineage.**

- A construction born from a repair is shared by both sides **[decided]**. The split between the two sides is equal
  **[call]**, so neither can gain by disputing who contributed more.
- Each side's half passes up its own ancestry. An ancestor is credited for what its descendants could not do without
  it. Because reading is deterministic this can be measured by replaying an encounter with and without a construction
  **[call]**.
- A child earns only for what its parents could not do. A near-copy is a child that adds nothing, so copying under a
  new hash earns nothing.
- Use by any originator is own use and earns nothing. Co-originators of a repair therefore cannot pay each other
  through the construction they made.

How "new evidence" is measured, the size of the vesting share and the vesting horizon are left open in the paper as
parameters to calibrate. The paper gives the rule in words first and a formula only where one defines the rule.

### 5.7 How much a reader's use counts

A rule that pays in proportion to reports from readers it treats alike always admits a profitable fake-identity
attack (Stannat et al. 2021, building on Seuken and Parkes). So readers are not treated alike **[call]**:

- **Trust flows from the bond; nobody chooses a seed set [decided].** Trust starts at each Bonfire in proportion to its
  bond and flows along checked encounters. A reader's weight is the trust that reaches it. No team picks who is
  trusted, which is what v1 was criticised for with targets. The bond gives a reader's use its starting weight; it
  does not raise that Bonfire's own earnings. The bound to carry over is SybilRank's (O(log n) fake identities per
  real link into the honest region); the writer states what replaces its trusted-seed assumption when the seed is
  the bond, and treats that as part of the worked bound in section 6.
- **Each pair is capped.** Repeated use between the same two Bonfires counts less and less (Buterin's pairwise bound:
  a ring of k extracts at most k(k-1)M).
- **Depth and distinctness of the reader's own grammar.** An organic group has a developed inventory unlike the
  originator's. A ring of fakes has shallow or near-identical ones. Co-occurrence statistics are used here, between
  groups, where a faker does not control both sides **[decided in principle; placement is a call]**.

A Bonfire's own reports never raise its own income. The draft's adopter share and its recursive adopter weight are
dropped for this reason; peer-selection results name it as the property to protect.

### 5.8 Stake

Backers lock tokens on a Bonfire, it gains weight, and they are liable for its honesty **[decided]**.

- **Weight means a ceiling, not a score [decided].** Stake bounds how much a Bonfire can earn in an epoch and how much
  its receipts count. Earnings under the ceiling come only from paid use. If stake raised the score directly, rewards
  would follow stake, which is what was measured on Bittensor (section 7.1). The stake is the accountability engine.
- **Backers share the Bonfire's rewards.** They are underwriting it.
- **Two kinds of slashing [decided]:**
  - Provable faults, slashed automatically: a receipt that does not re-execute; a log altered after commitment; a copy
    registered as original.
  - Judged faults, slashed by challenge: common ownership or coordination between Bonfires that presented as
    independent. Since origin does not matter, "fabricated conversation" is not a fault; faked independence is
    **[call]**.
- **Slashed stake pays the challenger [call].** This is what funds checking.
- **Lock period [call].** A scientist's stake is reputation, which cannot be borrowed for a day. Tokens can. Slashing
  must reach backers who have asked to withdraw.

How a judged challenge is decided (a bonded vote, as in UMA) is named and left open.

### 5.9 Demand

A gap is a recorded failure to read. Gaps are the network's demand: a construction that closes gaps recorded by other
groups is the one that earns under section 5.6. This replaces v1's targets **[call]**.

### 5.10 Removed from the earlier draft

- The gravity model, target masses and the embedding space as a value signal **[call]**. An embedding may still be used
  as a tool to find competing constructions; the paper mentions this in one sentence.
- The adopter's share and the recursive adopter weight.
- The entrenchment formula.
- The exponential issuance schedule (out of the boundary).
- The separate distinctiveness factor. Excluding the base grammar and paying only for new evidence cover it **[call]**.

## 6. The security argument

**The proposition the paper defends.** To earn, a participant must produce constructions that independent groups use
successfully in contexts they were not made from. That is the service. The one remaining attack is faked
independence, and its gain per fake identity is bounded by the bond, the trust flow and the pair cap.

The paper presents this as a proposition with its assumptions listed, and an argument for each attack. It is not
presented as a proven theorem **[call]**.

| Attack | Why it fails or what bounds it |
|---|---|
| Repeating the same use | Adds no evidence; earns nothing |
| Own use | Excluded, including for co-originators |
| Copying under a new hash | A child earns only what its parent could not do |
| Padding a grammar | Credit is per construction; an unused construction earns nothing |
| Forcing a construction where it does not fit | The use fails and is unpaid; its local standing falls until it leaves that inventory |
| Failing on purpose to harm a rival's construction | Failures are never subtracted from earnings; the rival loses only that reader |
| Staging repairs to mint constructions | Minting earns nothing; only later use by others does |
| False receipts | Re-execution; automatic slash; challenger paid |
| A ring of fake Bonfires | Bounded, not prevented: bond per Bonfire, trust flow, pair cap, grammar depth, judged challenge |
| Borrowed stake | Lock period |
| A committed minority capturing a convention | Accepted. The network agrees on the ledger, not on one language (section 7.5) |

**What the paper concedes.**

- Faked independence is bounded, never eliminated.
- No system has paid on observed reuse, so the comparison with earlier systems is a hypothesis.
- Deciding a judged challenge reintroduces opinion in one place.

## 7. Prior work and how the paper may use it

### 7.1 Bittensor

Its chain measures only stake-weighted agreement among validators' scores; how work is judged is left to each subnet
**[found]**. One study of 64 subnets found validators' rewards track stake at 0.80 to 0.95 correlation and miners'
rewards track performance at 0.10 to 0.30 **[found]**. The project's documentation concedes that a validator who
submits the predicted consensus earns more per stake than an honest one **[found]**. As of April 2026, 67 of 128
subnets burned 99% or more of miner incentives **[found]**.

Use: consensus over opinions invites copying and lets stake dominate. Where the work is deterministic, checkers agree
on a fact.

### 7.2 Systems that paid on speech or attention

friend.tech, Steem, BitClout and the 2024 to 2026 pay-per-post schemes each paid on a proxy at the level of the person
or the post and were gamed at that proxy **[found]**. But friend.tech and BitClout also failed as speculative
structures, and tipping on Farcaster was bot-dominated **[found]**.

Use: the paper claims only that a re-executable reuse event is a different kind of evidence. It does not claim these
systems failed solely because of what they measured.

### 7.3 Volume-proportional rewards

Reward-driven wash trading on LooksRare succeeded in over 80% of operations **[found]**. Use: the reason for sections
5.6 to 5.8.

### 7.4 Diffusion of conventions

Spread across users and threads predicts a word's fate beyond its frequency (Altmann et al. 2011); spread across
linguistic contexts matters more than spread across people (Stewart and Eisenstein 2018). Against a naive reading:
adoption tracks identity (Eisenstein et al. 2014); fads and lasting changes look alike among early adopters (Tarrade
et al. 2024); widening use can mean loss of content (Luo et al. 2019). Bentley 2008 gives a random-copying null model.

Use: the reason adoption alone is unpaid and success in new contexts is required.

### 7.5 Naming games

Shared vocabularies emerge from pairwise games without central control (Baronchelli et al. 2006). On
community-structured networks distinct conventions persist (Dall'Asta et al. 2006; Lu et al. 2009). A committed
minority of about 10% can capture a convention on a complete graph (Xie et al. 2011), well below the one third a
Byzantine protocol tolerates. Populations of language-model agents also form conventions (Ashery et al. 2025). No
naming-game paper with arbitrary Byzantine agents was found.

Use: consensus belongs on the ledger and plurality on meaning. Bridge constructions let groups communicate without
merging.

### 7.6 Consensus and verification

Lamport, Shostak and Pease 1982; Fischer, Lynch and Paterson 1985; Castro and Liskov 1999; Nakamoto 2008; refereed
delegation; Truebit; the verifier's dilemma. Proofs of useful work require work that is hard and not chosen by the
prover (Ball et al. 2018); use of a construction is cheap and chosen by the prover, so it is a paid verifiable
service, as storage is in Filecoin, and not the defence against fake identities.

Snowball-style gossip consensus is linked in print to majority dynamics (Amores-Sesar et al. 2024), not to the naming
game. The paper may note the resemblance but must not claim a published link.

### 7.7 What the scientific process teaches

Carlos asked for this lens **[decided]**. Each row is a lesson the mechanism already uses.

| Practice | Lesson |
|---|---|
| Priority rule: credit for first disclosure, free use | Publishing beats hoarding when credit is the reward |
| Standing comes from others building on one's work | Own use earns nothing |
| Falsifiability | A stake must be on a statement that can be shown false |
| Corroboration by novel prediction | A construction earns by reading text it was not made from |
| Anomalies drive new theory | Gaps are demand |
| Replication goes undone unless rewarded | Pay the challenger |
| Preregistration | Commit the log before scoring |
| Citation cartels, salami slicing, the Matthew effect | Pair caps, children earn only the margin, stake as a ceiling |
| Trading zones between disciplines | Bridge constructions between grammars |

All of the citations for this table are from memory and unverified (section 11).

### 7.8 Peer selection and credit

No Bonfire's report may raise its own score (Alon et al.; Aziz et al.). Shapley-style credit breaks under false names
(Ohta et al. 2008); the lineage rule avoids it by paying only measured margins.

## 8. How the paper is written

- Each rule is stated in plain words before any formula. A formula appears only where it defines a rule **[decided]**.
- Examples are thought experiments and are labelled as such **[decided]**. No real community or customer is named.
- No marketing language, no product claims, no token sale **[decided]**.
- Every status is explicit: built, proposed, or untested.
- A glossary defines construction, grammar, encounter, receipt, lineage, gap, standing, bond.
- At least two figures **[call]**: the life of a construction (section 5.4) and a lineage with a shared repair.

## 9. Outline

Whitepaper order **[call]**:

1. Introduction: the problem (paying for knowledge without paying for opinion), the answer in one paragraph, and what
   changed from v1.
2. Constructions: the unit, the grammar as a product, standing.
3. Encounters and receipts: the naming game as the protocol's elementary act.
4. Three agreements: registry, use, value (the table of section 5.3).
5. Lineage: repair, shared origin, credit by replay.
6. Reward: paid use, evidence, vesting.
7. The bond: stake as accountability, reader weighting, slashing.
8. Security: the proposition, the attacks, the worked bound, what is conceded.
9. Relation to prior systems and to the scientific process: one or two pages, each item tied to a rule.
10. Open problems.
11. Conclusion.

Appendix: glossary; what is built today in memory-kernel 2.0.1.

Target length: 9 to 12 pages **[call]**.

## 10. What exists and what must be tested

**Built, in memory-kernel 2.0.1, as stated in the earlier draft [found in the draft, not re-checked in code]:** reading
conversation into constructions with a PropBank grammar of about 39,000 constructions; constructions taught in
conversation; a standing tally per construction; competition between constructions of the same form; a record of who
taught each construction, where, who confirmed it and what it replaced. The companion paper is *Constructions as
Functional Units of Knowledge* (Vera, draft, 2026-11-10), in `paper/` of this repo.

**Proposed by this paper:** everything between Bonfires. Receipts signed by two parties, lineage with two parents,
replay for marginal credit, the reward rule, reader weighting, the bond.

**The paper is a specification, not a report of results [decided].** It runs no experiment. Its "Open problems" section
names, in a paragraph, the tests that would settle its parameters; they are work for the companion paper or later:

1. A naming game between agents holding different grammars, extending the companion paper's office naming game, with
   lineage recorded.
2. The same game with adversaries: repeaters, copiers, rings, borrowed stake. Measure reward captured under each rule.
3. Reject the random-copying null on real logs: do constructions that earn under the rule differ from drift.
4. Compare ranking by raw frequency with ranking by the evidence rule.

## 11. Sources

**Opened on 2026-11-13 (by research agents; URLs as they reported them).**

- Bittensor consensus and emissions: bittensor.com/llms.mdx/docs/internals/consensus/content.md;
  learnbittensor.org/concepts/scoring-rewards/yuma-consensus; guides.learnbittensor.org/learn/weight-copying-in-bittensor
- Lui and Sun, arXiv 2507.02951
- FalconX, State of Bittensor (April 2026 burn figure); the author owns a subnet statistics site
- friend.tech: dlnews.com/articles/defi/friend-tech-shuts-down-after-revenue-and-users-plummet
- Li and Palanisamy, arXiv 1904.07310; Kiayias et al., arXiv 1810.01719
- Yang et al. on Farcaster, arXiv 2511.00827
- X's January 2026 ban on pay-per-post apps: decrypt.co/354736
- Stannat et al., AAMAS 2021, p1263
- SybilRank: css.csail.mit.edu/6.566/2018/readings/sybilrank.pdf
- Buterin, pairwise coordination subsidies, ethresear.ch/t/5553
- Truebit, arXiv 1908.04756; UMA documentation; Gao, Wright and Leyton-Brown, arXiv 1606.07042
- "A Game of NFTs" (LooksRare), arXiv 2212.01225
- Baronchelli et al. 2006, arXiv physics/0509075; Xie et al. 2011, arXiv 1102.3931; Dall'Asta et al. 2006, arXiv
  physics/0607054; Lu et al. 2009, arXiv 1008.1096; Ashery et al. 2025, arXiv 2410.08948; Centola and Baronchelli
  2015, arXiv 1502.06910
- Altmann et al. 2011, PLOS ONE e19009; Stewart and Eisenstein 2018, aclanthology D18-1467; Eisenstein et al. 2014,
  PLOS ONE e113114; Tarrade et al. 2024, PLOS Complex Systems e0000005; Luo et al. 2019, aclanthology W19-4701;
  Bentley 2008, arXiv 0807.1182
- Nevens et al. 2022, aclanthology 2022.coling-1.2
- Lamport, Shostak and Pease 1982; Fischer, Lynch and Paterson 1985; Castro and Liskov 1999; Nakamoto 2008
- Canetti, Riva and Rothblum, eprint 2011/518; Luu et al., eprint 2015/702; Ball et al., eprint 2017/203
- Amores-Sesar et al., arXiv 2401.02811; Rocket et al., arXiv 1906.08936
- Alon et al., arXiv 0910.4699; Aziz et al., arXiv 1604.03632; Ohta et al., AAMAS 2008

**Not verified against a primary text. The writer must open each before citing.**

- Cheng and Friedman 2005 (read second-hand through Stannat et al.)
- The 25% tipping figure in Centola et al. 2018 (not in the abstract)
- The definition of collusion resistance in Miller, Weyl and Erichsen (COCM)
- Everything in section 7.7: Merton 1957 and 1968; Dasgupta and David 1994; Hull 1988; Popper; Lakatos; Kuhn; Dreber
  et al. 2015; Galison 1997
- Lewis 1969; Skyrms 2010; Steels 1995
- That fabrication is bounded only when its cost is at least its reward: a design principle, no named result found
- Venues for several papers above

## 12. How it gets made

- LaTeX, in its own folder in this repo **[decided]**. Proposed name: `paper-value/` **[call]**, with its own
  `Makefile`, `main.tex`, `sections/`, `figures/` and `refs.bib`, following the layout of `paper/`.
- Bibliography entries shared with the companion paper are copied, not symlinked **[call]**, so each paper builds
  alone.
- The earlier draft (the Claude doc "Determining Value in the Space of Ideas, v2 core argument",
  https://claude.ai/artifact/RuVnXhYyrTE3zPP5gJ65Sh) is left as it is, as the record of the earlier argument
  **[decided]**. It is not in this repo; "the draft" in this document means that doc.
- Version 1 is at `/mnt/ssd/at0x_relocated/Downloads/Determining_Value_In_The_Space_Of_Ideas(1).pdf`. The writer checks
  every claim in section 4 against it. Section 4's claims were read from that PDF on 2026-11-13 **[found]**.
- The paper states v1's problems itself and names no critics **[call]**. The criticisms reached this design only
  through the earlier draft.

## 13. Left to the writer

- Exact wording of definitions, and the glossary.
- The formal statement of the evidence rule and of replay-based marginal credit, including how to handle several
  constructions used in one encounter.
- The form of the trust flow and of the pair cap.
- The figures.
- Verifying every source in the unverified list.

## 14. Open questions for Carlos

Answered on 2026-11-13 **[decided]**:

- **Title.** Kept: "Determining Value in the Space of Ideas". The paper marks itself as version 2.
- **Author.** Vera alone, written as in the companion paper (Carlos A. Vera, M.D.). v1's other authors are credited
  by citing v1.
- **Stake.** Confirmed as section 5.8 has it. In Carlos's words, the stake is the accountability engine: it makes a
  Bonfire answerable, it does not score it.

- **What a checker may see.** As proposed; now in section 5.3.
- **Trust seed.** As proposed: the bond, no chosen set; now in section 5.7.
- **Venue.** A self-published whitepaper; see "Form" in section 1.

Nothing is open.

## 15. Amendments after the referee's review (2026-11-13)

A fresh reviewer read the finished paper against this design and found holes in the mechanism as designed above.
The paper was changed; these are the changes, all **[call]** until Carlos accepts them.

- **Slashed stake no longer goes wholly to the challenger (5.8).** If it did, an owner could challenge its own
  Bonfires through another identity and lose nothing. A fraction goes to the challenger and the rest is destroyed.
  Spot checks are paid from the epoch budget whether or not they find a fault.
- **The ring bound changed (6).** With that fraction written as phi, a ring does not profit when
  c <= r + (1 - phi) p, and the protocol is set with r < c < r + (1 - phi) p, strictly, because a ring that only
  breaks even still takes income from honest Bonfires. The bound's assumptions are listed beside it, including that a
  successful challenge takes every bond in the ring, whole.
- **Minimum bond; lock tied to challenge time (5.8).** A bond too small to be worth challenging would escape
  challenge.
- **Credit by replay is tested on the meaning, not the form (5.6).** Removing a renamed copy made the encounter
  "fail", so a renamed copy earned. The test now asks whether the meaning could have been conveyed without the
  construction, and anyone may show an earlier registration that would have served; credit then moves to it.
- **Purchased receipts (6).** Paying an independent Bonfire to sign receipts is not common ownership. Side payment is
  now a judged fault, the proposition names it, and the paper concedes it is bounded and not excluded.
- **Rule 3 restated (5.6).** "Vests when the exchange gives rise to constructions through repair" contradicted the
  rule that only successful encounters are paid. The deferred share is now released as the construction, or
  constructions descended from it, go on adding evidence in later epochs.
- **Provable faults are two, not three (5.8).** "A copy registered as original" is not a provable fault: an identical
  hash cannot be registered twice, and a near copy earns nothing under the lineage rule. A false claim that an
  outside system accepted an effect is added as a judged fault.
- **Conceded in the paper:** an honest Bonfire earning under its ceiling is tempted to fill the remainder with faked
  use; a break-even ring dilutes honest income.
- **Length.** 15 pages, not 9 to 12: about 12 of text, the rest references and appendix.
- **Science table.** The rows on the priority rule, on standing from others' use, on preregistration and on citation
  cartels were dropped: no opened source confirmed the first two, and the last two had no citation.

## 16. Restructure after further discussion (2026-11-13)

Decided by Carlos in conversation after the first draft; the paper now follows these.

- **Framing.** Structured knowledge is a public good. A company captures the benefit of its own grammar and needs no
  issuance; issuance pays for the part of the benefit that falls on others. The institutional model is the
  renaissance guild: open use, membership governed by the institution.
- **Three roles.** A Bonfire (the institution) whose members join by staking and govern its grammar. A node, which
  subscribes to Bonfires, serves their latest grammars to users, reports construction usage, and verifies other
  nodes. A user, who may be anyone and stakes nothing. Membership and backing are one thing.
- **Encounters.** The ordinary encounter is a person and an agent (and the agent's sub-agents). Agent to agent is the
  special case. A person's acceptance is recorded by the node under its bond.
- **Payment.** Issuance goes to Bonfires, which share it with the nodes that serve them at a rate each Bonfire
  publishes, so the split is set by the participants. Nodes publish chains of attestations and a contract settles
  issuance from them. What is paid is use served by a node independent of the originator.
- **Calls made while restructuring [call].** Nodes are bonded and capped by the same ceiling rate as Bonfires.
  Evidence is counted per node and per combination, so a node gains little by inventing users. Payment between a
  Bonfire and a node beyond the published share is a judged fault. The ring bound is restated over the total bond
  an owner has locked in a Bonfire and its nodes.
- **Writing.** The paper no longer says what it does not do; limits are stated once, under "Limits". The paragraph on
  what changed from version 1 is removed. The effect is defined as an affordance and a grammar as a symbolic harness.
  Receipts are described as off-chain attestations, with the Ethereum Attestation Service named as one realisation.
- **Length.** 16 pages.

## 17. Nodes as a compute market, and the pledge (2026-11-13)

Decided by Carlos after debate; the paper follows these.

- **Nodes are a compute market for serving grammars.** A Bonfire's own members are served by a node it runs or
  rents. That is own use: unpaid by the network, with the Bonfire paying the node for the compute **[call]**.
- **The pledge.** A node pledges part of its stake to each Bonfire it serves. The pledge sets a ceiling on what that
  node's reports can earn the Bonfire; verified use has to fill it; a pledge earns nothing of itself **[decided:
  "sets a ceiling"]**.
- **Evidence is counted per epoch [call].** Within an epoch a node's repeated use counts once; a construction still
  in use at a node in a later epoch counts again, so a grammar that stays in use keeps being funded.
- **Own use through members [call].** Members are known by their stake; a signed-in member's use of the Bonfire's own
  constructions is own use. Members posing as the public is faked independence.
- **Security argument strengthened [call].** A ring's alternative is to pledge the same stake to honest Bonfires for
  the same yield and no slash, so faking is worse than honesty by the expected slash while honest ceilings have
  room.
- **Prior art checked.** The Graph pays indexers by curation signal and allocated stake and not by use, and reports
  that 15.2% of its 2025 indexing rewards went to indexers not delivering value. This is the paper's reason a pledge
  is a ceiling and not a weight.
- **Determinism is now an explicit requirement:** a receipt fixes the engine version, base grammar and search order.
- **Length.** 17 pages.

## 18. Coherence rewrite (2026-11-13)

A fresh reviewer found that the mechanism, after a day of changes, contradicted itself. The mechanism sections were
rewritten as one consistent whole. This section supersedes sections 5, 6, 15, 16 and 17 wherever they differ. All of
it is **[call]** until Carlos accepts it, except where marked.

- **Three roles [decided].** Bonfire (members stake to join and govern the grammar; use is open); node (serves
  grammars, pledges stake to each Bonfire it serves, signs receipts, re-executes others'); user (anyone, no stake).
- **Paid use.** (1) The receipt replays and the construction was necessary to the reading. (2) The node has a pledge
  to the originator and is not the originator's own node. (3) It is the first use of that construction at that node
  in the epoch. Each paid use is one unit of credit. Payment rests only on replayable facts; a user's satisfaction
  and an outside system's acceptance move local standing and are not paid.
- **Removed.** Node weight and trust flow; the fixed pair cap; the deferred share (Rule 3); the member sign-in rule;
  "evidence in new combinations"; the claim that faking is worse than honest pledging.
- **Own node.** A node a Bonfire runs, or pays other than through its published share. Its use earns the Bonfire no
  credit. Renting compute is allowed and declared; undeclared payment is faked independence.
- **Lineage.** A copy earns nothing (tested on the meaning; credit moves to the earliest registration). A
  descendant passes a fixed share lambda of its credit to its declared parents. Two Bonfires may register jointly
  and split equally **[the equal split was decided; joint registration is how it now arises]**.
- **Two ceilings [ceiling decided].** What a node's receipts earn a Bonfire is at most c times the node's pledge;
  what a Bonfire is paid is at most c times its bond. A Bonfire passes a published share s to the node.
- **Security condition.** For each side, r < sigma c < r + (1 - phi) p, with sigma in {s, 1 - s}. It covers a node
  that is its own user, a ring, and an honest party with room under its ceiling. Stricter while stake is locked.
- **Faults.** A table: receipts that fail, are withheld or altered (node's pledge; re-execution, then a stake-weighted
  vote); faked independence (node's pledge and the Bonfire's bond; judged vote).
- **Price.** The stake a grammar can support is its price; stake follows verified use.
- **Citations dropped as no longer supported by the text:** SybilRank, the pairwise funding bound, strategyproof
  selection, Stannat et al., and several others now uncited.
- **Length.** 14 pages.

Added after a second, verifying review of the rewrite (same day):

- **Independence has three parties.** A use is independent when originator, node and user are three parties: none
  controls another and none pays another except through the published share. A Bonfire acting as a user of its own
  grammar at honest nodes is the same fault as a ring, covered by the same condition.
- **Credit is per reading.** A reading is one unit, divided equally among the constructions necessary to it; a
  construction's credit at a node in an epoch is the largest part it obtained there. Splitting one construction into
  several that are used together multiplies nothing.
- **Ceilings apply before lineage transfers.** The serving node's pledge to the child's originator covers the whole
  unit; a parent's Bonfire needs no pledge from that node.
- **Own nodes are declared on the host chain;** a node run by a member is the Bonfire's own.
- **New open problems:** constructions designed to be needed by different texts; a test of derivation that would make
  declaring parents enforceable.
- **Length.** 15 pages.

## 19. First-principles direction: constructions spread between Bonfires (2026-11-14)

Recorded from a discussion with Carlos after a critique of the 15-page draft. The paper text is not yet changed.
Items marked [decided] are Carlos's; the rest are the writer's calls and await acceptance.

**The problem, restated by Carlos.** Discourse does not materialise into something valuable. Bonfires sits at the
start of a knowledge supply chain. Two questions: how can people contribute to an asset they derive value from by
taking part in sensemaking, and how can collaborative work accrue value to the community.

**Holes the critique found in section 18's mechanism.** A Bonfire profits from a node that is its own user without
being a party; a minority member can trigger a slash of the whole bond and collect the challenger's fraction; one
operator splitting into many nodes multiplies credit; members using their own grammar is undefined; the copy rule
is evaded by renaming meaning symbols and priority invites bulk registration; the chance of being caught is treated
as given although nobody is paid to look.

**Direction.**

- **Constructions spread like memes, and the host is the Bonfire [decided].** A construction is taken up when
  another Bonfire adopts it into its own grammar by reference to the originator's registration and its members
  produce it in their own discourse.
- **Nobody is outside a Bonfire [decided].** A newcomer joins an existing Bonfire, for example by talking to its
  agent, or starts one and adopts constructions from the network.
- **Membership is free; stake is separate [decided].** A member is anyone who takes part in a Bonfire's discourse.
  Stake is earned through contribution or locked. Weight in governing the grammar and sharing its earnings follows
  stake. This replaces "membership = stake".
- **Independence has two parties.** Only the originating and the adopting Bonfire must be independent: no party
  controls the governing stake of both. Shared members are the route of spread and are not a fault. Nodes are
  compute and leave the trust model; the adopter's use at its own nodes is the evidence.
- **The pledge moves to the adopter.** An adopting Bonfire pledges part of its bond to what it imports and earns
  the published share. The ceilings and the yield condition carry over with the adopting Bonfire in the node's place.
- **Pay on persistence, not on transmission.** Per adopting Bonfire per epoch, for as long as the construction
  keeps doing necessary work there. No payment for passing a construction on; a variant earns through lineage.
- **The measure is breadth of uptake (Carlos's argument, replacing the writer's "linear in stake").** Two
  cooperating Bonfires should not make a dent; network uptake is what pays. A construction earns according to how
  many independent Bonfires hold it, with little or nothing for the first few, so a small clique sits below the
  cost of capital. Many independent Bonfires colluding is as hard as real uptake. One owner posing as many is common
  control: a judged fault, with a minimum bond per Bonfire. The shape of the function is open.
- **The ceiling comes from the nodes serving a Bonfire (Carlos's proposal; keeps "a pledge sets a ceiling").**
  Uptake by other Bonfires fills; the nodes committed to serving a grammar cap. Writer's conditions: each node
  counts by a fixed pledge, so that the count cannot be inflated by splitting; and the pledge is at risk if the
  Bonfire's uptake is found to be faked, so that the ceiling is backed by capital that can be lost. A node need not
  be independent of the Bonfire it serves, since nodes no longer attest independent use; a Bonfire's own node is
  the Bonfire bonding itself. Whether node pledges are slashed for the Bonfire's fault is open.
- **Adoption is free [decided].** No fee on adoption.
- **Adoption starts from a network query [decided].** Each Bonfire signals its grammar and its use case. A lookup
  is routed by those signals into another Bonfire's grammar, and the local Bonfire can then adopt the constructions
  the lookup triggered. Writer's additions: the lookup starts from a gap; the triggered set is the constructions
  necessary to the reading, taken by reference; they are on trial with the effect off, selected by standing, and
  adopted when the local Bonfire's stakeholders confirm; a changed construction is registered with its parent.
  Since published grammars are open, the lookup can run on the asking Bonfire's own node, so its text is not
  disclosed. Signals are free to make, so each Bonfire ranks them by its own record of which grammars answered it.
- **Contribution vests as stake.** A member whose contributions yield a construction earns part of its credit as
  stake in that Bonfire.

**Open.** Reciprocal adoption between two independent Bonfires; whether any payment from downstream use backs the
subsidy; bulk registration; the meaning-renaming evasion of the copy rule; the incentive to look for common control.

### 19.1 The mechanism in principle (2026-11-14)

Carlos: the mechanism should be principled; not every answer is needed now. The writer's synthesis of the
discussion follows. It supersedes section 18 where they differ, once Carlos accepts it.

**Principles.**

1. Pay only on what can be replayed.
2. A construction is worth what other communities take up and keep. The host is the Bonfire; payment is for
   persistence there, not for passing a construction on.
3. Use and adoption are free. What is exclusive is credit: priority of registration, and lineage.
4. Reward rises with breadth across independent Bonfires, so a small group earns little. Faking then needs either
   collusion on the scale of the network or one party posing as many.
5. What cannot be replayed, whether a set of Bonfires is one party, is answered by capital that can be lost, and
   earnings are capped by the capital committed.
6. Whoever's capital is exposed is who checks.
7. Membership is free and contribution becomes stake.
8. The network agrees on a ledger and not on one language.

**Life of a construction.** Make (members' discourse yields constructions, registered with their contributors and
parents; the Bonfire signals its grammar and use case). Serve (nodes commit a fixed pledge to serve a grammar).
Look up (a gap becomes a network query, routed by the signals into another grammar). Adopt (the triggered
constructions are tried by reference, selected by standing, and confirmed by the local stakeholders). Count (each
epoch, the independent Bonfires in whose discourse a construction did necessary work, from replayable receipts).
Pay (credit rises with breadth; a share passes to parents; the total is capped by the nodes' pledges and divided
between stakeholders and nodes). Answer (a receipt that fails is settled by computation; one party posing as
several Bonfires is judged, and stake is lost).

**Deliberately open.** The shape of the breadth curve; whether node pledges are lost for a Bonfire's fault; the
design of the judged vote; the lineage share and a test of derivation; comparing meanings for the copy rule; bulk
registration; determinism of the engine; whether payment from downstream use backs issuance.

Written into the paper on 2026-11-14, 15 pages, from commit 319ea71 onward (tasks 1 to 7 of the uptake rewrite plan).

## 20. Direction from the debate with Mike Evron and the literature pass (2026-11-22)

Recorded from a session with Carlos. The paper text is not yet changed. Items marked [decided] are Carlos's; the rest
are the writer's calls and await acceptance. Plan: `docs/superpowers/plans/2026-11-22-determining-value-v2-literature-rewrite.md`.

**Standing instruction [decided].** The v2 paper is not final. The debate is a source of better arguments for it. The
literature is the primary source and is to be integrated into the paper. An idea from the debate that differs from
the draft is a candidate change, not an error.

**The objections (Mike Evron, 2026-11-21).** O1: ideas are public goods; the supply is zero before a discovery and
unlimited after it, so no price forms. O2: where does the network get the money, and why would anyone want its
token. O3: once an idea is out nobody needs the original source; it can be copied from a friend. O4: a restaurant
needs to read a recipe once. O5: nobody cares about provenance. O6: a hash on an existing chain establishes
provenance at almost no cost. O7: this is pay per read, which works only with access control.

**Direction.**

- **The argument starts from transmission [decided].** Describe first how constructions pass from one Bonfire to
  another, drawn the way the spread of a virus is drawn, with the naming game as the model. Section 19 already
  holds that constructions spread like memes with the Bonfire as the place they live, that shared members are the
  route, and that payment is for persistence. Writer's additions: the section is moved ahead of the three
  agreements and gains a figure of spread across a population of Bonfires; the paper's word for a member of two
  Bonfires is *carrier*; the word "host" stays reserved for the host chain.
- **People read once; agents signal on every recall [decided].** Most of O3, O4 and O7 assumes a human reader, who
  learns a thing once and then carries it. An agent built on a grammar applies a construction every time it is
  needed, and each application leaves a receipt. Use can therefore be counted without restricting access.
- **A construction is a self-sufficient unit of knowledge, like a micropublication [decided].** It is not just a
  phrase. Writer's reading: the unit is the registration, which carries form, meaning, effect, origin and declared
  parents; the paper leads with the larger forms (a claim stated with its evidence, a named argument) and keeps the
  taught phrase as the example that is built today. Source: Clark, Ciccarese and Goble 2014, whose minimal
  micropublication is a statement with its attribution.
- **Pledges are a network bias mechanism, and stake multiplies credit [decided].** Pledges are how the network
  states its priorities. Carlos's example: a Bonfire for mathematics with a large stake behind it and less breadth
  than a Bonfire for cooking; the pledges even them out, and both still earn. Carlos first accepted this under the
  ceiling of section 19 and then rejected the ceiling the same day: a ceiling only penalises the cooking Bonfire,
  and there is no reason to leave any of the epoch budget unpaid. The rule is now that a Bonfire's credit is
  multiplied by the stake pledged to it, and the whole epoch budget is divided in proportion to the product. This
  replaces the ceiling, the ceiling rate, and "capital follows uptake and does not direct it". With credit shares
  of 700 and 300 and pledges of 4 and 6, the two are paid 609 and 391. A Bonfire with no credit is still paid
  nothing. Writer's notes, none of them yet accepted: (a) the security bound of section 19 was built on the
  ceiling and has to be derived again; the writer's derivation is in the plan's Task 8. (b) A node's income per
  pledge is its share of the Bonfire's payment divided by the pledges, which under a multiplier does not fall as
  more pledge to the same Bonfire, so pledges that seek only the best return gather behind the Bonfires with the
  most credit; the multiplier lifts the mathematics Bonfire only to the extent its backers pledge for a reason
  other than return, or it passes its nodes a larger share. (c) In a network with little pledged stake the return
  per pledge is high, which the ceiling rate had bounded from the first epoch. Source for the claim that credit
  given out of proportion to popularity can improve what a community works on: Kleinberg and Oren 2011.
- **The paper may grow, and the literature is to strengthen it [decided].** Carlos does not mind extending the
  paper. The sources gathered in this pass go into the repository for other agents to read. Writer's call: the
  public repository gets an index, a table of where each file was downloaded from, and a script that fetches
  them (`paper-value/sources/`); the PDFs themselves are not committed, because most are under copyright.
- **Reporting serves the Bonfire that reports [decided].** The signal is useful for the Bonfire's own score.
  Writer's reading: the score is the standing of the constructions in its own inventory, which its agent keeps in
  any case; and use is free, so withholding a receipt saves nothing. The Security limit that says a holder "earns
  nothing by it" is reworded.
- **How value reaches the stake [asked for as a diagram].** Writer's synthesis: a Bonfire locks a bond to count
  toward anyone's breadth; a node locks a pledge to serve a Bonfire, and pledges multiply its share of the epoch
  budget; stake lost for a fault is partly destroyed. Against that, the epoch budget is newly issued and part of what is earned is sold.
  Supply and issuance figures stay in the token model document (section 2 of this design).
- **Not taken up.** The writer's reading of pledges as bets that should track breadth, with the vocabulary of
  odds and races, was rejected by Carlos in favour of priorities. Hanson 1995 remains useful for one point only: a
  funder can pay for answers to questions it chooses without choosing who does the work.

**Sources opened on 2026-11-22.** PDFs are in `~/Documents/knowledge-markets-papers/` with a `README.md` index;
the plan's Task 2 lists which of them the paper cites and for which sentence.

**Open, for Carlos.** (1) The security condition under a multiplier (the plan's Task 8 states the writer's
derivation). (2) Whether a node's income stays a share of the payment of the Bonfire it is pledged to, given note
(b) above. (3) Whether the paper says in one paragraph why stake is held, or leaves all of it to the token model
document. (4) Whether a Bonfire has a score at the level of the network that its receipts feed, beyond standing.
(5) Whether the comparison with MarketDAO belongs in the paper; the plan leaves it out. Settled on 2026-11-22: the
page limit (the plan sets 20), and what becomes of amounts above a ceiling (there is no ceiling).

**Written into the paper on 2026-11-22**, 21 pages, from commit `23f0750` onward on branch `paper/v2-literature`
(tasks 1 to 10 of the literature rewrite plan, and one fix wave after a review of the whole branch). Every task was
reviewed, and the security section was derived a second time by a separate reviewer before it was accepted.

**What the rewrite found (2026-11-22).** Each item is in the paper as a limit or an open problem. None is decided;
all are Carlos's.

1. **The multiplier leaves the credit one set of holders can confer unbounded by stake.** A Bonfire's credit is
   summed over its constructions, and the same holders can hold any number of them. A party with the bonds of
   $n_0$ Bonfires and one pledge can therefore be paid nearly all of an epoch's budget: in the worked epoch, three
   shams that hold a hundred constructions take 784 of the 1,000. The ceiling was the rule that bounded this. The
   same holds with no fault committed where the holders are paid, or are independent Bonfires that agree; the row
   of the table of attacks that accepted agreeing Bonfires now reads "open" (the acceptance was given under the
   ceiling; Carlos to confirm or restore). A Bonfire with real holders has the same reason to register one grammar
   as many constructions. The paper as written keeps the rule and says stake answers posing as many in part. The
   paper names four candidates for closing it, none taken: a limit on the credit one set of holders confers on one
   originator; a cost in stake for each construction registered or held; a limit on the credit that a Bonfire's
   weight counts (the ceiling under another name; where it binds, weight grows with the square of the pledges);
   bonds sized to the epoch budget (beyond about $n_0(1 + (1-\varphi)p/r)$ bonded Bonfires they cost more to hold
   than the budget pays). A fifth, not in the paper: hold each epoch's payment at risk until a challenge could
   arrive. Writer's suggestion, unchecked by any reviewer: a limit on what a Bonfire is paid for each pledge
   behind it, set as a multiple of what the average pledge in the network is paid, with the excess shared out
   again among the other Bonfires by weight. The whole budget is still paid, and what a party takes is bounded by
   its share of the stake pledged. It answers only one of the two objections Carlos made to the ceiling: nothing
   is left unpaid, but a Bonfire with wide uptake and few pledges is still limited.
2. **Pledges that seek only return gather behind the Bonfires with the most credit.** At the same share, a node
   behind one Bonfire receives, of what a node behind another receives, the ratio of their credits, however many
   are pledged to each. The multiplier lifts a Bonfire with less credit only where its backers pledge for another
   reason, or where it passes its nodes a share large enough to make up the difference (0.93 in the worked
   epoch). Whether a node's income should stay a share of its Bonfire's payment is open.
3. **Faked credit draws pledges.** A pledge is paid in proportion to the credit of the Bonfire it is pledged to,
   so a sham with faked credit attracts nodes that seek return; they multiply its payment, and its owner risks
   only the sham bonds. The rule that such nodes lose part of their pledge when the Bonfire is found at fault
   (section 19, proposed and open) is the only one that gives them a reason to look.
4. **Reporting serves the Bonfire that reports only in part.** The budget is shared, so a Bonfire with credit of
   its own gains a little by leaving out receipts that credit others, and nothing detects it. A score at the level
   of the network that receipts feed (open question 4 above) would give a reason to report.
5. **An epoch in which no Bonfire has weight** has nothing to divide its budget by. That is the first epochs of
   any network. What becomes of that budget is open.
6. **The evidence in the prior-work section now cuts both ways.** The systems it cites paid in proportion to stake
   and saw rewards follow stake and not service, and the new rule has the form of one of them (signal multiplied
   by allocated stake). The paper says so, and states the departure: a pledge earns nothing without credit, and
   credit is counted from what independent Bonfires hold.
7. **Sources.** Nineteen were opened and eighteen are cited. Cong, Li and Wang (2021) was dropped: no honest
   sentence links their model to stake here. More than half of the nineteen claims were narrowed to what the
   opened text supports (for example Dreber et al.: 29 of 41 for the markets, 23 of 40 for the survey). Thirteen
   entries cite a published version where a working paper, preprint, conference draft or author's version was
   read; each `verified` field says which. Two web lookups carried a venue name or a publisher's domain besides
   title and authors.

**Decided by the writer in Carlos's absence, each to be confirmed or reversed.** The paragraph "What stake is for"
is in the paper (open question 3 above is thereby answered by default, and stays Carlos's). The page limit was
raised from 20 to 22 when the security section's limits took the paper to 21 pages; the plan said to stop and ask.
The draft date on the title page is 2026-11-22. How far "the argument starts from transmission" goes: the section
on transmission now comes before the three agreements and the abstract, the introduction and the conclusion each
say that constructions pass between communities as an infection does; the sections on the unit and on receipts
still come before it.

**Corrections to what the writer told Carlos on 2026-11-22 before the rewrite.** "A node's income per pledge does
not fall as more pledge to the same Bonfire" is wrong in absolute terms (every pledge lowers what all pledges
earn) and right only as a ratio between Bonfires. "Stake multiplies a quantity stake cannot produce" is wrong:
bonded shams can fake breadth; what is true is that a pledge cannot produce credit. Writer's notes (a) and (c)
above stand, and note (a)'s derivation in the plan's Task 8 was superseded by the one now in the paper.
