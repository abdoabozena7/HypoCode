"""CLI contract tests covering datasets, run, benchmark, and replay subcommands."""

from __future__ import annotations

import json
from pathlib import Path

from hypocode.cli import main


def test_cli_datasets_list_json(capsys) -> None:
    rc = main(["datasets", "list", "--split", "development", "--json"])
    assert rc == 0
    captured = capsys.readouterr()
    items = json.loads(captured.out)
    assert len(items) == 5
    case_ids = {item["case_id"] for item in items}
    assert case_ids == {"cache-001", "parse-001", "logic-001", "config-001", "integ-001"}


def test_cli_run_and_replay_roundtrip(tmp_path: Path, capsys) -> None:
    artifacts_dir = tmp_path / "artifacts"
    patch_out = tmp_path / "exported.patch"
    report_out = tmp_path / "exported_report.json"

    rc = main(
        [
            "--artifacts-dir",
            str(artifacts_dir),
            "run",
            "--case",
            "config-001",
            "--strategy",
            "hypocode",
            "--export-patch",
            str(patch_out),
            "--export-report",
            str(report_out),
            "--quiet",
            "--json",
        ]
    )
    assert rc == 0
    run_payload = json.loads(capsys.readouterr().out)
    assert run_payload["final_status"] == "verified_fixed"
    assert run_payload["is_scripted_provider"] is True
    assert patch_out.is_file() and "cfgstack/loader.py" in patch_out.read_text(encoding="utf-8")
    assert report_out.is_file()

    run_id = run_payload["run_id"]
    rc_replay = main(
        [
            "--artifacts-dir",
            str(artifacts_dir),
            "replay",
            "--run",
            run_id,
            "--json",
        ]
    )
    assert rc_replay == 0
    replay_payload = json.loads(capsys.readouterr().out)
    assert replay_payload["is_replay"] is True
    assert replay_payload["event_count"] > 5


def test_cli_benchmark_subset(tmp_path: Path, capsys) -> None:
    artifacts_dir = tmp_path / "artifacts"
    bench_out = tmp_path / "bench_cli"
    rc = main(
        [
            "--artifacts-dir",
            str(artifacts_dir),
            "benchmark",
            "--split",
            "development",
            "--strategies",
            "all",
            "--cases",
            "integ-001",
            "--output-dir",
            str(bench_out),
            "--json",
        ]
    )
    assert rc == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["is_scripted_smoke_benchmark"] is True
    assert len(summary["strategy_metrics"]) == 3
    assert (bench_out / "report.html").is_file()


def test_config_toml_loading(tmp_path: Path) -> None:
    from hypocode.config import HypoCodeConfig

    custom_toml = tmp_path / "custom_hypocode.toml"
    custom_toml.write_text(
        'provider_kind = "openai_compatible"\n'
        'model_name = "gpt-4.1"\n'
        'model_timeout_seconds = 120.0\n'
        '[budget]\n'
        'max_experiments = 8\n',
        encoding="utf-8",
    )
    cfg = HypoCodeConfig.load(config_path=custom_toml, env_file=tmp_path / "nonexistent.env")
    assert cfg.provider_kind.value == "openai_compatible"
    assert cfg.model_name == "gpt-4.1"
    assert cfg.model_timeout_seconds == 120.0
    assert cfg.budget.max_experiments == 8

