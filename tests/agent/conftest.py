"""The group agent's tests run under the interview tests' ``offline`` fixture, imported from
``tests/interview/conftest.py`` (not copied): the blocked env and the chat guard, for this package. Nothing here starts
an engine or calls a model."""

from __future__ import annotations

from tests.interview.conftest import offline

__all__ = ["offline"]
