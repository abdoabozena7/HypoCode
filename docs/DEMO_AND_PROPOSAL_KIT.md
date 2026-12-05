# HypoCode — 5-Minute Live Hackathon Demo & Proposal Kit

- **Competition**: Arab Open University (AOU) AI Summit 2026 Hackathon
- **Track**: Agentic AI & Autonomous Intelligent Systems
- **Summit Theme**: Artificial Intelligence for Sustainable Innovation
- **Application Deadline**: 10 December 2026 | **Cairo Finals**: 28–29 December 2026

---

## 1. Accessible Working Demo Links & Launch Commands

1. **Zero-Install Public Static Replay & Benchmark Explorer (`docs/index.html`)**:
   - **Verified Live Public URL (`HTTP 200`)**:
     `https://abdoabozena7.github.io/HypoCode/`
   - **Important Product Distinction**: This public URL is a **client-side Static Historical Replay & Benchmark Explorer** (`◉ STATIC HISTORICAL REPLAY — NOT A LIVE SERVER AGENT`), embedding real persisted `events.jsonl`, `report.json`, 4-state scientific probe validity traces, and `metrics.json` runs. Running live autonomous code execution requires a local checkout (`hypocode run` / `hypocode web` on `127.0.0.1`) or a Docker-isolated host (`--isolation-mode docker_none_net`).
   - **Offline / Local Browser Open**: Open `docs/index.html` directly in any browser (`file:///.../HypoCode/docs/index.html`).
2. **Live Local / Containerized Browser Workbench Server**:
   ```powershell
   # Loopback developer mode (PEP 578 subprocess sandbox):
   .\.venv\Scripts\hypocode.exe web --port 8765 --open

   # External / LAN mode (strictly enforces Docker --network none container isolation):
   $env:HYPOCODE_ISOLATION = "docker_none_net"
   .\.venv\Scripts\hypocode.exe web --host 0.0.0.0 --port 8765
   ```
3. **Developer & CI Pull-Request Diagnostic Triage Brief (`Goal 4`)**:
   ```powershell
   .\.venv\Scripts\hypocode.exe --provider ollama --model qwen2.5-coder:7b run --case cache-001 --export-pr-report .\triage_brief.md
   ```
3. **Interactive Terminal UI (7-Tab Textual Workbench)**:
   ```powershell
   .\.venv\Scripts\hypocode.exe --provider auto tui --case cache-001 --strategy hypocode
   ```

---

## 2. Timed 4:30 Working Demonstration Script (Fits Strictly Within $\le 5:00$ Limit)

> **Integrity Rule**: Every screen shown in this 4m30s walkthrough is driven by genuine software execution and real persisted model artifacts—never mocked slides or hardcoded fake outputs.

### `[0:00 – 0:40]` 1. The Real-World Engineering Problem & Why Conventional Agents Fail
- **Narration**: *"When a production test fails across multiple modules, conventional coding agents immediately guess edits in a trial-and-error loop—burning 5x–8x more tokens, modifying the wrong files, and leaving developers with no proof of why a patch works. HypoCode brings the scientific method to autonomous debugging."*
- **On Screen**: Show `docs/index.html` (or `http://127.0.0.1:8765/`) header and the 11-state workflow (`REPRODUCE -> HYPOTHESIZE -> PLAN_EXPERIMENTS -> SELECT_EXPERIMENT (EIG/Cost) -> EXECUTE -> UPDATE_EVIDENCE -> DECIDE -> REPAIR -> VERIFY`).

### `[0:40 – 2:15]` 2. Live Autonomous Investigation on Local GPU Hardware
- **Action**: Run a live investigation on a local 6 GB laptop GPU (`ollama / qwen2.5-coder:7b`):
  ```powershell
  .\.venv\Scripts\hypocode.exe --provider ollama --model qwen2.5-coder:7b run --case cache-001 --strategy hypocode
  ```
  *(Or click **Run Live Investigation** in Tab 4 of `http://127.0.0.1:8765/`).*
