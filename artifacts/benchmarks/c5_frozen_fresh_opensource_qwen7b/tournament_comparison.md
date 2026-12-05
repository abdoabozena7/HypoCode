# Cycle 5 Consolidated Evaluation (`c5_frozen_fresh_opensource_qwen7b`)

- **Model**: `ollama / qwen2.5-coder:7b` | **Repeats**: `1` | **Engine SHA-256**: `cadc9dba167e8368...`
- **Pinned External Baseline**: `SWE-agent/mini-swe-agent` @ `04d809ceab9d`
- **Hard Shared Budget (`B`)**: `max_model_calls=16`, `max_tool_calls=32`, `max_wall_clock_seconds=210.0s`
- **Cases (`N=4`)**: `real-014, real-015, real-016, real-017`

| Arm | Verified Fixes | Mean ± SD | Patch Prec | Exact File | Exact Func | Traced Supported | Reg Intro | Wasted Edits | Total Tokens | Tokens / Fix | Total GPU (J) | GPU J / Fix |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | ---: | ---: | ---: | ---: |
| `minisweagent_external` | **0/4** (0.0%) | 0.0% ± 0.0% | 0% | 50.0% | **0.0%** | **0.0%** | 0 | 2 | 246,073 | **N/A** | 21,534 J | **N/A** |
| `hypocode_to_minisweagent_h3` | **0/4** (0.0%) | 0.0% ± 0.0% | 0% | 25.0% | **0.0%** | **0.0%** | 0 | 1 | 144,756 | **N/A** | 23,944 J | **N/A** |
| `agentless_direct_retry` | **1/4** (25.0%) | 25.0% ± 0.0% | 25% | 100.0% | **75.0%** | **0.0%** | 0 | 6 | 38,012 | **38,012** | 9,368 J | **9,368 J** |
| `hypocode_to_agentless_h3` | **1/4** (25.0%) | 25.0% ± 0.0% | 33% | 100.0% | **75.0%** | **0.0%** | 0 | 5 | 52,032 | **52,032** | 19,437 J | **19,437 J** |
| `hypocode_escalated` | **1/4** (25.0%) | 25.0% ± 0.0% | 33% | 100.0% | **75.0%** | **0.0%** | 0 | 8 | 78,798 | **78,798** | 23,642 J | **23,642 J** |
