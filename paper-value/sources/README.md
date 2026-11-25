# Sources

The literature behind the paper, gathered in a pass on 2026-11-21 and 2026-11-22. It is here so that anyone working
on the paper, person or agent, can open the same texts.

## How to get the files

The PDFs are not stored in this repository. Most are under their publishers' or authors' copyright, and a public
repository is not the place to redistribute them. `sources.tsv` records, for each file, the open copy it was
downloaded from, and `fetch.sh` downloads them into `sources/pdf/`, which git ignores.

```bash
sh sources/fetch.sh        # downloads what is missing, skips what is present
```

Most copies are the free working-paper or preprint version, which can differ from the published text. Check the
published version before quoting a page number.

## The rule for citing

A source is cited in the paper only after its primary text has been opened, and only for the sentence that text
supports. `claims.csv` records, for every claim that cites a source, what was opened and whether it supports the
sentence. A file listed here that the paper does not cite is background reading.

## By the claim each bears on

Numbers are file prefixes in `sources/pdf/`.

### Knowledge resists sale

- `01` Arrow (1962), Economic Welfare and the Allocation of Resources for Invention (cited). Information, once produced,
  can be reproduced at little cost, so its producer cannot easily sell it.
- `02` Romer (1990), Endogenous Technological Change (cited). Technology, as an input to production, is non-rival and
  only partly excludable.
- `30` Jones and Tonetti (2020), Nonrivalry and the Economics of Data. The same argument for data.
- `32` Bergemann and Bonatti (2019), Markets for Information: An Introduction. How information is sold when it
  is sold at all.

### Paying a discoverer without restricting access

- `35` Hirshleifer (1971), The Private and Social Value of Information and the Reward to Inventive Activity (cited). A
  discoverer can gain by taking a position and then publishing.
- `05` Kremer (1998), Patent Buyouts (cited). Buy patents out at a price set from an auction and place most in the
  public domain. Scanned; no text layer.
- `06` Boldrin and Levine (2008), Perfectly Competitive Innovation (cited), and `07` their book Against Intellectual
  Monopoly. Innovation can pay without a monopoly.
- `08` Buterin, Hitzig and Weyl (2019), A Flexible Design for Funding Public Goods (cited). A funding rule that favours
  many contributors over a few large ones.

### Credit as the reward

- `10` Strevens (2003), The Role of the Priority Rule in Science (cited). Science gives the credit to whoever is first.
- `12` Kleinberg and Oren (2011), Mechanisms for (Mis)allocating Scientific Credit (cited). Credit given out of
  proportion to a project's importance can lead a community to a better division of its effort.

### The unit of knowledge

- `57` Clark, Ciccarese and Goble (2014), Micropublications (cited). The minimal form is a statement with its
  attribution; larger forms add evidence, method and challenge.
- `58` Kuhn, Chichester, Krauthammer and Dumontier (2015), Publishing without Publishers (cited). A network of servers
  that publishes small attributed units of data with no central publisher.
- `59` Kuhn and Dumontier (2014), Trusty URIs (cited). Identifiers derived from a hash, so a published unit is
  verifiable and cannot be changed.

### How a convention spreads

- `46` Baronchelli et al. (2006), Sharp Transition towards Shared Vocabularies in Multi-Agent Systems (cited). The naming
  game and its rules.
- `47` Dall'Asta et al. (2006), Non-equilibrium Dynamics of Language Games on Complex Networks (cited). Consensus on most
  networks; long-lived splits where there are communities.
- `48` Lu, Korniss and Szymanski (2009), The Naming Game in Social Networks (cited). Strong community structure keeps
  clusters of different conventions indefinitely.
- `49` Xie et al. (2011), Social Consensus through the Influence of Committed Minorities (cited). A committed minority of
  about a tenth can tip a convention.
- `50` Ashery, Aiello and Baronchelli (2025), Emergent Social Conventions and Collective Bias in LLM Populations (cited).
  Populations of language-model agents form conventions the same way.
- `51` Bettencourt et al. (2006), The Power of a Good Idea (cited). Epidemic models fitted to the spread of Feynman
  diagrams among physicists.
- `53` Pastor-Satorras and Vespignani (2001), Epidemic Spreading in Scale-Free Networks.
- `17` Galeotti and Goyal (2010), The Law of the Few, and `19` Bala and Goyal (1998), Learning from Neighbours.
  Who produces information in a network and who only links to it.

### Why use by an agent can be seen

- `54` Lewis et al. (2020), Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks (cited). Knowledge kept
  outside a model's parameters and fetched at the moment of use.
- `14` von Hippel (1994), Sticky Information and the Locus of Problem Solving. Knowledge is costly to move from
  where it was made to where it is used.

### Attention

