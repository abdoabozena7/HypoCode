# HypoCode Prioritized Improvement Goal Backlog (`Phase Two`)

- **Baseline Score**: **`55.0 / 100.0`** ([BASELINE_AUDIT.md](./BASELINE_AUDIT.md))
- **Application Deadline (`Tier 1`)**: **10 December 2026** *(6 days from `2026-12-04`)* -> Realistic evidence-backed ceiling: **`86.5 / 100.0`**
- **Final Competition (`Tier 2`)**: **28–29 December 2026** *(Cairo)* -> Realistic evidence-backed ceiling: **`89.5–91.0 / 100.0`**

> **Outcome-Goal Discipline & Anti-Double-Counting Rule**: Every goal below specifies a measurable **engineering or scientific outcome**, not a predetermined implementation checklist. During Phase Three, candidate approaches must be hypothesized, experimentally compared, and selected based on evidence. Every goal maps to an **exclusive, non-overlapping subset of rubric subcriteria** in [SCORING_RUBRIC.md](./SCORING_RUBRIC.md) so expected point gains are never double-counted.

---

## 1. Priority & Non-Double-Counting Allocation Matrix

| Rank | Goal ID | Horizon | Target Rubric Subcriteria (Exclusive) | Max Score Delta | Cumulative Projected Score |
| :---: | :--- | :---: | :--- | :---: | :---: |
| **0** | **`GOAL-00`** *(Baseline Hygiene Gate)* | Immediate (`Dec 4`) | Preserves `T2` (`4.0`) & `T4` (`3.0`) | `+0.0` *(avoids `-5.0` loss)* | `55.0` |
| **1** | **`GOAL-01`** *(Credible Scientific Inference)* | **Tier 1 (Pre-Dec 10)** | `M2` (`+2.5`), `I4` (`+1.0`), `U3` (`+0.5`) | **`+4.0`** | `59.0` |
| **2** | **`GOAL-02`** *(Real-Repo Scaling & Repair Reliability)* | **Tier 1 (Pre-Dec 10)** | `T3` (`+2.5`), `S1` (`+2.5`), `M1` (`+1.5`) | **`+6.5`** | `65.5` |
| **3** | **`GOAL-04`** *(Interactive Browser Demo Link & UX Trust)* | **Tier 1 (Pre-Dec 10 — Mandatory Deliverable)** | `P2` (`+2.0`), `U2` (`+1.5`), `U1` (`+0.5`) | **`+4.0`** | `69.5` |
| **4** | **`GOAL-03`** *(Multi-Trial Dev + Held-Out + BugsInPy Live Evidence)* | **Tier 1 (Pre-Dec 10)** | `I3` (`+2.5`), `T4` (`+1.5`), `M4` (`+2.0`), `R2` (`+2.5`), `S2` (`+0.5`) | **`+9.0`** | `78.5` |
| **5** | **`GOAL-05`** *(Sustainable-AI Efficiency Study & Literature Positioning)* | **Tier 1 (Pre-Dec 10)** | `R3` (`+2.5`), `I2` (`+2.5`), `R1` (`+1.0`) | **`+6.0`** | `84.5` |
| **6** | **`GOAL-06`** *($\le 5$-Min Live Demo Package & Official Proposal)* | **Tier 1 (Pre-Dec 10 — Mandatory Deliverable)** | `P1` (`+1.5`), `P3` (`+0.5`) | **`+2.0`** | **`86.5`** |
| **7** | **`GOAL-07`** *(Cross-Model Generalization & CI/PR Triage Workflow)* | **Tier 2 (Dec 11–27 Finals Prep)** | `I1` (`+1.0`), `S3` (`+1.0`), `S2` (`+0.5`), `U1` (`+0.5`) | **`+3.0`** | **`89.5`** |

---

## 2. Detailed Goal Specifications

### `GOAL-00` — Clean, Reversible Working-Tree Baseline (`Pre-Phase 3 Gate`)
- **Current weakness**: Concurrent uncommitted edits across 17 files in the shared working tree introduced a Windows `sitecustomize.py` escaping bug (`"\\\\.\\nul"` in a non-raw string), crashing `pytest` with `PermissionError` on `26/79` tests (`EVD-ENV-002`).
- **Supporting evidence**: `EVD-ENV-002` vs. clean `c09e218` `79/79` pass (`EVD-TEST-001`).
- **Desired measurable outcome**: Working repository passes `100%` of existing automated tests on Windows Python `3.13.7` with reversible Git tracking before any Phase Three experiment starts.
- **Current measurement**: `53/79` passing in dirty working tree (`79/79` at `HEAD c09e218`).
- **Proposed acceptance threshold**: `100%` (`>= 79/79`) automated tests passing in the active checkout with clean `git status` or audited commit checkpoint.
- **Relevant official judging criteria**: Technical Excellence (`T2`, `T4` baseline preservation).
- **Potential score improvement**: `+0.0` above `c09e218` baseline (prevents a `-5.0` regression).
- **Confidence in estimate**: High.
- **Expected effort**: Low (`0.5–1` hour).
- **Dependencies**: Coordination/confirmation that no parallel session is actively mid-edit on `D:\projects\Ai\HypoCode`.
- **Risks**: Overwriting intentional work-in-progress if reset blindly; mitigate by inspecting/stashing or fixing the Windows `\\.\nul` raw-string escape and running the full test suite.
- **Verification requirements**: `.\.venv\Scripts\pytest.exe -q` exits `0` with `0` failures across all test modules including `tests/test_datasets.py`.

---

