"""Deterministic unit tests for model providers, JSON extraction, and factory configuration."""

from __future__ import annotations

import json

import httpx
import pytest

from hypocode.config import HypoCodeConfig
from hypocode.contracts import ModelProviderProtocol, ProviderKind
from hypocode.providers import (
    OllamaProvider,
    OpenAICompatibleProvider,
    ProviderError,
    ScriptedProvider,
    create_provider,
    extract_json_payload,
)


def test_extract_json_payload_handles_fences_prose_and_errors() -> None:
    assert extract_json_payload('{"ok": true}') == {"ok": True}
    assert extract_json_payload("```json\n[1, 2, 3]\n```") == [1, 2, 3]
    assert extract_json_payload('Here is the result:\n```JSON\n{"id": "H1"}\n```\nDone.') == {
        "id": "H1"
    }
    assert extract_json_payload('Note: {"a": 1} trailing') == {"a": 1}

    with pytest.raises(ProviderError):
        extract_json_payload("   ")
    with pytest.raises(ProviderError):
        extract_json_payload("not json at all")
    with pytest.raises(ProviderError):
        extract_json_payload("42")


def test_scripted_provider_flags_null_tokens_queues_and_handlers() -> None:
    provider = ScriptedProvider(
        responses=[
            {"step": 1},
            '```json\n{"step": 2}\n```',
        ]
    )
    assert provider.provider_kind == ProviderKind.SCRIPTED
    assert provider.is_scripted is True

    r1 = provider.complete_json("sys", "usr", task_tag="custom")
    assert r1.is_scripted is True
    assert r1.parsed_json == {"step": 1}
    assert r1.usage.input_tokens is None
    assert r1.usage.output_tokens is None
    assert r1.usage.total_tokens is None
    assert r1.usage.estimated_cost_usd is None

    r2 = provider.complete_json("sys", "usr", task_tag="custom")
    assert r2.parsed_json == {"step": 2}

    # Case-specific script handler
    provider.register_case_script(
        "case-alpha",
        lambda _s, _u, tag, meta: {"case": meta["case_id"], "tag": tag},
    )
    r3 = provider.complete_json(
        "sys",
        "usr",
        task_tag="generate_hypotheses",
        context_metadata={"case_id": "case-alpha"},
    )
    assert r3.parsed_json == {"case": "case-alpha", "tag": "generate_hypotheses"}

    # Scripted exception surfaces as typed ProviderError
    provider.enqueue_response(RuntimeError("simulated network disconnect"))
    with pytest.raises(ProviderError, match="simulated network disconnect"):
        provider.complete_json("sys", "usr", task_tag="custom")


def test_scripted_provider_in_memory_code_inspection_fallback() -> None:
    provider = ScriptedProvider()
    meta = {
        "case_id": "discount-bug",
        "bug_report": "apply_discount adds discount instead of subtracting it from price.",
        "reproduction_output": 'File "billing.py", line 2, in apply_discount\nAssertionError: assert 120 == 80',
        "file_list": ["billing.py", "tests/test_billing.py"],
        "workspace_files": {
            "billing.py": "def apply_discount(price, discount):\n    return price + discount\n"
        },
    }
    hyp_resp = provider.complete_json("sys", "usr", task_tag="generate_hypotheses", context_metadata=meta)
    assert hyp_resp.is_scripted is True
    assert hyp_resp.usage.total_tokens is None
    assert isinstance(hyp_resp.parsed_json, dict)
    assert len(hyp_resp.parsed_json["hypotheses"]) >= 1
    assert hyp_resp.parsed_json["hypotheses"][0]["suspected_files"] == ["billing.py"]

    meta["hypotheses"] = hyp_resp.parsed_json["hypotheses"]
    meta["supported_hypothesis"] = hyp_resp.parsed_json["hypotheses"][0]
    repair_resp = provider.complete_json("sys", "usr", task_tag="propose_repair", context_metadata=meta)
    assert isinstance(repair_resp.parsed_json, dict)
    assert repair_resp.parsed_json["file_path"] == "billing.py"
    assert "-" in repair_resp.parsed_json["new_text"]


