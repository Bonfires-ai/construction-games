# Kernel ledger

The interview runs on the memory-kernel runtime pinned at 2.0.1. This note records the kernel behaviour that blocked
the interview, how each case was reproduced, and what the demo does about it. Demo-side workarounds live in
`src/construction_games/interview/kernel_shims.py`, except K3 and K4, which live in `reader.py`, the one module that
needs them. `kernel_shims.SHIMS` maps each shim to its row here. K1 and K9 have no shim: the demo builds no term
fillers and cites terms by lookup (`seed.build.terms_in`).

| id | symptom | repro (test name) | verdict | shim | kernel commit | status |
|----|---------|-------------------|---------|------|---------------|--------|
| K1 | A one-word filler never applies when the word alone is tagged a verb: the kernel compiles it as the verb-marked form, which never matches the word in a sentence. | `tests/interview/test_kernel_repros.py::test_a_filler_whose_word_alone_is_a_verb_never_applies` | Fixed inside `src/memory_kernel/runtime/constructions.py` alone, no public signature change: a filler of one word whose bare reading is a marked verb also compiles the plain word, lowercased, as an alternate (`<id>#v0` marked, `<id>#v1` plain; `spec_id` maps both back), as one-word parts already had. It does not remove K9. | none: the demo cites terms by lookup (`seed.build.terms_in`) and no longer builds term fillers | `99a01271`, `92b2ba3e` (`fix/2.0.2-interview-runtime`) | fixed, unreleased |
| K2 | A clause slot never completes. `Reading.slots` lists both slots, which the spike took for "both roles bound", but it reports every slot unit the root contributes, filled or not (`engine.py:182-190`). Only the np slot is filled. Nothing fills the clause slot, so its text stays in the root, the reading is incomplete and the turn is a repair. It happens with every clause tried, one the base grammar reads on its own included. | `tests/interview/test_kernel_repros.py::test_a_clause_slot_without_a_clause_filler_never_completes`, `::test_no_filler_of_the_clause_kind_ships` | By design, not a defect: no clause filler ships. `constructions.py:97` declares five slot kinds. The base data (`memory_kernel/data/runtime-grammar/en/base.json:32-50`) ships fillers of three: np, time and verb, with no clause and no name filler. A filler matches only a slot of its own kind, because its lock is `slot <fills>` (`constructions.py:743`). So the clause text stays in the root, the goal test fails (`engine.py:31-33`) and the plan is a repair (`api.py:1057-1058`). Of the brief's hypotheses, "no clause filler reads that text" holds, in the stronger form that none exists. "A filler leaves text in the root" does not: nothing applied to the clause slot. "'it' has no window" does not: turns without "it" fail the same way, np-it fills np slots only, and "nobody owns it" reads once a clause filler exists. The kernel is unchanged: the fix is larger than the rule allows (K8). | none: the seed follows "Reasons that are sentences" below | none | closed, by design |
| K8 | Follow-up for Carlos, from K2: the kernel declares a clause slot kind that nothing it ships can fill, and every slot's text is cut as a noun phrase (a leading determiner dropped, a quantifier refused), a clause included. | `tests/interview/test_kernel_repros.py::test_no_filler_of_the_clause_kind_ships`, `::test_a_quantified_reason_is_a_repair_whatever_fills_it` | Not done: larger than one runtime file. It would take two things. First, a clause filler in the base data (outside `runtime/`), which changes every bonfire's grammar; teach still writes np slots only (`teach.py:175`), so a taught form could not use it without a teach change. The alternative is for the loader to refuse a clause slot that no loaded filler fills. Second, keeping a clause as written needs a span operation without the noun-phrase rules. That is new code in `executor.py` (a value op beside `name-span`, which cuts through `spans.cut`, `executor.py:595`), in `normalise.py` (a cut without the determiner drop at `normalise.py:100-105`) and in `api.py` (whose quantifier refusal, `api.py:1081-1083`, reads every `name-span`). | none (the seed rule) | none | open, needs a decision |
| K3 | A taught root does not read a sentence that ends in `.` or `!`: a root spans sentinel to sentinel, and the mark sits between the last word and the right sentinel ("onboarding is too slow." is unread). A final mark after a trailing slot is swallowed into the slot's text ("because of the docs." binds `docs.`). | `tests/interview/test_kernel_shims.py::test_final_mark_strip_still_needed` | not yet judged | `strip_final_mark`: `reader._strip_final_mark` (the reader plans a sentence without its trailing run of `.`, `!` and whitespace; a `?` stays) | none yet | shimmed |
| K3b | A turn that draws no root and has no final mark is read again with " ?" appended (`api.py`), and a trailing slot can take that "?" as its whole text: "onboarding is too slow because" reads through `{X} is too slow because {Y}` with the reason `?`. "onboarding is too slow because." gives the same: the reader strips the mark (K3) and plans the same text. Live hazard before this row: the interview recorded the reason `?`. | `tests/interview/test_kernel_shims.py::test_mark_only_effect_still_needed`, `tests/interview/test_kernel_repros.py::test_a_reason_of_marks_alone_is_unread` | Defect, found by the diagnosis (`09-kernel-diagnosis.md`, section 1): the retry's "?" belongs to a root's literal (a question), never to a slot. The kernel fix is designed with K3's, in `runtime/api.py` `Runtime._read` (a retry whose "?" only feeds a slot is dropped), not yet made. | `mark_only_effect`: `reader._marks_only` (the reader refuses an effect whose `about`, `text` or `to` is punctuation and whitespace alone, so the sentence is unread) | none yet | shimmed |
| K4 | No public function gives the arguments of a plan's later tool steps: `TurnPlan.tool_steps` lists only the pending step, though `program` holds every tool op. | `tests/interview/test_kernel_shims.py::test_later_step_arguments_still_needed` | not yet judged | `later_step_arguments`: `reader.Reader._calls` and `Reader._tool_order` (the executor's argument resolution and step order outside `distribute`, rebuilt from `program` and `memory_results`) | none yet | shimmed |
| K5 | One engine holds one grammar, and a started runtime does not load its grammar again: a runtime whose engine another runtime loaded since reads with that other grammar. | `tests/interview/test_kernel_shims.py::test_reading_with_still_needed` | not yet judged | `reading_with`: `kernel_shims.reading_with` (a process-wide lock per engine and a `load_store` on every turn the reader plans) | none yet | shimmed |
| K6 | Two tests in the kernel's `tests/unit/runtime/test_frames.py` fail under the small spaCy model (`MK_TURN_SPACY_MODEL=en_core_web_sm`): their `needs_trf` guard reads `MK_EXTRACTION_SPACY_MODEL` instead of the turn model's variable, so they run on a parser they do not pin. Unchanged code (`release/2.0.1`) fails the same way. | in the kernel worktree: `tests/unit/runtime/test_frames.py::test_frame_parts_one_per_leading_verb` and `::test_a_frame_part_compiles_to_whole_tokens`, run with `MK_TURN_SPACY_MODEL=en_core_web_sm` | kernel test defect, not yet fixed | none (the demo does not run those tests) | none yet | open |
| K7 | Follow-up for Carlos, not a defect: for a one-word filler that fills a verb slot whose word is not its own lemma ("gave", "means": alone they are `⟪give⟫`, `⟪mean⟫`), K1's as-written alternate cannot match, because a verb slot holds the lemma. The precise alternate there would be the bare reading with its marks stripped. | none (a design question; K1's verb-slot test pins only a word that is its own lemma, "give") | not done: it departs from "the word as written" | none | none | open, needs a decision |
| K9 | Whether a one-word or hyphenated filler applies depends on how the tagger reads the term in context. A filler's compiled pattern comes from normalising its literal in isolation, while the text it must match is normalised in context, so the outcome depends on the term's capitalisation, its position and the spaCy model. On `en_core_web_sm`: `co-create` compiles to `⟪co⟫ ⟪-⟫ ⟪create⟫`, but "Co-create is too slow" normalises it to `co - create`. `re-use` compiles to `⟪re⟫ ⟪-⟫ use`, which "I think re-use is too slow" matches, but "re-use is too slow" normalises it to `⟪re⟫ - use`, so no single pattern serves both positions. | `tests/interview/test_kernel_repros.py::test_a_filler_whose_word_alone_is_a_verb_never_applies` (the one-word case); the hyphenated cases are the examples in this row | Kernel design limit for lexical fillers; needs a decision. The K1 kernel fix (an as-written alternate) does not remove it: the as-written word is one more context-free reading. | none: the demo cites terms by lookup (`seed.build.terms_in`) and builds no term fillers | none | open, needs a decision |

