# Kernel ledger

The interview runs on the memory-kernel runtime pinned at 2.0.1. This note records the kernel behaviour that blocked
the interview, how each case was reproduced, and what the demo does about it. Demo-side workarounds live in
`src/construction_games/interview/kernel_shims.py`; `kernel_shims.SHIMS` maps each shim to its row here.

| id | symptom | repro (test name) | verdict | shim | kernel commit | status |
|----|---------|-------------------|---------|------|---------------|--------|
| K1 | A one-word filler never applies when the word alone is tagged a verb: the kernel compiles it as the verb-marked form, which never matches the word in a sentence. | `tests/interview/test_kernel_shims.py::test_filler_shim_still_needed` | Fixable inside one file of `src/memory_kernel/runtime/`, no public signature changes; not yet fixed in the worktree. | `unmark_term_filler` | none yet | shimmed |
| K2 | A clause slot binds both roles, so the reading is incomplete. | to be written in the kernel worktree (`mk-oss-2-0-2`) | not yet judged | none yet | none yet | open |

## The kernel worktree

The kernel fixes go in a local worktree of the kernel repository: `/home/at0x/Vaults/Bonfires/mk-oss-2-0-2`, branch
`fix/2.0.2-interview-runtime`, created from `release/2.0.1`. Nothing is pushed. Its runtime tests run with

    cd /home/at0x/Vaults/Bonfires/mk-oss-2-0-2 && PYTHONPATH=src /home/at0x/Vaults/Bonfires/mk-oss/.venv/bin/python -m pytest tests/unit/runtime -q

which, unchanged on `release/2.0.1`, gives 181 passed and 126 skipped (the skipped tests need a running engine).

## The rule

When a task meets kernel behaviour that blocks it: add a row; write the smallest failing test in the kernel worktree; if the fix stays inside one file of `src/memory_kernel/runtime/` and changes no public signature, fix it there and add a shim here with a `*_still_needed` test; otherwise stop and bring it to Carlos. A shim is deleted in the commit that moves the pin.
