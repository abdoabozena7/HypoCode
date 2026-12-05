# HypoCode Hackathon Audit & Optimization TODO Tracker

- **Current Phase**: Cycle 5 Competitive Advantage Consolidation, Counterfactual Probe Gate, Pinned `mini-swe-agent` Baseline, `32`-Case `5`-Repo Evaluation, and Independent Re-Audit **COMPLETED**
- **Audited Score Progression**: `Cycle 0: 55.0` -> `Cycle 0.5: 56.0` -> `Cycle 1: 67.5` -> `Cycle 2: 69.0` -> `Cycle 3: 73.0` -> `Cycle 4: 73.5` -> **`Cycle 5: 75.5 / 100.0`** *(strict outcome-only ledger: `72.5 -> 74.5`; see [READINESS_HISTORY.md](./READINESS_HISTORY.md))*
- **Public Demo Link (`SUB-02`)**: **LIVE (`HTTP 200`)** at <https://abdoabozena7.github.io/HypoCode/> (`◉ STATIC HISTORICAL REPLAY — NOT A LIVE SERVER AGENT`)
- **Remaining Dec 10 Submission Blockers**: Human team must record & upload $\le 5$-min working video (`SUB-01`), complete Google Form proposal (`SUB-03`), and obtain Dean-signed Faculty Endorsement Letter + confirm roster (`SUB-04` / `ADM-01..05`)
- **Application Deadline**: **10 December 2026** | **Final Competition**: **28–29 December 2026**

---

## 1. Completed Audit Tasks (Cycle 0 — Initial Execution Scope)

- [x] **P0-1**: Fetch and analyze official competition website (`hackathon.html` + `index.html`) and distinguish official rules/weights from internal subcriteria (`EVD-COMP-001`..`003`).
- [x] **P0-2**: Inspect full repository implementation (`src/hypocode/` across `contracts`, `config`, `runtime`, `cli`, `engine`, `strategies`, `providers`, `tools`, `workspace`, `evaluation`, `tui`) rather than relying solely on docs (`EVD-CODE-001`..`009`).
- [x] **P0-3**: Execute automated test suite independently, uncovering the 26-test uncommitted working-tree regression (`EVD-ENV-002`) while independently verifying `79/79` passing tests on committed `HEAD` `c09e218` (`EVD-TEST-001`).
- [x] **P0-4**: Forensically inspect all persisted benchmark and run artifacts (`smoke_dev_v1`, `live_dev_gemma4`, `live_gemma4_cache001`, `live_qwen25coder_cache001`) and TUI demo SVGs (`EVD-BENCH-001`..`004`, `EVD-RUN-001`..`002`).
- [x] **P0-5**: Survey competing autonomous debugging & repair systems (**AutoSD**, **RepairAgent**, **ChatDBG**, **SWE-agent**, **AutoCodeRover**, **Agentless**) (`EVD-LIT-001`..`002`).
- [x] **P1-1**: Establish locked measurable scoring rubric (`24` subcriteria across `7` official categories) in [SCORING_RUBRIC.md](./SCORING_RUBRIC.md).
- [x] **P1-2**: Complete evidence-backed Baseline Audit (`55.0 / 100.0`), capability classification ledger, `G1`–`G10` standing, and separate eligibility/readiness assessments in [BASELINE_AUDIT.md](./BASELINE_AUDIT.md) and [SUBMISSION_READINESS.md](./SUBMISSION_READINESS.md).
- [x] **P2-1**: Produce prioritized, non-double-counted improvement backlog (`GOAL-00`..`GOAL-07`) separating Pre-Dec 10 (`Tier 1`) vs. Finals (`Tier 2`) horizons in [GOAL_BACKLOG.md](./GOAL_BACKLOG.md), plus [EVIDENCE_INDEX.md](./EVIDENCE_INDEX.md), [EXPERIMENT_LOG.md](./EXPERIMENT_LOG.md), and [READINESS_HISTORY.md](./READINESS_HISTORY.md).
- [x] **P2-2**: Confirm zero product files (`src/`, `tests/`, `datasets/`, `scripts/`) were modified by this audit.

---

## 2. Completed Cycle 1 & Cycle 2 Engineering Goals (`2026-12-04`)

