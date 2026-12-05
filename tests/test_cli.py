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


def test_cli_doctor_json(capsys) -> None:
    rc = main(["doctor", "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["pep578_audit_sandbox_supported"] is True
    assert payload["git_available"] is True
    assert payload["datasets_total"] == 28


def test_cli_web_static_export_and_live_http_api(tmp_path: Path) -> None:
    import threading
    import httpx
    from hypocode.config import HypoCodeConfig
    from hypocode.web.workbench import make_workbench_http_server

    static_html = tmp_path / "docs" / "index.html"
    rc = main(["web", "--export-static", str(static_html)])
    assert rc == 0
    assert static_html.is_file()
    html_text = static_html.read_text(encoding="utf-8")
    assert "HypoCode — Hypothesis-Driven Scientific Debugging Agent" in html_text
    assert "STATIC HOSTED DEMO BUNDLE" in html_text

    cfg = HypoCodeConfig.load(overrides={"artifacts_dir": tmp_path / "web_artifacts"})
    server = make_workbench_http_server(cfg, host="127.0.0.1", port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=30.0) as client:
            health = client.get("/api/health?echo=ready")
            assert health.status_code == 200
            assert health.json()["echo"] == "ready"

            run_resp = client.post(
                "/api/run",
                json={
                    "case_id": "cache-001",
                    "strategy": "hypocode",
                    "provider_kind": "scripted",
                    "model_name": "scripted-deterministic",
                },
            )
            assert run_resp.status_code == 200
            body = run_resp.json()
            assert body["ok"] is True
            assert body["run_entry"]["report"]["final_status"] == "verified_fixed"
            assert body["run_entry"]["report"]["is_scripted_provider"] is True
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3.0)


def test_non_loopback_workbench_requires_docker_isolation_and_pr_triage_export(tmp_path: Path) -> None:
    import pytest
    from hypocode.cli import main
    from hypocode.config import HypoCodeConfig
    from hypocode.contracts import IsolationMode
    from hypocode.web.workbench import make_workbench_http_server

    cfg_subproc = HypoCodeConfig.load(
        overrides={"isolation_mode": IsolationMode.SUBPROCESS_SANDBOX, "artifacts_dir": tmp_path / "art"}
    )
    with pytest.raises(ValueError, match="docker_none_net"):
        make_workbench_http_server(cfg_subproc, host="0.0.0.0", port=0)

    pr_md = tmp_path / "triage_brief.md"
    rc = main(
        [
            "--provider",
            "scripted",
            "--artifacts-dir",
            str(tmp_path / "art"),
            "run",
            "--case",
            "cache-001",
            "--strategy",
            "hypocode",
            "--export-pr-report",
            str(pr_md),
            "--quiet",
        ]
    )
    assert rc == 0
    assert pr_md.is_file()
    brief = pr_md.read_text(encoding="utf-8")
    assert "HypoCode Diagnostic Triage Brief" in brief
    assert "VERIFIED FIXED" in brief
    assert "Hypothesis Elimination & Root-Cause Localization" in brief