### `GOAL-01` — Scientifically Trustworthy Hypothesis Testing & Evidence Interpretation (`Tier 1 — Pre-Dec 10`)
- **Current weakness**: Live run forensics exposed three defects that corrupt HypoCode's scientific conclusions: (1) LLMs invert normative ("what fixed code should output") vs. descriptive ("what buggy code outputs if $H_i$ holds") polarity, causing `config-001` and `cache-001` Strategy B to **falsely contradict the true root cause**; (2) diagnostic probes that crash with Python exceptions (`NameError`, `ImportError`, `SyntaxError`) return `exit=1, error_info=None` and are scored as valid negative evidence (`mismatched_assertion`) instead of `inconclusive`; (3) contradicting 1 of 4 uniform hypotheses redistributes the runner-up to `0.4737 >= 0.45` (margin `0.2105 >= 0.12`), crowning an untested hypothesis `Supported` after 1 probe. Also, `estimated_cost` is an ungrounded LLM float.
- **Supporting evidence**: `EVD-CODE-003`, `EVD-RUN-001`, `EVD-RUN-002`, `EVD-BENCH-004`.
- **Desired measurable outcome**: HypoCode distinguishes competing explanations using valid experimental evidence without false contradictions from probe crashes or polarity confusion, grounds experiment cost in real execution cost profiles, and crowns a hypothesis `Supported` only when directly tested and empirically corroborated.
- **Current measurement**: False hypothesis contradiction observed in `2/4` eligible `gemma4:e4b` dev runs (`config-001`, `cache-001` Strategy B) and `2/2` structured `qwen2.5-coder:3b` runs (`100%` of crashed probes misclassified as `mismatched_assertion`).
- **Proposed acceptance threshold**:
  1. `0%` of probes failing with unhandled Python runtime/import/syntax tracebacks (unless explicitly testing for that exact exception) are classified as `supporting` or `contradicting`—`100%` become `inconclusive`.
  2. False contradiction rate of ground-truth hypotheses on the `development` split drops to `0/5` on `gemma4:e4b`.
  3. No hypothesis reaches `Supported` solely via passive weight redistribution without direct positive discriminating evidence ($L_i \ge 0.65$).
- **Relevant official judging criteria**: AI Methodology (`M2`: `+2.5`), Innovation (`I4`: `+1.0`), User Experience (`U3`: `+0.5`).
- **Potential score improvement**: **`+4.0` points** (`55.0 -> 59.0`).
- **Confidence in estimate**: High.
- **Expected effort**: Medium (`3–5` hours).
- **Dependencies**: `GOAL-00`.
- **Risks**: Overly strict `Supported` thresholds could increase `inconclusive` rate under tight `max_experiments=6` budgets; must tune and experimentally compare candidate decision rules on `development` only (never peeking at `heldout`).
- **Verification requirements**: Deterministic unit tests covering crashed probes, polarity consistency, and multi-hypothesis support rules + before/after live `gemma4:e4b` ablation on `development` logged in [EXPERIMENT_LOG.md](./EXPERIMENT_LOG.md).

---

### `GOAL-02` — Reliable Execution & Scalable Localization on Real Multi-Hundred-File Repositories (`Tier 1 — Pre-Dec 10`)
- **Current weakness**: At `c09e218`, HypoCode lists only `_file_list[:40]`, preloads whole files truncated at `2,500–8,000` chars from line 1, discards line-ranged `read_file` updates for already-cached files, aborts entire runs as `infrastructure_error` on a single malformed LLM JSON output (`5/5` `conventional` runs failed in `live_dev_gemma4`), and fails `apply_patch` frequently on minor whitespace/context drift or no-op edits (`integ-001`, `qwen2.5-coder:3b`).
- **Supporting evidence**: `EVD-CODE-005`, `EVD-SCALE-001`, `EVD-BENCH-002`..`004`.
- **Desired measurable outcome**: Both HypoCode and baseline strategies reliably navigate repositories with `80–840` files and `15–135 KB` source files, recover cleanly from transient LLM formatting/patch-matching errors without distorting benchmark denominators, and solve more complex multi-file defects.
- **Current measurement**: `infrastructure_error` rate in `live_dev_gemma4` = `46.7%` (`7/15` total runs); max file size successfully debugged live = `2,733` chars (`cache-001`); `0` live runs on repos $>6$ files.
- **Proposed acceptance threshold**:
  1. Live `infrastructure_error` rate across all 3 strategies on `development` drops below `5%` ($\le 1/15$ runs).
  2. Agent accurately retrieves target functions/windows in files $>50$ KB (verified via targeted unit/integration test + live run on a large-file repo).
  3. Live `development` verified repair rate for `hypocode` on `gemma4:e4b` improves from `2/5` (`40%` of total, `50%` of eligible) to `>= 4/5` (`>= 80%`).
- **Relevant official judging criteria**: Technical Excellence (`T3`: `+2.5`), Scalability (`S1`: `+2.5`), AI Methodology (`M1`: `+1.5`).
- **Potential score improvement**: **`+6.5` points** (`59.0 -> 65.5`).
- **Confidence in estimate**: Medium-High.
- **Expected effort**: Medium-High (`5–8` hours).
- **Dependencies**: `GOAL-00`, benefits from `GOAL-01`.
- **Risks**: Fuzzy patch matching must never silently corrupt indentation or apply to ambiguous duplicate blocks; must preserve strict uniqueness + post-patch `git diff` verification.
- **Verification requirements**: Unit tests for large-file traceback/symbol windowing, JSON recovery, and whitespace-tolerant unique patch application + full 5-case live `development` benchmark run.

---

