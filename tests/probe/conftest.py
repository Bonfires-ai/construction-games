"""What the probes run on: the kernel's runtime engine with the office loaded, and the extraction engine armed with
the PropBank grammar image; and how their answers become the findings note.

Recording. A probe test is named ``test_<probe>`` and records one ``ProbeResult`` through the ``record`` fixture. A
probe that is skipped (its engine, data dir or parser is absent here) is recorded as "not run" with the skip's reason,
by ``pytest_runtest_makereport``. A probe whose code fails records nothing. At the end of the session the note is
written only when the run's ``-m`` expression is exactly ``needs_fcg`` (the probe command), every probe in ``PROBES``
has a result and at least one of them ran (``report.note_is_due``): a plain ``pytest`` (which deselects the probes by
default, ``-m "not needs_fcg"`` in pyproject's ``addopts``), a partial run (``-k``), a failing probe or a machine with
no engine never overwrites the findings.

Offline. The probe package runs with a dead HTTPS proxy, a fake OpenRouter key and the Hugging Face hub offline (as
the kernel's own suite does), and inside ``guards.no_chat_calls()``: a chat call anywhere fails the run. Every fixture
here is package-scoped, so the environment, the guard and the engines start with the package's first test and are
undone when its last test ends; nothing they set reaches the test files that run after ``tests/probe``
(``tests/test_probe_isolation.py`` checks).

Engines. The data dir is ``MK_DATA_DIR``, else this repo's ``.tools/mk-data``, else the kernel's default; a probe
skips when it holds no pinned FCG Go. Ports are private: 9761 (runtime grammar), 9762 (extraction), 9861 (parser).
Turns are read on ``en_core_web_sm`` unless ``MK_TURN_SPACY_MODEL`` says otherwise (production defaults to trf).

The extraction engine needs the syntactic parser the PropBank grammar's de-render asks (benepar on spaCy: the
kernel's ``memory-kernel[parser]`` extra). It runs the kernel's own parser service, from this venv's memory-kernel,
on ``CG_PARSER_PYTHON`` (an interpreter that has the extra), else on this interpreter when it has it. Its PropBank
agent is shared by the package; a probe that replaces the agent's grammar marks it spent (``Extraction.spent``), and
any later request for ``extraction`` then fails instead of seeing the replaced grammar.

``office-catalogue.json`` is the memory-kernel 2.0.1 test fixture ``tests/fixtures/office-catalogue.json``, copied as
it is (Apache-2.0): the office's ten verbs.
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from construction_games import guards
from construction_games.probe.report import ProbeResult, note_is_due, write_report

REPO_ROOT = Path(__file__).resolve().parents[2]
FINDINGS = REPO_ROOT / "docs" / "findings" / "05-what-loads.md"
OFFICE_CATALOGUE = Path(__file__).with_name("office-catalogue.json")
#: the probes, in the order of the findings table
PROBES = (
    "taught_phrase_over_existing_verb",
    "new_slot_type",
    "new_meaning_keyword",
    "raw_pyfcg_construction",
    "new_object_kind",
    "extraction_side_construction",
    "formulation",
)
#: the marker the probe command selects by (``pytest tests/probe -m needs_fcg``): only that run rewrites the note
PROBE_MARKER = "needs_fcg"
RUNTIME_PORT = 9761
EXTRACTION_PORT = 9762
PARSER_PORT = 9861
#: what the kernel's managed parser imports (``pipeline.engine.PARSER_IMPORTS``)
PARSER_IMPORTS = ("fastapi", "uvicorn", "benepar", "torch_struct", "en_core_web_sm")
PARSER_STARTUP_S = 600.0
OFFLINE_ENV = {
    "OPENROUTER_API_KEY": "replay-invalid",
    "HTTPS_PROXY": "http://127.0.0.1:9",
    "https_proxy": "http://127.0.0.1:9",
    "HF_HUB_OFFLINE": "1",
    "TRANSFORMERS_OFFLINE": "1",
}
#: the turn parser the probes read on, unless the environment names one
SPACY_DEFAULTS = {"MK_TURN_SPACY_MODEL": "en_core_web_sm", "MK_EXTRACTION_SPACY_MODEL": "en_core_web_sm"}

_RESULTS = pytest.StashKey[dict[str, ProbeResult]]()


# -- recording -------------------------------------------------------------------------------------------------------


def pytest_configure(config: pytest.Config) -> None:
    config.stash[_RESULTS] = {}


def _probe_name(item: pytest.Item) -> str | None:
    name = getattr(item, "originalname", item.name).removeprefix("test_")
    return name if name in PROBES else None


@pytest.fixture
def record(request: pytest.FixtureRequest) -> Callable[[ProbeResult], None]:
    """Record this probe's result (once, under the probe's own name)."""
    expected = _probe_name(request.node)
    results = request.config.stash[_RESULTS]

    def put(result: ProbeResult) -> None:
        assert result.name == expected, f"{request.node.name} records {result.name!r}"
        assert result.name not in results, f"{result.name} recorded twice"
        results[result.name] = result

    return put


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[None]) -> Iterator[None]:
    report = yield
    name = _probe_name(item)
    if name is not None and report.skipped and isinstance(report.longrepr, tuple):
        reason = str(report.longrepr[2]).removeprefix("Skipped: ")
        item.config.stash[_RESULTS].setdefault(name, ProbeResult(name, False, reason, ran=False))
    return report


def pytest_sessionfinish(session: pytest.Session) -> None:
    results = session.config.stash.get(_RESULTS, {})
    if note_is_due(session.config.option.markexpr, results, PROBES, PROBE_MARKER):
        write_report([results[name] for name in PROBES], FINDINGS)


# -- offline ---------------------------------------------------------------------------------------------------------


@pytest.fixture(scope="package", autouse=True)
def offline() -> Iterator[list[str]]:
    """The blocked env and the chat guard, for the probe package only (every variable is restored and the guard
    removed when its last test ends); yields every URL httpx was asked for."""
    with pytest.MonkeyPatch.context() as mp:
        for name, value in OFFLINE_ENV.items():
            mp.setenv(name, value)
        for name, value in SPACY_DEFAULTS.items():
            if not os.environ.get(name):
                mp.setenv(name, value)
        with guards.no_chat_calls() as requested:
            yield requested


# -- the data dir and the runtime engine -----------------------------------------------------------------------------


@pytest.fixture(scope="package")
def data_dir(offline: list[str]) -> Path:
    """The data dir that holds the pinned engine (requested after ``offline``, so every engine starts offline)."""
    from memory_kernel import setup_runtime
    from memory_kernel.runtime.engine import runtime_binary

    local = REPO_ROOT / ".tools" / "mk-data"
    if os.environ.get("MK_DATA_DIR") or not (local / "setup.json").is_file():
        found = setup_runtime.resolve_data_dir(None, os.environ)
    else:
        found = local
    if runtime_binary(found) is None:
        pytest.skip(f"no pinned FCG Go under {found} (`mk setup --data-dir .tools/mk-data --component fcg-go`)")
    return found


@pytest.fixture(scope="package")
def runtime_engine(data_dir: Path, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Any]:
    """The runtime grammar's FCG Go engine, started once; each probe loads its own store into it."""
    from memory_kernel.runtime.engine import RuntimeEngine

    engine = RuntimeEngine(RUNTIME_PORT, data_dir, out=tmp_path_factory.mktemp("runtime-fcg"))
    engine.start()
    try:
        yield engine
    finally:
        engine.stop()