- [x] **`GOAL-00` (`Cycle 0.5`)**: Reconciled working-tree state (`cycle_0_5_parallel_session.patch`), verified `84/84` -> `87/87` automated tests passing, and confirmed `QA-012` live TUI replay banner fix.
- [x] **`GOAL-01` (Goal A — Scientific Integrity)**: Implemented unhandled traceback probe invalidation (`B1`, verified on `real-002` `click.exceptions.Abort` with `0` false refutations), 12-decimal complement-invariant belief/status updating + pre-redistribution/untested-competitor support gate (`B2`), test-only hypothesis filtering, grounded tool cost floors, and removal of repair-failure belief falsification (`B4`).
- [x] **`GOAL-02` (Goal B — Real-Repo Scaling & Reliability)**: Implemented adaptive hybrid `num_gpu` VRAM/RAM split (`_LEARNED_MODEL_OPTIONS` in `OllamaProvider`), `ProviderError.usage` retry accounting (`N1`), untruncated `list_files`, ranked file discovery (`rank_relevant_files`), symbol-focused file snippets (`extract_focused_file_snippet`), `ast.parse` syntax guard, and closest-lines `old_text` hint—cutting live `infrastructure_error` rate from `46.7%` (`7/15`) to **`1.18%` (`1/85`)**.
- [x] **`GOAL-03` (Goal C — Frozen Multi-Strategy Live Evaluation)**: Executed `85` new live runs across `frozen_dev_qwen7b_r2` (`30` runs), `frozen_realworld_bugsinpy_qwen7b` (`15` runs), `frozen_heldout_seeded_qwen7b` (`15` runs), `frozen_heldout_gemma4` (`18` runs), `cycle2_info_matched_ablation_qwen7b` (`6` runs), and `cycle2_b1_click_abort_verify` (`1` run), plus `provenance.json` manifest validation.
- [x] **`GOAL-05` (Goal D — Sustainable AI Accounting & Literature Matrix)**: Added all-runs `tokens_per_verified_repair`, `seconds_per_verified_repair`, `model_calls_per_verified_repair`, and `wasted_source_edits_unverified` across `metrics.py`, `benchmark.py`, `html_report.py`, and `EXPERIMENTS.md`, plus prior-art comparison matrix (`AutoSD`, `RepairAgent`, `ChatDBG`, `SWE-agent`, `AutoCodeRover`, `Agentless`).
- [x] **`GOAL-04` & `GOAL-06` (Goal E — Interactive Web Workbench & Demo/Proposal Kit)**: Implemented `hypocode web`, exported browser-verified `docs/index.html` (`48` runs, `3,089+` untruncated events, step-by-step state + Shannon entropy reconstruction), created `.github/workflows/deploy_pages.yml`, and authored `docs/DEMO_AND_PROPOSAL_KIT.md`.
- [x] **Independent Audits (`Cycle 1` & `Cycle 2`)**: Completed two independent `rubber-duck` audits (`67.5/100` -> `69.0/100` against locked `SCORING_RUBRIC.md` v1.0).

---

## 3. Open Cycle 3 Technical Goals & Human Submission Blockers

### Immediate Pre-Dec 10 Human Submission Blockers
- [x] **`BLK-SUB-01` (`SUB-02`)**: Published `docs/index.html` to `origin/gh-pages` and verified <https://abdoabozena7.github.io/HypoCode/> returns **`HTTP 200`** in Chromium (`P2 = 1.0/2.0`).
- [ ] **`BLK-SUB-02` (`SUB-01`)**: Record and upload the $\le 5$-minute (`4:30`) working demonstration video following `docs/DEMO_AND_PROPOSAL_KIT.md`.
- [ ] **`BLK-ADM-01..03` (`ADM-01..05`, `SUB-03..04`)**: Confirm Egyptian university roster (3–5 members, $\ge 2$ enrolled students), faculty $\le 2$-team slot, PhD/TA mentor, Dean-signed Faculty Endorsement Letter, and Google Form proposal submission.

### Completed Cycle 3 Goals (`2026-12-04`)
- [x] **Cycle 3 Goal 1 (4-State Probe Validity)**: Implemented `ExperimentValidity`, runtime `sys.setprofile` witness, and 17-case adversarial suite (`tests/test_probe_validity.py`); `91/91` full tests passing.
- [x] **Cycle 3 Goal 2 (Real-World & Fresh Unseen Evaluation)**: Prepared 4 blind `BugsInPy` cases (`real-006..009`, `24` total cases), verified `real-001` (`PySnooper #3`) + `real-002` (`cookiecutter #3`) on regression and `config-003` on unseen `gemma4:e4b`, and retained `0/4` unseen open-source negative repair results honestly.
- [x] **Cycle 3 Goal 3 (Snapshot-Forked Selector Study)**: Executed `30` snapshot-forked runs across 5 selection policies (`c3_selector_isolation_qwen7b`).
- [x] **Cycle 3 Goal 4 & 5 (PR/CI Triage Brief & GPU Joule Telemetry)**: Implemented `--export-pr-report` (`triage_report.py`) and measured `nvidia-smi` GPU Joules across `3B`, `7B`, and `Gemma4 e4b` (`c3_accessibility_gpu_energy`).
- [x] **Cycle 3 Goal 6 & 7 (Docker Isolation Gate & Public Demo Link)**: Built & verified `hypocode-sandbox:py312` `--network none` container + non-loopback `DOCKER_NONE_NET` gate + live `HTTP 200` GitHub Pages deployment.
- [x] **Cycle 3 Independent Re-Audit**: Audited by `cycle3-independent-reaudit` (**`73.0 / 100.0`**) and closed post-audit `provenance.json`, `docker rm -f`, AST self-comparison, and triage wording items.

