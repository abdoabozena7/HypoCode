# HypoCode Diagnostic Triage Brief — `integ-003`

- **Verdict**: **SAFE ABSTENTION — INCONCLUSIVE (Zero Unverified Source Edits Shipped)**
- **Execution Mode**: Live model `ollama / qwen2.5-coder:7b` (`strategy=hypocode`)
- **Reproduction Command**: `pytest -q tests/test_reproduce.py`
- **Resource Footprint**: `0` experiments • `2` model calls • `5` tool calls • `81.2s` • tokens: `1623`

## 1. Reported Symptom
> Durations recorded via LatencyCollector.record_seconds('/v1/search', 0.250) and aggregated with summarize_route() are rendered by render_latency_lines() as 250000.0ms instead of 250.0ms.

## 2. Hypothesis Elimination & Root-Cause Localization

| Hypothesis | Final Status | Decision Weight | Suspected Location | Evidence Summary |
| :--- | :---: | :---: | :--- | :--- |
| **H1** | `Untested` | `0.250` | metricpipe/exporter.py, `render_latency_lines()` | The `render_latency_lines` function is incorrectly scaling the latency values by a factor of 1000. (+0 / -0 (none)) |
| **H2** | `Untested` | `0.250` | metricpipe/aggregator.py, `summarize_route()` | The `summarize_route` function is incorrectly converting the latency values to seconds instead of milliseconds. (+0 / -0 (none)) |
| **H3** | `Untested` | `0.250` | metricpipe/collector.py, `record_seconds()` | The `LatencyCollector.record_seconds` method is incorrectly recording the latency values in seconds instead of milliseconds. (+0 / -0 (none)) |
| **H_UNK** | `Untested` | `0.250` | (open-world placeholder) | Unmodeled or alternative root cause not captured by the current explicit hypotheses. (+0 / -0 (none)) |

## 4. Safe Abstention & Next Human Investigation Step

HypoCode **abstained from modifying source files** (`inconclusive`: Wall-clock budget exceeded during model call.).
Temporary `.hypocode_probes/` scripts were purged; the original source repository was never modified.
