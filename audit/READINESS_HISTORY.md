# HypoCode Readiness Score History

Tracks internal evidence-backed readiness scores across audit cycles using the locked rubric in [SCORING_RUBRIC.md](./SCORING_RUBRIC.md) (`v1.0`).

> **Governance Rule**: A score may increase **only** when new executable code, passing regression tests, and persisted experimental artifacts verify that a rubric subcriterion threshold has been crossed. Documentation edits alone cannot raise empirical or engineering subcriteria (`I3`, `T3`, `T4`, `M2`, `M4`, `R2`, `S1`, `S2`).

---

## 1. Cycle-Over-Cycle Summary Table

| Cycle | Date | Git Commit / Snapshot | Innovation (`/20`) | Tech Excellence (`/20`) | AI Methodology (`/20`) | Real-World Impact (`/15`) | Scalability (`/10`) | User Experience (`/10`) | Presentation (`/5`) | **Total (`/100`)** | Delta | Key Basis |
| :---: | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **Cycle 0 (Baseline)** | `2026-12-04` | `c09e218` (`HEAD`, clean archive verified `79/79` tests) | `10.0` | `13.5` | `12.0` | `7.0` | `4.5` | `7.0` | `1.0` | **`55.0`** | — | Initial independent Phase Zero + Phase One audit ([BASELINE_AUDIT.md](./BASELINE_AUDIT.md)). |
| **Cycle 0.5 (Reconciled)** | `2026-12-04` | `c09e218` + parallel session diff (`84/84` full tests passing) | `10.0` | `14.0` | `12.0` | `7.0` | `4.5` | `7.5` | `1.0` | **`56.0`** | `+1.0` | Verified `QA-012` live replay banner fix (`U2 +0.5`) and unit-tested JSON/patch/doctor hardening (`T3 +0.5`); zero new live runs yet. |
| **Cycle 1 (Post-Goals A–E)** | `2026-12-04` | Working tree after Goals A–E + `78` frozen live runs (`86/86` tests)* | `13.5` | `15.0` | `14.0` | `10.0` | `6.5` | `7.0` | `1.5` | **`67.5`** | `+11.5` | 4 frozen multi-strategy live benchmarks (`78` runs across `qwen2.5-coder:7b` & `gemma4:e4b`, `1.28%` infra err), `BugsInPy` `real-001` + unseen `integ-002` solved live, all-runs sustainability metrics, `hypocode web`, literature matrix; audited by `cycle1-independent-auditor` (`B1–B6, N1`). |
| **Cycle 2 (Post-B1..B6)** | `2026-12-04` | Working tree after `B1, B2, B4, B5, B6, N1` fixes + `7` live verify runs (`87/87` tests) | `13.5` | `15.0` | `14.5` | `10.0` | `6.5` | `8.0` | `1.5` | **`69.0`** | `+1.5` (`+14.0` vs C0) | Independent `cycle2-independent-reaudit` verified `B1` (`0` false refutations on `real-002` `click.Abort`), `B4`, `N1`, Cycle 2 ablation (`hypocode` `3/3` vs `hypothesis` `1/3`), and browser step-by-step replay (`U2 +0.5, U3 +0.5, M2 +0.5`). |
| **Cycle 3 (Audited Current)** | `2026-12-04` | Cycle 3 frozen evaluation + post-audit closures (`91/91` tests, `24` dataset cases, `224` live runs total) | `14.0` | `15.5` | `14.5` | `11.5` | `6.5` | `8.5` | `2.5` | **`73.0`** | **`+4.0`** (`+18.0` vs C0) | Independent `cycle3-independent-reaudit`: 4-state probe validity + runtime `sys.setprofile` witness (`I4 +0.5`), verified `DOCKER_NONE_NET` + non-loopback web gate (`T2 +0.5`), PR/CI triage brief (`R1 +0.5, U1 +0.5`), 2nd distinct `BugsInPy` fix `real-002` + unseen `config-003` (`R2 +0.5`), `nvidia-smi` GPU Joule study (`R3 +0.5`), and live `HTTP 200` GitHub Pages demo (`P2 +1.0`). |

