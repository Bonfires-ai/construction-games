"""The guards every experiment runs under.

* ``benchmark_data_in(root)``: no benchmark data (LoCoMo) in the public tree. A file is reported when any one of three
  rules holds:

  1. Name. Its name matches ``locomo*.json`` (``NAME_PATTERN``, compared lowercased), anywhere.
  2. Markers. Its text holds one of ``MARKERS``: LoCoMo's own keys (dialogue ids, session timestamps, sample ids) or
     the keys of a per-conversation run report of the team's benchmark harness (question ids, gold answers, predicted
     answers, retrieved context). Markers are searched in data files (``DATA_SUFFIXES``) anywhere and in every file
     under ``results/``; prose and code elsewhere are not searched, because the plan, the tests and this module quote
     them. A marker's ``": "`` matches any spacing around the colon, so minified JSON is caught too.
  3. Results. Under ``results/`` only numeric summaries may live. A file there is reported unless it is a ``.md``
     file, a ``.gitkeep``, or valid UTF-8 JSON whose values are all numbers, booleans, nulls or strings of at most
     ``RESULTS_MAX_STRING`` (200) characters, with keys no longer than that. A longer string, or any other file
     (a CSV, a log, JSON that does not parse), is reported.

  In a git work tree only the files git lists (tracked, or untracked and not ignored) are searched, so git-ignored
  paths are skipped; outside git every file is. ``.git`` and ``.superpowers`` are never searched. Whether a file is
  under ``results/`` is judged from the work tree's top (outside git, from ``root``), so scanning ``results/`` itself
  applies rule 3.
* ``no_chat_calls()``: no generative-model call in the write path. Inside it, every request sent through httpx's
  transports is recorded, and one whose URL path ends in a generation endpoint (``CHAT_PATHS``: ``/chat/completions``,
  ``/v1/responses``, ``/v1/completions``, ``/v1/messages``) raises ``ChatCallInWritePath`` before it is sent. The patch
  is on httpx's transport classes, so it covers every httpx client in the process, the kernel's own included. It has
  two limits: it works only inside its own process (a child process, such as a build stage the kernel's driver runs as
  a subprocess, is not covered), and only for clients built on httpx (pyfcg's ``requests`` client is not covered).
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx

#: text only benchmark data holds. LoCoMo's own files: dialogue ids, session timestamps, sample ids. A run report of the
#: team's benchmark harness (per conversation, ``report.json``): gold answers, question ids, predicted answers, the
#: retrieved context. Each is searched with any spacing around a ``": "``.
MARKERS: tuple[str, ...] = (
    '"dia_id"',
    '"session_1_date_time"',
    '"sample_id": "conv-',
    '"groundTruth"',
    '"questionId": "conv-',
    '"hypothesis"',
    '"searchResults"',
)
#: a benchmark file by its name alone (compared lowercased)
NAME_PATTERN = "locomo*.json"
#: the files whose text is searched for the markers wherever they are
DATA_SUFFIXES = frozenset({".json", ".jsonl", ".csv", ".tsv", ".yaml", ".yml"})
#: the top-level directory under which every file is searched for the markers and must be a numeric summary
RESULTS_DIR = "results"
#: the longest string (value or key) a JSON file under ``results/`` may hold
RESULTS_MAX_STRING = 200
#: what may sit under ``results/`` without being JSON: prose (``.md``) and the empty placeholder git needs
RESULTS_PROSE_SUFFIX = ".md"
RESULTS_PLACEHOLDER = ".gitkeep"
#: directories never searched: git's own store, and the ledger of the agents that build this repo
SKIPPED_DIRS = frozenset({".git", ".superpowers"})
#: the path endings of the generation APIs (OpenRouter and OpenAI chat and completions, OpenAI responses, Anthropic
#: messages); a request whose URL path ends in one of them is refused
CHAT_PATHS: tuple[str, ...] = ("/chat/completions", "/v1/responses", "/v1/completions", "/v1/messages")


def _marker_pattern(marker: str) -> re.Pattern[bytes]:
    return re.compile(rb'"\s*:\s*"'.join(re.escape(part.encode()) for part in marker.split('": "')))


_MARKER_PATTERNS = tuple(_marker_pattern(marker) for marker in MARKERS)


class ChatCallInWritePath(RuntimeError):
    """A generative-model request was made where the write path must make none."""


def benchmark_data_in(root: Path) -> list[Path]:
    """The files under ``root`` that look like benchmark data (the module's three rules), sorted, each as
    ``root / <relative path>``. In a git work tree only the files git lists (tracked, or untracked and not ignored)
    are searched; elsewhere every file."""
    root = Path(root)
    rels, prefix = _files(root)
    found: list[Path] = []
    for rel in rels:
        if any(part in SKIPPED_DIRS for part in (prefix / rel).parts):
            continue
        path = root / rel
        if path.is_file() and _looks_like_benchmark(path, prefix / rel):
            found.append(path)
    return sorted(found)


def _files(root: Path) -> tuple[list[Path], Path]:
    """Every file under ``root`` as a path relative to it (git's list in a work tree, else a walk), and where ``root``
    sits relative to the work tree's top (``Path()`` at the top and outside git)."""
    listed = _git_files(root)
    if listed is None:
        return _walked_files(root), Path()
    try:
        prefix = os.fsdecode(_git(root, "rev-parse", "--show-prefix")).strip()
    except (OSError, subprocess.CalledProcessError):
        prefix = ""
    return listed, Path(prefix or ".")


def _git(root: Path, *args: str) -> bytes:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=True).stdout


def _git_files(root: Path) -> list[Path] | None:
    try:
        out = _git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    except (OSError, subprocess.CalledProcessError):
        return None  # git is missing, or root is in no work tree
    return [Path(os.fsdecode(rel)) for rel in out.split(b"\0") if rel]


def _walked_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIPPED_DIRS]
        files += [Path(dirpath, name).relative_to(root) for name in filenames]
    return files


