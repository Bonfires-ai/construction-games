# 02 - Record of the "86% on LoCoMo" run

Status: NOT FOUND. No single run, and no all-10-conversation aggregate, recomputes to 86% (accepted band 85.5-86.5%).
`results/locomo/headline.json` is deliberately not created. This note lists the candidates and what separates them.

No benchmark text is quoted here (LoCoMo is CC BY-NC 4.0): numbers, run ids, model names and paths only.
Category names below are memorybench's type names (multi-hop 321 q, temporal 96 q, single-hop 282 q, world-knowledge 841 q;
category 5 = adversarial, 446 q). They do not line up one-to-one with the published category names; NOTES.md (lines 83-91)
gives a mapping that I did not re-derive, so no published category numbers are asserted here.

## How the search went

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
| B' | same | same | 9 convs without conv-26, cats 1-4 | same | Zep's | 1200 / 1388 (by score: 1202 = 86.60%) | 86.46% |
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
- Jev: the build ledgers in `/home/at0x/Vaults/Bonfires/mk-locomo/data/proofs/locomo-c2/conv-41/` carry response `model` values
  `typesafe/jev-1.13` (19188 occurrences) and `typesafe/jev-1.13-20260917` (6394), found by grepping the 07-jev1 and 09-jev2 stage dirs. Checked for
  conv-41 only, not for every conversation.
- Kernel version: NOT 1.8. The LoCoMo builds ran 2026-10-09/10 from the `mk-locomo` worktree (branch `locomo-cov`, HEAD at the time of
  summary `7174b9c590b1816c0e54f371b0b42402ef5cc874`, package version 1.0.0 in `mk-locomo/pyproject.toml`). Kernel 1.8.0rc1
  (`mk-oss-1-8-ref/pyproject.toml`, commits dated 2026-10-30) post-dates every build, and mk-bench's own README (and its commit of 2026-10-30)
  states that 1.8 removes modules the LoCoMo path imports, so the harness is pinned to `archive/1.7-taxonomy-layer` (`d0f2c5b7`). The "measured on
  1.8" belief has no support in these files. The exact kernel commit of each build was not pinned beyond the freeze manifest
  (`mk-locomo/data/proofs/locomo-c2/00-freeze-004/manifest.json`); not resolved here.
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

## Recommendation

Do not write "86% on LoCoMo, kernel 1.8" in the paper. Supportable statements: 84.0% non-adversarial over all 10 conversations (1294/1540) with
gpt-4.1-mini answering and judging on the team's own prompt, kernel line 1.7 taxonomy layer; and, separately, 86.9% (1338/1540) on gpt-4o-mini with Zep's
prompts, which also answers about 35% of adversarial questions with the false premise (NOTES.md line 183). Ask the owner which run the 86% refers to.
