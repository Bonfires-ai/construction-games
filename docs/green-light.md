# Green light: the runs waiting, what each needs, and the open decisions

Internal decision note, 2026-11-10. It holds what the paper no longer carries: the runs waiting for the green light, what
each needs before it starts, what its cost is known from, what could cap it, and the decisions still open. Sources:
`docs/findings/02-locomo-run-record.md`, `docs/findings/06-control-cost.md`, `docs/findings/01-third-party-terms.md`
and the owner's decisions at the end of the design spec.

## Decided by the owner

- The paper leads with run B: 86.9% (1338/1540, categories 1-4, gpt-4o-mini answering and judging, Zep's prompts).
  Run A (84.0%, gpt-4.1-mini, the team's own prompt) is reported beside it.
- The chat calls in the measured builds were not on the query path (team check). Its record is still to be located so
  it can be cited.
- The grammar maturation A/B runs variant B1: a learned grammar on its own, against the shipped PropBank grammar.
- The kernel change for the broad reading of constructions is approved (compiler, catalogue gate, runtime validator).
- The experiment must be repeatable by outsiders: its repository carries its own public office and teaching layer.
- The paper does not name the decision model or its provider.

## Runs waiting

No run has started. Every cap below is enforced in software by the code that spends, so none is a hard limit. The only
hard spend limit is a credit limit set on each provider's key. Caps are still to be agreed; none is proposed here.

| Run | Needs before it can start | Cost known from | Cap available |
|---|---|---|---|
| 1. LoCoMo on 2.0.1 (confirms the lead figure) | A decision-model version assertion (a run stops if a response names another model) and a driver that builds under the no-chat guard in one process; both are to be built. Run B's configuration (and A's, if both are re-measured). A decision on the embedding provider's training opt-out. A check that the pinned decision-model version is still callable: it is absent from the router's live model list, though its endpoint record still resolves. | Not estimated. For reference: the changelog gives USD 2.36 for building the ten conversations on 1.8, and answering and judging run B cost USD 2.2266. | `mk build --cap-usd` (default 20.0) refuses a paid decision-model request past the cap. The embedding check follows the request, so one request can pass it. Run 1 spends through two providers, and a credit limit on one key does not bind the other. |
| 2. Reviewer additions (second judge, three runs, option shuffle, open stand-in, baselines, cost per message) | Run 1's needs, and the list agreed. | Not estimated. | To be agreed, per addition. |
| 3. Control cost, 30 actions per path | The knowledge-graph backend the old pipeline reads must be up and seeded; location and player ids chosen from it; provider and graph credentials; an interpreter with the game engine's dependencies. The note's reading is that, without the backend, the likeliest outcome is "old pipeline not runnable", and the comparison then moves to the office's verbs. | 260-420 chat calls on the old path before tool rounds, plus 6-10 for the smoke action. Tokens and dollars are unknown. | 60 chat calls per action window, best-effort: 1,860 over 31 windows if it holds. |
| 4. Naming game in the office | Adoption between agents, competition between phrases, phrases that act, a harness that logs and replays, and a plan. | Not costable until the plan exists. | To be agreed. |
| 5. World built by speech | Entity standing (research), the approved kernel changes, and a plan. | As run 4. | To be agreed. |
| 6. Grammar maturation (B1) | A learning/test split of conversations, a rule for what counts as "usable" fixed before the run, and a plan. | As run 4. | To be agreed. |

## Terms (awaiting the team's review; requests drafted, not sent)

- Six components are "ask permission": the FCG Go binary, its grammar image, the parser model (`benepar_en3`), the
  NLTK stopword list, LoCoMo and the decision model. The tiktoken vocabulary file is also "ask permission".
- On the decision model, the note says not to publish its performance measurements until the provider answers. It also
  says that reporting what was paid to the provider touches a category the provider's agreement names as confidential.
  The option shuffle and the open stand-in are measurements of the decision model.
- LoCoMo's licence (CC BY-NC 4.0) does not settle whether a company's paper reporting a score is non-commercial use.
  Runs 1 and 2 report LoCoMo scores.

## Decisions still open

- The working definition of "non-generative" (no model in the write path asked to produce free text), and whether the
  title keeps "without generative extraction".
- Whether the game engine is a second system in the paper or only the source of the form-meaning-effect wording.
- Whether to report the post-hoc nine-conversation subsets (the run record marks run B's "do not cite").
- The caps for each run, and when to send the permission requests.
- Authors and affiliation, and whether any author has submitted to arXiv before.
