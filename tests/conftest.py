from __future__ import annotations

import builtins
import gc
import io
import logging
import os
import shutil
import stat
import sys
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from textual.pilot import Pilot


@pytest.fixture
def wait_for_tui_widgets():
    """Wait for deferred mounts, layout, and any requested widget update."""

    async def wait(
        pilot: Pilot,
        selector: str,
        *,
        count: int = 1,
        ready: Callable[[], bool] | None = None,
    ) -> None:
        deadline = time.monotonic() + 5
        while True:
            await pilot.pause(0.01)
            widgets = list(pilot.app.query(selector))
            laid_out = len(widgets) == count and all(
                widget.is_mounted and widget.region for widget in widgets
            )
            if laid_out and (ready is None or ready()):
                return
            if time.monotonic() >= deadline:
                if laid_out:
                    pytest.fail(f"Timed out waiting for the expected update to {selector!r}.")
                pytest.fail(
                    f"Expected {count} mounted and laid-out widgets matching {selector!r}. "
                    f"Found {len(widgets)} DOM matches with regions "
                    f"{[widget.region for widget in widgets]}."
                )

    return wait


@pytest.fixture
def complete_supervised_task(tmp_path):
    """Create a real verified escrow receipt for task-state fixture setup."""
    def complete(board, task_id, supervisor=None):
        from mana_agent.execution_supervisor.config import ExecutionSupervisorConfig
        from mana_agent.execution_supervisor.models import CompletionContract, CompletionContractType, ExecutionState
        from mana_agent.execution_supervisor.supervisor import ExecutionSupervisor
        supervisor = supervisor or ExecutionSupervisor(ExecutionSupervisorConfig(
            root=tmp_path / "completion-supervisor", startup_recovery=False))
        supervisor.create_task(task_id=task_id, routing_decision_id="fixture-completion",
            workspace_path=board.store.root, completion_contract=[CompletionContract(
                contract_type=CompletionContractType.STRUCTURED_RESULT_VALID,
                metadata={"required_keys": ["fixture_result"], "expected_values": {"fixture_result": "observed"}})])
        supervisor.queue(task_id)
        leased, token = supervisor.acquire_lease(task_id, owner="fixture-worker")
        supervisor.start(task_id, attempt_id=leased.attempt_id, lease_token=token)
        submitted = supervisor.submit_result(task_id, attempt_id=leased.attempt_id, lease_token=token,
                                             payload={"fixture_result": "observed"})
        if submitted.state == ExecutionState.COMPLETED_PENDING_VERIFICATION:
            supervisor.verify_completion(task_id)
        receipt = supervisor.get_verified_execution_result(task_id)
        assert receipt.is_verified
        task = supervisor.get_task(task_id)
        manifest = supervisor.store.artifact_manifest(task_id)
        board.project_supervisor_completion(task_id, supervisor_task=task,
            verification_evidence={"result_id": task.result_id, "verification": manifest["verification"]})
        return task
    return complete


