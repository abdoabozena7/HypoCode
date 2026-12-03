from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class RuntimeSettings:
    service_name: str
    verify_ssl: bool
    max_retries: int
    timeout_seconds: float
    cors_origins: tuple[str, ...]


def default_layer() -> dict[str, Any]:
    return {
        "service_name": "core-gateway",
        "verify_ssl": True,
        "max_retries": 3,
        "timeout_seconds": 15.0,
        "cors_origins": ["https://portal.internal"],
    }