### `GOAL-04` — Accessible Browser-Hosted Interactive Demo Link & Trustworthy Live/Replay UX (`Tier 1 — Pre-Dec 10 — Mandatory Deliverable`)
- **Current weakness**: Official December 10 deliverables require a **Demo link**, which is currently **missing** (`0/2` on `P2`). Furthermore, replaying a live `gemma4:e4b` run in the TUI displays a false `[SCRIPTED PROVIDER — Deterministic Test Mode]` banner (`QA-012`), and `PytestDeprecationWarning` messages clutter the live terminal pane (`EVD-CODE-009`).
- **Supporting evidence**: `EVD-COMP-001`, `EVD-CODE-009`, [tui_investigation_replay.svg](../artifacts/demos/tui_investigation_replay.svg).
- **Desired measurable outcome**: Judges can open an accessible **Demo link** in any browser to inspect real recorded investigations step-by-step (hypotheses, EIG math, probes, raw evidence, verified diffs, strategy comparison charts) and/or trigger live sandboxed runs when connected to a backend, while both TUI and web UI accurately badge live vs. scripted runs and display clean command output.
- **Current measurement**: `0` hosted/web demo interfaces; `4/4` demo SVGs carry misleading `[SCRIPTED PROVIDER]` banner on a `gemma4:e4b` run.
- **Proposed acceptance threshold**:
  1. Browser-accessible web workbench implemented, tested end-to-end via automated HTTP/Playwright verification, and deployable to a public free-tier URL (e.g., Hugging Face Spaces / Render / GitHub Pages static replay + live local/API mode) with clear honest labeling of `[REPLAY]` vs. `[LIVE]`.
  2. `QA-012` fixed: live model replays never display `[SCRIPTED PROVIDER]`, verified by regenerated `artifacts/demos/*.svg` and regression test in `tests/test_tui.py`.
  3. Extraneous `pytest-asyncio` deprecation noise suppressed in target subprocesses without hiding real test warnings/errors.
- **Relevant official judging criteria**: Presentation (`P2`: `+2.0`), User Experience (`U2`: `+1.5`, `U1`: `+0.5`).
- **Potential score improvement**: **`+4.0` points** (`65.5 -> 69.5`) + **unlocks mandatory Dec 10 submission eligibility (`SUB-02`)**.
- **Confidence in estimate**: High.
- **Expected effort**: Medium (`4–6` hours).
- **Dependencies**: `GOAL-00`.
- **Risks**: Public cloud hosting without authentication must never allow arbitrary untrusted code execution (`RCE`) on a shared server; public hosted mode must restrict live runs to sandboxed pre-loaded cases or authenticated sessions while keeping interactive trace replay + EIG explorer 100% open and truthful.
- **Verification requirements**: Automated tests + browser `openBrowserPage`/`readPage` verification of the web demo, plus updated `tests/test_tui.py` and inspected `artifacts/demos/*.svg`.

---

### `GOAL-03` — Statistically Credible Multi-Repeat Development, Held-Out & Real-World (`BugsInPy`) Benchmark (`Tier 1 — Pre-Dec 10`)
- **Current weakness**: Zero live runs exist on the `15`-case `heldout` split (`10` unseen seeded + `5` real-world `BugsInPy` bugs in `PySnooper`, `cookiecutter`, `youtube-dl`), all existing live runs used `repeats=1`, and `conventional` had `0` eligible runs in `live_dev_gemma4`.
- **Supporting evidence**: `EVD-GAP-001`, `EVD-BENCH-002`..`004`.
- **Desired measurable outcome**: Establish with real, uncherry-picked multi-strategy empirical data where `hypocode` outperforms, matches, or trails `conventional` and `hypothesis` across unseen seeded bugs and real open-source Python repositories.
- **Current measurement**: `0/15` `heldout` cases evaluated live; `0/5` `BugsInPy` real-world cases evaluated live; `0` multi-repeat (`repeats >= 3`) benchmarks.
- **Proposed acceptance threshold**:
  1. Freeze engine/prompts after `GOAL-01` and `GOAL-02` **before** running `heldout` (preserving strict single-pass held-out hygiene; do not tune iteratively against `heldout`).
  2. Execute `development` benchmark (`5` cases $\times$ `3` strategies, `repeats=3` = `45` runs) and `heldout` benchmark (`15` cases $\times$ `3` strategies = `45` runs, including all `5` `BugsInPy` cases `real-001`..`real-005`) on live model(s), retaining 100% of failed/inconclusive runs.
  3. Achieve verified clean-room repairs on real-world `BugsInPy` bugs ($\ge 2/5$ on `gemma4:e4b` or $\ge 3/5$ with an authorized stronger model) and demonstrate measurable advantage on at least two primary dimensions (e.g., verified repair rate, localization accuracy, tokens per verified fix, or source-edit parsimony).
- **Relevant official judging criteria**: Innovation (`I3`: `+2.5`), Technical Excellence (`T4`: `+1.5`), AI Methodology (`M4`: `+2.0`), Real-world Impact (`R2`: `+2.5`), Scalability (`S2`: `+0.5`).
- **Potential score improvement**: **`+9.0` points** (`69.5 -> 78.5`).
- **Confidence in estimate**: Medium (depends on actual empirical model performance on unseen `heldout` and `BugsInPy` cases; negative outcomes must still be reported honestly).
- **Expected effort**: High (`6–10` hours wall-clock compute + analysis, mostly autonomous benchmark execution).
- **Dependencies**: **Must follow `GOAL-01` and `GOAL-02`** so `heldout` is evaluated cleanly rather than burned prematurely.
- **Risks**: CPU-bound Ollama runtime (~3 min/run $\times$ 45 runs $\approx 2.25$ hours); mitigate by adding incremental checkpoint/resume support to `BenchmarkRunner` so interrupted suites never lose completed runs.
- **Verification requirements**: Persisted `results.json`, `results.csv`, `metrics.json`, `comparison.md`, `report.html`, and per-run `events.jsonl` / `independent_verification.json` under `artifacts/benchmarks/`.

