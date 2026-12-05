"""Dataset integrity, strict evaluator vault isolation, and live reproduction tests."""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

import pytest

from hypocode.config import find_repo_root
from hypocode.contracts import DatasetSourceType, DatasetSplit
from hypocode.evaluation import DatasetRepository, verify_case_independently
from hypocode.evaluation.datasets import FORBIDDEN_PUBLIC_NAMES, _run_isolated_reproduction

EXPECTED_CATEGORIES = {
    "caching_state",
    "data_parsing",
    "boundary_logic",
    "config_errors",
    "multifile_integration",
}


@pytest.fixture(scope="module")
def dataset_repo() -> DatasetRepository:
    return DatasetRepository(find_repo_root() / "datasets")


def test_seeded_and_real_world_manifest_counts_and_categories(dataset_repo: DatasetRepository) -> None:
    dev_cases = dataset_repo.load_split(DatasetSplit.DEVELOPMENT)
    heldout_cases = dataset_repo.load_split(DatasetSplit.HELDOUT)

    assert len(dev_cases) == 5
    assert all(c.source_type == DatasetSourceType.SEEDED for c in dev_cases)
    assert {c.category for c in dev_cases} == EXPECTED_CATEGORIES

    seeded_heldout = [c for c in heldout_cases if c.source_type == DatasetSourceType.SEEDED]
    real_heldout = [c for c in heldout_cases if c.source_type == DatasetSourceType.REAL_WORLD]

    assert len(seeded_heldout) == 10
    assert len(real_heldout) >= 8

    all_seeded = [*dev_cases, *seeded_heldout]
    assert len(all_seeded) == 15
    cat_counts = Counter(c.category for c in all_seeded)
    assert set(cat_counts.keys()) == EXPECTED_CATEGORIES
    for cat, count in cat_counts.items():
        assert count == 3, f"Expected 3 cases for category {cat}, got {count}"

    # Verify each seeded repo is a multi-file Python mini-project with visible test_reproduce.py
    for case in all_seeded:
        repo_path = dataset_repo.get_repo_path(case)
        assert repo_path.is_dir(), f"Missing repo for {case.case_id}"
        repro_test = repo_path / "tests" / "test_reproduce.py"
        assert repro_test.is_file(), f"Missing tests/test_reproduce.py for {case.case_id}"
        non_test_py = [
            p
            for p in repo_path.rglob("*.py")
            if "tests" not in p.parts and p.name != "__init__.py"
        ]
        assert len(non_test_py) >= 2, f"{case.case_id} should have >= 2 non-init source modules"


def test_real_world_bugsinpy_metadata_and_preparation_honesty(dataset_repo: DatasetRepository) -> None:
    real_cases = dataset_repo.list_cases(
        split=DatasetSplit.HELDOUT,
        source_type=DatasetSourceType.REAL_WORLD,
    )
    assert len(real_cases) >= 8
    assert [c.case_id for c in real_cases][:5] == [
        "real-001",
        "real-002",
        "real-003",
        "real-004",
        "real-005",
    ]
    assert [c.case_id for c in real_cases] == [
        f"real-{idx:03d}" for idx in range(1, len(real_cases) + 1)
    ]

    projects: set[str] = set()
    for case in real_cases:
        assert case.requires_third_party_isolation is True
        meta = case.external_metadata
        assert meta.get("benchmark_source") == "soarsmu/bugsinpy"
        assert len(str(meta.get("buggy_commit", ""))) == 40
        assert len(str(meta.get("fixed_commit", ""))) == 40
        assert str(meta.get("clone_url", "")).startswith("https://github.com/")
        projects.add(str(meta.get("bugsinpy_project")))

        # Honest blocker accounting: unprepared cases must carry an explicit blocker_reason
        if not case.is_prepared:
            assert case.blocker_reason is not None and len(case.blocker_reason.strip()) > 10
        else:
            assert case.blocker_reason is None

        # Vault spec and real reference patch must exist
        spec = dataset_repo.load_evaluator_spec(case)
        assert spec.case_id == case.case_id
        assert dataset_repo.get_reference_patch(case).strip().startswith("diff --git")

    assert len(projects) >= 3, f"Expected multiple (>=3) distinct BugsInPy projects, got {projects}"

    prep_report_path = dataset_repo.manifests_dir / "preparation_report.json"
    assert prep_report_path.is_file()
    prep_report = json.loads(prep_report_path.read_text(encoding="utf-8"))
    assert prep_report["seeded_total"] == 15
    assert prep_report["seeded_prepared"] == 15
    assert prep_report["real_world_total"] == len(real_cases)
    assert prep_report["real_world_prepared"] == len(real_cases)
    assert prep_report["vault_isolation_clean"] is True


