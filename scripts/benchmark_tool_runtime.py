"""Compare metadata and one synthetic request against a local Mana-Agent checkout."""

from __future__ import annotations

import argparse
import json
from math import ceil
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory

PROBE = """
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import tracemalloc

tracemalloc.start()
start = time.perf_counter()
from mana_agent.tools.catalog import list_auto_chat_tools
from mana_agent.tools.contracts import coding_tool_contracts
from mana_agent.context_cost.capabilities import CapabilityRegistry
from mana_agent.context_cost.estimator import estimate_value_tokens
from mana_agent.coding.programmatic import ToolExecutionDispatcher
from mana_agent.llm.tools import ToolBinding, tool_specification
imported = time.perf_counter()
catalog = list_auto_chat_tools()
catalogued = time.perf_counter()
registry = CapabilityRegistry([
    ToolBinding.from_callable(func=lambda **_: None, name=item.name,
                              description=item.description, input_model=item.input_schema)
    for item in coding_tool_contracts()
])
initialized = time.perf_counter()
registry.search("read file")
discovered = time.perf_counter()
selected = registry.initial(["read_file", "repo_search"], include_core=False)
mock_request = json.dumps([tool_specification(tool) for tool in selected])
requested = time.perf_counter()
with TemporaryDirectory() as folder:
    root = Path(folder)
    (root / "fixture.txt").write_text("registry fixture", encoding="utf-8")
    dispatcher = ToolExecutionDispatcher.for_coding_task(repo_root=root, task_id="benchmark")
    prepared = time.perf_counter()
    result = dispatcher.dispatch("read_file", {"path": "fixture.txt"}, call_id="one")
    dispatched = time.perf_counter()
    assert result.get("ok"), result
print(json.dumps({
    "import_ms": (imported - start) * 1000,
    "catalog_ms": (catalogued - imported) * 1000,
    "registry_ms": (initialized - catalogued) * 1000,
    "first_mock_request_ms": (requested - start) * 1000,
    "discovery_ms": (discovered - initialized) * 1000,
    "dispatch_ms": (dispatched - prepared) * 1000,
    "schema_tokens": estimate_value_tokens(mock_request),
    "peak_mib": tracemalloc.get_traced_memory()[1] / 1024**2,
}))
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("--samples", type=int, default=15)
    args = parser.parse_args()
    if args.samples < 1:
        parser.error("--samples must be positive")
    root = args.checkout.resolve()
    if not (root / "src/mana_agent").is_dir():
        parser.error("checkout must contain src/mana_agent")
    with TemporaryDirectory(prefix="mana-tool-benchmark-") as scratch:
        env = {**os.environ, "MANA_HOME": scratch,
               "MANA_MCP_CONFIG_PATH": str(Path(scratch) / "mcp.toml"), "PYTHONPATH": str(root / "src")}
        env.pop("MANA_MCP_SERVER_OVERRIDES", None)
        samples = [
            json.loads(subprocess.check_output([sys.executable, "-c", PROBE],
                                               cwd=root, env=env, text=True).splitlines()[-1])
            for _ in range(args.samples)
        ]
    rank = ceil(0.95 * args.samples) - 1
    for metric in samples[0]:
        values = sorted(sample[metric] for sample in samples)
        print(f"{metric} median={median(values):.3f} p95={values[rank]:.3f}")


if __name__ == "__main__":
    main()