## The kernel worktree

The kernel fixes go in a local worktree of the kernel repository: `/home/at0x/Vaults/Bonfires/mk-oss-2-0-2`, branch
`fix/2.0.2-interview-runtime`, created from `release/2.0.1`. Nothing is pushed. Its runtime tests run with

    cd /home/at0x/Vaults/Bonfires/mk-oss-2-0-2 && PYTHONPATH=src /home/at0x/Vaults/Bonfires/mk-oss/.venv/bin/python -m pytest tests/unit/runtime -q

which, unchanged on `release/2.0.1`, gives 181 passed and 126 skipped (the skipped tests need a running engine).

## Reasons that are sentences

The rule (K2): capture a reason that is a sentence with a taught form that ends in its reason slot, such as
`{X} is too slow because {Y}` with the body `ground(about={X}, text={Y})`, so that a noun-phrase filler takes the rest
of the sentence, verbs included. A short reason that names no topic is read by the answer form `because {Y}` when
`reason` was asked.

What the kernel does to the text: it keeps the reason as written ("Ana left", "it's broken", commas inside kept),
except that the noun-phrase cut drops a leading determiner ("the team is small" gives "team is small"). The reader
strips a final `.` or `!` before planning (K3), so neither reaches the text. Pinned in
`test_a_taught_form_ending_in_the_reason_reads_a_sentence` and `test_a_short_reason_reads_through_the_answer_form`.