def _looks_like_benchmark(path: Path, rel: Path) -> bool:
    """``rel`` is the file's path from the work tree's top (outside git, from the scanned root)."""
    if fnmatch.fnmatchcase(path.name.lower(), NAME_PATTERN):
        return True
    under_results = len(rel.parts) > 1 and rel.parts[0] == RESULTS_DIR
    if not under_results and path.suffix.lower() not in DATA_SUFFIXES:
        return False
    data = path.read_bytes()
    if any(pattern.search(data) for pattern in _MARKER_PATTERNS):
        return True
    return under_results and not _is_numeric_summary(path, data)


def _is_numeric_summary(path: Path, data: bytes) -> bool:
    """Rule 3: a ``.md`` file, a ``.gitkeep``, or JSON holding only numbers, booleans, nulls and short strings."""
    if path.suffix.lower() == RESULTS_PROSE_SUFFIX or path.name == RESULTS_PLACEHOLDER:
        return True
    try:
        document = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return False
    return _only_short_scalars(document)


def _only_short_scalars(node: Any) -> bool:
    if isinstance(node, dict):
        return all(len(key) <= RESULTS_MAX_STRING and _only_short_scalars(value) for key, value in node.items())
    if isinstance(node, list):
        return all(_only_short_scalars(value) for value in node)
    if isinstance(node, str):
        return len(node) <= RESULTS_MAX_STRING
    return node is None or isinstance(node, (bool, int, float))


def _is_generation(path: str) -> bool:
    return path.rstrip("/").endswith(CHAT_PATHS)


@contextmanager
def no_chat_calls() -> Iterator[list[str]]:
    """Record every URL requested through httpx in this process, and refuse a request to a generation endpoint
    (``ChatCallInWritePath``, raised before the request is sent; its URL is recorded first). The yielded list is the
    record. The transports are restored on exit. Requests made by child processes, or by clients not built on httpx,
    are neither recorded nor refused."""
    requested: list[str] = []
    sync_send = httpx.HTTPTransport.handle_request
    async_send = httpx.AsyncHTTPTransport.handle_async_request

    def check(request: httpx.Request) -> None:
        requested.append(str(request.url))
        if _is_generation(request.url.path):
            raise ChatCallInWritePath(f"chat call in the write path: {request.method} {request.url}")

    def handle_request(self: httpx.HTTPTransport, request: httpx.Request) -> httpx.Response:
        check(request)
        return sync_send(self, request)

    async def handle_async_request(self: httpx.AsyncHTTPTransport, request: httpx.Request) -> httpx.Response:
        check(request)
        return await async_send(self, request)

    httpx.HTTPTransport.handle_request = handle_request  # type: ignore[method-assign]
    httpx.AsyncHTTPTransport.handle_async_request = handle_async_request  # type: ignore[method-assign]
    try:
        yield requested
    finally:
        httpx.HTTPTransport.handle_request = sync_send  # type: ignore[method-assign]
        httpx.AsyncHTTPTransport.handle_async_request = async_send  # type: ignore[method-assign]


__all__ = ["CHAT_PATHS", "MARKERS", "RESULTS_MAX_STRING", "ChatCallInWritePath", "benchmark_data_in", "no_chat_calls"]
