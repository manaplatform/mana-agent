from __future__ import annotations

import asyncio

import pytest

from mana_agent.llm.admission import ModelAdmission


def test_provider_saturation_keeps_unrelated_model_capacity_available():
    async def exercise():
        admission = ModelAdmission(2, {"provider-a": 1})
        a_started, b_started, next_a_started = asyncio.Event(), asyncio.Event(), asyncio.Event()
        release_a, release_b = asyncio.Event(), asyncio.Event()

        async def infer(provider, started, release):
            async with admission.permit(provider, "model"):
                started.set()
                await release.wait()

        first = asyncio.create_task(infer("provider-a", a_started, release_a))
        await asyncio.wait_for(a_started.wait(), timeout=2)
        queued = asyncio.create_task(infer("provider-a", next_a_started, release_a))
        other = asyncio.create_task(infer("provider-b", b_started, release_b))
        try:
            await asyncio.wait_for(b_started.wait(), timeout=2)
            assert not next_a_started.is_set()
            assert admission.status() == {"limit": 2, "queued": 1, "active": 2, "peak": 2}
            queued.cancel()
            with pytest.raises(asyncio.CancelledError):
                await queued
            assert admission.status()["queued"] == 0
        finally:
            release_a.set()
            release_b.set()
            await asyncio.gather(first, queued, other, return_exceptions=True)
        assert admission.status()["active"] == 0

    asyncio.run(exercise())


def test_required_review_supersedes_advisory_without_overlapping_main_permits():
    from threading import Event
    from mana_agent.llm.errors import InferenceCancelledError

    admission = ModelAdmission(2, {"provider": 2})
    active_stop, queued_stop = Event(), Event()
    active, gate_started, release = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def advisory():
        async with admission.permit("provider", "main", slot="main-1", advisory_stop=active_stop):
            active.set()
            await release.wait()

    async def queued():
        async with admission.permit("provider", "main", slot="main-1", advisory_stop=queued_stop):
            pytest.fail("A superseded advisory review reached the provider")

    async def gate():
        async with admission.permit("provider", "main", slot="main-1", required_review=True):
            gate_started.set()

    async def exercise():
        existing = asyncio.create_task(advisory())
        await active.wait()
        pending = asyncio.create_task(queued())
        required = asyncio.create_task(gate())
        try:
            await asyncio.sleep(0)
            assert active_stop.is_set() and queued_stop.is_set()
            assert not gate_started.is_set()
            assert admission.status()["active"] == 1
            async with admission.permit("provider", "coding", slot="coding-1"):
                assert admission.status()["active"] == 2
        finally:
            release.set()
            await existing
            with pytest.raises(InferenceCancelledError):
                await pending
            await required
    asyncio.run(asyncio.wait_for(exercise(), timeout=5))
    assert gate_started.is_set() and admission.status()["active"] == 0


@pytest.mark.parametrize("limit,provider_limits", [(1, {}), (3, {"shared": 1})])
def test_ready_coding_preempts_advice_on_the_contended_resource(limit, provider_limits):
    async def exercise():
        from threading import Event

        admission = ModelAdmission(limit, provider_limits)
        stop = Event()
        main_started, coder_started, cleanup = asyncio.Event(), asyncio.Event(), asyncio.Event()

        async def main():
            async with admission.permit("shared", "main", slot="main-1", advisory_stop=stop):
                main_started.set()
                await cleanup.wait()

        async def coder():
            async with admission.permit("shared", "coding", slot="coding-1"):
                coder_started.set()

        advisory = asyncio.create_task(main())
        await asyncio.wait_for(main_started.wait(), timeout=5)
        required = asyncio.create_task(coder())
        try:
            await asyncio.sleep(0)  # Let the ready request register on this event loop.
            assert stop.is_set() and not coder_started.is_set()
            assert admission.status()["active"] == 1
            cleanup.set()
            await asyncio.wait_for(coder_started.wait(), timeout=5)
        finally:
            cleanup.set()
            await asyncio.gather(advisory, required)
        assert admission.status() == {"limit": limit, "queued": 0, "active": 0, "peak": 1}

    asyncio.run(exercise())
