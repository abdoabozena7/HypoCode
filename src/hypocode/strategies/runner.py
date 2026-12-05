"""Unified strategy execution dispatcher for Strategies A, B, and C."""

from __future__ import annotations

from pathlib import Path

from hypocode.contracts import (
    DatasetSourceType,
    DatasetSplit,
    EventCallback,
    IndependentVerifierCallback,
    InvestigationBudget,
    InvestigationReport,
    ModelProviderProtocol,
    RunControl,
    StrategyName,
    ToolExecutorProtocol,
)
from hypocode.strategies.agentless_baseline import AgentlessBaselineRunner
from hypocode.strategies.conventional import ConventionalAgentRunner
from hypocode.strategies.escalated import EscalatedScientificRunner
from hypocode.strategies.hypocode_agent import HypoCodeAgentRunner
from hypocode.strategies.hypothesis_agent import HypothesisAgentRunner


def execute_strategy_run(
    *,
    strategy: StrategyName | str,
    tool_executor: ToolExecutorProtocol,
    provider: ModelProviderProtocol,
    bug_report: str,
    reproduction_command: str,
    visible_test_command: str | None = None,
    case_id: str = "local-project",
    split: DatasetSplit = DatasetSplit.LOCAL,
    source_type: DatasetSourceType = DatasetSourceType.USER_PROJECT,
    budget: InvestigationBudget | None = None,
    run_artifacts_dir: Path,
    run_id: str | None = None,
    run_control: RunControl | None = None,
    on_event: EventCallback | None = None,
    independent_verifier: IndependentVerifierCallback | None = None,
) -> InvestigationReport:
    """Dispatch an investigation run for ``conventional``, ``hypothesis``, or ``hypocode``."""
    resolved_strategy = (
        strategy if isinstance(strategy, StrategyName) else StrategyName(str(strategy))
    )
    artifacts_path = Path(run_artifacts_dir)

    common_kwargs = {
        "tool_executor": tool_executor,
        "provider": provider,
        "bug_report": bug_report,
        "reproduction_command": reproduction_command,
        "visible_test_command": visible_test_command,
        "case_id": case_id,
        "split": split,
        "source_type": source_type,
        "budget": budget,
        "run_artifacts_dir": artifacts_path,
        "run_id": run_id,
        "run_control": run_control,
        "on_event": on_event,
        "independent_verifier": independent_verifier,
    }

    if resolved_strategy == StrategyName.CONVENTIONAL:
        return ConventionalAgentRunner(**common_kwargs).run()
    if resolved_strategy == StrategyName.HYPOTHESIS:
        return HypothesisAgentRunner(**common_kwargs).run()
    if resolved_strategy == StrategyName.HYPOCODE:
        return HypoCodeAgentRunner(**common_kwargs).run()
    if resolved_strategy == StrategyName.AGENTLESS:
        return AgentlessBaselineRunner(**common_kwargs).run()
    if resolved_strategy == StrategyName.ESCALATED:
        return EscalatedScientificRunner(**common_kwargs).run()
    raise ValueError(f"Unsupported strategy: {resolved_strategy!r}")
