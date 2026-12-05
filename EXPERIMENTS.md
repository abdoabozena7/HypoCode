# HypoCode Experimental Methodology & Evaluation Design

## 1. Research Objective & Core Hypothesis

Conventional LLM coding agents frequently enter an unstructured *inspect → edit → run tests* loop, mutating source files before falsifying plausible alternative explanations. **HypoCode** investigates two separable research questions:

1. **Effect of Structured Hypothesis Testing (Strategy B vs. Strategy A)**: Does maintaining an explicit set of competing hypotheses (including an explicit unknown-cause hypothesis `H_UNK`) and updating statuses strictly from deterministic execution evidence improve root-cause localization and reduce unnecessary source edits compared with an unstructured loop?
2. **Effect of Algorithmic Experiment Selection (Strategy C vs. Strategy B)**: Holding hypotheses, candidate experiments, workspace tools, and model identical, does selecting diagnostic experiments via **Expected Information Gain per unit Estimated Cost** (`EIG / Cost`) converge to supported root causes in fewer experiments and lower execution cost than unguided LLM selection?

We do **not** assume HypoCode outperforms baselines on every bug class; the benchmark harness records negative, inconclusive, blocked, and infrastructure-error outcomes honestly without post-hoc filtering.

### 1.1 Positioning Against Prior Autonomous Debugging & Program Repair Systems

HypoCode builds upon established automated debugging research while addressing specific epistemic and efficiency failure modes in existing systems:

| System / Paradigm | Core Mechanism | Hypothesis & Uncertainty Representation | Experiment Selection Policy | Outcome Interpretation | Key Limitation Addressed by HypoCode |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **SWE-agent** *(Yang et al., 2024)* / **OpenHands** | Open-ended agent-computer interface (`inspect -> edit -> test`) | Implicit in free-form LLM chat history; no `H_UNK` | Unstructured next-tool LLM prediction | LLM interprets raw stdout/stderr | Speculative edits before falsifying alternatives inflate token usage and unverified mutations (modeled by **Strategy A: `conventional`**). |
| **RepairAgent** *(Bouzenia et al., 2024)* | Finite-state machine gating read, localize, patch, and test tools | Single evolving repair focus inside FSM prompt state | LLM chooses state transition & tool action | Test pass/fail + LLM text judgment | FSM structure alone does not rank diagnostic probes by information value per unit execution cost. |
| **ChatDBG** *(Levin et al., 2024/2025)* | LLM steers interactive debuggers (`pdb`/`gdb`/`lldb`) backward from crashes | Conversational root-cause Q&A over live stack frames | LLM chooses next debugger command | LLM + human developer review | Primarily interactive copilot workflow; relies on subjective LLM interpretation of debugger state. |
| **AutoCodeRover** *(Zhang et al., 2024)* / **Agentless** *(Xia et al., 2024)* | AST structure navigation + spectrum-based fault localization -> patch | Ranked suspicious locations (no executable causal probes) | Fixed localization pipeline | Test suite pass/fail | Efficient on direct single-location bugs, but cannot synthesize custom behavioral probes to separate coupled runtime hypotheses. |
| **AutoSD** *(Kang et al., EMSE 2025)* | LLM-driven scientific debugging (`hypothesize -> run debugger/code -> conclude -> fix`) | Sequential single-hypothesis loop (no explicit open-world `H_UNK`) | LLM proposes 1 experiment for current hypothesis (modeled closely by **Strategy B: `hypothesis`**) | **Subjective LLM prompt** decides `supported` / `rejected` / `undecided` | Subjective LLM conclusion-judging can hallucinate support; sequential testing misses multi-hypothesis `EIG / Cost` discrimination. |
| **HypoCode** *(This Work — Strategy C)* | 11-state scientific FSM + disposable `.hypocode_probes/` + clean-room verifier | Simultaneous competing hypotheses ($H_1..H_3$) + explicit **`H_UNK`** placeholder | **Algorithmic $\arg\max \text{EIG}(E) / \text{Cost}(E)$** over grounded tool cost floors | **Deterministic `ObservableCheck`** + probe-crash invalidation + anti-redistribution support gate | Eliminates extra LLM selection calls, blocks crashed probes or passive redistribution from causing false diagnoses, and minimizes wasted edits. |

