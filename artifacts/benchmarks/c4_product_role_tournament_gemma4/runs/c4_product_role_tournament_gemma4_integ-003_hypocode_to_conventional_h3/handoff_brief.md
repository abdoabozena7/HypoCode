# HypoCode Diagnostic Triage Brief — `integ-003`

- **Verdict**: **SAFE ABSTENTION — INCONCLUSIVE (Zero Unverified Source Edits Shipped)**
- **Execution Mode**: Live model `ollama / gemma4:e4b` (`strategy=hypocode`)
- **Reproduction Command**: `pytest -q tests/test_reproduce.py`
- **Resource Footprint**: `2` experiments • `2` model calls • `10` tool calls • `30.6s` • tokens: `6262`

## 1. Reported Symptom
> Durations recorded via LatencyCollector.record_seconds('/v1/search', 0.250) and aggregated with summarize_route() are rendered by render_latency_lines() as 250000.0ms instead of 250.0ms.

## 2. Hypothesis Elimination & Root-Cause Localization

| Hypothesis | Final Status | Decision Weight | Suspected Location | Evidence Summary |
| :--- | :---: | :---: | :--- | :--- |
| **H1** | `Inconclusive` | `0.250` | metricpipe/collector.py, metricpipe/aggregator.py, `LatencyCollector.record_seconds()`, `summarize_route()` | The `LatencyCollector.record_seconds` method incorrectly converts the input seconds (e.g., 0.250s) into milliseconds by multiplying by 1000, resulting in a value that is already scaled to milliseconds when it should be passed through or handled differently during aggregation. The subsequent logic in `summarize_route` then treats this pre-scaled 'ms' value as if it were raw seconds, leading to an unintended double scaling (e.g., 250ms * 1000 = 250000). (+0 / -0 (EV-002, EV-003)) |
| **H2** | `Inconclusive` | `0.250` | metricpipe/aggregator.py, metricpipe/collector.py, `summarize_route()`, `LatencyCollector.record_seconds()` | The `RouteSummary` dataclass in `metricpipe/aggregator.py` incorrectly assumes the unit for all calculated statistics (p50, p95, max_value) should be 'ms' when it is initialized from samples that might have been recorded as seconds or raw milliseconds. Specifically, if `record_seconds` correctly stores values in ms, but `summarize_route` calculates percentiles on these already-scaled values and then the resulting summary object incorrectly sets its unit to 's' (as seen by the expected output structure), this could cause downstream rendering issues. (+0 / -0 (EV-002, EV-003)) |
| **H3** | `Inconclusive` | `0.250` | metricpipe/exporter.py, metricpipe/aggregator.py, `render_latency_lines()`, `summarize_route()` | The `render_latency_lines` function (which is not fully visible but whose output is failing) expects the values in the `RouteSummary` object to be in a specific base unit (likely seconds, given the expected output format 'p50=150.0'), but because `LatencyCollector.record_seconds` forces all stored values into milliseconds ('ms') and `summarize_route` preserves this scaling, `render_latency_lines` applies an additional scaling factor or formatting that results in the observed multiplication by 1000. (+0 / -0 (EV-002, EV-003)) |
| **H_UNK** | `Untested` | `0.250` | (open-world placeholder) | Unmodeled or alternative root cause not captured by the current explicit hypotheses. (+0 / -0 (none)) |

## 3. Executed Diagnostic Probes & Causal Validity

| Exp | Title | EIG (bits) | Score (EIG/Cost) | Scientific Validity | Traced Target Functions | Outcome |
| :--- | :--- | :---: | :---: | :---: | :--- | :--- |
| **E1** | Test double scaling by forcing seconds input through record_seconds and checking final unit. | `0.341` | `0.757` | `non_diagnostic` | `metricpipe/aggregator.py:_percentile`, `metricpipe/aggregator.py:summarize_route`, `metricpipe/collector.py:__init__` | `mismatched_assertion [non_diagnostic] (exit=0)` |
| **E2** | Test explicit unit handling by recording raw seconds and checking summary output. | `0.266` | `0.885` | `non_diagnostic` | `metricpipe/aggregator.py:_percentile`, `metricpipe/aggregator.py:summarize_route`, `metricpipe/collector.py:__init__` | `matched_assertion [non_diagnostic] (exit=0)` |

## 4. Safe Abstention & Next Human Investigation Step

HypoCode **abstained from modifying source files** (`inconclusive`: Investigation budget exhausted without supporting a root-cause hypothesis.).
Temporary `.hypocode_probes/` scripts were purged; the original source repository was never modified.
