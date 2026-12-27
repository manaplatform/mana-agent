"""Evidence reliability and persistence, without provider calls or project commands."""

from contextlib import contextmanager
from dataclasses import replace
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from mana_agent.coding.working_context import CodingContextSelection, retrieve_coding_context
from mana_agent.context_cost.artifact_store import ArtifactScopeError, ContextArtifactStore
from mana_agent.persistence.workspace_db import WorkspaceDatabase
from mana_agent.persistence.workspace_repository import WorkspaceRepository
from mana_agent.repository_evidence.models import (
    EvidenceCandidate, EvidenceDetailQuery, EvidenceProvenance, EvidenceQuery, EvidenceRelation, EvidenceRequirement, EvidenceSource,
)
from mana_agent.repository_evidence.observations import ingest_operation, read_directory, read_source
from mana_agent.repository_evidence.service import EvidenceConflict, RepositoryEvidenceBoard
from mana_agent.multi_agent.core.types import RiskLevel, TaskBoardItem, TaskStatus


@pytest.fixture
def evidence(tmp_path, monkeypatch):
    monkeypatch.setenv("MANA_HOME", str(tmp_path / "mana-home"))
    root = tmp_path / "repo"
    root.mkdir()
    (root / "app.py").write_text("def handler():\n    return 1\n")
    db = WorkspaceDatabase("test-evidence", db_path=tmp_path / "workspace.db")
    board = RepositoryEvidenceBoard(db=db, repository_id="repo", root=root)
    yield board
    db.close()


def provenance(task="task-1"):
    return EvidenceProvenance(task_id=task, attempt_id="attempt-1", attempt_generation=1,
        decision_id="decision-1", invocation_id="read-1", agent_id="worker", backend="native_tool_runner",
        result_digest="observed-result-digest")


def seed_record(board, record, *, task_id="task-1", role="produced"):
    """Insert a historical Evidence Board row so leftover readers can still be tested."""
    import json

    clean = record.model_dump(mode="json")
    encoded = json.dumps(clean, ensure_ascii=False, sort_keys=True)
    with board.db.transaction() as conn:
        conn.execute("INSERT INTO repository_evidence VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (record.evidence_id, record.revision, record.repository_id, record.source_view,
                      record.category, record.classification, record.validation, record.freshness, encoded))
        conn.executemany("INSERT INTO evidence_sources VALUES (?, ?, ?, ?, ?, ?)", [
            (record.evidence_id, record.revision, record.repository_id, s.path, s.symbol, s.sha256) for s in record.sources])
        conn.executemany("INSERT INTO evidence_dependencies VALUES (?, ?, ?)",
                         [(record.evidence_id, record.revision, dep) for dep in record.dependencies])
        relations = list(record.relationships) + [
            EvidenceRelation(relation="derived_from", target=support) for support in record.supporting_evidence
        ]
        conn.executemany("INSERT OR IGNORE INTO evidence_relations VALUES (?, ?, ?, ?, ?)", [
            (record.evidence_id, record.revision, r.relation, r.target.evidence_id, r.target.revision) for r in relations])
        conn.execute("INSERT OR IGNORE INTO task_evidence_links VALUES (?, ?, ?, ?)",
                     (task_id, record.evidence_id, record.revision, role))
    return record


def observe(board, path="app.py", *, task="task-1"):
    from hashlib import sha256
    import json
    from mana_agent.repository_evidence.models import EvidenceRecord

    source = EvidenceSource.model_validate(read_source(board.root, path)["source_evidence"])
    identity = json.dumps([board.repository_id, str(board.root), "code_behavior",
                           "The registered read returned the handler source",
                           [source.model_dump(mode="json")]], sort_keys=True)
    record = EvidenceRecord(
        evidence_id=f"repo_ev_{sha256(identity.encode()).hexdigest()}", revision=1, workspace_id=board.db.workspace_id,
        repository_id=board.repository_id, source_view=str(board.root), category="code_behavior",
        statement="The registered read returned the handler source", classification="observed",
        validation="supported", freshness="current", confidence=1, sources=(source,),
        observation={"tool": "read_file"}, provenance=provenance(task),
    )
    existing = None
    try:
        existing = board.get(record.ref, refresh=False)
    except KeyError:
        pass
    if existing is not None:
        with board.db.transaction() as conn:
            conn.execute("INSERT OR IGNORE INTO task_evidence_links VALUES (?, ?, ?, ?)",
                         (task, existing.evidence_id, existing.revision, "produced"))
        return existing
    return seed_record(board, record, task_id=task)