- `20` Simon (1971), Designing Organizations for an Information-Rich World (cited). A wealth of information makes
  attention the scarce thing.
- `22` Wu and Huberman (2007), Novelty and Collective Attention (cited). Attention to a new item decays quickly.

### Stake, rewards and what a token is worth

- `23` Cong, Li and Wang (2021), Tokenomics: Dynamic Adoption and Valuation. Token value follows from the demand
  of those who need the token to take part.
- `25` Catalini and Gans (2020), Some Simple Economics of the Blockchain.
- `26` Budish (2018), The Economic Limits of Bitcoin and the Blockchain (cited). What a network must pay those who secure
  it, compared with what an attack would gain.
- `28` Filecoin (2017), A Decentralized Storage Network. A network that pays for a verifiable service.
- `34` Li and Palanisamy (2019), Incentivized Blockchain-based Social Media Platforms: A Case Study of Steemit (cited).
  Rewards for attention captured by automated accounts.
- `31` Ghorbani and Zou (2019), Data Shapley. Dividing the value of a joint result among its contributors.

### Markets on scientific claims

- `33` Hanson (1995), Could Gambling Save Science? (cited). Funders pay for answers to questions they choose without
  choosing who does the work. Saved as HTML.
- `36` Hanson (2003), Combinatorial Information Market Design, and `37` Hanson (2007), Logarithmic Market Scoring
  Rules. What a funder pays for the information a market reveals.
- `38` Wolfers and Zitzewitz (2004), Prediction Markets. The survey.
- `41` Dreber et al. (2015), Using Prediction Markets to Estimate the Reproducibility of Scientific Research (cited).
  Markets called 29 of 41 outcomes correctly (71%); a survey of the same participants before trading called 23 of
  40 (58%).
- `39` Pennock (2004), A Dynamic Pari-Mutuel Market, and `40` Ottaviani and Sørensen (2004), The Timing of Bets
  and the Favorite-Longshot Bias. How pooled wagers form prices, and when informed money arrives.
- `42` Chen and Kash (2011), Information Elicitation for Decision Making, and `43` Othman and Sandholm (2010),
  Decision Rules and Decision Markets. What goes wrong when a forecast drives the decision it is paid on.
- `44` Srinivasan, Karger and Chen (2023), Self-Resolving Prediction Markets for Unverifiable Outcomes.
- `45` Hanson (2013), Shall We Vote on Values, But Bet on Beliefs? Governance by markets.

## Wanted but not obtained

Open copies exist, but the host refused an automated download:

- Bramoullé and Kranton (2007), Public Goods in Networks: https://dukespace.lib.duke.edu/items/f2f00ea1-a325-4188-a790-a67103fb9a3f
- Falkinger (2007), Attention Economies: https://www.cesifo.org/en/publications/2003/working-paper/attention-economies
- Prat and Walter (2021), An Equilibrium Model of the Market for Bitcoin Mining: https://www.cesifo.org/en/publications/2018/working-paper/equilibrium-model-market-bitcoin-mining
- Ball, Rosen, Sabin and Vasudevan (2017), Proofs of Useful Work: https://eprint.iacr.org/2017/203

Behind a paywall, or a book:

- Dasgupta and David (1994), Toward a New Economics of Science. Research Policy 23(5), doi:10.1016/0048-7333(94)01002-1
- Stiglitz (1999), Knowledge as a Global Public Good. In Kaul, Grunberg and Stern (eds.), Global Public Goods, Oxford University Press
- Wright (1983), The Economics of Invention Incentives: Patents, Prizes, and Research Contracts. American Economic Review 73(4)
- Kitcher (1990), The Division of Cognitive Labor. Journal of Philosophy 87(1)
- Mansfield, Schwartz and Wagner (1981), Imitation Costs and Patents. Economic Journal 91(364), doi:10.2307/2232499
- Cohen and Levinthal (1990), Absorptive Capacity. Administrative Science Quarterly 35(1), doi:10.2307/2393553
- Centola and Baronchelli (2015), The Spontaneous Emergence of Conventions. PNAS 112(7)
- Centola and Macy (2007), Complex Contagions and the Weakness of Long Ties. American Journal of Sociology 113(3)
- Goffman and Newill (1964), Generalization of Epidemic Theory: An Application to the Transmission of Ideas. Nature 204
- Weng et al. (2012), Competition among Memes in a World with Limited Attention. Scientific Reports 2:335
- Groth, Gibson and Velterop (2010), The Anatomy of a Nanopublication. Information Services and Use 30(1-2)
- Arrow et al. (2008), The Promise of Prediction Markets. Science 320(5878)
- Plott, Wit and Yang (2003), Parimutuel Betting Markets as Information Aggregation Devices. Economic Theory 22(2), doi:10.1007/s00199-002-0306-7
