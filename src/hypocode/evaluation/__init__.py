"""Dataset management, clean-room independent verification, metrics, and benchmark reporting."""

from hypocode.evaluation.benchmark import BenchmarkRunner, generate_comparison_markdown
from hypocode.evaluation.datasets import DatasetRepository, prepare_all_datasets, prepare_datasets
from hypocode.evaluation.html_report import generate_html_report
from hypocode.evaluation.metrics import (
    build_case_result,
    build_suite_summary,
    compute_single_strategy_metrics,
    compute_strategy_metrics,
    evaluate_root_cause_localization,
    make_rate_metric,
)
from hypocode.evaluation.verifier import make_independent_verifier, verify_case_independently

__all__ = [
    "BenchmarkRunner",
    "DatasetRepository",
    "build_case_result",
    "build_suite_summary",
    "compute_single_strategy_metrics",
    "compute_strategy_metrics",
    "evaluate_root_cause_localization",
    "generate_comparison_markdown",
    "generate_html_report",
    "make_independent_verifier",
    "make_rate_metric",
    "prepare_all_datasets",
    "prepare_datasets",
    "verify_case_independently",
]