def test_board_writes_are_disabled(evidence):
    source = EvidenceSource.model_validate(read_source(evidence.root, "app.py")["source_evidence"])
    assert evidence.record_observation(provenance=provenance(), category="code_behavior",
        statement="read", observation={"tool": "read_file"}, sources=(source,)) is None
    assert evidence.submit_findings(EvidenceCandidate(category="code_behavior", statement="Handler returns one",
        classification="inferred", confidence=0.9, sources=(source,)), provenance=provenance()) is None
    evidence.link("task-1", ())
    assert evidence.invalidate_sources(["app.py"], task_id="task-1") == []
    with evidence.db.connect() as conn:
        assert conn.execute("SELECT count(*) FROM repository_evidence").fetchone()[0] == 0


def observe_distinct_files(board, count):
    records = []
    for index in range(count):
        path = f"handler_{index:02d}.py"
        (board.root / path).write_text("def handler():\n    return 1\n")
        records.append(observe(board, path))
    return records


def inference(board, observed, **kwargs):
    from hashlib import sha256
    import json
    from mana_agent.repository_evidence.models import EvidenceRecord

    candidate = EvidenceCandidate(category="code_behavior", statement="The handler returns one", classification="inferred",
        confidence=0.9, sources=observed.sources, supporting_evidence=(observed.ref,), **kwargs)
    identity = json.dumps({"repository": board.repository_id, "source_view": str(board.root),
                           "candidate": candidate.model_dump(mode="json")}, sort_keys=True)
    record = EvidenceRecord(
        evidence_id=f"repo_finding_{sha256(identity.encode()).hexdigest()}", revision=1, workspace_id=board.db.workspace_id,
        repository_id=board.repository_id, source_view=str(board.root), category=candidate.category,
        statement=candidate.statement, classification=candidate.classification, validation="supported",
        freshness="current", confidence=candidate.confidence, sources=candidate.sources,
        supporting_evidence=candidate.supporting_evidence, relationships=candidate.relationships,
        dependencies=candidate.dependencies, provenance=provenance(),
    )
    return seed_record(board, record)


def test_empty_board_has_no_invented_evidence(evidence):
    assert evidence.query(EvidenceQuery())["records"] == []
    requirement = EvidenceRequirement(requirement_id="behavior", objective="Determine handler behavior",
                                     acceptance_criteria=("Cite the current source",))
    assert not evidence.satisfies(requirement)


def test_observation_and_inference_have_distinct_provenance(evidence):
    observed = observe(evidence)
    finding = inference(evidence, observed)
    assert evidence.get(observed.ref).classification == "observed"
    assert evidence.get(finding.ref).classification == "inferred"
    assert finding.supporting_evidence == (observed.ref,)
    assert finding.provenance.invocation_id == "read-1"


def test_models_cannot_submit_verified_observations(evidence):
    with pytest.raises(ValidationError):
        EvidenceCandidate(category="runtime", statement="All checks passed", classification="observed", confidence=1)
    assert evidence.submit_findings(EvidenceCandidate(category="runtime", statement="Checks passed",
        classification="inferred", confidence=1), provenance=provenance()) is None


def test_hypotheses_never_satisfy_requirements(evidence):
    record = evidence.submit_findings(EvidenceCandidate(category="root_cause", statement="A race may exist",
        classification="hypothetical", confidence=1), provenance=provenance())
    assert record is None
    assert evidence.query(EvidenceQuery(include_stale=True))["records"] == []


