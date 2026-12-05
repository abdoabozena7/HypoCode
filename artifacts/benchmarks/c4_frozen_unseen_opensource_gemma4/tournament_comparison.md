# Cycle 4 Budget-Matched Product-Role & External-Baseline Tournament (`c4_frozen_unseen_opensource_gemma4`)

- **Model**: `ollama / gemma4:e4b`
- **Matched Total Budget Cap (`B`)**: `max_model_calls=16`, `max_tool_calls=32`, `max_wall_clock_seconds=240.0s` (100% of HypoCode investigation overhead included in `H3` arms!)
- **Cases (`N=4`)**: `real-010, real-011, real-012, real-013`

| Arm | Verified Fixes | Patch Precision | Exact File Hit | Exact Func Hit | Causal Probe Diagnosis | Wrong Diag | Hidden Regressions | Wasted Edits | Total Tokens | Tokens / Fix | Total GPU (J) | GPU J / Fix |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | ---: | ---: | ---: | ---: |
| `conventional_standalone` | **1/4** (25.0%) | 50% | 75.0% | **75.0%** | **0.0%** | 0 | 0 | 1 | 93,442 | **93,442** | 40,856 J | **40,856 J** |
| `agentless_standalone` | **1/4** (25.0%) | 25% | 100.0% | **100.0%** | **0.0%** | 0 | 0 | 5 | 41,693 | **41,693** | 22,154 J | **22,154 J** |
| `hypocode_standalone` | **0/4** (0.0%) | N/A | 25.0% | **25.0%** | **25.0%** | 1 | 0 | 0 | 233,871 | **N/A** | 80,435 J | **N/A** |
| `hypocode_escalated` | **1/4** (25.0%) | 50% | 100.0% | **100.0%** | **50.0%** | 0 | 0 | 2 | 102,695 | **102,695** | 59,795 J | **59,795 J** |