Known limits (pinned in `test_the_rules_limits`):

- **Repairs.** These turns are left to the agent. A more specific noun-phrase filler loads after `np-bare` and wins
  the reason slot when it matches the whole reason:
  - a reason that starts with "my" (`np-my`: its owner op is never applied);
  - one that holds a possessive, "Ana's team left" (`np-possessive`: the same);
  - a bare "it" (`np-it`: the reader plans on an empty turn window).
  - By the same fillers, "your …", "them" and "that one" should behave alike; these are not pinned.
  - A reason that starts with a quantifier ("no one owns it", "every team is busy") is refused by the noun-phrase cut,
    whatever fills the slot.
- **Greedy slot.** The trailing slot takes everything after "because": a second clause ("… and the docs are old") or
  an afterthought (", honestly") goes into the reason.
- **Length.** A reason longer than 200 normalised characters (the `CONSUME` cap) is unread.
- **Sentence split.** The reader splits after any `.`, `!` or `?` followed by whitespace. An abbreviation therefore
  misreads: "… because Mr. Smith left" records the reason "Mr", and "Smith left" is unread. A reason that ends in `?`
  is never planned.

Which form wins: suppose `{X} is too slow` is taught alongside the rule's form. A sentence both read ("… because the
handoffs are too slow") goes to the rule's form, and deterministically:

- Constructions load in ascending `constructions.precedence`: kind first, then literal characters, then standing.
- Both forms are taught, so the rule's form, with more literal characters, loads last.
- The engine's recency tie-break then gives it the sentence, whatever the teaching order and whatever the standing.
  The tests store the rule's form first, with 20 failed uses.
- Pinned in `test_precedence_puts_the_longer_taught_form_last_whatever_its_standing` and
  `test_the_longer_taught_form_wins_a_sentence_both_forms_read`.
- The spike's misread came from a mined row. Mined and hand rows load below every taught form, so the taught
  `{X} is too slow` took the sentence and bound "onboarding is too slow because the handoffs" as its topic.

The alternative, not taken: a clause filler of the project's own (`[CONSUME]` with `name-span`, kind `clause`) under a
mined or hand clause-slot root also reads. It reads "my …", possessive and pronoun reasons whole
(`test_a_clause_filler_completes_the_clause_slot`). Against it:

- `teach` cannot write it: taught slots are np.
- It loads below every taught form, so any taught form that also reads the sentence wins, as `{X} is too slow` does
  above.

The seed builds through `teach`, so it follows the rule.

## The rule

When a task meets kernel behaviour that blocks it: add a row; write the smallest failing test in the kernel worktree; if the fix stays inside one file of `src/memory_kernel/runtime/` and changes no public signature, fix it there and add a shim here with a `*_still_needed` test; otherwise stop and bring it to Carlos. A shim is deleted in the commit that moves the pin.
