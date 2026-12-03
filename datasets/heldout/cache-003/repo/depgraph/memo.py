from __future__ import annotations


class DigestMemo:
    def __init__(self) -> None:
        self._cache: dict[str, str] = {}
        self.hits: int = 0
        self.misses: int = 0

    def get(self, target: str) -> str | None:
        if target in self._cache:
            self.hits += 1
            return self._cache[target]
        self.misses += 1
        return None

    def put(self, target: str, digest: str) -> None:
        self._cache[target] = digest

    def invalidate_nodes(self, nodes: set[str]) -> int:
        removed = 0
        for node in nodes:
            if node in self._cache:
                del self._cache[node]
                removed += 1
        return removed