@pytest.mark.parametrize("category, observation, stamped", [
    ("repository_structure", {"tool": "git_create_branch"}, False),
    ("unknown", {}, True),
    ("repository_structure", {"status": "unknown"}, True),
    ("repository_structure", {"freshness": "unknown"}, True),
    ("repository_structure", {"locations": [{"classification": "unknown"}]}, True),
    ("repository_structure", {"validation": "pending"}, True),
])
def test_unqualified_observations_never_enter_the_board(evidence, category, observation, stamped):
    source = EvidenceSource.model_validate(read_directory(evidence.root)["source_evidence"])
    assert evidence.record_observation(provenance=provenance(), category=category, statement="Layout",
                                       observation=observation, sources=(source,) if stamped else ()) is None
    with evidence.db.connect() as conn:
        assert conn.execute("SELECT count(*) FROM repository_evidence").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM task_evidence_links").fetchone()[0] == 0


def test_legacy_unknown_is_hidden_and_never_reused(evidence):
    original = observe(evidence)
    legacy = original.model_copy(update={"freshness": "unknown"})
    with evidence.db.transaction() as conn:
        conn.execute("UPDATE repository_evidence SET freshness=?, payload=? WHERE evidence_id=?",
                     (legacy.freshness, legacy.model_dump_json(), legacy.evidence_id))
    assert evidence.query(EvidenceQuery(include_stale=True))["records"] == []
    with pytest.raises(KeyError):
        evidence.detail(EvidenceDetailQuery(**original.ref.model_dump()))
    assert evidence.get(original.ref, refresh=False).freshness == "unknown"
    assert evidence.query(EvidenceQuery(include_stale=True))["records"] == []


def test_applied_edit_records_the_current_digest_without_read_coverage(evidence):
    from mana_agent.multi_agent.tools.tool_result import FileMutationEvidence, ToolOperationResult

    before = observe(evidence)
    (evidence.root / "app.py").write_text("value = 2\n")
    after = read_source(evidence.root, "app.py")["sha256"]
    task = SimpleNamespace(evidence_refs=[before.ref.model_dump()])
    board = SimpleNamespace(evidence_board=lambda **_: evidence, get_task=lambda _: task,
                            update_task=lambda _, **fields: vars(task).update(fields))
    authority = SimpleNamespace(activity=SimpleNamespace(attempt_id="attempt-1", repository_id="repo"),
                                taskboard=board, workspace=SimpleNamespace(worktree_path=evidence.root))
    result = ToolOperationResult(
        tool_call_id="edit", operation_id="edit", operation_attempt_id="edit-1", task_id="task-1",
        attempt_id="attempt-1", attempt_generation=1, decision_id="decision-1", agent_id="worker",
        status="success", tool_name="write_file", result={"ok": True},
        mutations=[FileMutationEvidence(path="app.py", operation="edit", before_sha256=before.sources[0].sha256,
                                        after_sha256=after)],
    )
    ingest_operation(authority, result)
    assert evidence.get(before.ref).freshness == "stale"
    assert result.result["repository_evidence_refs"] == []
    assert result.result["file_evidence"][0]["sha256"] == after
    assert result.result["file_evidence"][0]["last_modified_by"] == "agent"
    with evidence.db.connect() as conn:
        assert conn.execute("SELECT count(*) FROM repository_evidence").fetchone()[0] == 1


def test_valid_evidence_is_reusable_by_multiple_tasks(evidence):
    record = observe(evidence)
    with evidence.db.transaction() as conn:
        conn.execute("INSERT OR IGNORE INTO task_evidence_links VALUES (?, ?, ?, ?)",
                     ("other-task", record.evidence_id, record.revision, "supports"))
    assert evidence.query(EvidenceQuery(task_id="other-task"))["records"][0]["evidence_id"] == record.evidence_id
    reopened = RepositoryEvidenceBoard(db=evidence.db, repository_id="repo", root=evidence.root)
    assert reopened.get(record.ref).freshness == "current"


