# Kernel ledger

The interview runs on the memory-kernel runtime pinned at 2.0.1. This note records the kernel behaviour that blocked
the interview, how each case was reproduced, and what the demo does about it. Demo-side workarounds live in
`src/construction_games/interview/kernel_shims.py`, except K3 and K4, which live in `reader.py`, the one module that
needs them; `kernel_shims.SHIMS` maps each shim to its row here.

| id | symptom | repro (test name) | verdict | shim | kernel commit | status |
|----|---------|-------------------|---------|------|---------------|--------|
| K1 | A one-word filler never applies when the word alone is tagged a verb: the kernel compiles it as the verb-marked form, which never matches the word in a sentence. | `tests/interview/test_kernel_shims.py::test_filler_shim_still_needed` | Fixed inside `src/memory_kernel/runtime/constructions.py` alone, no public signature change: a filler of one word whose bare reading is a marked verb also compiles the plain word, lowercased, as an alternate (`<id>#v0` marked, `<id>#v1` plain; `spec_id` maps both back), as one-word parts already had. The shim stays until the pin moves past 2.0.1. | `unmark_term_filler` | `99a01271`, `92b2ba3e` (`fix/2.0.2-interview-runtime`) | fixed, unreleased |
| K2 | A clause slot binds both roles, so the reading is incomplete. | to be written in the kernel worktree (`mk-oss-2-0-2`) | not yet judged | none yet | none yet | open |
| K3 | A taught root does not read a sentence that ends in `.` or `!`: a root spans sentinel to sentinel, and the mark sits between the last word and the right sentinel ("onboarding is too slow." is unread). A final mark after a trailing slot is swallowed into the slot's text ("because of the docs." binds `docs.`). | `tests/interview/test_kernel_shims.py::test_final_mark_strip_still_needed` | not yet judged | `strip_final_mark`: `reader._strip_final_mark` (the reader plans a sentence without its trailing run of `.`, `!` and whitespace; a `?` stays) | none yet | shimmed |
| K4 | No public function gives the arguments of a plan's later tool steps: `TurnPlan.tool_steps` lists only the pending step, though `program` holds every tool op. | `tests/interview/test_kernel_shims.py::test_later_step_arguments_still_needed` | not yet judged | `later_step_arguments`: `reader.Reader._calls` and `Reader._tool_order` (the executor's argument resolution and step order outside `distribute`, rebuilt from `program` and `memory_results`) | none yet | shimmed |
| K5 | One engine holds one grammar, and a started runtime does not load its grammar again: a runtime whose engine another runtime loaded since reads with that other grammar. | `tests/interview/test_kernel_shims.py::test_reading_with_still_needed` | not yet judged | `reading_with`: `kernel_shims.reading_with` (a process-wide lock per engine and a `load_store` on every turn the reader plans) | none yet | shimmed |
| K6 | Two tests in the kernel's `tests/unit/runtime/test_frames.py` fail under the small spaCy model (`MK_TURN_SPACY_MODEL=en_core_web_sm`): their `needs_trf` guard reads `MK_EXTRACTION_SPACY_MODEL` instead of the turn model's variable, so they run on a parser they do not pin. Unchanged code (`release/2.0.1`) fails the same way. | in the kernel worktree: `tests/unit/runtime/test_frames.py::test_frame_parts_one_per_leading_verb` and `::test_a_frame_part_compiles_to_whole_tokens`, run with `MK_TURN_SPACY_MODEL=en_core_web_sm` | kernel test defect, not yet fixed | none (the demo does not run those tests) | none yet | open |
| K7 | Follow-up for Carlos, not a defect: for a one-word filler that fills a verb slot whose word is not its own lemma ("gave", "means": alone they are `⟪give⟫`, `⟪mean⟫`), K1's as-written alternate cannot match, because a verb slot holds the lemma. The precise alternate there would be the bare reading with its marks stripped. | none (a design question; K1's verb-slot test pins only a word that is its own lemma, "give") | not done: it departs from "the word as written" | none | none | open, needs a decision |

## The kernel worktree

The kernel fixes go in a local worktree of the kernel repository: `/home/at0x/Vaults/Bonfires/mk-oss-2-0-2`, branch
`fix/2.0.2-interview-runtime`, created from `release/2.0.1`. Nothing is pushed. Its runtime tests run with

    cd /home/at0x/Vaults/Bonfires/mk-oss-2-0-2 && PYTHONPATH=src /home/at0x/Vaults/Bonfires/mk-oss/.venv/bin/python -m pytest tests/unit/runtime -q

which, unchanged on `release/2.0.1`, gives 181 passed and 126 skipped (the skipped tests need a running engine).

## The rule

When a task meets kernel behaviour that blocks it: add a row; write the smallest failing test in the kernel worktree; if the fix stays inside one file of `src/memory_kernel/runtime/` and changes no public signature, fix it there and add a shim here with a `*_still_needed` test; otherwise stop and bring it to Carlos. A shim is deleted in the commit that moves the pin.
