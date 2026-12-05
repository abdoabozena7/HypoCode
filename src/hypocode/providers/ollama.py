"""Local Ollama HTTP model provider implementation."""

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


class OllamaProvider(ModelProvider):
    """HTTP client for local Ollama ``/api/chat`` JSON completions."""

    _LEARNED_MODEL_OPTIONS: dict[tuple[str, str], dict[str, Any]] = {}

    def __init__(
        self,
        model_name: str,
        base_url: str = "http://localhost:11434",
        timeout_seconds: float = 90.0,
        think: bool = False,
        http_client: httpx.Client | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._model_name = model_name
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds
        self._think = think
        self._http_client = http_client
        self._transport = transport

    @property
    def provider_kind(self) -> ProviderKind:
        return ProviderKind.OLLAMA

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
        url = f"{self._base_url}/api/chat"
        cache_key = (self._base_url, self._model_name)
        use_option_cache = self._http_client is None and self._transport is None
        base_opts: dict[str, Any] = {
            "temperature": 0.0,
            "num_ctx": 6144,
            "num_predict": 1536,
            "repeat_penalty": 1.1,
            "use_mmap": True,
        }
        if use_option_cache and cache_key in self._LEARNED_MODEL_OPTIONS:
            base_opts.update(self._LEARNED_MODEL_OPTIONS[cache_key])

        payload: dict[str, Any] = {
            "model": self._model_name,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "format": "json",
            "stream": False,
            "think": self._think,
            "options": dict(base_opts),
        }

        req_timeout = self._timeout_seconds
        if isinstance(context_metadata, dict) and context_metadata.get("timeout_seconds") is not None:
            try:
                cand_to = float(context_metadata["timeout_seconds"])
                if cand_to <= 0.0:
                    raise ProviderError(
                        "Ollama request skipped: remaining wall-clock budget <= 0s.",
                        provider_kind=self.provider_kind,
                    )
                req_timeout = min(self._timeout_seconds, cand_to)
            except (TypeError, ValueError):
                req_timeout = self._timeout_seconds

        start_time = time.perf_counter()

        def _post_chat(req_payload: dict[str, Any]) -> httpx.Response:
            if self._http_client is not None:
                return self._http_client.post(url, json=req_payload, timeout=req_timeout)
            with httpx.Client(timeout=req_timeout, transport=self._transport) as client:
                return client.post(url, json=payload if req_payload is payload else req_payload)

        def _is_oom_500(resp: httpx.Response) -> bool:
            if resp.status_code != 500:
                return False
            low = resp.text.lower()
            return (
                "out of memory" in low
                or "out-of-memory" in low
                or "failed to allocate" in low
                or "bad_alloc" in low
                or "0xc0000409" in low
            )

        try:
            response = _post_chat(payload)
            if _is_oom_500(response):
                # Automatic hybrid GPU/RAM split discovery for 4GB-8GB consumer GPUs
                for fallback_gpu, fallback_ctx in (
                    (38, 6144),
                    (24, 6144),
                    (18, 6144),
                    (12, 6144),
                    (8, 4096),
                    (0, 4096),
                ):
                    oom_payload = {
                        **payload,
                        "options": {
                            **base_opts,
                            "num_gpu": fallback_gpu,
                            "num_ctx": fallback_ctx,
                        },
                    }
                    response = _post_chat(oom_payload)
                    if not _is_oom_500(response):
                        learned = {"num_gpu": fallback_gpu, "num_ctx": fallback_ctx}
                        base_opts.update(learned)
                        if use_option_cache:
                            self._LEARNED_MODEL_OPTIONS[cache_key] = learned
                        break
            elif use_option_cache and 200 <= response.status_code < 300 and cache_key not in self._LEARNED_MODEL_OPTIONS:
                self._LEARNED_MODEL_OPTIONS[cache_key] = {}
            if response.status_code == 500 and "token repeat limit" in response.text.lower():
                retry_payload = {
                    **payload,
                    "options": {
                        **base_opts,
                        "temperature": 0.2,
                        "repeat_penalty": 1.2,
                    },
                }
                response = _post_chat(retry_payload)
        except httpx.TimeoutException as exc:
            raise ProviderError(
                f"Ollama request timed out after {req_timeout:.1f}s: {exc}",
                provider_kind=self.provider_kind,
                cause=exc,
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(
                f"Ollama HTTP transport failure: {exc}",
                provider_kind=self.provider_kind,
                cause=exc,
            ) from exc

        latency = max(0.0, time.perf_counter() - start_time)

        if response.status_code < 200 or response.status_code >= 300:
            raise ProviderError(
                f"Ollama returned HTTP {response.status_code}: {response.text[:300]}",
                provider_kind=self.provider_kind,
                status_code=response.status_code,
                raw_content=response.text,
            )

        try:
            body = response.json()
        except (json.JSONDecodeError, ValueError) as exc:
            raise ProviderError(
                f"Ollama response body is not valid JSON: {exc}",
                provider_kind=self.provider_kind,
                status_code=response.status_code,
                raw_content=response.text,
                cause=exc,
            ) from exc

        if not isinstance(body, dict):
            raise ProviderError(
                "Ollama response body must be a JSON object.",
                provider_kind=self.provider_kind,
                raw_content=response.text,
            )

        message_obj = body.get("message")
        content = message_obj.get("content") if isinstance(message_obj, dict) else body.get("response")
        if not isinstance(content, str):
            raise ProviderError(
                "Ollama response missing string 'message.content'.",
                provider_kind=self.provider_kind,
                raw_content=response.text,
            )

        input_tokens = _optional_nonnegative_int(body.get("prompt_eval_count"))
        output_tokens = _optional_nonnegative_int(body.get("eval_count"))
        total_tokens = (
            input_tokens + output_tokens
            if input_tokens is not None and output_tokens is not None
            else None
        )

        usage = TokenUsage(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            estimated_cost_usd=None,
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