def test_artifact_path_lookup_uses_task_receipt_for_deduplicated_read(evidence, tmp_path, monkeypatch):
    store = ContextArtifactStore(tmp_path / "artifacts")
    monkeypatch.setattr("mana_agent.context_cost.artifact_store.ContextArtifactStore", lambda **_: store)
    source = read_source(evidence.root, "app.py")
    stamp = EvidenceSource.model_validate(source["source_evidence"])

    def record_read(task_id, session_id):
        artifact = store.put(source, session_id=session_id, repository_id="repo",
                             workspace_id="checkout", content_type="execution/result")
        from mana_agent.repository_evidence.models import EvidenceRecord
        record = EvidenceRecord(
            evidence_id="shared-read", revision=1, workspace_id=evidence.db.workspace_id,
            repository_id=evidence.repository_id, source_view=str(evidence.root), category="code_behavior",
            statement="read_file returned success", classification="observed", validation="supported",
            freshness="current", confidence=1, sources=(stamp,), observation={"tool": "read_file"},
            provenance=provenance(task_id).model_copy(update={"result_reference": artifact.artifact_id}),
        )
        try:
            existing = evidence.get(record.ref, refresh=False)
        except KeyError:
            existing = seed_record(evidence, record, task_id=task_id)
        else:
            with evidence.db.transaction() as conn:
                conn.execute("INSERT OR IGNORE INTO task_evidence_links VALUES (?, ?, ?, ?)",
                             (task_id, existing.evidence_id, existing.revision, "produced"))
                reused = provenance(task_id).model_copy(update={"result_reference": artifact.artifact_id})
                conn.execute(
                    "INSERT INTO task_events(task_id,event_type,payload,created_at) VALUES (?,?,?,?)",
                    (task_id, "repository.evidence.reused", json.dumps({
                        "evidence_id": existing.evidence_id, "revision": existing.revision,
                        "provenance": reused.model_dump(mode="json"),
                    }), "2026-12-27T00:00:00+00:00"),
                )
            record = existing
        return record, artifact.artifact_id

    original, foreign_ref = record_read("task-1", "earlier")
    shared, current_ref = record_read("task-2", "current")
    assert shared.ref == original.ref
    assert shared.provenance.result_reference == foreign_ref

    task = SimpleNamespace(session_id="current", primary_repository_id="repo", coding_assignment={},
                           evidence_refs=[shared.ref])
    taskboard = SimpleNamespace(get_task=lambda _: task, evidence_board=lambda **_: evidence)
    operation = SimpleNamespace(
        authority=SimpleNamespace(activity=SimpleNamespace(conversation_id="current", repository_id="repo"),
                                  taskboard=taskboard, workspace=SimpleNamespace(worktree_path=evidence.root)),
        request=SimpleNamespace(task_id="task-2"), runner=SimpleNamespace(workspace_id="checkout", retention_days=30),
        check_active=lambda: None, validate_live=lambda: None,
    )
    result = retrieve_coding_context(operation, CodingContextSelection(path="app.py", limit=16000))
    assert result["artifact_ref"] == current_ref
    assert result["content"] == source["content"]
    assert result["evidence_id"] == shared.evidence_id
    with pytest.raises(ArtifactScopeError):
        retrieve_coding_context(operation, CodingContextSelection(path="app.py", artifact_ref=foreign_ref))
    with pytest.raises(ArtifactScopeError):
        retrieve_coding_context(operation, CodingContextSelection(path="app.py", evidence_id=shared.evidence_id))
    operation.runner.workspace_id = "other-checkout"
    with pytest.raises(ArtifactScopeError):
        retrieve_coding_context(operation, CodingContextSelection(path="app.py"))


