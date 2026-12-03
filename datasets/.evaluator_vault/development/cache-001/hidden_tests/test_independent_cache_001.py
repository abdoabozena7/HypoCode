from flagcache import (
    CacheBackend,
    FeatureFlagResolver,
    FlagDefinition,
    SegmentRule,
    TagInvalidator,
)


def test_equivalent_trait_key_order_reuses_cache_entry() -> None:
    backend = CacheBackend(ttl_seconds=60.0)
    resolver = FeatureFlagResolver(backend)
    resolver.register(
        FlagDefinition(
            name="checkout_v3",
            default_enabled=False,
            rules=[
                SegmentRule(
                    name="eu_enterprise",
                    required_traits={"region": "eu", "tier": "enterprise"},
                    enabled=True,
                    variant="fastlane",
                )
            ],
        )
    )
    res1 = resolver.evaluate("checkout_v3", "t1", traits={"tier": "enterprise", "region": "eu"}, now=1.0)
    res2 = resolver.evaluate("checkout_v3", "t1", traits={"region": "eu", "tier": "enterprise"}, now=2.0)
    assert res1 == res2
    assert backend.size() == 1


def test_multi_trait_combinations_cached_independently() -> None:
    backend = CacheBackend(ttl_seconds=60.0)
    resolver = FeatureFlagResolver(backend)
    resolver.register(
        FlagDefinition(
            name="smart_routing",
            default_enabled=False,
            default_variant="legacy",
            rules=[
                SegmentRule("beta_us", {"region": "us", "beta": True}, True, "canary"),
                SegmentRule("eu_all", {"region": "eu"}, True, "regional"),
            ],
        )
    )
    r_us_beta = resolver.evaluate("smart_routing", "org9", traits={"region": "us", "beta": True}, now=5.0)
    r_us_prod = resolver.evaluate("smart_routing", "org9", traits={"region": "us", "beta": False}, now=6.0)
    r_eu = resolver.evaluate("smart_routing", "org9", traits={"region": "eu"}, now=7.0)
    r_empty = resolver.evaluate("smart_routing", "org9", traits=None, now=8.0)

    assert (r_us_beta.enabled, r_us_beta.variant) == (True, "canary")
    assert (r_us_prod.enabled, r_us_prod.variant) == (False, "legacy")
    assert (r_eu.enabled, r_eu.variant) == (True, "regional")
    assert (r_empty.enabled, r_empty.variant) == (False, "legacy")
    assert backend.size() == 4


def test_tag_invalidation_clears_all_trait_variants_for_tenant() -> None:
    backend = CacheBackend(ttl_seconds=60.0)
    invalidator = TagInvalidator(backend)
    resolver = FeatureFlagResolver(backend)
    resolver.register(
        FlagDefinition(
            name="export_csv",
            default_enabled=False,
            rules=[SegmentRule("admin_only", {"role": "admin"}, True, "full")],
        )
    )
    resolver.evaluate("export_csv", "tenant_a", traits={"role": "admin"}, now=1.0)
    resolver.evaluate("export_csv", "tenant_a", traits={"role": "viewer"}, now=1.0)
    resolver.evaluate("export_csv", "tenant_b", traits={"role": "admin"}, now=1.0)
    assert backend.size() == 3

    removed = invalidator.invalidate_tenant("tenant_a")
    assert removed == 2
    assert backend.size() == 1


def test_ttl_expiration_still_enforced() -> None:
    backend = CacheBackend(ttl_seconds=10.0)
    resolver = FeatureFlagResolver(backend)
    flag = FlagDefinition(name="dark_ui", default_enabled=False)
    resolver.register(flag)

    assert resolver.evaluate("dark_ui", "t1", traits={"os": "win"}, now=0.0).enabled is False
    flag.tenant_overrides["t1"] = True
    assert resolver.evaluate("dark_ui", "t1", traits={"os": "win"}, now=5.0).enabled is False
    assert resolver.evaluate("dark_ui", "t1", traits={"os": "win"}, now=15.0).enabled is True
