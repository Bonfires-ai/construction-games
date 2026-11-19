"""The analysis tests run on the interview tests' engine fixtures, imported from ``tests/interview/conftest.py`` (not
copied): ``offline`` (the blocked env and the chat guard, for this package), ``data_dir``, ``interview_engine``
(port 9771) and ``make_runtime`` (an interview runtime on that engine). The engine is package-scoped, so this package
starts its own engine: run ``tests/analysis -m needs_fcg`` in its own invocation, not together with another package's
engine tests."""

from __future__ import annotations

from tests.interview.conftest import data_dir, interview_engine, make_runtime, offline

__all__ = ["data_dir", "interview_engine", "make_runtime", "offline"]
