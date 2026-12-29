"""Start finalized current-source reads while their provider stream is open."""

from dataclasses import dataclass

from mana_agent.coding.adaptive import validate_adaptive_group
from mana_agent.coding.programmatic import _PendingToolResult
from mana_agent.coding.runtime_observations import literal_source_versions
from mana_agent.llm.messages import ToolCall
from mana_agent.tools.repository import normalize_discovery_tool_arguments


@dataclass(frozen=True)
class PreparedRead:
    call: ToolCall
    arguments: dict
    versions: dict[str, str]
    pending: dict | _PendingToolResult


class NativeStreamRead:
    """Carry admitted reads into the normal ordered provider result path."""

    def __init__(self, dispatcher, offered_names, cancelled, *, limit=1):
        self.dispatcher = dispatcher
        self.offered_names = offered_names
        self.cancelled = cancelled
        self.limit = limit
        self.reads: dict[str, PreparedRead] = {}
        self.closed_prefix = False

    def admit(self, call):
        # These built-ins have bounded, versioned inputs. Other reads can use
        # the complete tool turn until their inputs can be checked equivalently.
        dispatcher = self.dispatcher
        if self.closed_prefix or self.cancelled.is_set() or len(self.reads) >= self.limit or call.id in self.reads:
            return
        if (call.caller or call.name not in {"read_file", "repo_search"} or call.name in dispatcher.extra_tools
                or {"after", "depends_on"} & call.args.keys()):
            # An earlier effect or explicit dependency may constrain the next read.
            self.closed_prefix = True
            return
        if not dispatcher.is_tool_allowed(call.name):
            return
        selected, rejection, _ = validate_adaptive_group([call.model_dump()], None, self.offered_names)
        if rejection:
            return
        arguments = selected[0]["args"]
        versions = literal_source_versions(dispatcher.repo_root, call.name, arguments)
        if not versions or not dispatcher.runner.observation_authority_is_current():
            return
        runner = dispatcher.runner
        request = runner.request(call.name, arguments, call_id=call.id, decision_id=call.id)
        try:
            policy = runner._validate_request(request)
        except (PermissionError, ValueError):
            return
        if policy.effect != "read_only" or not policy.repository:
            return
        pending = dispatcher.dispatch(call.name, arguments, call_id=call.id, _defer=True)
        self.reads[call.id] = PreparedRead(
            call, normalize_discovery_tool_arguments(call.name, arguments), versions, pending,
        )

    def project(self, name, arguments, call_id):
        prepared = self.reads.get(call_id)
        if prepared is None:
            return None
        dispatcher = self.dispatcher
        if name != prepared.call.name or normalize_discovery_tool_arguments(name, arguments) != prepared.arguments:
            raise ValueError("The accepted tool turn changed a finalized read")
        result = prepared.pending.project() if isinstance(prepared.pending, _PendingToolResult) else prepared.pending
        runner = dispatcher.runner
        request = runner.request(name, arguments, call_id=call_id, decision_id=call_id)
        if not runner.observation_authority_is_current():
            raise PermissionError("The assignment lost authority to consume its finalized read")
        runner._validate_request(request)
        if prepared.versions != literal_source_versions(dispatcher.repo_root, name, arguments):
            return {"ok": False, "stale": True, "error_code": "STALE_SOURCE_OBSERVATION",
                    "error": "Source changed after the finalized read was submitted."}
        if len((result.get("content") or "").encode()) > dispatcher.source_output_bytes:
            return {"ok": False, "error_code": "SOURCE_OUTPUT_LIMITED", "result_available": False,
                    "execution": result.get("execution"),
                    "error": "The settled read exceeds the tool turn's context allowance."}
        return result