**Explicit Attribution Distinction**:
- *Previously established concepts*: Scientific debugging loops (Zeller, 2009; AutoSD, Kang et al., 2025), finite-state tool gating (RepairAgent, Bouzenia et al., 2024), and Bayesian optimal experimental design in general science.
- *HypoCode's specific engineering & algorithmic contribution*: Combining **simultaneous competing code hypotheses + open-world `H_UNK`**, **cost-normalized Expected Information Gain (`Score = EIG / Cost`) over grounded tool cost floors**, and **strictly deterministic non-LLM execution checks** (with unhandled-traceback probe invalidation and complement-invariant support thresholds) inside an auditable clean-room benchmark harness.

---

## 2. Controlled Three-Strategy Experimental Design

All three strategies share the exact same model provider, workspace isolation (`WorkspaceManager`), typed coding tools (`WorkspaceToolExecutor`), anti-test-tampering enforcement, clean-room independent patch verifier, and bounded `InvestigationBudget`:

| Strategy ID | Name | Structured Hypotheses & `H_UNK` | Candidate Experiment Generation | Experiment Selection Policy |
| :--- | :--- | :---: | :---: | :--- |
| **Strategy A** | `conventional` | No | No | Unstructured `inspect -> apply_patch -> run_tests` loop |
| **Strategy B** | `hypothesis` | Yes | Yes | Language model selects next candidate experiment |
| **Strategy C** | `hypocode` | Yes | Yes | Algorithmic $\arg\max_E \frac{\text{EIG}(E)}{\max(\text{Cost}(E), c_{\min})}$ |

### Controlled Resource Budgets (`InvestigationBudget`)
Every `(case, strategy, repeat)` run starts from a freshly initialized Git clone of the buggy baseline commit (`WorkspaceManager`), with zero carry-over of conversation history, probes, patches, or artifacts:
- `max_model_calls = 20`
- `max_tool_calls = 35`
- `max_experiments = 6`
- `max_repair_attempts = 2`
- `max_revision_rounds = 1`
- `max_wall_clock_seconds = 180.0`
- `command_timeout_seconds = 30.0`

---

## 3. Mathematical Formulation of Experiment Selection & Evidence Updating

> **Epistemic Calibration Disclaimer**: Hypothesis weights $w_i$ and predicted outcome likelihoods $P(O \mid H_i)$ are **approximate internal decision-theoretic estimates** used to rank diagnostic actions. They are **not** calibrated frequentist or Bayesian probabilities of objective scientific truth.

### 3.1 Hypothesis Initialization
Up to three concrete competing hypotheses ($H_1, H_2, H_3$) are generated alongside an explicit unknown-cause placeholder ($H_{\text{UNK}}$) so the controller is never forced to accept a flawed initial set. Active hypotheses start with uniform weights:
$$w_i = \frac{1}{K}, \quad \sum_{i=1}^{K} w_i = 1$$

### 3.2 Shannon Entropy & Expected Information Gain
Current uncertainty over active (non-contradicted) hypotheses is measured in bits:
$$H(W) = -\sum_{i: w_i > 0} w_i \log_2 w_i$$

Each candidate experiment $E$ specifies a deterministic `ObservableCheck` (`exit_zero`, `exit_nonzero`, `stdout_contains`, `stdout_not_contains`, `stderr_contains`, `stdout_regex`) and predicted match likelihoods $p_i = P(O = \text{match} \mid H_i) \in [0, 1]$ (defaulting to neutral $0.5$ for any unmentioned hypothesis such as $H_{\text{UNK}}$).

Marginal outcome probabilities:
$$P(\text{match}) = \sum_i w_i p_i, \quad P(\text{mismatch}) = \sum_i w_i (1 - p_i)$$

Posterior weights under outcome $o \in \{\text{match}, \text{mismatch}\}$:
$$w_i^{(o)} = \frac{w_i P(O = o \mid H_i)}{P(O = o)}$$

Expected Remaining Entropy, Information Gain, and Cost-Adjusted Score:
$$\mathbb{E}[H(W \mid O)] = \sum_{o \in \{\text{match}, \text{mismatch}\}} P(O = o) H(W^{(o)})$$
$$\text{EIG}(E) = \max\!\big(0,\; H(W) - \mathbb{E}[H(W \mid O)]\big)$$
$$\text{Score}(E) = \frac{\text{EIG}(E)}{\max(\text{Cost}(E),\; 0.05)}$$

Deterministic tie-breaking sorts candidates by:
`(-round(Score, 9), -round(EIG, 9), round(Cost, 9), experiment.id)`.

