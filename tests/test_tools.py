"""Comprehensive integration tests for WorkspaceToolExecutor and all 11 HypoCode tools."""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest

from hypocode.config import find_repo_root
from hypocode.contracts import IsolationMode, ToolExecutorProtocol, ToolName
from hypocode.tools import WorkspaceToolExecutor
from hypocode.workspace import ArtifactStore, WorkspaceManager
from hypocode.workspace.manager import safe_rmtree


@pytest.fixture()
def tool_env() -> Iterator[tuple[WorkspaceToolExecutor, WorkspaceManager, ArtifactStore, Path]]:
    """Provision an isolated WorkspaceManager + ArtifactStore + WorkspaceToolExecutor on a real Python project."""
    base = find_repo_root() / ".hypocode_tmp" / "pytest_tools"
    case_dir = base / f"case_{uuid.uuid4().hex[:10]}"
    src_dir = case_dir / "buggy_repo"
    (src_dir / "src" / " demo_calc".strip()).mkdir(parents=True)
    (src_dir / "tests").mkdir(parents=True)

    (src_dir / "src" / "demo_calc" / "__init__.py").write_text(
        "from .ops import divide, weighted_mean\n\n__all__ = ['divide', 'weighted_mean']\n",
        encoding="utf-8",
    )
    (src_dir / "src" / "demo_calc" / "ops.py").write_text(
        "def divide(a: float, b: float) -> float:\n"
        "    if b == 0:\n"
        "        raise ZeroDivisionError('division by zero')\n"
        "    return a * b  # BUG: multiplies instead of dividing\n\n\n"
        "def weighted_mean(values: list[float], weights: list[float]) -> float:\n"
        "    total_w = sum(weights)\n"
        "    return sum(v * w for v, w in zip(values, weights)) / total_w\n",
        encoding="utf-8",
    )
    (src_dir / "tests" / "test_ops.py").write_text(
        "import pytest\n"
        "from demo_calc import divide, weighted_mean\n\n\n"
        "def test_divide_basic() -> None:\n"
        "    assert divide(10.0, 2.0) == 5.0\n\n\n"
        "def test_weighted_mean() -> None:\n"
        "    assert weighted_mean([2.0, 4.0], [1.0, 3.0]) == 3.5\n",
        encoding="utf-8",
    )

    wm = WorkspaceManager(src_dir, work_root=case_dir / "workspaces", run_id="test_run")
    store = ArtifactStore(case_dir / "artifacts")
    executor = WorkspaceToolExecutor(
        workspace_manager=wm,
        artifact_store=store,
        default_timeout_seconds=15.0,
        max_context_output_chars=12000,
        isolation_mode=IsolationMode.SUBPROCESS_SANDBOX,
        block_network_in_subprocesses=True,
    )
    try:
        yield executor, wm, store, case_dir
    finally:
        wm.cleanup()
        safe_rmtree(case_dir)
        try:
            base.rmdir()
        except OSError:
            pass


