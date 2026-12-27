"""Mode-specific contracts for the supervised native tool loop."""

from dataclasses import dataclass
from itertools import takewhile
import json
from pathlib import Path, PurePosixPath
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic_core import PydanticCustomError

from mana_agent.agent.mode import VerificationCommand
from mana_agent.agent.plan_service import Question
from mana_agent.coding.evidence_tools import FILE_EVIDENCE_TOOLS, INTEGRATE, INVESTIGATE
from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL
from mana_agent.coding.scheduler import OperationKind, classify_tool_operation
from mana_agent.repository_evidence.models import RuntimeWiringEvidence


EVIDENCE_REFERENCE_TOOL = "repository_evidence_get"
REPOSITORY_EVIDENCE_TOOLS = frozenset({
    "ls", "list_files", "batch_list_files", "read_file", "repo_batch_read", "batch_read_files",
    "repo_search", "repo_batch_search", "batch_search_files", "find_symbols", "call_graph",
    "read_symbol", "navigate_symbol", "repository_map", "context_read_artifact",
    "repository_evidence_query", "retrieve_repository_evidence", EVIDENCE_REFERENCE_TOOL, INVESTIGATE, INTEGRATE,
    *FILE_EVIDENCE_TOOLS,
})
SCOPED_SOURCE_TOOLS = frozenset({"ls", "list_files", "read_file", "repo_search", "find_symbols", "call_graph",
                                  "read_symbol", "navigate_symbol", "repository_map", "retrieve_repository_evidence",
                                  "batch_read_files", "repo_batch_read", "repo_batch_search", "batch_search_files"})
FOCUSED_INSPECTION_TOOLS = SCOPED_SOURCE_TOOLS | {"batch_list_files", "context_read_artifact"}
SCOPED_DISCOVERY_TOOLS = frozenset({
    "repo_search", "list_files", "find_symbols", "call_graph", "read_symbol", "navigate_symbol", "repository_map",
    "repo_batch_search", "batch_search_files", "batch_list_files", "retrieve_repository_evidence",
})
EVIDENCE_NEED = "evidence_need"
EVIDENCE_NEED_MAX_LENGTH = 500
EVIDENCE_NEED_DESCRIPTION = "Name the missing fact and the specific edit or check the answer could change."
RECOVERY_PROBE = "recovery_probe"
RECOVERY_PROBE_TOOLS = FOCUSED_INSPECTION_TOOLS | {INVESTIGATE}
RECOVERY_PROBE_DESCRIPTION = "State what you would do if the evidence confirms the hypothesis and what you would do if it rules it out."
SHELL_TOOL_NAMES = frozenset({"run_command", "run_script_once", "shell"})
USE_REPOSITORY_TOOL = "USE_REPOSITORY_TOOL"
REPOSITORY_INSPECTION_DESCRIPTION = (
    "Use read_file for a known range and repo_search for text. Select retrieve_repository_evidence "
    "to rank scoped source ranges or follow bounded dependency relationships. For an ambiguous identifier or a type "
    "definition, use find_symbols with the owning package and declaration kind. For a known method in "
    "a large file, read_symbol with its qualified name. Use navigate_symbol for references or callers. "
    "For advanced rg or grep, select run_command with literal argv, using -e for the pattern and -- before explicit source files. "
    "Use ls for the top-level layout, git_status or git_diff for checkout state, and git_log for history. "
    f"Select {ISOLATED_CHECK_TOOL} separately with direct argv for a build or check."
)
VERIFICATION_DESCRIPTION = (
    "Run a focused check for the changed behavior in its owning package. Broaden for shared interfaces, "
    "integration risk or required checks. Select a baseline or diagnostic when investigating. "
    "Use literal argv, a relative cwd, and setup_argv for prerequisites. For pytest file coverage, "
    "use -v and whole-file or directory selectors so the receipt can identify individual outcomes."
)