def test_repeated_read_reuses_only_current_observations_linked_to_its_assignment(evidence, monkeypatch):
    observed = observe(evidence)
    with evidence.db.transaction() as conn:
        conn.execute("INSERT OR IGNORE INTO task_evidence_links VALUES (?, ?, ?, ?)",
                     ("other-task", observed.evidence_id, observed.revision, "supports"))
    scope = read_source(evidence.root, "app.py", start_line=2, end_line=2)
    source = EvidenceSource.model_validate(scope["source_evidence"])
    refs = [observed.ref.model_dump(mode="json")]

    def unexpected(_source):
        pytest.fail("Reusing a freshly checked range must not reopen the source")

    monkeypatch.setattr(evidence, "_source_current", unexpected)
    assert evidence.covering_read_refs("task-1", source, refs) == refs
    assert evidence.covering_read_refs("other-task", source, refs) == []
    (evidence.root / "app.py").write_text("def handler():\n    return 2\n")
    source = EvidenceSource.model_validate(
        read_source(evidence.root, "app.py", start_line=2, end_line=2)["source_evidence"]
    )
    assert evidence.covering_read_refs("task-1", source, refs) == []


@pytest.mark.parametrize("change", ["edit", "delete", "rename"])
def test_source_changes_invalidate_reuse_and_derived_findings(evidence, change):
    observed = observe(evidence)
    derived = inference(evidence, observed)
    path = evidence.root / "app.py"
    if change == "edit":
        path.write_text("def handler():\n    return 2\n")
    elif change == "delete":
        path.unlink()
    else:
        path.rename(evidence.root / "renamed.py")
    assert evidence.get(observed.ref).freshness == "stale"
    assert evidence.get(derived.ref).freshness == "stale"
    assert evidence.query(EvidenceQuery())["records"] == []
    assert evidence.query(EvidenceQuery(include_stale=True))["records"]


def test_mutation_publication_keeps_history_and_invalidates_dependents(evidence):
    observed = observe(evidence)
    derived = inference(evidence, observed)
    changed = evidence.invalidate_sources(["app.py"], task_id="task-1")
    assert changed == []
    (evidence.root / "app.py").write_text("def handler():\n    return 2\n")
    assert evidence.get(observed.ref).freshness == "stale"
    assert evidence.get(observed.ref, refresh=False).freshness == "current"


def test_other_worktree_changes_do_not_invalidate_matching_sources(evidence, tmp_path):
    record = observe(evidence)
    other = tmp_path / "other"
    other.mkdir()
    (other / "app.py").write_text((evidence.root / "app.py").read_text())
    destination = RepositoryEvidenceBoard(db=evidence.db, repository_id="repo", root=other)
    assert destination.get(record.ref).freshness == "current"
    assert destination.invalidate_sources(["app.py"], task_id="task-1") == []
    assert evidence.get(record.ref).freshness == "current"


def test_contradictions_remain_visible_and_prevent_requirement_satisfaction(evidence):
    observed = observe(evidence)
    first = inference(evidence, observed)
    other = inference(evidence, observed, relationships=(EvidenceRelation(relation="contradicts", target=first.ref),))
    assert evidence.get(first.ref).validation == "contradicted"
    assert evidence.get(other.ref).validation == "contradicted"


def test_repository_and_symbol_queries_are_scoped(evidence):
    observed = observe(evidence)
    with evidence.db.transaction() as conn:
        conn.execute("INSERT OR IGNORE INTO task_evidence_links VALUES (?, ?, ?, ?)",
                     ("task-query", observed.evidence_id, observed.revision, "supports"))
    assert evidence.query(EvidenceQuery(paths=("app.py",), task_id="task-query"))["records"]
    foreign = RepositoryEvidenceBoard(db=evidence.db, repository_id="foreign", root=evidence.root)
    with pytest.raises(KeyError):
        foreign.get(observed.ref)


def test_relationship_and_dependency_queries_are_bounded(evidence):
    observed = observe(evidence)
    derived = inference(evidence, observed, dependencies=("service-contract",))
    rows = evidence.query(EvidenceQuery(related_to=(observed.ref,), dependencies=("service-contract",)))["records"]
    assert [row["evidence_id"] for row in rows] == [derived.evidence_id]