### Completed Cycle 4 Goals (`2026-12-05`)
- [x] **Cycle 4 Goals 1–3 (Product-Role Tournament Across `H1–H4`)**: Executed `72` 6-arm budget-matched runs (`qwen2.5-coder:7b` & `gemma4:e4b`) with raw `power_samples.csv` GPU Watt logs; rejected monolithic `H1` (`1/6` on Gemma4) and proved `H3 -> Agentless-style` on 7B (`2/6` vs `1/6`, `-10%` GPU J/fix) + `hypocode_escalated` (`StrategyName.ESCALATED`, `3/6` vs `1/6` monolithic, `-43.1%` GPU J/fix vs `conventional`).
- [x] **Cycle 4 Goal 4 (`B3` Causal Probe Gate & Post-Audit `B1–B4, B6` Closures)**: Achieved `0/30` FSR and `0/7` FRR on bounded adversarial regression suite + central `H_UNK = 0.50` likelihood neutrality + `96/96` passing repository tests.
- [x] **Cycle 4 Goal 5 (Heterogeneous-Cost Study & Local `Agentless-Style` Control)**: Executed `28` heterogeneous-cost runs (`c4_heterogeneous_cost_selectors`) and implemented `StrategyName.AGENTLESS` (`agentless_baseline.py`).
- [x] **Cycle 4 Goal 6 (Blind Fresh Open-Source `BugsInPy` `real-010..013`)**: Prepared 4 unseen defects (`tqdm #2, #5, #9`, `cookiecutter #1`; `28/28` ready, `0` vault leaks), executed `32` frozen runs, and verified **3rd distinct real-world `BugsInPy` repair (`real-013`)** (`R2: 3.5 -> 4.0`).
- [x] **Cycle 4 Independent Re-Audit**: Audited by `cycle4-independent-reaudit` + `verify-c4-audit-fixes` (**`73.5 / 100.0`** recorded ledger; **`72.5 / 100.0`** strict outcome-only ledger).

### Completed Cycle 5 Goals (`2026-12-05`)
- [x] **Cycle 5 Goal 0 (Reconcile & Qualify Cycle 4)**: Verified `12/104` Cycle 4 wall-clock overruns were single-call HTTP timeout mismatches, discovered `real-001` Windows clean-room lock false negative, and added genuine `psf/black` (`real-014, real-016`) + `youtube-dl #16` (`real-015`) + `tqdm #4` (`real-017`) (`32/32` cases across `5` OSS repos, `0` vault leaks).
- [x] **Cycle 5 Goal 4 (Dynamic Counterfactual Probe Gate & Blind Red-Team Rounds)**: Implemented `_run_counterfactual_sweeps` (`I4 +0.5, M2 +0.5`), cutting blind red-team FSR from `70%–80%` (AST-only) to `1/12` (`8.3%`) on frozen Round 3 (`0/35` on R1+R2 recheck), plus post-audit `B1–B2, N2` closures (`97/97` tests passing).
- [x] **Cycle 5 Goal 5 (LLM-Generated Candidate & Validity-Gated Selection Study)**: Executed `25` post-snapshot runs (`c5_natural_selector_study_qwen7b`); `validity_gated_eig_cost` achieved `4/5` (`80%`, `2,875 J/fix`) vs `2/5` (`40%`) for unpruned `eig_only`/`cheapest_first` and `1/5` (`20%`) for `llm_selector`.
- [x] **Cycle 5 Goals 1, 2, 3, 6 (`152` Consolidated Runs: `repeats=3`, Pinned External `mini-swe-agent` `04d809ce`, & 4th `BugsInPy` Fix)**: Verified `real-017` (`tqdm #4`, `R2 +0.5`), `0/152` overruns `>5s`, `8/12` (`66.7% ± 14.4%`, `2,515 J/fix`) vs `0/12` `mini-swe-agent` (`T4 +0.5, M4 +0.5`), and `4.0x` downstream `mini-swe-agent` patched-file localization boost on Gemma4 (`12.5% -> 50.0%`).
- [x] **Cycle 5 Independent Re-Audit**: Audited by `cycle5-independent-reaudit` (**`75.5 / 100.0`** recorded ledger; **`74.5 / 100.0`** strict outcome-only ledger) and closed post-audit `B1–B4, N2, N3` items.

### Open Cycle 6 Priorities (Pre-Finals Dec 28–29)
- [ ] **`GOAL-C6-02`**: Configure authorized cloud/mid-scale `OpenAICompatibleProvider` endpoint (`14B–70B+`) to solve `psf/black` (`real-014, real-016`) and `youtube-dl` (`real-004, real-008, real-015`) at `repeats >= 3`.
- [ ] **`GOAL-C6-03`**: Execute counterbalanced 4–6 human developer debugging study (`docs/HUMAN_EVALUATION_PROTOCOL.md`).