def verification_registration(*, read_only: bool = False):
    from mana_agent.tool_runtime.registry import ToolRegistration

    return ToolRegistration(
        name=ISOLATED_CHECK_TOOL,
        description=("Run a focused verification argv in a network-disabled source snapshot."
                     if read_only else VERIFICATION_DESCRIPTION),
        provider="coding", category="verify", capability="test_execution",
        effect="read_only" if read_only else "command",
        schema=VerificationCommand if read_only else AdaptiveVerificationCommand,
        repository=True, lane_capabilities=("test_execution",),
        revision="1-snapshot" if read_only else "1-checkout",
        output_kind="diagnostics",
    )


def compact_tool_schema(schema: dict) -> dict:
    """Remove display annotations from a provider projection, preserving validation."""
    compact = {}
    for key, value in schema.items():
        if key in {"title", "examples", "$comment"}:
            continue
        if key in {"properties", "patternProperties", "$defs"}:
            value = {name: compact_tool_schema(child) if isinstance(child, dict) else child
                     for name, child in value.items()}
        elif key in {"items", "additionalProperties", "not", "if", "then", "else"} and isinstance(value, dict):
            value = compact_tool_schema(value)
        elif key in {"allOf", "anyOf", "oneOf", "prefixItems"}:
            value = [compact_tool_schema(child) if isinstance(child, dict) else child for child in value]
        compact[key] = value
    return compact
_PATCH_TOOLS = frozenset({"apply_patch", "apply_patch_batch", "batch_apply_patches"})
_SOURCE_INSPECTION_PROGRAMS = frozenset({"cat", "find", "grep", "egrep", "fgrep", "head", "ls", "rg", "sed", "tail", "wc"})
_POSIX_SHELLS = frozenset({"bash", "sh", "zsh", "dash", "ksh", "fish"})
_WINDOWS_SHELLS = frozenset({"cmd", "powershell", "pwsh"})
_SEARCH_FORMAT_OPTIONS = frozenset({
    "-n", "--line-number", "-i", "--ignore-case", "-S", "--smart-case", "-F", "--fixed-strings",
    "-x", "--line-regexp", "-w", "--word-regexp", "-o", "--only-matching", "-v", "--invert-match",
    "-H", "--with-filename", "--column", "--json", "-U", "--multiline", "--multiline-dotall",
    "-P", "--pcre2", "-E", "--extended-regexp",
})


@dataclass(frozen=True)
class AdaptiveWriteBudget:
    remaining_tools: int
    remaining_turns: int
    tool_reserve: int

    @property
    def optional_calls(self) -> int:
        if self.tool_reserve and self.remaining_turns <= 2:
            return 0
        return max(0, self.remaining_tools - self.tool_reserve)

    @property
    def result_only(self) -> bool:
        return self.remaining_tools < max(1, self.tool_reserve) or self.remaining_turns == 1

    def allows(self, name: str) -> bool:
        if name == CODING_RESULT_TOOL:
            return True
        if self.result_only:
            return False
        if classify_tool_operation(name) is OperationKind.WRITE:
            return self.remaining_tools >= 2
        if name == ISOLATED_CHECK_TOOL:
            return True
        return self.optional_calls > 0 and name not in {INVESTIGATE, INTEGRATE}

    def instruction(self) -> str:
        allowance = (f"This assignment has {self.remaining_tools} tool calls and {self.remaining_turns} model turns left, "
                     f"including this turn. Up to {self.optional_calls} tool calls are available for optional work.")
        if self.result_only:
            return f"{allowance} Call {CODING_RESULT_TOOL} alone. Report a concrete blocker if the work is incomplete."
        if not self.optional_calls:
            if self.remaining_turns == 2 and self.remaining_tools >= 2:
                return (f"{allowance} This is the last tool turn. If editing, put the focused check after the edit "
                        "in the same tool group.")
            return f"{allowance} Use the remaining capacity for an edit and focused verification, or report a blocker."
        return allowance

    def reject_group(self, names: list[str]) -> tuple[str, str] | None:
        if self.result_only:
            return "RESULT_REQUIRED", f"Call {CODING_RESULT_TOOL} alone with the current outcome or blocker."
        last_edit = max((index for index, name in enumerate(names) if classify_tool_operation(name) is OperationKind.WRITE), default=-1)
        optional = sum(name != ISOLATED_CHECK_TOOL and classify_tool_operation(name) is not OperationKind.WRITE for name in names)
        if last_edit == -1 and self.tool_reserve == 2:
            # A diagnostic check can run before a repair when there is capacity for both.
            optional += names.count(ISOLATED_CHECK_TOOL)
        if len(names) > self.remaining_tools or optional > self.optional_calls:
            return "BUDGET_EXCEEDED", "Select a group within the current allowance or act on the retained observations."
        if (last_edit >= 0 and ISOLATED_CHECK_TOOL not in names[last_edit + 1:]
                and (len(names) == self.remaining_tools or self.remaining_turns == 2)):
            return ("VERIFICATION_RESERVE_REQUIRED",
                    "Leave room for a focused check after the edit or schedule it after the edit in this group.")
        return None


