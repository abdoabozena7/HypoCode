from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class SegmentRule:
    name: str
    required_traits: dict[str, Any]
    enabled: bool
    variant: str = "default"

    def matches(self, traits: dict[str, Any]) -> bool:
        for key, expected in self.required_traits.items():
            if traits.get(key) != expected:
                return False
        return True


@dataclass
class FlagDefinition:
    name: str
    default_enabled: bool = False
    default_variant: str = "control"
    rules: list[SegmentRule] = field(default_factory=list)
    tenant_overrides: dict[str, bool] = field(default_factory=dict)


@dataclass(frozen=True)
class EvaluationResult:
    flag_name: str
    tenant_id: str
    enabled: bool
    variant: str
    matched_rule: str | None = None
