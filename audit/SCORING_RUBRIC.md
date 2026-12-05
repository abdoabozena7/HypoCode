# HypoCode Hackathon Readiness Scoring Rubric (`v1.0`)

- **Competition**: Arab Open University (AOU) AI Summit 2026 Hackathon
- **Track**: Agentic AI & Autonomous Intelligent Systems
- **Summit Theme**: Artificial Intelligence for Sustainable Innovation
- **Official Source**: <https://www.arabou.edu.kw/AI-summit-2026/hackathon.html> and <https://www.arabou.edu.kw/AI-summit-2026/index.html>
- **Rubric Lock Policy**: Locked prior to Cycle 0 ([BASELINE_AUDIT.md](./BASELINE_AUDIT.md)) scoring on `2026-12-04`. Subcriteria weights and anchor thresholds must remain unchanged across subsequent audit cycles unless an explicit rubric revision is justified and all historical snapshots in [READINESS_HISTORY.md](./READINESS_HISTORY.md) are rescored.

> **Disclaimer**: Scores produced under this rubric are **internal evidence-backed engineering readiness estimates**, not official judging scores or probabilities of winning. Administrative eligibility is tracked separately in [SUBMISSION_READINESS.md](./SUBMISSION_READINESS.md) and never folded into the 100-point technical score.

---

## 1. Official vs. Internal Evaluation Structure

### 1.1 What the Official Website Publishes Verbatim
The official hackathon webpage publishes seven judging criteria and exact percentage weights totaling **100 points**, without subcriterion prose:

| Official Criterion | Official Weight | Maximum Points |
| :--- | :---: | :---: |
| **Innovation** | 20% | **20.0** |
| **Technical Excellence** | 20% | **20.0** |
| **AI Methodology** | 20% | **20.0** |
| **Real-world Impact** | 15% | **15.0** |
| **Scalability** | 10% | **10.0** |
| **User Experience** | 10% | **10.0** |
| **Presentation** | 5% | **5.0** |
| **Total** | **100%** | **100.0** |

Official track and theme expectations published on the competition pages:
- **Track (`Agentic AI & Autonomous Intelligent Systems`)**: *"Intelligent AI agents capable of autonomous decision-making, reasoning, planning, tool utilization, and collaboration to solve complex real-world problems."*
- **Theme (`Artificial Intelligence for Sustainable Innovation`)**: Practical AI solutions addressing real-world challenges with sustainable, responsible, and explainable innovation.
- **Application Deliverables (`10 December 2026`)**: Working demo video ($\le 5$ minutes, *"showing your working project, not just the idea"*), working **Demo link**, project proposal on official form template, faculty endorsement letter, optional GitHub link.

### 1.2 Internal Measurable Subcriteria Rules
1. **Evidence Gate**: Unverified claims earn **0 points** above what executed code, persisted logs, and reproducible tests establish.
2. **Scripted vs. Live Segregation**: Deterministic `ScriptedProvider` runs (`is_scripted=True`) count **only** toward software plumbing/isolation subcriteria (`T1`, `T2`), **never** toward empirical AI performance, innovation proof, or real-world impact (`I3`, `M4`, `R2`).
3. **No Double-Counting**: Each subcriterion measures a distinct capability dimension. In [GOAL_BACKLOG.md](./GOAL_BACKLOG.md), every improvement goal maps to an exclusive subset of subcriteria.
4. **Half-Point Granularity**: Subcriteria are scored in `0.5`-point increments against anchored thresholds below.

---

## 2. Subcriterion Definitions & Scoring Anchors

### Criterion 1: Innovation (20.0 Points)
Maps primarily to Competitive Objectives **G1 (Demonstrable Innovation)** and **G5 (Measurable Competitive Advantage)**.