def test_ollama_provider_tokens_null_handling_and_errors() -> None:
    captured_requests: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        captured_requests.append(body)
        if request.url.path == "/api/chat":
            if body["messages"][1]["content"] == "with_tokens":
                return httpx.Response(
                    200,
                    json={
                        "message": {"role": "assistant", "content": '{"hypotheses": []}'},
                        "prompt_eval_count": 120,
                        "eval_count": 45,
                    },
                )
            if body["messages"][1]["content"] == "missing_tokens":
                return httpx.Response(
                    200,
                    json={"message": {"role": "assistant", "content": '{"hypotheses": []}'}},
                )
            if body["messages"][1]["content"] == "bad_json":
                return httpx.Response(
                    200,
                    json={"message": {"role": "assistant", "content": "not valid json"}},
                )
            if body["messages"][1]["content"] == "timeout":
                raise httpx.ReadTimeout("read timed out", request=request)
            return httpx.Response(503, text="model overloaded")
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    provider = OllamaProvider(
        model_name="qwen2.5-coder:7b",
        base_url="http://localhost:11434",
        timeout_seconds=5.0,
        transport=transport,
    )
    assert provider.provider_kind == ProviderKind.OLLAMA
    assert provider.is_scripted is False

    res_tokens = provider.complete_json("sys", "with_tokens", task_tag="generate_hypotheses")
    assert captured_requests[0]["format"] == "json"
    assert captured_requests[0]["stream"] is False
    assert res_tokens.is_scripted is False
    assert res_tokens.usage.input_tokens == 120
    assert res_tokens.usage.output_tokens == 45
    assert res_tokens.usage.total_tokens == 165
    assert res_tokens.usage.estimated_cost_usd is None

    res_null = provider.complete_json("sys", "missing_tokens", task_tag="generate_hypotheses")
    assert res_null.usage.input_tokens is None
    assert res_null.usage.output_tokens is None
    assert res_null.usage.total_tokens is None

    with pytest.raises(ProviderError, match="parse valid JSON"):
        provider.complete_json("sys", "bad_json", task_tag="generate_hypotheses")

    with pytest.raises(ProviderError, match="timed out"):
        provider.complete_json("sys", "timeout", task_tag="generate_hypotheses")

    with pytest.raises(ProviderError, match="HTTP 503"):
        provider.complete_json("sys", "server_err", task_tag="generate_hypotheses")


