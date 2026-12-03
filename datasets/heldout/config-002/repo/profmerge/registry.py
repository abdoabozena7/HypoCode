from __future__ import annotations

from typing import Any, Mapping

from profmerge.merger import deep_merge
from profmerge.presets import get_preset_template


class TenantProfileRegistry:
    def __init__(self) -> None:
        self._tenant_specs: dict[str, tuple[str, dict[str, Any]]] = {}

    def configure_tenant(
        self,
        tenant_id: str,
        preset_name: str,
        overrides: Mapping[str, Any] | None = None,
    ) -> None:
        self._tenant_specs[tenant_id] = (preset_name, dict(overrides or {}))

    def resolve(self, tenant_id: str) -> dict[str, Any]:
        if tenant_id not in self._tenant_specs:
            raise KeyError(f"Unconfigured tenant: {tenant_id}")
        preset_name, overrides = self._tenant_specs[tenant_id]
        template = get_preset_template(preset_name)
        return deep_merge(template, overrides)