### 3.3 Deterministic Evidence Updates &Bounded Revision
1. **No Hallucinated Outcomes**: `evaluate_observable_check` inspects the actual `ToolResult` (`exit_status`, `stdout`, `stderr`). Timeouts (`exit_status == 124`) or execution crashes yield `None` (`inconclusive`), leaving weights unchanged.
2. **Multiplicative Weight Update**: Given observed outcome $o$, likelihood $L_i = p_i$ (if match) or $1 - p_i$ (if mismatch):
   - $L_i \ge 0.65 \implies$ `supporting` observation
   - $L_i \le 0.35 \implies$ `contradicting` observation
   - $0.35 < L_i < 0.65 \implies$ `inconclusive` observation
   Weights update via $w_i' \propto w_i \cdot \max(L_i, 0.05)$ and renormalize.
3. **Evidence-Grounded Status Transitions**:
   - A hypothesis transitions to `Contradicted` only when recorded contradicting evidence exists without offsetting support (never merely because an LLM asserts it is wrong).
   - A concrete hypothesis transitions to `Supported` when it has recorded supporting evidence, no unresolved stronger contradiction, $w_i \ge 0.45$, and a lead margin $\ge 0.12$ over runner-up hypotheses.
   - If all concrete hypotheses ($H_1..H_3$) are contradicted or $H_{\text{UNK}}$ dominates, the controller allows **at most 1 bounded hypothesis-revision round** (`revision_round = 1`) before reporting `inconclusive`.

---

## 4. Dataset Construction & Evaluator Isolation (20 Cases)

> **Engineering Split Disclaimer**: Separating `development` (5 cases) and `heldout` (15 cases) prevents tuning HypoCode's reasoning engine against held-out test cases during engineering. Because Dataset B draws from public open-source repositories (`soarsmu/bugsinpy`), this split does **not** guarantee a pretrained LLM never encountered those repositories during pretraining.

### 4.1 Dataset A — 15 Controlled Seeded Multi-File Bugs
Three multi-module Python bugs per category, each engineered with multiple plausible subsystems so diagnosis requires genuine discrimination:

| Category | Development Split (5) | Held-Out Split (10) |
| :--- | :--- | :--- |
| **1. Caching & State Management** | `cache-001` (tenant trait cache key collision) | `cache-002`, `cache-003` |
| **2. Data Parsing & Transformation** | `parse-001` (RFC-4180 CSV backslash/quote lexer) | `parse-002`, `parse-003` |
| **3. Boundary Conditions & Logic** | `logic-001` (progressive billing bracket overcount) | `logic-002`, `logic-003` |
| **4. Configuration & Error Handling** | `config-001` (falsy env override truthiness filter) | `config-002`, `config-003` |
| **5. Multi-File Integration** | `integ-001` (swapped promo discount/subtotal tuple) | `integ-002`, `integ-003` |

### 4.2 Dataset B — 5 Real-World Python Bugs (`soarsmu/bugsinpy`)
All 5 real-world bugs reside in `heldout`, pinned to exact buggy and fixed Git commits, and verified on host Python 3.13.7 (`datasets/manifests/preparation_report.json`):

| Case ID | BugsInPy Source | Repository | Buggy Commit | Fixed Commit | Status on Python 3.13.7 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `real-001` | `PySnooper #3` | `cool-RR/PySnooper` | `6e3d797be3fa...` | `15555ed76000...` | **Prepared & Verified** |
| `real-002` | `cookiecutter #3` | `cookiecutter/cookiecutter` | `5c282f020a8d...` | `7129d4742067...` | **Prepared & Verified** *(replaced `tqdm #1` which required legacy `nose`)* |
| `real-003` | `cookiecutter #2` | `cookiecutter/cookiecutter` | `d7e7b28811e4...` | `90434ff4ea44...` | **Prepared & Verified** |
| `real-004` | `youtube-dl #1` | `ytdl-org/youtube-dl` | `99036a129808...` | `1cc47c667419...` | **Prepared & Verified** |
| `real-005` | `youtube-dl #2` | `ytdl-org/youtube-dl` | `84f085d4bdb6...` | `9d6ac71c27b1...` | **Prepared & Verified** *(replaced `thefuck #1` which required removed stdlib `imp`)* |

### 4.3 Clean-Room Evaluator Isolation
- Public repositories (`datasets/<split>/<case_id>/repo/`) contain **only** buggy source modules and visible reproduction tests.
- Reference patches, root-cause ground-truth metadata, and independent regression suites reside exclusively in `datasets/.evaluator_vault/<split>/<case_id>/`.
- During evaluation, `verify_case_independently` copies the pristine buggy repo into a separate temporary clean-room directory, rejects any patch touching test files, applies `final.patch`, injects `hidden_tests/`, runs both visible and hidden test suites with network blocked (`sitecustomize.py` socket guard / optional `docker --network none`) and host credentials stripped, and redacts hidden test source lines from returned output.

---

