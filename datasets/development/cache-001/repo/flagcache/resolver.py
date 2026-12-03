from __future__ import annotations

from typing import Any

from flagcache.backend import CacheBackend
from flagcache.models import EvaluationResult, FlagDefinition


def _build_cache_key(tenant_id: str, flag_name: str, traits: dict[str, Any] | None) -> str:
    normalized_tenant = tenant_id.strip().lower()
    normalized_flag = flag_name.strip()
    return f"{normalized_tenant}::{normalized_flag}"


class FeatureFlagResolver:
    def __init__(self, backend: CacheBackend) -> None:
        self._backend = backend
        self._flags: dict[str, FlagDefinition] = {}

    def register(self, definition: FlagDefinition) -> None:
        self._flags[definition.name] = definition
        self._backend.delete_by_tag(f"flag:{definition.name}")

    def evaluate(
        self,
        flag_name: str,
        tenant_id: str,
        traits: dict[str, Any] | None = None,
        now: float = 0.0,
    ) -> EvaluationResult:
        effective_traits = dict(traits or {})
        cache_key = _build_cache_key(tenant_id, flag_name, effective_traits)
        cached = self._backend.get(cache_key, now=now)
        if cached is not None:
            return cached

        definition = self._flags.get(flag_name)
        if definition is None:
            raise KeyError(f"Unknown feature flag: {flag_name}")

        if tenant_id in definition.tenant_overrides:
            forced = definition.tenant_overrides[tenant_id]
            result = EvaluationResult(
                flag_name=flag_name,
                tenant_id=tenant_id,
                enabled=forced,
                variant="tenant_override" if forced else "disabled",
                matched_rule="tenant_override",
            )
        else:
            result = self._evaluate_rules(definition, tenant_id, effective_traits)

        self._backend.put(
            cache_key,
            result,
            tags={f"tenant:{tenant_id}", f"flag:{flag_name}"},
            now=now,
        )
        return result

    @staticmethod
    def _evaluate_rules(
        definition: FlagDefinition,
        tenant_id: str,
        traits: dict[str, Any],
    ) -> EvaluationResult:
        for rule in definition.rules:
            if rule.matches(traits):
                return EvaluationResult(
                    flag_name=definition.name,
                    tenant_id=tenant_id,
                    enabled=rule.enabled,
                    variant=rule.variant,
                    matched_rule=rule.name,
                )
        return EvaluationResult(
            flag_name=definition.name,
            tenant_id=tenant_id,
            enabled=definition.default_enabled,
            variant=definition.default_variant,
            matched_rule=None,
        )
