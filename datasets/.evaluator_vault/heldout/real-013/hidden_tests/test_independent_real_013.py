from collections import OrderedDict
import json
import locale
from pathlib import Path

from cookiecutter import generate


def test_generate_context_preserves_multilingual_utf8_characters(tmp_path: Path) -> None:
    ctx_path = tmp_path / "multilingual_ctx.json"
    payload = OrderedDict(
        [
            ("author_name", "Łukasz Żółć"),
            ("project_title", "日本語テンプレート"),
            ("city", "München — café"),
        ]
    )
    ctx_path.write_bytes(json.dumps(payload, ensure_ascii=False).encode("utf-8"))

    result = generate.generate_context(context_file=str(ctx_path))
    assert "multilingual_ctx" in result
    inner = result["multilingual_ctx"]
    assert isinstance(inner, OrderedDict)
    assert list(inner.items()) == list(payload.items())


def test_generate_context_utf8_with_default_and_extra_context_overrides(tmp_path: Path) -> None:
    ctx_path = tmp_path / "override_utf8.json"
    payload = OrderedDict(
        [
            ("maintainer", "Renée Sørensen"),
            ("license", ["MIT", "BSD-3", "Apache-2.0"]),
            ("summary", "Grüße aus Zürich"),
        ]
    )
    ctx_path.write_bytes(json.dumps(payload, ensure_ascii=False).encode("utf-8"))

    result = generate.generate_context(
        context_file=str(ctx_path),
        default_context={"license": "Apache-2.0"},
        extra_context={"summary": "Édition spéciale"},
    )
    inner = result["override_utf8"]
    assert inner["maintainer"] == "Renée Sørensen"
    assert inner["license"] == ["Apache-2.0", "MIT", "BSD-3"]
    assert inner["summary"] == "Édition spéciale"


def test_generate_context_uses_explicit_utf8_regardless_of_preferred_encoding(
    tmp_path: Path,
    monkeypatch,
) -> None:
    ctx_path = tmp_path / "strict_utf8.json"
    ctx_path.write_bytes('{"greeting": "Привет мир — こんにちは"}'.encode("utf-8"))
    monkeypatch.setattr(locale, "getpreferredencoding", lambda *_args, **_kwargs: "ascii")

    result = generate.generate_context(context_file=str(ctx_path))
    assert result["strict_utf8"]["greeting"] == "Привет мир — こんにちは"
