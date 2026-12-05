# Cycle 5 Consolidated Evaluation (`c5_pilot_goal1_goal2_gemma4`)

- **Model**: `ollama / gemma4:e4b` | **Repeats**: `1` | **Engine SHA-256**: `a29fa650bcf669ab...`
- **Pinned External Baseline**: `SWE-agent/mini-swe-agent` @ `04d809ceab9d`
- **Hard Shared Budget (`B`)**: `max_model_calls=16`, `max_tool_calls=32`, `max_wall_clock_seconds=210.0s`
- **Cases (`N=3`)**: `real-011, real-012, integ-003`

| Arm | Verified Fixes | Mean ± SD | Patch Prec | Exact File | Exact Func | Traced Supported | Reg Intro | Wasted Edits | Total Tokens | Tokens / Fix | Total GPU (J) | GPU J / Fix |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | ---: | ---: | ---: | ---: |
| `minisweagent_external` | **0/3** (0.0%) | 0.0% ± 0.0% | N/A | 0.0% | **0.0%** | **0.0%** | 0 | 0 | 103,516 | **N/A** | 37,363 J | **N/A** |
| `hypocode_to_minisweagent_h3` | **0/3** (0.0%) | 0.0% ± 0.0% | N/A | 100.0% | **100.0%** | **0.0%** | 0 | 0 | 65,947 | **N/A** | 56,252 J | **N/A** |
| `agentless_direct_retry` | **0/3** (0.0%) | 0.0% ± 0.0% | 0% | 66.7% | **33.3%** | **0.0%** | 0 | 2 | 37,508 | **N/A** | 28,420 J | **N/A** |
| `hypocode_escalated` | **0/3** (0.0%) | 0.0% ± 0.0% | 0% | 100.0% | **100.0%** | **33.3%** | 1 | 2 | 58,989 | **N/A** | 37,761 J | **N/A** |
