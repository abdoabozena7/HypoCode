# HypoCode Benchmark Comparison (`exp_p3_stage2_qwen7b_probe`)

- **Split**: `development`
- **Provider / Model**: `ollama` / `qwen2.5-coder:7b`
- **Repeats per Case**: `1`
- **Created At**: `2026-12-04T14:39:57.115538+00:00`
- **Disclaimer**: Development/held-out is an engineering evaluation split and does not guarantee that a pretrained model never encountered public bugs during training.

## Strategy Aggregate Metrics

| Strategy | Total | Eligible | Blocked | Infra Err | Verified Repair | Root-Cause Localized | Inconclusive | Regression Fail | Mean Exps | Mean Tools | Mean Model | Mean Edits | Mean TTRC | Mean Duration | Tokens (In / Out) |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `hypocode` | 2 | 0 | 0 | 2 | N/A (0/0) | N/A (0/0) | N/A (0/0) | N/A (0/0) | null | null | null | null | null | null | null / null |

## Resource Efficiency & Sustainability Accounting (All Attempted Runs Included)

| Strategy | Verified Fixes | Total Tokens (All Runs) | Tokens / Verified Fix | Total Time (All Runs) | Seconds / Verified Fix | Model Calls / Verified Fix | Wasted Edits (Unverified Runs) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `hypocode` | 0/2 | null | null | 10.74s | null | null | 0 |

## Per-Case Results

| Case ID | Category | Strategy | Repeat | Final Status | Verified Fixed | Localized | Exps | Tools | Edits | Notes |
| --- | --- | --- | ---: | --- | --- | --- | ---: | ---: | ---: | --- |
| `config-001` | `config_errors` | `hypocode` | 1 | `infrastructure_error` | `False` | `False` (0.00) | 0 | 7 | 0 | Provider error in HYPOTHESIZE: Ollama returned HTTP 500: {"error":"llama-server process has terminated: exit status 1: cudaMalloc failed: out of memory\nggml_backend_buft_alloc_buffer_n_default: failed to allocate CUDA0 buffer of size 3660949504\nerror loading model: unable to allocate CUDA0 buffer"} |
| `integ-001` | `multifile_integration` | `hypocode` | 1 | `infrastructure_error` | `False` | `False` (0.00) | 0 | 8 | 0 | Provider error in HYPOTHESIZE: Ollama returned HTTP 500: {"error":"llama-server process has terminated: exit status 1: cudaMalloc failed: out of memory\nggml_backend_buft_alloc_buffer_n_default: failed to allocate CUDA0 buffer of size 3660949504\nerror loading model: unable to allocate CUDA0 buffer"} |
