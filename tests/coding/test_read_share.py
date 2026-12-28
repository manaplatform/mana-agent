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