@pytest.fixture
def coding_research_case(tmp_path):
    """An isolated, leased task with fake model/provider boundaries; no network."""
    from types import SimpleNamespace
    from mana_agent.coding.research import CodingResearchRuntime
    from mana_agent.execution.continuation_evaluator import ContinuationEvaluator
    from mana_agent.execution_supervisor.config import ExecutionSupervisorConfig
    from mana_agent.execution_supervisor.supervisor import ExecutionSupervisor
    from mana_agent.multi_agent.taskboard.taskboard import TaskBoard
    from mana_agent.search.models import SearchResult
    from mana_agent.search.router import SearchRouterResult

    goal = "Resolve dependency initialization error"
    board = TaskBoard(tmp_path / "board")
    item = board.create_task(title=goal, user_request=goal, owner_agent_id="coding-worker")
    supervisor = ExecutionSupervisor(ExecutionSupervisorConfig(root=tmp_path / "supervisor", startup_recovery=False))
    supervisor.create_task(task_id=item.task_id, routing_decision_id="research-test", requested_operation="coding", normalized_intent=goal)
    supervisor.queue(item.task_id)
    task, lease = supervisor.acquire_lease(item.task_id, owner="test-worker")
    supervisor.start(item.task_id, attempt_id=task.attempt_id, lease_token=lease)

    class Model:
        def __init__(self):
            self.responses, self.calls = [], []

        def generate_sync(self, messages, **_native_options):
            self.calls.append(messages)
            response = self.responses.pop(0)
            if isinstance(response, BaseException):
                raise response
            return response

        def decide_sync(self, messages, schema, **kwargs):
            import json
            raw = self.generate_sync(messages)
            if isinstance(schema, dict):
                from mana_agent.multi_agent.tools.operation_policy import validate_arguments
                value = raw if isinstance(raw, dict) else json.loads(getattr(raw, "content", raw))
                validate_arguments(value, schema)
                return value
            if isinstance(raw, schema):
                return raw
            return schema.model_validate(raw, strict=True) if isinstance(raw, dict) else schema.model_validate_json(getattr(raw, "content", raw), strict=True)

    class Router:
        def __init__(self):
            self.calls = []
            self.results = [SearchResult(source_type="web", title="Upstream migration guide", url="https://docs.example.org/migration",
                                         summary="Version 2 changed the initialization signature.")]
            self.warnings = []

        def run(self, **kwargs):
            self.calls.append(kwargs)
            return SearchRouterResult(decision=kwargs["decision_override"], results=self.results, warnings=self.warnings)

    model, router = Model(), Router()
    settings = SimpleNamespace(mana_coding_research_enabled=True, mana_coding_research_max_searches=12,
                               mana_coding_research_max_rounds=4, mana_search_enable_web=True,
                               mana_search_enable_github=True, mana_web_search_provider="custom",
                               mana_web_search_endpoint="https://search.example.org/api")

    def runtime(**kwargs):
        return CodingResearchRuntime(task_id=item.task_id, root=tmp_path, supervisor=supervisor, taskboard=board,
            attempt_id=task.attempt_id, lease_token=lease, evaluator=ContinuationEvaluator(model),
            settings=settings, router=router, authorize=kwargs.pop("authorize", lambda tool: None), **kwargs)

    def decision(action="CONTINUE", **kwargs):
        return {"task_id": item.task_id, "action": action, "goal_satisfied": action == "FINALIZE",
                "progress_detected": True, "safe_to_continue": action != "BLOCKED",
                "evidence_summary": "Observed coding evidence", "reason": "Need external version evidence",
                "remaining_work": "Continue the existing investigation", **kwargs}

    report = {"unresolved_error": "WidgetInitError in widget 2.0", "local_evidence": ["Read the initializer and installed package metadata"],
              "attempted_fixes": [], "dependency_versions": {"widget": "2.0"}, "runtime_environment": {"python": "3.12"},
              "missing_external_information": "Which initializer signature is supported?"}
    plan = {"objective": "Check widget 2.0 initialization", "queries": [{"target": "web", "query": "widget 2.0 WidgetInitError",
             "purpose": "Check upstream behavior", "expected_value": "Version-specific migration evidence"}]}
    return SimpleNamespace(runtime=runtime, model=model, router=router, settings=settings, supervisor=supervisor,
                           board=board, item=item, task=task, lease=lease, goal=goal, report=report,
                           plan=plan, decision=decision, result={"status": "waiting", "debugging_report": report, "backend": "internal"})


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
TESTS_DIR = PROJECT_ROOT / "tests"

# Ensure test imports resolve to local source tree, not an installed wheel/editable.
# Insert src first so `mana_agent` resolves under src/, then the repo root so
# tests can import non-packaged helpers such as `scripts.swe_bench.runner`.
# Relying only on "" / cwd fails when pytest is invoked with a different
# working directory or without the root on sys.path.
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(1 if sys.path and sys.path[0] == str(SRC_DIR) else 0, str(PROJECT_ROOT))
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(1 if sys.path and sys.path[0] == str(SRC_DIR) else 0, str(TESTS_DIR))

# If any mana_agent module was imported before conftest.py from an installed wheel
# or site-packages, purge it from sys.modules so all test imports load strictly from src/.
for _mod_name in list(sys.modules):
    if _mod_name == "mana_agent" or _mod_name.startswith("mana_agent."):
        _mod = sys.modules.get(_mod_name)
        _file = getattr(_mod, "__file__", "") or ""
        if _file and not _file.startswith(str(SRC_DIR)):
            sys.modules.pop(_mod_name, None)



# Capture this before pytest changes HOME.  The value is deliberately never
# removed or otherwise modified by this module.
REAL_MANA_HOME = (Path.home() / ".mana").resolve()
_TEST_MANA_HOME: Path | None = None