class TestProtocolAndDiscoveryTools:
    def test_implements_protocol_and_lists_reads_searches_files(
        self, tool_env: tuple[WorkspaceToolExecutor, WorkspaceManager, ArtifactStore, Path]
    ) -> None:
        executor, wm, store, _ = tool_env
        assert isinstance(executor, ToolExecutorProtocol)
        assert executor.workspace_path == wm.workspace_path
        assert executor.artifacts_dir == store.artifacts_dir

        # 1. list_files hides .git and .hypocode_probes by default
        res_list = executor.execute(ToolName.LIST_FILES, {"directory": ".", "pattern": "*.py", "max_depth": 4})
        assert res_list.succeeded
        listed = res_list.stdout.splitlines()
        assert "src/demo_calc/__init__.py" in listed
        assert "src/demo_calc/ops.py" in listed
        assert "tests/test_ops.py" in listed
        assert not any(".git" in p for p in listed)
        assert executor.get_artifact(res_list.evidence_artifact_ref).raw_stdout == res_list.stdout

        # 2. read_file returns 1-based line numbers
        res_read = executor.execute(
            ToolName.READ_FILE,
            {"file_path": "src/demo_calc/ops.py", "start_line": 1, "end_line": 4},
        )
        assert res_read.succeeded
        read_lines = res_read.stdout.splitlines()
        assert len(read_lines) == 4
        assert read_lines[0].startswith("1: def divide(")
        assert read_lines[3].startswith("4:     return a * b")

        # 3. search_code returns file:line: content
        res_search = executor.execute(
            ToolName.SEARCH_CODE,
            {"pattern": r"def\s+weighted_mean", "directory": "src", "file_glob": "*.py"},
        )
        assert res_search.succeeded
        assert "src/demo_calc/ops.py:7: def weighted_mean" in res_search.stdout

        # Case-insensitive search
        res_ci = executor.execute(
            ToolName.SEARCH_CODE,
            {"pattern": "bug: multiplies", "case_sensitive": False},
        )
        assert res_ci.succeeded
        assert "src/demo_calc/ops.py:4:" in res_ci.stdout

    def test_path_traversal_and_invalid_inputs_persist_error_artifacts(
        self, tool_env: tuple[WorkspaceToolExecutor, WorkspaceManager, ArtifactStore, Path]
    ) -> None:
        executor, _, store, _ = tool_env

        for tool, bad_args in [
            (ToolName.READ_FILE, {"file_path": "../../outside.txt"}),
            (ToolName.READ_FILE, {"file_path": ".git/HEAD"}),
            (ToolName.READ_FILE, {"file_path": ".evaluator_vault/evaluator.json"}),
            (ToolName.LIST_FILES, {"directory": "../.."}),
            (ToolName.SEARCH_CODE, {"pattern": "[unclosed_regex"}),
        ]:
            result = executor.execute(tool, bad_args)
            assert not result.succeeded
            assert result.exit_status != 0
            assert result.error_info is not None
            # Artifact MUST still be persisted on validation failure
            art = store.load(result.evidence_artifact_ref)
            assert art.exit_status == result.exit_status
            assert art.error_info == result.error_info