---

### `GOAL-05` — Empirical Sustainable-AI Efficiency Analysis & Rigorous Literature Positioning (`Tier 1 — Pre-Dec 10`)
- **Current weakness**: Project documentation neither connects HypoCode to the official hackathon theme (*"Artificial Intelligence for Sustainable Innovation"*) nor positions HypoCode honestly against **AutoSD** (Kang et al., 2025), **RepairAgent**, **ChatDBG**, **SWE-agent**, **AutoCodeRover**, and **Agentless**.
- **Supporting evidence**: `EVD-COMP-001`, `EVD-LIT-001`, `EVD-LIT-002`, `EXPERIMENTS.md`, `README.md`.
- **Desired measurable outcome**: Provide a transparent, measured resource-efficiency and compute-waste analysis (tokens per attempted run, **tokens per verified repair**, wasted test-suite executions avoided, and small local open-weight model viability vs. brute-force retries, explicitly accounting for EIG planning overhead and without inventing carbon figures) alongside a rigorous related-work comparison table and clear developer/team adoption model.
- **Current measurement**: `0` sustainability sections or cost-per-verified-fix metrics in `metrics.json`/`report.html`; `0` citations to AutoSD/RepairAgent/ChatDBG/SWE-agent.
- **Proposed acceptance threshold**:
  1. `metrics.json` / `comparison.md` / `report.html` compute exact **Tokens per Verified Repair**, **Model Calls per Verified Repair**, and **Wasted Failed Patch Attempts Avoided** with full overhead accounting.
  2. Evidence-backed comparison matrix in `EXPERIMENTS.md` / `README.md` accurately distinguishing borrowed concepts from HypoCode's specific contributions.
  3. Clear target-user workflow & adoption section (local developer CLI, offline privacy-sensitive debugging on local hardware, CI failure root-cause triage).
- **Relevant official judging criteria**: Real-world Impact (`R3`: `+2.5`, `R1`: `+1.0`), Innovation (`I2`: `+2.5`).
- **Potential score improvement**: **`+6.0` points** (`78.5 -> 84.5`).
- **Confidence in estimate**: High.
- **Expected effort**: Low-Medium (`2–3` hours after `GOAL-03` data is collected).
- **Dependencies**: `GOAL-03` (for final empirical numbers).
- **Risks**: Overclaiming sustainability from smaller models when a smaller model fails to fix bugs (`qwen2.5-coder:3b` `0/1`); mitigate by using **Cost / Tokens per Verified Fix** so failed cheap runs are penalized honestly rather than rewarded!
- **Verification requirements**: Unit test for new efficiency metrics + cross-check of every figure in documentation against `metrics.json`.

---

### `GOAL-06` — Compelling $\le 5$-Minute Working Demo Package & Official Proposal Kit (`Tier 1 — Pre-Dec 10 — Mandatory Deliverable`)
- **Current weakness**: Missing the required $\le 5$-minute working demo video/walkthrough (`SUB-01`) and project proposal (`SUB-03`) due **10 December 2026**.
- **Supporting evidence**: `EVD-COMP-001`, `EVD-COMP-002`, [SUBMISSION_READINESS.md](./SUBMISSION_READINESS.md).
- **Desired measurable outcome**: A rehearsed, reproducible $\le 5:00$ demonstration workflow (featuring a real bug reproduced, competing hypotheses formed, `EIG/Cost` selecting a fast diagnostic probe over an expensive alternative, deterministic evidence updating, clean-room verified repair, and side-by-side benchmark proof) plus complete draft proposal content mapped to competition criteria.
- **Current measurement**: `0` video/demo scripts; `0` proposal documents.
- **Proposed acceptance threshold**:
  1. Timed minute-by-minute ($\le 4:45$) live + backup replay demonstration script and automated capture helper verified end-to-end with real system execution (zero hardcoded outputs).
  2. Complete competition proposal document ready to paste into the AOU Google Form once opened by the team.
- **Relevant official judging criteria**: Presentation (`P1`: `+1.5`, `P3`: `+0.5`).
- **Potential score improvement**: **`+2.0` points** (`84.5 -> 86.5`) + **unlocks mandatory Dec 10 deliverables (`SUB-01`, `SUB-03`)**.
- **Confidence in estimate**: High.
- **Expected effort**: Low-Medium (`2–3` hours).
- **Dependencies**: `GOAL-03`, `GOAL-04`, `GOAL-05`.
- **Risks**: Live CPU Ollama inference taking $>2$ minutes on stage or in a 5-minute video; mitigate by pairing a fast live execution (or GPU/API endpoint) with transparent real-time TUI/Web step-replay of recorded multi-strategy runs.
- **Verification requirements**: End-to-end timed execution check confirming total runtime + walkthrough fits comfortably under `5:00`.

---