class NoGraph:
    """The memory reader of a bonfire with an empty graph: every read query answers no rows."""

    async def rows(self, cypher: str, params: Mapping[str, Any]) -> list[dict[str, Any]]:
        return []


class MemoryWriter:
    """An in-memory ``NarrowWriter``: the calls a ``ConstructionStore`` makes, with no Neo4j (after the kernel's own
    ``tests/unit/runtime/memory_writer.py``)."""

    def __init__(self) -> None:
        self.nodes: dict[str, dict[str, Any]] = {}
        self.stored_catalogue: str | None = None

    def phrases(self) -> list[Any]:
        from memory_kernel.runtime.graph_store import phrase_spec

        return [phrase_spec(self.nodes[k]) for k in sorted(self.nodes)]

    def catalogue(self) -> str | None:
        return self.stored_catalogue

    def update(self, *, puts: Any = (), removes: Any = (), confirmed: Any = ()) -> None:
        from memory_kernel.runtime.graph_store import phrase_json

        for cxn_id in removes:
            self.nodes.pop(cxn_id, None)
        for spec in puts:
            node = self.nodes.setdefault(
                spec.id,
                {
                    "confirmed": spec.standing.confirmed,
                    "uses_ok": spec.standing.uses_ok,
                    "uses_failed": spec.standing.uses_failed,
                    "uses_world": spec.standing.uses_world,
                },
            )
            node["spec_json"] = phrase_json(spec)
        for cxn_id in confirmed:
            if cxn_id in self.nodes:
                self.nodes[cxn_id]["confirmed"] += 1

    def put_phrases(self, specs: Any) -> None:
        self.update(puts=specs)

    def remove_phrases(self, ids: Any) -> None:
        self.update(removes=ids)

    def add_confirmed(self, ids: Any) -> None:
        self.update(confirmed=ids)

    def add_uses(self, deltas: Mapping[str, tuple[int, int, int]]) -> dict[str, Any]:
        from memory_kernel.runtime.graph_store import phrase_spec

        out = {}
        for cxn_id, (ok, failed, world) in deltas.items():
            node = self.nodes.get(cxn_id)
            if node is not None:
                node["uses_ok"] += ok
                node["uses_failed"] += failed
                node["uses_world"] += world
                out[cxn_id] = phrase_spec(node).standing
        return out

    def set_catalogue(self, raw: str) -> None:
        self.stored_catalogue = raw


