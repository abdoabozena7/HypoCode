"""OpenAI-compatible HTTP chat completions provider implementation."""

from __future__ import annotations

import json
import time
from typing import Any

import httpx

from hypocode.contracts import ModelResponse, ProviderKind, TokenUsage
from hypocode.providers.base import ModelProvider, ProviderError, extract_json_payload


def _optional_nonnegative_int(value: Any) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return None


class OpenAICompatibleProvider(ModelProvider):
    """HTTP client for OpenAI-compatible ``/chat/completions`` endpoints."""

    def __init__(
        self,
        model_name: str,
        base_url: str = "https://api.openai.com/v1",
        api_key: str = "",
        timeout_seconds: float = 90.0,
        input_cost_per_1m_usd: float | None = None,
        output_cost_per_1m_usd: float | None = None,
        http_client: httpx.Client | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._model_name = model_name
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._timeout_seconds = timeout_seconds
        self._input_cost_per_1m_usd = input_cost_per_1m_usd
        self._output_cost_per_1m_usd = output_cost_per_1m_usd
        self._http_client = http_client
        self._transport = transport

    @property
    def provider_kind(self) -> ProviderKind:
        return ProviderKind.OPENAI_COMPATIBLE

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def is_scripted(self) -> bool:
        return False

    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        task_tag: str,
        context_metadata: dict[str, Any] | None = None,
    ) -> ModelResponse:
        del task_tag
        req_timeout = self._timeout_seconds
        if isinstance(context_metadata, dict) and context_metadata.get("timeout_seconds") is not None:
            try:
                cand_to = float(context_metadata["timeout_seconds"])
                if cand_to <= 0.0:
                    raise ProviderError(
                        "OpenAI-compatible request skipped: remaining wall-clock budget <= 0s.",
                        provider_kind=self.provider_kind,
                    )
                req_timeout = min(self._timeout_seconds, cand_to)
            except (TypeError, ValueError):
                req_timeout = self._timeout_seconds
        url = f"{self._base_url}/chat/completions"
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"

        payload: dict[str, Any] = {
            "model": self._model_name,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0.0,
        }

        start_time = time.perf_counter()
        try:
            if self._http_client is not None:
                response = self._http_client.post(
                    url,
                    headers=headers,
                    json=payload,
                    timeout=req_timeout,
                )
            else:
                with httpx.Client(timeout=req_timeout, transport=self._transport) as client:
                    response = client.post(url, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            raise ProviderError(
                f"OpenAI-compatible request timed out after {req_timeout:.1f}s: {exc}",
                provider_kind=self.provider_kind,
                cause=exc,
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(
                f"OpenAI-compatible HTTP transport failure: {exc}",
                provider_kind=self.provider_kind,
                cause=exc,
            ) from exc

        latency = max(0.0, time.perf_counter() - start_time)

        if response.status_code < 200 or response.status_code >= 300:
            raise ProviderError(
                f"OpenAI-compatible endpoint returned HTTP {response.status_code}: {response.text[:300]}",
                provider_kind=self.provider_kind,
                status_code=response.status_code,
                raw_content=response.text,
            )

        try:
            body = response.json()
        except (json.JSONDecodeError, ValueError) as exc:
            raise ProviderError(
                f"OpenAI-compatible response body is not valid JSON: {exc}",
                provider_kind=self.provider_kind,
                status_code=response.status_code,
                raw_content=response.text,
                cause=exc,
            ) from exc

        if not isinstance(body, dict):
            raise ProviderError(
                "OpenAI-compatible response body must be a JSON object.",
                provider_kind=self.provider_kind,
                raw_content=response.text,
            )

        choices = body.get("choices")
        if not isinstance(choices, list) or not choices:
            raise ProviderError(
                "OpenAI-compatible response missing non-empty 'choices'.",
                provider_kind=self.provider_kind,
                raw_content=response.text,
            )

        first_choice = choices[0]
        message = first_choice.get("message") if isinstance(first_choice, dict) else None
        raw_content = message.get("content") if isinstance(message, dict) else None
        if isinstance(raw_content, list):
            parts: list[str] = []
            for item in raw_content:
                if isinstance(item, dict) and isinstance(item.get("text"), str):
                    parts.append(item["text"])
            content = "".join(parts)
        elif isinstance(raw_content, str):
            content = raw_content
        else:
            raise ProviderError(
                "OpenAI-compatible response missing string 'choices[0].message.content'.",
                provider_kind=self.provider_kind,
                raw_content=response.text,
            )

        usage_raw = body.get("usage")
        input_tokens: int | None = None
        output_tokens: int | None = None
        total_tokens: int | None = None
        estimated_cost_usd: float | None = None

        if isinstance(usage_raw, dict):
            input_tokens = _optional_nonnegative_int(usage_raw.get("prompt_tokens"))
            output_tokens = _optional_nonnegative_int(usage_raw.get("completion_tokens"))
            total_tokens = _optional_nonnegative_int(usage_raw.get("total_tokens"))
            if total_tokens is None and input_tokens is not None and output_tokens is not None:
                total_tokens = input_tokens + output_tokens

            if (
                input_tokens is not None
                and output_tokens is not None
                and self._input_cost_per_1m_usd is not None
                and self._output_cost_per_1m_usd is not None
            ):
                estimated_cost_usd = (
                    (input_tokens / 1_000_000.0) * self._input_cost_per_1m_usd
                    + (output_tokens / 1_000_000.0) * self._output_cost_per_1m_usd
                )

        usage = TokenUsage(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            estimated_cost_usd=estimated_cost_usd,
        )

        try:
            parsed_json = extract_json_payload(content, provider_kind=self.provider_kind)
        except ProviderError as exc:
            exc.usage = usage
            raise

        return ModelResponse(
            content=content,
            parsed_json=parsed_json,
            provider_kind=self.provider_kind,
            model_name=self._model_name,
            is_scripted=False,
            usage=usage,
            latency_seconds=latency,
        )
