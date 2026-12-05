# Cycle 5 Goal 5: Natural Model-Generated & Empirical-Cost Selector Study (`c5_natural_selector_study_qwen7b`)

- **Model**: `ollama / qwen2.5-coder:7b` | **Engine SHA-256**: `cadc9dba167e8368...`
- **Protocol**: 100% LLM-generated candidate experiments & predictions + empirically measured tool durations (seconds) per repository.

| Policy | Verified Fixes | Traced Causal Diag | Valid Exps | Unnecessary/Invalid Exps | Wasted Edits | Total Tokens | Tokens / Fix | Total GPU (J) | GPU J / Fix |
| :--- | :---: | :---: | :---: | :---: | :---: | ---: | ---: | ---: | ---: |
| `validity_gated_eig_cost` | **4/5** (80.0%) | **60.0%** | 8 | 5 | 2 | 32,152 | **8,038** | 11,502 J | **2,875 J** |
| `eig_per_empirical_sec` | **2/5** (40.0%) | **40.0%** | 5 | 12 | 2 | 35,513 | **17,756** | 8,470 J | **4,235 J** |
| `eig_only` | **2/5** (40.0%) | **40.0%** | 5 | 12 | 2 | 26,024 | **13,012** | 6,908 J | **3,454 J** |
| `cheapest_first` | **2/5** (40.0%) | **40.0%** | 5 | 12 | 2 | 26,038 | **13,019** | 6,646 J | **3,323 J** |
| `llm_selector` | **1/5** (20.0%) | **20.0%** | 6 | 11 | 2 | 48,638 | **48,638** | 18,993 J | **18,993 J** |
