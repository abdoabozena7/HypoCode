# Cycle 4 Budget-Matched Product-Role & External-Baseline Tournament (`c4_frozen_unseen_opensource_qwen7b`)

- **Model**: `ollama / qwen2.5-coder:7b`
- **Matched Total Budget Cap (`B`)**: `max_model_calls=16`, `max_tool_calls=32`, `max_wall_clock_seconds=240.0s` (100% of HypoCode investigation overhead included in `H3` arms!)
- **Cases (`N=4`)**: `real-010, real-011, real-012, real-013`

| Arm | Verified Fixes | Patch Precision | Exact File Hit | Exact Func Hit | Causal Probe Diagnosis | Wrong Diag | Hidden Regressions | Wasted Edits | Total Tokens | Tokens / Fix | Total GPU (J) | GPU J / Fix |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | ---: | ---: | ---: | ---: |
| `conventional_standalone` | **0/4** (0.0%) | N/A | 75.0% | **25.0%** | **0.0%** | 0 | 0 | 0 | 157,864 | **N/A** | 54,779 J | **N/A** |
| `agentless_standalone` | **0/4** (0.0%) | 0% | 75.0% | **100.0%** | **0.0%** | 1 | 0 | 3 | 34,371 | **N/A** | 21,202 J | **N/A** |
| `hypocode_standalone` | **0/4** (0.0%) | N/A | 50.0% | **25.0%** | **0.0%** | 0 | 0 | 1 | 114,397 | **N/A** | 44,748 J | **N/A** |
| `hypocode_escalated` | **0/4** (0.0%) | 0% | 75.0% | **100.0%** | **50.0%** | 1 | 0 | 4 | 72,844 | **N/A** | 37,468 J | **N/A** |
