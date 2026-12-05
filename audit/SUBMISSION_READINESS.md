# HypoCode Submission & Eligibility Readiness Checklist (`Cycle 5 — Audited`)

- **Competition**: Arab Open University AI Summit 2026 Hackathon
- **Track**: Agentic AI & Autonomous Intelligent Systems
- **Application Deadline**: **10 December 2026** *(5 days remaining from `2026-12-05`)*
- **Finalist Announcement**: 18 December 2026
- **In-Person Finals**: 28–29 December 2026 — Triumph Luxury Hotel (Imperia Ballroom), Cairo, Egypt
- **Current Audited Technical Score**: **`75.5 / 100.0`** *(strict outcome-only ledger: **`74.5 / 100.0`**; `+20.5` over `Cycle 0` `55.0/100`, `+2.0` net over `Cycle 4`; see [READINESS_HISTORY.md](./READINESS_HISTORY.md))*

> **Separation Principle**: Per Section 5 of the audit specification, administrative and deliverable eligibility gates are tracked independently here and **never hidden inside the 100-point technical readiness score**. Cycle 3 unblocked the live public Demo Link (`SUB-02`, `HTTP 200`), **but application submission remains BLOCKED until the human team completes `SUB-01`, `SUB-03`, `SUB-04`, and `ADM-01..05` before December 10**.

---

## 1. Administrative Eligibility Checklist (Human Team Action Required)

