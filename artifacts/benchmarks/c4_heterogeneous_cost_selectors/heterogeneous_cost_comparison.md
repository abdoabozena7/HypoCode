# Heterogeneous-Cost Experiment Selection Study (`c4_heterogeneous_cost_selectors`)

| Policy | Runs | Verified Fixes | Supported Diag | Mean Cost Units | Cost Units / Fix | Tokens / Fix | Secs / Fix | First-Choice Breakdown |
| :--- | ---: | :---: | :---: | ---: | ---: | ---: | ---: | :--- |
| `damped_eig_cost` | 4 | **2/4** (50%) | 100% | 3.27 | **6.55** | **8,910** | 43.2s | `{'E_PROBE_1': 4}` |
| `linear_eig_cost` | 4 | **2/4** (50%) | 100% | 3.27 | **6.55** | **8,903** | 30.9s | `{'E_PROBE_1': 4}` |
| `eig_only` | 4 | **1/4** (25%) | 100% | 4.80 | **19.20** | **24,663** | 71.8s | `{'E_HEAVY_SUITE': 4}` |
| `llm_selector` | 4 | **2/4** (50%) | 100% | 3.35 | **6.70** | **17,049** | 59.4s | `{'E_PROBE_1': 4}` |
| `cheapest_first` | 4 | **3/4** (75%) | 100% | 3.31 | **4.42** | **7,139** | 23.4s | `{'E_CHEAP_STATIC': 4}` |
| `random` | 8 | **3/8** (38%) | 88% | 3.73 | **9.95** | **16,856** | 70.2s | `{'E_CHEAP_STATIC': 4, 'E_HEAVY_SUITE': 1, 'E_PROBE_3': 3}` |
