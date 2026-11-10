# 02 - Record of the "86% on LoCoMo" run

Status: NOT FOUND. No single run, and no all-10-conversation aggregate, recomputes to 86% (accepted band 85.5-86.5%).
`results/locomo/headline.json` is deliberately not created. This note lists the candidates and what separates them.

No benchmark text is quoted here (LoCoMo is CC BY-NC 4.0): numbers, run ids, model names and paths only.
Category names below are memorybench's type names (multi-hop 321 q, temporal 96 q, single-hop 282 q, world-knowledge 841 q;
category 5 = adversarial, 446 q). They do not line up one-to-one with the published category names; NOTES.md (lines 83-91)
gives a mapping that I did not re-derive, so no published category numbers are asserted here.

## How the search went

Only the Recomputation section below is evidence (recomputed from per-question rows). Everything in this section and in "What is established" is
narrative or read from run files and docs, with the path given.

1. Scanned all 831 `report.json` files under `/home/at0x/Vaults/Bonfires/memorybench/data/runs/` (recomputing nothing yet, reading the
   `summary` and `slices.exAdversarial` fields) for any overall or non-adversarial accuracy in 85-87%. Every hit was either a tiny smoke
   run (7-20 questions), a single-conversation run, or a gpt-4o-mini replay. No report spans more than one conversation.
