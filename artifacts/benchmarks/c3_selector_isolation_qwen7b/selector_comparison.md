# Controlled Snapshot-Forked Selector Isolation Study (`c3_selector_isolation_qwen7b`)

- **Model**: `ollama / qwen2.5-coder:7b`
- **Cases Forked from Identical Snapshots**: `cache-001, config-001, integ-001, real-001, real-002`
- **Control Invariant**: Every selector starts from the exact same `(hypotheses, candidate_experiments)` JSON snapshot per case, isolating selection policy from candidate-generation randomness.

| Selector Policy | Runs | Verified Repair (95% Wilson CI) | Localized | Mean Exps | Valid Evidence Rate | Total Tokens | Tokens / Verified Fix | Secs / Fix | Wasted Edits |
| :--- | ---: | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `hypocode_eig_cost` | 5 | **60.0%** (3/5, CI `[23.1%, 88.2%]`) | 80.0% | 4.00 | 25.0% | 76,208 | 25403 | 169.9s | 2 |
| `eig_only_no_cost` | 5 | **60.0%** (3/5, CI `[23.1%, 88.2%]`) | 80.0% | 4.00 | 25.0% | 61,557 | 20519 | 145.6s | 2 |
| `llm_selector` | 5 | **60.0%** (3/5, CI `[23.1%, 88.2%]`) | 80.0% | 4.00 | 25.0% | 84,306 | 28102 | 177.8s | 2 |
| `cheapest_first` | 5 | **40.0%** (2/5, CI `[11.8%, 76.9%]`) | 60.0% | 3.60 | 27.8% | 96,485 | 48242 | 304.4s | 2 |
| `random` | 10 | **20.0%** (2/10, CI `[5.7%, 51.0%]`) | 50.0% | 4.00 | 35.0% | 241,031 | 120516 | 731.1s | 4 |
