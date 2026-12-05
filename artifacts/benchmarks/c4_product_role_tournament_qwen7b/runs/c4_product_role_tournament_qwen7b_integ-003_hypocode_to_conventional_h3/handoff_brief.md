# HypoCode Diagnostic Triage Brief — `integ-003`

- **Verdict**: **SAFE ABSTENTION — INCONCLUSIVE (Zero Unverified Source Edits Shipped)**
- **Execution Mode**: Live model `ollama / qwen2.5-coder:7b` (`strategy=hypocode`)
- **Reproduction Command**: `pytest -q tests/test_reproduce.py`
- **Resource Footprint**: `2` experiments • `2` model calls • `10` tool calls • `28.5s` • tokens: `4371`

## 1. Reported Symptom
> Durations recorded via LatencyCollector.record_seconds('/v1/search', 0.250) and aggregated with summarize_route() are rendered by render_latency_lines() as 250000.0ms instead of 250.0ms.

## 2. Hypothesis Elimination & Root-Cause Localization

| Hypothesis | Final Status | Decision Weight | Suspected Location | Evidence Summary |
| :--- | :---: | :---: | :--- | :--- |
| **H1** | `Contradicted` | `0.000` | metricpipe/exporter.py, `render_latency_lines()` | The `render_latency_lines` function is incorrectly scaling the latency values by a factor of 1000. (+0 / -1 (EV-002)) |
| **H2** | `Investigating` | `0.500` | metricpipe/aggregator.py, `summarize_route()` | The `summarize_route` function is incorrectly converting the latency values to seconds instead of milliseconds. (+1 / -0 (EV-002)) |
| **H3** | `Contradicted` | `0.000` | metricpipe/collector.py, `record_seconds()` | The `LatencyCollector.record_seconds` method is incorrectly recording the latency values in seconds instead of milliseconds. (+0 / -1 (EV-003)) |
| **H_UNK** | `Investigating` | `0.500` | (open-world placeholder) | Unmodeled or alternative root cause not captured by the current explicit hypotheses. (+1 / -0 (EV-003)) |

**Eliminated Candidate Hypotheses**: Falsified **2** competing hypothesis(es) (H1, H3) via diagnostic checks prior to repair.

## 3. Executed Diagnostic Probes & Causal Validity

| Exp | Title | EIG (bits) | Score (EIG/Cost) | Scientific Validity | Traced Target Functions | Outcome |
| :--- | :--- | :---: | :---: | :---: | :--- | :--- |
| **E1** | Experiment to Discriminate H1 and H2 | `0.266` | `0.759` | `valid_evidence` | `metricpipe/collector.py:__init__`, `metricpipe/collector.py:drain_route`, `metricpipe/collector.py:record_seconds` | `mismatched_assertion (exit=0)` |
| **E2** | Experiment to Discriminate H3 and H_UNK | `0.279` | `0.799` | `valid_evidence` | `metricpipe/collector.py:__init__`, `metricpipe/collector.py:drain_route`, `metricpipe/collector.py:record_seconds` | `mismatched_assertion (exit=0)` |

## 4. Safe Abstention & Next Human Investigation Step

HypoCode **abstained from modifying source files** (`inconclusive`: Investigation budget exhausted without supporting a root-cause hypothesis.).
Temporary `.hypocode_probes/` scripts were purged; the original source repository was never modified.
