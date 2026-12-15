"""Run the normal CLI in the benchmark container with a scoped telemetry sink."""

import json
import os
import runpy
import sys
from pathlib import Path

from mana_agent.observability.events import BufferedTelemetry, telemetry_scope


def _gateway(request: dict) -> None:
    from mana_agent.gateway.chat_gateway import AgentChatGateway
    from mana_agent.gateway.config import ChatGatewayConfig

    model = request["model"]
    gateway = AgentChatGateway(Path("/workspace"), config=ChatGatewayConfig(
        model=model, pin_models=True, router_model=model, coding_model=model,
        reviewer_model=model, verifier_model=model, agent_timeout_seconds=request["timeout"],
    ))
    session = gateway.create_session(frontend="eval")
    result = gateway.process_turn(session, request["prompt"])
    value = {"answer": str(result.answer or ""), "error": str(result.error) if result.error else None}
    Path(os.environ["MANA_BENCH_RESULT"]).write_text(json.dumps(value), encoding="utf-8")


def main():
    path = Path(os.environ["MANA_BENCH_TELEMETRY"])

    def write(event):
        with path.open("a", encoding="utf-8") as stream:
            stream.write(event.model_dump_json() + "\n")

    sink = BufferedTelemetry(write)
    run_id = os.environ["MANA_BENCH_RUN_ID"]
    try:
        with telemetry_scope(sink.submit, run_id=run_id, trace_id=run_id, engine="internal"):
            request = os.environ.get("MANA_BENCH_GATEWAY_REQUEST")
            if request:
                _gateway(json.loads(request))
            else:
                runpy.run_module("mana_agent", run_name="__main__", alter_sys=True)
    finally:
        health = sink.flush(close=True)
        path.with_suffix(".health.json").write_text(json.dumps(health), encoding="utf-8")


if __name__ == "__main__":
    main()
