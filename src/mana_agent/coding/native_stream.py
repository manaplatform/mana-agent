"""Start a finalized current-source read while its provider stream is open."""

from mana_agent.coding.adaptive import validate_adaptive_group
from mana_agent.coding.programmatic import _PendingToolResult
from mana_agent.coding.runtime_observations import literal_source_versions
from mana_agent.tools.repository import normalize_discovery_tool_arguments


class NativeStreamRead:
    """Carry one already-admitted read into the normal provider result path."""

    def __init__(self, dispatcher, offered_names, cancelled):
        self.dispatcher = dispatcher
        self.offered_names = offered_names
        self.cancelled = cancelled
        self.call = None
        self.arguments = None
        self.versions = None
        self.pending = None

    def admit(self, call):
        # These built-ins have bounded, versioned inputs. Other reads can use
        # the complete tool turn until their inputs can be checked equivalently.
        dispatcher = self.dispatcher
        if (self.call is not None or self.cancelled.is_set() or call.caller
                or call.name not in {"read_file", "repo_search"} or call.name in dispatcher.extra_tools
                or {"after", "depends_on"} & call.args.keys() or not dispatcher.is_tool_allowed(call.name)):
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
        self.call = call
        self.arguments = normalize_discovery_tool_arguments(call.name, arguments)
        self.versions = versions
        self.pending = dispatcher.dispatch(call.name, arguments, call_id=call.id, _defer=True)

    def project(self, name, arguments, call_id):
        if self.call is None or self.call.id != call_id:
            return None
        dispatcher = self.dispatcher
        if name != self.call.name or normalize_discovery_tool_arguments(name, arguments) != self.arguments:
            raise ValueError("The accepted tool turn changed a finalized read")
        result = self.pending.project() if isinstance(self.pending, _PendingToolResult) else self.pending
        runner = dispatcher.runner
        request = runner.request(name, arguments, call_id=call_id, decision_id=call_id)
        if not runner.observation_authority_is_current():
            raise PermissionError("The assignment lost authority to consume its finalized read")
        runner._validate_request(request)
        if self.versions != literal_source_versions(dispatcher.repo_root, name, arguments):
            return {"ok": False, "stale": True, "error_code": "STALE_SOURCE_OBSERVATION",
                    "error": "Source changed after the finalized read was submitted."}
        if len((result.get("content") or "").encode()) > dispatcher.source_output_bytes:
            return {"ok": False, "error_code": "SOURCE_OUTPUT_LIMITED", "result_available": False,
                    "execution": result.get("execution"),
                    "error": "The settled read exceeds the tool turn's context allowance."}
        return result
