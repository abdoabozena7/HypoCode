# HypoCode Implementation & Verification Report

## 1. Executive Summary

**HypoCode** has been implemented from scratch as a complete, independently tested Python application demonstrating autonomous scientific debugging via competing root-cause hypotheses, controlled diagnostic probe experiments, algorithmic Expected Information Gain (`Score = EIG / Cost`) selection, isolated Git workspace execution, and clean-room independent patch verification.

All **10 Integration Gates** plus **3 Audited Post-Baseline Improvement Cycles (`audit/`, `55.0 -> 69.0 -> 73.0 / 100.0`)** have been completed and verified with real execution artifacts:
- **91 automated tests passing** (`pytest -q`), covering workspace isolation, all 11 typed tools, real `hypocode-sandbox:py312` `DOCKER_NONE_NET` kernel network isolation + timeout cleanup, 4-state `ExperimentValidity` + C-speed `sys.setprofile` runtime function tracing + 17-case adversarial probe validity suite (`tests/test_probe_validity.py`), strict IEEE-754 complement-invariant belief updating, FSM state transitions, model providers, all 3 strategies, headless Textual UI geometry/flows, interactive Web Workbench (`hypocode web` + live public static explorer <https://abdoabozena7.github.io/HypoCode/>), Developer PR/CI Markdown Triage Briefs (`--export-pr-report`), dataset vault isolation across all **24 cases** (15 seeded + 9 real-world `BugsInPy` bugs), benchmark provenance manifests, and CLI round-trips.
- **Live Local Model Execution Verified (`224` Live Runs Total Across 3 Models)**: Executed real multi-strategy, snapshot-forked selector, unseen generalization, and `nvidia-smi` hardware GPU Joule benchmarks across **`qwen2.5-coder:7b`**, **`gemma4:e4b`**, and **`qwen2.5-coder:3b`**, achieving clean-room verified repairs on **2 distinct genuine open-source `BugsInPy` defects** (`PySnooper #3` `real-001` and `cookiecutter #3` `real-002`) plus unseen multi-file `integ-002` and `config-003`.

---

## 2. Multi-Agent Development Ownership & Execution

Development followed strict non-overlapping file ownership across native high-capability workers coordinated against canonical contracts (`src/hypocode/contracts.py`, `src/hypocode/config.py`):

| Role | Scope & Owned Paths | Verification Suite |
| :--- | :--- | :--- |
| **Integration Coordinator** | `ARCHITECTURE.md`, `CONTRACTS.md`, `TODO.md`, `contracts.py`, `config.py`, `runtime.py`, `cli.py`, `dev_smoke_scripts.py`, `EXPERIMENTS.md`, `README.md`, `IMPLEMENTATION_REPORT.md` | `tests/test_integration.py`, `tests/test_cli.py` |
| **Worker A** | `src/hypocode/workspace/`, `src/hypocode/tools/` | `tests/test_workspace.py`, `tests/test_tools.py` |
| **Worker B** | `src/hypocode/providers/`, `src/hypocode/engine/`, `src/hypocode/strategies/` | `tests/test_information_gain.py`, `tests/test_engine.py`, `tests/test_providers.py`, `tests/test_strategies.py` |
| **Worker C** | `src/hypocode/tui/` (`theme.tcss`, `state.py`, `widgets.py`, `app.py`) | `tests/test_tui.py` |
| **Worker D / D2** | `datasets/`, `scripts/prepare_datasets.py`, `src/hypocode/evaluation/` (separated from engine worker so algorithm code never inspected held-out reference patches) | `tests/test_datasets.py`, `tests/test_evaluation.py` |
| **Worker E (QA)** | Independent read-only code & execution audit (`QA_FINDINGS.md`) | Full suite + CLI + layout geometry verification |

---

## 3. Gate-by-Gate Evidence Ledger (Gates 1–10)

| Gate | Requirement | Status | Concrete Evidence Artifacts |
| :--- | :--- | :---: | :--- |
| **Gate 1** | Shared contracts and architecture agreed | **COMPLETED** | `ARCHITECTURE.md`, `CONTRACTS.md`, `TODO.md`, `src/hypocode/contracts.py`, `src/hypocode/config.py` |
| **Gate 2** | All 11 coding tools pass independent execution tests | **COMPLETED** | `src/hypocode/tools/executor.py`, `tests/test_tools.py` (all 11 tools, traversal rejection, combined Python flag guard, timeouts, process-tree termination, post-patch re-read & `git diff` verification) |
| **Gate 3** | Workspace isolation, reset, and evidence persistence verified | **COMPLETED** | `src/hypocode/workspace/manager.py`, `src/hypocode/workspace/artifacts.py`, `tests/test_workspace.py` (disposable Git baseline commits, `.hypocode_probes/` cleanup, untruncated `RawEvidenceArtifact` JSON files) |
| **Gate 4** | Information-gain algorithm passes deterministic tests | **COMPLETED** | `src/hypocode/engine/information_gain.py`, `tests/test_information_gain.py` (uniform weights, Shannon entropy, EIG, zero-IG, cost sensitivity, inconclusive/contradictory updates, `H_UNK`, tie-breaking) |
| **Gate 5** | Agent completes end-to-end scripted debugging case | **COMPLETED** | `tests/test_integration.py`, `artifacts/benchmarks/smoke_dev_v1/runs/smoke_dev_v1_cache-001_hypocode_r1/report.json` & `events.jsonl` |
| **Gate 6** | Dataset cases checked for reproducibility and evaluator isolation | **COMPLETED** | `datasets/manifests/development.json` (5 seeded), `datasets/manifests/heldout.json` (10 seeded + 5 BugsInPy real-world), `datasets/manifests/preparation_report.json` (`20/20` prepared & reference-patch verified on Python 3.13.7; `vault_isolation_clean: true`), `tests/test_datasets.py` |
| **Gate 7** | TUI displays real investigation events and terminal output | **COMPLETED** | `src/hypocode/tui/app.py`, `tests/test_tui.py` (headless pilot + non-zero `TabPane` geometry checks), `artifacts/demos/tui_investigation_replay.svg`, `tui_experiments_view.svg`, `tui_patch_view.svg`, `tui_benchmarks_view.svg` (captured from live `gemma4:e4b` run) |
| **Gate 8** | All three strategies run through identical evaluation infrastructure | **COMPLETED** | `src/hypocode/evaluation/benchmark.py`, `artifacts/benchmarks/smoke_dev_v1/` (`results.json`, `results.csv`, `metrics.json`, `comparison.md`, `report.html`) |
| **Gate 9** | Live-model development demonstration executed | **COMPLETED** | Live local Ollama runs with `gemma4:e4b` (`artifacts/benchmarks/live_dev_gemma4/` 5-case suite + `artifacts/benchmarks/live_gemma4_cache001/` 0-infra-error 3-strategy suite where `hypocode` achieved `VERIFIED_FIXED` in 135.9s / 3 model calls / 13 tool calls) and `qwen2.5-coder:3b` (`artifacts/benchmarks/live_qwen25coder_cache001/`) |
| **Gate 10** | Independent QA reviews integrated application and all claimed results | **COMPLETED** | `QA_FINDINGS.md` (Worker E initial audit + remediation verification across `QA-001`–`QA-009`) |

---

## 4. Independent QA Findings & Transparent Remediation Audit Trail

Worker E conducted an independent read-only audit (`QA_FINDINGS.md`) prior to final sign-off and logged 9 actionable findings without silently modifying code. Every finding was transparently remediated and covered by automated regression tests:

1. **`QA-001` (`CRITICAL` — Resolved)**: Textual `8.2.8` `TabbedContent` wraps `TabPane` inside an internal `ContentSwitcher` with `height: auto`, causing `TabPane { height: 100%; }` to collapse to `height=0`.
   - *Fix*: Added `#main-tabs > ContentSwitcher { width: 100%; height: 1fr; }` and `TabPane { height: 1fr; }` in `src/hypocode/tui/theme.tcss`, updated `scripts/capture_tui_demo.py` pause timing, regenerated all four `artifacts/demos/*.svg` captures (verified non-blank body text), and added `region.height > 10` assertions in `tests/test_tui.py`.
2. **`QA-002` (`MAJOR` — Resolved)**: `HypoCodeApp.on_select_changed` lacked `and not self.state.is_replay` on `#case-select`, overwriting Replay header `Project`/`Case` on mount.
   - *Fix*: Added `and not self.state.is_replay` guard in `src/hypocode/tui/app.py` and added regression assertion `assert app.state.case_id == report.case_id` in `tests/test_tui.py`.
3. **`QA-003` (`MAJOR` — Resolved)**: Probe experiments requiring 2 tool calls (`create_probe` + `run_probe`) when only 1 tool call remained evaluated `create_probe` stdout instead of raising budget exhaustion.
   - *Fix*: Enforced `self._tool_calls + 2 <= self.budget.max_tool_calls` before `CREATE_PROBE` in `src/hypocode/engine/controller.py` and added `test_qa003_probe_tool_budget_boundary_and_qa007_test_dir_protection` in `tests/test_engine.py`.
4. **`QA-004` (`MINOR` — Resolved)**: `ExperimentStatus.SKIPPED` rendered `[○ CANDIDATE]` instead of `[- SKIPPED]`. Fixed in `src/hypocode/tui/widgets.py` and tested in `tests/test_tui.py`.
5. **`QA-005` (`MINOR` — Resolved)**: Corrected `EXPERIMENTS.md` `smoke_dev_v1` `conventional` mean model calls (`4.00`) and exact `real-002` commit prefixes (`5c282f020a8d...` / `7129d4742067...`).
6. **`QA-006` (`MINOR` — Resolved)**: Blocked combined short Python flags (`-Es`, `-IS`) and `--isolated` in `src/hypocode/tools/executor.py` when subprocess network blocking is active; tested in `tests/test_tools.py`.
7. **`QA-007` (`MINOR` — Resolved)**: Strengthened `is_test_file_path` in `src/hypocode/engine/controller.py` to protect all files inside `tests/`, `test/`, and `hidden_tests/` directories; tested in `tests/test_engine.py`.
8. **`QA-008` (`MINOR` — Resolved)**: Added recursive child process termination via `psutil` on subprocess timeout in `src/hypocode/tools/executor.py`, and updated `controller.py` to evaluate `ObservableCheck` against untruncated `RawEvidenceArtifact` stdout/stderr.
9. **`QA-009` (`MINOR` — Resolved)**: Cleaned temporary scratch workspaces under `.hypocode_tmp`, checked off verified items in `TODO.md`, and completed `IMPLEMENTATION_REPORT.md`.

---

## 5. Known Limitations & Epistemic Disclaimers

1. **Approximate Belief Weights**: Hypothesis weights and `OutcomePrediction.pass_likelihood` values are internal heuristic decision quantities used to compute Expected Information Gain; they are not calibrated probabilities of objective truth.
2. **Target Project Support**: Built-in benchmark cases target Python (`pytest` / `unittest`), while `hypocode run --project` also preloads polyglot source extensions (`.py`, `.ts`, `.tsx`, `.js`, `.go`, `.rs`, `.java`, `.cs`, `.cpp`) and allows standard safe test runners (`pytest`, `node`/`npm`/`npx`, `go`, `cargo`, `dotnet`) inside disposable Git workspaces.
3. **Hardened C-Runtime Subprocess vs. Container Isolation**: By default (`IsolationMode.SUBPROCESS_SANDBOX`), commands run with `shell=False` in disposable Git copies, sensitive host environment variables stripped, an isolated per-run `TEMP` directory, and a **CPython PEP 578 (`sys.addaudithook`) C-runtime guard** blocking outbound network sockets (even raw C `_socket` calls), dangerous external binaries, `.evaluator_vault` reads, and any filesystem write/delete/rename outside the disposable workspace. `IsolationMode.DOCKER_NONE_NET` (`docker run --network none --cap-drop=ALL --security-opt no-new-privileges --pids-limit 128 --memory 512m`) provides additional container boundary isolation against native C extensions.
4. **Local Model Speed & Patch Resilience**: `apply_patch` enforces exact literal matching first and falls back to strictly unique (`== 1 match`) trailing-whitespace and uniform-indentation alignment, paired with untruncated focused windowing for large source files, recorded probe output injection during `REPAIR`, and 1-step JSON self-correction retries. GPU acceleration or frontier endpoints via `OpenAICompatibleProvider` further accelerate multi-case throughput.
5. **Pretraining Overlap Disclaimer**: `development` vs. `heldout` enforces strict engineering hygiene (zero held-out scripts or prompt tuning), but public `soarsmu/bugsinpy` commits may appear in pretrained LLM corpora.