Source: Official Competition Rules (`EVD-COMP-001`, <https://www.arabou.edu.kw/AI-summit-2026/hackathon.html>).

| ID | Official Requirement | Current Status | Verification / Blocker Notes | Owner |
| :--- | :--- | :---: | :--- | :--- |
| **`ADM-01`** | **University Location Eligibility**: Enrolled at a university located in Egypt (including Arab universities and their Egypt branches). | **UNVERIFIED (Human Input)** | Cannot be verified from repository files; team must confirm institutional affiliation. | Team Lead |
| **`ADM-02`** | **Team Size & Enrollment Composition**: 3–5 members total, including **at least 2 currently enrolled students** from the applying university (fresh graduates permitted for remaining slots; cross-university members permitted). | **UNVERIFIED (Human Input)** | `pyproject.toml` lists generic `"HypoCode Research Team"`. Exact roster of 3–5 members must be finalized. | Team Lead |
| **`ADM-03`** | **Faculty Nomination Cap**: Maximum **2 teams per faculty** for the *Agentic AI & Autonomous Intelligent Systems* track. | **UNVERIFIED (Human Input)** | Must confirm with Faculty Dean's office before Dec 10 that this team occupies one of the $\le 2$ track slots. | Team Lead / Mentor |
| **`ADM-04`** | **Faculty Mentor**: 1 faculty mentor assigned (PhD holder or Teaching Assistant). | **UNVERIFIED (Human Input)** | Mentor name, title, and institutional email required for endorsement letter and form. | Team Lead |
| **`ADM-05`** | **Signed Faculty Endorsement Letter**: Single letter listing all team members and supervisor, signed by the Dean or authorized delegate *(official rule notes: no stamp required)*. | **MISSING (External Action)** | Must be drafted, signed by Dean/delegate, and scanned as PDF prior to **10 December 2026**. | Team Lead / Dean's Office |
| **`ADM-06`** | **In-Person Attendance Readiness**: Team available in Cairo on **28–29 December 2026** (separate daytime sessions, non-overnight) with final version of project on presentation hardware. | **UNVERIFIED (Human Input)** | Confirm travel/attendance logistics and offline/backup model readiness for hotel ballroom Wi-Fi constraints. | All Team Members |

---

## 2. Mandatory December 10 Application Deliverables Checklist

Source: Official *"Required Deliverables — With your application (by 10 December 2026)"* (`EVD-COMP-001`, `EVD-COMP-002`).

| ID | Official Deliverable | Current Status (`Cycle 2`) | Evidence / Gap Analysis | Linked Goal |
| :--- | :--- | :---: | :--- | :--- |
| **`SUB-01`** | **Demo Video ($\le 5$ minutes)** *"showing your working project, not just the idea"* | **SCRIPT READY / VIDEO RECORDING PENDING (Human Action)** | Timed `4:30` scene-by-scene live + replay walkthrough authored in [DEMO_AND_PROPOSAL_KIT.md](../docs/DEMO_AND_PROPOSAL_KIT.md) (`P1 = 1.0/2.0`), **but the actual MP4/YouTube video must still be recorded and uploaded by the human team**. | `GOAL-06` |
| **`SUB-02`** | **Working Demo Link** | **LIVE & VERIFIED (`HTTP 200` — STATIC REPLAY)** | <https://abdoabozena7.github.io/HypoCode/> is live (`HTTP 200`, verified in Chromium) and explicitly badged `◉ STATIC HISTORICAL REPLAY — NOT A LIVE SERVER AGENT` (`P2 = 1.0/2.0`, meeting the static/replay rubric anchor honestly without claiming remote AI execution). | `GOAL-04` |
| **`SUB-03`** | **Project Proposal (Official Application Form Template)** | **DRAFT READY / FORM SUBMISSION PENDING** | Criteria-mapped proposal text drafted in [DEMO_AND_PROPOSAL_KIT.md](../docs/DEMO_AND_PROPOSAL_KIT.md), **but team must sign into Google Form (`EVD-COMP-002`) to verify exact template fields and submit**. | `GOAL-05`, `GOAL-06` |
| **`SUB-04`** | **Faculty Endorsement Letter** | **MISSING (Human Admin Blocker)** | Tracked under `ADM-05` — requires Dean or authorized delegate signature before Dec 10. | Human Team |
| **`SUB-05`** | **GitHub Repository Link** *(optional on form, strongly recommended for technical credibility)* | **LIVE & UPDATED (`Cycle 5`)** | **`97/97` automated tests passing**, `32/32` clean-room dataset cases across `5` OSS repos (`PySnooper`, `cookiecutter`, `youtube-dl`, `tqdm`, `black`), **`533` cumulative live model runs** (`177` new Cycle 5 runs including `repeats=3` & pinned upstream `mini-swe-agent`), committed and pushed to `abdoabozena7/HypoCode` + `gh-pages`. | `GOAL-00`, `GOAL-03`, `GOAL-04` |

---

## 3. Technical Submission Readiness Gate Summary

| Readiness Dimension | Verdict (`Cycle 2`) | Rationale |
| :--- | :--- | :--- |
| **Track Alignment** | **STRONG FIT** | Directly embodies *Agentic AI & Autonomous Intelligent Systems*: goal-directed 11-state FSM reasoning, simultaneous hypotheses + `H_UNK`, `EIG/Cost` planning, 11 sandboxed coding tools, autonomous probe synthesis, and clean-room verification. |
| **Theme Alignment (*Sustainable Innovation*)** | **SUBSTANTIATED WITH QUALIFIED BOUNDARIES** | Computes total-resource sustainability metrics across **all attempted runs** (`13,606` vs `34,516` tokens/fix on dev 7B; `73,932` vs `125,574` on held-out Gemma4; `0` wasted edits on dev) and runs locally on a `6 GB` consumer laptop GPU via hybrid VRAM/RAM execution—while candidly disclosing where 7B `conventional` had faster wall-clock per fix on pre-localized `BugsInPy` bugs (`128s` vs `432s`) and refusing to fabricate kWh/$\text{CO}_2\text{e}$ numbers. |
| **Technical Submission Readiness (Dec 10)** | **CODEBASE READY / SUBMISSION STILL BLOCKED BY DEPLOY & RECORDING** | Engineering artifacts (`docs/index.html`, `deploy_pages.yml`, `DEMO_AND_PROPOSAL_KIT.md`, `87/87` passing tests, `85` live benchmark runs) are ready on disk, **but application screening remains blocked until `docs/index.html` is pushed live to GitHub Pages (`SUB-02`), the $\le 5$-min video is recorded (`SUB-01`), and the Google Form proposal is submitted (`SUB-03`)**. |
| **Administrative Eligibility** | **BLOCKED ON HUMAN VERIFICATION** | Requires human confirmation of `ADM-01`..`ADM-05` (especially the Dean-signed endorsement letter and $\le 2$-team faculty slot) before December 10. |
| **Final-Stage Winning Readiness (Dec 28–29)** | **COMPETITIVE FINALIST CONTENDER (`69.0/100`), NOT YET JUDGE-PROOF FOR 1ST PLACE** | To move from `69.0/100` to `85+/100` for the Cairo finals, Cycle 3 must validate **semantic/counterfactual probe causality (`B3`)**, execute **identical-snapshot selector ablations at `repeats >= 3`**, repair **multiple distinct real-world `BugsInPy` bugs**, and test **at least one cloud frontier API endpoint** alongside local models. |