## 5. Evaluation Metrics

All 12 required metrics are recorded per run (`results.json`, `results.csv`) and aggregated per strategy (`metrics.json`, `comparison.md`, `report.html`) with explicit numerators and denominators:

1. **Independently Verified Repair Success Rate** (`verified_fixed / eligible_runs`) — *Primary Metric*
2. **Root-Cause Localization Accuracy** (`root_cause_localized / eligible_runs`)
3. **Number of Experiments Executed**
4. **Number of Tool Calls**
5. **Number of Model Calls**
6. **Number of Source-Code Edits** — *Secondary Objective*
7. **Time to Supported Root-Cause Identification (s)**
8. **Total Execution Time (s)**
9. **Input & Output Tokens** (`null` when unavailable; never fabricated)
10. **Regression Failures**
11. **Inconclusive Rate** (`inconclusive / eligible_runs`)
12. **Infrastructure Failures & Blocked Cases** (reported separately from debugging failures)

### 5.1 Sustainable AI & Total-Resource Efficiency Accounting (`Goal D`)
To evaluate alignment with *Artificial Intelligence for Sustainable Innovation* without cherry-picking successful runs, `StrategyAggregateMetrics` (`src/hypocode/evaluation/metrics.py`) additionally computes **total-resource metrics across ALL attempted runs** (summing tokens, wall-clock seconds, model calls, and unverified edits across failed, inconclusive, and infrastructure-error runs alike):
- **Total Tokens Across All Runs (`total_tokens_all_runs`)** & **Tokens per Verified Repair (`total_tokens_all_runs / verified_fixes`)**
- **Total Wall-Clock Time (`total_duration_all_runs_seconds`)** & **Seconds per Verified Repair (`total_duration_all_runs_seconds / verified_fixes`)**
- **Model Calls per Verified Repair (`total_model_calls_all_runs / verified_fixes`)**
- **Wasted Unverified Source Edits (`wasted_source_edits_unverified`)** — production file mutations executed in runs that failed independent verification.

> **Sustainability Measurement Boundary**: Token counts, model invocations, execution time, and local consumer-GPU (`6 GB VRAM`) viability are direct, reproducible software measurements. Because physical joules and grid carbon intensity depend on hardware P-states and regional power mix not instrumented here, HypoCode **never** fabricates or extrapolates kWh or $\text{CO}_2\text{e}$ figures from token counts.

---

## 6. Recorded Benchmark Results (Scripted Smoke + Live Ollama Models)

### 6.1 Infrastructure Smoke Benchmark (`artifacts/benchmarks/smoke_dev_v1/`)
Executed via `hypocode benchmark --split development --strategies all --benchmark-id smoke_dev_v1` using `ScriptedProvider` (`is_scripted_smoke_benchmark = true`). **Note: Validates end-to-end execution, EIG selection mechanics, probe hygiene, and clean-room verification only; not a live language-model capability claim.**

| Strategy | Eligible Runs | Verified Repair Rate | Localization Rate | Mean Experiments | Mean Tool Calls | Mean Model Calls | Mean Edits | Blocked / Infra |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `conventional` | 5 | 100.0% (5/5) | 100.0% (5/5) | 0.00 | 9.00 | 4.00 | 1.00 | 0 / 0 |
| `hypothesis` | 5 | 100.0% (5/5) | 100.0% (5/5) | 2.00 | 14.00 | 5.00 | 1.00 | 0 / 0 |
| `hypocode` | 5 | 100.0% (5/5) | 100.0% (5/5) | **1.00** | 12.40 | 3.00 | 1.00 | 0 / 0 |

### 6.2 Live Local Model Evaluation — `ollama / gemma4:e4b` (`is_scripted_smoke_benchmark = false`)

#### A. Full 5-Case Development Suite (`artifacts/benchmarks/live_dev_gemma4/`)
All 5 development cases (`cache-001`, `parse-001`, `logic-001`, `config-001`, `integ-001`) executed live against local `ollama / gemma4:e4b` (`temperature=0.0, num_predict=1024` prior to `repeat_penalty` hardening, demonstrating explicit separation of Ollama HTTP 500 / JSON-truncation `infrastructure_error` runs from eligible debugging outcomes):

| Strategy | Total | Eligible | Infra Err | Verified Repair Rate | Localization Rate | Mean Exps | Mean Tools | Mean Model Calls | Mean Duration | Tokens (In / Out) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `conventional` | 5 | 0 | 5 | N/A (0/0) | N/A (0/0) | null | null | null | null | null / null |
| `hypothesis` | 5 | 4 | 1 | 25.0% (1/4) | 25.0% (1/4) | 1.00 | 9.50 | 9.00 | 404.56s | 67,801 / 28,148 |
| `hypocode` | 5 | 4 | 1 | **50.0% (2/4)** | **50.0% (2/4)** | 1.50 | 12.25 | **5.00** | **203.95s** | **41,143 / 14,124** |

