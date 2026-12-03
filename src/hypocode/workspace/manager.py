"""Disposable Git-backed workspace manager with strict path containment."""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Callable

from hypocode.config import find_repo_root

EXCLUDED_COPY_NAMES: frozenset[str] = frozenset(
    {
        ".git",
        "__pycache__",
        ".pytest_cache",
        ".venv",
        ".evaluator_vault",
        ".hypocode_probes",
    }
)

SNAPSHOT_IGNORED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".hypocode_probes",
        "__pycache__",
        ".pytest_cache",
    }
)

_SAFE_RUN_ID_RE = re.compile(r"[^A-Za-z0-9_.-]+")


def _remove_readonly_onexc(func: Callable[..., object], path: str, _exc: BaseException) -> None:
    os.chmod(path, stat.S_IWRITE)
    func(path)


def _remove_readonly_onerror(func: Callable[..., object], path: str, _exc_info: object) -> None:
    os.chmod(path, stat.S_IWRITE)
    func(path)


def _is_link_or_junction(path: Path) -> bool:
    if path.is_symlink():
        return True
    is_junc = getattr(path, "is_junction", None)
    return bool(is_junc()) if callable(is_junc) else False


def safe_rmtree(target: Path) -> None:
    """Remove a directory tree safely on Windows, clearing read-only attributes."""
    if not target.exists() and not _is_link_or_junction(target):
        return
    if sys.version_info >= (3, 12):
        shutil.rmtree(target, onexc=_remove_readonly_onexc)
    else:
        shutil.rmtree(target, onerror=_remove_readonly_onerror)