### `GOAL-07` — Cross-Model Frontier Generalization & Real CI/GitHub Issue Triage Workflow (`Tier 2 — Post-Dec 10 / Pre-Dec 28–29 Finals`)
- **Current weakness**: Only local Ollama models (`gemma4:e4b`, `qwen2.5-coder:3b`) have been tested live (`EVD-ENV-001`), benchmark execution is single-threaded Python-only, and developer integration stops at manual `--project` CLI flags rather than ingesting failing GitHub Actions / pytest JUnit logs or exporting PR-ready root-cause reports.
- **Supporting evidence**: `EVD-ENV-001`, `IMPLEMENTATION_REPORT.md` Section 5.
- **Desired measurable outcome**: Demonstrate cross-family generalization (e.g., small local model vs. mid-size open-weight coder vs. cloud frontier API via `OpenAICompatibleProvider`), containerized `docker_none_net` verification on real third-party repos, and one-command CI/PR Markdown diagnostic report export for real engineering teams.
- **Current measurement**: `1` working live model family (`gemma4:e4b`); `0` frontier API runs; `0` CI/PR report exporters.
- **Proposed acceptance threshold**:
  1. Live held-out comparison across $\ge 3$ model tiers (e.g., 3B, 4B–14B local, and frontier API) establishing the exact model-capability Pareto curve where EIG debugging adds maximum value.
  2. Verified `docker_none_net` execution on `BugsInPy` cases + Markdown PR diagnostic summary export tested end-to-end.
- **Relevant official judging criteria**: Innovation (`I1`: `+1.0`), Scalability (`S3`: `+1.0`, `S2`: `+0.5`), User Experience (`U1`: `+0.5`).
- **Potential score improvement**: **`+3.0` points** (`86.5 -> 89.5`, with upside to `90.5+` if multi-model `BugsInPy` accuracy exceeds `60%`).
- **Confidence in estimate**: Medium.
- **Expected effort**: Medium (`4–6` hours between Dec 11 and Dec 27).
- **Dependencies**: Human provision of an authorized `HYPOCODE_OPENAI_API_KEY` (or Gemini/GitHub Models/Groq OpenAI-compatible key) + Docker daemon running.
- **Risks**: API budget cost (~$2–$8 for held-out frontier suite); keep strictly post-Dec 10 unless API key is already available.
- **Verification requirements**: Persisted cross-model benchmark suites under `artifacts/benchmarks/` + automated tests for PR/CI report export.

---

## 3. Cycle 1 & Cycle 2 Execution Ledger + Prioritized Cycle 3 Backlog (`2026-12-04`)

### 3.1 Realized Goal Outcomes (`Cycle 0: 55.0 -> Cycle 0.5: 56.0 -> Cycle 1: 67.5 -> Cycle 2: 69.0 / 100.0`)

| Approved Goal | Mapped Backlog IDs | Cycle 2 Status | Realized Locked-Rubric Gain | Summary of Verified Evidence & Remaining Gap |
| :--- | :--- | :---: | :---: | :--- |
| **Goal 0 (Reconciliation)** | `GOAL-00` | **COMPLETED** | `+1.0` (`55.0 -> 56.0`) | Reconciled working tree (`84/84` -> `87/87` passing tests), confirmed `QA-012` fix (`U2 +0.5`) and initial JSON/patch recovery (`T3 +0.5`). |
| **Goal A (Scientific Integrity)** | `GOAL-01` | **SUBSTANTIALLY ACHIEVED (`B3` Open)** | `+1.0` (`M2 +1.0`; `U3` preserved at `2.5`) | Crash invalidation (`B1`: `0` false refutations across `76` examined tracebacks + `cycle2_b1_click_abort_verify`), 12-decimal complement-invariant belief/status updating (`B2`), grounded cost floors, and removal of repair-failure belief corruption (`B4`). Semantic/counterfactual probe validation (`B3`) remains open. |
| **Goal B (Real-World Scaling & Reliability)** | `GOAL-02` | **SUBSTANTIALLY ACHIEVED** | `+4.0` (`T3 +1.0, M1 +1.0, S1 +1.5, S3 +0.5`) | Live infra error rate cut from `46.7%` (`7/15`) to **`1.18%` (`1/85`)** via hybrid `num_gpu` VRAM/RAM split (`_LEARNED_MODEL_OPTIONS`), `ProviderError.usage` retry accounting (`N1`), `ast.parse` syntax guard, ranked file discovery (`839` files), and symbol-focused windowing (`134 KB` files). |
| **Goal C (Frozen Evaluation Program)** | `GOAL-03` | **EXECUTED (`85` Live Runs; Mixed Held-Out)** | `+4.5` (`I3 +2.0, T4 +0.5, M4 +1.0, R2 +1.5`, offset by strict `T2 -0.5` container-anchor audit) | `frozen_dev_qwen7b_r2` (`hypocode` `60%` vs `30%` vs `0%`), `cycle2_info_matched_ablation_qwen7b` (`3/3` vs `1/3`), `frozen_heldout_gemma4` (`2/6` solving unseen `integ-002` + real-world `PySnooper #3` `real-001`), plus honest negative/mixed suites (`0/5` 7B seeded held-out; `1/5 vs 2/5` 7B `BugsInPy`). |
| **Goal D (Sustainable Innovation & Literature)** | `GOAL-05` | **COMPLETED** | `+3.0` (`I2 +1.5, R3 +1.5`) | All-runs `tokens_per_verified_repair` (`2.54x–4.59x` fewer tokens/fix on dev; `1.70x–2.80x` fewer on Gemma4 held-out), `6 GB` laptop GPU hybrid operation, and honest prior-art positioning vs AutoSD/RepairAgent/ChatDBG/SWE-agent/Agentless (offset by strict `M3 -0.5` audit adjustment against blanket claims). |
| **Goal E (Interactive Demo & Submission Kit)** | `GOAL-04`, `GOAL-06` | **BUILT LOCALLY / DEPLOY & VIDEO PENDING** | `+0.5` (`U2 +0.5, P1 +0.5`, net after Cycle 0.5) | Built `hypocode web`, `docs/index.html` (`48` runs, `3,089+` untruncated events, step-by-step state + Shannon entropy reducer), `.github/workflows/deploy_pages.yml`, and `docs/DEMO_AND_PROPOSAL_KIT.md`. Public GitHub Pages URL (`P2 = 0.0/2.0`) and recorded MP4 video (`P1 = 1.0/2.0`) await human push & capture. |

