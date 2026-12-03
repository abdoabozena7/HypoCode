# HypoCode Implementation TODO Checklist

This checklist tracks all implementation tasks and integration gates required by the HypoCode specification. Every checked item is backed by real execution and test evidence recorded in `IMPLEMENTATION_REPORT.md`.

## Gate 1: Shared Contracts & Architecture
- [x] Create `ARCHITECTURE.md` with system diagram, FSM, and isolation design
- [x] Create `CONTRACTS.md` with shared data schemas, tool interfaces, and math specs
- [x] Create `TODO.md` checklist
- [x] Create `pyproject.toml`, `hypocode.toml`, `.env.example`, `.gitignore`, and `src/hypocode/contracts.py` + `src/hypocode/config.py`
- [x] Set up local `.venv` and install package with dev & dataset dependencies

## Gate 2 & Gate 3: Coding Tools, Workspace Isolation & Evidence Persistence (Worker A)
- [x] Implement disposable Git-backed workspace manager (`src/hypocode/workspace/manager.py`)
- [x] Implement raw execution artifact store (`src/hypocode/workspace/artifacts.py`)
- [x] Implement path traversal guard, command timeout/output caps, credential stripping, combined Python sandbox flag guard, and Docker `--network none` support
- [x] Implement all 11 required tools (`list_files`, `read_file`, `search_code`, `apply_patch`, `run_command`, `run_tests`, `inspect_git_diff`, `create_probe`, `run_probe`, `reset_workspace`, `collect_environment_info`)
- [x] Enforce post-patch file re-read and `git diff` verification in `apply_patch`
- [x] Enforce `.hypocode_probes/` cleanup so probes never contaminate repairs
- [x] Pass independent tool & workspace unit tests (`tests/test_tools.py`, `tests/test_workspace.py`)

## Gate 4: Scientific Reasoning Engine, Providers & Strategies (Worker B)
- [x] Implement Shannon entropy, Expected Information Gain, cost-adjusted score, and deterministic tie-breaking (`src/hypocode/engine/information_gain.py`)
- [x] Implement hypothesis management, `H_UNK` support, and bounded 1-round hypothesis revision (`src/hypocode/engine/hypotheses.py`)
- [x] Implement deterministic observable assertion checks (against untruncated raw artifacts) and evidence-based hypothesis status updates (`src/hypocode/engine/evidence.py`, `src/hypocode/engine/experiments.py`)
- [x] Implement `OllamaProvider`, `OpenAICompatibleProvider`, and explicitly labeled `ScriptedProvider` (`src/hypocode/providers/`)
- [x] Implement finite-state `InvestigationController` (`src/hypocode/engine/controller.py`) with pause/resume/cancel `RunControl` and JSONL event emission
- [x] Implement Strategy A (`conventional`), Strategy B (`hypothesis`), and Strategy C (`hypocode`) (`src/hypocode/strategies/`)
- [x] Pass deterministic unit tests for information gain, engine transitions, providers, and strategies (`tests/test_information_gain.py`, `tests/test_engine.py`, `tests/test_providers.py`, `tests/test_strategies.py`)

## Gate 6: Dataset Construction & Evaluator Isolation (Worker D / D2)
- [x] Create 15 non-trivial seeded Python bugs across 5 categories (`cache`, `parse`, `logic`, `config`, `integ`) with 5 in `development` and 10 in `heldout`
- [x] Store reference patches, root-cause ground truth, and independent regression tests strictly inside `datasets/.evaluator_vault/` outside agent workspaces
- [x] Inspect `soarsmu/bugsinpy`, select and verify 5 real-world Python bugs across `PySnooper`, `cookiecutter`, and `youtube-dl` (`real-001`..`real-005`, `20/20` prepared & verified on Python 3.13.7; legacy `tqdm #1` / `thefuck #1` replacements documented in `datasets/manifests/preparation_report.json`)
- [x] Implement clean-room independent patch verifier and dataset integrity tests (`tests/test_datasets.py`)

## Gate 7: Interactive Terminal User Interface & Replay Mode (Worker C)
- [x] Build Textual dark-theme application (`src/hypocode/tui/app.py`, `theme.tcss`) with non-blocking worker execution
- [x] Implement case/project launcher, bug report & test command inputs, model & strategy selector, and Start / Pause / Step / Resume / Cancel / Export controls
- [x] Implement expandable investigation `Tree` updated live from runtime events
- [x] Implement all 7 views/tabs (`Investigation`, `Terminal`, `Hypotheses`, `Experiments`, `Evidence`, `Patch`, `Benchmarks`) with verified non-zero `ContentSwitcher`/`TabPane` layout geometry
- [x] Implement `Replay` mode loading recorded JSONL events with explicit `[REPLAY MODE]` labeling
- [x] Pass headless Textual UI flow & geometry tests (`tests/test_tui.py`)

## Gate 5 & Gate 8: CLI Integration, End-to-End Scripted Run & Multi-Strategy Benchmark
- [x] Implement CLI (`src/hypocode/cli.py`): `tui`, `datasets prepare`, `datasets list`, `run`, `benchmark`, `replay`
- [x] Verify Gate 5: Complete end-to-end scripted debugging case with full evidence and independent verification
- [x] Implement benchmark runner and report exporters (`results.json`, `results.csv`, `metrics.json`, `comparison.md`, `report.html`) (`src/hypocode/evaluation/`)
- [x] Verify Gate 8: Run all three strategies (`conventional`, `hypothesis`, `hypocode`) through identical evaluation infrastructure (`artifacts/benchmarks/smoke_dev_v1/`) and pass `tests/test_evaluation.py`, `tests/test_integration.py`, `tests/test_cli.py`

## Gate 9: Live-Model Development Demonstration
- [x] Execute live Ollama multi-strategy benchmarks on real local models: full 5-case development suite (`artifacts/benchmarks/live_dev_gemma4/`) + zero-infra-error 3-strategy comparison (`artifacts/benchmarks/live_gemma4_cache001/` on `gemma4:e4b` achieving `VERIFIED_FIXED` under `hypocode`) + small-model baseline (`artifacts/benchmarks/live_qwen25coder_cache001/` on `qwen2.5-coder:3b`)

## Gate 10: Independent QA & Final Delivery
- [x] Execute Worker E independent QA audit across all code, tests, artifacts, and gates (`QA_FINDINGS.md`)
- [x] Resolve all QA-logged defects (`QA-001`–`QA-009`) transparently with regression tests and re-verify full test suite (`pytest -q`)
- [x] Capture real TUI demonstration/replay SVG artifacts (`artifacts/demos/*.svg`) from live `ollama / gemma4:e4b` execution
- [x] Complete `README.md`, `EXPERIMENTS.md`, and `IMPLEMENTATION_REPORT.md` with gate evidence references