- `hypocode` verified both `cache-001` (`caching_state`) and `logic-001` (`boundary_logic`) against hidden clean-room regression suites while cutting mean duration in half (`203.95s` vs `404.56s`) and reducing total tokens by ~42% relative to `hypothesis`.

#### B. Controlled Zero-Infra-Error 3-Strategy Comparison (`artifacts/benchmarks/live_gemma4_cache001/`)
After adding `num_predict=2048, repeat_penalty=1.1` in `OllamaProvider`, all 3 strategies completed cleanly (`0` blocked, `0` infrastructure errors) on `cache-001` with `ollama / gemma4:e4b`:

| Strategy | Eligible | Infra Err | Verified Repair | Localized | Exps | Tool Calls | Model Calls | Edits | TTRC | Duration | Tokens (In / Out) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `conventional` | 1 | 0 | 0.0% (0/1) | 100.0% (1/1) | 0.00 | 22.00 | 20.00 | 0.00 | null | 433.12s | 57,101 / 5,250 |
| `hypothesis` | 1 | 0 | 0.0% (0/1) | 100.0% (1/1) | 1.00 | 16.00 | 5.00 | 2.00 | 101.25s | 247.35s | 9,936 / 2,582 |
| `hypocode` | 1 | 0 | **100.0% (1/1)** | **100.0% (1/1)** | 1.00 | **13.00** | **3.00** | **1.00** | **78.91s** | **135.90s** | **6,852 / 1,110** |

#### C. Small-Model Negative Result Disclosure — `ollama / qwen2.5-coder:3b` (`artifacts/benchmarks/live_qwen25coder_cache001/`)
On the smaller 3B-parameter `qwen2.5-coder:3b` model (`0` infrastructure errors across all 3 strategies), structured strategies reduced input token consumption by **83%** (`8,519` vs `51,666` for `conventional`), but all three strategies recorded `0/1` verified repair due to patch synthesis inaccuracy (`old_text` mismatch / incomplete edit)—disclosed honestly per Section 11.

### 6.3 Cycle 1 & Cycle 2 Frozen Multi-Strategy Live Evaluation (`85` New Live Runs Across `qwen2.5-coder:7b` & `gemma4:e4b`)

Executed on a consumer laptop (`NVIDIA GeForce RTX 3060 Laptop GPU 6 GB VRAM`, `16.37 GB RAM`) using adaptive hybrid GPU/RAM layer allocation (`OllamaProvider._LEARNED_MODEL_OPTIONS`), reducing `infrastructure_error` incidence from `46.7%` (`7/15` in `live_dev_gemma4`) to **`1.18%` (`1/85` across all 6 suites below)**. All 85 run directories, negative results, and raw evidence artifacts are retained on disk.

| Benchmark Suite | Split & Cases | Model | Runs | `conventional` Verified | `hypothesis` Verified | **`hypocode` Verified** | Tokens / Verified Fix (`conv` / `hyp` / **`hypocode`**) | Wasted Edits (`conv` / `hyp` / **`hypocode`**) |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `frozen_dev_qwen7b_r2` | `development` (`5` cases, `repeats=2`) | `qwen2.5-coder:7b` | `30` (`0` infra) | `0.0%` (`0/10`) | `30.0%` (`3/10`) | **`60.0%` (`6/10`, `4/5` cases)** | `N/A` (`189,450` tok) / `34,516` / **`13,606`** | `4` / `4` / **`0`** |
| `frozen_realworld_bugsinpy_qwen7b` | `heldout` `BugsInPy` (`real-001..005`, `repeats=1`) | `qwen2.5-coder:7b` | `15` (`0` infra) | **`40.0%` (`2/5`, `real-001,002`)** | `20.0%` (`1/5`, `real-001`) | `20.0%` (`1/5`, `real-001`) | `100,856` / `111,010` / **`90,343`** | `4` / `3` / **`1`** |
| `frozen_heldout_seeded_qwen7b` | `heldout` seeded (`cache-002..integ-002`, `repeats=1`) | `qwen2.5-coder:7b` | `15` (`0` infra) | `0.0%` (`0/5`, `40%` loc) | `0.0%` (`0/5`, `60%` loc) | `0.0%` (`0/5`, **`60%` loc**) | `N/A` (`217,330` tok) / `N/A` (`86,932`) / `N/A` (**`78,348`**) | `3` / **`2`** / **`2`** |
| `frozen_heldout_gemma4` | `heldout` mixed (`4` seeded + `real-001,004`, `repeats=1`) | `gemma4:e4b` | `18` (`1` infra) | `16.7%` (`1/6` all; `1/5` elig) | `16.7%` (`1/6`, `real-001`) | **`33.3%` (`2/6`, `integ-002` + `real-001`)** | `125,574` / `206,830` / **`73,932`** | **`0`** / `4` / `3` |
| `cycle2_info_matched_ablation_qwen7b` | `development` (`cache-001, config-001, integ-001`, `repeats=1`) | `qwen2.5-coder:7b` | `6` (`0` infra) | — | `33.3%` (`1/3`, `3.33` exps) | **`100.0%` (`3/3`, `1.67` exps)** | — / `34,666` / **`7,546`** | — / `2` / **`0`** |
| `cycle2_b1_click_abort_verify` | `heldout` (`real-002` Click abort safety check) | `qwen2.5-coder:7b` | `1` (`0` infra) | — | — | `0/1` (`inconclusive`, **`0` false refutations**) | — | **`0`** |