def _resolved_path(path: str | os.PathLike[str]) -> Path:
    return Path(path).expanduser().resolve(strict=False)


def _targets_real_mana_home(path: str | os.PathLike[str]) -> bool:
    if isinstance(path, int):
        return False
    try:
        _resolved_path(path).relative_to(REAL_MANA_HOME)
    except ValueError:
        return False
    return True


def _reject_real_mana_write(path: str | os.PathLike[str]) -> None:
    if _targets_real_mana_home(path):
        raise PermissionError(
            f"pytest isolation rejected a write to the real Mana home: {path}. "
            "Use the MANA_HOME supplied by the test session instead."
        )


def _install_real_mana_write_guard() -> None:
    """Block common filesystem write APIs from touching the user's Mana home."""

    original_open = builtins.open
    original_io_open = io.open
    original_path_open = Path.open
    original_os_open = os.open
    original_mkdir = os.mkdir
    original_makedirs = os.makedirs
    original_unlink = os.unlink
    original_remove = os.remove
    original_rename = os.rename
    original_replace = os.replace
    original_chmod = os.chmod
    original_symlink = os.symlink
    original_link = os.link
    original_rmtree = shutil.rmtree

    def guarded_open(file, mode="r", *args, **kwargs):  # noqa: ANN001
        if any(flag in str(mode) for flag in ("w", "a", "x", "+")):
            _reject_real_mana_write(file)
        return original_open(file, mode, *args, **kwargs)

    def guarded_io_open(file, mode="r", *args, **kwargs):  # noqa: ANN001
        if any(flag in str(mode) for flag in ("w", "a", "x", "+")):
            _reject_real_mana_write(file)
        return original_io_open(file, mode, *args, **kwargs)

    def guarded_path_open(path, mode="r", *args, **kwargs):  # noqa: ANN001
        if any(flag in str(mode) for flag in ("w", "a", "x", "+")):
            _reject_real_mana_write(path)
        return original_path_open(path, mode, *args, **kwargs)

    def guarded_os_open(path, flags, *args, **kwargs):  # noqa: ANN001
        write_flags = os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC
        if flags & write_flags:
            _reject_real_mana_write(path)
        return original_os_open(path, flags, *args, **kwargs)

    def guarded_one_path(operation, path, *args, **kwargs):  # noqa: ANN001
        _reject_real_mana_write(path)
        return operation(path, *args, **kwargs)

    def guarded_two_paths(operation, source, destination, *args, **kwargs):  # noqa: ANN001
        _reject_real_mana_write(source)
        _reject_real_mana_write(destination)
        return operation(source, destination, *args, **kwargs)

    def guarded_mkdir(path, *args, **kwargs):  # noqa: ANN001
        return guarded_one_path(original_mkdir, path, *args, **kwargs)

    def guarded_makedirs(path, *args, **kwargs):  # noqa: ANN001
        return guarded_one_path(original_makedirs, path, *args, **kwargs)

    def guarded_unlink(path, *args, **kwargs):  # noqa: ANN001
        return guarded_one_path(original_unlink, path, *args, **kwargs)

    def guarded_remove(path, *args, **kwargs):  # noqa: ANN001
        return guarded_one_path(original_remove, path, *args, **kwargs)

    def guarded_rename(source, destination, *args, **kwargs):  # noqa: ANN001
        return guarded_two_paths(original_rename, source, destination, *args, **kwargs)

    def guarded_replace(source, destination, *args, **kwargs):  # noqa: ANN001
        return guarded_two_paths(original_replace, source, destination, *args, **kwargs)

    def guarded_chmod(path, *args, **kwargs):  # noqa: ANN001
        return guarded_one_path(original_chmod, path, *args, **kwargs)

    def guarded_symlink(source, destination, *args, **kwargs):  # noqa: ANN001
        return guarded_two_paths(original_symlink, source, destination, *args, **kwargs)

    def guarded_link(source, destination, *args, **kwargs):  # noqa: ANN001
        return guarded_two_paths(original_link, source, destination, *args, **kwargs)

    def guarded_rmtree(path, *args, **kwargs):  # noqa: ANN001
        return guarded_one_path(original_rmtree, path, *args, **kwargs)

    builtins.open = guarded_open
    io.open = guarded_io_open
    Path.open = guarded_path_open
    os.open = guarded_os_open
    os.mkdir = guarded_mkdir
    os.makedirs = guarded_makedirs
    os.unlink = guarded_unlink
    os.remove = guarded_remove
    os.rename = guarded_rename
    os.replace = guarded_replace
    os.chmod = guarded_chmod
    os.symlink = guarded_symlink
    os.link = guarded_link
    shutil.rmtree = guarded_rmtree


