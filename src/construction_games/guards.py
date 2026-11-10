"""The guards every experiment runs under.

* ``benchmark_data_in(root)``: no benchmark data (LoCoMo) in the public tree. A file is benchmark data when its name
  matches ``locomo*.json`` (anywhere, any case), or when its text holds one of ``MARKERS`` and it is a data file
  (``DATA_SUFFIXES``) anywhere, or any file under ``results/``. Prose and code elsewhere are not searched for the
  markers: the plan, the tests and this module quote them.
* ``no_chat_calls()``: no chat-model call in the write path. Inside it, every request sent through httpx's transports
  is recorded, and one to a URL ending ``/chat/completions`` raises ``ChatCallInWritePath`` before it is sent. The
  patch is on the transport classes, so it covers every httpx client, the kernel's own included. A client that does
  not use httpx (pyfcg uses ``requests``) is not covered.
"""

from __future__ import annotations

import fnmatch
import os
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx

#: text only LoCoMo data holds: its dialogue ids, its session timestamps and its sample ids
MARKERS: tuple[str, ...] = ('"dia_id"', '"session_1_date_time"', '"sample_id": "conv-')
#: a benchmark file by its name alone (compared lowercased)
NAME_PATTERN = "locomo*.json"
#: the files whose text is searched for the markers wherever they are
DATA_SUFFIXES = frozenset({".json", ".jsonl", ".csv", ".tsv", ".yaml", ".yml"})
#: the top-level directory under which every file's text is searched, whatever its suffix
RESULTS_DIR = "results"
#: directories never searched: git's own store, and the ledger of the agents that build this repo
SKIPPED_DIRS = frozenset({".git", ".superpowers"})
#: the path every chat-completion API (OpenRouter, OpenAI and the like) ends in
CHAT_PATH = "/chat/completions"

_MARKER_BYTES = tuple(marker.encode() for marker in MARKERS)


class ChatCallInWritePath(RuntimeError):
    """A chat-model request was made where the write path must make none."""


def benchmark_data_in(root: Path) -> list[Path]:
    """The files under ``root`` that look like benchmark data, sorted, each as ``root / <relative path>``. In a git
    work tree only the files git lists (tracked, or untracked and not ignored) are searched; elsewhere every file."""
    root = Path(root)
    found: list[Path] = []
    for rel in _files(root):
        if any(part in SKIPPED_DIRS for part in rel.parts):
            continue
        path = root / rel
        if path.is_file() and _looks_like_benchmark(path, rel):
            found.append(path)
    return sorted(found)


def _files(root: Path) -> list[Path]:
    """Every file under ``root`` as a path relative to it: git's list in a work tree, else a walk."""
    listed = _git_files(root)
    return listed if listed is not None else _walked_files(root)


def _git_files(root: Path) -> list[Path] | None:
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            capture_output=True,
            check=True,
        ).stdout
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
    if fnmatch.fnmatchcase(path.name.lower(), NAME_PATTERN):
        return True
    under_results = len(rel.parts) > 1 and rel.parts[0] == RESULTS_DIR
    if not under_results and path.suffix.lower() not in DATA_SUFFIXES:
        return False
    data = path.read_bytes()
    return any(marker in data for marker in _MARKER_BYTES)


@contextmanager
def no_chat_calls() -> Iterator[list[str]]:
    """Record every URL requested through httpx, and refuse a chat call (``ChatCallInWritePath``, raised before the
    request is sent; its URL is recorded first). The yielded list is the record. The transports are restored on exit."""
    requested: list[str] = []
    sync_send = httpx.HTTPTransport.handle_request
    async_send = httpx.AsyncHTTPTransport.handle_async_request

    def check(request: httpx.Request) -> None:
        requested.append(str(request.url))
        if request.url.path.rstrip("/").endswith(CHAT_PATH):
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


__all__ = ["MARKERS", "ChatCallInWritePath", "benchmark_data_in", "no_chat_calls"]