**Methodological Qualifications & Regime Findings**:
1. **When EIG Debugging Wins**: On multi-module bugs with competing candidate subsystems (`development` suite and unseen `integ-002` + `PySnooper #3` `real-001` on `gemma4:e4b`), `hypocode` doubles verified repair rate over `hypothesis` (`60%` vs `30%`; `33.3%` vs `16.7%`; `3/3` vs `1/3`) while cutting tokens per verified fix by **`1.70x–4.59x`**.
2. **When Direct Editing Wins (`real-002`)**: When the bug report already names the exact faulty function (`cookiecutter.prompt.read_user_choice`), 7B `conventional` repaired `2/5` `BugsInPy` bugs (`127.8s`/fix) vs `1/5` (`431.7s`/fix) for `hypocode`, because non-interactive standalone probes calling `click.prompt` raise `click.exceptions.Abort` unless mocked (`cycle2_b1_click_abort_verify` confirms Cycle 2 classifies these safely as `inconclusive_execution_error` rather than false refutations).
3. **Open Diagnostic Validity Boundaries**: Clean-room repair verification is strictly independent, and Cycle 3 added 4-state `ExperimentValidity` (`execution_failed`, `non_diagnostic`, `insufficient_evidence`, `valid_evidence`) backed by runtime `sys.setprofile` function tracing and 17 adversarial AST/runtime checks (`tests/test_probe_validity.py`), though general semantic/counterfactual equivalence checking remains heuristic.

### 6.4 Cycle 3 Unseen Generalization, Snapshot-Forked Selector Study & Direct GPU Energy Telemetry (`107` Additional Live Runs)

1. **Fresh Blind Unseen Evaluation (`24`-Case Catalog: `real-006..009` + `cache-003..integ-003`)**:
   - `c3_frozen_unseen_realworld_qwen7b` (`real-006..009`, `12` runs + `4` at `480s`): `0` infra errors; `0/4` verified repairs across all 3 strategies on 7B Q4 (`50%–75%` localization by `hypocode`).
   - `c3_frozen_unseen_seeded_qwen7b` (`cache-003..integ-003`, `15` runs): `0` infra errors, `0/5` repairs on 7B; on `integ-003`, `conventional` passed visible tests with a wrong symptom patch that failed clean-room verification (`2` hidden failures), while `hypocode` localized `metricpipe/aggregator.py` (`0.85`).
   - `c3_frozen_unseen_gemma4` (`real-006..008, config-003, integ-003`, `15` runs on `gemma4:e4b`): **`hypocode` achieved `1/4` eligible (`1/5` all attempts, solving unseen `config-003`) vs `0/5` for `hypothesis` and `0/5` for `conventional`**, while reducing total tokens by **`45.0%` vs `conventional`** (`90,063` vs `163,828`) and **`62.7%` vs `hypothesis`** (`241,471`).
   - **Distinct Open-Source `BugsInPy` Defects Verified Fixed**: `2` (`PySnooper #3` `real-001` and `cookiecutter #3` `real-002` in `exp_c3_reg_bugsinpy_v2/v3_qwen7b`).
