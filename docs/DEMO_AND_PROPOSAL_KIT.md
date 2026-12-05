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

### `[0:00 – 0:40]` 1. The Real-World Engineering Problem & Our Discovered Product Role
- **Narration**: *"Fast patch pipelines like Agentless fix obvious bugs in seconds—but when a patch fails tests or spans unfamiliar modules, existing agents guess blindly, burn GPU energy, and leave zero causal proof. Instead of forcing heavy scientific loops onto every trivial bug, HypoCode acts as a **Triggered Scientific Failure Investigator & Coding-Agent Intelligence Layer**: fast direct pass for simple fixes, and automatic Bayesian EIG/Cost causal investigation + verified handoff when fast patches fail."*
- **On Screen**: Show `docs/index.html` (or `http://127.0.0.1:8765/`) header and the `escalated` workflow (`Stage 1: Fast Localization & Patch -> [Visible Test Gate] -> Stage 2: Triggered HypoCode EIG/Cost Causal Investigation -> Stage 3: Evidence-Guided Repair / Triage Brief -> Clean-Room Verification`).

### `[0:40 – 2:15]` 2. Live Autonomous Escalation & Fail-Closed Causal Probe Gate on Local GPU
- **Action**: Run a live investigation on a local 6 GB laptop GPU (`ollama / gemma4:e4b` or `qwen2.5-coder:7b`):
  ```powershell
  .\.venv\Scripts\hypocode.exe --provider ollama --model gemma4:e4b run --case real-013 --strategy escalated --export-pr-report .\triage_brief.md
  ```
  *(Or click **Run Live Investigation** in Tab 4 of `http://127.0.0.1:8765/`).*
- **What Judges Observe Live**:
  1. `STAGE 1 (FAST PASS)`: Attempts a rapid `Agentless`-style direct patch inside a disposable Git workspace; if visible tests pass, exits in `~17–23s` (`~1.5 kJ` GPU energy) without wasting probe loops.
  2. `STAGE 2 (TRIGGERED SCIENTIFIC ESCALATION)`: When Stage 1 fails visible tests (as on unseen `cookiecutter #1`), automatically launches HypoCode's 11-state FSM (`H1..H3` + open-world `H_UNK` with central `0.50` neutral outcome likelihood) and ranks candidate probes via `Score = EIG / Cost`.
  3. `DYNAMIC COUNTERFACTUAL + RUNTIME PROBE VALIDITY GATE`: C-speed `sys.setprofile` runtime call tracing + in-memory **counterfactual stub perturbations** (`_run_counterfactual_sweeps`) + per-hypothesis target-attribution checks verify that probe outcomes actually change when target repository functions are perturbed (`0/35` FSR & `0/22` FRR on exposed Rounds 1–2 recheck; **`1/12` [`8.3%`] FSR and `2/10` [`20.0%`] FRR on a frozen blind Round-3 red-team holdout**, with the `fn(x)==fn(x)` duplicate-call identity bug and `match/case`+local-`def` FRRs subsequently closed in regression tests—without claiming undecidable universal semantic proof).
  4. `STAGE 3 (GUIDED REPAIR OR HONEST TRIAGE BRIEF)`: Feeds the structured `Diagnostic Brief` into repair—producing clean-room-verified patches across **4 distinct open-source `BugsInPy` defects across 3 repaired repositories** (`PySnooper #3` `real-001`, `cookiecutter #3` `real-002`, `cookiecutter #1` `real-013`, and fresh unseen `tqdm #4` `real-017`, while `black` and `youtube-dl` remain localized-only at `0` verified repairs), or exporting an honest unresolved diagnostic PR triage report (`tqdm #5` `real-011`, `black #17` `real-014`).

### `[2:15 – 3:25]` 3. Real Open-Source `BugsInPy` Generalization Across 5 Repositories & Pinned External `mini-swe-agent`
- **On Screen**: Switch to **Tab 1 (Scientific Investigation Explorer)** and **Tab 3 (32-Case Dataset Catalog)** in the browser workbench (`PySnooper`, `cookiecutter`, `youtube-dl`, `tqdm`, `black`).
- **Highlight**:
  - Show **both a verified success (`real-017` `tqdm #4` or `real-013` `cookiecutter #1`) and an honest unresolved investigation (`real-011` `tqdm #5` or `real-014` `black #17`)** where HypoCode localizes the exact file/function (`tqdm/_tqdm.py`, `black.py`) and abstains cleanly rather than shipping broken code.
  - Against **pinned upstream `SWE-agent/mini-swe-agent` (`04d809ce`)** under our local Ollama text-adapter protocol, HypoCode's diagnostic handoff (`hypocode_to_minisweagent_h3`) on `gemma4:e4b` (`8` fresh unseen runs across `black`, `youtube-dl`, `tqdm`) increases **symmetric downstream patched-file accuracy on the ground-truth file from `12.5%` (`1/8`) to `50.0%` (`4/8`, `4.0x`)** (and combined diagnostic+downstream file coverage to `87.5%`), while `hypocode_escalated` beats standalone `mini-swe-agent` **`8/12` (`66.7% ± 14.4%`) vs `0/12` (`0.0%`)** on 3-repeat Qwen7B (`20.1 kJ` vs `61.8 kJ` total GPU energy, `-91.5%` tokens; noting Gemma4 `mini-swe-agent` also experienced text-format termination errors under local small-model inference).