*\*Historical snapshot note: Cycle 1 (`67.5/100`) is the independent Cycle 2 auditor's retrospective locked-rubric reconstruction over the 4 frozen Cycle 1 suites (`78` runs) prior to Cycle 2 fixes.*

---

## 2. Subcriterion Breakdown Ledger (`Locked Rubric v1.0`)

| Subcriterion | Max | Cycle 0 (`c09e218`) | Cycle 2 | **Cycle 3 (Current)** | Target Finals | Cycle 3 Independent Audit Rationale & Remaining Gap |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `I1` Technical Contribution | `5.0` | `3.5` | `3.5` | **`3.5`** | `4.5` | Multi-hypothesis + `H_UNK` + `EIG/Cost` + 4-state validity; semantic counterfactual causality (`B3`) remains heuristic rather than complete. |
| `I2` Literature & Baseline Positioning | `5.0` | `2.0` | `3.5` | **`3.5`** | `4.5` | Prior-art matrix + 5-selector snapshot controls; no executed head-to-head run against external SWE-agent/AutoCodeRover, and snapshot candidate costs were uniform (`0.35`). |
| `I3` Empirical Proof of Advantage | `5.0` | `1.5` | `3.5` | **`3.5`** | `4.0` | `60%` vs `40%` (`cheapest_first`) and `20%` (`random`) in selector study; `1/5` vs `0/5` (`-45%` to `-63%` tokens) on fresh unseen Gemma4; `0/4` fresh unseen open-source repairs. |
| `I4` Depth of Diagnostic Synthesis | `5.0` | `3.0` | `3.0` | **`3.5`** | `4.0` | **`+0.5`**: 4-state `ExperimentValidity`, runtime `sys.setprofile` call witness, and 17-case adversarial AST/runtime gate; still bounded heuristic rather than counterfactual proof. |
| `T1` Architecture & Modularity | `5.0` | `4.5` | `4.5` | **`4.5`** | `4.5` | Typed Pydantic v2 contracts, 11-state FSM, raw evidence vault, clean-room patch verifier. |
| `T2` Security & Anti-Tampering | `5.0` | `4.0` | `3.5` | **`4.0`** | `4.5` | **`+0.5`**: Verified live `hypocode-sandbox:py312` `DOCKER_NONE_NET` kernel network blocking, non-loopback `hypocode web` Docker gate, and timeout `docker rm -f` cleanup. |
| `T3` Execution Reliability & Recovery | `5.0` | `2.0` | `3.5` | **`3.5`** | `4.5` | `0/39` infra errors across Cycle 3 Qwen7B suites + clean `click.Abort` recovery (`real-002`); `3/15` infra errors on `gemma4:e4b` unseen runs and `old_text` mismatches persist. |
| `T4` Verification & Reproducibility | `5.0` | `3.0` | `3.5` | **`3.5`** | `4.5` | **`91/91` automated tests passing**, `24/24` dataset cases clean-room verified, `integ-003` clean-room caught visible-only symptom patch, and `provenance.json` provider-factory bug closed. |
| `M1` Genuine Agentic Autonomy | `5.0` | `3.0` | `4.0` | **`4.0`** | `4.5` | Adaptive warning-stripped localization, `unittest` dotted test discovery, intra-file helper windowing, bounded revision, and honest verification-only recovery. |
| `M2` Soundness of EIG & Updating | `5.0` | `2.0` | `3.0` | **`3.0`** | `4.5` | Invalid/non-diagnostic probes preserve weights unchanged; arbitrary semantic equivalence/tautology detection in general Python remains open (`B3`). |
| `M3` Epistemic Honesty & Calibration | `5.0` | `4.5` | `4.0` | **`4.0`** | `4.5` | Strict static-replay labeling, `supported_hypothesis_id=None` on recovery repairs, and candid disclosure that lower tokens did NOT mean lower GPU Joules (`+57%–59%` GPU J). |
| `M4` Experimental Evaluation Rigor | `5.0` | `2.5` | `3.5` | **`3.5`** | `4.5` | Blind subagent prepared `real-006..009` + initial-snapshot-forked 5-selector study (`30` runs); lacks heterogeneous candidate costs and `repeats >= 3` across all policies. |
| `R1` Problem Significance & Fit | `5.0` | `3.5` | `3.5` | **`4.0`** | `4.5` | **`+0.5`**: `--export-pr-report` generates actionable Markdown PR/Issue diagnostic triage briefs; no measured human developer time-saving user study yet. |
| `R2` Demonstrated Real-World Utility | `5.0` | `1.5` | `3.0` | **`3.5`** | `4.5` | **`+0.5`**: **2 distinct genuine open-source `BugsInPy` bugs verified fixed** (`PySnooper #3` `real-001` and `cookiecutter #3` `real-002`) + unseen `integ-002` & `config-003`; short of $\ge 3$ real-world target (`0/4` on `real-006..009`). |
| `R3` Sustainable AI Alignment | `5.0` | `2.0` | `3.5` | **`4.0`** | `4.5` | **`+0.5`**: Direct `nvidia-smi` discrete GPU Watt integration (`18` runs across `3B/7B/Gemma4`) exposing capability floor (`3B = 0%`) and honest token-vs-Joule trade-off. |
| `S1` Codebase Size & Complexity Scaling | `4.0` | `1.0` | `2.5` | **`2.5`** | `3.5` | Localized `youtube-dl` (`839` files / `134 KB`) on `real-004` and `real-009` (`1.00`), but `0` verified repairs yet on `youtube-dl`. |
| `S2` Model & Provider Generalization | `3.0` | `2.0` | `2.0` | **`2.0`** | `3.0` | 3 local models (`3B`, `7B`, `Gemma4 e4b`) tested live; lacks live cloud `OpenAICompatibleProvider` run (no API key configured). |
| `S3` Operational Envelope & Throughput | `3.0` | `1.5` | `2.0` | **`2.0`** | `2.5` | Hybrid GPU/RAM auto-discovery, `--resume` with fixed provider provenance, and named Docker timeout cleanup. |
| `U1` Reasoning Visibility & Traceability | `4.0` | `3.0` | `3.0` | **`3.5`** | `4.0` | **`+0.5`**: 4-state validity badges + traced target functions in Web Workbench and PR/CI Markdown triage brief. |
| `U2` Interactive Polish & Replay Fidelity | `3.0` | `1.5` | `2.5` | **`2.5`** | `3.0` | Explicit `◉ STATIC HISTORICAL REPLAY — NOT A LIVE SERVER AGENT` header + full event/entropy reducer across 24-case catalog. |
| `U3` Uncertainty & Failure UX | `3.0` | `2.5` | `2.5` | **`2.5`** | `3.0` | Distinguishes `valid_evidence`, `non_diagnostic`, `insufficient_evidence`, and `execution_failed`, plus verified vs visible-only vs unverified sandbox outcomes. |
| `P1` $\le 5$-Min Working Demo Video | `2.0` | `0.5` | `1.0` | **`1.0`** | `2.0` | Updated timed `4:30` script in [DEMO_AND_PROPOSAL_KIT.md](../docs/DEMO_AND_PROPOSAL_KIT.md); recorded MP4/YouTube video still requires human capture. |
| `P2` Accessible Working Demo Link | `2.0` | `0.0` | `0.0` | **`1.0`** | `2.0` | **`+1.0`**: Live public replay explorer verified at <https://abdoabozena7.github.io/HypoCode/> (`HTTP 200`, Chromium-verified; static replay anchor = `1.0/2.0`). |
| `P3` Judge-Facing Docs & Proposal | `1.0` | `0.5` | `0.5` | **`0.5`** | `1.0` | Proposal draft & evidence tables ready; official Google Form template submission still requires human sign-in. |
| **TOTAL** | **`100.0`** | **`55.0`** | **`69.0`** | **`73.0`** | **`89.5`** | Strict locked-rubric sum (`+4.0` over Cycle 2; **`+18.0` over Cycle 0 baseline**). |