2. Grouped single-conversation reports by run-name family and pooled families that cover 8-10 conversations. Only one family covers
   all ten conversations on gpt-4.1-mini: `locomo-c2-conv-<id>-graphctx-001` (conv-30's score of record is `conv-30-b`).
3. Found the programme summary `/home/at0x/Vaults/Bonfires/mk-locomo/data/proofs/locomo-c2/summary.json` (schema `locomo-c2-summary/v1`).
   Its totals agree with the pooled rows: non-adversarial 1294/1540, all 1637/1986.
4. Found the later replays documented in
   `/home/at0x/Vaults/Bonfires/.superpowers/sdd/2026-11-06-locomo-4omini-trial/NOTES.md`. They reuse the same saved retrieval and change only
   answer and judge model, and (for the last one) the answer prompt. That file itself calls 84.0% (1294/1540) "the headline".
5. Searched docs/changelogs in `mk-oss-1-8`, `mk-oss-1-8-ref`, `mk-oss-2-0-receipts`, `mk-bench`, `mk-locomo`, `mk-locomo-par` for 85-87% figures:
   nothing is a LoCoMo accuracy claim (only a conv-30 single-conversation 70/81 = 86.4% and unrelated coverage tables).

## Recomputation (from per-question rows, not summary fields)

Counted from `evaluations[].label == "correct"` (the harness convention, as `locomo_eval.score`), cross-checked against `evaluations[].score`.
Script: inline Python (`python3 -I`) reading `memorybench/data/runs/<run>/report.json`; no network, no API.
Pooled over the ten per-conversation reports: conv-26, 30-b, 41, 42, 43, 44, 47, 48, 49, 50 (category 5 excluded unless stated).

| Candidate | Run family (path under `memorybench/data/runs/`) | Date | Subset | Answer / judge | Prompt | Correct / n | Accuracy |
|---|---|---|---|---|---|---|---|
| A | `locomo-c2-conv-<id>-graphctx-001` | 2026-10-09..10 | all 10 convs, cats 1-4 | gpt-4.1-mini / gpt-4.1-mini | ours | 1294 / 1540 | 84.03% |
| A' | same | same | all 10 convs, cats 1-5 | same | ours | 1637 / 1986 | 82.43% |
| A'' | same | same | 9 convs without conv-26, cats 1-4 | same | ours | 1152 / 1388 | 83.00% |
| B | `locomo-c2-conv-<id>-graphctx-4omini-zepprompt-001` | 2026-11-06..07 | all 10 convs, cats 1-4 | gpt-4o-mini / gpt-4o-mini | Zep's | 1338 / 1540 (by score: 1341 = 87.08%) | 86.88% |
| B' (DO NOT CITE: post-hoc subset) | same | same | 9 convs without conv-26, cats 1-4 | same | Zep's | 1200 / 1388 (by score: 1202 = 86.60%) | 86.46% |
| B'' | same | same | all 10 convs, cats 1-5 | same | Zep's | 1445 / 1986 | 72.76% |
| C | `locomo-c2-conv-<id>-graphctx-4omini-zepretry-001` | 2026-11-06 | all 10 convs, cats 1-4 | gpt-4o-mini / gpt-4o-mini | ours, 176 refusals re-asked on Zep's | 1300 / 1540 | 84.42% |
| D | `locomo-c2-conv-<id>-graphctx-4omini-001` | 2026-11-06 | all 10 convs, cats 1-4 | gpt-4o-mini / gpt-4o-mini | ours | 1219 / 1540 | 79.16% |

Per category (cats 1-4, all 10 convs; names are memorybench's):

| Category | n | A (4.1-mini, ours) | B (4o-mini, Zep's) |
|---|---|---|---|
| multi-hop | 321 | 263 (81.9%) | 261 (81.3%) |
| temporal | 96 | 52 (54.2%) | 64 (66.7%) |
| single-hop | 282 | 210 (74.5%) | 226 (80.1%) |
| world-knowledge | 841 | 769 (91.4%) | 787 (93.6%) |

Reading of the candidates:

- Nothing recomputes into the band over all 10 conversations. A is 84.03% (below it), B is 86.88% (above it).
- B' (86.46%, 1200/1388) numerically falls inside the band. It is not a run: it is a post-hoc 9-conversation subset (conv-26, the
  conversation the freeze was tuned on, dropped) of a replay that used gpt-4o-mini and Zep's prompts. It does not match the owner's
  description (gpt-4.1-mini, kernel 1.8, all 10 conversations). By the decision rule it is not recorded as the headline. Whether
  to adopt it is for the project owner to decide, stated honestly as "blind 9-conversation subset, gpt-4o-mini answer and judge, Zep's prompts".
- A is the only candidate on the harness's named models (gpt-4.1-mini answer and judge) and is the figure the trial notes call the headline.

## What is established about the candidates

- Answer and judge model: `scripts/proofs/locomo_eval.py` in mk-bench names gpt-4.1-mini; run reports for A record `answeringModel` and `judge`
  as gpt-4.1-mini. Runs B, C, D record gpt-4o-mini for both (via OpenRouter, `requestModels` `openai/gpt-4o-mini`, from
  `mk-locomo/data/proofs/locomo-c2/conv-41/13-membench-4omini-zepprompt-001/tally.json`).
- Jev model id, all ten conversations (response `model` field in `raw.json` under `<conv>/03-boundary-001-ledger/budget/<request dir>/`, request model
  in `completed.json`): every Jev request in every conversation's build was requested as `typesafe/jev-1.13` and answered as
  `typesafe/jev-1.13-20260917`; no other Jev id appears. Requests per conversation (conv-26 5170, conv-30 6113, conv-41 6394, conv-42 6055, conv-43 6512,
  conv-44 5780, conv-47 5953, conv-48 5952, conv-49 4886, conv-50 5883; conv-30-b has no ledger of its own, see the model-calls section). A and B (and C, D)
  were answered from the SAME builds: each report's `dataSourceRunId` is `locomo-c2-conv-<id>-graphctx-001` for all ten conversations. The paper can state
  "Jev 1.13 (dated build 20260917)" for the headline builds, but see the next section: Jev is not the only model that was called.
- Kernel version and source tree: NOT 1.8. The builds ran on 2026-10-09 (the 10-events summaries; the memorybench answer reports are stamped 2026-10-09 to 10-13)
  from the `mk-locomo` checkout (a worktree of the canon `memory_kernel` repo, branch `locomo-cov`, package `memory_kernel 1.0.0`,
  `mk-locomo/pyproject.toml`), whose parent canon commit is `8ec95e49` (2026-10-08, `snapshot-pins.json` basis: "canon 8ec95e4 + other-lane working-tree
  snapshot copied 2026-10-09"). The build driver recorded a `kernel_git_head` in each conversation's `10-events-001/summary.json`, and it is NOT one commit:
  conv-30 `673b2967`; conv-30-b `273cf8df`; conv-41 `76258692`; conv-47 `c8c15da2`; conv-42, 43, 48, 49 `8ff46292`; conv-26, 44, 50 `e8dc588f`
  (all in the `mk-locomo` repo, commit dates 2026-10-09 11:14 to 23:02). The frozen recipe and code hashes are in
  `mk-locomo/data/proofs/locomo-c2/00-freeze-004/manifest.json`. The 138 file hashes in `snapshot-pins.json` include a working-tree snapshot, so even those
  commits do not fully describe the code that ran. Narrowest honest bound: the 1.0.0 `memory_kernel` source of `mk-locomo`, branch `locomo-cov`, commits `673b2967`
  to `e8dc588f`, built 2026-10-09. Kernel 1.8.0rc1 (`mk-oss-1-8-ref/pyproject.toml`, commits dated 2026-10-30) post-dates every build. The mk-bench pin to
  `archive/1.7-taxonomy-layer` (its commit of 2026-10-30) concerns that later harness copy, not these builds. The "measured on 1.8" belief has no support in these files.
- Prompts: the team note about Zep's prompts is TRUE only for candidates B and C. B/C used `buildZepAnswerPrompt` and Zep's judge prompt
  (`run_zep_full.ts` in each `13-membench-4omini-zepprompt-001` dir; header comment says only the answer prompt and the models differ from the
  10-10 run). Candidate A used the team's own prompt (`buildKernelAnswerPrompt` plus a refusal directive), not Zep's.
- Runs of the same configuration: one per conversation for each of A, B, C, D, except conv-30 (builds `conv-30-b-graphctx-001`, `conv-30-graphctx-001`,
  `-002`, `-003`; score of record is `conv-30-b`) and conv-49 (`-001`, `-002`, `-003`). Repeat spread, all-question accuracy: conv-30
  84.8%-87.6% over the four builds (non-adversarial 85.2%-87.7%); conv-49 81.1%-83.7% (non-adversarial 82.1%-85.9%). No repeated full
  10-conversation sweep exists, so there is no run-to-run spread for the aggregate; single-conversation repeats moved by up to about 3-4 points.
- Caveats recorded in NOTES.md: temperature 0 was not actually sent on either 4.1-mini or 4o-mini runs, so each is a single sample at provider default;
  category 5 scores are not meaningful (the gold answer passed to the judge is the literal word `undefined` for 444 of 446 questions), so A' and B''
  must not be quoted.
- Cost: programme ledger paid USD 15.9068 for the C2 programme (`summary.json` `programme_ledger_paid_usd`); per-conversation build USD in the 0.88-1.77 range
  (`usd_rows` total 14.9167); replays cost about USD 1.71 (D, estimated), 0.2006 (C) and 2.2266 (B, provider-reported).

## Model calls in the build (write path)

Facts only. Source: the shared per-shard ledger `<conv>/03-boundary-001-ledger/budget/` (one directory per request, with `wire.json`, `raw.json`,
`completed.json`), the programme ledger `mk-locomo/data/proofs/locomo-c2/cost-ledger.jsonl`, and the stage code in `mk-locomo/scripts/proofs/` and
`/home/at0x/Vaults/Bonfires/scripts/jev_probe/provider.py`. Token counts below are from `completed.json` receipts.

Two different kinds of request were sent.

1. Jev, on a decisions route: `provider.py` maps `openrouter` to `https://openrouter.ai/api/alpha/decisions`. The request body has keys `model`, `state`,
   `questions`; every question in the conv-41 ledger (6394 requests, 58,891 questions) is of type `choice` with a `criteria` map of given options (mostly
   `no`/`yes`). The response carries, per question, a `choice`, option `probabilities` and a `confidence`. Output size is nonetheless metered and capped: output
   cap 4096 tokens per request; in conv-41 the median request used 2302 input and 132 output tokens (max 9218 / 1347). Jev is paid per token (conv-41 total
   19,217,554 input and 1,852,516 output tokens). Model id: `typesafe/jev-1.13`, answered by `typesafe/jev-1.13-20260917` in all ten conversations.
2. A general chat model on `https://openrouter.ai/api/v1/chat/completions`, two models:
   - `openai/gpt-4.1-mini`, temperature 0, `response_format` `json_object`, one user message, used by the taxonomy stage (below).
   - `openai/gpt-6-luna`, `reasoning` effort low or medium, strict `json_schema` response, provider pinned to `openai`, used for ledger stage `grammar_gap`
     (below). Response model recorded as `openai/gpt-6-luna` (an `-20260922` dated alias is also allowed by the code).

Stages that call a model (ledger stage name, stage dir, code, model, route):

| Stage (ledger name) | Dir | Code | Model | Route and request shape |
|---|---|---|---|---|
| taxonomy | `<conv>/taxonomy/calls/` | `scripts/proofs/u4_taxonomy.py`, kernel iterative builder `NlpTaxonomyMemoryKernelIngestRunner._build_taxonomy_iterative` | `openai/gpt-4.1-mini` | chat/completions; asks the model to produce taxonomy labels from the conversation's message statements (JSON object), then an evidence pass writing a definition and evidence requirement per label |
| boundaries | `03-boundary-001` | `u4_boundary.py` | `typesafe/jev-1.13` | decisions, choice questions |
| picks | `06-graph-001` | `conv26_round_antecedent_pick.py` | `typesafe/jev-1.13` | decisions, choice questions |
| jev1 (and pilot) | `07-jev1-001`, `07-jev1-pilot-001` | `conv26_round_jev1.py` | `typesafe/jev-1.13` | decisions, choice questions |
| taxonomy_events | `08-taxonomy-001` | `conv26_round_taxonomy.py` | `typesafe/jev-1.13` | decisions, choice questions |
| taxonomy_questions | `08-taxq-001` | `conv26_round_taxonomy_questions.py` | `openai/gpt-6-luna` | chat/completions, strict JSON schema; the model WRITES natural-language questions for each member event |
| label_questions | `08-labelq-001` | `conv26_round_label_questions.py` | `openai/gpt-6-luna` | chat/completions, strict JSON schema; the model writes up to 30 distinct questions per label |
| jev2 | `09-jev2-001` | `conv26_round_jev2.py` | `typesafe/jev-1.13` | decisions, choice questions |
| remine | `10-remine-001` | `conv26_round2_remine.py` using `conv26_round_g1_gap.send` | `openai/gpt-6-luna` | chat/completions, strict JSON schema; the model attests an existing construction card or proposes a new one for a gap (ledger stage `grammar_gap`) |
| eventuality | `10-events-001`, `10-eventuality-ctx-001` | `conv26_round2_events.py`, `conv26_round2_eventuality_ctx.py` | `typesafe/jev-1.13` (plus a Voyage embedding model for embeddings) | decisions, choice questions |
| build, index | `11-*` | kernel writer | Voyage embeddings only (no text generation) | embeddings |

Read path, not write path, for completeness: `12-frames-001` (query frames) calls Jev; `12-answer-001` and the memorybench runs call `openai/gpt-4.1-mini`
(A) or `openai/gpt-4o-mini` (B, C, D) for answers and judging.

Per conversation, the `grammar_gap` requests to `openai/gpt-6-luna` (count, input tokens, output tokens): conv-26 154, 690,172, 119,037; conv-30 266, 987,652, 191,557
(conv-30's shard ledger also carries conv-30-b's later stages, since conv-30-b has no ledger of its own); conv-41 112, 506,845, 85,148; conv-42 159, 696,530, 120,204;
conv-43 155, 708,033, 124,115; conv-44 137, 569,964, 106,832; conv-47 120, 566,664, 95,817; conv-48 135, 655,624, 116,172; conv-49 119, 486,853, 92,089;
conv-50 136, 634,457, 107,386. The `taxonomy` stage's `openai/gpt-4.1-mini` calls per conversation (calls, input, output tokens): conv-26 4, 18,351, 5,668; conv-30 6, 27,295, 11,317;
conv-41 4, 18,567, 7,235; conv-42 5, 28,088, 13,450; conv-43 3, 12,198, 4,697; conv-44 6, 28,882, 9,217; conv-47 5, 25,069, 10,421; conv-48 6, 29,665, 11,181;
conv-49 4, 18,340, 6,650; conv-50 5, 29,365, 12,610 (conv-30-b has no taxonomy directory and was built on conv-30's).

Answers to the questions the paper will ask:

- The prior read of the public kernel is CONFIRMED for these builds: the taxonomy stage used a chat-completion model (`openai/gpt-4.1-mini`), and a stage named
  `grammar_gap` existed in the ledgers (model `openai/gpt-6-luna`), both before 1.8.
- Yes: stages of these builds sent free-text-generating chat-completion requests to general LLMs: `taxonomy` (`openai/gpt-4.1-mini`, JSON object output),
  `taxonomy_questions`, `label_questions` and `remine` (`openai/gpt-6-luna`, strict-schema JSON that contains model-written natural-language text). Their outputs are inputs to later build
  stages (remine consumes the taxq and labelq outputs; see `mk-locomo/scripts/proofs/locomo_stages.py` lines 538-546). A claim of "no generative model in the write path" is therefore contradicted by these builds as run.
- Open question for the paper's authors: Jev returns only a choice among given options plus probabilities, but it is metered per output token (about 1.85 million output tokens for conv-41); whether that makes it a "generative" model is theirs to decide.

## Recommendation

Do not write "86% on LoCoMo, kernel 1.8" in the paper. Supportable statements: 84.0% non-adversarial over all 10 conversations (1294/1540) with
gpt-4.1-mini answering and judging on the team's own prompt, on builds from a pre-1.8 development tree (the 1.0.0 `memory_kernel` source of `mk-locomo`,
branch `locomo-cov`, commits `673b2967` to `e8dc588f`, built 2026-10-09, with a working-tree snapshot; see "Kernel version and source tree" above, which
also says the `archive/1.7-taxonomy-layer` pin concerns a later harness copy, not these builds); and, separately, 86.9% (1338/1540) on gpt-4o-mini with Zep's
prompts, on the same builds, which also answers about 35% of adversarial questions with the false premise (NOTES.md line 183). Ask the owner which run the 86% refers to.
