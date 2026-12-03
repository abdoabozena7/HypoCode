from depgraph import BuildPlanner, DependencyGraph


def test_direct_dependent_recomputes_when_leaf_changes() -> None:
    planner = BuildPlanner(DependencyGraph())
    planner.register_target("core_types", "v1")
    planner.register_target("service", "svc_v1", depends_on=["core_types"])

    before = planner.target_digest("service")
    planner.update_source("core_types", "v2")
    after = planner.target_digest("service")
    assert before != after


def test_grandparent_bundle_recomputes_when_leaf_changes() -> None:
    planner = BuildPlanner(DependencyGraph())
    planner.register_target("schema", "field_a:int")
    planner.register_target("repository", "repo_impl", depends_on=["schema"])
    planner.register_target("api_gateway", "gw_impl", depends_on=["repository"])
    planner.register_target("release_bundle", "bundle_v1", depends_on=["api_gateway"])

    initial_bundle = planner.target_digest("release_bundle")
    planner.update_source("schema", "field_a:int,field_b:str")
    updated_bundle = planner.target_digest("release_bundle")

    fresh = BuildPlanner(DependencyGraph())
    fresh.register_target("schema", "field_a:int,field_b:str")
    fresh.register_target("repository", "repo_impl", depends_on=["schema"])
    fresh.register_target("api_gateway", "gw_impl", depends_on=["repository"])
    fresh.register_target("release_bundle", "bundle_v1", depends_on=["api_gateway"])

    assert updated_bundle != initial_bundle
    assert updated_bundle == fresh.target_digest("release_bundle")
