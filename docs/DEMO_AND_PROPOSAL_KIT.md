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
  2. `STAGE 2 (TRIGGERED SCIENTIFIC ESCALATION)`: When Stage 1 fails visible tests (as on unseen `cookiecutter #1`), automatically launches HypoCode's 11-state FSM (`H1..H3` + open-world `H_UNK` neutral `0.50` prior) and selects probes via heterogeneous `Score = EIG / Cost` (`0.15` read vs `0.35` micro-probe vs `4.80` test suite).
  3. `RUNTIME + AST PROBE VALIDITY GATE`: C-speed `sys.setprofile` runtime call tracing + AST checks verify the probe executed target repository code and rejected known non-diagnostic patterns (`0/30` false-support rate on our bounded adversarial regression suite—covering `os._exit(0)`, `python -uc`, comment-only sentinels, nested discarded calls, independent constant-variable prints, and uninspected `try` returns—without claiming general undecidable semantic proof; historical persisted runs retain their original recorded validity badges without retroactive rewriting).
  4. `STAGE 3 (GUIDED REPAIR OR TRIAGE BRIEF)`: Feeds the structured `Diagnostic Brief` into repair—producing a clean-room-verified 1-line UTF-8 patch on `cookiecutter #1` (`real-013`), or exporting a transparent diagnostic PR triage report when unsolved (`tqdm #5`, `real-011`).

### `[2:15 – 3:25]` 3. Real Open-Source `BugsInPy` Generalization Across 4 Repositories
- **On Screen**: Switch to **Tab 1 (Scientific Investigation Explorer)** in the browser workbench and inspect recorded runs across **`PySnooper #3` (`real-001`), `cookiecutter #3` (`real-002`), blind unseen `cookiecutter #1` (`real-013`), and blind unseen `tqdm #5` (`real-011`)**.
- **Highlight**:
  - Expand the isolated Python probe code, runtime-traced functions (`executed_workspace_functions`), and `✓ VALID EVIDENCE` vs `⚠ NON-DIAGNOSTIC (IGNORED)` badges.
  - Show **3 distinct verified real-world open-source `BugsInPy` repairs** (`PySnooper #3`, `cookiecutter #3`, and unseen `cookiecutter #1`) plus **`100%` (`8/8`) exact function localization** on 4 blind unseen `tqdm` + `cookiecutter` bugs across both local models (vs `50%` [`4/8`] for `conventional` and `25%` [`2/8`] for monolithic `hypocode`), while candidly noting `conventional` and our local `Agentless-style` baseline also repaired `real-013` on `gemma4:e4b`.

### `[3:25 – 4:30]` 4. Budget-Matched Product-Role Tournament & Measured GPU Joules
- **On Screen**: Switch to **Tab 2 (Multi-Strategy Benchmarks & Sustainability)** -> **Cycle 4 Product-Role Discovery & GPU Energy Tournaments**.
- **Highlight**:
  - On `qwen2.5-coder:7b` (`N=6`), **HypoCode-to-Agentless-Style (`H3`)** within the **same total budget cap** doubles our local `Agentless-style` baseline's verified fixes (`2/6` vs `1/6`) with `-10.0%` lower measured `nvidia-smi` GPU Joules/Fix (`15,076 J` vs `16,753 J`).
  - On `gemma4:e4b` (`N=6`), **Triggered Escalation (`hypocode_escalated`)** achieves **3x the repairs of monolithic `hypocode` (`3/6` vs `1/6`, `-80.0%` GPU Joules/Fix)** and **`-43.1%` lower GPU Joules/Fix than `conventional` (`12,865 J` vs `22,614 J`)**—while transparently reporting that standalone `Agentless-style` remains lowest-energy (`4,226 J/fix` on `gemma4:e4b` main; `14,558 J/fix` across the 20-run 4-arm intersection) when probe-backed root-cause diagnosis is not required.

---

## 3. Ready-to-Submit Project Proposal (Aligned with AOU Criteria)

### Project Title
**HypoCode: Triggered Scientific Failure Investigation & Diagnostic Intelligence Layer for Local Coding Agents**

### Track & Theme Alignment
- **Track**: *Agentic AI & Autonomous Intelligent Systems* — HypoCode combines fast hierarchical localization with triggered 11-state autonomous scientific escalation: formulating competing hypotheses (`+ H_UNK` with central `0.50` neutral likelihood), synthesizing executable probes, ranking actions via `EIG / Cost`, enforcing runtime + AST probe validity gates, and handing structured diagnostic briefs to repair agents or developers.
- **Theme**: *Artificial Intelligence for Sustainable Innovation* — Rather than forcing heavy multi-turn probe loops onto every easy bug (`64,452 J/fix` monolithic `hypocode` on `gemma4:e4b`), HypoCode's triggered escalation cuts GPU energy per fix by **80.0% vs monolithic `hypocode` and 43.1% vs `conventional` (`12,865 J` vs `22,614 J` on `gemma4:e4b`)**, while `H3` diagnostic handoff helps weaker 7B local models (`qwen2.5-coder:7b`) double local `Agentless-style` repairs (`2/6` vs `1/6`) at `-10.0%` lower GPU Joules/fix (`15,076 J` vs `16,753 J`) on a 6 GB consumer laptop GPU.

### Core Innovation & Differentiation vs. Prior Art
Unlike unstructured coding agents (**SWE-agent**, **OpenHands**), zero-probe localization pipelines (**Agentless**, Xia et al., *FSE* 2024), interactive debugger copilots (**ChatDBG**), or single-hypothesis subjective LLM scientific debugging (**AutoSD**, Kang et al., *EMSE* 2025), HypoCode introduces:
1. **Regime-Aware Scientific Escalation & Agent Handoff (`escalated` / `H3`)**: Evaluated across 104 single-pass tournament runs (`qwen2.5-coder:7b` and `gemma4:e4b`), replacing monolithic scientific debugging with triggered escalation (`3/6` vs `1/6` fixes on `gemma4:e4b`, `1/4` vs `0/4` on unseen `BugsInPy`) and diagnostic handoff (`2/6` vs `1/6` on `qwen2.5-coder:7b`), with explicit disclosure of where fast zero-probe `Agentless-style` localization suffices at lower energy.
2. **Cost-Normalized Expected Information Gain (`Score = EIG / Cost`)** with central open-world `H_UNK` neutral (`0.50`) likelihoods, preventing high-cost generic test runs from crowding out targeted low-cost micro-probes (`2/4` vs `1/4` fixes and `8,903` vs `24,663` tok/fix vs `eig_only` on our 4-case heterogeneous-cost snapshot benchmark, while noting `cheapest_first` reached `3/4` when pre-authored cheap probes were already present).
3. **Runtime + AST Probe Validity Gate (`0/30` FSR on Bounded Adversarial Regression Suite)**: Combines C-speed `sys.setprofile` call tracing with AST target-dataflow and return-inspection checks—blocking `os._exit(0)` profiler escapes, `python -uc` inline commands, comment-hidden sentinels, nested discarded calls, independent constant-variable prints, and uninspected `try`-return false refutations (such as historical `real-013` `E2`, preserved unmodified on disk) while candidly documenting open-world semantic-oracle limits.