def pytest_sessionstart(session: pytest.Session) -> None:
    """Isolate all process and subprocess Mana state before test collection."""

    global _TEST_MANA_HOME
    factory = session.config._tmp_path_factory  # pytest creates this before collection.
    base = factory.mktemp("mana-agent-home", numbered=True)
    _TEST_MANA_HOME = base / ".mana"
    _TEST_MANA_HOME.mkdir(mode=0o700)

    # MANA_HOME covers Mana's path resolver. HOME/USERPROFILE also protect
    # legacy tests and third-party code that construct Path.home() / ".mana".
    os.environ["MANA_HOME"] = str(_TEST_MANA_HOME)
    os.environ["HOME"] = str(base)
    os.environ["USERPROFILE"] = str(base)
    os.environ.pop("MANA_AGENT_APPROVAL_MODE", None)
    os.environ.pop("MANA_TRANSACTIONAL_ALWAYS_APPROVE", None)
    _install_real_mana_write_guard()


_FIXTURE_ROUTING_FACTS = {
    "input_text": True,
    "output_text": True,
    "tool_calling": True,
    "native_structured_output": True,
    "context_window": 128000,
    "max_output_tokens": 8192,
    "streaming": True,
}


def _seed_fixture_routing_evidence(profiles) -> list[tuple[str, str, str]]:
    """Bind current observed facts to the Settings connection used by routing."""
    import hashlib
    import json

    from mana_agent.config.inference_provider import resolve_inference_connection
    from mana_agent.config.provider_registry import PROVIDERS
    from mana_agent.config.settings import Settings
    from mana_agent.llm.capabilities import ModelProfile, observation
    from mana_agent.llm.registry import GLOBAL_CAPABILITY_REGISTRY, metadata_binding

    settings = Settings()
    seeded: list[tuple[str, str, str]] = []
    for profile in profiles:
        try:
            PROVIDERS.get(profile.provider)
        except KeyError:
            continue
        connection = resolve_inference_connection(
            settings, provider=profile.provider, require_api_key=False,
        )
        binding = metadata_binding(
            connection.provider,
            connection.base_url,
            hashlib.sha256(connection.api_key.encode()).hexdigest(),
            hashlib.sha256(json.dumps(connection.headers, sort_keys=True).encode()).hexdigest(),
            hashlib.sha256(json.dumps(connection.query_params, sort_keys=True).encode()).hexdigest(),
        )
        existing = GLOBAL_CAPABILITY_REGISTRY.get(connection.provider, profile.model_id, binding)
        if existing is not None and existing.supports("input_text") and existing.supports("output_text"):
            continue
        facts = {
            name: observation(value, source="provider", scope=binding, confidence=1)
            for name, value in _FIXTURE_ROUTING_FACTS.items()
        }
        GLOBAL_CAPABILITY_REGISTRY.merge(
            ModelProfile(
                provider=connection.provider,
                model_id=profile.model_id,
                endpoint=connection.base_url,
                configuration_fingerprint=binding,
            ),
            facts,
        )
        seeded.append((connection.provider, profile.model_id, binding))
    return seeded


