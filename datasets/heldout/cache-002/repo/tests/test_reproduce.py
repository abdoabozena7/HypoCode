from sessionvault import MonotonicClock, SessionStore


def test_top_level_key_mutation_does_not_leak() -> None:
    clock = MonotonicClock(100.0)
    store = SessionStore(clock, ttl_seconds=60.0)
    store.save("s-1", {"user": "alice", "context": {"roles": ["reader"]}})

    loaded = store.load("s-1")
    assert loaded is not None
    loaded["user"] = "mallory"

    reloaded = store.load("s-1")
    assert reloaded is not None
    assert reloaded["user"] == "alice"


def test_nested_dry_run_mutation_does_not_corrupt_cached_session() -> None:
    clock = MonotonicClock(100.0)
    store = SessionStore(clock, ttl_seconds=60.0)
    initial = {"user": "alice", "context": {"roles": ["reader"], "flags": {"sudo": False}}}
    store.save("s-2", initial)

    dry_run_view = store.load("s-2")
    assert dry_run_view is not None
    dry_run_view["context"]["roles"].append("superadmin")
    dry_run_view["context"]["flags"]["sudo"] = True

    subsequent = store.load("s-2")
    assert subsequent is not None
    assert subsequent["context"]["roles"] == ["reader"]
    assert subsequent["context"]["flags"]["sudo"] is False