2. **Controlled Snapshot-Forked Selector Study (`c3_selector_isolation_qwen7b`, `30` runs across `5` cases)**:
   Forking from identical `(hypotheses, candidate_experiments)` snapshots on `qwen2.5-coder:7b`: `hypocode_eig_cost` (`3/5 = 60%`, `25,403` tok/fix), `eig_only` (`3/5 = 60%`, `20,519` tok/fix), and full-information `llm_selector` (`3/5 = 60%`, `28,102` tok/fix) tied on repair rate while outperforming `cheapest_first` (`2/5 = 40%`, `48,242` tok/fix) and `random` (`2/10 = 20%`, `120,516` tok/fix). Because all 13 initial candidate probes had uniform estimated cost (`0.35`), cost-normalization value over `eig_only` requires mixed-tool candidate sets.
3. **Direct Hardware GPU Energy Telemetry (`c3_accessibility_gpu_energy`, `18` runs sampled at `0.5s` via `nvidia-smi` on RTX 3060 6 GB)**:
   - `qwen2.5-coder:3b` (`2,369 MiB` VRAM): `0/3` (`0%`) fixes for both strategies (`6.4 kJ` vs `30.9 kJ` — below probe-synthesis capability floor).
   - `qwen2.5-coder:7b` (`4,251 MiB` VRAM): `1/3` (`33%`) fixes for both; `hypocode` used **`60.3%` fewer total tokens** (`41,642` vs `104,783`), **but `+56.9%` more discrete GPU energy** (`18,907 J` vs `12,048 J`) because autoregressive output generation draws higher GPU watts per token than prompt prefill.
   - `gemma4:e4b` (`4,365 MiB` hybrid VRAM): `3/3` (`100%`) fixes for both (`15,830 J` vs `9,944 J` discrete GPU energy; CPU/DRAM watts excluded).

### 6.5 Cycle 4 Product-Role Discovery, Local `Agentless-Style` Control & Blind Unseen `tqdm`/`cookiecutter` Evaluation (`132` Additional Live Runs)

1. **6-Arm Budget-Matched Product-Role Tournament (`72` runs across `qwen2.5-coder:7b` & `gemma4:e4b`, raw `power_samples.csv` persisted)**:
   - **Monolithic `H1` (`hypocode_standalone`) Rejected as Universal Default**: On `gemma4:e4b`, `hypocode_standalone` solved `1/6` (`16.7%`, `64,452 J/fix`) vs `3/6` (`50.0%`) for `conventional`, local `Agentless-style`, and `hypocode_escalated`.
   - **`H3` Diagnostic Intelligence Layer (`hypocode_to_agentless_h3`) Wins on 7B Local Models**: Within the identical `16`-call / `32`-tool / `240s` cap on `qwen2.5-coder:7b`, prepending a bounded 2-probe HypoCode pass doubled local `Agentless-style` verified fixes (`2/6 = 33.3%` vs `1/6 = 16.7%`) with the lowest Tokens/Fix (`29,233`) and **`-10.0%` lower GPU Joules/Fix (`15,076 J` vs `16,753 J`)**.
   - **Triggered Scientific Escalation (`hypocode_escalated`) Wins Precision & Localization on `gemma4:e4b`**: Runs a 1-attempt fast pass first and escalates to HypoCode scientific investigation only when Stage 1 fails to produce a visible-test-passing patch—achieving `3/6` (`50.0%`) fixes, `75%` patch precision (vs `60%`), `83.3%` exact file/function hit (vs `66.7%`), and **`-43.1%` lower GPU Joules/Fix than `conventional` (`12,865 J` vs `22,614 J`)**, while candidly disclosing that standalone `Agentless-style` remains lowest-energy (`4,226 J/fix` on Gemma4 main; `14,558 J/fix` vs `35,980 J/fix` across the 20-run 4-arm intersection) when probe-backed diagnosis is not needed.
2. **Blind Unseen Open-Source Generalization (`28`-Case Catalog: `real-010..013` across `tqdm #2, #5, #9` & `cookiecutter #1`, `32` runs)**:
   - On `qwen2.5-coder:7b`, all 4 arms scored `0/4` repairs, **but `hypocode_escalated` achieved `100%` (`4/4`) exact function localization vs `25%` (`1/4`) for `conventional` & `hypocode_standalone` at `-31.6%` lower GPU Joules than `conventional` (`37.5 kJ` vs `54.8 kJ`)**.
   - On `gemma4:e4b`, **`hypocode_escalated` repaired blind unseen `real-013` (`cookiecutter #1` UTF-8 context decoding)** after Stage 1 failed visible tests (`1/4` vs `0/4` `hypocode_standalone`, tying `1/4` `conventional` & `Agentless-style`, with `100%` [`4/4`] exact function hit and `2x` patch precision [`50%` vs `25%`] over `Agentless-style`) — establishing **3 distinct verified open-source `BugsInPy` repairs (`PySnooper #3`, `cookiecutter #3`, `cookiecutter #1`)**.
