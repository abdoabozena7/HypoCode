# HypoCode — Autonomous Hypothesis-Driven Coding Agent

**HypoCode** is a scientific debugging agent for Python software projects. Instead of jumping directly from a bug report to speculative code edits, HypoCode follows an explicit 11-stage finite-state scientific workflow:

`INITIALIZE -> REPRODUCE -> HYPOTHESIZE -> PLAN_EXPERIMENTS -> SELECT_EXPERIMENT -> EXECUTE -> UPDATE_EVIDENCE -> DECIDE -> REPAIR -> VERIFY -> REPORT`

It generates competing root-cause hypotheses (plus an explicit unknown-cause placeholder `H_UNK`), designs controlled diagnostic probes/experiments, ranks candidate experiments via **Expected Information Gain per unit Estimated Cost** (`Score = EIG / Cost`), updates hypothesis weights and statuses strictly from deterministic execution evidence in disposable Git workspaces, applies minimal targeted patches, and validates fixes in a clean-room independent verifier.

---

## 1. Installation & Environment Setup

Requires **Python 3.11+** and **Git**.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# Install HypoCode + test tooling + dataset dependencies for all 20 benchmark cases
pip install -e ".[dev,datasets]"
```

*(For core usage without third-party BugsInPy dependencies, `pip install -e ".[dev]"` installs HypoCode and all unit/TUI test dependencies.)*

### Configuring a Model Provider

Copy `.env.example` to `.env` or edit `hypocode.toml`:

- **Auto-Detect Real AI Provider (`--provider auto` — Recommended for Live & Competition Use)**:
  Automatically connects to OpenAI-compatible APIs when `HYPOCODE_OPENAI_API_KEY` / `OPENAI_API_KEY` is set, or discovers and selects the strongest installed local Ollama coding model (`gemma4`, `qwen2.5-coder`, `deepseek-coder`, etc.), falling back to `scripted` only when offline.
  ```powershell
  hypocode doctor
  hypocode --provider auto run --case cache-001 --strategy hypocode
  ```
- **Scripted Smoke/Test Provider (default for deterministic CI, offline, zero cost)**:
  `HYPOCODE_PROVIDER=scripted` (`is_scripted=True`, strictly badged and segregated from live-model benchmarks)
- **OpenAI-Compatible Frontier API**:
  ```powershell
  $env:HYPOCODE_PROVIDER = "openai_compatible"
  $env:HYPOCODE_OPENAI_BASE_URL = "https://api.openai.com/v1"
  $env:HYPOCODE_OPENAI_API_KEY = "sk-..."
  $env:HYPOCODE_MODEL = "gpt-4.1"
  ```
- **Ollama Local Endpoint**:
  ```powershell
  $env:HYPOCODE_PROVIDER = "ollama"
  $env:HYPOCODE_OLLAMA_BASE_URL = "http://localhost:11434"
  $env:HYPOCODE_MODEL = "<model-tag>"
  ```

---

## 2. CLI Reference (Verified Commands)

### Preflight Competition & Security Readiness Check
```powershell
hypocode doctor
hypocode doctor --json
```

### Launch the Interactive Browser Demo Workbench (`hypocode web`)
```powershell
# Start live local HTTP workbench (supports inspecting recorded traces + launching live sandboxed runs)
hypocode web --port 8765 --open

# Export zero-backend static interactive demo bundle (ready for GitHub Pages / offline browser inspection)
hypocode web --export-static .\docs\index.html
```
- **Hosted GitHub Pages Demo URL** *(via `.github/workflows/deploy_pages.yml`)*: `https://abdoabozena7.github.io/HypoCode/`
- **5-Minute Demo & Proposal Kit**: See `docs/DEMO_AND_PROPOSAL_KIT.md`.

### Launch the Interactive Terminal UI (TUI)
```powershell
hypocode tui
hypocode tui --case cache-001 --strategy hypocode
```

### Prepare & Inspect Datasets (15 Seeded + 17 Real-World BugsInPy Cases Across 5 Repos = 32 Cases)
```powershell
hypocode datasets prepare
hypocode datasets list
hypocode datasets list --split heldout
```

### Run a Single Investigation (`escalated` Recommended Default, or `hypocode` / `agentless` / `conventional`)
```powershell
# Run triggered scientific escalation (fast direct pass -> automatic EIG/Cost escalation on visible failure)
hypocode run --case real-013 --strategy escalated --export-pr-report .\triage_brief.md

# Run standalone EIG/Cost investigation on a prepared dataset case
hypocode run --case cache-001 --strategy hypocode

# Run on any local Python project (original project directory is never modified;
# reports VISIBLE_TESTS_PASSED when visible tests pass without hidden evaluator tests)
hypocode run --project C:\path\to\my_python_repo `
  --bug-report "calculate_total() adds discount instead of subtracting" `
  --test-cmd "pytest -q" `
  --export-patch .\fix.patch `
  --export-report .\report.json
```