def test_strict_evaluator_vault_isolation_and_zero_leakage(dataset_repo: DatasetRepository) -> None:
    violations = dataset_repo.validate_vault_isolation()
    assert violations == []

    for case in dataset_repo.list_cases():
        spec = dataset_repo.load_evaluator_spec(case)
        assert spec.known_root_cause.strip()
        assert spec.root_cause_files
        assert spec.root_cause_functions

        hidden_path = dataset_repo.get_hidden_test_path(case)
        assert hidden_path.is_file()
        if case.source_type == DatasetSourceType.SEEDED:
            hidden_text = hidden_path.read_text(encoding="utf-8")
            assert hidden_text.count("def test_") >= 3

        repo_dir = dataset_repo.get_repo_path(case)
        if not repo_dir.exists():
            continue

        for item in repo_dir.rglob("*"):
            if ".git" in item.parts:
                continue
            assert item.name not in FORBIDDEN_PUBLIC_NAMES
            assert not item.name.startswith("test_independent_")
            if item.is_file() and item.suffix in {".py", ".toml", ".txt", ".md", ".json"}:
                content = item.read_text(encoding="utf-8", errors="ignore")
                assert spec.known_root_cause not in content


@pytest.mark.parametrize(
    "case_id",
    [
        "cache-001",
        "cache-002",
        "cache-003",
        "parse-001",
        "parse-002",
        "parse-003",
        "logic-001",
        "logic-002",
        "logic-003",
        "config-001",
        "config-002",
        "config-003",
        "integ-001",
        "integ-002",
        "integ-003",
    ],
)
def test_seeded_case_reproduces_and_reference_patch_passes_clean_room(
    dataset_repo: DatasetRepository,
    case_id: str,
) -> None:
    case = dataset_repo.get_case(case_id)
    repo_dir = dataset_repo.get_repo_path(case)

    # (a) Buggy repo MUST fail reproduction_command
    rc, stdout, stderr = _run_isolated_reproduction(
        case=case,
        repo_dir=repo_dir,
        python_exe=sys.executable,
        timeout_seconds=60.0,
    )
    assert rc != 0, f"{case_id} did not fail on buggy repo!\nSTDOUT:\n{stdout}\nSTDERR:\n{stderr}"

    # (b) Clean-room copy with reference.patch + hidden_tests MUST pass both visible and independent suites
    ref_patch = dataset_repo.get_reference_patch(case)
    summary = verify_case_independently(
        case=case,
        datasets_dir=dataset_repo.datasets_dir,
        final_patch=ref_patch,
        python_executable=sys.executable,
        timeout_seconds=60.0,
    )
    assert summary.is_independent is True
    assert summary.passed is True, (
        f"{case_id} reference patch failed clean-room verification:\n"
        f"notes={summary.notes}\nstdout={summary.stdout}\nstderr={summary.stderr}"
    )
    assert summary.exit_status == 0
    assert summary.regression_failures == 0


def test_prepared_real_world_cases_reproduce_and_verify_clean_room(
    dataset_repo: DatasetRepository,
) -> None:
    prepared_real = dataset_repo.list_cases(
        split=DatasetSplit.HELDOUT,
        source_type=DatasetSourceType.REAL_WORLD,
        only_prepared=True,
    )
    assert len(prepared_real) >= 1
    for case in prepared_real:
        rc, _out, _err = _run_isolated_reproduction(
            case=case,
            repo_dir=dataset_repo.get_repo_path(case),
            python_exe=sys.executable,
            timeout_seconds=60.0,
        )
        assert rc != 0
        ref_patch = dataset_repo.get_reference_patch(case)
        ver = verify_case_independently(
            case=case,
            datasets_dir=dataset_repo.datasets_dir,
            final_patch=ref_patch,
            python_executable=sys.executable,
            timeout_seconds=60.0,
        )
        assert ver.passed is True
        assert ver.exit_status == 0
