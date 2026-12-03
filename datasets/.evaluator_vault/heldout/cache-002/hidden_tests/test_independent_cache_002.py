from sessionvault import MonotonicClock, SessionStore


def test_mutating_caller_input_after_save_does_not_mutate_store() -> None:
    clock = MonotonicClock(0.0)
    store = SessionStore(clock, ttl_seconds=120.0)
    caller_dict = {"user": "bob", "scopes": ["read"], "meta": {"ip": "10.0.0.1"}}
    rev = store.save("sess-input", caller_dict)
    assert rev == 1

    caller_dict["scopes"].append("admin")
    caller_dict["meta"]["ip"] = "192.168.1.9"

    loaded = store.load("sess-input")
    assert loaded == {"user": "bob", "scopes": ["read"], "meta": {"ip": "10.0.0.1"}}


def test_cold_restore_from_backing_blob_also_isolates_nested_state() -> None:
    clock = MonotonicClock(10.0)
    store = SessionStore(clock, ttl_seconds=50.0)
    store.save("sess-cold", {"cart": [{"sku": "A1", "qty": 2}]})
    store.evict_hot("sess-cold")

    first_restore = store.load("sess-cold")
    assert first_restore is not None
    first_restore["cart"][0]["qty"] = 999

    second_load = store.load("sess-cold")
    assert second_load == {"cart": [{"sku": "A1", "qty": 2}]}


def test_sliding_ttl_and_revision_tracking_preserved() -> None:
    clock = MonotonicClock(0.0)
    store = SessionStore(clock, ttl_seconds=30.0)
    assert store.save("s-ttl", {"n": 1}) == 1
    assert store.save("s-ttl", {"n": 2}) == 2

    clock.advance(20.0)
    assert store.load("s-ttl", touch=True) == {"n": 2}

    clock.advance(20.0)
    assert store.load("s-ttl", touch=False) == {"n": 2}

    clock.advance(15.0)
    assert store.load("s-ttl") is None
