"""The page's tests run under the interview tests' ``offline`` fixture, imported from ``tests/interview/conftest.py``
(not copied): the blocked env and the chat guard, for this package. Nothing here starts an engine or calls a model:
the server runs on an ephemeral port over a fake grammar."""

from __future__ import annotations

from tests.interview.conftest import offline

__all__ = ["offline"]
