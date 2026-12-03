# HypoCode Experimental Methodology & Evaluation Design

## 1. Research Objective & Core Hypothesis

Conventional LLM coding agents frequently enter an unstructured *inspect → edit → run tests* loop, mutating source files before falsifying plausible alternative explanations. **HypoCode** investigates two separable research questions:

1. **Effect of Structured Hypothesis Testing (Strategy B vs. Strategy A)**: Does maintaining an explicit set of competing hypotheses (including an explicit unknown-cause hypothesis `H_UNK`) and updating statuses strictly from deterministic execution evidence improve root-cause localization and reduce unnecessary source edits compared with an unstructured loop?
2. **Effect of Algorithmic Experiment Selection (Strategy C vs. Strategy B)**: Holding hypotheses, candidate experiments, workspace tools, and model identical, does selecting diagnostic experiments via **Expected Information Gain per unit Estimated Cost** (`EIG / Cost`) converge to supported root causes in fewer experiments and lower execution cost than unguided LLM selection?

We do **not** assume HypoCode outperforms baselines on every bug class; the benchmark harness records negative, inconclusive, blocked, and infrastructure-error outcomes honestly without post-hoc filtering.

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

### 6.3 Reproducible Command for Full Held-Out Evaluation (University Team)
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