- **What Judges Observe Live**:
  1. `REPRODUCE`: Clones repo into a disposable Git workspace (`.hypocode_tmp/`), runs `pytest`, captures exact failure (`EV-REPRO`).
  2. `HYPOTHESIZE`: Formulates 3 competing hypotheses (`H1`..`H3`) plus an explicit open-world unknown-cause placeholder (`H_UNK`) so the agent is never forced to hallucinate certainty.
  3. `PLAN & SELECT_EXPERIMENT`: Synthesizes isolated diagnostic probes in `.hypocode_probes/` and ranks them via **Expected Information Gain per unit Cost** (`Score = EIG / Cost`), picking the fastest high-discrimination probe instead of running an expensive test suite.
  4. `EXECUTE & UPDATE_EVIDENCE`: Runs the probe inside a network-blocked sandbox, evaluates `ObservableCheck` deterministically (rejecting crashed probes as `inconclusive` and blocking passive weight-redistribution false support), and updates hypothesis weights.
  5. `REPAIR & VERIFY`: Purges all temporary probes, applies a verified minimal Git diff (blocking test-file tampering), passes visible tests, and passes **clean-room hidden regression tests** from `.evaluator_vault/`.

### `[2:15 – 3:25]` 3. Real Open-Source `BugsInPy` Debugging & Interactive Trace Explorer
- **On Screen**: Switch to **Tab 1 (Scientific Investigation Explorer)** in the browser workbench (or `hypocode tui` replay) and select a recorded **Real-World `BugsInPy`** run (`PySnooper`, `cookiecutter`, or `youtube-dl`).
- **Highlight**:
  - Expand the isolated Python probe code and raw execution `stdout`.
  - Show how ranked symbol/file localization scaled cleanly to `84–839`-file open-source repositories without context-window overflow.
  - Inspect the colorized `final.patch` verified in a clean-room sandbox.

### `[3:25 – 4:30]` 4. Controlled 3-Strategy Ablation & Sustainable AI Impact
- **On Screen**: Switch to **Tab 2 (Multi-Strategy Benchmarks & Sustainability)**.
- **Highlight**:
  - Controlled ablation holding workspace tools, budgets, and clean-room verifier identical across `conventional` (unstructured loop), `hypothesis` (structured hypotheses + LLM selection), and `hypocode` (structured hypotheses + `EIG/Cost` selection).
  - Point to the **Resource Efficiency & Sustainability Accounting** table (which includes *all* attempted runs, including failures): quantify **Tokens per Verified Fix**, **Seconds per Verified Fix**, and **Wasted Unverified Edits Avoided**, demonstrating high-reliability autonomous debugging on modest consumer hardware without cloud superclusters.

---

## 3. Ready-to-Submit Project Proposal (Aligned with AOU Criteria)

### Project Title
**HypoCode: Autonomous Hypothesis-Driven Scientific Debugging via Expected Information Gain**

### Track & Theme Alignment
- **Track**: *Agentic AI & Autonomous Intelligent Systems* — HypoCode is a bounded 11-state autonomous agent that formulates competing hypotheses, synthesizes executable diagnostic experiments, selects actions via decision-theoretic information gain, and adapts when observations contradict expectations.
- **Theme**: *Artificial Intelligence for Sustainable Innovation* — Instead of brute-force patch-and-retest loops that waste tens of thousands of tokens and repeated CI test runs, HypoCode uses low-cost diagnostic probes ranked by `EIG / Cost` to localize root causes before editing code, enabling verified debugging on consumer-grade local GPUs (`6 GB VRAM`).

### Core Innovation & Differentiation vs. Prior Art
Unlike unstructured coding agents (**SWE-agent**, **OpenHands**), AST fault-localization pipelines (**AutoCodeRover**, **Agentless**), interactive debugger copilots (**ChatDBG**), or prior single-hypothesis LLM scientific debugging (**AutoSD**, Kang et al., *EMSE* 2025—which evaluates one hypothesis sequentially using subjective LLM conclusion-judging), HypoCode introduces:
1. **Explicit Multi-Hypothesis + Open-World `H_UNK` Belief Tracking** preventing forced premature commitment when all proposed explanations are wrong.
2. **Cost-Normalized Expected Information Gain (`Score = EIG / Cost`)** over grounded tool cost floors to rank diagnostic experiments algorithmically rather than via extra LLM calls.
3. **Strict Deterministic Execution Gates**: Probe crashes (`SyntaxError`, `NameError`, `TypeError`, partial-stdout tracebacks) are isolated as `inconclusive`, passive weight redistribution cannot crown an untested hypothesis `Supported`, and `.hypocode_probes/` are purged prior to clean-room hidden-test verification.
