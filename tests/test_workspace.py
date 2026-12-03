"""Comprehensive tests for ArtifactStore and WorkspaceManager."""

from __future__ import annotations

import os
import stat
import subprocess
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest

from hypocode.config import find_repo_root
from hypocode.contracts import RawEvidenceArtifact, ToolName
from hypocode.workspace import ArtifactStore, WorkspaceManager
from hypocode.workspace.manager import safe_rmtree


@pytest.fixture()
def local_sandbox_dir() -> Iterator[Path]:
    """Project-local scratch directory under .hypocode_tmp/ cleaned up after each test."""
    base = find_repo_root() / ".hypocode_tmp" / "pytest_workspace"
    run_dir = base / f"case_{uuid.uuid4().hex[:10]}"
    run_dir.mkdir(parents=True, exist_ok=True)
    try:
        yield run_dir
    finally:
        safe_rmtree(run_dir)
        try:
            base.rmdir()
        except OSError:
            pass


@pytest.fixture()
def sample_source_repo(local_sandbox_dir: Path) -> Path:
    """Create a realistic sample Python repository containing ignored/sensitive dirs to filter."""
    src_repo = local_sandbox_dir / "source_project"
    (src_repo / "src" / "pkg").mkdir(parents=True)
    (src_repo / "tests").mkdir(parents=True)

    (src_repo / "src" / "pkg" / "__init__.py").write_text("__all__ = ['compute']\n", encoding="utf-8")
    (src_repo / "src" / "pkg" / "math_ops.py").write_text(
        "def compute(x: int, y: int) -> int:\n    return x - y\n",
        encoding="utf-8",
    )
    (src_repo / "tests" / "test_math_ops.py").write_text(
        "from pkg.math_ops import compute\n\ndef test_compute() -> None:\n    assert compute(2, 3) == 5\n",
        encoding="utf-8",
    )

    # Directories that MUST be excluded when copying into disposable workspace
    for excluded in (".git", "__pycache__", ".pytest_cache", ".venv", ".evaluator_vault", ".hypocode_probes"):
        ex_dir = src_repo / excluded
        ex_dir.mkdir(parents=True)
        (ex_dir / "sentinel.txt").write_text(f"secret-{excluded}", encoding="utf-8")

    return src_repo


def _create_link_or_junction(target_dir: Path, link_path: Path) -> None:
    """Create a directory symlink, falling back to NTFS junction on Windows without admin rights."""
    try:
        link_path.symlink_to(target_dir, target_is_directory=True)
    except OSError:
        if os.name == "nt":
            import _winapi

            _winapi.CreateJunction(str(target_dir), str(link_path))
        else:
            raise


class TestArtifactStore:
    def test_save_load_by_id_and_path_and_list(self, local_sandbox_dir: Path) -> None:
        store = ArtifactStore(local_sandbox_dir / "artifacts")
        art1 = RawEvidenceArtifact(
            artifact_id="art_0001_alpha",
            invocation_id="inv_0001",
            tool_name=ToolName.RUN_COMMAND,
            validated_arguments={"argv": ["python", "-V"]},
            exit_status=0,
            raw_stdout="Python 3.13.0\n",
            raw_stderr="",
            duration_seconds=0.12,
        )
        art2 = RawEvidenceArtifact(
            artifact_id="art_0002_beta",
            invocation_id="inv_0002",
            tool_name=ToolName.APPLY_PATCH,
            validated_arguments={"file_path": "src/pkg/math_ops.py"},
            exit_status=0,
            raw_stdout="patched",
            git_diff_after="diff --git a/x b/x",
            affected_files=["src/pkg/math_ops.py"],
            duration_seconds=0.05,
        )

        saved_id_1 = store.save(art1)
        saved_id_2 = store.save(art2)
        assert saved_id_1 == "art_0001_alpha"
        assert saved_id_2 == "art_0002_beta"

        expected_file = local_sandbox_dir / "artifacts" / "evidence" / "art_0001_alpha.json"
        assert expected_file.is_file()

        # Load by artifact_id
        loaded_by_id = store.load("art_0001_alpha")
        assert loaded_by_id == art1

        # Load by direct path and relative evidence path
        loaded_by_abs = store.load(str(expected_file))
        assert loaded_by_abs == art1

        loaded_by_rel = store.load("evidence/art_0002_beta.json")
        assert loaded_by_rel == art2

        assert store.list_artifacts() == ["art_0001_alpha", "art_0002_beta"]

    def test_rejects_invalid_artifact_ids_and_missing_refs(self, local_sandbox_dir: Path) -> None:
        store = ArtifactStore(local_sandbox_dir / "artifacts")
        bad_artifact = RawEvidenceArtifact(
            artifact_id="../escape",
            invocation_id="inv_bad",
            tool_name=ToolName.READ_FILE,
            exit_status=1,
            duration_seconds=0.01,
        )
        with pytest.raises(ValueError, match="Invalid artifact_id"):
            store.save(bad_artifact)

        with pytest.raises(FileNotFoundError):
            store.load("nonexistent_artifact_id")


