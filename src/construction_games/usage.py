"""Every model request is bounded and counted (``body``, ``send``). A request body carries a reasoning effort, an output
limit (``INTERVIEW_TOKENS``, ``WRITE_TOKENS``) and the ask for the provider's usage; what a request used (its prompt
tokens, completion tokens and cost, any of which may be missing: then zero) is added to a ``Tally``, per role. A tally
holds figures only: never a prompt, a reply, a question or a person id. ``Billed`` is the client that carries one.

A reply cut off by the output limit is a failed request (``CutOff``, a ``ModelError`` as any unusable reply is). ``CostLimit`` is the
analysis's ``--max-cost``: raised before a request when the run's tallied cost has reached it; it is a
``BaseException`` so that no caller's ``except Exception`` (a proposer's, the analyst's) takes it for a model failure.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, cast

import httpx

__all__ = [
    "COMPLETIONS",
    "INTERVIEW_TOKENS",
    "ModelError",
    "WRITE_TOKENS",
    "Billed",
    "CostLimit",
    "CutOff",
    "Tally",
    "Used",
    "body",
    "figures",
    "send",
]

#: the chat-completions path under the client's base URL
COMPLETIONS = "/chat/completions"


class ModelError(RuntimeError):
    """The model's response could not be used (malformed, a refusal, cut off, or no text). The message holds no body."""


class CutOff(ModelError):
    """The reply was cut off by the output limit."""


#: the output limit of the interviewer's calls, the form proposer, the category proposer, the analyst's note and the
#: group agent's choice
INTERVIEW_TOKENS = 1200
#: the output limit of the group agent's writing step
WRITE_TOKENS = 3000


@dataclass
class Used:
    """Requests made, tokens in and out, and the cost in dollars."""

    requests: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    cost: float = 0.0

    def add(self, other: Used) -> None:
        self.requests += other.requests
        self.tokens_in += other.tokens_in
        self.tokens_out += other.tokens_out
        self.cost += other.cost

    def copy(self) -> Used:
        return Used(self.requests, self.tokens_in, self.tokens_out, self.cost)

    def minus(self, earlier: Used) -> Used:
        return Used(
            self.requests - earlier.requests,
            self.tokens_in - earlier.tokens_in,
            self.tokens_out - earlier.tokens_out,
            self.cost - earlier.cost,
        )


def figures(used: Used) -> str:
    """The four figures, as a line says them."""
    return (
        f"{used.requests} request{'' if used.requests == 1 else 's'}, "
        f"{used.tokens_in} tokens in, {used.tokens_out} tokens out, ${used.cost:.4f}"
    )


class CostLimit(BaseException):
    """The run's tallied cost has reached its limit: no further request is sent. A fixed message of figures."""

    def __init__(self, spent: Used, limit: float) -> None:
        super().__init__(
            f"the cost limit of ${limit:.4f} was reached: {figures(spent)}"
        )
        self.spent: Used = spent
        self.limit: float = limit


class Tally:
    """What the requests used, in total and per role; thread-safe. ``limit`` (dollars) bounds a run. ``counting`` adds
    up what one thread's requests use meanwhile (a turn, a question)."""

    def __init__(self, limit: float | None = None) -> None:
        self.limit: float | None = limit
        self.roles: dict[str, Used] = {}
        self._total: Used = Used()
        self._lock: threading.Lock = threading.Lock()
        self._local: threading.local = threading.local()

    def total(self) -> Used:
        with self._lock:
            return self._total.copy()

    def by_role(self) -> dict[str, Used]:
        with self._lock:
            return {role: used.copy() for role, used in sorted(self.roles.items())}

    def check(self) -> None:
        """``CostLimit`` when the cost so far has reached the limit."""
        if self.limit is None:
            return
        spent = self.total()
        if spent.cost >= self.limit:
            raise CostLimit(spent, self.limit)

    def add(self, role: str, used: Used) -> None:
        with self._lock:
            self.roles.setdefault(role, Used()).add(used)
            self._total.add(used)
        for scope in cast(list[Used], getattr(self._local, "scopes", [])):
            scope.add(used)

    @contextmanager
    def counting(self) -> Iterator[Used]:
        """The figures of the requests this thread makes inside the block."""
        scopes = cast(list[Used], getattr(self._local, "scopes", None))
        if scopes is None:
            scopes = []
            self._local.scopes = scopes
        mine = Used()
        scopes.append(mine)
        try:
            yield mine
        finally:
            scopes.remove(mine)


class Billed(httpx.Client):
    """An ``httpx.Client`` that carries the tally of what is sent through it."""

    def __init__(self, *args: Any, tally: Tally | None = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.tally: Tally = tally if tally is not None else Tally()


def body(
    model: str, messages: list[dict[str, Any]], limit: int, **more: Any
) -> dict[str, Any]:
    """A request body: the bounds every request carries (low reasoning, ``limit`` output tokens, usage asked for)."""
    return {
        "model": model,
        "messages": messages,
        **more,
        "reasoning": {"effort": "low"},
        "max_tokens": limit,
        "usage": {"include": True},
    }


def _count(data: object) -> Used:
    """One response's figures; whatever is missing or not a number counts zero."""
    found = (
        cast(Mapping[str, Any], data).get("usage") if isinstance(data, dict) else None
    )
    usage = cast(Mapping[str, Any], found) if isinstance(found, dict) else {}

    def number(name: str) -> float:
        value = cast(object, usage.get(name))
        return float(value) if isinstance(value, int | float) else 0.0

    return Used(
        1,
        int(number("prompt_tokens")),
        int(number("completion_tokens")),
        number("cost"),
    )


def send(on: httpx.Client, role: str, request: dict[str, Any]) -> object:
    """Post ``request`` and give the response's JSON. Before the request, the cost limit is checked (``CostLimit``);
    what the response used is tallied under ``role`` (a client with no tally counts nothing); a reply cut off by the
    output limit is ``ModelError``."""
    tally = cast(Tally | None, getattr(on, "tally", None))
    if tally is not None:
        tally.check()
    response = on.post(COMPLETIONS, json=request)
    _ = response.raise_for_status()
    data = cast(object, response.json())
    if tally is not None:
        tally.add(role, _count(data))
    choices = (
        cast(Mapping[str, Any], data).get("choices") if isinstance(data, dict) else None
    )
    if isinstance(choices, list) and choices:
        first = cast(list[object], choices)[0]
        if (
            isinstance(first, dict)
            and cast(Mapping[str, Any], first).get("finish_reason") == "length"
        ):
            raise CutOff("the reply was cut off by the output limit")
    return data
