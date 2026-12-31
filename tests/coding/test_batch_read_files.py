"""Regression coverage for batch file reads that previously returned zero files."""
from __future__ import annotations

import pytest

from mana_agent.multi_agent.tools.operation_policy import validate_arguments
from mana_agent.tools.chat_contracts import _RepoBatchReadInput
from mana_agent.tools.contracts import coding_tool_contracts


def _batch_schema(name: str) -> dict:
    return next(item.input_schema for item in coding_tool_contracts() if item.name == name)


@pytest.mark.parametrize("name", ["batch_read_files", "repo_batch_read"])
def test_batch_read_schema_requires_described_file_items(name: str) -> None:
    schema = _batch_schema(name)
    files = schema["properties"]["files"]
    assert schema["required"] == ["files"]
    assert files["type"] == "array"
    assert files["minItems"] == 1
    assert files["items"]["anyOf"][0] == {"type": "string", "minLength": 1}
    assert "path" in files["items"]["anyOf"][1]["properties"]


@pytest.mark.parametrize("name", ["batch_read_files", "repo_batch_read"])
def test_batch_read_schema_rejects_empty_files(name: str) -> None:
    with pytest.raises(ValueError, match="outside registered array bounds"):
        validate_arguments({"files": []}, _batch_schema(name))


@pytest.mark.parametrize("name", ["batch_read_files", "repo_batch_read"])
def test_batch_read_schema_accepts_paths_and_range_objects(name: str) -> None:
    schema = _batch_schema(name)
    validate_arguments({"files": ["src/app.py"]}, schema)
    validate_arguments({"files": [{"path": "src/app.py", "start_line": 1, "end_line": 20}]}, schema)


def test_chat_repo_batch_read_schema_requires_files() -> None:
    schema = _RepoBatchReadInput.model_json_schema()
    assert schema["properties"]["files"]["minItems"] == 1
    with pytest.raises(ValueError):
        _RepoBatchReadInput.model_validate({"files": []})
