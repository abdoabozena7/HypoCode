from profmerge import TenantProfileRegistry, deep_merge


def test_three_level_nested_mappings_merge_recursively_without_mutation() -> None:
    base = {
        "db": {
            "pool": {"min": 2, "max": 10},
            "tls": {"enabled": True},
        },
        "tags": ["v1"],
    }
    overrides = {"db": {"pool": {"max": 32}}}

    merged = deep_merge(base, overrides)
    assert merged["db"]["pool"] == {"min": 2, "max": 32}
    assert merged["db"]["tls"] == {"enabled": True}
    assert base["db"]["pool"] == {"min": 2, "max": 10}


def test_mutating_returned_resolved_profile_does_not_corrupt_preset() -> None:
    reg = TenantProfileRegistry()
    reg.configure_tenant("t1", "starter")
    reg.configure_tenant("t2", "starter")

    cfg1 = reg.resolve("t1")
    cfg1["allowed_scopes"].append("admin:root")
    cfg1["features"]["audit_log"] = True

    cfg2 = reg.resolve("t2")
    assert cfg2["allowed_scopes"] == ["read:items"]
    assert cfg2["features"]["audit_log"] is False


def test_mutating_override_dict_after_merge_does_not_affect_merged_output() -> None:
    base = {"nested": {"items": [1, 2]}}
    over = {"extra": {"flags": ["a"]}}
    out = deep_merge(base, over)
    over["extra"]["flags"].append("b")
    assert out["extra"]["flags"] == ["a"]