3. **Heterogeneous-Cost Selection (`c4_heterogeneous_cost_selectors`, `28` runs across `4` cases)**:
   - `linear_eig_cost` (`2/4`, `6.55` cost units/fix, `8,903` tok/fix) avoided `eig_only`'s expensive-suite trap (`1/4`, `19.20` cost units/fix, `24,663` tok/fix); `damped_eig_cost` (`8,910` tok/fix) offered zero improvement over simple `EIG / Cost`, while `cheapest_first` scored `3/4` (`7,139` tok/fix) on the pre-curated snapshot.

### 6.6 Cycle 5 Consolidation: Counterfactual Probe Sweeps, Pinned External `mini-swe-agent` (`04d809ce`), `32`-Case `5`-Repo Catalog & Multi-Trial `repeats=3` (`177` Additional Live Runs)

1. **Dynamic Counterfactual Probe Validation (`EXP-C5-ADV-R1..R3`, `79` Unseen Red-Team Probes)**:
   - Blind red-team rounds proved static AST rules alone had `14/20` (`70%`) and `12/15` (`80%`) unseen FSR. Adding in-memory `_run_counterfactual_sweeps` reduced exposed R1+R2 recheck to **`0/35` (`0%`) FSR / `0/22` (`0%`) FRR** and achieved **`1/12` (`8.3%`) FSR / `2/10` (`20%`) FRR** on a frozen blind Round-3 holdout.
2. **Post-Snapshot LLM-Generated Candidate & Validity-Pruning Study (`c5_natural_selector_study_qwen7b`, `25` runs)**:
   - Pre-execution static validity pruning + `EIG/Cost` (`validity_gated_eig_cost`) achieved **`4/5` (`80.0%`) verified fixes at `8,038` post-fork tok/fix and `2,875 J/fix`**, doubling unpruned `eig_per_empirical_sec`, `eig_only`, and `cheapest_first` (`2/5 = 40.0%`) and quadrupling `llm_selector` (`1/5 = 20.0%`, `18,993 J/fix`) *(conditional post-snapshot `N=5` comparison; shared capture overhead excluded)*.
3. **Fresh Blind Open-Source `BugsInPy` (`real-014..017` across `psf/black`, `youtube-dl`, `tqdm`; `60` runs) & Multi-Trial `repeats=3` (`c5_frozen_multitrial_qwen7b_r3`, `60` runs)**:
   - **4th Distinct Verified `BugsInPy` Repair (`real-017` `tqdm #4` across 3rd repaired OSS repo)** on Qwen7B (`1/4` for `hypocode_escalated`, `hypocode_to_agentless_h3`, and `agentless_direct_retry` vs `0/4` external `mini-swe-agent`).
   - On Gemma4 (`repeats=2`), `hypocode_to_minisweagent_h3` increased pinned upstream `mini-swe-agent`'s symmetric downstream patched-file accuracy **4.0x (`12.5%` [`1/8`] -> `50.0%` [`4/8`])**.
   - On 3-repeat Qwen7B (`60` runs, `0` overruns `>5s`), `hypocode_escalated` achieved **`8/12` (`66.7% ± 14.4%`, `2,515 J/fix`)** vs **`0/12` (`0.0%`, `61,846 J`)** for external `mini-swe-agent` and **`4/12` (`33.3% ± 14.4%`, `13,639 J/fix`)** for always-on `H3`, while zero-probe `agentless_direct_retry` achieved **`9/12` (`75.0% ± 0.0%`, `2,193 J/fix`)** on directly localizable stack traces.

### 6.7 Reproducible Command for Full Held-Out Evaluation (University Team)
```powershell
# Using local Ollama:
$env:HYPOCODE_MODEL_TIMEOUT = "240"
$env:HYPOCODE_MAX_WALL_CLOCK_SECONDS = "480"
hypocode --provider ollama --model gemma4:e4b benchmark --split heldout --strategies all --repeats 3 --benchmark-id heldout_eval_gemma4

# Or using an OpenAI-compatible commercial/frontier endpoint:
$env:HYPOCODE_PROVIDER = "openai_compatible"
$env:HYPOCODE_OPENAI_BASE_URL = "https://api.openai.com/v1"
$env:HYPOCODE_OPENAI_API_KEY = "<YOUR_AUTHORIZED_API_KEY>"
$env:HYPOCODE_MODEL = "<MODEL_NAME>"
hypocode benchmark --split heldout --strategies all --repeats 3 --benchmark-id heldout_eval_frontier
```
