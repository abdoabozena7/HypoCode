# HypoCode Diagnostic Triage Brief — `integ-003`

- **Verdict**: **SAFE ABSTENTION — INCONCLUSIVE (Zero Unverified Source Edits Shipped)**
- **Execution Mode**: Live model `ollama / gemma4:e4b` (`strategy=hypocode`)
- **Reproduction Command**: `pytest -q tests/test_reproduce.py`
- **Resource Footprint**: `2` experiments • `3` model calls • `9` tool calls • `84.6s` • tokens: `8934`

## 1. Reported Symptom
> Durations recorded via LatencyCollector.record_seconds('/v1/search', 0.250) and aggregated with summarize_route() are rendered by render_latency_lines() as 250000.0ms instead of 250.0ms.

## 2. Hypothesis Elimination & Root-Cause Localization

| Hypothesis | Final Status | Decision Weight | Suspected Location | Evidence Summary |
| :--- | :---: | :---: | :--- | :--- |
| **H1** | `Inconclusive` | `0.250` | metricpipe/collector.py, metricpipe/aggregator.py, metricpipe/exporter.py, `LatencyCollector.record_seconds()`, `summarize_route()`, `render_latency_lines()` | The `LatencyCollector.record_seconds` method incorrectly converts the input seconds (e.g., 0.250s) to milliseconds by multiplying by 1000, resulting in a value that is already scaled up. When this sample reaches `summarize_route`, it retains this large millisecond value, and subsequent aggregation/rendering logic treats these values as if they were raw seconds or applies an unnecessary second scaling factor (e.g., another multiplication by 1000) during summary calculation or rendering. (+0 / -0 (EV-002, EV-003)) |
| **H2** | `Inconclusive` | `0.250` | metricpipe/aggregator.py, metricpipe/collector.py, `summarize_route()`, `_percentile()` | The `RouteSummary` dataclass in `metricpipe/aggregator.py` incorrectly assumes the unit for all calculated statistics (p50, p95, max_value) should be 'ms' when it is initialized with a default of 's'. If the input samples are correctly scaled to milliseconds in `record_seconds`, but `summarize_route` then uses these values directly without ensuring they remain in milliseconds for the final output format expected by `render_latency_lines`, an incorrect unit conversion or scaling occurs during summary creation. (+0 / -0 (EV-002, EV-003)) |
| **H3** | `Inconclusive` | `0.250` | metricpipe/exporter.py, metricpipe/__init__.py, `render_latency_lines()` | The `render_latency_lines` function (inferred to be in `metricpipe/exporter.py`) is applying an erroneous scaling factor when formatting the final output string. Since `record_seconds` already converts seconds to milliseconds, and `summarize_route` calculates statistics based on these millisecond values, `render_latency_lines` might be multiplying the resulting millisecond values (e.g., 250.0) by an additional factor of 1000, leading to the observed 250000.0. (+0 / -0 (EV-002, EV-003)) |
| **H_UNK** | `Untested` | `0.250` | (open-world placeholder) | Unmodeled or alternative root cause not captured by the current explicit hypotheses. (+0 / -0 (none)) |

## 3. Executed Diagnostic Probes & Causal Validity

| Exp | Title | EIG (bits) | Score (EIG/Cost) | Scientific Validity | Traced Target Functions | Outcome |
| :--- | :--- | :---: | :---: | :---: | :--- | :--- |
| **E1** | Test scaling factor consistency across collection, aggregation, and rendering. | `0.312` | `0.779` | `execution_failed` | `metricpipe/aggregator.py:_percentile`, `metricpipe/aggregator.py:summarize_route`, `metricpipe/collector.py:__init__` | `inconclusive_execution_error [execution_failed] (exit=1)` |
| **E3** | Test unit consistency: Forcing 's' input to check aggregation logic. | `0.341` | `0.974` | `execution_failed` | — | `inconclusive_execution_error [execution_failed] (exit=1)` |

## 4. Safe Abstention & Next Human Investigation Step

HypoCode **abstained from modifying source files** (`inconclusive`: Investigation budget exhausted without supporting a root-cause hypothesis.).
Temporary `.hypocode_probes/` scripts were purged; the original source repository was never modified.
