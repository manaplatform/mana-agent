"""Background Main review publishes and drains through the broadcast hub."""

from threading import Event

from mana_agent.coding.background_review import BackgroundCodingReview
from mana_agent.coding.supervision import CodingReviewDecision
from mana_agent.execution.continuation_decision import ContinuationAction
from mana_agent.multi_agent.communication.broadcast import BroadcastScope, hub_for


def test_background_review_publishes_and_drains_from_broadcast(tmp_path):
    started = Event()
    release = Event()

    def review(point, observation):
        started.set()
        assert release.wait(2)
        return CodingReviewDecision(
            review_id="rev-mission", action=ContinuationAction.CONTINUE,
            summary="Continue within the assigned goal", questions=(),
        )

    coordinator = BackgroundCodingReview(
        review, root=tmp_path, task_id="task-1", coding_task_id="coding-1", root_task_id="task-1",
    )
    try:
        coordinator.start("mission", {"routing_decision": {"mode": "auto"}})
        assert started.wait(2)
        assert coordinator.drain() == []
        release.set()
        coordinator.wait_advisory()
        drained = coordinator.drain()
        assert drained and drained[0][0] == "mission"
        assert drained[0][1].action is ContinuationAction.CONTINUE
        hub = hub_for(tmp_path)
        events = hub.snapshot(BroadcastScope(hub.workspace_id, "task-1"))["events"]
        assert {event["event_type"] for event in events} >= {"review.requested", "review.decided"}
    finally:
        coordinator.close()
