# Cycle 5 Consolidated Evaluation (`c5_frozen_fresh_opensource_gemma4_r2`)

- **Model**: `ollama / gemma4:e4b` | **Repeats**: `2` | **Engine SHA-256**: `cadc9dba167e8368...`
- **Pinned External Baseline**: `SWE-agent/mini-swe-agent` @ `04d809ceab9d`
- **Hard Shared Budget (`B`)**: `max_model_calls=16`, `max_tool_calls=32`, `max_wall_clock_seconds=210.0s`
- **Cases (`N=4`)**: `real-014, real-015, real-016, real-017`

| Arm | Verified Fixes | Mean ± SD | Patch Prec | Exact File | Exact Func | Traced Supported | Reg Intro | Wasted Edits | Total Tokens | Tokens / Fix | Total GPU (J) | GPU J / Fix |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | ---: | ---: | ---: | ---: |
| `minisweagent_external` | **0/8** (0.0%) | 0.0% ± 0.0% | 0% | 12.5% | **0.0%** | **0.0%** | 0 | 1 | 490,818 | **N/A** | 88,875 J | **N/A** |
| `hypocode_to_minisweagent_h3` | **0/8** (0.0%) | 0.0% ± 0.0% | 0% | 87.5% | **50.0%** | **0.0%** | 0 | 4 | 505,693 | **N/A** | 124,426 J | **N/A** |
| `agentless_direct_retry` | **0/8** (0.0%) | 0.0% ± 0.0% | 0% | 75.0% | **75.0%** | **0.0%** | 1 | 8 | 112,628 | **N/A** | 60,722 J | **N/A** |
| `hypocode_always` | **0/8** (0.0%) | 0.0% ± 0.0% | 0% | 25.0% | **25.0%** | **25.0%** | 0 | 3 | 312,984 | **N/A** | 116,544 J | **N/A** |
| `hypocode_escalated` | **0/8** (0.0%) | 0.0% ± 0.0% | 0% | 87.5% | **75.0%** | **0.0%** | 0 | 14 | 198,941 | **N/A** | 101,035 J | **N/A** |
