from __future__ import annotations

from flagcache.backend import CacheBackend


class TagInvalidator:
    def __init__(self, backend: CacheBackend) -> None:
        self._backend = backend

    def invalidate_tenant(self, tenant_id: str) -> int:
        return self._backend.delete_by_tag(f"tenant:{tenant_id}")

    def invalidate_flag(self, flag_name: str) -> int:
        return self._backend.delete_by_tag(f"flag:{flag_name}")
