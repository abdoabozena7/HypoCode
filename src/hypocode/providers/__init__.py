"""Model provider factory and public exports."""

from __future__ import annotations

from hypocode.config import HypoCodeConfig
from hypocode.contracts import ModelProviderProtocol, ProviderKind
from hypocode.providers.base import ModelProvider, ProviderError, extract_json_payload
from hypocode.providers.ollama import OllamaProvider
from hypocode.providers.openai_compat import OpenAICompatibleProvider
from hypocode.providers.dev_smoke_scripts import register_development_smoke_scripts
from hypocode.providers.scripted import ScriptedProvider


def create_provider(
    config: HypoCodeConfig,
    *,
    register_dev_smoke: bool = True,
) -> ModelProviderProtocol:
    """Instantiate the configured ``ModelProviderProtocol`` implementation."""
    if config.provider_kind == ProviderKind.OLLAMA:
        return OllamaProvider(
            model_name=config.model_name,
            base_url=config.ollama_base_url,
            timeout_seconds=config.model_timeout_seconds,
        )
    if config.provider_kind == ProviderKind.OPENAI_COMPATIBLE:
        return OpenAICompatibleProvider(
            model_name=config.model_name,
            base_url=config.openai_base_url,
            api_key=config.openai_api_key,
            timeout_seconds=config.model_timeout_seconds,
            input_cost_per_1m_usd=config.input_cost_per_1m_usd,
            output_cost_per_1m_usd=config.output_cost_per_1m_usd,
        )
    if config.provider_kind == ProviderKind.SCRIPTED:
        prov = ScriptedProvider(model_name=config.model_name)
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
    "extract_json_payload",
]