| ID | Subcriterion | Max | `0.0–1.5` (Weak) | `2.0–3.5` (Moderate / Partial) | `4.0–5.0` (Strong / Judge-Proof) |
| :--- | :--- | :---: | :--- | :--- | :--- |
| **`I1`** | **Identifiable Technical Contribution** | `5.0` | Generic LLM wrapper or prompt template around file edits. | Clear algorithmic mechanism implemented in code (e.g., multi-hypothesis + `H_UNK` belief state, cost-normalized EIG selection, deterministic execution checks). | Mechanism is mathematically and architecturally sound end-to-end, handling edge cases without degenerating into heuristics. |
| **`I2`** | **Literature & Baseline Differentiation** | `5.0` | Claims novelty without baseline or prior-work comparison. | Includes internal ablation baselines (`conventional`, `hypothesis`) OR qualitative literature comparison, but misses key prior art (e.g., AutoSD, RepairAgent, ChatDBG, SWE-agent). | Rigorous, honest differentiation separating established ideas (Zeller/AutoSD scientific loop, RepairAgent FSM, BED-LLM) from HypoCode's exact contributions + fair baseline comparisons. |
| **`I3`** | **Empirical Proof of Advantage** | `5.0` | Only toy/scripted smoke demos or anecdotal single run ($n=1$). | Live-model evidence on small dev split ($n \le 5$) showing directional gains on tokens/duration/fixes, but limited sample size or baseline infra confounders. | Statistically meaningful multi-case, multi-repeat live benchmark across dev + held-out splits demonstrating where HypoCode wins, ties, and loses. |
| **`I4`** | **Depth of Diagnostic Synthesis** | `5.0` | Static predetermined tool sequence disguised as experiments. | Dynamic synthesis of isolated executable probes (`.hypocode_probes/`) with automatic rollback, though cost/prediction parameters rely on raw single-shot LLM estimates. | Falsifiable discriminative probes with grounded execution costs, validated probe execution checks, and adaptive multi-hypothesis discrimination. |

---

### Criterion 2: Technical Excellence (20.0 Points)
Maps primarily to Competitive Objective **G4 (Technical Reliability)**.

| ID | Subcriterion | Max | `0.0–1.5` (Weak) | `2.0–3.5` (Moderate / Partial) | `4.0–5.0` (Strong / Judge-Proof) |
| :--- | :--- | :---: | :--- | :--- | :--- |
| **`T1`** | **Architecture, Contracts & Modularity** | `5.0` | Monolithic scripts, untyped dicts, mutable global state. | Modular package with typed contracts, Git workspace snapshotting, and artifact persistence, with minor coupling gaps. | Strict Pydantic v2 contracts, 11-state FSM separation, atomic `apply_patch` disk + `git diff` verification, untruncated `RawEvidenceArtifact` audit trail. |
| **`T2`** | **Security, Sandboxing & Anti-Tampering** | `5.0` | Unrestricted `shell=True`, host repo mutation, or agent can edit tests / read ground truth. | Disposable workspaces and path guards implemented, with partial OS/network edge cases. | `shell=False`, credential stripping, symlink/junction/vault containment, Python/Docker network blocking, and pre/post + clean-room test-tampering rejection verified green across OS targets. |
| **`T3`** | **Execution Reliability & Recovery** | `5.0` | Frequent crashes on LLM formatting glitches, whitespace mismatches, or large files. | Typed error capture (`infrastructure_error`), basic timeout tree cleanup, but brittle exact `old_text` matching, no JSON self-repair, or severe file truncation. | Resilient to malformed JSON, whitespace/line-anchor drift in `apply_patch`, crashed diagnostic probes, and large source files ($>50$ KB), with low `infrastructure_error` rate ($<5\%$). |
| **`T4`** | **Verification Rigor & Reproducibility** | `5.0` | Sparse unit tests; relies on LLM self-reported success. | Comprehensive unit/integration test suite + clean-room verifier prepared, but held-out / real-world suites lack live execution verification or multi-trial stability checks. | All automated tests passing (`100%`), clean-room hidden test verification proven on both seeded and real-world BugsInPy bugs across repeated live trials (`repeats >= 3`). |

---

### Criterion 3: AI Methodology (20.0 Points)
Maps primarily to Competitive Objectives **G2 (Genuine Agentic Intelligence)** and **G3 (Scientifically Credible Debugging)**.