@pytest.fixture(scope="package")
def office() -> Any:
    """The office's catalogue: its ten tools and their cards."""
    from memory_kernel.runtime.catalogue import parse_catalogue

    return parse_catalogue(OFFICE_CATALOGUE.read_bytes(), str(OFFICE_CATALOGUE))


@pytest.fixture
def office_runtime(runtime_engine: Any, office: Any) -> Callable[..., Any]:
    """``make(*rows)``: a started ``Runtime`` of the office on the shared engine, over a fresh in-memory store that
    holds ``rows``; starting it loads that store (and the office's cards) into the engine."""
    from memory_kernel.runtime.api import Runtime, default_registry
    from memory_kernel.runtime.lexicon import Lexicon, QuestionMap
    from memory_kernel.runtime.store import ConstructionStore

    def make(*rows: Any) -> Any:
        store = ConstructionStore(MemoryWriter())
        for row in rows:
            store.put(row)
        runtime = Runtime(
            "construction-games-probe",
            runtime_engine,
            NoGraph(),
            default_registry(office.tools),
            store=store,
            lexicon=Lexicon([], QuestionMap.load()),
            cards=office.cards,
        )
        runtime.start()
        return runtime

    return make


# -- the extraction engine -------------------------------------------------------------------------------------------


def _parser_python() -> str:
    """The interpreter that runs the parser service: ``CG_PARSER_PYTHON``, else this one when it has the extra."""
    python = os.environ.get("CG_PARSER_PYTHON") or sys.executable
    check = "import importlib.util, sys; print(*(n for n in sys.argv[1:] if importlib.util.find_spec(n) is None))"
    try:
        found = subprocess.run([python, "-c", check, *PARSER_IMPORTS], capture_output=True, text=True, timeout=60)
        missing = found.stdout.split() if found.returncode == 0 else [f"a working interpreter ({found.stderr[-200:]})"]
    except (OSError, subprocess.TimeoutExpired) as exc:
        missing = [f"a working interpreter ({exc})"]
    if missing:
        pytest.skip(
            f"no local syntactic parser: {python} lacks {', '.join(missing)} (the memory-kernel[parser] extra); "
            "set CG_PARSER_PYTHON to an interpreter that has it"
        )
    return python


