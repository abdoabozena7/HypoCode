# Cycle 5 Consolidated Evaluation (`c5_frozen_multitrial_qwen7b_r3`)

- **Model**: `ollama / qwen2.5-coder:7b` | **Repeats**: `3` | **Engine SHA-256**: `cadc9dba167e8368...`
- **Pinned External Baseline**: `SWE-agent/mini-swe-agent` @ `04d809ceab9d`
- **Hard Shared Budget (`B`)**: `max_model_calls=16`, `max_tool_calls=32`, `max_wall_clock_seconds=180.0s`
- **Cases (`N=4`)**: `cache-001, integ-003, real-001, real-002`

| Arm | Verified Fixes | Mean ± SD | Patch Prec | Exact File | Exact Func | Traced Supported | Reg Intro | Wasted Edits | Total Tokens | Tokens / Fix | Total GPU (J) | GPU J / Fix |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | ---: | ---: | ---: | ---: |
| `minisweagent_external` | **0/12** (0.0%) | 0.0% ± 0.0% | 0% | 25.0% | **0.0%** | **0.0%** | 0 | 3 | 575,275 | **N/A** | 61,846 J | **N/A** |
| `hypocode_to_minisweagent_h3` | **0/12** (0.0%) | 0.0% ± 0.0% | N/A | 0.0% | **0.0%** | **0.0%** | 0 | 0 | 386,038 | **N/A** | 63,244 J | **N/A** |
| `agentless_direct_retry` | **9/12** (75.0%) | 75.0% ± 0.0% | 75% | 75.0% | **50.0%** | **0.0%** | 3 | 3 | 44,274 | **4,919** | 19,737 J | **2,193 J** |
| `hypocode_to_agentless_h3` | **4/12** (33.3%) | 33.3% ± 14.4% | 50% | 75.0% | **58.3%** | **8.3%** | 3 | 8 | 82,127 | **20,532** | 54,556 J | **13,639 J** |
| `hypocode_escalated` | **8/12** (66.7%) | 66.7% ± 14.4% | 67% | 75.0% | **50.0%** | **0.0%** | 3 | 5 | 49,144 | **6,143** | 20,118 J | **2,515 J** |