| ID | Subcriterion | Max | `0.0–1.5` (Weak) | `2.0–3.5` (Moderate / Partial) | `4.0–5.0` (Strong / Judge-Proof) |
| :--- | :--- | :---: | :--- | :--- | :--- |
| **`M1`** | **Genuine Agentic Autonomy** | `5.0` | Fixed linear prompt chain with no state-dependent branching. | Autonomous hypothesis/probe/patch generation and bounded revision, constrained by rigid top-of-file preloading before exploration. | Goal-directed exploration, adaptive codebase localization before/during hypothesizing, evidence-driven branching, and graceful stopping under uncertainty. |
| **`M2`** | **Soundness of EIG & Belief Updating** | `5.0` | Fabricated confidence numbers or LLM subjectively declares victory. | Exact entropy/EIG math and deterministic `ObservableCheck`, **but** vulnerable to LLM normative/buggy polarity inversion, probe crash misinterpretation, or premature 1-probe `Supported` jumps. | Polarity-consistent diagnostic checks, strict separation of probe runtime errors (`inconclusive`) from hypothesis refutations, grounded tool cost priors, and confirmatory support thresholds. |
| **`M3`** | **Epistemic Honesty & Calibration** | `5.0` | Presents heuristic scores as calibrated probabilities or mixes mock/live metrics. | Disclaims heuristic weights and tracks failures, with minor UI/report labeling inconsistencies. | Strict `is_scripted` segregation, `H_UNK` open-world placeholder, `null` for missing telemetry, `VISIBLE_TESTS_PASSED` vs `VERIFIED_FIXED`, and full negative-result disclosure. |
| **`M4`** | **Experimental Evaluation Methodology** | `5.0` | Cherry-picked examples, leaked test answers, or unlogged failures. | Pre-registered budgets, strict `.evaluator_vault` isolation, and 3-strategy harness, but tiny live sample size ($n \le 5$, `repeats=1`) and zero live held-out runs. | Held-out + real-world evaluation executed under frozen budgets with `repeats >= 3`, sample sizes & variance reported, and all failed/inconclusive trials retained. |

---

### Criterion 4: Real-world Impact (15.0 Points)
Maps primarily to Competitive Objectives **G6 (Real-World Impact)** and **G7 (Sustainable and Resource-Efficient Intelligence)**.

| ID | Subcriterion | Max | `0.0–1.5` (Weak) | `2.0–3.5` (Moderate / Partial) | `4.0–5.0` (Strong / Judge-Proof) |
| :--- | :--- | :---: | :--- | :--- | :--- |
| **`R1`** | **Problem Significance & Adoption Fit** | `5.0` | Contrived academic puzzle with unclear user persona. | Clear developer pain point (speculative AI edits breaking production code), basic local `--project` CLI support, but workflow integration story is thin. | Concrete target workflows (local debugging, CI failure triage, PR root-cause audit) with clear developer value proposition and realistic adoption path. |
| **`R2`** | **Demonstrated Real-World Utility** | `5.0` | Verified only on small synthetic/seeded repositories ($\le 6$ files). | At least 1 real open-source bug investigated/localized live, or strong seeded suite with prepared real-world repos awaiting live validation. | Multiple verified live root-cause diagnoses and clean-room repairs on real open-source repositories (`BugsInPy` / external Python projects) with quantified effort/edit reduction. |
| **`R3`** | **Sustainable & Accessible AI Alignment** | `5.0` | Ignores competition sustainability theme or makes unbacked carbon claims. | Raw token/call telemetry exists showing lower token usage, but lacks explicit sustainability analysis, overhead accounting, or local-model accessibility study. | Rigorous empirical cost-efficiency & compute-waste analysis (tokens, model calls, failed test runs avoided per verified fix, small local vs larger model trade-offs) without fabricated carbon numbers. |

---

### Criterion 5: Scalability (10.0 Points)
Maps primarily to Competitive Objective **G8 (Scalability and Generalization)**.

