"""Typed compatibility projections for the chat tool calling surface."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from mana_agent.tool_runtime.registry import ToolRegistration


class _ReadFileInput(BaseModel):
    path: str = Field(description="Absolute or project-relative file path")
    mode: Literal["line", "full"] = Field(default="line")
    start_line: int = Field(default=1, ge=1)
    end_line: int = Field(default=200, ge=1)


class _RunCommandInput(BaseModel):
    cmd: str = Field(description="Shell command to execute in project root")
    expected_outputs: list[str] | None = Field(default=None, description="Optional expected output strings")
    action_approval_id: str = Field(default="", description="Optional human approval token")
    cwd: str | None = Field(default=None, description="Optional working directory relative to project root")
    wait_for_approval: bool = Field(default=True, description="Whether to await human approval if required by security policy")
    approval_wait_timeout_seconds: float = Field(default=60.0, description="Seconds to await approval if required")

class _ShellInput(BaseModel):
    action: dict[str, Any] | None = Field(default=None, description="Action object with commands, timeout_ms, max_output_length")
    commands: list[str] | None = Field(default=None, description="Optional top-level shorthand list of commands")
    timeout_ms: int = Field(default=60000, description="Execution timeout in milliseconds")
    max_output_length: int = Field(default=4096, description="Maximum characters per stream")
    environment: dict[str, str] | None = Field(default=None, description="Environment object specifying local mode")
    action_approval_id: str = Field(default="", description="Optional human approval token")

class _ChunkFileInput(BaseModel):
    path: str = Field(description="Absolute or project-relative file path")

class _ListToolsInput(BaseModel):
    pass

class _LsInput(BaseModel):
    pass

class _DiscoveryInput(BaseModel):
    paths: list[str] = Field(default_factory=list)
    glob: str = "**/*"
    repository_reason: str = ""


class _RepoSearchInput(_DiscoveryInput):
    query: str
    regex: bool = False
    limit: int = 100

class _RepoBatchReadInput(BaseModel):
    files: list[str] = Field(min_length=1, description="One or more repository-relative file paths")

class _RepoBatchSearchInput(BaseModel):
    patterns: list[dict[str, Any]]

class _RunScriptOnceInput(BaseModel):
    script: str
    cwd: str | None = None

class _ApplyPatchBatchInput(BaseModel):
    patches: list[dict[str, Any]]

class _ReadSkillInput(BaseModel):
    skill_name: str

class _ListFilesInput(_DiscoveryInput):
    limit: int = 200

class _FindSymbolsInput(_DiscoveryInput):
    query: str = ""
    limit: int = 100

class _CallGraphInput(_DiscoveryInput):
    query: str = ""
    limit: int = 100

class _GitDiffInput(BaseModel):
    path: str = ""

class _GitGenericInput(BaseModel):
    args: list[str]
    repo_path: str | None = None
    timeout: int | None = None
    allow_protected: bool = False
    action_approval_id: str = ""

class _GitHelpInput(BaseModel):
    command: str | None = None
    all: bool = False
    refresh: bool = False
    repo_path: str | None = None
    timeout: int | None = None

class _GitBranchInput(BaseModel):
    all: bool = False

class _GitCreateBranchInput(BaseModel):
    branch_name: str
    switch_to: bool = True
    action_approval_id: str = ""

class _GitSwitchInput(BaseModel):
    branch_name: str
    action_approval_id: str = ""

class _GitAddInput(BaseModel):
    paths: list[str]
    action_approval_id: str = ""

class _GitCommitInput(BaseModel):
    message: str
    amend: bool = False
    action_approval_id: str = ""

class _GitPushInput(BaseModel):
    remote: str = ""
    branch_name: str = ""
    set_upstream: bool = False
    force: bool = False
    action_approval_id: str = ""

class _GitRemoteInput(BaseModel):
    verbose: bool = True

class _GitLogInput(BaseModel):
    limit: int = 10
    oneline: bool = True

class _VerifyProjectInput(BaseModel):
    quick: bool = False

class _DocumentDetectInput(BaseModel):
    path: str
    mime_type: str | None = None

class _DocumentReadInput(BaseModel):
    path: str
    use_cache: bool = True
    max_chunks: int = 400

class _DocumentAnalyzeInput(BaseModel):
    path: str

class _DocumentQueryInput(BaseModel):
    query: str
    paths: list[str] | None = None
    file_types: list[str] | None = None
    path_filter: str = ""
    sheet: str = ""
    page: int | None = None
    section: str = ""
    limit: int = 10

class _DocumentCreateInput(BaseModel):
    path: str
    content: dict[str, Any]
    file_type: str | None = None
    overwrite: bool = False

class _DocumentUpdateInput(BaseModel):
    path: str
    operation: str
    payload: dict[str, Any]
    backup: bool = True

class _DocumentDeleteInput(BaseModel):
    path: str
    explicit: bool = False
    backup: bool = True


CHAT_INPUTS = {
    'read_file': _ReadFileInput,
    'run_command': _RunCommandInput,
    'shell': _ShellInput,
    'chunk_file': _ChunkFileInput,
    'list_tools': _ListToolsInput,
    'ls': _LsInput,
    'repo_search': _RepoSearchInput,
    'repo_batch_read': _RepoBatchReadInput,
    'repo_batch_search': _RepoBatchSearchInput,
    'run_script_once': _RunScriptOnceInput,
    'apply_patch_batch': _ApplyPatchBatchInput,
    'read_skill': _ReadSkillInput,
    'list_files': _ListFilesInput,
    'find_symbols': _FindSymbolsInput,
    'call_graph': _CallGraphInput,
    'git_status': _LsInput,
    'git_diff': _GitDiffInput,
    'git_help': _GitHelpInput,
    'git_generic': _GitGenericInput,
    'git_log': _GitLogInput,
    'git_branch': _GitBranchInput,
    'git_create_branch': _GitCreateBranchInput,
    'git_switch': _GitSwitchInput,
    'git_add': _GitAddInput,
    'git_commit': _GitCommitInput,
    'git_push': _GitPushInput,
    'git_remote': _GitRemoteInput,
    'verify_project': _VerifyProjectInput,
    'tool_contracts': _ListToolsInput,
    'document_detect': _DocumentDetectInput,
    'document_read': _DocumentReadInput,
    'document_analyze': _DocumentAnalyzeInput,
    'document_query': _DocumentQueryInput,
    'document_create': _DocumentCreateInput,
    'document_update': _DocumentUpdateInput,
    'document_delete': _DocumentDeleteInput,
}


CHAT_ONLY_TOOLS = (
    ToolRegistration('list_tools', 'List available tool names.',
                     'repository', 'repository', 'repository_read', 'read_only', _ListToolsInput,
                     repository=True, surfaces=frozenset({'chat_catalog'})),
    ToolRegistration('tool_contracts', 'Return strict name/schema/output/error/safety/examples contracts for coding tools.',
                     'repository', 'repository', 'repository_read', 'read_only', _ListToolsInput,
                     repository=True, surfaces=frozenset({'chat_catalog'})),
    ToolRegistration('chunk_file', 'Chunk a file into text parts when full-mode read is blocked.',
                     'repository', 'repository', 'repository_read', 'read_only', _ChunkFileInput,
                     repository=True, surfaces=frozenset({'chat_catalog'})),
)
