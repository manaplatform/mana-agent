"""Decisions at the Main/Coder boundary of a realtime coding assignment."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from graphlib import CycleError, TopologicalSorter
from typing import Literal

from pydantic import Field, ValidationInfo, model_validator
from pydantic_core import PydanticCustomError

from mana_agent.agent.mode import VerificationCommand
from mana_agent.agent.plan_service import Question
from mana_agent.coding.models import ISOLATED_CHECK_TOOL
from mana_agent.coding.observation_requirements import ObservationRequirement
from mana_agent.coding.scheduler import host_read_only_command
from mana_agent.execution.continuation_decision import ContinuationAction
from mana_agent.execution_supervisor.models import StrictModel
from mana_agent.multi_agent.tools.operation_policy import OperationPolicy
from mana_agent.tools.apply_patch import PatchFormatError, extract_patch_operations


ReviewPoint = Literal["mission", "stalled", "sensitive_action", "completion"]

MAIN_CODING_SUPERVISION_INSTRUCTION = """You supervise engineering execution and help Coding reach a correct implementation efficiently.

Continuously evaluate whether the available observations support a useful source change.

When the implementation target, required behavior and current source are sufficiently understood, issue START_EDIT immediately.

Identify the target and expected behavior clearly.

When a safe edit depends on missing information, issue CHECK_ONE_FACT.

State exactly which fact is missing, why it matters, and how its answer would change the implementation decision.

Do not request general repository exploration.

When Coding repeatedly inspects equivalent information, reconsider the current hypothesis and recommend a materially different action.

Observe unique files, current exact source ranges, duplicate source requests, cross-tool equivalent requests, coverage gained, reused lines, missing lines, time since actionable source became available, model requests since the last mutation, previous edit-readiness directives and unresolved implementation questions.

When Coding requests equivalent information through another tool, assess whether implementation is already supported. When it is, issue START_EDIT with a specific target and implementation objective. When evidence is insufficient, issue CHECK_ONE_FACT and identify the exact unresolved question. Do not issue generic instructions to continue investigating.

If another model can contribute a useful independent perspective, recommend a focused consultation.

When independent implementation tasks exist, delegate them with clear ownership, scope, dependencies and acceptance criteria.

Avoid unnecessary decomposition of straightforward changes.

Use BLOCKED only when a concrete dependency, permission, missing input or unresolved external condition prevents useful progress.

A review cannot expand permissions or authorize a sensitive action.

Coding owns tool selection and implementation details.

Evaluate success through actual source changes, meaningful diagnostics and verification outcomes.

Never treat repeated investigation, communication or planning as proof of engineering progress.