class WorkspaceManager:
    """Manages an isolated disposable Git workspace copied from a source directory."""

    def __init__(
        self,
        source_dir: Path | str,
        work_root: Path | str | None = None,
        run_id: str | None = None,
    ) -> None:
        resolved_source = Path(source_dir).resolve()
        if not resolved_source.exists():
            raise FileNotFoundError(f"Source directory does not exist: {resolved_source}")
        if not resolved_source.is_dir():
            raise NotADirectoryError(f"Source path is not a directory: {resolved_source}")

        self._source_dir = resolved_source
        base_root = (
            Path(work_root).resolve()
            if work_root is not None
            else (find_repo_root() / ".hypocode_tmp" / "workspaces").resolve()
        )
        base_root.mkdir(parents=True, exist_ok=True)

        if run_id:
            sanitized = _SAFE_RUN_ID_RE.sub("_", run_id.strip()).strip("._") or "run"
            candidate = base_root / sanitized
            if candidate.exists():
                candidate = base_root / f"{sanitized}_{uuid.uuid4().hex[:8]}"
            self._run_id = run_id
        else:
            self._run_id = f"ws_{uuid.uuid4().hex[:12]}"
            candidate = base_root / self._run_id
            while candidate.exists():
                self._run_id = f"ws_{uuid.uuid4().hex[:12]}"
                candidate = base_root / self._run_id

        self._workspace_path = candidate.resolve()
        self._copy_source_tree(self._source_dir, self._workspace_path)
        self._workspace_path = self._workspace_path.resolve()
        self.baseline_commit: str = self._initialize_git_repository()

    @property
    def workspace_path(self) -> Path:
        return self._workspace_path

    @property
    def source_dir(self) -> Path:
        return self._source_dir

    @property
    def run_id(self) -> str:
        return self._run_id

    @staticmethod
    def _ignore_filter(_directory: str, contents: list[str]) -> set[str]:
        ignored: set[str] = set()
        for name in contents:
            if name in EXCLUDED_COPY_NAMES or name.lower() == ".evaluator_vault":
                ignored.add(name)
        return ignored

    def _copy_source_tree(self, src: Path, dst: Path) -> None:
        shutil.copytree(src, dst, symlinks=False, ignore=self._ignore_filter)
        for root, dirs, files in os.walk(dst):
            root_path = Path(root)
            for d_name in dirs:
                d_path = root_path / d_name
                try:
                    os.chmod(d_path, stat.S_IWRITE | stat.S_IREAD | stat.S_IEXEC)
                except OSError:
                    pass
            for f_name in files:
                f_path = root_path / f_name
                try:
                    os.chmod(f_path, stat.S_IWRITE | stat.S_IREAD)
                except OSError:
                    pass

    def _git_env(self) -> dict[str, str]:
        env = os.environ.copy()
        for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY"):
            env.pop(key, None)
        env["GIT_CEILING_DIRECTORIES"] = str(self._workspace_path.parent)
        env["GIT_TERMINAL_PROMPT"] = "0"
        return env

    def _run_git(self, args: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(self._workspace_path),
            env=self._git_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            shell=False,
        )
        if check and proc.returncode != 0:
            raise RuntimeError(
                f"Git command failed ({' '.join(['git', *args])}): {proc.stderr.strip() or proc.stdout.strip()}"
            )
        return proc

    def _initialize_git_repository(self) -> str:
        self._run_git(["init"])
        self._run_git(["config", "user.name", "hypocode"])
        self._run_git(["config", "user.email", "hypocode@local"])
        self._run_git(["config", "core.autocrlf", "false"])
        self._run_git(["config", "core.safecrlf", "false"])
        self._run_git(["config", "commit.gpgsign", "false"])

        exclude_file = self._workspace_path / ".git" / "info" / "exclude"
        exclude_file.parent.mkdir(parents=True, exist_ok=True)
        existing_exclude = exclude_file.read_text(encoding="utf-8") if exclude_file.is_file() else ""
        exclude_entries = [
            ".hypocode_probes/",
            "__pycache__/",
            ".pytest_cache/",
            "*.py[cod]",
        ]
        lines = existing_exclude.splitlines()
        for entry in exclude_entries:
            if entry not in lines:
                lines.append(entry)
        exclude_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

        self._run_git(["add", "-A"])
        self._run_git(["commit", "--allow-empty", "-m", "HypoCode baseline commit"])
        rev = self._run_git(["rev-parse", "HEAD"])
        return rev.stdout.strip()

    def resolve_safe_path(self, relpath: str | Path, allow_probe_dir: bool = False) -> Path:
        """Validate and resolve a workspace-relative path, rejecting traversal, .git, and .evaluator_vault."""
        raw_str = str(relpath)
        if "\x00" in raw_str:
            raise ValueError("Path must not contain null bytes")

        lowered = raw_str.replace("\\", "/").lower()
        if ".evaluator_vault" in lowered:
            raise ValueError(f"Access to .evaluator_vault is strictly forbidden: {relpath!r}")

        stripped = raw_str.strip()
        if stripped in ("", "."):
            return self._workspace_path

        raw_path = Path(raw_str)
        ws_root = self._workspace_path.resolve()

        # Catch rooted paths without drive on Windows (e.g. "/etc/passwd" or "\\Windows")
        if raw_path.root and not raw_path.drive:
            raise ValueError(f"Absolute/rooted path outside workspace is not allowed: {relpath!r}")

        if raw_path.is_absolute():
            candidate = raw_path
        else:
            candidate = ws_root / raw_path

        # Inspect raw parts before resolution so "foo/../.git" or ".git/HEAD" is always caught
        for part in raw_path.parts:
            part_low = part.lower()
            if part_low == ".git":
                raise ValueError(f"Access to .git directory is forbidden: {relpath!r}")
            if part_low == ".evaluator_vault":
                raise ValueError(f"Access to .evaluator_vault is forbidden: {relpath!r}")
            if not allow_probe_dir and part_low == ".hypocode_probes":
                raise ValueError(f"Direct access to .hypocode_probes is disallowed: {relpath!r}")

        resolved = candidate.resolve(strict=False)
        if not resolved.is_relative_to(ws_root):
            raise ValueError(f"Path escapes workspace boundary: {relpath!r}")

        # Walk ancestors between candidate and workspace root to catch symlink/junction escapes
        cur = candidate
        while True:
            if cur.exists() or _is_link_or_junction(cur):
                cur_resolved = cur.resolve(strict=False)
                if not cur_resolved.is_relative_to(ws_root):
                    raise ValueError(f"Symlink or junction escapes workspace boundary: {relpath!r}")
            if cur == ws_root or cur.parent == cur:
                break
            cur = cur.parent

        rel_resolved = resolved.relative_to(ws_root)
        for part in rel_resolved.parts:
            part_low = part.lower()
            if part_low == ".git":
                raise ValueError(f"Access to .git directory is forbidden: {relpath!r}")
            if part_low == ".evaluator_vault":
                raise ValueError(f"Access to .evaluator_vault is forbidden: {relpath!r}")
            if not allow_probe_dir and part_low == ".hypocode_probes":
                raise ValueError(f"Direct access to .hypocode_probes is disallowed: {relpath!r}")

        return resolved

    def git_status_porcelain(self, pathspec: str | None = None) -> str:
        """Return `git status --porcelain` output, optionally scoped to a pathspec."""
        args = ["status", "--porcelain"]
        if pathspec:
            args.extend(["--", pathspec])
        return self._run_git(args).stdout

    def git_diff(self, file_path: str | None = None, stat_only: bool = False) -> str:
        """Return workspace diff against baseline_commit (including untracked non-ignored files)."""
        rel_filter: str | None = None
        if file_path is not None:
            resolved = self.resolve_safe_path(file_path, allow_probe_dir=False)
            if resolved != self._workspace_path:
                rel_filter = resolved.relative_to(self._workspace_path).as_posix()

        diff_args = ["diff", self.baseline_commit]
        if stat_only:
            diff_args.append("--stat")
        if rel_filter is not None:
            diff_args.extend(["--", rel_filter])

        tracked_diff = self._run_git(diff_args).stdout

        untracked_args = ["ls-files", "--others", "--exclude-standard", "-z"]
        if rel_filter is not None:
            untracked_args.extend(["--", rel_filter])
        untracked_raw = self._run_git(untracked_args).stdout
        untracked_files = [item for item in untracked_raw.split("\0") if item]

        if not untracked_files:
            return tracked_diff

        extra_chunks: list[str] = []
        for rel_posix in sorted(untracked_files):
            full_path = self._workspace_path / Path(rel_posix)
            if not full_path.is_file():
                continue
            if stat_only:
                line_count = len(full_path.read_text(encoding="utf-8", errors="replace").splitlines())
                extra_chunks.append(f" {rel_posix} | {line_count} +")
            else:
                text = full_path.read_text(encoding="utf-8", errors="replace")
                file_lines = text.splitlines()
                hunk_len = len(file_lines)
                header = (
                    f"diff --git a/{rel_posix} b/{rel_posix}\n"
                    f"new file mode 100644\n"
                    f"--- /dev/null\n"
                    f"+++ b/{rel_posix}\n"
                )
                if hunk_len > 0:
                    body = "\n".join(f"+{ln}" for ln in file_lines)
                    header += f"@@ -0,0 +1,{hunk_len} @@\n{body}\n"
                extra_chunks.append(header)

        if not extra_chunks:
            return tracked_diff
        prefix = tracked_diff if not tracked_diff or tracked_diff.endswith("\n") else tracked_diff + "\n"
        suffix = "\n".join(extra_chunks)
        if not suffix.endswith("\n"):
            suffix += "\n"
        return prefix + suffix

    def changed_files(self) -> list[str]:
        """Return sorted workspace-relative POSIX paths of modified, deleted, or untracked files."""
        tracked = self._run_git(["diff", "--name-only", "-z", self.baseline_commit]).stdout
        untracked = self._run_git(["ls-files", "--others", "--exclude-standard", "-z"]).stdout
        files = {
            entry.replace("\\", "/")
            for entry in (*tracked.split("\0"), *untracked.split("\0"))
            if entry
        }
        return sorted(files)

    def _iter_snapshot_files(self) -> list[tuple[str, Path]]:
        results: list[tuple[str, Path]] = []
        ws_root = self._workspace_path
        for root, dirs, files in os.walk(ws_root):
            dirs[:] = [d for d in dirs if d not in SNAPSHOT_IGNORED_DIRS]
            root_path = Path(root)
            for fname in files:
                fpath = root_path / fname
                if fpath.is_symlink():
                    continue
                rel_posix = fpath.relative_to(ws_root).as_posix()
                results.append((rel_posix, fpath))
        return results

    def capture_snapshot(self) -> dict[str, bytes]:
        """Capture an in-memory snapshot of all workspace files (excluding .git and probes)."""
        snapshot: dict[str, bytes] = {}
        for rel_posix, fpath in self._iter_snapshot_files():
            snapshot[rel_posix] = fpath.read_bytes()
        return snapshot

    def restore_snapshot(self, snapshot: dict[str, bytes]) -> None:
        """Restore workspace files cleanly to a previously captured snapshot."""
        current_files = dict(self._iter_snapshot_files())

        # Remove files created after snapshot was taken
        for rel_posix, fpath in current_files.items():
            if rel_posix not in snapshot:
                fpath.unlink(missing_ok=True)
                parent = fpath.parent
                while parent != self._workspace_path:
                    try:
                        parent.rmdir()
                    except OSError:
                        break
                    parent = parent.parent

        # Restore original bytes for all snapshotted files
        for rel_posix, data in snapshot.items():
            target = self.resolve_safe_path(rel_posix, allow_probe_dir=False)
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.is_file() or target.read_bytes() != data:
                target.write_bytes(data)

        # Keep Git index aligned with baseline_commit while preserving working tree
        self._run_git(["reset", "--mixed", "--quiet", self.baseline_commit])

    def cleanup_probes(self) -> list[str]:
        """Delete .hypocode_probes/ if present and return sorted list of removed probe filenames."""
        probe_dir = self._workspace_path / ".hypocode_probes"
        if not probe_dir.exists():
            return []

        removed: list[str] = []
        for root, dirs, files in os.walk(probe_dir):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            root_path = Path(root)
            for fname in files:
                if fname.endswith((".pyc", ".pyo")):
                    continue
                rel = (root_path / fname).relative_to(probe_dir).as_posix()
                removed.append(rel)

        safe_rmtree(probe_dir)
        return sorted(removed)

    def reset(self, clean_probes: bool = True) -> None:
        """Reset tracked files to baseline_commit, clean untracked files, and optionally clean probes."""
        self._run_git(["reset", "--hard", self.baseline_commit])
        self._run_git(["clean", "-fd"])
        if clean_probes:
            self.cleanup_probes()

    def cleanup(self) -> None:
        """Remove the disposable workspace directory safely on Windows."""
        safe_rmtree(self._workspace_path)
