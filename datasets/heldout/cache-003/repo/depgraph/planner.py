from __future__ import annotations

import hashlib

from depgraph.graph import DependencyGraph
from depgraph.memo import DigestMemo


class BuildPlanner:
    def __init__(self, graph: DependencyGraph, memo: DigestMemo | None = None) -> None:
        self._graph = graph
        self._memo = memo or DigestMemo()
        self._sources: dict[str, str] = {}

    @property
    def memo(self) -> DigestMemo:
        return self._memo

    def register_target(
        self,
        name: str,
        source_content: str,
        depends_on: list[str] | None = None,
    ) -> None:
        self._sources[name] = source_content
        self._graph.add_node(name, depends_on=depends_on)
        self._memo.invalidate_nodes(self._graph.affected_ancestors(name))

    def update_source(self, name: str, new_content: str) -> set[str]:
        if name not in self._sources:
            raise KeyError(f"Unregistered target: {name}")
        self._sources[name] = new_content
        impacted = self._graph.affected_ancestors(name)
        self._memo.invalidate_nodes(impacted)
        return impacted

    def target_digest(self, name: str) -> str:
        cached = self._memo.get(name)
        if cached is not None:
            return cached
        if name not in self._sources:
            raise KeyError(f"Unregistered target: {name}")

        hasher = hashlib.sha256()
        hasher.update(f"self:{name}:{self._sources[name]}\n".encode("utf-8"))
        for dep in sorted(self._graph.dependencies_of(name)):
            dep_digest = self.target_digest(dep)
            hasher.update(f"dep:{dep}:{dep_digest}\n".encode("utf-8"))
        digest = hasher.hexdigest()[:16]
        self._memo.put(name, digest)
        return digest
