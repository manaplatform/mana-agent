"""Impact-aware verification decision support for the native coding engine.

Recommendations never grant execution. Test commands still run through the
existing ToolRunner admission path. Selection is deterministic for equivalent
recorded contexts and does not replace P0-E3 tool utility scoring.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass, field
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import time
from typing import Any, Iterable, Mapping, Sequence

from mana_agent.compat import tomllib

POLICY = "p1-e0-v2"
_FILE_LIMIT = 128
_TEST_LIMIT = 64
_CANDIDATE_LIMIT = 32
_SELECTED_LIMIT = 12
_TRAVERSAL_DEPTH = 2
_HINT_LIMIT = 400
_SKIP_DIRS = frozenset({
    ".git", ".hg", ".svn", ".venv", "venv", "node_modules", "vendor", "__pycache__",
    ".mypy_cache", ".pytest_cache", ".ruff_cache", "dist", "build", "target", ".tox",
})
_TEST_NAME = re.compile(
    r"(.*_test|.*\.test|.*\.spec|.*Test|test.*)\.(?:py|[cm]?[jt]sx?|go|rs|java|php)$",
    re.I,
)
_SECURITY = re.compile(
    r"(auth|login|permission|rbac|oauth|jwt|secret|password|token|crypto|acl|session)",
    re.I,
)
_FINANCE = re.compile(r"(payment|billing|invoice|ledger|transaction|wallet|price)", re.I)
_SCHEMA = re.compile(r"(migration|schema|alembic|models?\.py$|\.sql$)", re.I)
_CONCURRENCY = re.compile(r"(thread|lock|mutex|async|concurrent|atomic|race)", re.I)
_PUBLIC = re.compile(r"(^|/)(__init__|api|public|interface|contract)(\.|/|$)", re.I)
_CONFIG = frozenset({
    "pyproject.toml", "setup.cfg", "setup.py", "pytest.ini", "tox.ini", "package.json",
    "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "go.mod", "go.sum", "Cargo.toml",
    "Cargo.lock", "pom.xml", "build.gradle", "build.gradle.kts", "composer.json",
    "phpunit.xml", "phpunit.xml.dist", "requirements.txt",
})
_BUILD = frozenset({
    "Makefile", "CMakeLists.txt", "Dockerfile", "docker-compose.yml", "webpack.config.js",
    "vite.config.ts", "vite.config.js", "tsconfig.json",
})

DEFAULT_WEIGHTS = {
    "change_relevance": 0.24,
    "dependency_impact": 0.20,
    "risk_coverage": 0.16,
    "diagnostic_value": 0.12,
    "marginal_coverage": 0.12,
    "execution_cost": 0.08,
    "redundant_coverage": 0.08,
}

CONFIDENCE_RANK = {
    "confirmed": 1.0,
    "static": 0.85,
    "syntactic": 0.65,
    "inferred": 0.35,
    "unresolved": 0.1,
    "dynamic": 0.2,
}


def _noop() -> None:
    return None


def _posix(path: str) -> str:
    return str(path).replace("\\", "/").lstrip("./")


def _digest_bytes(data: bytes) -> str:
    return sha256(data).hexdigest()


def _read_text(path: Path, *, limit: int = 200_000) -> str:
    try:
        data = path.read_bytes()[:limit]
    except OSError:
        return ""
    return data.decode("utf-8", errors="replace")


def _clip(value: float) -> float:
    return 0.0 if value < 0 else 1.0 if value > 1 else value


@dataclass(frozen=True)
class ChangeRecord:
    path: str
    kind: str
    old_path: str = ""
    before_sha256: str = ""
    after_sha256: str = ""
    symbols: tuple[str, ...] = ()
    categories: tuple[str, ...] = ()
    task_owned: bool = True
    public_interface: bool = False

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class DependencyLink:
    source: str
    target: str
    relationship: str
    resolution: str
    distance: int
    provenance: str = ""

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class TestMapping:
    source: str
    source_revision: str
    test: str
    reason: str
    confidence: str
    distance: int
    coverage_limitations: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["coverage_limitations"] = list(self.coverage_limitations)
        return payload


@dataclass(frozen=True)
class FrameworkDiscovery:
    frameworks: tuple[str, ...]
    commands: tuple[tuple[str, ...], ...]
    config_files: tuple[str, ...]
    limitations: tuple[str, ...] = ()
    unsupported: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "frameworks": list(self.frameworks),
            "commands": [list(command) for command in self.commands],
            "config_files": list(self.config_files),
            "limitations": list(self.limitations),
            "unsupported": self.unsupported,
        }


@dataclass(frozen=True)
class VerificationRecommendation:
    policy: str
    risk_level: str
    risk_signals: tuple[str, ...]
    selected_tests: tuple[str, ...]
    selected_commands: tuple[tuple[str, ...], ...]
    mappings: tuple[TestMapping, ...]
    mandatory_tests: tuple[str, ...]
    incomplete_coverage: bool
    coverage_limitations: tuple[str, ...]
    escalation: str
    recommendation: str
    frameworks: FrameworkDiscovery
    changes: tuple[ChangeRecord, ...]
    dependencies: tuple[DependencyLink, ...]
    requires_runtime: bool = False
    unresolved_requirement: bool = False
    overhead_ms: float = 0.0
    ranking: tuple[tuple[str, float], ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "policy": self.policy,
            "risk_level": self.risk_level,
            "risk_signals": list(self.risk_signals),
            "recommended_tests": list(self.selected_tests),
            "selected_tests": list(self.selected_tests),
            "selected_commands": [list(command) for command in self.selected_commands],
            "mappings": [row.as_dict() for row in self.mappings],
            "mandatory_tests": list(self.mandatory_tests),
            "requires_runtime": self.requires_runtime,
            "unresolved_requirement": self.unresolved_requirement,
            "incomplete_coverage": self.incomplete_coverage,
            "coverage_limitations": list(self.coverage_limitations),
            "escalation": self.escalation,
            "recommendation": self.recommendation,
            "frameworks": self.frameworks.as_dict(),
            "changes": [row.as_dict() for row in self.changes],
            "dependencies": [row.as_dict() for row in self.dependencies],
            "overhead_ms": self.overhead_ms,
            "ranking": [{"test": name, "utility": score} for name, score in self.ranking],
        }


def classify_path(path: str) -> tuple[str, ...]:
    relative = _posix(path)
    name = PurePosixPath(relative).name
    categories = []
    if _is_test_path(relative):
        categories.append("test")
    if name in _CONFIG or relative.endswith((".toml", ".lock")) and name in _CONFIG:
        categories.append("dependency_config")
    if name in _BUILD or relative.startswith(".github/"):
        categories.append("build")
    if _SCHEMA.search(relative):
        categories.append("schema")
    if _SECURITY.search(relative):
        categories.append("security")
    if _FINANCE.search(relative):
        categories.append("financial")
    if _PUBLIC.search(relative):
        categories.append("public_interface")
    if _CONCURRENCY.search(relative):
        categories.append("concurrency")
    if relative.endswith((".py", ".js", ".ts", ".tsx", ".go", ".rs", ".java", ".php", ".c", ".cpp")):
        categories.append("source")
    return tuple(dict.fromkeys(categories or ("other",)))


def _is_test_path(path: str) -> bool:
    relative = _posix(path)
    name = PurePosixPath(relative).name
    parts = PurePosixPath(relative).parts
    return (
        "tests" in parts or "test" in parts or "__tests__" in parts
        or name.startswith("test_") or name.endswith(("_test.py", "_test.go", "Test.java", "Test.php"))
        or ".test." in name or ".spec." in name
    )


def _is_runnable_test_path(path: str) -> bool:
    file = PurePosixPath(path)
    if file.name in {"__init__.py", "conftest.py"} or not _is_test_path(path):
        return False
    # Test directories also contain fixtures, support modules, and data.
    # Cargo additionally discovers Rust integration targets directly in tests/.
    return bool(_TEST_NAME.fullmatch(file.name) or file.suffix == ".rs" and file.parent.name == "tests")


def classify_changes(
    mutations: Sequence[Mapping[str, Any]] | Mapping[str, str],
    *,
    preexisting: Mapping[str, str] | None = None,
    symbols: Mapping[str, Sequence[str]] | None = None,
) -> tuple[ChangeRecord, ...]:
    """Classify current-task mutations. Receipts are authoritative over Git."""
    preexisting = {_posix(path): digest for path, digest in (preexisting or {}).items()}
    symbols = {_posix(path): tuple(values) for path, values in (symbols or {}).items()}
    rows: list[Mapping[str, Any]]
    if isinstance(mutations, Mapping):
        rows = [{"path": path, "after_sha256": digest, "status": "modified"} for path, digest in mutations.items()]
    else:
        rows = list(mutations)
    records = []
    seen = set()
    for row in rows:
        path = _posix(str(row.get("path") or ""))
        if not path or path in seen:
            continue
        seen.add(path)
        old_path = _posix(str(row.get("old_path") or ""))
        before = str(row.get("before_sha256") or "")
        after = str(row.get("after_sha256") or row.get("sha256") or "")
        status = str(row.get("status") or "")
        if old_path:
            kind = "renamed"
        elif after in {"", "missing"} and before not in {"", "missing"}:
            kind = "deleted"
        elif before in {"", "missing"} and after not in {"", "missing"}:
            kind = "created"
        elif status in {"created", "modified", "deleted", "renamed"}:
            kind = status
        else:
            kind = "modified"
        task_owned = path not in preexisting or preexisting.get(path) != after
        categories = classify_path(path)
        records.append(ChangeRecord(
            path=path, kind=kind, old_path=old_path, before_sha256=before, after_sha256=after,
            symbols=tuple(symbols.get(path, ())), categories=categories, task_owned=task_owned,
            public_interface="public_interface" in categories,
        ))
        if old_path and old_path not in seen:
            seen.add(old_path)
            records.append(ChangeRecord(
                path=old_path, kind="renamed", old_path=path, before_sha256=before, after_sha256="missing",
                categories=classify_path(old_path), task_owned=True,
            ))
    return tuple(records)


def enumerate_repository(root: Path, *, limit: int = _FILE_LIMIT) -> tuple[tuple[str, ...], bool]:
    files: list[str] = []
    truncated = False
    root = root.resolve()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(name for name in dirnames if name not in _SKIP_DIRS and not name.startswith("."))
        for name in sorted(filenames):
            if name.startswith("."):
                continue
            path = Path(dirpath) / name
            try:
                relative = path.resolve().relative_to(root).as_posix()
            except ValueError:
                continue
            files.append(relative)
            if len(files) >= limit:
                return tuple(files), True
    return tuple(files), truncated


def _load_toml(path: Path) -> dict[str, Any]:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}


def discover_frameworks(root: Path) -> FrameworkDiscovery:
    """Discover test frameworks from repository evidence without executing config."""
    root = Path(root)
    frameworks: list[str] = []
    commands: list[tuple[str, ...]] = []
    configs: list[str] = []
    limitations: list[str] = []

    def add(framework: str, command: tuple[str, ...], config: str) -> None:
        if framework not in frameworks:
            frameworks.append(framework)
        if command not in commands:
            commands.append(command)
        if config and config not in configs:
            configs.append(config)

    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        data = _load_toml(pyproject)
        configs.append("pyproject.toml")
        tool = data.get("tool") if isinstance(data.get("tool"), dict) else {}
        project = data.get("project") if isinstance(data.get("project"), dict) else {}
        optional = project.get("optional-dependencies") if isinstance(project.get("optional-dependencies"), dict) else {}
        deps = " ".join(
            str(item) for item in (
                *(project.get("dependencies") or ()),
                *(item for group in optional.values() if isinstance(group, list) for item in group),
            )
        ).lower()
        if "pytest" in tool or "pytest" in deps or (root / "pytest.ini").is_file():
            add("pytest", ("python", "-m", "pytest", "-v"), "pyproject.toml")
        if "unittest" in deps:
            add("unittest", ("python", "-m", "unittest"), "pyproject.toml")
    if (root / "pytest.ini").is_file():
        add("pytest", ("python", "-m", "pytest", "-v"), "pytest.ini")
    if (root / "setup.cfg").is_file() and "pytest" in _read_text(root / "setup.cfg").lower():
        add("pytest", ("python", "-m", "pytest", "-v"), "setup.cfg")
    package = root / "package.json"
    if package.is_file():
        configs.append("package.json")
        try:
            payload = json.loads(package.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            payload = {}
            limitations.append("package.json could not be parsed")
        scripts = payload.get("scripts") if isinstance(payload.get("scripts"), dict) else {}
        deps = {**(payload.get("dependencies") or {}), **(payload.get("devDependencies") or {})}
        test_script = str(scripts.get("test") or "")
        if "vitest" in deps or "vitest" in test_script:
            add("vitest", ("npx", "vitest", "run"), "package.json")
        elif "jest" in deps or "jest" in test_script:
            add("jest", ("npx", "jest"), "package.json")
        elif test_script:
            add("repository_script", ("npm", "test"), "package.json")
            limitations.append("JavaScript tests use a repository-defined script")
    if (root / "go.mod").is_file():
        add("go_test", ("go", "test", "./..."), "go.mod")
    if (root / "Cargo.toml").is_file():
        add("cargo_test", ("cargo", "test"), "Cargo.toml")
    if (root / "pom.xml").is_file():
        add("maven", ("mvn", "test"), "pom.xml")
    if (root / "build.gradle").is_file() or (root / "build.gradle.kts").is_file():
        add("gradle", ("gradle", "test"), "build.gradle" if (root / "build.gradle").is_file() else "build.gradle.kts")
    if (root / "phpunit.xml").is_file() or (root / "phpunit.xml.dist").is_file():
        add("phpunit", ("phpunit",), "phpunit.xml" if (root / "phpunit.xml").is_file() else "phpunit.xml.dist")
    composer = root / "composer.json"
    if composer.is_file():
        text = _read_text(composer).lower()
        if "pestphp/pest" in text or '"pest"' in text:
            add("pest", ("vendor/bin/pest",), "composer.json")
        elif "phpunit" in text:
            add("phpunit", ("vendor/bin/phpunit",), "composer.json")
    workflows = root / ".github" / "workflows"
    if workflows.is_dir():
        for path in sorted(workflows.glob("*.yml"))[:8]:
            text = _read_text(path).lower()
            configs.append(path.relative_to(root).as_posix())
            if "pytest" in text:
                add("pytest", ("python", "-m", "pytest", "-v"), path.relative_to(root).as_posix())
            if "vitest" in text:
                add("vitest", ("npx", "vitest", "run"), path.relative_to(root).as_posix())
            if "jest" in text:
                add("jest", ("npx", "jest"), path.relative_to(root).as_posix())
            if "go test" in text:
                add("go_test", ("go", "test", "./..."), path.relative_to(root).as_posix())
            if "cargo test" in text:
                add("cargo_test", ("cargo", "test"), path.relative_to(root).as_posix())
    if not frameworks:
        files, _ = enumerate_repository(root, limit=64)
        if any(path.endswith(".py") and _is_runnable_test_path(path) for path in files):
            add("pytest", ("python", "-m", "pytest", "-v"), "")
            limitations.append("Python tests were inferred from layout; no framework config was found")
        else:
            limitations.append("No supported test framework was identified from repository evidence")
            return FrameworkDiscovery((), (), tuple(configs), tuple(limitations), unsupported=True)
    return FrameworkDiscovery(tuple(frameworks), tuple(commands), tuple(dict.fromkeys(configs)), tuple(limitations))


def discover_tests(root: Path, frameworks: FrameworkDiscovery | None = None, *,
                   limit: int = _FILE_LIMIT) -> tuple[str, ...]:
    files, _ = enumerate_repository(root, limit=limit)
    tests = [path for path in files if _is_runnable_test_path(path)]
    return tuple(tests[:_TEST_LIMIT] if limit == _FILE_LIMIT else tests)


def _index_documents(root: Path, paths: Sequence[str]):
    from mana_agent.tools.structural_analysis import StructuralAnalysis

    cache = StructuralAnalysis(root, cache_files=min(128, max(32, len(paths))))
    documents = {}
    limitations = []
    for path in paths:
        try:
            parsed, status = cache.analyze(path, _noop, parse=True)
        except (OSError, ValueError, PermissionError):
            limitations.append(f"unreadable:{path}")
            continue
        if parsed.limitation and Path(path).suffix in {
            ".py", ".pyi", ".js", ".jsx", ".ts", ".tsx", ".go", ".rs", ".java", ".php", ".c", ".cpp",
        }:
            limitations.append(f"{parsed.limitation}:{path}")
        if parsed.backend != "none" or parsed.symbols or parsed.edges:
            documents[path] = parsed
        elif status == "skipped" and Path(path).suffix in {
            ".py", ".pyi", ".js", ".ts", ".tsx", ".go", ".rs", ".java", ".php", ".c", ".cpp",
        }:
            limitations.append(f"unsupported_language:{path}")
    return documents, tuple(limitations)


def map_dependencies(root: Path, changes: Sequence[ChangeRecord], *, documents=None) -> tuple[tuple[DependencyLink, ...], tuple[str, ...], bool]:
    from mana_agent.tools.retrieval_graph import dependency_neighbors

    files, truncated = enumerate_repository(root)
    limitations = ["enumeration_truncated"] if truncated else []
    if documents is None:
        documents, parse_limits = _index_documents(root, files)
        limitations.extend(parse_limits)
    links: list[DependencyLink] = []
    incomplete = truncated or not documents or any(
        item.startswith(("unsupported_language:", "unreadable:", "traversal_failed:", "unindexed:"))
        for item in limitations
    )
    seeds = [change.path for change in changes if change.kind != "deleted"] or [change.path for change in changes]
    for seed in seeds[:16]:
        if seed not in documents:
            incomplete = True
            limitations.append(f"unindexed:{seed}")
            continue
        try:
            rows, cut = dependency_neighbors(documents, seed, "", "both", _TRAVERSAL_DEPTH, _noop)
        except Exception:
            incomplete = True
            limitations.append(f"traversal_failed:{seed}")
            continue
        incomplete = incomplete or cut
        for distance, row in rows:
            resolution = str(row.get("resolution") or "unresolved")
            mapped = {
                "static_path": "static",
                "syntactic": "syntactic",
                "ambiguous": "inferred",
                "unresolved": "unresolved",
            }.get(resolution, "unresolved")
            if row.get("kind") == "dynamic_import":
                mapped = "dynamic"
            target = str(row.get("target") or "")
            source = str(row.get("file") or seed)
            neighbor = target if source == seed else source
            if not neighbor:
                incomplete = True
                continue
            links.append(DependencyLink(
                source=seed, target=neighbor, relationship=str(row.get("kind") or "reference"),
                resolution=mapped, distance=int(distance) + 1,
                provenance=f"{source}:{row.get('line') or 0}",
            ))
    unique = []
    seen = set()
    for link in links:
        key = (link.source, link.target, link.relationship, link.resolution, link.distance)
        if key in seen:
            continue
        seen.add(key)
        unique.append(link)
    return tuple(unique[:256]), tuple(dict.fromkeys(limitations)), incomplete


def _file_revision(root: Path, path: str) -> str:
    target = root / path
    try:
        return _digest_bytes(target.read_bytes()) if target.is_file() else "missing"
    except OSError:
        return "unavailable"


def _coverage_map(root: Path) -> dict[str, set[str]]:
    mapping: dict[str, set[str]] = defaultdict(set)
    for name in ("coverage.json", ".coverage.json"):
        path = root / name
        if not path.is_file():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        files = payload.get("files") if isinstance(payload, dict) else None
        if not isinstance(files, dict):
            continue
        for source, info in files.items():
            contexts = []
            if isinstance(info, dict):
                contexts = info.get("contexts") or info.get("tests") or []
            for test in contexts:
                mapping[_posix(str(source))].add(_posix(str(test).split("::", 1)[0]))
    return mapping


def map_tests(
    root: Path,
    changes: Sequence[ChangeRecord],
    tests: Sequence[str],
    dependencies: Sequence[DependencyLink],
    *,
    documents=None,
    historical: Sequence[Mapping[str, Any]] | None = None,
) -> tuple[TestMapping, ...]:
    root = Path(root)
    files, _ = enumerate_repository(root)
    if documents is None:
        documents, _ = _index_documents(root, files)
    coverage = _coverage_map(root)
    reverse = defaultdict(set)
    for link in dependencies:
        reverse[link.source].add((link.target, link.resolution, link.distance, link.relationship))
        reverse[link.target].add((link.source, link.resolution, link.distance, link.relationship))
    mappings: list[TestMapping] = []
    test_text = {path: _read_text(root / path, limit=80_000) for path in tests}
    for change in changes:
        if not change.task_owned:
            continue
        revision = change.after_sha256 or _file_revision(root, change.path)
        stem = PurePosixPath(change.path).stem
        related = {change.path, change.old_path} - {""}
        related.update(target for target, *_ in reverse.get(change.path, ()))
        for test in tests:
            reasons = []
            confidence = "unresolved"
            distance = 99
            limitations = []
            document = documents.get(test)
            imported = set()
            referenced = set()
            if document is not None:
                for edge in document.edges:
                    if edge.get("kind") == "import":
                        imported.add(str(edge.get("module") or edge.get("callee") or ""))
                    referenced.add(str(edge.get("callee") or ""))
                referenced.update(str(row.get("name") or "") for row in document.references)
            text = test_text.get(test, "")
            module = change.path.removesuffix(".py").replace("/", ".")
            if any(module.endswith(item.strip(".")) or item.strip(".") in {module, stem} for item in imported if item):
                reasons.append("direct_import")
                confidence = "static"
                distance = 1
            if change.path in text or any(symbol and symbol in referenced for symbol in change.symbols):
                reasons.append("symbol_reference")
                confidence = "static" if confidence == "unresolved" else confidence
                distance = min(distance, 1)
            for target, resolution, dep_distance, relationship in reverse.get(change.path, ()):
                if target == test:
                    reasons.append(f"dependency:{relationship}")
                    confidence = resolution if CONFIDENCE_RANK.get(resolution, 0) >= CONFIDENCE_RANK.get(confidence, 0) else confidence
                    distance = min(distance, dep_distance)
            if test in coverage.get(change.path, ()):
                reasons.append("coverage_artifact")
                confidence = "confirmed"
                distance = min(distance, 1)
            if historical:
                for receipt in historical:
                    selected = receipt.get("verified_scope") or ()
                    if test in selected and change.path in (receipt.get("changed_files") or ()):
                        reasons.append("historical_receipt")
                        confidence = "inferred" if confidence == "unresolved" else confidence
            naming = (
                PurePosixPath(test).stem in {f"test_{stem}", f"{stem}_test", stem}
                or stem in PurePosixPath(test).stem
            )
            if naming:
                reasons.append("filename_similarity")
                limitations.append("filename similarity is a weak signal")
                if confidence == "unresolved":
                    confidence = "inferred"
                    distance = min(distance, 2)
            if _is_test_path(change.path) and change.path == test:
                reasons.append("changed_test")
                confidence = "confirmed"
                distance = 0
            if not reasons:
                continue
            if confidence == "inferred" and reasons == ["filename_similarity"]:
                limitations.append("filename similarity is not proof of coverage")
            mappings.append(TestMapping(
                source=change.path, source_revision=revision, test=test,
                reason="+".join(dict.fromkeys(reasons)), confidence=confidence,
                distance=0 if distance == 99 else distance,
                coverage_limitations=tuple(dict.fromkeys(limitations)),
            ))
    mappings.sort(key=lambda row: (row.source, -CONFIDENCE_RANK.get(row.confidence, 0), row.distance, row.test))
    return tuple(mappings[:128])


def assess_risk(
    changes: Sequence[ChangeRecord],
    dependencies: Sequence[DependencyLink],
    *,
    incomplete: bool,
    failed_verification: bool = False,
    frameworks: FrameworkDiscovery | None = None,
) -> tuple[str, tuple[str, ...]]:
    signals = []
    owned = [change for change in changes if change.task_owned]
    categories = {category for change in owned for category in change.categories}
    if "security" in categories:
        signals.append("authentication_or_authorization")
    if "financial" in categories:
        signals.append("financial_or_transaction")
    if "schema" in categories:
        signals.append("database_schema")
    if any(change.kind == "deleted" for change in owned):
        signals.append("data_or_file_deletion")
    if "public_interface" in categories or any(change.public_interface for change in owned):
        signals.append("public_interface")
    if "dependency_config" in categories:
        signals.append("dependency_upgrade")
    if "build" in categories:
        signals.append("shared_infrastructure")
    if "concurrency" in categories:
        signals.append("concurrency")
    if any("execution_supervisor" in change.path or "checkpoint" in change.path for change in owned):
        signals.append("recovery_or_supervisor")
    modules = {PurePosixPath(change.path).parts[0] if PurePosixPath(change.path).parts else change.path for change in owned}
    consumers = {link.target for link in dependencies if link.resolution in {"confirmed", "static", "syntactic"}}
    if len(modules) > 1 or len(consumers) >= 3:
        signals.append("cross_module_impact")
    if incomplete:
        signals.append("unresolved_dependency")
    if failed_verification:
        signals.append("existing_failed_verification")
    if frameworks and frameworks.unsupported:
        signals.append("unsupported_framework")
    if any(link.resolution in {"unresolved", "dynamic", "inferred"} for link in dependencies):
        signals.append("uncertain_relationship")
    high = {
        "authentication_or_authorization", "financial_or_transaction", "database_schema",
        "recovery_or_supervisor", "shared_infrastructure",
    }
    if high.intersection(signals) or "unsupported_framework" in signals:
        level = "comprehensive" if len(high.intersection(signals)) >= 2 or "unsupported_framework" in signals else "broad"
    elif "unresolved_dependency" in signals:
        level = "broad"
    elif {"cross_module_impact", "public_interface", "existing_failed_verification",
          "dependency_upgrade", "uncertain_relationship"}.intersection(signals):
        level = "affected_component"
    else:
        level = "targeted"
    # Small diffs are not automatically low risk.
    if high.intersection(signals) and level == "targeted":
        level = "broad"
    return level, tuple(dict.fromkeys(signals))


def _command_for_tests(frameworks: FrameworkDiscovery, tests: Sequence[str]) -> tuple[tuple[str, ...], ...]:
    if not tests:
        return frameworks.commands[:1]
    commands = []
    remaining = list(tests)
    if "pytest" in frameworks.frameworks or "unittest" in frameworks.frameworks:
        pytest_tests = [path for path in remaining if path.endswith(".py")]
        if pytest_tests:
            commands.append(("python", "-m", "pytest", "-v", *pytest_tests[:_SELECTED_LIMIT]))
            remaining = [path for path in remaining if path not in pytest_tests]
    if "go_test" in frameworks.frameworks:
        go_tests = [path for path in remaining if path.endswith("_test.go")]
        if go_tests:
            packages = sorted({str(PurePosixPath(path).parent) or "." for path in go_tests})
            commands.append(("go", "test", *[f"./{pkg}" if pkg != "." else "." for pkg in packages[:8]]))
            remaining = [path for path in remaining if path not in go_tests]
    if "cargo_test" in frameworks.frameworks:
        rust_tests = [path for path in remaining if path.endswith(".rs")]
        if rust_tests:
            commands.append(("cargo", "test"))
            remaining = [path for path in remaining if path not in rust_tests]
    if remaining and frameworks.commands:
        commands.append(frameworks.commands[0])
    return tuple(commands or frameworks.commands[:1])


def _broader_commands(frameworks: FrameworkDiscovery, level: str) -> tuple[tuple[str, ...], ...]:
    if level in {"broad", "comprehensive"}:
        return frameworks.commands[:2] or (("python", "-m", "pytest", "-v"),)
    return ()


def select_tests(
    mappings: Sequence[TestMapping],
    tests: Sequence[str],
    *,
    risk_level: str,
    risk_signals: Sequence[str],
    diagnostic_tests: Sequence[str] = (),
    weights: Mapping[str, float] | None = None,
    enabled: Iterable[str] | None = None,
    ablation: str = "full",
) -> tuple[tuple[str, ...], tuple[tuple[str, float], ...], tuple[str, ...]]:
    active = dict(DEFAULT_WEIGHTS if weights is None else weights)
    if enabled is not None:
        allowed = set(enabled)
        active = {name: (value if name in allowed else 0.0) for name, value in active.items()}
    if ablation == "naming":
        mappings = [row for row in mappings if "filename_similarity" in row.reason or "changed_test" in row.reason]
    elif ablation == "direct":
        mappings = [row for row in mappings if any(token in row.reason for token in ("direct_import", "symbol_reference", "changed_test"))]
    by_test: dict[str, list[TestMapping]] = defaultdict(list)
    for row in mappings:
        if ablation == "naming" and row.confidence not in {"inferred", "confirmed"}:
            continue
        by_test[row.test].append(row)
    critical = []
    if any(signal in risk_signals for signal in (
        "authentication_or_authorization", "financial_or_transaction", "database_schema",
    )):
        critical = [path for path in tests if _SECURITY.search(path) or _FINANCE.search(path) or _SCHEMA.search(path)]
    scores = []
    covered_sources: set[str] = set()
    ranked_names = []
    for test in tests:
        rows = by_test.get(test, ())
        if ablation == "changed_file" and not rows:
            relevance = 0.0
        else:
            relevance = max((CONFIDENCE_RANK.get(row.confidence, 0.0) for row in rows), default=0.0)
        if ablation in {"naming", "changed_file"}:
            dependency = 0.0
        else:
            dependency = max((1.0 / max(row.distance, 1) for row in rows), default=0.0)
        risk = 1.0 if test in critical or risk_level in {"broad", "comprehensive"} and rows else 0.4 if rows else 0.0
        diagnostic = 1.0 if test in diagnostic_tests else 0.0
        sources = {row.source for row in rows}
        marginal = len(sources - covered_sources) / max(1, len(sources) or 1)
        cost = 0.2 if test.endswith(".py") else 0.4
        redundant = 0.6 if sources and sources <= covered_sources else 0.0
        utility = (
            active["change_relevance"] * relevance
            + active["dependency_impact"] * dependency
            + active["risk_coverage"] * risk
            + active["diagnostic_value"] * diagnostic
            + active["marginal_coverage"] * marginal
            - active["execution_cost"] * cost
            - active["redundant_coverage"] * redundant
        )
        if rows or test in critical:
            scores.append((test, round(utility, 6), sources))
    scores.sort(key=lambda item: (-item[1], item[0]))
    selected = []
    ranking = tuple((name, score) for name, score, _ in scores[:_CANDIDATE_LIMIT])
    for name, score, sources in scores:
        if len(selected) >= _SELECTED_LIMIT:
            break
        if name in critical or score > 0 or not selected:
            selected.append(name)
            covered_sources.update(sources)
            ranked_names.append(name)
    for name in critical:
        if name not in selected:
            selected.append(name)
    mandatory = tuple(dict.fromkeys([*critical, *[row.test for row in mappings
                                                 if row.confidence in {"confirmed", "static", "syntactic"}]]))
    return tuple(selected[:_SELECTED_LIMIT]), ranking, mandatory


def recommend_escalation(
    *,
    risk_level: str,
    incomplete: bool,
    selected: Sequence[str],
    mandatory: Sequence[str],
    last_failed: bool = False,
    last_passed_targeted: bool = False,
    unsupported: bool = False,
    stale: bool = False,
) -> str:
    if unsupported:
        return "broad"
    if risk_level in {"broad", "comprehensive"}:
        return risk_level
    if incomplete:
        return "affected_component"
    if last_failed and risk_level == "targeted":
        return "affected_component"
    if last_passed_targeted and risk_level in {"affected_component", "broad", "comprehensive"}:
        return risk_level
    if stale:
        return "affected_component" if risk_level == "targeted" else risk_level
    if set(mandatory) - set(selected):
        return "affected_component"
    if risk_level == "targeted":
        return "none"
    return risk_level


def compact_recommendation(recommendation: VerificationRecommendation) -> str:
    parts = []
    if recommendation.selected_tests:
        tests = ", ".join(recommendation.selected_tests[:4])
        parts.append(f"Relevant tests identified: {tests}.")
    if "public_interface" in recommendation.risk_signals or "cross_module_impact" in recommendation.risk_signals:
        parts.append("The change affects additional consumers.")
    if recommendation.incomplete_coverage:
        parts.append("Dependency or test coverage is incomplete.")
    if recommendation.escalation not in {"", "none"}:
        parts.append(f"Broader checks are recommended ({recommendation.escalation.replace('_', ' ')}).")
    if recommendation.frameworks.unsupported:
        parts.append("No supported framework was identified; a model-selected shell check remains available.")
    if not parts:
        parts.append("Select a focused check from the current change and repository evidence.")
    text = " ".join(parts)
    return text[:_HINT_LIMIT]


def recommend_verification(
    root: Path | str,
    mutations: Sequence[Mapping[str, Any]] | Mapping[str, str],
    *,
    preexisting: Mapping[str, str] | None = None,
    historical: Sequence[Mapping[str, Any]] | None = None,
    diagnostic_tests: Sequence[str] = (),
    failed_verification: bool = False,
    last_passed_targeted: bool = False,
    stale: bool = False,
    weights: Mapping[str, float] | None = None,
    enabled: Iterable[str] | None = None,
    ablation: str = "full",
) -> VerificationRecommendation:
    started = time.perf_counter()
    root = Path(root)
    changes = classify_changes(mutations, preexisting=preexisting)
    frameworks = discover_frameworks(root)
    tests = discover_tests(root, frameworks)
    files, truncated = enumerate_repository(root)
    documents, parse_limits = _index_documents(root, files)
    symbol_map = {
        path: tuple(str(row.get("qualified_name") or row.get("name") or "") for row in document.symbols[:16])
        for path, document in documents.items()
    }
    changes = classify_changes(mutations, preexisting=preexisting, symbols=symbol_map)
    dependencies, dep_limits, incomplete = map_dependencies(root, changes, documents=documents)
    mappings = map_tests(root, changes, tests, dependencies, documents=documents, historical=historical)
    if ablation == "naming":
        mappings = tuple(
            TestMapping(row.source, row.source_revision, row.test, "filename_similarity", "inferred", row.distance,
                        ("filename similarity is a weak signal",))
            for row in mappings if "filename_similarity" in row.reason or row.source == row.test
        )
    risk_level, risk_signals = assess_risk(
        changes, dependencies, incomplete=incomplete or truncated,
        failed_verification=failed_verification, frameworks=frameworks,
    )
    if ablation == "risk":
        risk_level, risk_signals = "targeted", ()
    selected, ranking, mandatory = select_tests(
        mappings, tests, risk_level=risk_level, risk_signals=risk_signals,
        diagnostic_tests=diagnostic_tests, weights=weights, enabled=enabled, ablation=ablation,
    )
    if tests and (not selected or (incomplete and risk_level in {"broad", "comprehensive", "affected_component"})):
        selected = tuple(dict.fromkeys([*selected, *tests]))[:_SELECTED_LIMIT]
    limitations = []
    if truncated:
        limitations.append("repository enumeration truncated")
    if incomplete:
        limitations.append("impact coverage incomplete")
    limitations.extend(parse_limits[:8])
    limitations.extend(frameworks.limitations)
    if any(row.confidence == "inferred" and row.reason == "filename_similarity" for row in mappings):
        limitations.append("some mappings rely on weak filename signals")
    if not tests:
        limitations.append("no test files discovered")
        incomplete = True
    mapped_sources = {row.source for row in mappings if row.confidence in {"confirmed", "static", "syntactic"}}
    owned_sources = {change.path for change in changes if change.task_owned and "source" in change.categories}
    unmapped = owned_sources - mapped_sources
    if unmapped:
        incomplete = True
        limitations.append("one or more changed sources have no confident test mapping")
    requires_runtime = bool(owned_sources or set(risk_signals).intersection({
        "authentication_or_authorization", "database_schema", "dependency_upgrade", "shared_infrastructure",
    }))
    # A broad change with sparse direct evidence needs independent regression scope.
    # A well-mapped component can use its individual required tests in any grouping.
    needs_regression_scope = requires_runtime and (
        incomplete or "dependency_upgrade" in risk_signals
        or risk_level in {"broad", "comprehensive"} and len(mandatory) < 2
    )
    if needs_regression_scope:
        mandatory = tuple(dict.fromkeys([*mandatory, *tests]))
    unresolved_requirement = requires_runtime and not mandatory and not frameworks.unsupported
    escalation = recommend_escalation(
        risk_level=risk_level, incomplete=incomplete, selected=selected, mandatory=mandatory,
        last_failed=failed_verification, last_passed_targeted=last_passed_targeted,
        unsupported=frameworks.unsupported, stale=stale,
    )
    commands = _command_for_tests(frameworks, selected)
    if escalation in {"broad", "comprehensive"} or ablation == "full" and risk_level in {"broad", "comprehensive"}:
        commands = tuple(dict.fromkeys([*commands, *_broader_commands(frameworks, risk_level if escalation == "none" else escalation)]))
    recommendation = VerificationRecommendation(
        policy=POLICY, risk_level=risk_level, risk_signals=risk_signals, selected_tests=selected,
        selected_commands=commands, mappings=mappings, mandatory_tests=mandatory,
        incomplete_coverage=incomplete, coverage_limitations=tuple(dict.fromkeys(limitations)),
        escalation=escalation, recommendation="", frameworks=frameworks, changes=changes,
        dependencies=dependencies, overhead_ms=0.0, ranking=ranking,
        requires_runtime=requires_runtime, unresolved_requirement=unresolved_requirement,
    )
    hint = compact_recommendation(recommendation)
    overhead = (time.perf_counter() - started) * 1000
    return VerificationRecommendation(
        **{**recommendation.__dict__, "recommendation": hint, "overhead_ms": round(overhead, 3)},
    )


def vitest_verification_requests(root: Path, missing: Sequence[str]) -> list[dict[str, Any]]:
    """Describe whole-file checks using the nearest package, without running scripts."""
    from mana_agent.coding.verification_evidence import is_vitest_file, test_report_selects_files

    packages = defaultdict(list)
    for name in missing:
        path = PurePosixPath(name)
        if not is_vitest_file(name) or path.is_absolute() or ".." in path.parts:
            continue
        for directory in path.parents:
            manifest = root / directory / "package.json"
            if manifest.is_file():
                if manifest.resolve() == manifest:
                    packages[directory].append(path)
                break

    requests = []
    for directory, files in packages.items():
        package = root / directory
        try:
            manifest = json.loads(_read_text(package / "package.json"))
        except ValueError:
            continue
        if not isinstance(manifest, dict):
            continue
        scripts = manifest.get("scripts")
        test_script = str(scripts.get("test", "")) if isinstance(scripts, dict) else ""
        dependencies = (manifest.get("dependencies"), manifest.get("devDependencies"))
        if not any(isinstance(deps, dict) and "vitest" in deps for deps in dependencies) and not re.search(
                r"\bvitest\b", test_script):
            continue
        pnpm = any((root / parent / "pnpm-lock.yaml").is_file() for parent in (directory, *directory.parents))
        runner = ["pnpm", "exec", "vitest", "run"] if pnpm else ["npx", "vitest", "run"]
        # Only suggest a declared, literal prerequisite. Never forward shell text.
        build = re.fullmatch(r"(pnpm|npm)\s+(?:run\s+)?build\s*&&\s*vitest\s+run", test_script.strip())
        for start in range(0, len(files), _SELECTED_LIMIT):
            group = files[start:start + _SELECTED_LIMIT]
            argv = [*runner, *(path.relative_to(directory).as_posix() for path in group)]
            cwd = directory.as_posix()
            if test_report_selects_files(argv, cwd, "vitest", [str(path) for path in group]):
                request = {"cwd": cwd, "argv": argv}
                if build and scripts.get("build"):
                    request["setup_argv"] = [[build[1], "build"] if build[1] == "pnpm" else ["npm", "run", "build"]]
                requests.append(request)
    return requests


def _execution(receipt: Mapping[str, Any]) -> dict[str, Any]:
    """Summarize host-observed identities. Covered paths require bound inputs."""
    from mana_agent.coding.verification_evidence import test_report_selects_files

    report = receipt.get("test_execution") or {}
    files = report.get("files") or {}
    ran = {"passed", "failed", "xpassed"}
    passed = sorted(path for path, counts in files.items() if counts.keys() == {"passed"})
    failed = sorted(path for path, counts in files.items() if counts.keys() & {"failed", "error", "xpassed"})
    skipped = sorted(path for path, counts in files.items() if counts.keys() & {"skipped", "xfailed", "todo"})
    bound = (receipt.get("input_versions") or {}) | (receipt.get("source_versions") or {})
    exit_code = receipt.get("exit_code")
    command_finished = ((exit_code == 0 and receipt.get("passed") is True
                         or exit_code == 1 and bool(failed)) and receipt.get("verification_available") is not False
                        and receipt.get("purpose", "acceptance") == "acceptance"
                        and receipt.get("expected", "pass") == "pass")
    complete = report.get("complete_files") or ()
    verified = []
    if command_finished and test_report_selects_files(
            receipt.get("argv") or (), receipt.get("cwd", "."), report.get("framework") or "", complete):
        verified = sorted(path for path in set(passed) & set(complete)
                          if bound.get(path) not in {None, "missing", "unavailable"})
    return {"selected_tests": report.get("selected_tests") or [],
            "executed_tests": sorted(path for path, counts in files.items() if counts.keys() & ran),
            "passed_tests": sorted(path for path, counts in files.items() if counts.get("passed")),
            "failed_tests": failed, "skipped_tests": skipped, "verified_scope": verified}


def _is_current(receipt: Mapping[str, Any], versions: Mapping[str, str] | None) -> bool:
    if receipt.get("freshness") == "stale" or receipt.get("outcome_classification") == "stale":
        return False
    if versions is None:
        return True
    bound = (receipt.get("source_versions") or {}) | (receipt.get("input_versions") or {})
    return all(versions.get(path) == digest for path, digest in bound.items())


def receipt_covers_tests(
    receipt: Mapping[str, Any], tests: Sequence[str], *, source_versions: Mapping[str, str] | None = None,
) -> bool:
    return (_is_current(receipt, source_versions)
            and set(tests).issubset(_execution(receipt)["verified_scope"]))


def verification_assessment(
    receipts: Sequence[Mapping[str, Any]],
    recommendation: VerificationRecommendation | Mapping[str, Any] | None,
    *,
    source_versions: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    from mana_agent.coding.models import ISOLATED_CHECK_TOOL
    from mana_agent.coding.verification_evidence import check_identity, qualifies_for_completion, test_command_framework

    scope = recommendation.as_dict() if isinstance(recommendation, VerificationRecommendation) else recommendation or {}
    required = set(scope.get("mandatory_tests") or ())
    recommended = set(scope.get("recommended_tests") or scope.get("selected_tests") or ())
    mapped_sources: dict[str, set[str]] = defaultdict(set)
    for mapping in scope.get("mappings", ()):
        if mapping["confidence"] in {"confirmed", "static", "syntactic"}:
            mapped_sources[mapping["test"]].add(mapping["source"])
    # Broad regression requirements also exercise current task-owned inputs.
    changed_sources = {change["path"] for change in scope.get("changes", ()) if change["task_owned"]}
    observed = {key: set() for key in ("selected_tests", "executed_tests", "passed_tests", "failed_tests", "skipped_tests")}
    covered = set()
    unresolved_failure = set()
    passing_checks: dict[tuple, bool] = {}
    qualifying_bounds: set[str] = set()
    stale = unavailable = failed = False
    for row in receipts:
        if "tool" in row and row["tool"] != ISOLATED_CHECK_TOOL:
            continue
        receipt = row.get("result", row)
        if not isinstance(receipt, Mapping) or not receipt.get("argv"):
            continue
        if not _is_current(receipt, source_versions):
            stale = True
            continue
        if receipt.get("purpose", "acceptance") != "acceptance" or receipt.get("expected", "pass") != "pass":
            continue
        execution = _execution(receipt)
        for key, paths in observed.items():
            paths.update(execution[key])
        bound_sources = set(receipt.get("source_versions") or ()) | set(receipt.get("input_versions") or ())
        failed_scope = set(execution["failed_tests"]) | set(execution["skipped_tests"])
        covered.difference_update(failed_scope)
        unresolved_failure.update(failed_scope & required)
        for path in execution["verified_scope"]:
            relevant_sources = mapped_sources.get(path) or (changed_sources if path in required else set())
            if relevant_sources <= bound_sources:
                covered.add(path)
                unresolved_failure.discard(path)
        # Recognized test runners with missing outcomes have unknown coverage.
        # Preserve project-specific acceptance commands for tasks without named tests.
        reported = not test_command_framework(receipt["argv"]) or bool(execution["verified_scope"])
        qualifies = (
            reported and qualifies_for_completion(receipt, require_runtime=bool(scope.get("requires_runtime")))
        )
        passing_checks[check_identity(receipt)] = qualifies and changed_sources <= bound_sources
        if qualifies:
            qualifying_bounds.update(bound_sources)
        unavailable |= receipt.get("verification_available") is False or receipt.get("exit_code") in {None, 126, 127}
        failed |= receipt.get("passed") is False
    any_pass = any(passing_checks.values()) or (
        bool(qualifying_bounds) and changed_sources <= qualifying_bounds
    )
    missing = required - covered
    unresolved = bool(scope.get("unresolved_requirement"))
    sufficient = not unresolved and (not missing if required else any_pass)
    if sufficient:
        outcome = "partially_verified" if scope.get("incomplete_coverage") else "verified"
        reason = "Current evidence covers required verification."
    elif unavailable or unresolved:
        outcome, reason = "blocked", "Required runtime verification could not be established."
    elif stale and not (any_pass or covered or observed["executed_tests"]):
        outcome, reason = "stale", "Verification inputs changed. Obtain current evidence for the required scope."
    elif unresolved_failure & observed["failed_tests"] or failed and not any_pass and not covered:
        outcome, reason = "failed", "A required check failed or lacks a passing receipt."
    elif observed["executed_tests"] or missing or any_pass:
        outcome, reason = "partially_verified", "Mandatory verification is missing current passing coverage."
    else:
        outcome, reason = "not_executed", "No current qualifying acceptance receipt."
    return {"sufficient": sufficient, "outcome_classification": outcome, "sufficiency_reason": reason,
            "recommended_tests": sorted(recommended), "required_tests": sorted(required),
            **{key: sorted(paths) for key, paths in observed.items()},
            "verified_scope": sorted(covered), "unverified_scope": sorted((required | recommended) - covered),
            "missing_required_scope": sorted(missing)}


def assess_sufficiency(
    receipts: Sequence[Mapping[str, Any]],
    recommendation: VerificationRecommendation | Mapping[str, Any] | None,
    *,
    source_versions: Mapping[str, str] | None = None,
) -> tuple[bool, str, str]:
    assessment = verification_assessment(receipts, recommendation, source_versions=source_versions)
    return assessment["sufficient"], assessment["outcome_classification"], assessment["sufficiency_reason"]


def retain_unaffected_receipts(
    receipts: Sequence[Mapping[str, Any]],
    changed_paths: Iterable[str],
    affected_paths: Iterable[str] = (),
) -> list[dict[str, Any]]:
    affected = {_posix(path) for path in (*changed_paths, *affected_paths) if path}
    kept = []
    for row in receipts:
        result = row.get("result") if isinstance(row.get("result"), dict) else row
        bound = set()
        if isinstance(result, dict):
            bound.update(_posix(path) for path in (result.get("bound_scope") or ()))
            bound.update(_posix(path) for path in (result.get("source_versions") or {}))
            bound.update(_posix(path) for path in (result.get("input_versions") or {}))
        if not bound:
            continue
        if bound & affected:
            continue
        kept.append(dict(row))
    return kept


def classify_diagnostic_cause(diagnostic: Mapping[str, Any]) -> str:
    category = str(diagnostic.get("category") or "")
    message = str(diagnostic.get("message") or "")
    if category in {"prerequisite", "setup"} or re.search(r"timed? ?out|command not found|no module named", message, re.I):
        return "environmental_blocker"
    if diagnostic.get("path") and diagnostic.get("line") and (diagnostic.get("test") or diagnostic.get("symbol")):
        return "supported_hypothesis"
    if diagnostic.get("path") and diagnostic.get("test"):
        return "supported_hypothesis"
    return "unresolved"


def enrich_diagnostics(diagnostics: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    primary_seen = set()
    for index, diagnostic in enumerate(diagnostics):
        row = dict(diagnostic)
        identity = (row.get("path"), row.get("test"), row.get("category"))
        cascading = identity in primary_seen and index > 0
        if not cascading:
            primary_seen.add(identity)
        expected = actual = ""
        notes = str(row.get("notes") or row.get("message") or "")
        match = re.search(r"expected[:\s]+(.+?)(?:,|\n|$)\s*(?:received|actual|got)[:\s]+(.+)", notes, re.I)
        if match:
            expected, actual = match.group(1).strip()[:120], match.group(2).strip()[:120]
        row.update({
            "cause": classify_diagnostic_cause(row),
            "role": "cascading" if cascading else "primary",
            "expected": expected,
            "actual": actual,
            "symbol": row.get("symbol") or "",
        })
        rows.append(row)
    return rows


def group_diagnostics(diagnostics: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[str, dict[str, Any]] = {}
    for row in enrich_diagnostics(diagnostics):
        identity = str(row.get("id") or "")
        if identity not in groups:
            groups[identity] = {**row, "count": 1}
        else:
            groups[identity]["count"] += 1
    return list(groups.values())


def mutations_from_receipts(receipts: Mapping[str, str] | Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    if isinstance(receipts, Mapping):
        return [{"path": path, "after_sha256": digest, "before_sha256": "", "status": "modified"}
                for path, digest in receipts.items()]
    return [dict(row) for row in receipts]