| ID | Subcriterion | Max | `0.0–1.0` (Weak) | `1.5–2.5` (Moderate / Partial) | `3.0–4.0` (Strong / Judge-Proof) |
| :--- | :--- | :---: | :--- | :--- | :--- |
| **`S1`** | **Codebase Size & Complexity Scaling** | `4.0` | Breaks or truncates blindly on repos $>40$ files or files $>8$ KB (`1.0`). | Handles medium repos ($\sim 80$ files, $\sim 15$ KB files) via search/symbol windowing, with documented degradation on very large repos (`2.0–2.5`). | Scales predictably to $800+$-file / $130+$-KB-file repositories (`youtube-dl`) via targeted traceback/symbol retrieval and line-windowed editing (`3.0–4.0`). |
| **`S2`** | **Model & Provider Generalization** | `3.0` | Hardcoded to one model/API (`0.5–1.0`). | Multi-provider support (`Ollama` + `OpenAICompatible`) implemented and tested on 2 local models, awaiting live frontier/cloud validation (`2.0`). | Verified live across $\ge 3$ distinct models spanning local open-weight and OpenAI-compatible endpoints with documented capability floors (`2.5–3.0`). |
| **`S3`** | **Operational Envelope & Throughput** | `3.0` | Undocumented limits; hangs on timeouts (`0.5–1.0`). | Bounded budgets (`InvestigationBudget`), Python `pytest`/`unittest` support, and documented CPU latency limits (`1.5–2.0`). | Clear complexity-vs-cost scaling curves, resumable/incremental benchmark execution, and containerized/CI-ready deployment (`2.5–3.0`). |

---

### Criterion 6: User Experience (10.0 Points)
Maps primarily to Competitive Objective **G9 (Understandable and Trustworthy User Experience)**.

| ID | Subcriterion | Max | `0.0–1.0` (Weak) | `1.5–2.5` (Moderate / Partial) | `3.0–4.0` (Strong / Judge-Proof) |
| :--- | :--- | :---: | :--- | :--- | :--- |
| **`U1`** | **Reasoning Visibility & Traceability** | `4.0` | Raw JSON logs or opaque chat stream (`0.5–1.5`). | Structured CLI tree + 7-tab TUI + HTML report linking hypotheses, EIG, evidence refs, and diffs (`2.5–3.0`). | Judge immediately grasps why an experiment was chosen over alternatives, what raw evidence proved/falsified each hypothesis, and why the final patch is trustworthy (`3.5–4.0`). |
| **`U2`** | **Interactive Polish & Live/Replay Fidelity** | `3.0` | Broken layout or misleading mode banners (`0.5–1.0`). | Functional TUI + Replay with responsive layout, marred by minor banner/stderr noise bugs (`QA-012` `[SCRIPTED PROVIDER]` banner on live replay) or CLI-only installation friction (`1.5–2.0`). | Zero misleading badges, clean terminal output, frictionless browser + terminal interaction (`2.5–3.0`). |
| **`U3`** | **Uncertainty, Failure & Control UX** | `3.0` | Silent failures or uninterruptible runs (`0.5–1.0`). | Pause/Step/Resume/Cancel controls and explicit `FinalStatus` taxonomy, though probe errors can surface as false hypothesis contradictions (`2.0–2.5`). | Crystal-clear distinction between probe execution errors, inconclusive evidence, falsified hypotheses, `visible_tests_passed`, and `verified_fixed` (`3.0`). |

---

### Criterion 7: Presentation (5.0 Points)
Maps primarily to Competitive Objective **G10 (Competition Demonstrability)**.

| ID | Subcriterion | Max | `0.0–0.5` (Weak) | `1.0–1.5` (Moderate / Partial) | `2.0` (Strong / Judge-Proof) |
| :--- | :--- | :---: | :--- | :--- | :--- |
| **`P1`** | **$\le 5$-Minute Working Demo Video & Script** | `2.0` | Only static screenshots/SVGs; no video or timed demo script (`0.0–0.5`). | Reproducible timed demo script + dry-run recording workflow ready, or partial capture (`1.0–1.5`). | Complete, truthful $\le 5$-minute working demonstration showing real problem $\to$ autonomous EIG investigation $\to$ verified fix + benchmark comparison (`2.0`). |
| **`P2`** | **Accessible Working Demo Link** | `2.0` | No public/accessible demo link; requires local Python/Git install (`0.0`). | Static hosted report or replay-only viewer (`1.0`). | Working interactive browser-accessible demo link (live + recorded replay + benchmark explorer) verifiable by screening judges in $<60$ seconds (`2.0`). |
| **`P3`** | **Judge-Facing Documentation & Proposal** (`Max 1.0`) | `1.0` | Incomplete docs (`0.0`). | Strong engineering docs (`README.md`, `ARCHITECTURE.md`, `EXPERIMENTS.md`), missing competition proposal / pitch summary (`0.5`). | Polished README, executive pitch/proposal aligned with AOU template, sustainability narrative, and 100% consistent artifact citations (`1.0`). |
