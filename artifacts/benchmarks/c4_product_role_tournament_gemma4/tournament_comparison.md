# Cycle 4 Budget-Matched Product-Role & External-Baseline Tournament (`c4_product_role_tournament_gemma4`)

- **Model**: `ollama / gemma4:e4b`
- **Matched Total Budget Cap (`B`)**: `max_model_calls=16`, `max_tool_calls=32`, `max_wall_clock_seconds=240.0s` (100% of HypoCode investigation overhead included in `H3` arms!)
- **Cases (`N=6`)**: `cache-001, integ-001, logic-003, integ-003, real-001, real-002`

| Arm | Verified Fixes | Patch Precision | Exact File Hit | Exact Func Hit | Causal Probe Diagnosis | Wrong Diag | Hidden Regressions | Wasted Edits | Total Tokens | Tokens / Fix | Total GPU (J) | GPU J / Fix |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | ---: | ---: | ---: | ---: |
| `conventional_standalone` | **3/6** (50.0%) | 60% | 66.7% | **66.7%** | **0.0%** | 2 | 0 | 3 | 171,386 | **57,129** | 67,840 J | **22,614 J** |
| `agentless_standalone` | **3/6** (50.0%) | 60% | 66.7% | **66.7%** | **0.0%** | 2 | 0 | 4 | 43,601 | **14,534** | 12,679 J | **4,226 J** |
| `hypocode_standalone` | **1/6** (16.7%) | 50% | 33.3% | **33.3%** | **33.3%** | 0 | 0 | 2 | 157,041 | **157,041** | 64,452 J | **64,452 J** |
| `hypocode_to_agentless_h3` | **3/6** (50.0%) | 50% | 83.3% | **66.7%** | **16.7%** | 1 | 0 | 5 | 101,628 | **33,876** | 41,901 J | **13,967 J** |
| `hypocode_to_conventional_h3` | **2/6** (33.3%) | 67% | 100.0% | **100.0%** | **16.7%** | 1 | 1 | 2 | 142,311 | **71,156** | 60,250 J | **30,125 J** |
| `hypocode_escalated` | **3/6** (50.0%) | 75% | 83.3% | **83.3%** | **50.0%** | 1 | 0 | 3 | 80,346 | **26,782** | 38,596 J | **12,865 J** |
