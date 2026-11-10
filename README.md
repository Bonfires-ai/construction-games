# construction-games

Experiments for the memory-kernel paper: conversational memory built with Fluid Construction Grammar instead of LLM
extraction, and an office world that is built by talking. The design is in
`docs/superpowers/specs/2026-11-10-memory-kernel-arxiv-paper-design.md`.

The repo depends on the public [memory-kernel](https://github.com/Bonfires-ai/memory-kernel), pinned to `v2.0.1`
(commit `f001500`), and on `pyfcg==3.3`.

## Setup

```bash
uv venv .venv --python 3.12
uv pip install --python .venv/bin/python -e '.[dev]'
# the spaCy model compiling a construction and parsing a turn need (the probes read turns on it):
uv pip install --python .venv/bin/python \
  'en_core_web_sm @ https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl'
# the pinned FCG Go engine, its PropBank grammar image and the benepar model, into a git-ignored data dir:
.venv/bin/mk setup --data-dir .tools/mk-data --component fcg-go --component fcg-image --component parser-model --component wordnet
```

`mk setup` downloads the pinned files and checks every sha256; `--adopt-fcg-go`, `--adopt-fcg-image`,
`--adopt-parser-model` and `--adopt-wordnet` take copies already on the machine instead.

## Tests

```bash
.venv/bin/python -m pytest                              # everything: the guards and the probes (the note is left alone)
.venv/bin/python -m pytest tests/probe -m needs_fcg -v   # the probes, rewriting docs/findings/05-what-loads.md
```

- `tests/test_guards.py`: no benchmark data in the tree, and no chat-model call in the write path
  (`construction_games.guards`). Every later experiment runs under both guards.
- `tests/probe/`: what kinds of construction the engine will actually load. Each probe records an outcome (loads,
  does not load with the refusal, or not run with the reason) and never fails on "does not load": the answer is the
  deliverable. The findings note is `docs/findings/05-what-loads.md`; its hand-written part, below the marker line,
  survives a rerun.

The probes find the engine in `MK_DATA_DIR`, else `.tools/mk-data`, else the kernel's default data dir, and skip when
it is absent. The extraction probe also needs a local syntactic parser (the kernel's `memory-kernel[parser]` extra:
benepar, torch). Set `CG_PARSER_PYTHON` to an interpreter that has it when this venv does not; the probe runs the
kernel's own parser service (from this venv's memory-kernel) on that interpreter. No probe calls a remote service or
a chat model.

Only the probe command (`-m needs_fcg`) rewrites the note, and only when every probe has an answer and at least one
ran; a plain `pytest` never touches it. Run it without the parser and the extraction probe's row becomes "not run",
so check `git diff docs/findings` before committing a rerun.