@contextlib.contextmanager
def parser_service(python: str, data_dir: Path, out: Path) -> Iterator[str]:
    """The kernel's parser service (this venv's memory-kernel, alone on ``PYTHONPATH``) on ``python``, on loopback;
    yields its URL. Stopped by process group."""
    from memory_kernel import setup_runtime
    from memory_kernel.pipeline.engine import managed_parser_url, parser_http
    from memory_kernel.pipeline.provenance import package_dir

    if setup_runtime.managed_path(data_dir, "parser-model") is None:
        pytest.skip(f"no benepar model under {data_dir} (`mk setup --component parser-model`)")
    kernel_path = out / "kernel-path"
    kernel_path.mkdir(parents=True, exist_ok=True)
    (kernel_path / "memory_kernel").symlink_to(package_dir(), target_is_directory=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith("MK_PARSER_")}
    env.update(
        PYTHONPATH=str(kernel_path),
        NLTK_DATA=str(data_dir / "nltk_data"),
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
    )
    argv = [python, "-P", "-m", "memory_kernel.parser_service", "--port", str(PARSER_PORT), "--address", "127.0.0.1"]
    with (out / "parser.log").open("ab") as log:
        process = subprocess.Popen(argv, cwd=out, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        deadline = time.monotonic() + PARSER_STARTUP_S
        while True:
            if process.poll() is not None:
                raise RuntimeError(
                    f"parser exited before readiness, rc {process.returncode} (see {out / 'parser.log'})"
                )
            with contextlib.suppress(OSError):
                if parser_http(PARSER_PORT, "GET", "/health", timeout=2.0)[0] == 200:
                    break
            if time.monotonic() > deadline:
                raise RuntimeError(f"parser not ready after {PARSER_STARTUP_S:.0f} s (see {out / 'parser.log'})")
            time.sleep(0.5)
        yield managed_parser_url(PARSER_PORT)
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(15)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            process.wait(10)


@dataclass
class Extraction:
    """The armed extraction engine: ``agent`` is the PropBank agent whose grammar holds the image. ``spent`` says why,
    once a probe has replaced that grammar; the ``extraction`` fixture then refuses to hand it out again."""

    agent: Any
    port: int
    spent: str | None = None

    def lisp(self, code: str, timeout: float = 60.0) -> Any:
        """One Lisp form evaluated in ``fcg-go`` on this engine, bounded by ``timeout`` (pyfcg's own call has none)."""
        import requests

        answer = requests.post(
            f"http://127.0.0.1:{self.port}/fcg-read-eval-print",
            json={"lisp-code": code, "package": "fcg-go"},
            timeout=timeout,
        )
        if answer.status_code != 200:
            raise RuntimeError(f"engine answered {answer.status_code}: {answer.text[:500]}")
        return answer.json()

    def grammar(self, grammar_id: str) -> str:
        """The Lisp form that names a pyfcg grammar's construction inventory."""
        return f'(symbol-value (find-symbol "{grammar_id.upper()}" :fcg-go))'

    def size(self, grammar_id: str) -> int:
        return int(self.lisp(f"(length (constructions-list {self.grammar(grammar_id)}))"))


@pytest.fixture
def extraction(extraction_engine: Extraction) -> Extraction:
    """The package's armed extraction engine, refused (a failure, not a skip) once a probe has spent its agent's
    grammar: a later probe must not read a replaced grammar as the image."""
    if extraction_engine.spent is not None:
        pytest.fail(f"the extraction agent's grammar is no longer the image: {extraction_engine.spent}")
    return extraction_engine


@pytest.fixture(scope="package")
def extraction_engine(data_dir: Path, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Extraction]:
    """The extraction engine as the kernel arms it (``pipeline.engine.Engine.launch`` + ``arm``: the six shims, the
    parser host, ``PropBankAgent`` and the pinned grammar image, shuffle off), keeping the agent ``arm`` does not
    return. Its parser is the local parser service. The variable arming sets is restored at teardown."""
    from memory_kernel import setup_runtime
    from memory_kernel.pipeline.engine import Engine, EngineConfig, pin_problems, sha_file

    python = _parser_python()
    image = setup_runtime.managed_path(data_dir, "fcg-image")
    if image is None:
        pytest.skip(f"no PropBank grammar image under {data_dir} (`mk setup --component fcg-image`)")
    out = tmp_path_factory.mktemp("extraction-fcg")
    pins = setup_runtime.load_pins()["components"]
    pinned = (pins["fcg-go"]["binary_sha256"], pins["fcg-image"]["sha256"])
    with parser_service(python, data_dir, out) as parser:
        binary = setup_runtime.managed_path(data_dir, "fcg-go")
        assert binary is not None  # the data_dir fixture found it
        cfg = EngineConfig(EXTRACTION_PORT, binary, image, parser, *pinned)
        problems = pin_problems(pinned, binary_sha256=sha_file(binary), image_sha256=sha_file(image))
        assert problems == [], problems
        engine = Engine(cfg, out)
        engine.launch()
        try:
            with pytest.MonkeyPatch.context() as mp:
                mp.setenv("MK_FCG_PARSER_HOST_REQUIRE_REACHABLE", "0")
                yield Extraction(_arm(binary, parser, image), EXTRACTION_PORT)
        finally:
            engine.teardown()


def _arm(binary: Path, parser: str, image: Path) -> Any:
    """``Engine.arm`` step by step, returning the agent (the caller sets ``MK_FCG_PARSER_HOST_REQUIRE_REACHABLE=0``)."""
    import pyfcg
    import pyfcg.routes
    from memory_kernel.construction.fcg.comprehend_cancel import install_comprehend_cancel
    from memory_kernel.construction.fcg.grammar_store import (
        install_fcg_comprehend_solution_bound,
        install_fcg_condition_hook,
        install_fcg_neighbors_guard,
    )
    from memory_kernel.construction.fcg.penelope_host import install_penelope_host_shim
    from memory_kernel.construction.fcg.provisional_units import install_provisional_units_shim

    pyfcg.init(address="127.0.0.1", port=EXTRACTION_PORT, directory=str(binary.parent), launch=False)
    deadline = time.monotonic() + 30
    while True:
        try:
            if pyfcg.routes.lisp_eval("(+ 1 1)") == 2:
                break
        except OSError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.2)
    install_fcg_condition_hook(pyfcg)
    install_fcg_neighbors_guard(pyfcg)
    install_fcg_comprehend_solution_bound(pyfcg)
    assert install_penelope_host_shim(pyfcg, host=parser) == parser
    install_provisional_units_shim(pyfcg)
    install_comprehend_cancel(pyfcg)
    agent = pyfcg.PropBankAgent("memory-kernel-propbank")
    agent.load_grammar_image(str(image))
    agent.grammar.set_grammar_configuration("shuffle-cxns-before-application", False)
    return agent