def test_openai_compatible_provider_auth_usage_cost_and_errors() -> None:
    auth_headers: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        auth_headers.append(request.headers.get("Authorization", ""))
        body = json.loads(request.content.decode("utf-8"))
        prompt = body["messages"][1]["content"]
        if prompt == "full_usage":
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": '```json\n{"ok": true}\n```'}}],
                    "usage": {
                        "prompt_tokens": 1000,
                        "completion_tokens": 500,
                        "total_tokens": 1500,
                    },
                },
            )
        if prompt == "no_usage":
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": '{"ok": true}'}}]},
            )
        if prompt == "timeout":
            raise httpx.ConnectTimeout("connect timed out", request=request)
        return httpx.Response(401, text="invalid api key")

    transport = httpx.MockTransport(handler)
    provider_with_cost = OpenAICompatibleProvider(
        model_name="gpt-4o-mini",
        base_url="https://api.example.com/v1",
        api_key="sk-test-token",
        timeout_seconds=10.0,
        input_cost_per_1m_usd=2.0,
        output_cost_per_1m_usd=8.0,
        transport=transport,
    )
    res = provider_with_cost.complete_json("sys", "full_usage", task_tag="plan_experiments")
    assert auth_headers[0] == "Bearer sk-test-token"
    assert res.is_scripted is False
    assert res.parsed_json == {"ok": True}
    assert res.usage.input_tokens == 1000
    assert res.usage.output_tokens == 500
    assert res.usage.total_tokens == 1500
    assert res.usage.estimated_cost_usd == pytest.approx(0.002 + 0.004)

    # Without configured pricing, estimated_cost_usd must stay None.
    provider_no_cost = OpenAICompatibleProvider(
        model_name="gpt-4o-mini",
        base_url="https://api.example.com/v1",
        api_key="sk-test-token",
        transport=transport,
    )
    res_no_cost = provider_no_cost.complete_json("sys", "full_usage", task_tag="plan_experiments")
    assert res_no_cost.usage.input_tokens == 1000
    assert res_no_cost.usage.estimated_cost_usd is None

    res_no_usage = provider_no_cost.complete_json("sys", "no_usage", task_tag="plan_experiments")
    assert res_no_usage.usage.input_tokens is None
    assert res_no_usage.usage.output_tokens is None
    assert res_no_usage.usage.total_tokens is None
    assert res_no_usage.usage.estimated_cost_usd is None

    with pytest.raises(ProviderError, match="timed out"):
        provider_no_cost.complete_json("sys", "timeout", task_tag="plan_experiments")

    with pytest.raises(ProviderError, match="HTTP 401"):
        provider_no_cost.complete_json("sys", "unauth", task_tag="plan_experiments")


def test_create_provider_factory() -> None:
    cfg_scripted = HypoCodeConfig(provider_kind=ProviderKind.SCRIPTED, model_name="scripted-v1")
    p_scripted = create_provider(cfg_scripted)
    assert isinstance(p_scripted, ScriptedProvider)
    assert p_scripted.is_scripted is True

    cfg_ollama = HypoCodeConfig(provider_kind=ProviderKind.OLLAMA, model_name="llama3.1")
    p_ollama = create_provider(cfg_ollama)
    assert isinstance(p_ollama, OllamaProvider)
    assert p_ollama.is_scripted is False

    cfg_openai = HypoCodeConfig(provider_kind=ProviderKind.OPENAI_COMPATIBLE, model_name="gpt-4o")
    p_openai = create_provider(cfg_openai)
    assert isinstance(p_openai, OpenAICompatibleProvider)
    assert p_openai.is_scripted is False
    assert isinstance(p_scripted, ModelProviderProtocol)
    assert isinstance(p_ollama, ModelProviderProtocol)
    assert isinstance(p_openai, ModelProviderProtocol)


def test_think_blocks_trailing_commas_and_auto_provider_resolution(monkeypatch: pytest.MonkeyPatch) -> None:
    import hypocode.providers as prov_mod

    parsed = extract_json_payload('<think>\nLet me analyze...\n</think>\n{"id": "H1", "items": [1, 2, ], }')
    assert parsed == {"id": "H1", "items": [1, 2]}

    # 1. Auto resolves to OpenAI-compatible when API key is configured
    cfg_auto_key = HypoCodeConfig(provider_kind=ProviderKind.AUTO, openai_api_key="sk-live")
    p_auto_openai = create_provider(cfg_auto_key)
    assert isinstance(p_auto_openai, OpenAICompatibleProvider)
    assert p_auto_openai.model_name == "gpt-4.1"

    # 2. Auto resolves to ranked local Ollama model when Ollama daemon has models
    monkeypatch.setattr(
        prov_mod,
        "discover_ollama_models",
        lambda *_a, **_kw: ["gemma4:e4b", "qwen2.5-coder:3b"],
    )
    cfg_auto_ollama = HypoCodeConfig(provider_kind=ProviderKind.AUTO, openai_api_key="")
    p_auto_ollama = create_provider(cfg_auto_ollama)
    assert isinstance(p_auto_ollama, OllamaProvider)
    assert p_auto_ollama.model_name == "gemma4:e4b"