class TestPatchAndVerificationInvariants:
    def test_single_multi_and_unified_diff_patches_with_verification_and_tests(
        self, tool_env: tuple[WorkspaceToolExecutor, WorkspaceManager, ArtifactStore, Path]
    ) -> None:
        executor, wm, _, _ = tool_env

        # Initially bug causes test failure
        fail_test = executor.execute(ToolName.RUN_TESTS, {"target": "tests/test_ops.py::test_divide_basic"})
        assert fail_test.exit_status != 0
        assert not fail_test.succeeded

        # Apply single search/replace patch
        patch_res = executor.execute(
            ToolName.APPLY_PATCH,
            {
                "file_path": "src/demo_calc/ops.py",
                "old_text": "    return a * b  # BUG: multiplies instead of dividing",
                "new_text": "    return a / b",
            },
        )
        assert patch_res.succeeded
        assert patch_res.affected_files == ["src/demo_calc/ops.py"]
        art = executor.get_artifact(patch_res.evidence_artifact_ref)
        assert art.git_diff_after is not None
        assert "-    return a * b" in art.git_diff_after
        assert "+    return a / b" in art.git_diff_after

        # Confirm inspect_git_diff & snapshot_diff reflect change
        diff_res = executor.execute(ToolName.INSPECT_GIT_DIFF, {"stat_only": False})
        assert diff_res.succeeded
        assert "+    return a / b" in diff_res.stdout
        assert "+    return a / b" in executor.snapshot_diff()

        # Re-run tests — now passes!
        pass_test = executor.execute(ToolName.RUN_TESTS)
        assert pass_test.succeeded
        assert pass_test.exit_status == 0

        # Reset workspace and apply via multi-edit list
        reset_res = executor.execute(ToolName.RESET_WORKSPACE, {"clean_probes": True})
        assert reset_res.succeeded
        assert wm.git_diff() == ""

        multi_res = executor.execute(
            ToolName.APPLY_PATCH,
            {
                "file_path": "src/demo_calc/ops.py",
                "edits": [
                    {
                        "old_text": "    return a * b  # BUG: multiplies instead of dividing",
                        "new_text": "    return a / b",
                    },
                    {
                        "old_text": "    total_w = sum(weights)",
                        "new_text": "    total_w = float(sum(weights))",
                    },
                ],
            },
        )
        assert multi_res.succeeded
        disk_text = (wm.workspace_path / "src" / "demo_calc" / "ops.py").read_text(encoding="utf-8")
        assert "return a / b" in disk_text
        assert "float(sum(weights))" in disk_text

        # Reset and apply via unified_diff
        executor.execute(ToolName.RESET_WORKSPACE)
        udiff = (
            "--- a/src/demo_calc/ops.py\n"
            "+++ b/src/demo_calc/ops.py\n"
            "@@ -1,5 +1,5 @@\n"
            " def divide(a: float, b: float) -> float:\n"
            "     if b == 0:\n"
            "         raise ZeroDivisionError('division by zero')\n"
            "-    return a * b  # BUG: multiplies instead of dividing\n"
            "+    return a / b\n"
        )
        udiff_res = executor.execute(ToolName.APPLY_PATCH, {"unified_diff": udiff})
        assert udiff_res.succeeded
        assert "return a / b" in (wm.workspace_path / "src" / "demo_calc" / "ops.py").read_text(encoding="utf-8")

    def test_rejects_malformed_noop_atomic_rollback_and_failed_diff_verification(
        self, tool_env: tuple[WorkspaceToolExecutor, WorkspaceManager, ArtifactStore, Path]
    ) -> None:
        executor, wm, _, _ = tool_env
        ops_path = wm.workspace_path / "src" / "demo_calc" / "ops.py"
        original_content = ops_path.read_text(encoding="utf-8")

        # 1. Malformed unified_diff
        bad_diff = executor.execute(ToolName.APPLY_PATCH, {"unified_diff": "not a valid diff header"})
        assert bad_diff.exit_status == 1
        assert bad_diff.error_info is not None

        # 2. Path traversal inside unified_diff
        traversal_diff = (
            "--- a/../../escape.py\n"
            "+++ b/../../escape.py\n"
            "@@ -1,1 +1,1 @@\n"
            "-x = 1\n"
            "+x = 2\n"
        )
        trav_res = executor.execute(ToolName.APPLY_PATCH, {"unified_diff": traversal_diff})
        assert trav_res.exit_status == 1
        assert trav_res.error_info is not None

        # 3. No-op edit (old_text == new_text)
        noop_res = executor.execute(
            ToolName.APPLY_PATCH,
            {
                "file_path": "src/demo_calc/ops.py",
                "old_text": "    if b == 0:",
                "new_text": "    if b == 0:",
            },
        )
        assert noop_res.exit_status == 1
        assert noop_res.error_info is not None and "no-op" in noop_res.error_info.lower()

        # 4. Atomic rollback when second edit in multi-edit fails
        rollback_res = executor.execute(
            ToolName.APPLY_PATCH,
            {
                "file_path": "src/demo_calc/ops.py",
                "edits": [
                    {"old_text": "    return a * b  # BUG: multiplies instead of dividing", "new_text": "    return a / b"},
                    {"old_text": "NON_EXISTENT_SNIPPET_XYZ", "new_text": "replacement"},
                ],
            },
        )
        assert rollback_res.exit_status == 1
        assert ops_path.read_text(encoding="utf-8") == original_content
        assert wm.git_diff() == ""

        # 5. Mandatory post-write git_diff verification failure triggers rollback & exit_status=1
        real_git_diff = wm.git_diff
        wm.git_diff = lambda *a, **kw: ""  # type: ignore[method-assign]
        try:
            verify_fail = executor.execute(
                ToolName.APPLY_PATCH,
                {
                    "file_path": "src/demo_calc/ops.py",
                    "old_text": "    return a * b  # BUG: multiplies instead of dividing",
                    "new_text": "    return a / b",
                },
            )
            assert verify_fail.exit_status == 1
            assert verify_fail.error_info is not None
            assert "verification failed" in verify_fail.error_info.lower()
        finally:
            wm.git_diff = real_git_diff  # type: ignore[method-assign]

        # Confirm rollback restored original file after verification failure
        assert ops_path.read_text(encoding="utf-8") == original_content


