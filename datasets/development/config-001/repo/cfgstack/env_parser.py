from __future__ import annotations

from typing import Any, Mapping

_BOOL_MAP = {
    "1": True,
    "true": True,
    "yes": True,
    "on": True,
    "0": False,
    "false": False,
    "no": False,
    "off": False,
}


def _parse_bool(raw: str) -> bool:
    key = raw.strip().lower()
    if key not in _BOOL_MAP:
        raise ValueError(f"Invalid boolean setting: {raw!r}")
    return _BOOL_MAP[key]


def _parse_csv_list(raw: str) -> list[str]:
    stripped = raw.strip()
    if stripped == "":
        return []
    return [item.strip() for item in stripped.split(",") if item.strip()]


def parse_env_layer(environ: Mapping[str, str], prefix: str = "APP_") -> dict[str, Any]:
    parsed: dict[str, Any] = {}
    if f"{prefix}SERVICE_NAME" in environ:
        parsed["service_name"] = environ[f"{prefix}SERVICE_NAME"].strip()
    if f"{prefix}VERIFY_SSL" in environ:
        parsed["verify_ssl"] = _parse_bool(environ[f"{prefix}VERIFY_SSL"])
    if f"{prefix}MAX_RETRIES" in environ:
        parsed["max_retries"] = int(environ[f"{prefix}MAX_RETRIES"].strip())
    if f"{prefix}TIMEOUT_SECONDS" in environ:
        parsed["timeout_seconds"] = float(environ[f"{prefix}TIMEOUT_SECONDS"].strip())
    if f"{prefix}CORS_ORIGINS" in environ:
        parsed["cors_origins"] = _parse_csv_list(environ[f"{prefix}CORS_ORIGINS"])
    return parsed
