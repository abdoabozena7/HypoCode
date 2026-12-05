# HypoCode Independent Baseline Audit (`Phase Zero & Phase One`)

- **Audit Date**: `2026-12-04`
- **Target Competition**: Arab Open University AI Summit 2026 Hackathon (<https://www.arabou.edu.kw/AI-summit-2026/hackathon.html>)
- **Track**: Agentic AI & Autonomous Intelligent Systems
- **Summit Theme**: Artificial Intelligence for Sustainable Innovation
- **Application Deadline**: **10 December 2026** | **Finals**: **28–29 December 2026** (Cairo, Egypt)
- **Canonical Baseline Snapshot**: Git commit `c09e218` (`HEAD`, `"First commit"`)
- **Locked Scoring Rubric**: [SCORING_RUBRIC.md](./SCORING_RUBRIC.md) (`v1.0`)
- **Evidence Ledger**: [EVIDENCE_INDEX.md](./EVIDENCE_INDEX.md)

---

## 1. Phase Zero — Discovery of the Actual Project

### 1.1 Real-World Problem, Intended Users, and System Identity
Conventional AI coding agents typically jump directly from a failing test or bug report into an unstructured `inspect -> edit -> run_tests` loop. When multiple plausible subsystems could explain a symptom, speculative edits waste tokens, mutate unrelated code, mask symptoms instead of fixing root causes, and leave developers with no auditable explanation of *why* a fix works.

**HypoCode** is an autonomous, hypothesis-driven scientific debugging agent for Python repositories. Intended users are software engineers, open-source maintainers, and engineering teams triaging test failures or bug reports who require **root-cause traceability and clean-room verified patches** rather than unverified code guesses.

### 1.2 Actual Architecture, Inputs/Outputs, and Execution Flow (`c09e218`)
- **Inputs**:
  - Prepared dataset `case_id` (`development` or `heldout`) **or** any local Python `--project` directory + `--bug-report` + `--test-cmd` (plus optional `--visible-test-cmd`).
  - Provider (`scripted`, `ollama`, `openai_compatible`), model name, strategy (`conventional`, `hypothesis`, `hypocode`), and bounded `InvestigationBudget` (`max_model_calls=20`, `max_tool_calls=35`, `max_experiments=6`, `max_repair_attempts=2`, `max_revision_rounds=1`, `max_wall_clock_seconds=180.0`).
- **Execution Flow** ([controller.py](../src/hypocode/engine/controller.py)):
  `INITIALIZE -> REPRODUCE -> HYPOTHESIZE -> PLAN_EXPERIMENTS -> SELECT_EXPERIMENT -> EXECUTE -> UPDATE_EVIDENCE -> DECIDE -> REPAIR -> VERIFY -> REPORT`
  1. Copies target repo into a disposable Git baseline workspace (`.hypocode_tmp/`), never mutating the user's original directory ([manager.py](../src/hypocode/workspace/manager.py)).
  2. Runs `list_files(max_depth=4)` and the reproduction command; exits early as `unreproducible` if exit status is `0`, otherwise preloads up to `6` source `.py` files prioritized by traceback paths.
  3. Generates up to `3` competing concrete hypotheses (`H1..H3`) plus an explicit unknown-cause placeholder `H_UNK` initialized at uniform weight `0.25` ([hypotheses.py](../src/hypocode/engine/hypotheses.py)).
  4. Plans `2–5` candidate diagnostic experiments (typically isolated `.hypocode_probes/probe_*.py` scripts or `search_code`/`read_file` calls) specifying `predictions[H_i].pass_likelihood`, `estimated_cost`, and a deterministic `ObservableCheck`.
  5. Ranks candidates in Strategy C (`hypocode`) via **Expected Information Gain per unit Estimated Cost**:
     $$\text{Score}(E) = \frac{H(W) - \mathbb{E}[H(W \mid O)]}{\max(\text{Cost}(E), 0.05)}$$
     whereas Strategy B (`hypothesis`) asks the LLM to pick a candidate and Strategy A (`conventional`) runs an unstructured tool/patch loop ([information_gain.py](../src/hypocode/engine/information_gain.py), [conventional.py](../src/hypocode/strategies/conventional.py)).
  6. Executes the selected experiment in a sanitized subprocess (`shell=False`, stripped secrets, `_netguard/sitecustomize.py` outbound socket block or `docker --network none`), persists an untruncated `RawEvidenceArtifact` JSON, restores tracked files if `temporarily_modifies_code=True`, and evaluates `ObservableCheck` deterministically ([executor.py](../src/hypocode/tools/executor.py), [evidence.py](../src/hypocode/engine/evidence.py)).
  7. Updates weights multiplicatively, transitions statuses (`Contradicted`, `Investigating`, `Inconclusive`, `Supported`), allows at most `1` hypothesis revision round if all concrete hypotheses are contradicted or `H_UNK` dominates, and enters `REPAIR` only once a concrete hypothesis reaches `Supported` (`weight >= 0.45`, lead margin `>= 0.12`).
  8. Purges `.hypocode_probes/`, applies a patch verified via disk byte re-read and non-empty `git diff` while blocking test-file edits, runs visible tests, and (for benchmark cases) runs hidden regression tests in a separate clean-room directory ([verifier.py](../src/hypocode/evaluation/verifier.py)).
- **Outputs**:
  - Per-run `events.jsonl`, `report.json`, `final.patch`, and `evidence/art_*.json` artifacts; interactive 7-tab Textual TUI + `[REPLAY MODE]`; multi-strategy benchmark exports (`results.json`, `results.csv`, `metrics.json`, `comparison.md`, self-contained `report.html` with inline SVG charts).

### 1.3 Boundaries of Autonomy (Genuine Decisions vs. Predetermined Rules)
- **Genuinely Decided by the AI System**:
  - Root-cause hypotheses (`H1..H3`), suspected files/functions, and revised hypotheses after contradiction.
  - Candidate diagnostic experiment designs, custom executable Python probe code, predicted conditional likelihoods $P(O \mid H_i)$, estimated costs, and `ObservableCheck` specifications.
  - Experiment selection via algorithmic $\arg\max \text{EIG}/\text{Cost}$ (Strategy C) vs. LLM choice (Strategy B) vs. open-ended tool/patch choice (Strategy A).
  - Minimal repair patch synthesis and retry adaptation from test failure feedback.
- **Predetermined by Engine Code**:
  - The 11-state FSM topology, initial file preloading (`<= 6` files, truncated to `2,500–8,000` chars from line 1), uniform initial weights (`1/K`), `H_UNK` injection, deterministic `ObservableCheck` evaluation, multiplicative weight thresholds (`>= 0.65` supporting, `<= 0.35` contradicting, `>= 0.45` + `0.12` margin for `Supported`), 1-round revision cap, and clean-room verification gates.
- **Human Input Required**:
  - Supplying the bug report and reproduction command (`--bug-report`, `--test-cmd`) when running on a custom project; optional interactive Pause/Step/Resume/Cancel controls in TUI.

### 1.4 Capability Verification Ledger (Mandatory 6-Class Taxonomy)

| Capability / Claim | Classification | Forensic Evidence & Notes |
| :--- | :--- | :--- |
| **11-State FSM, Shannon Entropy & EIG/Cost Ranking** | **Independently verified** | Code inspected (`EVD-CODE-002`, `EVD-CODE-005`); `79/79` tests pass on clean `c09e218` archive (`EVD-TEST-001`). |
| **11 Sandboxed Coding Tools, Probe Hygiene & Atomic `apply_patch`** | **Independently verified** *(at `HEAD c09e218`)* | Verified in `executor.py`, `manager.py`, and `EVD-TEST-001`. *(Warning: concurrent dirty working tree broke Windows `\\.\nul` handling — `EVD-ENV-002`).* |
| **20-Case Dataset (`15` Seeded + `5` Real-World `BugsInPy`) & `.evaluator_vault` Isolation** | **Independently verified** | All `20/20` reproduce failure and pass reference patches in clean-room on Python `3.13.7` with zero vault leakage (`EVD-TEST-001`, `EVD-CODE-008`). |
| **3-Strategy Controlled Benchmark Harness & Exporters (`JSON/CSV/MD/HTML`)** | **Independently verified** | Code inspected (`benchmark.py`, `metrics.py`, `html_report.py`) and persisted artifacts verified (`EVD-BENCH-001`..`004`). |
| **Interactive 7-Tab Textual TUI & Event-Sourced Replay** | **Partially verified** | Layout geometry fixed (`QA-001`) and headless tests pass, **but** live `gemma4:e4b` replay SVG still displays misleading `[SCRIPTED PROVIDER]` banner (`QA-012`) and `PytestDeprecationWarning` noise (`EVD-CODE-009`). |
| **Live Local LLM Superiority of HypoCode over Baselines** | **Partially verified** | Verified on `cache-001` (`1/1` vs `0/1` & `0/1`, 87% fewer tokens — `EVD-BENCH-003`) and directional on 5-case dev (`2/4` vs `1/4` — `EVD-BENCH-002`), **but** sample size is tiny (`repeats=1`) and `conventional` had `5/5` infra errors in `live_dev_gemma4`. |
| **Scientific Credibility of Evidence Interpretation on Live LLMs** | **Partially verified** *(3 critical flaws found)* | Deterministic check prevents hallucinated pass, **but** live `report.json` forensics (`EVD-RUN-001`, `EVD-RUN-002`, `EVD-BENCH-004`) expose: (1) normative-vs-buggy polarity inversion contradicting true hypotheses, (2) probe `NameError` treated as hypothesis refutation, and (3) 1-probe weight redistribution prematurely crowning untested hypotheses. |
| **Scaling to Real-World Multi-File / Large-File Repositories (`BugsInPy`)** | **Implemented but not adequately tested** | `real-001`..`real-005` are prepared, **but** `0` live runs exist (`EVD-GAP-001`), and `controller.py` truncates `_file_list[:40]` and file contents at `2,500–8,000` chars from line 1 (`EVD-CODE-005`, `EVD-SCALE-001`). |
| **Docker `--network none` Container Isolation** | **Implemented but not adequately tested** | Implemented in `executor.py` and `verifier.py`, `docker` CLI is on `PATH`, **but** default config uses `subprocess_sandbox` and live benchmarks have not been validated under `docker_none_net`. |
| **Generalization to Unseen Held-Out Split (`15` Cases)** | **Claimed / Prepared but unverified** | Infrastructure and manifests are ready (`heldout.json`), **but** zero live benchmark runs have been executed on `heldout` (`EVD-GAP-001`). |
| **Frontier / Cloud OpenAI-Compatible Model Performance** | **Blocked by environmental limitations** | `OpenAICompatibleProvider` passes mock transport tests, **but** `OPENAI_API_KEY` / `HYPOCODE_OPENAI_API_KEY` are unset (`EVD-ENV-001`). |
| **Public Interactive Demo Link, $\le 5$-Min Demo Video, Official Proposal & Endorsement Letter** | **Missing** | Required by **10 December 2026** (`EVD-COMP-001`); none currently exist in or alongside the repository ([SUBMISSION_READINESS.md](./SUBMISSION_READINESS.md)). |

---

## 2. Phase One — Criterion-by-Criterion Baseline Audit

### 2.1 Criterion 1: Innovation (`10.0 / 20.0`)
1. **What the competition expects**: A novel, defensible AI contribution within *Agentic AI & Autonomous Intelligent Systems* that advances beyond standard prompt-and-patch wrappers and demonstrates why the innovation matters.
2. **What HypoCode currently provides**: An explicit multi-hypothesis + open-world `H_UNK` belief tracker, cost-normalized Expected Information Gain (`Score = EIG / Cost`) experiment ranking, isolated `.hypocode_probes/` execution with automatic workspace rollback, deterministic `ObservableCheck` evidence gating, and a 3-strategy ablation harness (`conventional` vs `hypothesis` vs `hypocode`).
3. **Supporting evidence**: `EVD-CODE-002`, `EVD-CODE-004`, `EVD-BENCH-002`, `EVD-BENCH-003`.
4. **What remains unverified**: Whether `EIG / Cost` selection consistently outperforms LLM experiment selection (`hypothesis`) and repaired `conventional` loops across unseen held-out cases, real-world `BugsInPy` bugs, and multiple repeats.
5. **Current score & justification**: **`10.0 / 20.0`** — `I1 = 3.5/5` (genuine algorithmic formulation in code), `I2 = 2.0/5` (internal 3-strategy ablation exists, but zero positioning against prior scientific debugging literature such as **AutoSD** [Kang et al., 2025], **RepairAgent**, **ChatDBG**, **SWE-agent**, or **Agentless**), `I3 = 1.5/5` (only `n=1` clean 3-way comparison and `n=4` single-repeat dev runs), `I4 = 3.0/5` (dynamic Python probe synthesis works, but cost and likelihoods are ungrounded single-shot LLM numbers).
6. **Maximum available score**: `20.0`.
7. **Gap preventing a higher score**: Absence of multi-repeat held-out/real-world empirical proof (`I3`), missing external literature comparison (`I2`), and ungrounded probe cost/polarity vulnerabilities (`I4`).
8. **Confidence level**: **High** — directly verified against source code, run logs, and published literature.

---

### 2.2 Criterion 2: Technical Excellence (`13.5 / 20.0`)
1. **What the competition expects**: Clean, reliable, secure, well-tested software engineering that works consistently outside fragile happy-path demos.
2. **What HypoCode currently provides**: Strongly typed Pydantic v2 contracts across 38 modules, disposable Git baseline workspaces, atomic `apply_patch` verification (disk byte re-read + `git diff`), path/symlink/junction/vault containment, credential stripping, outbound socket blocking, recursive timeout child-process cleanup, clean-room hidden-test verifier, and `79/79` automated tests passing at committed `HEAD` (`c09e218`).
3. **Supporting evidence**: `EVD-TEST-001`, `EVD-CODE-001`, `EVD-CODE-007`, `EVD-CODE-008`.
4. **What remains unverified**: Multi-trial live execution stability (`repeats=3`), live execution on `80–839`-file real-world repos, and clean resolution of the concurrent uncommitted working-tree regression (`EVD-ENV-002`).
5. **Current score & justification**: **`13.5 / 20.0`** — `T1 = 4.5/5` (exemplary modular architecture and contracts), `T2 = 4.0/5` (strong sandboxing and anti-test-tampering at `c09e218`, tempered by Windows `sitecustomize.py` fragility seen in `EVD-ENV-002`), `T3 = 2.0/5` (high live failure rate from single-shot JSON parse crashes—`5/5` `conventional` runs failed in `live_dev_gemma4`—brittle exact `old_text` patch failures, and `8 KB` top-of-file truncation), `T4 = 3.0/5` (`79/79` tests green at `HEAD` and `20/20` datasets verified, but `0` live held-out/real-world runs).
6. **Maximum available score**: `20.0`.
7. **Gap preventing a higher score**: Brittle JSON/patch error recovery and file-context truncation (`T3`), plus lack of live held-out & multi-repeat verification (`T4`) and dirty working tree (`EVD-ENV-002`).
8. **Confidence level**: **High** — verified by running the full `79`-test suite on `c09e218` and inspecting every live failure log.

---

### 2.3 Criterion 3: AI Methodology (`12.0 / 20.0`)
1. **What the competition expects**: Rigorous, principled agentic AI decision-making under uncertainty, sound evaluation methodology, and trustworthy conclusions backed by real evidence.
2. **What HypoCode currently provides**: Bounded agentic planning, explicit uncertainty quantification ($H(W)$ in bits), `H_UNK` open-world fallback, bounded hypothesis revision, strict non-fabrication (`null` tokens, `is_scripted` badges, negative 3B model disclosure), and untouched `.evaluator_vault` separation.
3. **Supporting evidence**: `EVD-CODE-002`..`005`, `EVD-RUN-001`, `EVD-RUN-002`, `EVD-BENCH-002`..`004`.
4. **What remains unverified**: Whether hypothesis status transitions remain calibrated when probes fail syntactically or when LLMs confuse normative vs. descriptive assertions across diverse bugs.
5. **Current score & justification**: **`12.0 / 20.0`** — `M1 = 3.0/5` (real autonomous probe/patch generation, but constrained by rigid upfront 6-file preloading before agentic code search), `M2 = 2.0/5` (**three verified scientific-inference bugs in live runs**: (a) normative-vs-buggy polarity inversion contradicted the true root cause in `config-001` and `cache-001` Strategy B; (b) probe `NameError` in `qwen2.5-coder:3b` was scored as `mismatched_assertion`, falsely refuting `H1` and supporting `H2`; (c) contradicting `H1` in a 4-hypothesis uniform prior automatically redistributes `H2` to `0.4737 >= 0.45` with margin `0.2105 >= 0.12`, crowning `H2` `Supported` after 1 probe without testing `H3`), `M3 = 4.5/5` (outstanding epistemic honesty), `M4 = 2.5/5` (clean ablation structure, but `repeats=1`, small dev-only sample, and `conventional` baseline crippled by preventable JSON/HTTP-500 errors in `live_dev_gemma4`).
6. **Maximum available score**: `20.0`.
7. **Gap preventing a higher score**: Fixing the three inference/updating bugs (`M2`), enabling active code localization before/during hypothesizing (`M1`), and running controlled multi-repeat dev + held-out evaluations (`M4`).
8. **Confidence level**: **High** — mathematically and forensically proven from `evidence.py` and persisted `report.json` traces.

---

### 2.4 Criterion 4: Real-world Impact (`7.0 / 15.0`)
1. **What the competition expects**: Practical utility solving a consequential real-world problem for clearly defined users, aligned with *Artificial Intelligence for Sustainable Innovation*.
2. **What HypoCode currently provides**: Safe `--project` execution on arbitrary local Python repositories (never mutating user files), verified live fixes on 2 seeded multi-file SaaS-style defects (`cache-001`, `logic-001`), and empirical token/call telemetry showing 42%–87% lower token consumption than unstructured/LLM-selected baselines on tested dev runs.
3. **Supporting evidence**: `EVD-BENCH-002`, `EVD-BENCH-003`, `EVD-BENCH-004`, [runtime.py](../src/hypocode/runtime.py).
4. **What remains unverified**: Live verified debugging on real open-source repositories (`PySnooper`, `cookiecutter`, `youtube-dl`) and systematic cost-per-verified-fix / compute-waste trade-offs across model sizes.
5. **Current score & justification**: **`7.0 / 15.0`** — `R1 = 3.5/5` (addresses a genuine, expensive engineering problem, though CI/PR adoption workflow needs sharper articulation), `R2 = 1.5/5` (live success is proven **only** on two $\le 6$-file synthetic packages; `0` live runs on real open-source `BugsInPy` bugs), `R3 = 2.0/5` (raw token-saving data exists in benchmark JSONs, but sustainability, compute-waste reduction, and local small-model accessibility are never analyzed or connected to the Summit theme).
6. **Maximum available score**: `15.0`.
7. **Gap preventing a higher score**: Live verified results on real open-source bugs (`R2`) and an explicit, measured resource-efficiency / sustainable-AI study (`R3`).
8. **Confidence level**: **High**.

---

### 2.5 Criterion 5: Scalability (`4.5 / 10.0`)
1. **What the competition expects**: Predictable generalization beyond toy repositories, single models, or single defect patterns, with understood operational limits.
2. **What HypoCode currently provides**: Multi-provider architecture (`OllamaProvider`, `OpenAICompatibleProvider`), 5 defect categories + 3 real-world open-source repos prepared on Windows Python `3.13.7`, and explicit resource budgets (`InvestigationBudget`).
3. **Supporting evidence**: `EVD-SCALE-001`, `EVD-CODE-005`, `EVD-ENV-001`, `IMPLEMENTATION_REPORT.md`.
4. **What remains unverified**: Live performance as repo size grows from `6` files (`2.7 KB`) to `84` files (`cookiecutter`, `15.4 KB`) and `839` files (`youtube-dl`, `134 KB`), and live behavior on non-Ollama cloud endpoints.
5. **Current score & justification**: **`4.5 / 10.0`** — `S1 = 1.0/4` (`controller.py` at `c09e218` slices `_file_list[:40]` and truncates source files to the first `2,500–8,000` characters, making bugs in lines `250+` of `youtube_dl/extractor/common.py` or `utils.py` invisible), `S2 = 2.0/3` (tested live on `gemma4:e4b` and `qwen2.5-coder:3b`, `0` cloud/frontier runs), `S3 = 1.5/3` (Python-only, sequential single-worker benchmark runner averaging ~3–7 min/run on CPU Ollama).
6. **Maximum available score**: `10.0`.
7. **Gap preventing a higher score**: Traceback/symbol-windowed code retrieval for large repositories (`S1`), broader live model coverage (`S2`), and scaling/throughput characterization (`S3`).
8. **Confidence level**: **High** — repository sizes and truncation limits measured directly (`EVD-SCALE-001`).

---

### 2.6 Criterion 6: User Experience (`7.0 / 10.0`)
1. **What the competition expects**: An intuitive, transparent interface enabling judges and developers to see what the agent is doing, why it chose an action, and whether to trust its conclusion—without reading source code.
2. **What HypoCode currently provides**: Rich CLI tree/diff output, a dark-themed 7-tab Textual TUI (`Investigation`, `Terminal`, `Hypotheses`, `Experiments`, `Evidence`, `Patch`, `Benchmarks`) with live command streaming, accessible symbol+text+color badges, Pause/Step/Resume/Cancel controls, event-sourced `[REPLAY MODE]`, and self-contained `report.html` dashboards.
3. **Supporting evidence**: `EVD-CODE-009`, `EVD-CLI-001`, [tui_investigation_replay.svg](../artifacts/demos/tui_investigation_replay.svg), [report.html](../artifacts/benchmarks/live_gemma4_cache001/report.html).
4. **What remains unverified**: Zero-install judge usability via a web browser during online screening.
5. **Current score & justification**: **`7.0 / 10.0`** — `U1 = 3.0/4` (strong visual hierarchy across CLI, TUI, and HTML reports), `U2 = 1.5/3` (**critical trust defect `QA-012`**: replaying a real `gemma4:e4b` run displays `[SCRIPTED PROVIDER — Deterministic Test Mode]` in the TUI banner and demo SVGs; `PytestDeprecationWarning` spam obscures live terminal output; terminal-only setup friction), `U3 = 2.5/3` (good status taxonomy and `H_UNK` disclaimer, but probe `NameError` crashes appear as confident `Contradicted` badges rather than `Inconclusive / Probe Error`).
6. **Maximum available score**: `10.0`.
7. **Gap preventing a higher score**: Fixing the misleading `[SCRIPTED PROVIDER]` replay banner and stderr noise (`U2`), adding zero-install browser UX (`U2`), and surfacing probe execution failures honestly (`U3`).
8. **Confidence level**: **High** — verified directly in `tui_investigation_replay.svg:217-233` and `state.py`.

---

### 2.7 Criterion 7: Presentation (`1.0 / 5.0`)
1. **What the competition expects**: A compelling, truthful $\le 5$-minute working demonstration, an accessible **Demo link**, and clear judge-facing materials ready by **10 December 2026**.
2. **What HypoCode currently provides**: Detailed engineering markdown documentation (`README.md`, `ARCHITECTURE.md`, `CONTRACTS.md`, `EXPERIMENTS.md`, `IMPLEMENTATION_REPORT.md`), 4 TUI SVG captures, and static HTML benchmark reports on disk.
3. **Supporting evidence**: `EVD-COMP-001`, `EVD-COMP-002`, [SUBMISSION_READINESS.md](./SUBMISSION_READINESS.md).
4. **What remains unverified**: Exact fields inside the Google Form proposal template (`HTTP 401` without Google sign-in).
5. **Current score & justification**: **`1.0 / 5.0`** — `P1 = 0.5/2` (no $\le 5$-minute demo video or timed live demo script), `P2 = 0.0/2` (**no working Demo link**), `P3 = 0.5/1` (strong internal engineering docs, missing judge-facing proposal, sustainability framing, and competitive pitch).
6. **Maximum available score**: `5.0`.
7. **Gap preventing a higher score**: Building and deploying an interactive browser Demo Link (`P2`), creating the $\le 5$-minute working demo script/video (`P1`), and completing the competition proposal (`P3`).
8. **Confidence level**: **High**.

---

## 3. Baseline Readiness Scorecard & Separate Strategic Assessments

| Criterion | Weight | Current Score | Gap to Max | Confidence |
| :--- | :---: | :---: | :---: | :---: |
| **Innovation** | 20 | **10.0** | `-10.0` | High |
| **Technical Excellence** | 20 | **13.5** | `-6.5` | High |
| **AI Methodology** | 20 | **12.0** | `-8.0` | High |
| **Real-world Impact** | 15 | **7.0** | `-8.0` | High |
| **Scalability** | 10 | **4.5** | `-5.5` | High |
| **User Experience** | 10 | **7.0** | `-3.0` | High |
| **Presentation** | 5 | **1.0** | `-4.0` | High |
| **Total** | **100** | **`55.0`** | **`-45.0`** | **High** |

### Separate Non-Conflated Readiness Assessments
1. **Track Alignment (`Agentic AI & Autonomous Intelligent Systems`)**: **Strong Alignment**. HypoCode is genuinely an autonomous tool-using reasoning system rather than a chatbot or RAG wrapper, while also aligning with the Summit's *Explainable & Responsible AI* subtopics (`EVD-COMP-003`).
2. **Technical Submission Readiness (for Dec 10 Deadline)**: **NOT READY**. Missing two mandatory technical deliverables (**Demo link** and **$\le 5$-min working demo video**) plus an unstable uncommitted working tree (`EVD-ENV-002`).
3. **Administrative Eligibility**: **UNVERIFIED / PENDING HUMAN ACTION**. Team composition (3–5 members, $\ge 2$ enrolled Egypt university students), faculty slot cap ($\le 2$ per track), PhD/TA mentor, and Dean-signed endorsement letter must be completed by the human team before Dec 10 ([SUBMISSION_READINESS.md](./SUBMISSION_READINESS.md)).
4. **Competitive Differentiation**: **Conceptually Strong, Empirically Under-Proved**. Combining multi-hypothesis + `H_UNK` tracking, `EIG/Cost` probe selection, and deterministic execution checks improves conceptually over AutoSD's subjective single-hypothesis LLM loop and SWE-agent's unstructured edits—*if and only if* polarity/probe-crash bugs are fixed and proven on held-out + real-world bugs.
5. **Evidence Confidence**: **High** on software architecture and failure diagnostics (`79/79` tests executed, all `report.json` files audited); **Low** on statistical generalization until held-out (`n=15`) and multi-repeat (`repeats=3`) live benchmarks are run.

---

## 4. Standing Against Goal-Oriented Competitive Objectives (`G1`–`G10`)

| Objective | Status | Summary of Standing |
| :--- | :---: | :--- |
| **`G1` Demonstrable Innovation** | **Partially Achieved** | Distinct `EIG/Cost` + `H_UNK` + deterministic assertion synthesis exists, but lacks AutoSD/RepairAgent/SWE-agent positioning and held-out proof. |
| **`G2` Genuine Agentic Intelligence** | **Partially Achieved** | Autonomous hypothesis/probe/repair synthesis works, but large-repo exploration before hypothesizing is rigid and revision is capped at 1 round. |
| **`G3` Scientifically Credible Debugging** | **Partially Achieved** *(Critical Gap)* | Traceability and clean-room verification are strong, **but** polarity inversion, crashed-probe refutation, and 1-probe weight redistribution undermine conclusion reliability. |
| **`G4` Technical Reliability** | **Partially Achieved** | Strong workspace/vault safety (`79/79` at `HEAD`), **but** brittle `old_text` matching, LLM JSON formatting failures, and dirty working-tree `\\.\nul` bug hurt live reliability. |
| **`G5` Measurable Competitive Advantage** | **Partially Achieved** | Controlled 3-strategy metrics exist, **but** live sample sizes (`n=1..5`, `repeats=1`) and `0` held-out trials are insufficient for defensible statistical claims. |
| **`G6` Real-World Impact** | **Partially Achieved** | Solves a real developer problem safely on local repos, **but** zero live fixes have been demonstrated on real open-source (`BugsInPy`) projects yet. |
| **`G7` Sustainable & Resource-Efficient Intelligence** | **Partially Achieved** | Measured 42%–87% token savings on dev runs with a local 4B-class model, **but** lacks a structured cost-quality / compute-waste analysis tied to the Summit theme. |
| **`G8` Scalability & Generalization** | **Missing / Unverified** | `0/15` held-out runs executed; `8 KB` top-of-file slicing and `_file_list[:40]` block scaling to `cookiecutter` (`84` files) and `youtube-dl` (`839` files). |
| **`G9` Understandable & Trustworthy UX** | **Partially Achieved** | Rich 7-tab TUI + CLI + HTML reports, marred by `[SCRIPTED PROVIDER]` banner on live replays (`QA-012`), pytest warning noise, and terminal-only access. |
| **`G10` Competition Demonstrability** | **Missing (High Urgency)** | No working browser Demo Link and no $\le 5$-minute working demo video/script ahead of the December 10 deadline. |

---

## 5. Cycle 0.5 Reconciliation — Parallel Session Assessment (`2026-12-04T15:42+02:00`)

Prior to introducing any Cycle 1 product modifications, all uncommitted changes left by the parallel engineering session (`24` modified files relative to `c09e218`, archived reversibly in session storage as `cycle_0_5_parallel_session.patch`) were inspected and verified against the full test suite.

### 5.1 Test Suite Reconciliation (`79/79` vs. `67/67` vs. Full `84/84`)
- **Baseline (`c09e218`)**: `79` total tests (`60` non-dataset tests + `19` dataset tests in `tests/test_datasets.py`).
- **Parallel Session Additions (`+5` tests)**: Added `test_cli_doctor_json` (`test_cli.py`), `test_live_provider_json_self_healing_and_focused_large_file_window` (`test_engine.py`), `test_think_blocks_trailing_commas_and_auto_provider_resolution` (`test_providers.py`), `test_pep578_sandbox_blocks_out_of_workspace_write_and_fuzzy_patch` (`test_tools.py`), and `test_live_ollama_replay_hides_scripted_banner_qa012` (`test_tui.py`).
- **Why `"67/67"` Appeared in Parallel Fast Runs**: `65` non-dataset tests + `2` fast non-clean-room manifest/vault checks in `tests/test_datasets.py` = `67` fast tests when skipping the `17` slow parametrized clean-room subprocess checks.
- **Full Unfiltered Verification (`EVD-REC-001`)**: Executing `.\.venv\Scripts\pytest.exe -v` with **zero exclusions** collected and passed **`84/84` tests in `198.80s`** (confirming the earlier mid-flight Windows `r"\\.\nul"` raw-string bug in `sitecustomize.py` was fixed at `14:46`).

### 5.2 Forensic Verification of Parallel Session Changes

| Area | Parallel Session Change | Verification Status | Remaining Weakness |
| :--- | :--- | :---: | :--- |
| **Replay Banner (`QA-012`)** | `TuiInvestigationState.clear_for_replay()` resets `is_scripted = False`; demo SVGs regenerated. | **VERIFIED RESOLVED** (`U2`: `1.5 -> 2.0`) | `PytestDeprecationWarning` spam still fills the terminal pane in `tui_investigation_replay.svg`; no browser demo link yet. |
| **Provider Auto-Discovery & JSON/Patch Recovery** | Added `ProviderKind.AUTO`, `hypocode doctor`, `<think>`/trailing-comma stripping, 1-retry JSON repair (`controller.py` & `conventional.py`), and unique whitespace/indent `apply_patch` fallback (`executor.py`). | **PARTIALLY VERIFIED** (`T3`: `2.0 -> 2.5`) | Unit-tested only; **zero new live LLM runs** were executed (`artifacts/` newest timestamp remained `2026-12-03T23:26`). Live `<5%` infra-error and `>=80%` dev repair targets remain unverified. |
| **PEP 578 Subprocess Sandbox** | Added `sys.addaudithook` blocking Python-level out-of-workspace writes, `.evaluator_vault` opens, sockets, and `curl`/`powershell`/`ssh` spawns. | **DEFENSE-IN-DEPTH ONLY** (`T2` stays `4.0`) | Useful Python-layer containment, but runs in-process rather than at OS/container boundary (`docker_none_net`). |
| **Inconclusive Probe Handling (`Goal A`)** | `evidence.py` checks 6 syntax/import error strings **only** when `tool_name == RUN_PROBE` and `stdout == ""`. | **UNRESOLVED (Superficial)** (`M2` stays `2.0`) | (1) Fails on `TypeError`/`AttributeError`/runtime crashes or any probe that prints before crashing; (2) **redistribution false-support** (`0.25 -> 0.4737` after 1 contradicted alternative) is untouched; (3) **normative-vs-buggy polarity confusion** is untouched; (4) non-discriminating tautological probes still trigger `Supported`. |
| **Large-Repository Code Localization (`Goal B`)** | `_extract_focused_file_snippet` windows around `focus_symbols` or traceback line numbers once a file is loaded. | **UNRESOLVED on Real Repos** (`S1` stays `1.0`) | (1) `list_files` output truncates at `12 KB` and prompts only show `_file_list[:40]`, hiding `youtube_dl/utils.py` in an `839`-file repo; (2) `AssertionError` in `test_*.py` never puts target modules in Python tracebacks, so `_preload_relevant_source_files` loads 6 arbitrary alphabetical files and skips reading the failing test file; (3) `conventional.py` lacks focused windowing for fair comparison. |

**Reconciled Pre-Improvement Score (`Cycle 0.5`)**: **`56.0 / 100.0`** (`+1.0` over `Cycle 0`: Technical Excellence `13.5 -> 14.0`, User Experience `7.0 -> 7.5`).