### `[3:25 – 4:30]` 4. Snapshot-Forked Selection Pruning & Honest Regime Boundaries
- **On Screen**: Switch to **Tab 2 (Multi-Strategy Benchmarks & Sustainability)** -> **Cycle 5 Snapshot-Forked Natural Candidate & Validity-Gated Selection Study**.
- **Highlight**:
  - **Pre-Execution Validity Pruning + Selection on LLM-Generated Candidates (`c5_natural_selector_study_qwen7b`)**: Across 5 cases (`25` post-snapshot runs; shared pre-fork capture overhead excluded; tool durations calibrated per tool class), `validity_gated_eig_cost` achieves **`4/5` (`80.0%`) verified fixes, `60.0%` (`3/5`) supported diagnosis (`40.0%` [`2/5`] strictly via runtime-traced `run_probe` + `1` via `search_code`), `8,038` post-fork tok/fix, and `2,875 J/fix`**, compared with `2/5` (`40.0%`) for unpruned `eig_per_empirical_sec`, `eig_only`, and `cheapest_first`, and `1/5` (`20.0%`, `18,993 J/fix`) for `llm_selector` *(descriptive `N=5` paired comparison, `p >= 0.25`; isolating pre-execution validity pruning rather than pure cost-ratio crossover since unpruned `eig_only` and `eig_per_empirical_sec` selected the same initial candidate)*.
  - **Candid Regime Disclosure**: When bugs are already directly localizable from stack traces (`c5_frozen_multitrial_qwen7b_r3`), zero-probe `agentless_direct_retry` (`9/12 = 75.0%`, `2,193 J/fix`) slightly edges `hypocode_escalated` (`8/12 = 66.7%`, `2,515 J/fix`) and outperforms always-on `H3` (`4/12 = 33.3%`, `13,639 J/fix`), proving why scientific investigation must be **selective and validity-gated**, never forced onto simple bugs.

---

## 3. Ready-to-Submit Project Proposal (Aligned with AOU Criteria)

### Project Title
**HypoCode: Adaptive Scientific Debugging & Validity-Gated Intelligence Layer for AI Coding Agents**

### Track & Theme Alignment
- **Track**: *Agentic AI & Autonomous Intelligent Systems* — HypoCode is an adaptive 11-state autonomous debugging layer that pairs fast localization with triggered scientific escalation, dynamic counterfactual probe validation, and validity-gated `EIG / Cost` experiment selection.
- **Theme**: *Artificial Intelligence for Sustainable Innovation* — Evaluated across **533 cumulative live runs** with direct `nvidia-smi` GPU Watt integration on a 6 GB consumer laptop GPU: pre-execution validity-gated selection cuts post-fork GPU energy per fix to **`2,875 J/fix` (`4/5` fixes) vs `18,993 J/fix` (`1/5` fixes) for LLM selection**, and adaptive escalation achieves **`8/12` (`66.7%`) fixes at `2,515 J/fix` (`49,144` total tokens) vs `0/12` (`0%`) at `61,846 J` (`575,275` tokens) for pinned upstream `mini-swe-agent`** under our local Ollama adapter.

### Core Innovation & Differentiation vs. Prior Art
Unlike open-ended shell agents (**SWE-agent** / **mini-swe-agent**, Yang et al., 2024), zero-probe localization pipelines (**Agentless**, Xia et al., *FSE* 2024), interactive debugger copilots (**ChatDBG**), or single-hypothesis subjective LLM scientific debugging (**AutoSD**, Kang et al., *EMSE* 2025), HypoCode introduces:
1. **Pre-Execution Validity Pruning + `EIG / Cost` Selection**: Filters statically non-diagnostic probes before execution on LLM-generated candidate sets (`4/5 = 80%` post-fork verified fixes at `2,875 J/fix` vs `2/5 = 40%` for unpruned `cheapest_first`/`eig_only` and `1/5 = 20%` for `llm_selector`, descriptively at `N=5`).
2. **Dynamic Counterfactual + Per-Hypothesis Attribution Probe Gate**: Re-executes candidate probes in-memory against deterministic perturbed workspace stubs (`_run_counterfactual_sweeps`) alongside `sys.setprofile` call tracing, reducing blind red-team false-support rate from **`70%–80%` (AST-only) to `1/12` (`8.3%` FSR, `2/10` [`20%`] FRR) on a frozen blind Round-3 holdout** (`0/35` FSR on exposed Rounds 1–2 recheck, plus post-audit regression closures).
3. **Adaptive Escalation & Downstream Agent Guidance (`32` Cases Across `5` OSS Repos; `4` Verified `BugsInPy` Fixes Across `3` Repos)**: Verified clean-room repairs across `PySnooper #3`, `cookiecutter #3`, `cookiecutter #1`, and fresh unseen `tqdm #4` (`real-017`), **`4.0x` symmetric downstream patched-file gain** when guiding upstream `mini-swe-agent` on `gemma4:e4b` (`50.0%` [`4/8`] vs `12.5%` [`1/8`]), and explicit disclosure of when zero-probe direct repair (`9/12` vs `8/12`) suffices.
