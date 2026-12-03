# HypoCode Architecture

## 1. System Overview

**HypoCode** is an autonomous, hypothesis-driven scientific debugging agent for Python software projects. Rather than immediately guessing code edits in an unstructured trial-and-error loop, HypoCode investigates bugs through an explicit scientific method:

1. Reproduce the reported failure and capture raw execution evidence.
2. Formulate competing root-cause hypotheses (plus an explicit unknown-cause hypothesis `H_UNK`).
3. Propose falsifiable, low-cost experiments with explicit predicted outcome likelihoods under each hypothesis.
4. Select the next experiment algorithmically by maximizing **Expected Information Gain per unit Estimated Cost**.
5. Execute tools/probes in an isolated disposable Git workspace and update hypothesis weights and statuses strictly from observed evidence.
6. Generate a minimal targeted repair once a hypothesis is supported, clean up all temporary probes, and verify against visible and independent regression suites.

## 2. High-Level Architecture Diagram

```
+-----------------------------------------------------------------------------------+
|                        Presentation & CLI Layer                                   |
|  +-----------------------------------+   +-------------------------------------+  |
|  | CLI (`src/hypocode/cli.py`)       |   | Textual TUI (`src/hypocode/tui/`)   |  |
|  | run | benchmark | datasets | tui  |   | Tree | Live Term | Diff | Replay    |  |
|  +-----------------+-----------------+   +------------------+------------------+  |
+--------------------|----------------------------------------|---------------------+
                     |  RunConfig / RunControl                | JSONL Event Stream
                     v                                        ^
+-----------------------------------------------------------------------------------+
|                     Strategy & Scientific Reasoning Layer                         |
|  +-----------------------------------------------------------------------------+  |
|  | Strategies (`src/hypocode/strategies/`)                                     |  |
|  |  - Strategy A: Conventional Agent Loop (no structured hypotheses/EIG)       |  |
|  |  - Strategy B: Hypothesis Agent (structured hypotheses + LLM selection)     |  |
|  |  - Strategy C: HypoCode (structured hypotheses + EIG/cost selection)        |  |
|  +--------------------------------------+--------------------------------------+  |
|                                         |                                         |
|  +--------------------------------------v--------------------------------------+  |
|  | Finite-State Controller (`src/hypocode/engine/controller.py`)               |  |
|  | INITIALIZE -> REPRODUCE -> HYPOTHESIZE -> PLAN_EXPERIMENTS                  |  |
|  |   -> SELECT_EXPERIMENT -> EXECUTE -> UPDATE_EVIDENCE -> DECIDE              |  |
|  |   -> REPAIR -> VERIFY -> REPORT                                             |  |
|  |                                                                             |  |
|  |  +-------------------+  +--------------------+  +------------------------+  |  |
|  |  | hypotheses.py     |  | information_gain.py|  | evidence.py            |  |  |
|  |  | Active weights &  |  | Entropy, EIG,      |  | Deterministic checks & |  |  |
|  |  | bounded revision  |  | Score = EIG / Cost |  | status transitions     |  |  |
|  |  +-------------------+  +--------------------+  +------------------------+  |  |
|  +-------------------+--------------------------------------+------------------+  |
+----------------------|--------------------------------------|---------------------+
                       |                                      |
          Model Prompts|                                      | Typed Tool Calls
                       v                                      v
+----------------------------------------+  +---------------------------------------+
| Model Providers (`providers/`)         |  | Tool & Workspace Layer (`tools/`,     |
| - OllamaProvider (local HTTP)          |  | `workspace/`)                         |
| - OpenAICompatibleProvider (HTTP API)  |  | - Disposable Git-backed workspace     |
| - ScriptedProvider (deterministic,     |  | - Path traversal guard & probe track  |
|   explicitly marked is_scripted=True)  |  | - 11 typed tools + raw artifact store |
+----------------------------------------+  | - Env credential stripping & timeouts |
                                            +-------------------+-------------------+
                                                                |
                                                                | Final Patch Only
                                                                v
+-----------------------------------------------------------------------------------+
|            Dataset & Independent Evaluation Layer (`evaluation/`, `datasets/`)    |
|  - Public Manifests & Buggy Repos (`datasets/development/`, `datasets/heldout/`)  |
|  - Isolated Evaluator Vault (`datasets/.evaluator_vault/` - INACCESSIBLE to agent)|
|  - Clean-Room Patch Verifier: fresh repo + final.patch + hidden regression suite  |
|  - Benchmark Runner & Exporters: JSON, CSV, Metrics, Markdown, Self-Contained HTML|
+-----------------------------------------------------------------------------------+
```

## 3. Finite-State Scientific Workflow