class TestSubprocessIsolationProbesAndEnvironment:
    def test_probes_execute_without_git_contamination_and_cleanup(
        self, tool_env: tuple[WorkspaceToolExecutor, WorkspaceManager, ArtifactStore, Path]
    ) -> None:
        executor, wm, _, _ = tool_env

        # Invalid probe_name rejected
        bad_probe = executor.execute(
            ToolName.CREATE_PROBE,
            {"probe_name": "../escape_probe", "python_code": "print(1)\n"},
        )
        assert bad_probe.exit_status == 1
        assert bad_probe.error_info is not None

        # Valid probe creation & execution importing from workspace src/
        create_res = executor.execute(
            ToolName.CREATE_PROBE,
            {
                "probe_name": "check_divide_behavior",
                "python_code": (
                    "import sys\n"
                    "from demo_calc import divide\n"
                    "print('PROBE_OUT:', divide(float(sys.argv[1]), float(sys.argv[2])))\n"
                ),
                "description": "Check divide output on CLI args",
            },
        )
        assert create_res.succeeded
        assert wm.git_status_porcelain() == ""
        assert wm.git_diff() == ""
        assert wm.changed_files() == []

        # Hidden from default list_files, visible when requesting .hypocode_probes
        default_list = executor.execute(ToolName.LIST_FILES, {"directory": "."})
        assert ".hypocode_probes/check_divide_behavior.py" not in default_list.stdout.splitlines()
        probe_list = executor.execute(ToolName.LIST_FILES, {"directory": ".hypocode_probes"})
        assert ".hypocode_probes/check_divide_behavior.py" in probe_list.stdout.splitlines()

        run_res = executor.execute(
            ToolName.RUN_PROBE,
            {"probe_name": "check_divide_behavior", "args": ["6", "3"]},
        )
        assert run_res.succeeded
        assert "PROBE_OUT: 18.0" in run_res.stdout
        assert wm.git_diff() == ""

        removed = executor.cleanup_probes()
        assert removed == ["check_divide_behavior.py"]
        assert not (wm.workspace_path / ".hypocode_probes").exists()

    def test_command_allowlist_metacharacters_timeout_streaming_and_truncation(
        self, tool_env: tuple[WorkspaceToolExecutor, WorkspaceManager, ArtifactStore, Path]
    ) -> None:
        _, wm, store, _ = tool_env
        executor = WorkspaceToolExecutor(
            workspace_manager=wm,
            artifact_store=store,
            default_timeout_seconds=10.0,
            max_context_output_chars=120,
            block_network_in_subprocesses=True,
        )

        # Reject shell chaining metacharacters & disallowed executables & mutating git
        for forbidden_cmd in [
            "python -c \"print(1)\" && echo pwned",
            "python -c \"print(1)\" ; whoami",
            "python -c \"print(1)\" | more",
            "python -c \"print(1)\" > out.txt",
            ["powershell", "-Command", "Get-ChildItem"],
            ["git", "commit", "-m", "unauthorized"],
        ]:
            rejected = executor.execute(ToolName.RUN_COMMAND, {"argv": forbidden_cmd})
            assert rejected.exit_status != 0
            assert rejected.error_info is not None

        # Failed Python command captures exit status & stderr cleanly
        failed_cmd = executor.execute(
            ToolName.RUN_COMMAND,
            {"argv": ["python", "-c", "import sys; sys.stderr.write('boom\\n'); sys.exit(3)"]},
        )
        assert failed_cmd.exit_status == 3
        assert "boom" in failed_cmd.stderr

        # Streaming chunks + context truncation vs full RawEvidenceArtifact
        streamed_chunks: list[str] = []
        big_out = executor.execute(
            ToolName.RUN_COMMAND,
            {"argv": "python -c \"for i in range(40): print(f'LINE_{i:03d}_PAYLOAD')\""},
            on_output_chunk=streamed_chunks.append,
        )
        assert big_out.succeeded
        assert len(streamed_chunks) == 40
        assert len(big_out.stdout) <= 120
        assert "[truncated]" in big_out.stdout

        full_art = executor.get_artifact(big_out.evidence_artifact_ref)
        assert full_art.stdout_truncated_in_context is True
        assert "LINE_000_PAYLOAD" in full_art.raw_stdout
        assert "LINE_039_PAYLOAD" in full_art.raw_stdout
        assert len(full_art.raw_stdout) > 500

        # Command timeout kills subprocess and returns exit_status=124
        timed_out = executor.execute(
            ToolName.RUN_COMMAND,
            {"argv": ["python", "-c", "import time; time.sleep(10)"], "timeout_seconds": 0.4},
        )
        assert timed_out.exit_status == 124
        assert timed_out.error_info is not None and "timed out" in timed_out.error_info.lower()
        timeout_art = executor.get_artifact(timed_out.evidence_artifact_ref)
        assert timeout_art.exit_status == 124

    def test_network_blocking_credential_stripping_and_environment_info(
        self,
        tool_env: tuple[WorkspaceToolExecutor, WorkspaceManager, ArtifactStore, Path],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        executor, wm, _, _ = tool_env

        # Inject sensitive environment variables into host process
        monkeypatch.setenv("OPENAI_API_KEY", "sk-secret-openai")
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-secret")
        monkeypatch.setenv("GITHUB_TOKEN", "ghp_secret_token")
        monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "aws-secret")
        monkeypatch.setenv("AZURE_CLIENT_SECRET", "azure-secret")
        monkeypatch.setenv("DB_PASSWORD", "hunter2")
        monkeypatch.setenv("CUSTOM_SECRET_VALUE", "top-secret")
        monkeypatch.setenv("APP_LOG_VERBOSE", "visible_ok")

        env_check = executor.execute(
            ToolName.RUN_COMMAND,
            {
                "argv": [
                    "python",
                    "-c",
                    (
                        "import json, os; "
                        "keys = ['OPENAI_API_KEY', 'ANTHROPIC_API_KEY', 'GITHUB_TOKEN', "
                        "'AWS_SECRET_ACCESS_KEY', 'AZURE_CLIENT_SECRET', 'DB_PASSWORD', "
                        "'CUSTOM_SECRET_VALUE', 'APP_LOG_VERBOSE', "
                        "'PYTHONDONTWRITEBYTECODE', 'PIP_NO_INDEX']; "
                        "print(json.dumps({k: os.environ.get(k) for k in keys}))"
                    ),
                ]
            },
        )
        assert env_check.succeeded
        observed_env = json.loads(env_check.stdout.strip())
        for secret_key in (
            "OPENAI_API_KEY",
            "ANTHROPIC_API_KEY",
            "GITHUB_TOKEN",
            "AWS_SECRET_ACCESS_KEY",
            "AZURE_CLIENT_SECRET",
            "DB_PASSWORD",
            "CUSTOM_SECRET_VALUE",
        ):
            assert observed_env[secret_key] is None
        assert observed_env["APP_LOG_VERBOSE"] == "visible_ok"
        assert observed_env["PYTHONDONTWRITEBYTECODE"] == "1"
        assert observed_env["PIP_NO_INDEX"] == "1"

        # Verify socket.socket.connect and socket.create_connection are blocked in subprocesses
        net_connect = executor.execute(
            ToolName.RUN_COMMAND,
            {
                "argv": [
                    "python",
                    "-c",
                    "import socket; s = socket.socket(); s.connect(('93.184.216.34', 80))",
                ]
            },
        )
        assert net_connect.exit_status != 0
        assert "Network access blocked by HypoCode sandbox" in net_connect.stderr

        net_create = executor.execute(
            ToolName.RUN_COMMAND,
            {
                "argv": [
                    "python",
                    "-c",
                    "import socket; socket.create_connection(('example.com', 80), timeout=1)",
                ]
            },
        )
        assert net_create.exit_status != 0
        assert "Network access blocked by HypoCode sandbox" in net_create.stderr

        # Tool 11: collect_environment_info returns structured JSON
        env_info_res = executor.execute(ToolName.COLLECT_ENVIRONMENT_INFO)
        assert env_info_res.succeeded
        info = json.loads(env_info_res.stdout)
        assert info["isolation_mode"] == IsolationMode.SUBPROCESS_SANDBOX.value
        assert info["block_network_in_subprocesses"] is True
        assert info["baseline_commit"] == wm.baseline_commit
        assert "python_version" in info
        assert "platform" in info
        assert isinstance(info["installed_packages"], list)

    def test_docker_isolation_mode_reports_clean_error_when_image_or_docker_unavailable(
        self, tool_env: tuple[WorkspaceToolExecutor, WorkspaceManager, ArtifactStore, Path]
    ) -> None:
        _, wm, store, _ = tool_env
        docker_exec = WorkspaceToolExecutor(
            workspace_manager=wm,
            artifact_store=store,
            default_timeout_seconds=10.0,
            isolation_mode=IsolationMode.DOCKER_NONE_NET,
            docker_image="hypocode-nonexistent-local-image:never-exists",
        )
        res = docker_exec.execute(ToolName.RUN_COMMAND, {"argv": ["python", "-V"]})
        assert res.exit_status != 0
        art = docker_exec.get_artifact(res.evidence_artifact_ref)
        assert art.exit_status == res.exit_status

    def test_all_11_tools_end_to_end_coverage_and_git_readonly_subcommands(
        self, tool_env: tuple[WorkspaceToolExecutor, WorkspaceManager, ArtifactStore, Path]
    ) -> None:
        executor, _, store, _ = tool_env
        invoked_tools: set[ToolName] = set()

        r1 = executor.execute("list_files", {"directory": "."})
        invoked_tools.add(r1.tool_name)
        assert r1.succeeded

        r2 = executor.execute("read_file", {"file_path": "src/demo_calc/ops.py"})
        invoked_tools.add(r2.tool_name)
        assert r2.succeeded

        r3 = executor.execute("search_code", {"pattern": "divide"})
        invoked_tools.add(r3.tool_name)
        assert r3.succeeded

        r4 = executor.execute(
            "apply_patch",
            {
                "file_path": "src/demo_calc/ops.py",
                "old_text": "    return a * b  # BUG: multiplies instead of dividing",
                "new_text": "    return a / b",
            },
        )
        invoked_tools.add(r4.tool_name)
        assert r4.succeeded

        r5 = executor.execute("run_command", {"argv": ["git", "status", "--short"]})
        invoked_tools.add(r5.tool_name)
        assert r5.succeeded
        assert "src/demo_calc/ops.py" in r5.stdout

        r6 = executor.execute("run_tests", {"target": "tests/test_ops.py"})
        invoked_tools.add(r6.tool_name)
        assert r6.succeeded

        r7 = executor.execute("inspect_git_diff", {"file_path": "src/demo_calc/ops.py", "stat_only": True})
        invoked_tools.add(r7.tool_name)
        assert r7.succeeded
        assert "ops.py" in r7.stdout

        r8 = executor.execute("create_probe", {"probe_name": "p_check", "python_code": "print('ok')\n"})
        invoked_tools.add(r8.tool_name)
        assert r8.succeeded

        r9 = executor.execute("run_probe", {"probe_name": "p_check"})
        invoked_tools.add(r9.tool_name)
        assert r9.succeeded
        assert "ok" in r9.stdout

        r10 = executor.execute("reset_workspace", {"clean_probes": True})
        invoked_tools.add(r10.tool_name)
        assert r10.succeeded

        r11 = executor.execute("collect_environment_info")
        invoked_tools.add(r11.tool_name)
        assert r11.succeeded

        assert invoked_tools == set(ToolName)
        assert len(store.list_artifacts()) == 11

        # QA-006: Combined short Python flags (-Es, -IS, --isolated) must be rejected
        for bad_flag in ("-Es", "-IS", "--isolated"):
            bad_res = executor.execute(
                ToolName.RUN_COMMAND,
                {"argv": ["python", bad_flag, "-c", "print(1)"]},
            )
            assert bad_res.exit_status != 0
            assert "disallowed" in (bad_res.error_info or "").lower()

    def test_pep578_audit_sandbox_blocks_csocket_and_outside_writes_and_indentation_patch_fallback(
        self,
        tool_env: tuple[WorkspaceToolExecutor, WorkspaceManager, ArtifactStore, Path],
        tmp_path: Path,
    ) -> None:
        executor, wm, _, _ = tool_env

        # 1. Even bypassing socket.socket via C _socket module directly is caught by PEP 578 audit hook
        raw_csock = executor.execute(
            ToolName.RUN_COMMAND,
            {
                "argv": [
                    "python",
                    "-c",
                    "import _socket; s = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM); s.connect(('8.8.8.8', 53))",
                ]
            },
        )
        assert raw_csock.exit_status != 0
        assert "Network access blocked by HypoCode sandbox" in raw_csock.stderr

        # 2. Writing or deleting host files outside workspace via Python probe is blocked by PEP 578 audit hook
        outside_victim = tmp_path / "host_secret.txt"
        outside_victim.write_text("do_not_touch", encoding="utf-8")

        write_escape = executor.execute(
            ToolName.RUN_COMMAND,
            {
                "argv": [
                    "python",
                    "-c",
                    f"open({str(outside_victim)!r}, 'w').write('pwned')",
                ]
            },
        )
        assert write_escape.exit_status != 0
        assert "outside workspace blocked by HypoCode sandbox" in write_escape.stderr
        assert outside_victim.read_text(encoding="utf-8") == "do_not_touch"

        unlink_escape = executor.execute(
            ToolName.RUN_COMMAND,
            {
                "argv": [
                    "python",
                    "-c",
                    f"import os; os.remove({str(outside_victim)!r})",
                ]
            },
        )
        assert unlink_escape.exit_status != 0
        assert outside_victim.exists()

        # Tempfile writes inside OS temp dir remain allowed for pytest / probes
        temp_ok = executor.execute(
            ToolName.RUN_COMMAND,
            {
                "argv": [
                    "python",
                    "-c",
                    "import tempfile\nwith tempfile.NamedTemporaryFile('w', delete=True) as f:\n    f.write('ok')\nprint('TEMP_OK')",
                ]
            },
        )
        assert temp_ok.succeeded
        assert "TEMP_OK" in temp_ok.stdout

        # 3. Unambiguous indentation-shifted apply_patch re-indents cleanly and preserves class indent
        indented_module = wm.workspace_path / "src" / "demo_calc" / "indented_svc.py"
        indented_module.write_text(
            "class PricingService:\n"
            "    def compute_net(self, gross: float, tax: float) -> float:\n"
            "        if gross <= 0:\n"
            "            return 0.0\n"
            "        return gross + tax\n",
            encoding="utf-8",
        )
        wm._run_git(["add", "-A"])
        wm._run_git(["commit", "-m", "add indented_svc"])

        # LLM omits the 4-space outer class indentation on old_text/new_text
        indent_patch = executor.execute(
            ToolName.APPLY_PATCH,
            {
                "file_path": "src/demo_calc/indented_svc.py",
                "old_text": (
                    "def compute_net(self, gross: float, tax: float) -> float:\n"
                    "    if gross <= 0:\n"
                    "        return 0.0\n"
                    "    return gross + tax\n"
                ),
                "new_text": (
                    "def compute_net(self, gross: float, tax: float) -> float:\n"
                    "    if gross <= 0:\n"
                    "        return 0.0\n"
                    "    return gross - tax\n"
                ),
            },
        )
        assert indent_patch.succeeded
        patched_svc = indented_module.read_text(encoding="utf-8")
        assert "    def compute_net(self, gross: float, tax: float) -> float:\n" in patched_svc
        assert "        return gross - tax\n" in patched_svc