### Run Multi-Strategy Benchmarks
Generates `results.json`, `results.csv`, `metrics.json`, `comparison.md`, and self-contained `report.html` (with inline SVG comparison charts):

```powershell
# Fast 5-case x 3-strategy development benchmark
hypocode benchmark --split development --strategies all

# Full held-out evaluation benchmark (10 seeded + 5 real-world BugsInPy cases, 3 repeats)
hypocode benchmark --split heldout --strategies all --repeats 3
```

### Replay a Recorded Investigation
```powershell
# Launch interactive TUI in [REPLAY MODE] from recorded JSONL events
hypocode replay --run smoke_dev_v1_cache-001_hypocode_r1

# Non-interactive terminal summary or JSON output
hypocode replay --run smoke_dev_v1_cache-001_hypocode_r1 --summary
```

### Run the Automated Test Suite
```powershell
pytest -q
```

---

## 3. Interactive TUI Guide

`hypocode tui` opens a dark-themed responsive terminal workbench featuring:

- **Header Bar**: Project/case, model, strategy, current workflow phase, `LIVE` / `REPLAY` badge, and elapsed timer.
- **Launch Configuration Drawer (`Ctrl+O`)**: Select any prepared benchmark case (auto-filling bug report and test command) or open a local Python project, configure test command, pick provider/model and strategy (`conventional`, `hypothesis`, `hypocode`), and toggle `Pause between actions`.
- **7 Dedicated Views**:
  1. **Investigation**: Split view with expandable `Tree` on the left (`Bug -> H1..H3/H_UNK -> Experiments -> Evidence -> Targeted Repair`) and live streamed command execution + selected node inspector on the right.
  2. **Terminal**: Full-screen live stdout/stderr execution log of real commands.
  3. **Hypotheses**: Approximate internal weights, status badges, suspected files/functions, and supporting/contradicting observations.
  4. **Experiments**: Candidate experiments with Expected Information Gain (bits), Estimated Cost, Selection Score (`EIG/Cost`), status, and observed outcomes.
  5. **Evidence**: Raw untruncated tool execution inspector (`RawEvidenceArtifact`).
  6. **Patch**: Syntax-highlighted actual Git diff and one-click patch/report export (`Ctrl+S`).
  7. **Benchmarks**: Multi-strategy comparison table and Rich horizontal bar charts.
- **Status Legend** (color + symbol + text — never color alone):
  - Gray: `[○ UNTESTED]` / `[○ CANDIDATE]`
  - Blue: `[● RUNNING]` / `[● INVESTIGATING]`
  - Green: `[✓ SUPPORTED]` / `[✓ VERIFIED]`
  - Red: `[✗ CONTRADICTED]` / `[✗ FAILED]`
  - Yellow: `[? INCONCLUSIVE]` / `[! BLOCKED]` / `[⏸ PAUSED]`
- **Keyboard Controls**: `Ctrl+R` Start, `P` Pause, `N` Step, `C` Resume, `Ctrl+X` Cancel, `Ctrl+S` Export, `Ctrl+O` Setup, `Q` Quit.
- **Captured Real TUI Demos**: SVG captures rendered from real recorded runs are available in `artifacts/demos/` (`tui_investigation_replay.svg`, `tui_experiments_view.svg`, `tui_patch_view.svg`, `tui_benchmarks_view.svg`).

---

## 4. Repository Structure

- `ARCHITECTURE.md` — System diagram, 11-state FSM, module ownership, and security/isolation invariants.
- `CONTRACTS.md` — Shared Pydantic v2 contracts, tool schemas, event stream specification, and EIG math.
- `EXPERIMENTS.md` — Experimental design, Dataset A & Dataset B details, metrics, and evaluation protocol.
- `IMPLEMENTATION_REPORT.md` — Gate-by-gate verification evidence, independent QA findings, and limitations.
- `TODO.md` — Implementation checklist across all 10 integration gates.
- `src/hypocode/` — Core Python package (`workspace/`, `tools/`, `providers/`, `engine/`, `strategies/`, `tui/`, `evaluation/`, `runtime.py`, `cli.py`).
- `datasets/` — Public manifests & buggy repos (`development/`, `heldout/`) + isolated `.evaluator_vault/`.
- `tests/` — Unit, headless TUI, dataset integrity, CLI, and end-to-end integration tests.
- `artifacts/` — Recorded run traces, `smoke_dev_v1` benchmark outputs (`report.html`, `comparison.md`, `metrics.json`, `results.csv`, `results.json`), and TUI SVG captures.

