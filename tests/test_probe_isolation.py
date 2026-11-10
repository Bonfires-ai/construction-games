"""The probe package's offline set-up stays inside the probe package.

``tests/probe`` sorts before every ``tests/test_*.py`` file, so if the probes' fake key, dead proxy, offline flags,
small-model override or chat guard outlived the package, every later test file would run under them. This file runs
after the package (in a plain ``pytest`` its ``test_report.py`` runs; with ``-m needs_fcg`` this file is deselected).
"""

import os

import httpx

from construction_games import guards

#: what the probes' ``offline`` fixture sets (tests/probe/conftest.py: OFFLINE_ENV, SPACY_DEFAULTS)
PROBE_VALUES = {
    "OPENROUTER_API_KEY": "replay-invalid",
    "HTTPS_PROXY": "http://127.0.0.1:9",
    "https_proxy": "http://127.0.0.1:9",
}


def test_the_probe_environment_is_not_left_behind():
    leaked = {name: value for name, value in PROBE_VALUES.items() if os.environ.get(name) == value}
    assert leaked == {}
    assert "MK_FCG_PARSER_HOST_REQUIRE_REACHABLE" not in os.environ


def test_the_chat_guard_is_not_left_installed():
    assert httpx.HTTPTransport.handle_request.__module__ != guards.__name__
    assert httpx.AsyncHTTPTransport.handle_async_request.__module__ != guards.__name__