class TestWorkspaceManager:
    def test_copies_cleanly_initializes_git_and_preserves_source(
        self, sample_source_repo: Path, local_sandbox_dir: Path
    ) -> None:
        work_root = local_sandbox_dir / "work_root"
        wm = WorkspaceManager(sample_source_repo, work_root=work_root, run_id="run_iso_01")
        try:
            ws = wm.workspace_path
            assert ws.is_dir()
            assert ws != sample_source_repo
            assert len(wm.baseline_commit) == 40

            # Valid files copied, excluded directories omitted (except fresh .git)
            assert (ws / "src" / "pkg" / "math_ops.py").is_file()
            assert (ws / "tests" / "test_math_ops.py").is_file()
            for forbidden in ("__pycache__", ".pytest_cache", ".venv", ".evaluator_vault", ".hypocode_probes"):
                assert not (ws / forbidden).exists()
            assert not (ws / ".git" / "sentinel.txt").exists()

            # Verify local Git identity and exclude rules
            name_out = subprocess.run(
                ["git", "config", "--local", "user.name"],
                cwd=ws,
                capture_output=True,
                text=True,
                check=True,
            ).stdout.strip()
            email_out = subprocess.run(
                ["git", "config", "--local", "user.email"],
                cwd=ws,
                capture_output=True,
                text=True,
                check=True,
            ).stdout.strip()
            assert name_out == "hypocode"
            assert email_out == "hypocode@local"

            exclude_text = (ws / ".git" / "info" / "exclude").read_text(encoding="utf-8")
            assert ".hypocode_probes/" in exclude_text
            assert "__pycache__/" in exclude_text

            # Mutating workspace never mutates source_dir
            (ws / "src" / "pkg" / "math_ops.py").write_text("# modified\n", encoding="utf-8")
            assert "return x - y" in (sample_source_repo / "src" / "pkg" / "math_ops.py").read_text(encoding="utf-8")
        finally:
            wm.cleanup()

    def test_resolve_safe_path_rejects_traversal_git_vault_and_symlinks(
        self, sample_source_repo: Path, local_sandbox_dir: Path
    ) -> None:
        wm = WorkspaceManager(sample_source_repo, work_root=local_sandbox_dir / "ws_sec")
        try:
            # Valid workspace-relative paths succeed
            resolved = wm.resolve_safe_path("src/pkg/math_ops.py")
            assert resolved == (wm.workspace_path / "src" / "pkg" / "math_ops.py").resolve()
            assert wm.resolve_safe_path(".") == wm.workspace_path

            # Reject .. traversal
            with pytest.raises(ValueError, match="escapes workspace"):
                wm.resolve_safe_path("../outside.py")
            with pytest.raises(ValueError, match="escapes workspace"):
                wm.resolve_safe_path("src/../../outside.py")

            # Reject absolute & rooted paths outside workspace
            with pytest.raises(ValueError):
                wm.resolve_safe_path(str(sample_source_repo / "src" / "pkg" / "math_ops.py"))
            with pytest.raises(ValueError):
                wm.resolve_safe_path("/etc/passwd")

            # Reject .git access
            with pytest.raises(ValueError, match=r"\.git"):
                wm.resolve_safe_path(".git/config")
            with pytest.raises(ValueError, match=r"\.git"):
                wm.resolve_safe_path("src/../.git/HEAD")

            # Reject .evaluator_vault anywhere
            with pytest.raises(ValueError, match=r"\.evaluator_vault"):
                wm.resolve_safe_path(".evaluator_vault/spec.json")
            with pytest.raises(ValueError, match=r"\.evaluator_vault"):
                wm.resolve_safe_path("../datasets/.evaluator_vault/case_01/evaluator.json")

            # Reject .hypocode_probes unless allow_probe_dir=True
            with pytest.raises(ValueError, match=r"\.hypocode_probes"):
                wm.resolve_safe_path(".hypocode_probes/probe1.py", allow_probe_dir=False)
            allowed_probe = wm.resolve_safe_path(".hypocode_probes/probe1.py", allow_probe_dir=True)
            assert allowed_probe == (wm.workspace_path / ".hypocode_probes" / "probe1.py").resolve()

            # Reject symlink / NTFS junction resolving outside workspace
            outside_target = local_sandbox_dir / "outside_secret_dir"
            outside_target.mkdir(parents=True)
            (outside_target / "secret.py").write_text("SECRET = 1\n", encoding="utf-8")
            escape_link = wm.workspace_path / "linked_escape"
            _create_link_or_junction(outside_target, escape_link)

            with pytest.raises(ValueError, match="escapes workspace"):
                wm.resolve_safe_path("linked_escape/secret.py")
            with pytest.raises(ValueError, match="escapes workspace"):
                wm.resolve_safe_path("linked_escape")
        finally:
            wm.cleanup()

    def test_snapshot_restore_probes_diff_reset_and_windows_readonly_cleanup(
        self, sample_source_repo: Path, local_sandbox_dir: Path
    ) -> None:
        wm = WorkspaceManager(sample_source_repo, work_root=local_sandbox_dir / "ws_ops")
        ws = wm.workspace_path
        math_file = ws / "src" / "pkg" / "math_ops.py"

        # Baseline state has empty diff & changed_files
        assert wm.git_diff() == ""
        assert wm.changed_files() == []

        # Create probe and confirm non-contamination of git diff / changed_files
        probe_dir = ws / ".hypocode_probes"
        probe_dir.mkdir()
        (probe_dir / "diag_a.py").write_text("print('a')\n", encoding="utf-8")
        (probe_dir / "diag_b.py").write_text("print('b')\n", encoding="utf-8")
        assert wm.git_diff() == ""
        assert wm.changed_files() == []

        # Capture snapshot, make temporary experiment edits + new file, then restore_snapshot
        snap = wm.capture_snapshot()
        math_file.write_text("def compute(x: int, y: int) -> int:\n    return x * y\n", encoding="utf-8")
        extra_file = ws / "src" / "pkg" / "temp_helper.py"
        extra_file.write_text("HELPER = True\n", encoding="utf-8")

        assert wm.changed_files() == ["src/pkg/math_ops.py", "src/pkg/temp_helper.py"]
        diff_full = wm.git_diff()
        assert "return x * y" in diff_full
        assert "temp_helper.py" in diff_full
        diff_stat = wm.git_diff(file_path="src/pkg/math_ops.py", stat_only=True)
        assert "math_ops.py" in diff_stat

        wm.restore_snapshot(snap)
        assert not extra_file.exists()
        assert "return x - y" in math_file.read_text(encoding="utf-8")
        assert wm.git_diff() == ""
        assert wm.changed_files() == []
        # Probes remain intact across snapshot restore
        assert (probe_dir / "diag_a.py").is_file()

        # Test reset(clean_probes=False) vs reset(clean_probes=True)
        math_file.write_text("def compute(x: int, y: int) -> int:\n    return 0\n", encoding="utf-8")
        wm.reset(clean_probes=False)
        assert "return x - y" in math_file.read_text(encoding="utf-8")
        assert (probe_dir / "diag_a.py").is_file()

        removed = wm.cleanup_probes()
        assert removed == ["diag_a.py", "diag_b.py"]
        assert not probe_dir.exists()

        (ws / ".hypocode_probes").mkdir()
        (ws / ".hypocode_probes" / "diag_c.py").write_text("print('c')\n", encoding="utf-8")
        math_file.write_text("# dirty\n", encoding="utf-8")
        wm.reset(clean_probes=True)
        assert wm.git_diff() == ""
        assert not (ws / ".hypocode_probes").exists()

        # Simulate Windows read-only Git packfile inside .git/objects/pack/
        pack_dir = ws / ".git" / "objects" / "pack"
        pack_dir.mkdir(parents=True, exist_ok=True)
        ro_pack = pack_dir / "pack-readonly.pack"
        ro_pack.write_bytes(b"PACKDATA")
        os.chmod(ro_pack, stat.S_IREAD)

        wm.cleanup()
        assert not ws.exists()