```
[INITIALIZE]
     |
     v
[REPRODUCE] ----(cannot reproduce)------------------------------------> [REPORT: unreproducible]
     |
     | (failure captured)
     v
[HYPOTHESIZE] <-----(all initial hypotheses contradicted, round < 1)----+
     |                                                                  |
     v                                                                  |
[PLAN_EXPERIMENTS]                                                      |
     |                                                                  |
     v                                                                  |
[SELECT_EXPERIMENT]  (Strategy C: argmax EIG/Cost; Strategy B: LLM)     |
     |                                                                  |
     v                                                                  |
[EXECUTE]  (runs tool/probe in disposable workspace, restores temp mod) |
     |                                                                  |
     v                                                                  |
[UPDATE_EVIDENCE]  (deterministic assertion check -> weight/status)     |
     |                                                                  |
     v                                                                  |
[DECIDE] ----(need more evidence & budget remaining)--------------------+
     |       (either select remaining candidate or plan new batch)
     |
     +-------(budget exhausted & no supported hypothesis)-------------> [REPORT: inconclusive]
     |
     | (supported root-cause hypothesis identified)
     v
[REPAIR]  (clean probes -> apply minimal patch -> verify diff)
     |
     v
[VERIFY] ----(verification failed & repair budget remaining)----------> [REPAIR]
     |
     v
[REPORT]  (verified_fixed | visible_tests_passed | failed_verification)
```

## 4. Module Boundaries & Development Ownership

- **Shared Core (`src/hypocode/contracts.py`, `src/hypocode/config.py`)**:
  Canonical Pydantic data structures, enums, protocols, configuration loader. Owned by Integration Coordinator.
- **Worker A (`src/hypocode/workspace/`, `src/hypocode/tools/`)**:
  Disposable Git workspace lifecycle, path validation, environment sanitization, optional Docker `--network none` runner for untrusted third-party repos, raw execution artifact persistence, and the 11 typed coding tools.
- **Worker B (`src/hypocode/providers/`, `src/hypocode/engine/`, `src/hypocode/strategies/`)**:
  Provider implementations (`OllamaProvider`, `OpenAICompatibleProvider`, `ScriptedProvider`), Shannon entropy & expected information gain math (`information_gain.py`), deterministic assertion & evidence state transitions (`evidence.py`, `hypotheses.py`, `experiments.py`), finite-state `InvestigationController`, and Strategies A, B, and C.
- **Worker C (`src/hypocode/tui/`)**:
  Interactive Textual application with dark theme, non-blocking worker execution, live streamed terminal output, expandable investigation `Tree`, dedicated views (`Investigation`, `Terminal`, `Hypotheses`, `Experiments`, `Evidence`, `Patch`, `Benchmarks`), and clearly badged `Replay` mode.
- **Worker D (`datasets/`, `src/hypocode/evaluation/`, `scripts/`)**:
  15 non-trivial seeded bugs across 5 categories (5 development, 10 held-out), 5 BugsInPy real-world bug manifests & preparation scripts, strict `.evaluator_vault` separation, clean-room independent patch verifier, multi-strategy benchmark runner, metrics computation, and HTML/Markdown/CSV/JSON report generation.
- **Worker E (Independent QA)**:
  Audits all 10 integration gates, verifies non-fabrication and evaluator isolation, and records findings in `IMPLEMENTATION_REPORT.md`.

## 5. Security, Isolation, and Scientific Integrity Guarantees

1. **Workspace Isolation**: Every investigation run operates on a fresh disposable copy initialized as an isolated Git repository under a temporary or run-scoped directory. Source datasets and user repositories are never mutated during benchmark runs.
2. **Evaluator Isolation**: Reference patches, root-cause ground truth, and hidden regression suites reside exclusively under `datasets/.evaluator_vault/`. Runtime agent tools enforce workspace-root containment and cannot access parent directories or `.evaluator_vault`. Independent verification runs in a fresh clean-room directory after the agent terminates.
3. **Probe Hygiene**: Temporary diagnostic scripts created via `create_probe` live in `.hypocode_probes/`, are excluded from Git tracking via `.git/info/exclude`, and are purged prior to `REPAIR` and `VERIFY`. Any experiment flagged `temporarily_modifies_code=True` restores source state immediately after execution.
4. **Epistemic Honesty**:
   - Hypothesis weights and predicted outcome matrices are explicitly documented as **approximate internal decision estimates**, not calibrated probabilities of scientific truth.
   - `ScriptedProvider` outputs carry `is_scripted=True` and are strictly segregated from live-model benchmark claims.
   - Missing token counts are recorded as `null` (`None`), never estimated or fabricated.
   - Downloaded third-party repositories execute with network disabled (Docker `--network none` when supported, or socket-guarded sanitized subprocesses; if legacy runtime dependencies prevent safe execution, the case is marked `blocked` with exact diagnostics).
