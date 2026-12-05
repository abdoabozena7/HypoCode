"""Configuration loader supporting environment variables, .env files, and TOML config files."""

from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from pydantic import BaseModel, Field

from hypocode.contracts import InvestigationBudget, IsolationMode, ProviderKind


def find_repo_root(start: Path | None = None) -> Path:
    """Locate the HypoCode repository root directory."""
    current = (start or Path.cwd()).resolve()
    for candidate in [current, *current.parents]:
        if (candidate / "pyproject.toml").is_file() and (candidate / "src" / "hypocode").is_dir():
            return candidate
    return current


class HypoCodeConfig(BaseModel):
    """Runtime configuration resolved from config file, .env, and environment variables."""

    provider_kind: ProviderKind = ProviderKind.SCRIPTED
    model_name: str = "scripted-deterministic"
    openai_base_url: str = "https://api.openai.com/v1"
    openai_api_key: str = ""
    ollama_base_url: str = "http://localhost:11434"
    model_timeout_seconds: float = Field(default=90.0, gt=0.0)
    command_timeout_seconds: float = Field(default=30.0, gt=0.0)
    input_cost_per_1m_usd: float | None = None
    output_cost_per_1m_usd: float | None = None
    artifacts_dir: Path = Field(default_factory=lambda: find_repo_root() / "artifacts")
    datasets_dir: Path = Field(default_factory=lambda: find_repo_root() / "datasets")
    isolation_mode: IsolationMode = IsolationMode.SUBPROCESS_SANDBOX
    budget: InvestigationBudget = Field(default_factory=InvestigationBudget)

    @classmethod
    def load(
        cls,
        config_path: Path | None = None,
        env_file: Path | None = None,
        overrides: dict[str, Any] | None = None,
    ) -> "HypoCodeConfig":
        """Load configuration from optional TOML file, .env file, environment, and explicit overrides."""
        repo_root = find_repo_root()
        target_env = env_file or (repo_root / ".env")
        if target_env.is_file():
            load_dotenv(target_env, override=False)

        file_data: dict[str, Any] = {}
        target_cfg = config_path or (repo_root / "hypocode.toml")
        if target_cfg.is_file():
            with target_cfg.open("rb") as fh:
                file_data = tomllib.load(fh)

        def _env_or_file(env_key: str, file_key: str, default: Any) -> Any:
            val = os.environ.get(env_key)
            if val is not None and val.strip() != "":
                return val.strip()
            return file_data.get(file_key, default)

        def _optional_float(env_key: str, file_key: str) -> float | None:
            raw = _env_or_file(env_key, file_key, None)
            if raw is None or raw == "":
                return None
            return float(raw)

        provider_raw = _env_or_file("HYPOCODE_PROVIDER", "provider_kind", ProviderKind.SCRIPTED.value)
        model_timeout = float(_env_or_file("HYPOCODE_MODEL_TIMEOUT", "model_timeout_seconds", 90.0))
        cmd_timeout = float(_env_or_file("HYPOCODE_COMMAND_TIMEOUT", "command_timeout_seconds", 30.0))
        artifacts_raw = _env_or_file("HYPOCODE_ARTIFACTS_DIR", "artifacts_dir", str(repo_root / "artifacts"))
        datasets_raw = _env_or_file("HYPOCODE_DATASETS_DIR", "datasets_dir", str(repo_root / "datasets"))
        isolation_raw = _env_or_file(
            "HYPOCODE_ISOLATION_MODE",
            "isolation_mode",
            IsolationMode.SUBPROCESS_SANDBOX.value,
        )

        budget_dict = dict(file_data.get("budget", {}))
        budget_dict.setdefault("command_timeout_seconds", cmd_timeout)
        env_wall = os.environ.get("HYPOCODE_MAX_WALL_CLOCK_SECONDS")
        if env_wall is not None and env_wall.strip() != "":
            budget_dict["max_wall_clock_seconds"] = float(env_wall.strip())

        artifacts_path = Path(artifacts_raw)
        if not artifacts_path.is_absolute():
            artifacts_path = (repo_root / artifacts_path).resolve()

        datasets_path = Path(datasets_raw)
        if not datasets_path.is_absolute():
            datasets_path = (repo_root / datasets_path).resolve()

        payload: dict[str, Any] = {
            "provider_kind": ProviderKind(provider_raw),
            "model_name": _env_or_file("HYPOCODE_MODEL", "model_name", "scripted-deterministic"),
            "openai_base_url": _env_or_file(
                "HYPOCODE_OPENAI_BASE_URL", "openai_base_url", "https://api.openai.com/v1"
            ),
            "openai_api_key": (
                _env_or_file("HYPOCODE_OPENAI_API_KEY", "openai_api_key", "")
                or os.environ.get("OPENAI_API_KEY", "").strip()
            ),
            "ollama_base_url": _env_or_file(
                "HYPOCODE_OLLAMA_BASE_URL", "ollama_base_url", "http://localhost:11434"
            ),
            "model_timeout_seconds": model_timeout,
            "command_timeout_seconds": cmd_timeout,
            "input_cost_per_1m_usd": _optional_float("HYPOCODE_INPUT_COST_PER_1M", "input_cost_per_1m_usd"),
            "output_cost_per_1m_usd": _optional_float("HYPOCODE_OUTPUT_COST_PER_1M", "output_cost_per_1m_usd"),
            "artifacts_dir": artifacts_path,
            "datasets_dir": datasets_path,
            "isolation_mode": IsolationMode(isolation_raw),
            "budget": InvestigationBudget(**budget_dict),
        }
        if overrides:
            for k, v in overrides.items():
                if v is not None:
                    payload[k] = v
        return cls(**payload)
