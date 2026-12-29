"""Background Main review delivers settled advice and publishes activity."""

from threading import Event
from concurrent.futures import ThreadPoolExecutor

import pytest

from mana_agent.coding.background_review import BackgroundCodingReview
from mana_agent.coding.supervision import CodingReviewDecision, StallReviewDecision
from mana_agent.execution.continuation_decision import ContinuationAction
from mana_agent.multi_agent.communication.broadcast import BroadcastScope, hub_for


def test_background_review_publishes_activity_and_drains_settled_advice(tmp_path):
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
        mission = coordinator.start("mission", {"routing_decision": {"mode": "auto"}})
        assert started.wait(2)
        assert coordinator.drain() == []
        release.set()
        mission.result(timeout=2)
        drained = coordinator.drain()
        assert drained and drained[0][0] == "mission"
        assert drained[0][1].action is ContinuationAction.CONTINUE
        assert not coordinator.drain()
        hub = hub_for(tmp_path)
        events = hub.snapshot(BroadcastScope(hub.workspace_id, "task-1"))["events"]
        assert {event["event_type"] for event in events} >= {"review.requested", "review.decided"}
    finally:
        coordinator.close()


@pytest.mark.parametrize("advisory", ["mission", "stalled"])
@pytest.mark.parametrize("gate", ["completion", "sensitive_action"])
def test_pending_broadcast_advice_never_delays_a_gate_or_shutdown(tmp_path, advisory, gate):
    started, release = Event(), Event()

    def review(point, observation):
        if point == advisory:
            started.set()
            assert release.wait(8)
        return CodingReviewDecision(
            review_id=point, action=ContinuationAction.CONTINUE, summary="Review result", questions=(),
        )

    coordinator = BackgroundCodingReview(
        review, root=tmp_path, task_id="root", coding_task_id="child", root_task_id="root",
    )
    with ThreadPoolExecutor(max_workers=1) as caller:
        try:
            pending = coordinator.start(advisory, {"revision": 1})
            assert started.wait(2)
            required = caller.submit(coordinator.wait, gate, {"revision": 1})
            assert required.result(timeout=2).review_id == gate
            caller.submit(coordinator.close).result(timeout=2)
            assert not pending.done()
        finally:
            release.set()
        with pytest.raises(RuntimeError, match="superseded"):
            pending.result(timeout=2)
    hub = hub_for(tmp_path)
    events = hub.snapshot(BroadcastScope(hub.workspace_id, "root"))["events"]
    assert [row["payload"]["point"] for row in events if row["event_type"] == "review.decided"] == [gate]


def test_stall_advice_uses_latest_observation_while_mission_is_held(tmp_path):
    mission_started, release_mission = Event(), Event()
    first_stall, release_first_stall, latest_stall = Event(), Event(), Event()
    revisions = []

    def review(point, observation):
        revision = observation["revision"]
        if point == "mission":
            mission_started.set()
            assert release_mission.wait(5)
        elif revision == 1:
            revisions.append(revision)
            first_stall.set()
            assert release_first_stall.wait(5)
        else:
            revisions.append(revision)
            latest_stall.set()
        if point == "stalled":
            return StallReviewDecision(
                review_id=f"stall-{revision}", action=ContinuationAction.CONTINUE, directive="CHECK_ONE_FACT",
                target="app.py", objective="Locate the failing assertion", reason="The latest source changed",
                missing_fact="Which assertion fails on the new version?", summary="Inspect the current failure",
                questions=(),
            )
        return CodingReviewDecision(review_id=f"{point}-{revision}", action=ContinuationAction.CONTINUE,
                                    summary="Review of the requested scope", questions=())

    coordinator = BackgroundCodingReview(review, root=tmp_path, task_id="root", coding_task_id="child")
    try:
        mission = coordinator.start("mission", {"revision": 1})
        assert mission_started.wait(5)
        stall = coordinator.start("stalled", {"revision": 1})
        assert first_stall.wait(5)
        replaced = coordinator.start("stalled", {"revision": 2})
        latest = coordinator.start("stalled", {"revision": 3})
        assert replaced.cancelled()
        assert latest is coordinator.start("stalled", {"revision": 3})
        release_first_stall.set()
        with pytest.raises(RuntimeError, match="superseded"):
            stall.result(timeout=5)
        assert latest_stall.wait(5)
        assert latest.result(timeout=5).review_id == "stall-3"
        assert revisions == [1, 3] and not mission.done()
    finally:
        release_first_stall.set()
        release_mission.set()
        coordinator.close()