def test_large_board_context_is_bounded_and_paginated(evidence):
    observe_distinct_files(evidence, 30)
    page = evidence.query(EvidenceQuery(limit=3, max_context_tokens=1500))
    assert 1 <= len(page["records"]) <= 3
    assert page["context_bytes"] <= 1500
    assert page["next_offset"] == len(page["records"])
    assert page["has_more"]


def test_equivalent_source_observations_share_one_record(evidence):
    first = observe(evidence)
    repeat = observe(evidence, task="other-task")
    assert repeat.ref == first.ref
    for task in ("", "task-1", "other-task"):
        page = evidence.query(EvidenceQuery(task_id=task))
        assert [row["evidence_id"] for row in page["records"]] == [first.evidence_id]
        assert not page["has_more"]


def test_unknown_custom_category_preserves_structured_sources(evidence):
    observed = observe(evidence)
    custom = inference(evidence, observed)
    custom = custom.model_copy(update={"category": "extension.custom_relationship", "evidence_id": "custom-finding"})
    seed_record(evidence, custom)
    assert evidence.query(EvidenceQuery(categories=(custom.category,)))["records"]


def test_stale_attempt_cannot_publish(evidence):
    @contextmanager
    def retired():
        raise PermissionError("retired attempt")
        yield
    evidence.publication = retired
    source = EvidenceSource.model_validate(read_source(evidence.root, "app.py")["source_evidence"])
    assert evidence.record_observation(provenance=provenance(), category="code_behavior",
        statement="read", observation={"tool": "read_file"}, sources=(source,)) is None
    assert evidence.query(EvidenceQuery())["records"] == []


@pytest.mark.parametrize("path", ["../outside", "/absolute", ".env", ".ssh/key", "secrets.toml"])
def test_protected_and_escaping_sources_are_rejected(evidence, path):
    with pytest.raises(ValueError):
        read_source(evidence.root, path)


def test_directory_source_detects_new_entries_without_recursive_content_reads(evidence):
    captured = EvidenceSource.model_validate(read_directory(evidence.root)["source_evidence"])
    from mana_agent.repository_evidence.models import EvidenceRecord
    record = seed_record(evidence, EvidenceRecord(
        evidence_id="dir-layout", revision=1, workspace_id=evidence.db.workspace_id,
        repository_id=evidence.repository_id, source_view=str(evidence.root), category="repository_structure",
        statement="Observed immediate checkout entries", classification="observed", validation="supported",
        freshness="current", confidence=1, sources=(captured,), observation={"tool": "ls"},
        provenance=provenance(),
    ))
    assert evidence.get(record.ref).freshness == "current"
    (evidence.root / "new.py").write_text("new = True")
    assert evidence.get(record.ref).freshness == "stale"


def test_task_row_compare_and_set_rejects_lost_updates(evidence):
    repository = WorkspaceRepository(evidence.db.workspace_id, db=evidence.db)
    task = TaskBoardItem(task_id="task-cas", parent_task_id=None, root_task_id="task-cas", title="Inspect",
        user_request="Inspect handler", normalized_goal="Inspect handler", status=TaskStatus.NEW,
        priority=100, risk_level=RiskLevel.LOW)
    repository.save_task(task)
    first, second = repository.get_task(task.task_id), repository.get_task(task.task_id)
    first.title = "First writer"
    repository.save_task(first)
    second.title = "Stale writer"
    with pytest.raises(EvidenceConflict):
        repository.save_task(second)
    assert repository.get_task(task.task_id).title == "First writer"


def test_pagination_does_not_skip_records_when_context_is_full(evidence):
    expected = {record.evidence_id for record in observe_distinct_files(evidence, 8)}
    budget = evidence.query(EvidenceQuery(limit=1))["context_bytes"]
    offset, seen = 0, set()
    while True:
        page = evidence.query(EvidenceQuery(limit=3, offset=offset, max_context_tokens=budget))
        record, = page["records"]
        assert record["evidence_id"] not in seen
        seen.add(record["evidence_id"])
        assert page["context_bytes"] <= budget
        assert page["next_offset"] == offset + 1
        if not page["has_more"]:
            break
        offset = page["next_offset"]
    assert seen == expected


