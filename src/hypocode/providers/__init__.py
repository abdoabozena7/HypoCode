"""Model provider factory, live endpoint discovery, and public exports."""

from __future__ import annotations

import httpx

from hypocode.config import HypoCodeConfig
from hypocode.contracts import ModelProviderProtocol, ProviderKind
from hypocode.providers.base import ModelProvider, ProviderError, extract_json_payload
from hypocode.providers.dev_smoke_scripts import register_development_smoke_scripts
from hypocode.providers.ollama import OllamaProvider
from hypocode.providers.openai_compat import OpenAICompatibleProvider
from hypocode.providers.scripted import ScriptedProvider

_PREFERRED_LOCAL_MODEL_PREFIXES: tuple[str, ...] = (
    "gemma4",
    "qwen2.5-coder:14b",
    "qwen2.5-coder:7b",
    "qwen2.5-coder",
    "deepseek-coder",
    "codestral",
    "qwen3",
    "llama3",
)


def discover_ollama_models(
    base_url: str = "http://localhost:11434",
    timeout_seconds: float = 2.0,
) -> list[str]:
    """Query a local Ollama daemon for installed model tags, ranked for code debugging."""
    url = f"{base_url.rstrip('/')}/api/tags"
    try:
        with httpx.Client(timeout=timeout_seconds) as client:
            resp = client.get(url)
        if resp.status_code != 200:
            return []
        body = resp.json()
    except Exception:
        return []

    raw_models = body.get("models") if isinstance(body, dict) else None
    if not isinstance(raw_models, list):
        return []

    names: list[str] = []
    for item in raw_models:
        if isinstance(item, dict) and isinstance(item.get("name"), str) and item["name"].strip():
            names.append(item["name"].strip())

    def _rank_key(tag: str) -> tuple[int, str]:
        low = tag.lower()
        for idx, pref in enumerate(_PREFERRED_LOCAL_MODEL_PREFIXES):
            if low.startswith(pref):
                return (idx, tag)
        return (len(_PREFERRED_LOCAL_MODEL_PREFIXES), tag)

    return sorted(names, key=_rank_key)


def resolve_auto_provider_spec(
    config: HypoCodeConfig,
    *,
    probe_timeout_seconds: float = 2.0,
) -> tuple[ProviderKind, str]:
    """Resolve ``ProviderKind.AUTO`` to the strongest available real model provider."""
    explicit_model = (
        config.model_name.strip()
        if config.model_name.strip() not in ("", "scripted-deterministic", "auto")
        else ""
    )
    if config.openai_api_key.strip():
        return (ProviderKind.OPENAI_COMPATIBLE, explicit_model or "gpt-4.1")

    local_models = discover_ollama_models(
        base_url=config.ollama_base_url,
        timeout_seconds=probe_timeout_seconds,
    )
    if local_models:
        if explicit_model and explicit_model in local_models:
            return (ProviderKind.OLLAMA, explicit_model)
        return (ProviderKind.OLLAMA, explicit_model or local_models[0])

    return (ProviderKind.SCRIPTED, "scripted-deterministic")


def create_provider(
    config: HypoCodeConfig,
    *,
    register_dev_smoke: bool = True,
) -> ModelProviderProtocol:
    """Instantiate the configured ``ModelProviderProtocol`` implementation."""
    resolved_kind = config.provider_kind
    resolved_model = config.model_name
    if resolved_kind == ProviderKind.AUTO:
        resolved_kind, resolved_model = resolve_auto_provider_spec(config)

    if resolved_kind == ProviderKind.OLLAMA:
        if resolved_model in ("", "scripted-deterministic", "auto"):
            discovered = discover_ollama_models(config.ollama_base_url)
            resolved_model = discovered[0] if discovered else "gemma4:e4b"
        return OllamaProvider(
            model_name=resolved_model,
            base_url=config.ollama_base_url,
            timeout_seconds=config.model_timeout_seconds,
        )
    if resolved_kind == ProviderKind.OPENAI_COMPATIBLE:
        if resolved_model in ("", "scripted-deterministic", "auto"):
            resolved_model = "gpt-4.1"
        return OpenAICompatibleProvider(
            model_name=resolved_model,
            base_url=config.openai_base_url,
            api_key=config.openai_api_key,
            timeout_seconds=config.model_timeout_seconds,
            input_cost_per_1m_usd=config.input_cost_per_1m_usd,
            output_cost_per_1m_usd=config.output_cost_per_1m_usd,
        )
    if resolved_kind == ProviderKind.SCRIPTED:
        prov = ScriptedProvider(model_name=resolved_model)
        if register_dev_smoke:
            register_development_smoke_scripts(prov)
        return prov
    raise ValueError(f"Unsupported provider kind: {config.provider_kind!r}")


__all__ = [
    "ModelProvider",
    "OllamaProvider",
    "OpenAICompatibleProvider",
    "ProviderError",
    "ScriptedProvider",
    "create_provider",
    "discover_ollama_models",
    "extract_json_payload",
    "resolve_auto_provider_spec",
]
