from __future__ import annotations

from collections import deque


class DependencyGraph:
    def __init__(self) -> None:
        self._deps: dict[str, list[str]] = {}
        self._reverse_deps: dict[str, set[str]] = {}

    def add_node(self, name: str, depends_on: list[str] | None = None) -> None:
        deps = list(depends_on or [])
        for old_dep in self._deps.get(name, []):
            if name in self._reverse_deps.get(old_dep, set()):
                self._reverse_deps[old_dep].remove(name)
        self._deps[name] = deps
        self._reverse_deps.setdefault(name, set())
        for dep in deps:
            self._deps.setdefault(dep, [])
            self._reverse_deps.setdefault(dep, set()).add(name)

    def dependencies_of(self, name: str) -> list[str]:
        return list(self._deps.get(name, []))

    def affected_ancestors(self, start_node: str) -> set[str]:
        visited: set[str] = {start_node}
        queue: deque[str] = deque([start_node])
        while queue:
            current = queue.popleft()
            for parent in self._reverse_deps.get(current, set()):
                if parent not in visited:
                    visited.add(parent)
        return visited
