from __future__ import annotations

from dataclasses import dataclass


class ConfigValidationError(ValueError):
    """Raised when resolved timeout hierarchy is invalid."""


@dataclass(frozen=True)
class ClientTimeoutConfig:
    connect_timeout_ms: int
    read_timeout_ms: int
    total_timeout_ms: int

    def validate(self) -> None:
        if self.connect_timeout_ms > self.total_timeout_ms:
            raise ConfigValidationError(
                f"connect_timeout_ms ({self.connect_timeout_ms}) cannot exceed "
                f"total_timeout_ms ({self.total_timeout_ms})"
            )
        if self.read_timeout_ms > self.total_timeout_ms:
            raise ConfigValidationError(
                f"read_timeout_ms ({self.read_timeout_ms}) cannot exceed "
                f"total_timeout_ms ({self.total_timeout_ms})"
            )
