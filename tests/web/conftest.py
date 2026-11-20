"""The page's tests run under the interview tests' ``offline`` fixture, imported from ``tests/interview/conftest.py``
(not copied): the blocked env and the chat guard, for this package. The server runs on an ephemeral port over a fake
grammar and no test calls a model; the one dry run of a study (``test_dry_run.py``, ``needs_fcg``) starts the engine
through the interview tests' fixtures, imported the same way."""

from __future__ import annotations

from tests.interview.conftest import data_dir, interview_engine, offline

__all__ = ["data_dir", "interview_engine", "offline"]
