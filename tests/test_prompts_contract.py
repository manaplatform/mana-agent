from importlib import import_module

from mana_agent.coding.prompts import INTERNAL_CODING_SYSTEM_INSTRUCTION
from mana_agent.multi_agent.runtime import prompts
from mana_agent.prompting.layers import MODEL_ACTION_AUTHORITY
from mana_agent.prompting.mode_rules import render_mode_rules


_REQUIRED_PROMPTS = [
    "SYSTEM_PROMPT",
    "HUMAN_TEMPLATE",
    "ANALYZE_SYSTEM_PROMPT",
    "ANALYZE_HUMAN_TEMPLATE",
    "ASK_AGENT_SYSTEM_PROMPT",
    "CONVERSATION_SYSTEM_PROMPT",
    "TOOL_FIRST",
    "DEEP_FLOW_SYSTEM_PROMPT",
    "DEEP_FLOW_HUMAN_TEMPLATE",
]


def test_prompt_constants_exist_and_non_empty() -> None:
    for name in _REQUIRED_PROMPTS:
        value = getattr(prompts, name, None)
        assert isinstance(value, str)
        assert value.strip()


def test_prompt_import_smoke_for_dependent_modules() -> None:
    for module_name in [
        "mana_agent.multi_agent.runtime.ask_agent",
        "mana_agent.multi_agent.runtime.qna_chain",
        "mana_agent.multi_agent.runtime.repo_chain",
        "mana_agent.services.search_service",
    ]:
        import_module(module_name)


def test_toolsmanager_prompt_mentions_parallel_independence_and_ordering() -> None:
    text = str(getattr(prompts, "TOOLSMANAGER_PROMPT", "") or "").lower()
    assert "independent" in text
    assert "parallel" in text
    assert "input order" in text or "original input order" in text
    assert "changed_files" in text or "file-change evidence" in text
    assert "true blockers" in text


def test_coding_prompts_require_evidence_of_completion() -> None:
    system_text = str(getattr(prompts, "SYSTEM_PROMPT", "") or "").lower()
    recog_text = str(getattr(prompts, "CODING_AGENT_RECOGNITION_PROMPT", "") or "").lower()
    assert "no-op" in system_text
    assert "files changed" in system_text or "file-change evidence" in system_text
    assert "do not finalize on no-op" in system_text
    assert "if you want me to proceed" in system_text
    assert "no-op" in recog_text
    assert "edit_file" in recog_text and "multi_edit_file" in recog_text
    assert "apply_patch" in recog_text and "create_file" in recog_text and "write_file" in recog_text and "delete_file" in recog_text
    assert "report the observed changes" in recog_text
    assert "codex patch" in system_text
    assert "codex patch" in recog_text
    assert "old_start" not in system_text
    assert "old_start" not in recog_text


def test_coding_language_tooling_prompt_covers_python_node_and_ignores() -> None:
    text = str(getattr(prompts, "CODING_AGENT_LANGUAGE_TOOLING_PROMPT", "") or "").lower()
    assert ".venv" in text and "venv" in text
    assert "pytest -q" in text
    assert "node_modules" in text
    assert "npm install" in text
    assert "npm test" in text


def test_tool_prompts_leave_action_selection_to_the_model() -> None:
    for instruction in (
        INTERNAL_CODING_SYSTEM_INSTRUCTION, prompts.SYSTEM_PROMPT, prompts.ASK_AGENT_SYSTEM_PROMPT,
        prompts.CONVERSATION_SYSTEM_PROMPT, prompts.BROWSER_AGENT_SYSTEM_PROMPT, prompts.TOOL_FIRST,
        prompts.CODING_AGENT_RECOGNITION_PROMPT, prompts.HEAD_TOOLS_PLANNER_PROMPT,
    ):
        assert MODEL_ACTION_AUTHORITY in instruction
    assert "Default investigation path" not in prompts.TOOL_FIRST
    assert "Mutation priority" not in prompts.CODING_AGENT_RECOGNITION_PROMPT
    assert "execute the edit in the same turn" not in prompts.CODING_AGENT_RECOGNITION_PROMPT
    assert "Mutation-only mode" not in prompts.TOOLSMANAGER_PROMPT
    assert "record the internal plan" not in render_mode_rules("auto")