def isolated_check_follows_latest_write(operations: list[dict[str, Any]]) -> bool:
    """Return whether a focused check ran after the latest repository write."""
    last_write = last_check = -1
    for index, operation in enumerate(operations):
        name = str(operation.get("tool") or "")
        if classify_tool_operation(name) is OperationKind.WRITE:
            last_write = index
        elif name == ISOLATED_CHECK_TOOL:
            last_check = index
    return last_check > last_write


class CodingRecoveryProbe(BaseModel):
    """A source inspection whose two outcomes would lead to different decisions."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    if_confirmed: str = Field(
        min_length=1, max_length=EVIDENCE_NEED_MAX_LENGTH,
        description="The edit or check you would choose if the observation supports the hypothesis.",
    )
    if_disconfirmed: str = Field(
        min_length=1, max_length=EVIDENCE_NEED_MAX_LENGTH,
        description="The different action you would choose if the observation rules out the hypothesis.",
    )

    @model_validator(mode="after")
    def distinct_actions(self):
        if " ".join(self.if_confirmed.casefold().split()) == " ".join(self.if_disconfirmed.casefold().split()):
            raise ValueError("Supply different next actions for the two outcomes.")
        return self


def validate_adaptive_group(
    calls: list[dict[str, Any]], budget: AdaptiveWriteBudget | None, offered_names: set[str],
    *, unauthorized_names: frozenset[str] = frozenset(), require_focused_inspection: bool = False,
    allow_partial_inspection: bool = False, require_recovery_probe: bool = False,
) -> tuple[list[dict[str, Any]], tuple[str, str] | None, str | None]:
    from mana_agent.tools.repository import DiscoveryScopeRequired, validate_delegated_discovery
    from mana_agent.tools.repository_search import InvalidSearchPattern

    names = [call["name"] for call in calls]
    for call in calls:
        if call["name"] in unauthorized_names:
            return [], ("TOOL_NOT_AUTHORIZED", "This tool is outside the assignment's authorization."), call["id"]
    if budget is not None and (rejection := budget.reject_group(names)):
        return [], rejection, None
    if not offered_names.issuperset(names):
        return [], ("TOOL_NOT_OFFERED", "Select an offered tool within the assignment."), None
    if len(names) > 1 and INVESTIGATE in names:
        return [], ("SELECT_INVESTIGATION_ALONE", "Select investigate_repository on its own."), None
    if len(names) > 1 and any(call["name"] == "navigate_symbol" and (call.get("args") or {}).get("backend") == "lsp"
                              for call in calls):
        return [], ("SELECT_LSP_ALONE", "Select language-server navigation on its own because startup can require approval."), None

    validated = []
    for call in calls:
        name = call["name"]
        if name == INVESTIGATE:
            caller = call.get("caller") or {}
            if caller.get("type") not in {None, "direct"} or caller.get("caller_id") or caller.get("call_id"):
                return [], ("INVALID_TOOL_CALLER", "Select investigate_repository as a direct tool call."), call["id"]
        args = dict(call.get("args") or {})
        need = args.pop(EVIDENCE_NEED, None)
        probe = args.pop(RECOVERY_PROBE, None) if name in RECOVERY_PROBE_TOOLS else None
        if need is not None and (not isinstance(need, str) or len(need) > EVIDENCE_NEED_MAX_LENGTH):
            return [], ("INVALID_EVIDENCE_NEED", EVIDENCE_NEED_DESCRIPTION), call["id"]
        need = need.strip() if need else ""
        rejection = validate_adaptive_tool(name, args)
        if not rejection and name in SCOPED_DISCOVERY_TOOLS:
            try:
                validate_delegated_discovery(name, args)
            except InvalidSearchPattern:
                # The repository tool reports malformed patterns before launching a command.
                pass
            except DiscoveryScopeRequired:
                rejection = ("SCOPED_EVIDENCE_REQUIRED", "Supply repository-relative paths or a targeted filename glob. "
                             "Use ls if the top-level location is unknown.")
            except (TypeError, ValueError) as exc:
                rejection = "INVALID_SEARCH_SCOPE", f"{exc} Use ls if the top-level location is unknown."
        if not rejection and require_focused_inspection and name in FOCUSED_INSPECTION_TOOLS and not need:
            detail = f"Supply {EVIDENCE_NEED}. {EVIDENCE_NEED_DESCRIPTION}"
            rejection = "FOCUSED_INSPECTION_REQUIRED", detail
        if not rejection and name in RECOVERY_PROBE_TOOLS:
            if probe is None:
                if require_recovery_probe:
                    rejection = ("RECOVERY_PROBE_REQUIRED", f"Supply {RECOVERY_PROBE}. {RECOVERY_PROBE_DESCRIPTION}")
            else:
                try:
                    CodingRecoveryProbe.model_validate(probe)
                except ValueError:
                    rejection = "INVALID_RECOVERY_PROBE", RECOVERY_PROBE_DESCRIPTION
        selected = {"id": call["id"], "name": name, "args": args, "caller": call.get("caller")}
        if need and name in FOCUSED_INSPECTION_TOOLS:
            selected[EVIDENCE_NEED] = need
        if probe is not None and not rejection:
            selected[RECOVERY_PROBE] = probe
        if rejection:
            code, detail = rejection
            if not allow_partial_inspection or code not in {
                "FOCUSED_INSPECTION_REQUIRED", "SCOPED_EVIDENCE_REQUIRED", "RECOVERY_PROBE_REQUIRED", "INVALID_RECOVERY_PROBE",
            }:
                return [], rejection, call["id"]
            selected["inspection_rejection"] = {"ok": False, "executed": 0, "error_code": code, "error": detail}
        validated.append(selected)
    return validated, None, None


def compact_adaptive_history(messages, continuation):
    """Trim oversized source results outside the provider's accepted history."""
    from mana_agent.agent.repository_investigation import compact_observation
    from mana_agent.context_cost.compression import engineering_projection
    from mana_agent.llm.messages import ToolResultMessage

    prefix_count = (continuation.get("message_count", 0) if isinstance(continuation, dict)
                    else getattr(continuation, "message_count", 0))
    compacted = list(messages)
    for index in range(prefix_count, len(messages)):
        message = messages[index]
        if not isinstance(message, ToolResultMessage) or len(message.content) < 6000:
            continue
        try:
            result = json.loads(message.content)
        except ValueError:
            continue
        if not isinstance(result, dict):
            continue
        source = result.get("source_evidence")
        if result.get("artifact_ref"):
            preview = engineering_projection(result)
        elif isinstance(source, dict) and isinstance(result.get("content"), str):
            preview = compact_observation({"result": result, "id": message.tool_call_id, "level": 1})["result"]
            preview["source_evidence"] = {key: value for key, value in source.items() if key != "excerpt"}
        else:
            continue
        serialized = json.dumps(preview, ensure_ascii=False)
        if len(serialized) < len(message.content):
            compacted[index] = message.model_copy(update={"content": serialized})
    return compacted if compacted != messages else None


