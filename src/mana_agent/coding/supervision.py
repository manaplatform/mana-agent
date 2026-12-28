"""Decisions at the Main/Coder boundary of a realtime coding assignment."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from mana_agent.agent.plan_service import Question
from mana_agent.coding.models import ISOLATED_CHECK_TOOL
from mana_agent.coding.scheduler import host_read_only_command
from mana_agent.execution.continuation_decision import ContinuationAction
from mana_agent.execution_supervisor.models import StrictModel
from mana_agent.multi_agent.tools.operation_policy import OperationPolicy
from mana_agent.tools.apply_patch import PatchFormatError, extract_patch_operations


ReviewPoint = Literal["mission", "stalled", "sensitive_action", "completion"]


class CodingReviewError(RuntimeError):
    """The assignment cannot advance past a required Main decision."""


class IndependentAssignment(StrictModel):
    local_id: str = Field(min_length=1, max_length=64)
    goal: str = Field(min_length=1, max_length=2000)
    files: tuple[str, ...] = ()
    acceptance_criteria: tuple[str, ...] = ()


class CodingReviewDecision(StrictModel):
    review_id: str = Field(min_length=1)
    action: ContinuationAction
    summary: str = Field(pattern=r"\S", max_length=1200)
    questions: tuple[Question, ...] = Field(max_length=8)
    independent_assignments: tuple[IndependentAssignment, ...] = Field(default=(), max_length=4)

    @model_validator(mode="after")
    def check_questions(self):
        if bool(self.questions) != (self.action is ContinuationAction.WAIT_FOR_USER):
            raise ValueError("Only WAIT_FOR_USER requires clarification questions.")
        if len({question.field_id for question in self.questions}) != len(self.questions):
            raise ValueError("Clarification field IDs must be unique.")
        return self

    def terminal_coding_result(self) -> dict | None:
        if self.action is ContinuationAction.WAIT_FOR_USER:
            return {"disposition": "clarify", "summary": self.summary,
                    "questions": [question.model_dump(mode="json") for question in self.questions]}
        if self.action is ContinuationAction.BLOCKED:
            return {"disposition": "blocked", "summary": self.summary, "blocker_kind": "repository"}
        return None


class StallReviewDecision(CodingReviewDecision):
    """The stalled response cannot hide advice inside delegation records."""

    directive: Literal["START_EDIT", "CHECK_ONE_FACT", "BLOCKED"]
    target: str = Field(min_length=1, max_length=300, pattern=r"\S")
    objective: str = Field(min_length=8, max_length=600)
    reason: str = Field(min_length=8, max_length=600)
    summary: str = Field(min_length=8, max_length=1200)
    independent_assignments: tuple[IndependentAssignment, ...] = Field(default=(), max_length=0)

    @model_validator(mode="after")
    def check_directive(self):
        for value in (self.summary, self.objective, self.reason):
            if len(value.strip()) < 8 or len(set(value.strip().casefold())) < 3:
                raise ValueError("Give a concrete engineering objective and decision rationale")
        blocked = self.action in {ContinuationAction.BLOCKED, ContinuationAction.WAIT_FOR_USER}
        if blocked != (self.directive == "BLOCKED") or self.action is ContinuationAction.FINALIZE:
            raise ValueError("Stall directive does not agree with continuation action")
        return self

    def guidance(self) -> str:
        return f"{self.directive} [{self.target}] {self.objective} — {self.reason}. {self.summary}"


def requires_sensitive_review(name: str, arguments: dict, policy: OperationPolicy) -> bool:
    """Use registered effects and the host's action classifiers."""
    if name in {"git", "git_generic"}:
        from mana_agent.multi_agent.tools.git_tools import GitRiskLevel, classify_git_risk

        argv = arguments.get("args")
        argv = argv.get("args") if isinstance(argv, dict) else argv
        if isinstance(argv, list) and classify_git_risk(argv) is GitRiskLevel.READ_ONLY:
            return False
    if policy.effect == "external" or policy.capability == "git_write":
        return True
    if policy.effect == "command":
        if name == ISOLATED_CHECK_TOOL:
            return any(not host_read_only_command("run_command", {"argv": argv})
                       for argv in arguments.get("setup_argv", ()))
        return not host_read_only_command(name, arguments)
    if policy.effect != "mutation" or (name == "apply_patch" and arguments.get("check_only") is True):
        return False
    if name in {"delete_file", "batch_delete_files", "move_file", "batch_move_files"}:
        return True
    if name in {"apply_patch", "apply_patch_batch", "batch_apply_patches"}:
        patches = [arguments] if name == "apply_patch" else arguments.get("patches", [])
        try:
            return any(operation == "delete" for row in patches
                       for _, operation in extract_patch_operations(row["patch"]))
        except (PatchFormatError, KeyError, TypeError):
            # ToolRunner reports malformed patches without performing a write.
            return False
    return False
