from mana_agent.coding.read_share import SharedReadCache


def test_identical_reads_share_one_underlying_call():
    cache = SharedReadCache()
    calls = []

    def runner():
        calls.append(1)
        return {"ok": True, "content": "value"}

    key = cache.key(name="read_file", arguments={"path": "app.py", "start_line": 1},
                    scope="app.py", authorization="repository_read", worktree="/wt", revision="1")
    cache.reuse_or_run(key, runner)
    reused = cache.reuse_or_run(key, runner)
    assert len(calls) == 1
    assert reused["cache_hit"] is True


def test_same_search_with_different_output_limits_keeps_distinct_results():
    cache = SharedReadCache()
    selected = {"paths": ["app.py"], "query": "handler"}
    scope = {"name": "repo_search", "scope": "app.py", "authorization": "same",
             "worktree": "/wt", "revision": "1"}
    shorter = cache.key(arguments={**selected, "limit": 1}, **scope)
    longer = cache.key(arguments={**selected, "limit": 10}, **scope)
    cache.reuse_or_run(shorter, lambda: {"ok": True, "matches": ["first"]})
    result = cache.reuse_or_run(longer, lambda: {"ok": True, "matches": ["first", "second"]})
    assert result["matches"] == ["first", "second"]


def test_invalidated_inflight_read_does_not_restore_stale_entry():
    from threading import Event, Thread
    from mana_agent.coding.read_share import SharedReadCache

    cache = SharedReadCache()
    started, release = Event(), Event()

    def runner():
        started.set()
        release.wait(timeout=5)
        return {"ok": True, "content": "stale"}

    key = cache.key(name="read_file", arguments={"path": "app.py"},
                    scope="app.py", authorization="scope-a", worktree="/wt", revision="1")
    worker = Thread(target=lambda: cache.reuse_or_run(key, runner))
    worker.start()
    assert started.wait(timeout=5)
    cache.invalidate(worktree="/wt", paths=["app.py"])
    release.set()
    worker.join(timeout=5)
    calls = []
    fresh = cache.reuse_or_run(key, lambda: calls.append(1) or {"ok": True, "content": "fresh"})
    assert calls == [1]
    assert fresh["content"] == "fresh"
