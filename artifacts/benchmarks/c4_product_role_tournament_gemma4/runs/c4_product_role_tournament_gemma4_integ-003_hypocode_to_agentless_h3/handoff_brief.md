# HypoCode Diagnostic Triage Brief — `integ-003`

- **Verdict**: **SAFE ABSTENTION — INCONCLUSIVE (Zero Unverified Source Edits Shipped)**
- **Execution Mode**: Live model `ollama / gemma4:e4b` (`strategy=hypocode`)
- **Reproduction Command**: `pytest -q tests/test_reproduce.py`
- **Resource Footprint**: `1` experiments • `2` model calls • `8` tool calls • `30.0s` • tokens: `6212`

## 1. Reported Symptom
> Durations recorded via LatencyCollector.record_seconds('/v1/search', 0.250) and aggregated with summarize_route() are rendered by render_latency_lines() as 250000.0ms instead of 250.0ms.

## 2. Hypothesis Elimination & Root-Cause Localization

| Hypothesis | Final Status | Decision Weight | Suspected Location | Evidence Summary |
| :--- | :---: | :---: | :--- | :--- |
| **H1** | `Contradicted` | `0.000` | metricpipe/collector.py, metricpipe/aggregator.py, `LatencyCollector.record_seconds()`, `summarize_route()` | The `LatencyCollector.record_seconds` method incorrectly converts the input seconds (e.g., 0.250s) into milliseconds by multiplying by 1000, resulting in a value that is already scaled to milliseconds. When this sample reaches `summarize_route`, it retains the 'ms' unit and its pre-scaled float value (e.g., 250.0). However, `RouteSummary` initialization or subsequent processing assumes all values are in seconds ('s') by default, leading to a double scaling when `render_latency_lines` expects milliseconds but receives values that were already scaled up. (+0 / -1 (EV-002)) |
| **H2** | `Supported` | `0.655` | metricpipe/aggregator.py, metricpipe/exporter.py, `RouteSummary.__init__()`, `render_latency_lines()` | The `RouteSummary` dataclass incorrectly defaults its unit to 's' (seconds) when initialized, even if the input samples are explicitly recorded in milliseconds ('ms'). When `render_latency_lines` processes this summary, it might be applying a final scaling factor assuming all inputs are seconds, causing the observed multiplication by 1000. (+1 / -0 (EV-002)) |
| **H3** | `Contradicted` | `0.000` | metricpipe/aggregator.py, metricpipe/collector.py, `summarize_route()`, `LatencyCollector.record_seconds()` | The `summarize_route` function incorrectly handles the unit consistency when mixing inputs. Since `record_seconds` stores values in 'ms' (e.g., 250.0), and these are passed to `summarize_route`, the logic inside `summarize_route` might be treating all incoming samples as if they were seconds ('s') relative to the first sample's unit, or it fails to correctly propagate that the initial 'ms' recording should bypass any further scaling. (+0 / -1 (EV-002)) |
| **H_UNK** | `Untested` | `0.345` | (open-world placeholder) | Unmodeled or alternative root cause not captured by the current explicit hypotheses. (+0 / -0 (none)) |

**Eliminated Candidate Hypotheses**: Falsified **2** competing hypothesis(es) (H1, H3) via diagnostic checks prior to repair.

## 3. Executed Diagnostic Probes & Causal Validity

| Exp | Title | EIG (bits) | Score (EIG/Cost) | Scientific Validity | Traced Target Functions | Outcome |
| :--- | :--- | :---: | :---: | :---: | :--- | :--- |
| **E2** | Test summary initialization unit default vs actual recorded unit. | `0.422` | `1.406` | `valid_evidence` | `metricpipe/aggregator.py:_percentile`, `metricpipe/aggregator.py:summarize_route`, `metricpipe/collector.py:__init__` | `matched_assertion (exit=0)` |

## 4. Safe Abstention & Next Human Investigation Step

HypoCode **abstained from modifying source files** (`inconclusive`: Diagnostic-only investigation supported H2: The `RouteSummary` dataclass incorrectly defaults its unit to 's' (seconds) when initialized, even if the input samples are explicitly recorded in milliseconds ('ms'). When `render_latency_lines` processes this summary, it might be applying a final scaling factor assuming all inputs are seconds, causing the observed multiplication by 1000.).
Temporary `.hypocode_probes/` scripts were purged; the original source repository was never modified.
