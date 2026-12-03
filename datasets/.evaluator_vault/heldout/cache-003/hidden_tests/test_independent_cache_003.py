from depgraph import BuildPlanner, DependencyGraph, DigestMemo


def test_diamond_dependency_invalidates_top_without_touching_unrelated_branch() -> None:
    memo = DigestMemo()
    planner = BuildPlanner(DependencyGraph(), memo=memo)
    planner.register_target("leaf_shared", "s1")
    planner.register_target("mid_left", "ml1", depends_on=["leaf_shared"])
    planner.register_target("mid_right", "mr1", depends_on=["leaf_shared"])
    planner.register_target("top_app", "app1", depends_on=["mid_left", "mid_right"])
    planner.register_target("unrelated_tool", "tool1")

    d_top_1 = planner.target_digest("top_app")
    d_tool_1 = planner.target_digest("unrelated_tool")
    hits_before = memo.hits

    impacted = planner.update_source("leaf_shared", "s2")
    assert impacted == {"leaf_shared", "mid_left", "mid_right", "top_app"}

    assert planner.target_digest("unrelated_tool") == d_tool_1
    assert memo.hits == hits_before + 1
    assert planner.target_digest("top_app") != d_top_1


def test_memoization_still_caches_unmodified_subgraph() -> None:
    memo = DigestMemo()
    planner = BuildPlanner(DependencyGraph(), memo=memo)
    planner.register_target("a", "1")
    planner.register_target("b", "2", depends_on=["a"])
    planner.register_target("c", "3", depends_on=["b"])

    first = planner.target_digest("c")
    misses_after_first = memo.misses
    second = planner.target_digest("c")
    assert first == second
    assert memo.misses == misses_after_first
    assert memo.hits >= 1


def test_cycle_in_reverse_edges_terminates_cleanly() -> None:
    graph = DependencyGraph()
    graph.add_node("x", depends_on=["y"])
    graph.add_node("y", depends_on=["z"])
    graph.add_node("z", depends_on=["x"])
    assert graph.affected_ancestors("x") == {"x", "y", "z"}