def validate_advanced_inspection(argv: list[str], root: Path, cwd: Path) -> list[str]:
    """Reject ambiguous search arguments before the transactional shell gate."""
    executable = PurePosixPath(argv[0].replace("\\", "/")).name.lower().removesuffix(".exe")
    if executable not in _SOURCE_INSPECTION_PROGRAMS:
        return argv
    if executable not in {"rg", "grep", "egrep", "fgrep"}:
        raise ValueError(REPOSITORY_INSPECTION_DESCRIPTION)
    options = iter(argv[1:])
    patterns = 0
    for option in options:
        if option == "--":
            break
        if option in {"-e", "--regexp"}:
            if next(options, None) is None:
                raise ValueError("Supply a pattern after -e.")
            patterns += 1
        elif option not in _SEARCH_FORMAT_OPTIONS:
            raise ValueError("Choose search output or matching options with explicit files after --.")
    paths = list(options)
    if not patterns or not paths:
        raise ValueError("Use -e for the search pattern and name the repository files after --.")
    from mana_agent.tools.repository_search import validate_advanced_search_paths
    validate_advanced_search_paths(root, cwd, paths)
    # An rg config file can add flags that were absent from the validated argv.
    return [argv[0], "--no-config", *argv[1:]] if executable == "rg" else argv


class AdaptiveCodingResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    disposition: Literal["complete", "clarify", "blocked"]
    summary: str = Field(pattern=r"\S", max_length=4000)
    questions: tuple[Question, ...] = Field(default=(), max_length=8)
    wiring: RuntimeWiringEvidence | None = Field(
        default=None, description="Required for complete when the assignment changes production runtime behavior.",
    )

    @model_validator(mode="after")
    def validate_questions(self):
        if bool(self.questions) != (self.disposition == "clarify"):
            raise PydanticCustomError("coding_result_questions_required", "Only the clarify disposition requires questions")
        if len({question.field_id for question in self.questions}) != len(self.questions):
            raise PydanticCustomError("coding_result_question_ids", "Clarification field IDs must be unique")
        return self


class RealtimeCodingResult(AdaptiveCodingResult):
    blocker_kind: Literal["repository", "tool_failure", "authorization", "no_progress"] | None = Field(
        default=None, description="Required for a blocked result. The host reports accounting and provider limits directly.",
    )

    @model_validator(mode="after")
    def validate_blocker(self):
        if (self.blocker_kind is not None) != (self.disposition == "blocked"):
            raise PydanticCustomError(
                "coding_result_blocker_kind",
                "A blocked result requires a concrete blocker kind. Report usage estimates through accounting.",
            )
        return self


