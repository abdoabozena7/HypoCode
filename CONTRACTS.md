# HypoCode Shared Data Contracts & Interfaces

All runtime components communicate exclusively through validated Pydantic v2 models defined in `src/hypocode/contracts.py` and configuration settings in `src/hypocode/config.py`.

## 1. Workflow & Status Enumerations

- **`WorkflowPhase`**: `INITIALIZE`, `REPRODUCE`, `HYPOTHESIZE`, `PLAN_EXPERIMENTS`, `SELECT_EXPERIMENT`, `EXECUTE`, `UPDATE_EVIDENCE`, `DECIDE`, `REPAIR`, `VERIFY`, `REPORT`.
- **`HypothesisStatus`**: `Untested`, `Investigating`, `Supported`, `Contradicted`, `Inconclusive`.
- **`ExperimentStatus`**: `Candidate`, `Selected`, `Running`, `Completed`, `Failed`, `Skipped`.
- **`EvidenceRelation`**: `supporting`, `contradicting`, `inconclusive`.
- **`StrategyName`**:
  - `conventional` — Strategy A: Conventional Coding Agent loop.
  - `hypothesis` — Strategy B: Structured hypotheses + LLM experiment selection.
  - `hypocode` — Strategy C: Structured hypotheses + algorithmic EIG/cost selection.
- **`ProviderKind`**: `ollama`, `openai_compatible`, `scripted`.
- **`FinalStatus`**:
  - `verified_fixed` — Reproduction, visible regression, and independent hidden verification all passed.
  - `visible_tests_passed` — Visible reproduction and project tests passed where no hidden evaluator exists.
  - `unreproducible` — Reported bug did not fail under the reproduction command in Stage 1.
  - `failed_verification` — Patch was attempted, but verification tests failed.
  - `inconclusive` — Investigation budget exhausted without verified repair.
  - `blocked` — Safe execution isolation or environment prerequisites unavailable.
  - `cancelled` — Cancelled via `RunControl`.
  - `infrastructure_error` — Unexpected provider/tool infrastructure error (tracked separately from debugging failures).

## 2. Tool & Workspace Contracts

### Required 11 Coding Tools (`ToolName`)
1. `list_files(directory: str = ".", pattern: str = "*", max_depth: int = 4)`
2. `read_file(file_path: str, start_line: int = 1, end_line: int | None = None)`
3. `search_code(pattern: str, directory: str = ".", file_glob: str = "*.py", case_sensitive: bool = True)`
4. `apply_patch(file_path: str | None = None, old_text: str | None = None, new_text: str | None = None, edits: list[PatchEdit] | None = None, unified_diff: str | None = None)`
   - **Mandatory invariant**: Must re-read modified files from disk and run `git diff` to verify actual file mutation. Claims without verified disk mutation + non-empty diff fail with non-zero `exit_status`.
5. `run_command(argv: list[str] | str, timeout_seconds: float | None = None, cwd_relpath: str = ".")`
   - Executes without unrestricted shell expansion (`shell=False`), enforces output caps and timeouts, and strips sensitive host environment variables.
6. `run_tests(target: str = "", extra_args: list[str] | None = None, timeout_seconds: float | None = None)`
7. `inspect_git_diff(file_path: str | None = None, stat_only: bool = False)`
8. `create_probe(probe_name: str, python_code: str, description: str = "")`
   - Writes `.hypocode_probes/<probe_name>.py` tracked outside repository commits.
9. `run_probe(probe_name: str, args: list[str] | None = None, timeout_seconds: float | None = None)`
10. `reset_workspace(clean_probes: bool = True)`
    - Restores tracked files to initial buggy baseline commit and removes untracked artifacts.
11. `collect_environment_info()`
    - Captures Python version, platform, installed packages summary, and isolation mode.

### `ToolResult`
Every tool invocation returns a `ToolResult` and persists a full `RawEvidenceArtifact` JSON file:
- `invocation_id: str`
- `tool_name: ToolName`
- `validated_arguments: dict[str, Any]`
- `exit_status: int`
- `stdout: str` (may be context-bounded; full output always in `RawEvidenceArtifact`)
- `stderr: str`
- `duration_seconds: float`
- `affected_files: list[str]`
- `error_info: str | None`
- `evidence_artifact_ref: str`
- `timestamp: str`

## 3. Scientific Engine Contracts