### 3.2 Prioritized Next-Cycle Goals (`Cycle 3 — Pre-Dec 10 Push & Dec 28–29 Finals`)

1. **`GOAL-C3-01` (Immediate Submission Unblock — `P1 +1.0, P2 +1.0, P3 +0.5` -> `+2.5` pts)**: Push repository + `docs/index.html` to GitHub and enable GitHub Pages so `https://abdoabozena7.github.io/HypoCode/` returns `HTTP 200`, record the `4:30` working demo video (`SUB-01`), submit the Google Form proposal (`SUB-03`), and secure the Dean-signed endorsement letter (`SUB-04`).
2. **`GOAL-C3-02` (Causal Probe Validity & Counterfactual Checks — `M2 +1.0, I4 +1.0, I1 +0.5` -> `+2.5` pts)**: Close `B3` by enforcing AST/import-based production call verification on `run_probe` scripts (rejecting probes that never import/call a suspected project symbol or whose check passes identically without importing project code) and detecting duplicate/equivalent crashed probes (`click.Abort`) so the planner adapts with non-interactive mocks (`unittest.mock.patch`).
3. **`GOAL-C3-03` (Snapshot-Forked Selector Ablation at `repeats >= 3` — `M4 +1.0, I3 +0.5, T4 +0.5` -> `+2.0` pts)**: Fork `hypocode` (`EIG/Cost`), `hypothesis` (untruncated LLM selector), `random`, and `cheapest_first` from **identical serialized `(hypotheses, candidate_experiments)` snapshots** at `repeats=3` to isolate pure selection value with paired significance tests.
4. **`GOAL-C3-04` (Broader Real-World Bug Repair & Frontier API Tier — `R2 +1.0, S1 +1.0, S2 +1.0, T2 +0.5` -> `+3.5` pts)**: Configure an authorized `OpenAICompatibleProvider` endpoint alongside local `gemma4:e4b`/`qwen2.5-coder:7b`, run `docker_none_net` verification, and demonstrate verified clean-room repairs across $\ge 3$ distinct real-world open-source defects (including `cookiecutter` and `youtube-dl`).

---

## 4. Cycle 3 Realized Outcomes (`69.0 -> 73.0 / 100.0`) & Prioritized Cycle 4 Outcome Backlog (`2026-12-04`)

### 4.1 Cycle 3 Realized Outcomes (`Cycle 2: 69.0 -> Cycle 3: 73.0 / 100.0`, `+4.0` pts)