@pytest.fixture(autouse=True)
def _seed_isolated_routing_capability_evidence(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Give isolated tests current routing evidence without inventing production defaults."""
    from mana_agent.llm.registry import GLOBAL_CAPABILITY_REGISTRY
    from mana_agent.model_routing.router import ModelRouter

    original = ModelRouter._ensure_candidate_evidence
    seeded: list[tuple[str, str, str]] = []

    def wrapped(self, request, control=None):
        seeded.extend(_seed_fixture_routing_evidence(self.profiles))
        if control is None:
            return original(self, request)
        return original(self, request, control)

    monkeypatch.setattr(ModelRouter, "_ensure_candidate_evidence", wrapped)
    try:
        yield
    finally:
        for key in seeded:
            GLOBAL_CAPABILITY_REGISTRY._profiles.pop(key, None)


@pytest.fixture(autouse=True)
def _reset_initialization_recovery_runtime() -> Iterator[None]:
    """Keep process-scoped startup recovery from leaking across tests."""
    from mana_agent.execution_supervisor.recovery_runtime import (
        reset_initialization_recovery_for_tests,
    )

    reset_initialization_recovery_for_tests()
    try:
        yield
    finally:
        reset_initialization_recovery_for_tests()


@pytest.fixture(autouse=True)
def _isolate_approval_mode_per_test(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Ensure every test runs in default approval mode and cleans up overrides."""
    from mana_agent.approval.policy import reset_approval_mode

    reset_approval_mode()
    monkeypatch.delenv("MANA_AGENT_APPROVAL_MODE", raising=False)
    monkeypatch.delenv("MANA_TRANSACTIONAL_ALWAYS_APPROVE", raising=False)
    try:
        yield
    finally:
        reset_approval_mode()
        os.environ.pop("MANA_AGENT_APPROVAL_MODE", None)
        os.environ.pop("MANA_TRANSACTIONAL_ALWAYS_APPROVE", None)


def _join_human_resume_threads(timeout: float) -> None:
    deadline = time.monotonic() + timeout
    for thread in threading.enumerate():
        if thread.name.startswith("mana-human-resume-") and thread.is_alive():
            thread.join(timeout=max(0.0, deadline - time.monotonic()))


def _close_log_handlers() -> None:
    logging.shutdown()
    loggers = [logging.getLogger()]
    for name in list(logging.Logger.manager.loggerDict):
        logger = logging.getLogger(name)
        if isinstance(logger, logging.Logger):
            loggers.append(logger)
    for logger in loggers:
        for handler in list(logger.handlers):
            try:
                handler.flush()
                handler.close()
            except Exception:
                pass
            logger.removeHandler(handler)


@pytest.fixture(autouse=True)
def _cleanup_workspace_dbs_per_test() -> Iterator[None]:
    yield
    _join_human_resume_threads(20.0 if os.name == "nt" else 5.0)
    try:
        from mana_agent.persistence.workspace_db import close_all_workspace_dbs

        close_all_workspace_dbs()
    except Exception:
        pass


def _remove_test_home(path: Path) -> None:
    def retry_onerror(function, failed_path, exc_info):  # noqa: ANN001
        try:
            if not os.path.exists(failed_path):
                return
            mode = stat.S_IRWXU if os.path.isdir(failed_path) else (stat.S_IWRITE | stat.S_IREAD)
            os.chmod(failed_path, mode)
            function(failed_path)
        except OSError:
            pass

    attempts = 12 if os.name == "nt" else 5
    for attempt in range(attempts):
        try:
            shutil.rmtree(path, onerror=retry_onerror)
            if not path.exists():
                return
        except OSError:
            pass
        gc.collect()
        time.sleep(0.1 * (attempt + 1))

    def strict_onerror(function, failed_path, exc_info):  # noqa: ANN001
        try:
            if not os.path.exists(failed_path):
                return
            mode = stat.S_IRWXU if os.path.isdir(failed_path) else (stat.S_IWRITE | stat.S_IREAD)
            os.chmod(failed_path, mode)
            function(failed_path)
        except FileNotFoundError:
            return
        except OSError as cleanup_error:
            if not os.path.exists(failed_path):
                return
            raise RuntimeError(f"Could not remove isolated Mana test home {path}: {failed_path}") from cleanup_error

    if path.exists():
        try:
            shutil.rmtree(path, onerror=strict_onerror)
        except OSError as exc:
            raise RuntimeError(f"Could not remove isolated Mana test home {path}") from exc
    if path.exists():
        raise RuntimeError(f"Could not remove isolated Mana test home {path}")


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:  # noqa: ARG001
    """Release resources and remove the complete isolated Mana test home."""

    if _TEST_MANA_HOME is None:
        return
    _join_human_resume_threads(20.0 if os.name == "nt" else 5.0)
    try:
        from mana_agent.persistence.workspace_db import close_all_workspace_dbs

        close_all_workspace_dbs()
    except Exception:
        pass
    gc.collect()
    _close_log_handlers()
    _remove_test_home(_TEST_MANA_HOME)


@pytest.fixture(scope="session")
def mana_test_home() -> Path:
    assert _TEST_MANA_HOME is not None
    return _TEST_MANA_HOME


@pytest.fixture(scope="session")
def real_mana_home() -> Path:
    """The protected user-level path, exposed only for guard regression tests."""

    return REAL_MANA_HOME
