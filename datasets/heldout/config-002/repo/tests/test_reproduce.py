from profmerge import TenantProfileRegistry


def test_different_presets_resolve_expected_limits() -> None:
    reg = TenantProfileRegistry()
    reg.configure_tenant("t-ent", "enterprise")
    ent = reg.resolve("t-ent")
    assert ent["limits"]["max_connections"] == 200
    assert ent["features"]["audit_log"] is True


def test_tenant_override_does_not_bleed_into_other_tenants_sharing_preset() -> None:
    reg = TenantProfileRegistry()
    reg.configure_tenant(
        "tenant-alpha",
        "starter",
        overrides={"limits": {"max_connections": 75}},
    )
    reg.configure_tenant("tenant-beta", "starter")

    alpha_cfg = reg.resolve("tenant-alpha")
    beta_cfg = reg.resolve("tenant-beta")

    assert alpha_cfg["limits"]["max_connections"] == 75
    assert alpha_cfg["limits"]["rate_per_min"] == 120
    assert beta_cfg["limits"]["max_connections"] == 10
