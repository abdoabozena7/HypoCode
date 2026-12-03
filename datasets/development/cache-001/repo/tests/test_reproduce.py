from flagcache import (
    CacheBackend,
    FeatureFlagResolver,
    FlagDefinition,
    SegmentRule,
    TagInvalidator,
)


def _setup_resolver() -> tuple[FeatureFlagResolver, CacheBackend, TagInvalidator]:
    backend = CacheBackend(ttl_seconds=120.0)
    resolver = FeatureFlagResolver(backend)
    invalidator = TagInvalidator(backend)
    resolver.register(
        FlagDefinition(
            name="ai_search",
            default_enabled=False,
            default_variant="control",
            rules=[
                SegmentRule(
                    name="pro_tier",
                    required_traits={"plan_tier": "pro"},
                    enabled=True,
                    variant="vector_v2",
                ),
            ],
        )
    )
    return resolver, backend, invalidator


def test_different_tenants_are_isolated() -> None:
    resolver, _, _ = _setup_resolver()
    pro_res = resolver.evaluate("ai_search", "acme", traits={"plan_tier": "pro"}, now=10.0)
    other_res = resolver.evaluate("ai_search", "globex", traits={"plan_tier": "free"}, now=11.0)
    assert pro_res.enabled is True
    assert other_res.enabled is False


def test_same_tenant_distinct_user_segments_do_not_collide() -> None:
    resolver, _, _ = _setup_resolver()
    first = resolver.evaluate("ai_search", "acme", traits={"plan_tier": "pro"}, now=10.0)
    second = resolver.evaluate("ai_search", "acme", traits={"plan_tier": "free"}, now=12.0)

    assert first.enabled is True
    assert first.variant == "vector_v2"
    assert second.enabled is False
    assert second.variant == "control"