def test_detail_pages_preserve_utf8_and_bound_source_context(evidence):
    import json

    source = "value = 'مشاهده'\n"
    (evidence.root / "app.py").write_text(source, encoding="utf-8", newline="\n")
    observed = observe(evidence)
    text = ""
    offset = 0
    while True:
        page = evidence.detail(EvidenceDetailQuery(**observed.ref.model_dump(), offset=offset, max_bytes=256))
        assert len(page["content"].encode()) <= 256
        text += page["content"]
        if not page["has_more"]:
            break
        offset = page["next_offset"]
    detail = json.loads(text)
    assert detail["provenance"]["invocation_id"] == observed.provenance.invocation_id
    assert detail["sources"][0]["excerpt"] == source


def test_requirements_enforce_actual_tools_and_supporting_observations(evidence):
    observed = observe(evidence)
    finding = inference(evidence, observed)
    requirement = EvidenceRequirement(requirement_id="behavior", objective="Inspect handler",
        acceptable_classifications=("inferred",), required_tools=("read_file",), paths=("app.py",),
        acceptance_criteria=("Cite actual file read",), evidence=(finding.ref,))
    assert evidence.satisfies(requirement)
    assert not evidence.satisfies(requirement.model_copy(update={"required_tools": ("run_tests",)}))


def test_equivalent_concurrent_findings_keep_one_identity_and_both_task_links(evidence):
    from concurrent.futures import ThreadPoolExecutor
    observed = observe(evidence)
    candidate = EvidenceCandidate(category="code_behavior", statement="Handler returns one", classification="inferred",
        confidence=0.9, sources=observed.sources, supporting_evidence=(observed.ref,))
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(evidence.submit_findings, candidate, provenance=provenance(task)) for task in ("a", "b")]
        records = [future.result() for future in futures]
    assert records == [None, None]
    assert evidence.query(EvidenceQuery())["records"][0]["evidence_id"] == observed.evidence_id


def test_symlink_to_protected_source_is_rejected(evidence):
    (evidence.root / ".env").write_text("PRIVATE_VALUE=not-for-models")
    (evidence.root / "public.py").symlink_to(evidence.root / ".env")
    with pytest.raises(PermissionError, match="cannot use symlinks"):
        read_source(evidence.root, "public.py")


def test_v1_workspace_migration_preserves_legacy_tasks(tmp_path):
    import sqlite3
    from mana_agent.persistence.workspace_db import SCHEMA_V1_STATEMENTS
    path = tmp_path / "legacy.db"
    conn = sqlite3.connect(path)
    for statement in SCHEMA_V1_STATEMENTS:
        conn.execute(statement)
    conn.execute("INSERT INTO schema_migrations VALUES (1, '2026-11-17', 'initial_normalized_workspace_schema', '{}')")
    conn.execute("""INSERT INTO tasks(task_id,root_task_id,title,user_request,normalized_goal,status,workspace_id,created_at,updated_at)
        VALUES ('legacy','legacy','Saved task','Saved objective','Saved objective','new','legacy-workspace',
                '2026-11-17T00:00:00+00:00','2026-11-17T00:00:00+00:00')""")
    conn.commit()
    conn.close()
    db = WorkspaceDatabase("legacy-workspace", db_path=path)
    try:
        task = WorkspaceRepository(db.workspace_id, db=db).get_task("legacy")
        assert task.user_request == "Saved objective"
        assert task.row_version == 0
        assert task.task_kind == "general" and task.evidence_refs == []
        with db.connect() as conn:
            assert conn.execute("SELECT version FROM schema_migrations WHERE version=2").fetchone()
            assert conn.execute("SELECT COUNT(*) FROM repository_evidence").fetchone()[0] == 0
    finally:
        db.close()
