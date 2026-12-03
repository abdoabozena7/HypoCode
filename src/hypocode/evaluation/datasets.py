"""Dataset manifest repository, vault isolation checks, and BugsInPy dataset preparation."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

from hypocode.config import find_repo_root
from hypocode.contracts import (
    CaseManifest,
    DatasetSourceType,
    DatasetSplit,
    EvaluatorSpec,
    IsolationMode,
    utc_now_iso,
)
from hypocode.evaluation.verifier import (
    _NETGUARD_SITECUSTOMIZE,
    _command_to_argv,
    _sanitized_subprocess_env,
    safe_cleanup_dir,
    verify_case_independently,
)

FORBIDDEN_PUBLIC_NAMES: frozenset[str] = frozenset(
    {
        "evaluator.json",
        "reference.patch",
        "hidden_tests",
        ".evaluator_vault",
    }
)

TRIED_AND_REPLACED_LEGACY_CASES: tuple[dict[str, Any], ...] = (
    {
        "slot_case_id": "real-002",
        "original_bugsinpy_project": "tqdm",
        "original_bugsinpy_bug_id": 1,
        "original_clone_url": "https://github.com/tqdm/tqdm.git",
        "original_buggy_commit": "8cc777fe8401a05d07f2c97e65d15e4460feab88",
        "original_fixed_commit": "c0dcf39b046d1b4ff6de14ac99ad9a1b10487512",
        "original_python_requirement": "==3.6.9",
        "host_python_tested": "3.13.7",
        "blocker_diagnostic": "ModuleNotFoundError: No module named 'nose'",
        "replaced_with_project": "cookiecutter",
        "replaced_with_bug_id": 3,
        "policy": "Tested first and replaced per specification ('If legacy dependencies prevent reproduction, try other cases.').",
    },
    {
        "slot_case_id": "real-005",
        "original_bugsinpy_project": "thefuck",
        "original_bugsinpy_bug_id": 1,
        "original_clone_url": "https://github.com/nvbn/thefuck.git",
        "original_buggy_commit": "2ced7a7f33ae0bec3ffc7a43ce95330bdf6cfcb9",
        "original_fixed_commit": "444908ce1c17767ef4aaf9e0b4950497914f7f63",
        "original_python_requirement": "==3.7.0",
        "host_python_tested": "3.13.7",
        "blocker_diagnostic": "ModuleNotFoundError: No module named 'imp' (stdlib imp removed in Python 3.13)",
        "replaced_with_project": "youtube-dl",
        "replaced_with_bug_id": 2,
        "policy": "Tested first and replaced per specification ('If legacy dependencies prevent reproduction, try other cases.').",
    },
)


class DatasetRepository:
    """Loads public ``CaseManifest`` entries and manages evaluator-only vault lookups."""

    def __init__(self, datasets_dir: Path | str | None = None) -> None:
        self._datasets_dir = (
            Path(datasets_dir).resolve()
            if datasets_dir is not None
            else (find_repo_root() / "datasets").resolve()
        )

    @property
    def datasets_dir(self) -> Path:
        return self._datasets_dir

    @property
    def manifests_dir(self) -> Path:
        return self._datasets_dir / "manifests"

    @property
    def vault_dir(self) -> Path:
        return self._datasets_dir / ".evaluator_vault"

    def manifest_path(self, split: DatasetSplit | str) -> Path:
        resolved = split if isinstance(split, DatasetSplit) else DatasetSplit(str(split))
        return self.manifests_dir / f"{resolved.value}.json"

    def load_split(self, split: DatasetSplit | str) -> list[CaseManifest]:
        resolved = split if isinstance(split, DatasetSplit) else DatasetSplit(str(split))
        path = self.manifest_path(resolved)
        if not path.is_file():
            return []
        raw_items = json.loads(path.read_text(encoding="utf-8"))
        return [CaseManifest.model_validate(item) for item in raw_items]

    def save_split(self, split: DatasetSplit | str, cases: list[CaseManifest]) -> Path:
        resolved = split if isinstance(split, DatasetSplit) else DatasetSplit(str(split))
        path = self.manifest_path(resolved)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = [case.model_dump(mode="json") for case in cases]
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        return path

    def list_cases(
        self,
        split: DatasetSplit | str | None = None,
        category: str | None = None,
        source_type: DatasetSourceType | str | None = None,
        only_prepared: bool = False,
    ) -> list[CaseManifest]:
        splits: list[DatasetSplit]
        if split is not None:
            splits = [split if isinstance(split, DatasetSplit) else DatasetSplit(str(split))]
        else:
            splits = [DatasetSplit.DEVELOPMENT, DatasetSplit.HELDOUT]

        cases: list[CaseManifest] = []
        for sp in splits:
            cases.extend(self.load_split(sp))

        if category is not None:
            cases = [c for c in cases if c.category == category]
        if source_type is not None:
            st = (
                source_type
                if isinstance(source_type, DatasetSourceType)
                else DatasetSourceType(str(source_type))
            )
            cases = [c for c in cases if c.source_type == st]
        if only_prepared:
            cases = [c for c in cases if c.is_prepared]
        return cases

    def get_case(self, case_id: str) -> CaseManifest:
        for case in self.list_cases():
            if case.case_id == case_id:
                return case
        raise KeyError(f"Unknown dataset case_id: {case_id!r}")

    def get_repo_path(self, case: CaseManifest | str) -> Path:
        manifest = case if isinstance(case, CaseManifest) else self.get_case(case)
        return (self._datasets_dir / manifest.repo_relpath).resolve()

    def case_vault_dir(self, case: CaseManifest | str) -> Path:
        manifest = case if isinstance(case, CaseManifest) else self.get_case(case)
        return (self.vault_dir / manifest.split.value / manifest.case_id).resolve()

    def load_evaluator_spec(self, case: CaseManifest | str) -> EvaluatorSpec:
        vdir = self.case_vault_dir(case)
        spec_path = vdir / "evaluator.json"
        if not spec_path.is_file():
            cid = case.case_id if isinstance(case, CaseManifest) else case
            raise FileNotFoundError(f"EvaluatorSpec not found for {cid}: {spec_path}")
        return EvaluatorSpec.model_validate_json(spec_path.read_text(encoding="utf-8"))

    def get_reference_patch(self, case: CaseManifest | str) -> str:
        spec = self.load_evaluator_spec(case)
        patch_path = (self.case_vault_dir(case) / spec.reference_patch_relpath).resolve()
        return patch_path.read_text(encoding="utf-8")

    def get_hidden_test_path(self, case: CaseManifest | str) -> Path:
        spec = self.load_evaluator_spec(case)
        return (self.case_vault_dir(case) / spec.independent_test_relpath).resolve()

    def validate_vault_isolation(self) -> list[str]:
        """Audit public manifests and public repo trees to guarantee zero vault leakage."""
        violations: list[str] = []
        for split in (DatasetSplit.DEVELOPMENT, DatasetSplit.HELDOUT):
            manifest_file = self.manifest_path(split)
            if not manifest_file.is_file():
                continue
            manifest_raw = manifest_file.read_text(encoding="utf-8")
            for case in self.load_split(split):
                spec = self.load_evaluator_spec(case)
                if spec.known_root_cause and spec.known_root_cause in manifest_raw:
                    violations.append(
                        f"Manifest {manifest_file} leaks known_root_cause for {case.case_id}"
                    )

                repo_dir = self.get_repo_path(case)
                if not repo_dir.exists():
                    continue
                for root_str, dirs, files in os.walk(repo_dir):
                    dirs[:] = [d for d in dirs if d != ".git"]
                    for name in (*dirs, *files):
                        if name in FORBIDDEN_PUBLIC_NAMES or name.startswith("test_independent_"):
                            violations.append(
                                f"Forbidden evaluator artifact {name!r} inside {repo_dir}"
                            )
                    rp = Path(root_str)
                    for fname in files:
                        fpath = rp / fname
                        if fpath.suffix in {".py", ".toml", ".md", ".txt", ".json", ".cfg", ".ini"}:
                            text = fpath.read_text(encoding="utf-8", errors="ignore")
                            if spec.known_root_cause and spec.known_root_cause in text:
                                violations.append(
                                    f"Public file {fpath} leaks known_root_cause for {case.case_id}"
                                )
        return violations


def _run_isolated_reproduction(
    case: CaseManifest,
    repo_dir: Path,
    python_exe: str,
    timeout_seconds: float,
) -> tuple[int, str, str]:
    """Run ``case.reproduction_command`` on a disposable scratch copy with network blocked."""
    scratch_base = find_repo_root(repo_dir) / ".hypocode_tmp" / "prep_repro"
    session_dir = (scratch_base / f"repro_{case.case_id}_{uuid.uuid4().hex[:10]}").resolve()
    work_repo = session_dir / "repo"
    netguard = session_dir / "_netguard"
    try:
        session_dir.mkdir(parents=True, exist_ok=True)
        netguard.mkdir(parents=True, exist_ok=True)
        (netguard / "sitecustomize.py").write_text(_NETGUARD_SITECUSTOMIZE, encoding="utf-8")

        shutil.copytree(
            repo_dir,
            work_repo,
            symlinks=False,
            ignore=lambda _d, names: {
                n for n in names if n in {".git", "__pycache__", ".pytest_cache", ".evaluator_vault"}
            },
        )
        for r_str, dirs, files in os.walk(work_repo):
            rp = Path(r_str)
            for d in dirs:
                try:
                    os.chmod(rp / d, stat.S_IWRITE | stat.S_IREAD | stat.S_IEXEC)
                except OSError:
                    pass
            for f in files:
                try:
                    os.chmod(rp / f, stat.S_IWRITE | stat.S_IREAD)
                except OSError:
                    pass

        argv = _command_to_argv(case.reproduction_command, python_exe)
        env = _sanitized_subprocess_env(work_repo, netguard)
        proc = subprocess.run(
            argv,
            cwd=str(work_repo),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
            shell=False,
        )
        return proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired as exc:
        return 124, "", f"Reproduction timed out after {timeout_seconds}s: {exc}"
    finally:
        safe_cleanup_dir(session_dir)


def _checkout_bugsinpy_repo(
    case: CaseManifest,
    target_repo_dir: Path,
    timeout_seconds: float = 120.0,
) -> tuple[bool, str]:
    """Fetch pinned BugsInPy commits and construct the exact buggy source + fixed test checkout."""
    meta = case.external_metadata
    clone_url = str(meta.get("clone_url", "")).strip()
    buggy_commit = str(meta.get("buggy_commit", "")).strip()
    fixed_commit = str(meta.get("fixed_commit", "")).strip()
    test_files: list[str] = [str(p) for p in meta.get("test_files", [])]

    if not clone_url or not buggy_commit or not fixed_commit:
        return False, "Missing clone_url, buggy_commit, or fixed_commit in external_metadata"

    git_env = os.environ.copy()
    git_env["GIT_TERMINAL_PROMPT"] = "0"

    marker_file = target_repo_dir / ".hypocode_bugsinpy_commit"
    expected_marker = f"{buggy_commit}:{fixed_commit}"
    if target_repo_dir.is_dir() and marker_file.is_file():
        if marker_file.read_text(encoding="utf-8").strip() == expected_marker:
            return True, "Already fetched at pinned commit"

    safe_cleanup_dir(target_repo_dir)
    target_repo_dir.mkdir(parents=True, exist_ok=True)

    def _git(args: list[str]) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(
            ["git", *args],
            cwd=str(target_repo_dir),
            env=git_env,
            capture_output=True,
            timeout=timeout_seconds,
            shell=False,
        )

    try:
        for init_args in (
            ["init", "-q"],
            ["config", "core.autocrlf", "false"],
            ["config", "core.longpaths", "true"],
            ["remote", "add", "origin", clone_url],
        ):
            res = _git(init_args)
            if res.returncode != 0:
                return False, f"git {' '.join(init_args)} failed: {res.stderr.decode('utf-8', 'replace').strip()}"

        for sha in (fixed_commit, buggy_commit):
            fetch_res = _git(["fetch", "--depth", "1", "origin", sha])
            if fetch_res.returncode != 0:
                err_txt = fetch_res.stderr.decode("utf-8", "replace").strip()
                return False, f"git fetch origin {sha} failed: {err_txt}"

        extracted_tests: dict[str, bytes] = {}
        for tfile in test_files:
            norm_tfile = tfile.replace("\\", "/")
            show_res = _git(["show", f"{fixed_commit}:{norm_tfile}"])
            if show_res.returncode != 0:
                err_txt = show_res.stderr.decode("utf-8", "replace").strip()
                return False, f"Failed extracting test file {norm_tfile} at {fixed_commit}: {err_txt}"
            extracted_tests[norm_tfile] = show_res.stdout

        co_res = _git(["checkout", "-f", buggy_commit])
        if co_res.returncode != 0:
            return False, f"git checkout {buggy_commit} failed: {co_res.stderr.decode('utf-8', 'replace').strip()}"

        for rel_tfile, content in extracted_tests.items():
            dst = (target_repo_dir / rel_tfile).resolve()
            if not dst.is_relative_to(target_repo_dir.resolve()):
                return False, f"Unsafe test_file path {rel_tfile!r}"
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(content)

        # Remove .git from dataset repo copy so WorkspaceManager treats it identically to clean trees
        safe_cleanup_dir(target_repo_dir / ".git")
        marker_file.write_text(expected_marker + "\n", encoding="utf-8")
        return True, "Fetched pinned buggy commit and overlaid BugsInPy reproduction test"
    except subprocess.TimeoutExpired as exc:
        return False, f"Git fetch timed out: {exc}"
    except OSError as exc:
        return False, f"Filesystem/Git error during checkout: {exc}"


def _summarize_failure_reason(stdout: str, stderr: str, max_chars: int = 280) -> str:
    combined = "\n".join(part.strip() for part in (stdout, stderr) if part.strip())
    priority_lines = [
        ln.strip().lstrip("E ").strip()
        for ln in combined.splitlines()
        if any(
            tok in ln
            for tok in (
                "ModuleNotFoundError:",
                "ImportError:",
                "SyntaxError:",
                "AttributeError:",
                "TypeError:",
            )
        )
    ]
    if priority_lines:
        unique_msgs = list(dict.fromkeys(priority_lines))
        chosen = "; ".join(unique_msgs[:2])
    else:
        chosen = combined.replace("\n", " ").strip()
    return chosen[:max_chars] if chosen else "Non-zero exit with no diagnostic output"


def prepare_all_datasets(
    datasets_dir: Path | str | None = None,
    python_executable: str | None = None,
    include_real_world: bool = True,
    verify_seeded_patches: bool = True,
    timeout_seconds: float = 90.0,
) -> dict[str, Any]:
    """Validate all 15 seeded cases, prepare/test 5 BugsInPy cases, and update manifest statuses."""
    repo = DatasetRepository(datasets_dir)
    python_exe = str(Path(python_executable).resolve()) if python_executable else sys.executable

    isolation_violations = repo.validate_vault_isolation()
    if isolation_violations:
        raise RuntimeError(
            "Evaluator vault isolation violation(s) detected:\n" + "\n".join(isolation_violations)
        )

    case_reports: list[dict[str, Any]] = []

    for split in (DatasetSplit.DEVELOPMENT, DatasetSplit.HELDOUT):
        cases = repo.load_split(split)
        updated_cases: list[CaseManifest] = []

        for case in cases:
            repo_dir = repo.get_repo_path(case)

            if case.source_type == DatasetSourceType.SEEDED:
                repro_rc, repro_out, repro_err = _run_isolated_reproduction(
                    case,
                    repo_dir=repo_dir,
                    python_exe=python_exe,
                    timeout_seconds=timeout_seconds,
                )
                reproduced = repro_rc != 0
                ref_verified = True
                ref_note = "Skipped reference verification"
                if reproduced and verify_seeded_patches:
                    ref_patch = repo.get_reference_patch(case)
                    ver = verify_case_independently(
                        case=case,
                        datasets_dir=repo.datasets_dir,
                        final_patch=ref_patch,
                        python_executable=python_exe,
                        timeout_seconds=timeout_seconds,
                        isolation_mode=IsolationMode.SUBPROCESS_SANDBOX,
                    )
                    ref_verified = ver.passed
                    ref_note = ver.notes or ""

                is_ready = bool(reproduced and ref_verified)
                blocker = (
                    None
                    if is_ready
                    else (
                        "Buggy repo did not fail reproduction command"
                        if not reproduced
                        else f"Reference patch verification failed: {ref_note}"
                    )
                )
                updated = case.model_copy(
                    update={"is_prepared": is_ready, "blocker_reason": blocker}
                )
                updated_cases.append(updated)
                case_reports.append(
                    {
                        "case_id": case.case_id,
                        "split": split.value,
                        "source_type": case.source_type.value,
                        "is_prepared": is_ready,
                        "reproduction_exit_status": repro_rc,
                        "reference_patch_verified": ref_verified,
                        "setup_status": "ready" if is_ready else "failed_validation",
                        "blocker_reason": blocker,
                    }
                )
                continue

            # Real-world BugsInPy case
            if not include_real_world:
                updated_cases.append(case)
                case_reports.append(
                    {
                        "case_id": case.case_id,
                        "split": split.value,
                        "source_type": case.source_type.value,
                        "is_prepared": case.is_prepared,
                        "setup_status": "skipped",
                        "blocker_reason": case.blocker_reason,
                    }
                )
                continue

            checkout_ok, checkout_msg = _checkout_bugsinpy_repo(
                case,
                target_repo_dir=repo_dir,
                timeout_seconds=max(timeout_seconds, 120.0),
            )
            meta = dict(case.external_metadata)
            meta["host_python_tested"] = sys.version.split()[0]

            if not checkout_ok:
                meta["setup_status"] = "blocked_checkout"
                blocker = f"Git checkout blocked: {checkout_msg}"
                updated = case.model_copy(
                    update={
                        "is_prepared": False,
                        "blocker_reason": blocker,
                        "external_metadata": meta,
                    }
                )
                updated_cases.append(updated)
                case_reports.append(
                    {
                        "case_id": case.case_id,
                        "split": split.value,
                        "source_type": case.source_type.value,
                        "is_prepared": False,
                        "checkout_ok": False,
                        "setup_status": "blocked_checkout",
                        "blocker_reason": blocker,
                    }
                )
                continue

            repro_rc, repro_out, repro_err = _run_isolated_reproduction(
                case,
                repo_dir=repo_dir,
                python_exe=python_exe,
                timeout_seconds=timeout_seconds,
            )
            ref_patch = repo.get_reference_patch(case)
            ver = verify_case_independently(
                case=case,
                datasets_dir=repo.datasets_dir,
                final_patch=ref_patch,
                python_executable=python_exe,
                timeout_seconds=timeout_seconds,
                isolation_mode=IsolationMode.SUBPROCESS_SANDBOX,
            )

            if repro_rc != 0 and ver.passed:
                meta["setup_status"] = "ready_local_sandbox"
                meta["execution_backend"] = "subprocess_sandbox"
                updated = case.model_copy(
                    update={
                        "is_prepared": True,
                        "blocker_reason": None,
                        "external_metadata": meta,
                    }
                )
                updated_cases.append(updated)
                case_reports.append(
                    {
                        "case_id": case.case_id,
                        "split": split.value,
                        "source_type": case.source_type.value,
                        "is_prepared": True,
                        "checkout_ok": True,
                        "reproduction_exit_status": repro_rc,
                        "reference_patch_verified": True,
                        "setup_status": "ready_local_sandbox",
                        "blocker_reason": None,
                    }
                )
            else:
                diag = _summarize_failure_reason(
                    f"{repro_out}\n{ver.stdout}",
                    f"{repro_err}\n{ver.stderr}",
                )
                if repro_rc == 0:
                    blocker = (
                        f"Bug did not fail under host Python {sys.version.split()[0]} "
                        f"(upstream requires Python {case.python_requirement})."
                    )
                else:
                    blocker = (
                        f"Legacy dependency / Python {case.python_requirement} environment "
                        f"incompatibility on host Python {sys.version.split()[0]} "
                        f"(offline sandbox without legacy wheel installation): {diag}"
                    )
                meta["setup_status"] = "blocked_legacy_environment"
                updated = case.model_copy(
                    update={
                        "is_prepared": False,
                        "blocker_reason": blocker,
                        "external_metadata": meta,
                    }
                )
                updated_cases.append(updated)
                case_reports.append(
                    {
                        "case_id": case.case_id,
                        "split": split.value,
                        "source_type": case.source_type.value,
                        "is_prepared": False,
                        "checkout_ok": True,
                        "reproduction_exit_status": repro_rc,
                        "reference_patch_verified": ver.passed,
                        "setup_status": "blocked_legacy_environment",
                        "blocker_reason": blocker,
                    }
                )

        repo.save_split(split, updated_cases)

    seeded_ready = sum(
        1 for item in case_reports if item["source_type"] == "seeded" and item["is_prepared"]
    )
    real_ready = sum(
        1 for item in case_reports if item["source_type"] == "real_world" and item["is_prepared"]
    )
    real_blocked = sum(
        1
        for item in case_reports
        if item["source_type"] == "real_world" and not item["is_prepared"]
    )

    distinct_real_repos = sorted(
        {
            str(c.external_metadata.get("clone_url"))
            for c in repo.list_cases(
                split=DatasetSplit.HELDOUT,
                source_type=DatasetSourceType.REAL_WORLD,
            )
            if c.external_metadata.get("clone_url")
        }
    )

    report_payload: dict[str, Any] = {
        "generated_at": utc_now_iso(),
        "host_python": sys.version.split()[0],
        "platform": sys.platform,
        "seeded_total": sum(1 for item in case_reports if item["source_type"] == "seeded"),
        "seeded_prepared": seeded_ready,
        "real_world_total": sum(1 for item in case_reports if item["source_type"] == "real_world"),
        "real_world_prepared": real_ready,
        "real_world_blocked": real_blocked,
        "distinct_real_world_repositories": distinct_real_repos,
        "tried_and_replaced_legacy_cases": [dict(entry) for entry in TRIED_AND_REPLACED_LEGACY_CASES],
        "vault_isolation_clean": True,
        "cases": case_reports,
    }

    report_path = repo.manifests_dir / "preparation_report.json"
    report_path.write_text(json.dumps(report_payload, indent=2) + "\n", encoding="utf-8")
    return report_payload


prepare_datasets = prepare_all_datasets