| Cycle 3 Goal | Status | Realized Gain | Verified Evidence & Remaining Gap |
| :--- | :---: | :---: | :--- |
| **Goal 1 (Scientifically Valid Investigations)** | **PARTIALLY ACHIEVED (`B3` Reduced, Not Closed)** | `+0.5` (`I4: 3.0 -> 3.5`) | 4-state `ExperimentValidity` + C-speed `sys.setprofile` runtime function trace + 17-case adversarial suite (`tests/test_probe_validity.py`) + post-audit closures (`x == x`, `x is None or x is not None`, overwritten variables, regex static f-strings); arbitrary semantic counterfactual causality remains open (`M2 = 3.0`). |
| **Goal 2 (Real-World Repair & Unseen Generalization)** | **PARTIALLY ACHIEVED (`2/3` Open-Source Target)** | `+0.5` (`R2: 3.0 -> 3.5`) | Repaired **2 distinct genuine open-source `BugsInPy` defects** (`PySnooper #3` `real-001` + `cookiecutter #3` `real-002` on regression) and solved fresh unseen `config-003` (`1/5` vs `0/5` on `gemma4:e4b`), while fresh unseen open-source `real-006..009` scored `0/4` verified repairs on local 4B–7B models. |
| **Goal 3 (Value of HypoCode's Intelligence)** | **EXECUTED (`30` Snapshot-Forked Runs)** | `+0.0` *(informative mixed result)* | Forked from identical initial snapshots: `hypocode_eig_cost` (`60%`, `25.4k` tok/fix) beat `cheapest_first` (`40%`, `48.2k`) and `random` (`20%`, `120.5k`), and tied `llm_selector` (`60%`, `28.1k`) and `eig_only` (`60%`, `20.5k`). Candidate costs were uniform (`0.35`), so cost-normalization benefit remains unproven. |
| **Goal 4 (Real-World Developer Impact)** | **ACHIEVED FOR WORKFLOW / UNMEASURED TIME SAVINGS** | `+1.0` (`R1: 3.5 -> 4.0`, `U1: 3.0 -> 3.5`) | Built `--export-pr-report` Markdown PR/CI diagnostic triage brief ([triage_report.py](../src/hypocode/evaluation/triage_report.py)) and proved clean-room safety on `integ-003` (blocking `conventional`'s visible-passing symptom patch); human developer time savings not yet measured via user study. |
| **Goal 5 (Accessible AI & Hardware GPU Energy)** | **EXECUTED WITH HONEST CONTRADICTION** | `+0.5` (`R3: 3.5 -> 4.0`) | Sampled RTX 3060 discrete GPU power (`0.5s` `nvidia-smi`, `18` runs across `3B`, `7B`, `Gemma4 e4b`): established `3B` capability floor (`0%` fixes) and proved lower input tokens did **not** yield lower GPU Joules (`+57%–59%` GPU J on `7B`/`Gemma4` due to output token generation). |
| **Goal 6 & 7 (Product, Security & Dec 10 Deliverables)** | **PUBLIC URL & DOCKER GATE VERIFIED; VIDEO/FORM PENDING** | `+1.5` (`T2: 3.5 -> 4.0`, `P2: 0.0 -> 1.0`) | <https://abdoabozena7.github.io/HypoCode/> live (`HTTP 200`, badged `STATIC HISTORICAL REPLAY — NOT A LIVE SERVER AGENT`); `hypocode-sandbox:py312` `--network none` + non-loopback `DOCKER_NONE_NET` gate + timeout `docker rm -f` verified. Human video (`SUB-01`), Google Form (`SUB-03`), and Dean letter (`SUB-04`) remain open. |

### 4.2 Prioritized Cycle 4 Outcome Backlog (Targeting `85+/100` for Cairo Finals)

1. **`GOAL-C4-01` (Immediate Dec 10 Human Submission Completion — `P1 +1.0, P3 +0.5` -> `+1.5` pts + Unblocks Screening)**:
   - Record and upload the $\le 5$-minute working demo video (`SUB-01`) showing both live local execution (`hypocode run` / `hypocode web` on `127.0.0.1`) and the public replay URL (<https://abdoabozena7.github.io/HypoCode/>), submit the official Google Form proposal (`SUB-03`), and obtain the Dean/delegate-signed Faculty Endorsement Letter (`SUB-04` / `ADM-01..05`).
2. **`GOAL-C4-02` (Frontier / Mid-Scale Model Repair Generalization on Fresh Open-Source Bugs — `R2 +1.0, I3 +0.5, S1 +1.0, S2 +1.0` -> `+3.5` pts)**:
   - Configure an authorized `OpenAICompatibleProvider` model (or `14B–32B` coder endpoint) alongside local `gemma4:e4b`/`qwen2.5-coder:7b` and evaluate on a **brand-new untouched `BugsInPy` split (`real-010..014`, outside `PySnooper`/`cookiecutter`/`youtube-dl`, e.g., `httpie`, `black`, `tqdm`, `tornado`)** at `repeats >= 3` to achieve verified repairs across $\ge 4$ distinct open-source projects.
3. **`GOAL-C4-03` (Counterfactual Differential Probe Validation — Closing `B3` — `M2 +1.5, I1 +0.5, I4 +0.5` -> `+2.5` pts)**:
   - Replace AST-only heuristics with **differential/counterfactual execution checks**: require structured probe assertions (`actual_expr != expected_expr` evaluated on both a control input and a bug-triggering input) and fail-closed whenever `execution_trace` is absent or output is invariant across control vs. trigger inputs.
4. **`GOAL-C4-04` (Heterogeneous-Cost Multi-Tool Selector Study & External Agent Baseline — `I2 +1.0, M4 +1.0` -> `+2.0` pts)**:
   - Include mixed-cost diagnostic actions (`read_file` `0.25`, `run_probe` `0.35`, targeted single-test `run_tests` `1.50`, full-suite `run_tests` `4.00`) in identical-snapshot ablations at `repeats >= 3` to test true `EIG / Cost` ranking crossovers against `eig_only`, and execute an external open-source baseline (e.g., `Agentless` / `mini-swe-agent`) on the same cases.
5. **`GOAL-C4-05` (Developer Debugging User Study & Persist Raw Power Traces — `R1 +0.5, R3 +0.5, U3 +0.5` -> `+1.5` pts)**:
   - Conduct a small, honest timed debugging task with 4–6 university developers comparing bug diagnosis with vs. without HypoCode's PR Triage Brief, and persist raw timestamped `nvidia-smi` CSV power samples in `run_accessibility_power_study.py`.

---

## 5. Cycle 4 Realized Outcomes (`73.0 -> 73.5` / Strict `72.0 -> 72.5`) & Cycle 5 Finals Backlog (`2026-12-05`)

### 5.1 Cycle 4 Realized Outcomes (`+0.5` Net Audited Score Gain, `132` New Live Runs, `96/96` Tests)

- **Product-Role Discovery (`Goals 1–3`)**: Rejected monolithic `H1` (`hypocode_standalone`: `1/6` on Gemma4, `0/4` on unseen OSS) and empirically established a regime-aware hybrid role: **`H3` Diagnostic Intelligence Layer** for 7B local models (`2/6` vs `1/6` fixes, `-10.0%` GPU J/fix vs local `Agentless-style`) and **Triggered Scientific Escalation (`hypocode_escalated`)** for 9B+ models (`3/6` vs `1/6` monolithic `hypocode`, `-43.1%` GPU J/fix vs `conventional`, `100%` [`8/8`] exact function localization on unseen `tqdm` + `cookiecutter`).
- **3rd Distinct Real-World Open-Source `BugsInPy` Repair (`R2: 3.5 -> 4.0`)**: Prepared 4 blind unseen defects (`real-010..013`: `tqdm #2, #5, #9`, `cookiecutter #1`; `28/28` verified, `0` vault leaks) and verified blind unseen repair of `real-013` (`cookiecutter #1`) via Stage 1 failure $\to$ Stage 2 escalation $\to$ Stage 3 repair.
- **Trustworthy Reasoning & Budget Hardening (`Goal 4 & B1–B4, B6`)**: Closed `os._exit(0)`, `python -uc`, `run_tests` tool-label mismatch, comment-only sentinels, nested discarded calls, independent constant-variable marker prints, module-metadata dunders, `real-013` `E2` uninspected `try` returns, central `H_UNK = 0.50` likelihood neutrality, `Agentless` distinct provenance + single post-selection verifier, and pre-start cancellation / `max_tool_calls` clamps (`0/30` FSR, `0/7` FRR, `96/96` tests passing).

### 5.2 Prioritized Cycle 5 Outcome Backlog (Pre-Dec 10 Submission & Dec 28–29 Cairo Finals)

1. **`GOAL-C5-01` (Mandatory Pre-Dec 10 Human Deliverables — `P1 +1.0, P3 +0.5` -> `+1.5` pts)**: Record & upload the `4:30` working demo video (`SUB-01`), submit the official Google Form proposal (`SUB-03`), and secure the Dean-signed endorsement letter (`SUB-04` / `ADM-01..05`).
2. **`GOAL-C5-02` (Multi-Repeat `repeats >= 3` Paired Statistical Evaluation & Frontier Cloud API — `I3 +0.5, T4 +0.5, M4 +0.5, S2 +1.0` -> `+2.5` pts)**: Run `repeats >= 3` paired tournaments with cryptographic config/prompt provenance manifests and evaluate at least one cloud `OpenAICompatibleProvider` model alongside local `gemma4:e4b` and `qwen2.5-coder:7b`.
3. **`GOAL-C5-03` (Pinned External Upstream Baseline & Naturalistic Empirical-Cost Selector Study — `I2 +0.5, M2 +0.5, M4 +0.5` -> `+1.5` pts)**: Execute pinned upstream `Agentless` / `mini-swe-agent` directly on the held-out suite, and evaluate `EIG / Cost` on model-generated (non-authored) mixed-tool candidate snapshots using measured empirical tool durations.
4. **`GOAL-C5-04` (Execute Human Developer Debugging Protocol & Large-Repo `tqdm`/`youtube-dl` Repairs — `R1 +0.5, R2 +0.5, S1 +1.0` -> `+2.0` pts)**: Run the counterbalanced 4–6 developer study in [HUMAN_EVALUATION_PROTOCOL.md](../docs/HUMAN_EVALUATION_PROTOCOL.md) and add multi-hunk patch synthesis to convert `100%` `tqdm` function localization into verified multi-location `tqdm` / `youtube-dl` repairs.

---

## 6. Cycle 5 Realized Outcomes (`73.5 -> 75.5` / Strict `72.5 -> 74.5`) & Cycle 6 Pre-Finals Backlog (`2026-12-05`)

### 6.1 Cycle 5 Realized Outcomes (`+2.0` Audited Net Gain, `177` New Live Runs, `97/97` Tests, `32` Cases Across `5` OSS Repos)

- **Goal 0 & Goal 4 (Counterfactual Evidence Integrity — `I4 +0.5, M2 +0.5`)**: Blind red-team testing proved AST-only checks suffered `70%–80%` unseen FSR; adding in-memory `_run_counterfactual_sweeps` reduced blind holdout FSR to **`1/12` (`8.3%` FSR, `2/10` FRR)** (`0/35` on R1+R2 recheck), with post-audit `B1–B2, N2` closures verified in `tests/test_probe_validity.py`.
- **Goal 1, 2, 3, 6 (Multi-Trial `repeats=3`, Pinned External `mini-swe-agent` `04d809ce`, & 4th `BugsInPy` Repair — `T4 +0.5, M4 +0.5, R2 +0.5`)**: Achieved **4th distinct `BugsInPy` repair across 3rd repaired OSS repo (`real-017` `tqdm #4`)**, `0/152` overruns `>5s`, `8/12` (`66.7% ± 14.4%`, `2,515 J/fix`) vs `0/12` external `mini-swe-agent` (`61,846 J`) on 3-repeat Qwen7B, `4.0x` symmetric downstream patched-file localization boost (`12.5% -> 50.0%`) for `mini-swe-agent` on Gemma4 (`r2`), and honest regime qualification where `agentless_direct_retry` (`9/12`, `2,193 J/fix`) edges escalation on directly localizable stack traces.
- **Goal 5 (Post-Snapshot Validity Pruning — Descriptive `4/5` vs `2/5` / `1/5`)**: Proved static pre-execution validity pruning doubles verified fixes (`4/5 = 80%`, `2,875 J/fix`) over unpruned `eig_only`/`cheapest_first` (`2/5 = 40%`) and `llm_selector` (`1/5 = 20%`, `18,993 J/fix`) on LLM-generated candidate sets.

### 6.2 Next Highest-Value Goals (Pre-Dec 10 Submission & Dec 28–29 Cairo Finals)

1. **`GOAL-C6-01` (Immediate Pre-Dec 10 Human Submission — `P1 +1.0, P3 +0.5` -> `+1.5` pts + Unblocks Screening)**: Record & upload the `4:30` working demo video (`SUB-01`), submit the official Google Form proposal (`SUB-03`), and obtain the Dean-signed Faculty Endorsement Letter (`SUB-04` / `ADM-01..05`).
2. **`GOAL-C6-02` (Frontier / Mid-Scale Cloud Model Evaluation on Hard `black` & `youtube-dl` Bugs — `S1 +1.0, S2 +1.0, I3 +0.5` -> `+2.5` pts)**: Configure an authorized `OpenAICompatibleProvider` endpoint (`14B–70B+` or frontier coder) to convert HypoCode's `75%–100%` localization on `psf/black` (`real-014, real-016`) and `youtube-dl` (`real-004, real-008, real-015`) into verified multi-hundred-file OSS repairs (`repeats >= 3`).
3. **`GOAL-C6-03` (Human Developer Debugging Study & End-to-End Natural Cost Crossover — `R1 +0.5, I2 +0.5` -> `+1.0` pt)**: Execute the counterbalanced 4–6 participant developer protocol ([HUMAN_EVALUATION_PROTOCOL.md](../docs/HUMAN_EVALUATION_PROTOCOL.md)) and run an end-to-end (non-snapshot) `N >= 15` multi-tool selection study including full capture costs.
