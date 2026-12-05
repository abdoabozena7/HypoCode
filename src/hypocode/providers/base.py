"""Base model provider interface, typed errors, and JSON extraction utilities."""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from typing import Any

from hypocode.contracts import ModelResponse, ProviderKind, TokenUsage

_FENCE_PATTERN = re.compile(r"```(?:json|JSON)?\s*\r?\n?(.*?)```", re.DOTALL)
_THINK_BLOCK_PATTERN = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_TRAILING_COMMA_PATTERN = re.compile(r",\s*([}\]])")


class ProviderError(RuntimeError):
    """Typed infrastructure error raised when a model provider fails to return valid JSON."""

    def __init__(
        self,
        message: str,
        *,
        provider_kind: ProviderKind | None = None,
        status_code: int | None = None,
        raw_content: str | None = None,
        usage: TokenUsage | None = None,
        cause: Exception | None = None,
    ) -> None:
        super().__init__(message)
        self.provider_kind = provider_kind
        self.status_code = status_code
        self.raw_content = raw_content
        self.usage = usage
        self.cause = cause


def _validate_structured_json(
    value: Any,
    *,
    raw_text: str,
    provider_kind: ProviderKind | None = None,
) -> dict[str, Any] | list[Any]:
    if isinstance(value, (dict, list)):
        return value
    raise ProviderError(
        f"Expected JSON object or array from provider, got {type(value).__name__}.",
        provider_kind=provider_kind,
        raw_content=raw_text,
    )


def extract_json_payload(
    raw_text: str,
    *,
    provider_kind: ProviderKind | None = None,
) -> dict[str, Any] | list[Any]:
    """Extract and parse a JSON object or array from model text output.

    Strips optional Markdown code fences if present and raises ``ProviderError``
    when the text cannot be parsed into a JSON object or list.
    """
    if not isinstance(raw_text, str) or not raw_text.strip():
        raise ProviderError(
            "Model returned empty response content.",
            provider_kind=provider_kind,
            raw_content=raw_text if isinstance(raw_text, str) else None,
        )

    stripped = _THINK_BLOCK_PATTERN.sub("", raw_text).strip()
    if not stripped:
        raise ProviderError(
            "Model returned empty response content.",
            provider_kind=provider_kind,
            raw_content=raw_text,
        )

    def _try_loads(candidate: str) -> dict[str, Any] | list[Any] | None:
        for attempt in (candidate, _TRAILING_COMMA_PATTERN.sub(r"\1", candidate)):
            try:
                parsed = json.loads(attempt)
            except json.JSONDecodeError:
                continue
            return _validate_structured_json(parsed, raw_text=raw_text, provider_kind=provider_kind)
        return None

    # 1. Direct parse attempt (plus trailing-comma cleanup).
    direct = _try_loads(stripped)
    if direct is not None:
        return direct

    # 2. Markdown code fence extraction.
    for match in _FENCE_PATTERN.finditer(stripped):
        candidate = match.group(1).strip()
        if not candidate:
            continue
        fenced = _try_loads(candidate)
        if fenced is not None:
            return fenced

    # 3. Balanced JSON object/array scan for responses with brief wrapper prose.
    decoder = json.JSONDecoder()
    for candidate_src in (stripped, _TRAILING_COMMA_PATTERN.sub(r"\1", stripped)):
        for idx, ch in enumerate(candidate_src):
            if ch not in "{[":
                continue
            try:
                parsed, end_idx = decoder.raw_decode(candidate_src[idx:])
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, (dict, list)):
                trailing = candidate_src[idx + end_idx :].strip()
                if not trailing or not any(c in trailing for c in "{["):
                    return parsed
                return parsed

    raise ProviderError(
        "Failed to parse valid JSON object or array from model response.",
        provider_kind=provider_kind,
        raw_content=raw_text,
    )


class ModelProvider(ABC):
    """Abstract base class implementing ``ModelProviderProtocol``."""

    @property
    @abstractmethod
    def provider_kind(self) -> ProviderKind:
        """Return the canonical provider kind."""

    @property
    @abstractmethod
    def model_name(self) -> str:
        """Return the configured model identifier."""

    @property
    def is_scripted(self) -> bool:
        """Return True only when responses come from deterministic scripted execution."""
        return self.provider_kind == ProviderKind.SCRIPTED

    @abstractmethod
    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        task_tag: str,
        context_metadata: dict[str, Any] | None = None,
    ) -> ModelResponse:
        """Execute a structured JSON completion request."""
