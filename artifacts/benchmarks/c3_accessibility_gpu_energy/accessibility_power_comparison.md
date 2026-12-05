# Multi-Model Accessibility & Direct GPU Energy Study (`c3_accessibility_gpu_energy`)

- **Hardware**: NVIDIA GeForce RTX 3060 Laptop GPU (`6144 MiB VRAM`) + `16.37 GB` RAM
- **Direct Hardware Measurement**: `nvidia-smi --query-gpu=power.draw,memory.used` sampled every `0.5s` (`gpu_energy_joules = ∫ P_gpu(t) dt`). CPU/DRAM power is not reported by `nvidia-smi` and is **not** extrapolated.

| Model | Strategy | Verified Fixes | Peak VRAM (MiB) | Mean GPU Power (W) | Total GPU Energy (J) | GPU Joules / Fix | Total Tokens | Tokens / Fix | Secs / Fix |
| :--- | :--- | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `qwen2.5-coder:3b` | `conventional` | **0/3** (0%) | 4377 | 101.7 W | 6,356.3 J | **N/A (0 fixes)** | 93,901 | **N/A (0 fixes)** | N/A |
| `qwen2.5-coder:3b` | `hypocode` | **0/3** (0%) | 2369 | 108.5 W | 30,930.5 J | **N/A (0 fixes)** | 170,215 | **N/A (0 fixes)** | N/A |
| `qwen2.5-coder:7b` | `conventional` | **1/3** (33%) | 4251 | 79.4 W | 12,047.9 J | **12,047.9 J** | 104,783 | **104,783** | 146.7s |
| `qwen2.5-coder:7b` | `hypocode` | **1/3** (33%) | 4251 | 76.5 W | 18,907.3 J | **18,907.3 J** | 41,642 | **41,642** | 256.8s |
| `gemma4:e4b` | `conventional` | **3/3** (100%) | 4365 | 102.8 W | 9,944.0 J | **3,314.7 J** | 32,488 | **10,829** | 31.9s |
| `gemma4:e4b` | `hypocode` | **3/3** (100%) | 4365 | 105.5 W | 15,830.1 J | **5,276.7 J** | 44,406 | **14,802** | 48.4s |
