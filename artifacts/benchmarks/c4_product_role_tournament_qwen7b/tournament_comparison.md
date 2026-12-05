# Cycle 4 Budget-Matched Product-Role & External-Baseline Tournament (`c4_product_role_tournament_qwen7b`)

- **Model**: `ollama / qwen2.5-coder:7b`
- **Matched Total Budget Cap (`B`)**: `max_model_calls=16`, `max_tool_calls=32`, `max_wall_clock_seconds=210.0s` (100% of HypoCode investigation overhead included in `H3` arms!)
- **Cases (`N=6`)**: `cache-001, integ-001, logic-003, integ-003, real-001, real-002`

| Arm | Verified Fixes | Patch Precision | Exact File Hit | Exact Func Hit | Causal Probe Diagnosis | Wrong Diag | Hidden Regressions | Wasted Edits | Total Tokens | Tokens / Fix | Total GPU (J) | GPU J / Fix |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | ---: | ---: | ---: | ---: |
| `conventional_standalone` | **2/6** (33.3%) | 67% | 66.7% | **66.7%** | **0.0%** | 2 | 1 | 3 | 162,670 | **81,335** | 20,573 J | **10,287 J** |
| `agentless_standalone` | **1/6** (16.7%) | 20% | 83.3% | **66.7%** | **0.0%** | 1 | 0 | 7 | 33,883 | **33,883** | 16,753 J | **16,753 J** |
| `hypocode_standalone` | **2/6** (33.3%) | 67% | 66.7% | **66.7%** | **33.3%** | 2 | 0 | 3 | 106,744 | **53,372** | 41,639 J | **20,819 J** |
| `hypocode_to_agentless_h3` | **2/6** (33.3%) | 40% | 66.7% | **66.7%** | **33.3%** | 2 | 0 | 6 | 58,466 | **29,233** | 30,152 J | **15,076 J** |
| `hypocode_to_conventional_h3` | **2/6** (33.3%) | 40% | 66.7% | **66.7%** | **33.3%** | 3 | 1 | 6 | 127,491 | **63,746** | 32,021 J | **16,010 J** |
| `hypocode_escalated` | **1/6** (16.7%) | 20% | 83.3% | **66.7%** | **33.3%** | 1 | 2 | 6 | 75,881 | **75,881** | 44,041 J | **44,041 J** |
