# Cycle 5 Consolidated Evaluation (`c5_pilot_goal1_goal2_qwen7b`)

- **Model**: `ollama / qwen2.5-coder:7b` | **Repeats**: `1` | **Engine SHA-256**: `a29fa650bcf669ab...`
- **Pinned External Baseline**: `SWE-agent/mini-swe-agent` @ `04d809ceab9d`
- **Hard Shared Budget (`B`)**: `max_model_calls=16`, `max_tool_calls=32`, `max_wall_clock_seconds=210.0s`
- **Cases (`N=4`)**: `real-011, real-012, real-013, integ-003`

| Arm | Verified Fixes | Mean ± SD | Patch Prec | Exact File | Exact Func | Traced Supported | Reg Intro | Wasted Edits | Total Tokens | Tokens / Fix | Total GPU (J) | GPU J / Fix |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | ---: | ---: | ---: | ---: |
| `minisweagent_external` | **0/4** (0.0%) | 0.0% ± 0.0% | 0% | 50.0% | **0.0%** | **0.0%** | 0 | 2 | 229,103 | **N/A** | 33,752 J | **N/A** |
| `hypocode_to_minisweagent_h3` | **0/4** (0.0%) | 0.0% ± 0.0% | N/A | 0.0% | **0.0%** | **0.0%** | 0 | 0 | 188,073 | **N/A** | 34,805 J | **N/A** |
| `agentless_direct_retry` | **0/4** (0.0%) | 0.0% ± 0.0% | 0% | 75.0% | **75.0%** | **0.0%** | 1 | 5 | 22,184 | **N/A** | 29,837 J | **N/A** |
| `hypocode_to_agentless_h3` | **0/4** (0.0%) | 0.0% ± 0.0% | 0% | 75.0% | **75.0%** | **0.0%** | 1 | 4 | 36,255 | **N/A** | 44,000 J | **N/A** |
| `hypocode_escalated` | **0/4** (0.0%) | 0.0% ± 0.0% | 0% | 75.0% | **75.0%** | **0.0%** | 1 | 5 | 42,073 | **N/A** | 53,074 J | **N/A** |
