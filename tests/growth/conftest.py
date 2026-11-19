"""The growth tests run on the interview tests' engine fixtures, imported from ``tests/interview/conftest.py`` (not
copied): ``offline`` (the blocked env and the chat guard, for this package), ``data_dir`` and ``interview_engine``
(port 9771). They are package-scoped, so this package starts its own engine: run ``tests/growth -m needs_fcg`` in its
own invocation, not together with ``tests/interview`` or ``tests/seed``."""

from __future__ import annotations

from tests.interview.conftest import data_dir, interview_engine, offline

__all__ = ["data_dir", "interview_engine", "offline"]