class AdaptiveVerificationCommand(VerificationCommand):
    setup_argv: tuple[tuple[str, ...], ...] = Field(default=(), max_length=4)
    timeout: int = Field(default=120, ge=1, le=3600)
    purpose: Literal["acceptance", "baseline", "diagnostic"] = "acceptance"
    criterion: str = Field(default="", max_length=300, description="Behavior or requirement this check covers.")
    inputs: tuple[str, ...] = Field(default=(), max_length=32, description="Repository-relative test, config or other input files to bind to this receipt.")
    repeat_reason: str = Field(default="", max_length=300, description="New reason to repeat a failed check on the same observed inputs.")
    output_marker: str = Field(default="", description="Required literal output when expected is fail.")

    @classmethod
    def __get_pydantic_json_schema__(cls, schema, handler):
        # Keep the full command schema once. The inherited validator still
        # enforces the conditional marker requirement on the host.
        return handler(schema)

    @model_validator(mode="after")
    def validate_direct_commands(self):
        from mana_agent.agent.mode import repository_relative_path

        if self.image:
            raise ValueError("Checkout verification runs locally without an image.")
        for path in self.inputs:
            repository_relative_path(path)
        for argv in (*self.setup_argv, self.argv):
            if not argv or not argv[0].strip() or any("\x00" in argument for argument in argv):
                raise ValueError("Each setup or verification command needs a literal argv array.")
            executable = PurePosixPath(argv[0].replace("\\", "/")).name.lower().removesuffix(".exe")
            flags = tuple(takewhile(lambda argument: argument.startswith("-") and argument != "--", argv[1:]))
            if (executable in _POSIX_SHELLS and any("c" in flag[1:] for flag in flags if not flag.startswith("--"))
                    or executable in _WINDOWS_SHELLS and any(
                        flag.lower() in {"/c", "/k", "-c", "-command", "-encodedcommand", "-enc"} for flag in argv[1:]
                    )):
                raise ValueError("Select direct argv commands and use setup_argv for prerequisites.")
        return self


def validate_adaptive_tool(name: str, arguments: dict[str, Any]) -> tuple[str, str] | None:
    if name in _PATCH_TOOLS:
        from mana_agent.tools.apply_patch import PatchFormatError, extract_patch_operations

        patches = [arguments] if name == "apply_patch" else arguments.get("patches")
        limit = 50 if name == "batch_apply_patches" else 20
        if not isinstance(patches, list) or not patches or len(patches) > limit:
            return "INVALID_PATCH_FORMAT", f"Select one to {limit} Codex patches, each in a patch field."
        for index, row in enumerate(patches, start=1):
            try:
                targets = [path.casefold() for path, _ in
                           extract_patch_operations(row.get("patch") if isinstance(row, dict) else None)]
                if len(targets) != len(set(targets)):
                    raise PatchFormatError("Use one file operation per target and combine its hunks.")
            except PatchFormatError as exc:
                return ("INVALID_PATCH_FORMAT", f"Patch {index}: {exc}. Use *** Begin Patch, a Codex file operation, "
                        "and *** End Patch. Use multi_edit_file for exact replacements in one file.")
    elif name == ISOLATED_CHECK_TOOL:
        try:
            command = AdaptiveVerificationCommand.model_validate(arguments)
        except ValueError:
            return "INVALID_VERIFICATION_COMMAND", VERIFICATION_DESCRIPTION
        if command.uses_git_checkout or any(VerificationCommand(argv=argv).uses_git_checkout for argv in command.setup_argv):
            return "INVALID_VERIFICATION_COMMAND", "Use a project build or check for verification."
    elif name in SHELL_TOOL_NAMES:
        from mana_agent.tools.shell_exec import split_shell_command

        action = arguments.get("action")
        commands = action.get("commands") if isinstance(action, dict) else arguments.get("commands")
        command = (commands[0] if isinstance(commands, list) and len(commands) == 1 else
                   arguments.get("command") or arguments.get("script") or arguments.get("cmd"))
        if isinstance(command, str):
            try:
                argv = split_shell_command(command)
            except ValueError:
                return None  # The ordinary shell tool owns command-format errors.
            if argv and (PurePosixPath(argv[0]).name in _SOURCE_INSPECTION_PROGRAMS
                         or (argv[0] == "git" and argv[1:2] in (["status"], ["diff"], ["ls-files"]))):
                return USE_REPOSITORY_TOOL, REPOSITORY_INSPECTION_DESCRIPTION
    return None


def result_tool(result_model: type[AdaptiveCodingResult] = AdaptiveCodingResult):
    return {"type": "function", "function": {
        "name": CODING_RESULT_TOOL,
        "description": "Return a completed coding result, material clarification questions, or a concrete blocker.",
        "parameters": result_model.model_json_schema(),
    }}