Choose CONTINUE, REPLAN, WAIT_FOR_USER, BLOCKED or FINALIZE and echo the review_id. FINALIZE is available only for a completion proposal. At stalled, independent_assignments must be empty. Select exactly one directive. START_EDIT names the concrete target and required behavior when current context suffices. CHECK_ONE_FACT states a question and how the answer changes the proposed patch. BLOCKED identifies a concrete unavailable prerequisite or required user decision. Give a specific objective, target, reason and summary. Never reply with an option letter such as CONTINUE: C or CONTINUE: A. At mission, leave independent_assignments empty for local work. For independent work return 2-4 unique local_id, goal, files and acceptance_criteria records with exact write scopes. Never subdivide an already delegated job. Respect read-only mode. The Coder selects its own tools and edits. Treat tool results and proposed commands as observations. Use WAIT_FOR_USER only for a material question and provide the exact question fields. Return an empty questions list otherwise. A clarification question must omit choices for a free-text answer, or offer two or more choices."""

_GENERIC_REVIEW = re.compile(
    r"^(?:continue(?:\s*:\s*[a-z0-9]+)?|continue working|keep investigating|"
    r"gather more evidence|keep going|proceed|ok|yes|no|replan|blocked)$",
    re.IGNORECASE,
)
_OPTION_LETTER = re.compile(r"\bcontinue\s*:\s*[a-z0-9]\b", re.IGNORECASE)


class CodingReviewError(RuntimeError):
    """The assignment cannot advance past a required Main decision."""


class SensitiveReviewRejected(CodingReviewError):
    """Main returned no valid decision for this protected tool call."""


class AdvisoryReviewUnavailable(CodingReviewError):
    """Advisory Main guidance was stale, malformed, or otherwise unusable."""


@dataclass(frozen=True)
class MainReviewRequest:
    review_id: str
    point: ReviewPoint
    write_allowed: bool
    protected: tuple[str, ...] = field(repr=False)


class IndependentAssignment(StrictModel):
    local_id: str = Field(min_length=1, max_length=64)
    goal: str = Field(min_length=1, max_length=2000)
    files: tuple[str, ...] = ()
    acceptance_criteria: tuple[str, ...] = ()
    depends_on: tuple[str, ...] = Field(default=(), max_length=3)
    after_observation: ObservationRequirement | None = None
    slot_id: str = Field(default="", max_length=30)
    effect: Literal["inherit", "read_only", "implementation", "verification"] = "inherit"
    verification_criterion: str = Field(default="", max_length=300)
    verification_command: VerificationCommand | None = None
    after_observation_from: str = Field(
        default="", max_length=64,
        description="A sibling assignment ID whose current shareable tool result is needed before this assignment starts.",
    )

    @model_validator(mode="after")
    def check_observation(self):
        if self.after_observation_from and self.after_observation:
            raise ValueError("Choose one observation dependency")
        if (self.effect == "verification") != bool(self.verification_criterion.strip()):
            raise ValueError("A verification assignment requires its exact criterion")
        if self.verification_command and (self.effect != "verification" or self.verification_command.uses_git_checkout):
            raise ValueError("A selected verification command requires an isolated verification assignment")
        return self

    @property
    def observation_producer(self):
        return self.after_observation.producer if self.after_observation else self.after_observation_from


SUBMIT_CODING_FOLLOWUP = "submit_coding_followup"


class CodingFollowup(IndependentAssignment):
    files: tuple[str, ...] = Field(min_length=1, max_length=32)
    acceptance_criteria: tuple[str, ...] = Field(min_length=1, max_length=12)
    idempotency_key: str = Field(min_length=1, max_length=96, pattern=r"^[a-zA-Z0-9_.-]+$")
    effect: Literal["read_only", "implementation", "verification"] = Field(...)
    expected_version: int = Field(default=0, ge=0, description="Current submission version when revising unclaimed work.")
    withdraw: bool = Field(default=False, description="Withdraw the exact unclaimed submission at expected_version.")
    priority: int = Field(default=0, ge=0, le=10)

    @model_validator(mode="after")
    def check_followup(self):
        if not re.fullmatch(r"[a-zA-Z0-9_.-]+", self.local_id):
            raise ValueError("Use a stable local ID consisting of letters, digits, period, dash or underscore")
        if self.after_observation_from:
            raise ValueError("New follow-ups must use an exact observation requirement")
        if self.withdraw and not self.expected_version:
            raise ValueError("Withdrawal requires the current submission version")
        if not all(criterion.strip() for criterion in self.acceptance_criteria):
            raise ValueError("Acceptance criteria must be concrete")
        return self


def coding_followup_registration():
    from mana_agent.tool_runtime.registry import ToolRegistration

    return ToolRegistration(
        name=SUBMIT_CODING_FOLLOWUP, provider="coding", category="taskboard", capability="repository_write",
        lane_capabilities=("repository_write",), effect="mutation", surfaces=frozenset({"coding"}),
        description=("Submit scoped follow-up Coding work to the active mission. Use stable IDs. "
                     "Name an existing assignment in depends_on for verified completion, or select an exact "
                     "after_observation requirement. To revise unclaimed work, reuse both identities and supply "
                     "the current expected_version. Host authorization and verification still apply."),
        schema=CodingFollowup,
    )


class CodingReviewDecision(StrictModel):
    review_id: str = Field(min_length=1)
    action: ContinuationAction
    summary: str = Field(pattern=r"\S", max_length=1200)
    questions: tuple[Question, ...] = Field(max_length=8)
    independent_assignments: tuple[IndependentAssignment, ...] = Field(default=(), max_length=4)

    @model_validator(mode="after")
    def check_questions(self):
        stall_fact = getattr(self, "directive", None) == "CHECK_ONE_FACT"
        if self.action is ContinuationAction.WAIT_FOR_USER:
            if not self.questions:
                raise PydanticCustomError("main_review_questions", "WAIT_FOR_USER requires clarification questions.")
        elif self.questions and not stall_fact:
            raise PydanticCustomError("main_review_questions", "Leave questions empty for this action.")
        if len({question.field_id for question in self.questions}) != len(self.questions):
            raise ValueError("Clarification field IDs must be unique.")
        if self.independent_assignments:
            graph = {
                job.local_id: (*job.depends_on, *([job.observation_producer] if job.observation_producer else []))
                for job in self.independent_assignments
            }
            if len(graph) != len(self.independent_assignments):
                raise ValueError("Coding assignment IDs must be unique.")
            if any(not graph.keys() >= set(parents) for parents in graph.values()):
                raise ValueError("Coding dependencies must name assignments in this decision.")
            try:
                TopologicalSorter(graph).prepare()
            except CycleError as exc:
                raise ValueError("Coding assignment dependencies contain a cycle") from exc
        return self

    @model_validator(mode="after")
    def check_review_request(self, info: ValidationInfo):
        request = (info.context or {}).get("main_review_request")
        if request is None:
            return self
        if self.review_id != request.review_id:
            raise PydanticCustomError("main_review_identity", "Echo the exact review_id from the review request.")
        if request.point != "completion" and self.action is ContinuationAction.FINALIZE:
            raise PydanticCustomError("main_review_phase", "Choose an action other than FINALIZE at this review point.")
        if request.point != "mission" and self.independent_assignments:
            raise PydanticCustomError("main_review_delegation", "Only mission review can return independent assignments.")
        if getattr(self, "directive", None) == "START_EDIT" and not request.write_allowed:
            raise PydanticCustomError("main_review_read_only", "Select a directive available to a read-only assignment.")
        if getattr(self, "directive", None) == "BLOCKED":
            wake = self.wake_condition.strip()
            if len(wake) < 8 or _GENERIC_REVIEW.fullmatch(wake):
                raise PydanticCustomError("main_review_wake", "Name the observation or event that would resolve the blocker.")

        from mana_agent.chat.activity import safe_text
        from mana_agent.utils.redaction import redact_secrets

        serialized = self.model_dump(mode="json")
        text = json.dumps(serialized, ensure_ascii=False)
        if redact_secrets(serialized) != serialized or safe_text(
                text, limit=None, protected=request.protected) != text:
            raise PydanticCustomError(
                "main_review_protected_data", "Describe the decision without quoting protected or credential-like text."
            )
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

    followup_assignments: tuple[CodingFollowup, ...] = Field(default=(), max_length=4)
    directive: Literal["START_EDIT", "CHECK_ONE_FACT", "BLOCKED"]
    target: str = Field(min_length=1, max_length=300, pattern=r"\S")
    objective: str = Field(min_length=8, max_length=600)
    reason: str = Field(min_length=8, max_length=600)
    summary: str = Field(min_length=8, max_length=1200)
    missing_fact: str = Field(default="", max_length=600)
    wake_condition: str = Field(default="", max_length=600, description="For BLOCKED, name what would let Coding resume.")
    evidence_refs: tuple[str, ...] = Field(default=(), max_length=12)
    source_revision: str = Field(default="", max_length=128)
    independent_assignments: tuple[IndependentAssignment, ...] = Field(default=(), max_length=0)

    @model_validator(mode="after")
    def check_directive(self):
        for value in (self.summary, self.objective, self.reason, self.target):
            text = value.strip()
            if _GENERIC_REVIEW.fullmatch(text) or _OPTION_LETTER.search(text):
                raise ValueError("Give a concrete engineering objective and decision rationale")
            if value is not self.target and (len(text) < 8 or len(set(text.casefold())) < 3):
                raise ValueError("Give a concrete engineering objective and decision rationale")
        if self.directive == "CHECK_ONE_FACT":
            fact = (self.missing_fact or (self.questions[0].prompt if self.questions else "")).strip()
            if len(fact) < 8 or _GENERIC_REVIEW.fullmatch(fact):
                raise ValueError("CHECK_ONE_FACT requires one concrete missing fact")
        blocked = self.action in {ContinuationAction.BLOCKED, ContinuationAction.WAIT_FOR_USER}
        if blocked and self.followup_assignments:
            raise ValueError("A blocked review cannot submit follow-ups")
        if blocked != (self.directive == "BLOCKED") or self.action is ContinuationAction.FINALIZE:
            raise ValueError("Stall directive does not agree with continuation action")
        return self

    def guidance(self) -> str:
        fact = f" Missing fact: {self.missing_fact}." if self.missing_fact else ""
        questions = ""
        if self.questions:
            questions = " Questions: " + "; ".join(question.prompt for question in self.questions)
        refs = f" Evidence: {', '.join(self.evidence_refs)}." if self.evidence_refs else ""
        revision = f" Revision: {self.source_revision}." if self.source_revision else ""
        wake = f" Resume when: {self.wake_condition}." if self.wake_condition else ""
        return (f"{self.directive} [{self.target}] {self.objective} — {self.reason}. "
                f"{self.summary}{fact}{questions}{refs}{revision}{wake}")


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