### `Hypothesis`
- `id: str` (`H1`, `H2`, `H3`, or `H_UNK`)
- `description: str`
- `suspected_files: list[str]`
- `suspected_functions: list[str]`
- `supporting_observations: list[str]`
- `contradicting_observations: list[str]`
- `initial_rank: int`
- `weight: float` (normalized `[0, 1]`; internal approximate belief weight)
- `status: HypothesisStatus`
- `evidence_refs: list[str]`
- `is_unknown_placeholder: bool`
- `revision_round: int`

### `ExperimentPlan` & Information Gain Math
- `id: str`
- `title: str`
- `what_is_tested: str`
- `distinguishes_hypotheses: list[str]`
- `predictions: dict[str, OutcomePrediction]` (`pass_likelihood` $\in [0, 1]$, `expected_observation`)
- `tool_name: ToolName`
- `tool_arguments: dict[str, Any]`
- `probe_code: str | None` (if set, engine creates probe via `create_probe` then runs `run_probe`)
- `estimated_cost: float` ($> 0$)
- `required_preconditions: list[str]`
- `temporarily_modifies_code: bool`
- `observable_check: ObservableCheck` (`exit_zero`, `exit_nonzero`, `stdout_contains`, `stdout_not_contains`, `stderr_contains`, `stdout_regex`)
- `observable_assertion: str`
- Computed selection fields:
  - `current_entropy`: $H(W) = -\sum_{w_i > 0} w_i \log_2 w_i$
  - `expected_remaining_entropy`: $\sum_{o \in \{\text{match}, \text{mismatch}\}} P(O=o) H(W \mid O=o)$
  - `expected_information_gain`: $\max(0, H(W) - \mathbb{E}[H(W \mid O)])$
  - `selection_score`: $\text{EIG} / \max(\text{estimated\_cost}, 0.05)$
- Deterministic tie-breaking: `(-round(score, 9), -round(eig, 9), round(cost, 9), id)`.

## 4. Provider Interface

`ModelProvider` (`src/hypocode/providers/base.py`):
- `provider_kind: ProviderKind`
- `model_name: str`
- `is_scripted: bool`
- `complete_json(system_prompt: str, user_prompt: str, task_tag: str, context_metadata: dict[str, Any] | None = None) -> ModelResponse`

## 5. Event Stream (`events.jsonl`) & Investigation Report (`report.json`)

Every runtime step emits an `InvestigationEvent` appended as one JSON object per line to `artifacts/runs/<run_id>/events.jsonl` and broadcast to optional in-memory subscribers (such as the Textual TUI).

At run completion, `InvestigationReport` is persisted to `artifacts/runs/<run_id>/report.json`, containing:
- Run identity, strategy, provider metadata (`is_scripted`), case ID, split, timestamps, duration
- `final_status: FinalStatus`
- `reproduction_evidence_ref: str | None`
- `hypotheses: list[Hypothesis]`
- `experiments: list[ExperimentPlan]`
- `evidence_records: list[EvidenceRecord]`
- `root_cause_explanation: str` + `root_cause_evidence_refs: list[str]`
- `suspected_root_cause_files: list[str]` + `suspected_root_cause_functions: list[str]`
- `final_patch: str`
- `visible_verification: VerificationSummary | None`
- `independent_verification: VerificationSummary | None`
- `metrics: RunMetrics` (experiments, tool_calls, model_calls, source_edits, time_to_supported_hypothesis_seconds, total_duration_seconds, input_tokens, output_tokens, estimated_cost_usd, regression_failures)

## 6. Dataset & Benchmark Output Schemas

- Public case manifest: `datasets/manifests/<split>.json` (`list[CaseManifest]`)
- Private evaluator vault: `datasets/.evaluator_vault/<split>/<case_id>/evaluator.json` (`EvaluatorSpec`)
- Benchmark outputs written to `artifacts/benchmarks/<benchmark_id>/`:
  - `results.json`: full list of `BenchmarkCaseResult` objects
  - `results.csv`: flat tabular export of every strategy/case/repeat run
  - `metrics.json`: aggregated `StrategyAggregateMetrics` with explicit denominators (`numerator`, `denominator`, `rate`) and `is_scripted_smoke_run` flag
  - `comparison.md`: Markdown summary table and honest findings
  - `report.html`: Self-contained HTML report with inline SVG comparison charts, per-case breakdown, and artifact paths
