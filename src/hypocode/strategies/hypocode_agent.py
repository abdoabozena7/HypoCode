"""Strategy C: HypoCode scientific debugging agent with algorithmic EIG/Cost selection."""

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
from hypocode.engine.controller import InvestigationController


class HypoCodeAgentRunner:
    """Strategy C runner: full scientific FSM with algorithmic Expected Information Gain / Cost selection."""

    def __init__(
        self,
        *,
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
    ) -> None:
        self._controller = InvestigationController(
            strategy=StrategyName.HYPOCODE,
            selection_mode="information_gain",
            tool_executor=tool_executor,
            provider=provider,
            bug_report=bug_report,
            reproduction_command=reproduction_command,
            visible_test_command=visible_test_command,
            case_id=case_id,
            split=split,
            source_type=source_type,
            budget=budget,
            run_artifacts_dir=run_artifacts_dir,
            run_id=run_id,
            run_control=run_control,
            on_event=on_event,
            independent_verifier=independent_verifier,
        )

    def run(self) -> InvestigationReport:
        """Execute Strategy C investigation."""
        return self._controller.run()
