"""Self-contained HTML5 + inline SVG report generator for HypoCode benchmarks."""

from __future__ import annotations

import html
from collections.abc import Sequence
from pathlib import Path

from hypocode.contracts import (
    BenchmarkCaseResult,
    BenchmarkSuiteSummary,
    RateMetric,
    StrategyAggregateMetrics,
)


def _fmt_rate(metric: RateMetric) -> str:
    if metric.rate is None or metric.denominator == 0:
        return f"N/A ({metric.numerator}/{metric.denominator})"
    pct = metric.rate * 100.0
    return f"{pct:.1f}% ({metric.numerator}/{metric.denominator})"


def _fmt_float(val: float | None, suffix: str = "") -> str:
    if val is None:
        return "null"
    return f"{val:.2f}{suffix}"


def _fmt_int_or_null(val: int | None) -> str:
    if val is None:
        return "null"
    return f"{val:,}"


def _render_rates_svg(strategy_metrics: Sequence[StrategyAggregateMetrics]) -> str:
    """Render an inline SVG grouped bar chart comparing outcome rates across strategies."""
    if not strategy_metrics:
        return '<svg width="640" height="120" xmlns="http://www.w3.org/2000/svg"><text x="20" y="60" fill="#94a3b8">No strategy metrics recorded.</text></svg>'

    width = 760
    height = 300
    margin_left = 70
    margin_top = 44
    plot_width = width - margin_left - 40
    plot_height = 190
    baseline_y = margin_top + plot_height

    series_defs = [
        ("Verified Repair", "#22c55e", lambda m: m.verified_repair_rate.rate),
        ("Root-Cause Localized", "#38bdf8", lambda m: m.root_cause_localization_rate.rate),
        ("Inconclusive", "#f59e0b", lambda m: m.inconclusive_rate.rate),
        ("Regression Failure", "#ef4444", lambda m: m.regression_failure_rate.rate),
    ]

    parts: list[str] = [
        f'<svg viewBox="0 0 {width} {height}" width="100%" height="{height}" role="img" '
        'aria-label="Strategy outcome rates bar chart" xmlns="http://www.w3.org/2000/svg">',
        f'<rect x="0" y="0" width="{width}" height="{height}" rx="8" fill="#0f172a" stroke="#1e293b"/>',
    ]

    # Horizontal gridlines (0%, 25%, 50%, 75%, 100%)
    for step in (0, 25, 50, 75, 100):
        y = baseline_y - (step / 100.0) * plot_height
        parts.append(
            f'<line x1="{margin_left}" y1="{y:.1f}" x2="{margin_left + plot_width}" y2="{y:.1f}" '
            'stroke="#1e293b" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{margin_left - 10}" y="{y + 4:.1f}" text-anchor="end" '
            f'fill="#94a3b8" font-size="11" font-family="monospace">{step}%</text>'
        )

    # Legend
    legend_x = margin_left
    for label, color, _ in series_defs:
        parts.append(
            f'<rect x="{legend_x}" y="14" width="12" height="12" rx="2" fill="{color}"/>'
        )
        parts.append(
            f'<text x="{legend_x + 17}" y="24" fill="#cbd5e1" font-size="12" font-family="sans-serif">{html.escape(label)}</text>'
        )
        legend_x += 165

    group_count = len(strategy_metrics)
    group_width = plot_width / max(group_count, 1)
    bar_width = min(28.0, (group_width * 0.72) / len(series_defs))

    for idx, sm in enumerate(strategy_metrics):
        group_center = margin_left + (idx + 0.5) * group_width
        total_bars_w = bar_width * len(series_defs) + 6 * (len(series_defs) - 1)
        start_x = group_center - total_bars_w / 2.0

        for s_idx, (_label, color, getter) in enumerate(series_defs):
            rate = getter(sm)
            val = 0.0 if rate is None else max(0.0, min(1.0, rate))
            bar_h = max(2.0 if rate is not None and val > 0 else 0.0, val * plot_height)
            bx = start_x + s_idx * (bar_width + 6)
            by = baseline_y - bar_h
            parts.append(
                f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bar_width:.1f}" height="{bar_h:.1f}" '
                f'rx="3" fill="{color}"/>'
            )
            txt = "N/A" if rate is None else f"{val * 100:.0f}%"
            parts.append(
                f'<text x="{bx + bar_width / 2:.1f}" y="{by - 5:.1f}" text-anchor="middle" '
                f'fill="#e2e8f0" font-size="10" font-family="monospace">{txt}</text>'
            )

        strat_title = f"{sm.strategy.value} (n={sm.eligible_runs_denominator})"
        parts.append(
            f'<text x="{group_center:.1f}" y="{baseline_y + 24}" text-anchor="middle" '
            f'fill="#f8fafc" font-size="13" font-weight="bold" font-family="monospace">{html.escape(strat_title)}</text>'
        )

    parts.append("</svg>")
    return "\n".join(parts)


def _render_effort_svg(strategy_metrics: Sequence[StrategyAggregateMetrics]) -> str:
    """Render an inline SVG bar chart comparing mean tool calls, model calls, experiments, and edits."""
    if not strategy_metrics:
        return ""

    width = 760
    height = 280
    margin_left = 70
    margin_top = 44
    plot_width = width - margin_left - 40
    plot_height = 175
    baseline_y = margin_top + plot_height

    series_defs = [
        ("Mean Experiments", "#a855f7", lambda m: m.mean_experiments),
        ("Mean Tool Calls", "#38bdf8", lambda m: m.mean_tool_calls),
        ("Mean Model Calls", "#6366f1", lambda m: m.mean_model_calls),
        ("Mean Source Edits", "#14b8a6", lambda m: m.mean_source_code_edits),
    ]

    max_val = 1.0
    for sm in strategy_metrics:
        for _, _, getter in series_defs:
            v = getter(sm)
            if v is not None and v > max_val:
                max_val = float(v)
    y_ceil = max(4.0, max_val * 1.15)

    parts: list[str] = [
        f'<svg viewBox="0 0 {width} {height}" width="100%" height="{height}" role="img" '
        'aria-label="Strategy investigation effort bar chart" xmlns="http://www.w3.org/2000/svg">',
        f'<rect x="0" y="0" width="{width}" height="{height}" rx="8" fill="#0f172a" stroke="#1e293b"/>',
    ]

    for tick_idx in range(5):
        val_tick = (y_ceil / 4.0) * tick_idx
        y = baseline_y - (tick_idx / 4.0) * plot_height
        parts.append(
            f'<line x1="{margin_left}" y1="{y:.1f}" x2="{margin_left + plot_width}" y2="{y:.1f}" '
            'stroke="#1e293b" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{margin_left - 10}" y="{y + 4:.1f}" text-anchor="end" '
            f'fill="#94a3b8" font-size="11" font-family="monospace">{val_tick:.1f}</text>'
        )

    legend_x = margin_left
    for label, color, _ in series_defs:
        parts.append(
            f'<rect x="{legend_x}" y="14" width="12" height="12" rx="2" fill="{color}"/>'
        )
        parts.append(
            f'<text x="{legend_x + 17}" y="24" fill="#cbd5e1" font-size="12" font-family="sans-serif">{html.escape(label)}</text>'
        )
        legend_x += 165

    group_count = len(strategy_metrics)
    group_width = plot_width / max(group_count, 1)
    bar_width = min(28.0, (group_width * 0.72) / len(series_defs))

    for idx, sm in enumerate(strategy_metrics):
        group_center = margin_left + (idx + 0.5) * group_width
        total_bars_w = bar_width * len(series_defs) + 6 * (len(series_defs) - 1)
        start_x = group_center - total_bars_w / 2.0

        for s_idx, (_label, color, getter) in enumerate(series_defs):
            raw = getter(sm)
            val = 0.0 if raw is None else max(0.0, float(raw))
            bar_h = (val / y_ceil) * plot_height
            bx = start_x + s_idx * (bar_width + 6)
            by = baseline_y - bar_h
            parts.append(
                f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bar_width:.1f}" height="{bar_h:.1f}" '
                f'rx="3" fill="{color}"/>'
            )
            txt = "null" if raw is None else f"{val:.1f}"
            parts.append(
                f'<text x="{bx + bar_width / 2:.1f}" y="{by - 5:.1f}" text-anchor="middle" '
                f'fill="#e2e8f0" font-size="10" font-family="monospace">{txt}</text>'
            )

        parts.append(
            f'<text x="{group_center:.1f}" y="{baseline_y + 24}" text-anchor="middle" '
            f'fill="#f8fafc" font-size="13" font-weight="bold" font-family="monospace">{html.escape(sm.strategy.value)}</text>'
        )

    parts.append("</svg>")
    return "\n".join(parts)


def generate_html_report(
    summary: BenchmarkSuiteSummary,
    results: Sequence[BenchmarkCaseResult],
    output_path: Path | None = None,
) -> str:
    """Generate a self-contained HTML5 benchmark report with inline SVG charts."""
    smoke_banner = ""
    if summary.is_scripted_smoke_benchmark:
        smoke_banner = (
            '<div class="smoke-warning" role="alert">'
            "<strong>SCRIPTED SMOKE BENCHMARK WARNING:</strong> "
            "This run executed against <code>ScriptedProvider</code> (<code>is_scripted_smoke_benchmark=True</code>). "
            "Results validate end-to-end controller, workspace isolation, EIG math, and clean-room verification "
            "plumbing ONLY and MUST NOT be interpreted as live LLM empirical performance claims."
            "</div>"
        )

    rates_svg = _render_rates_svg(summary.strategy_metrics)
    effort_svg = _render_effort_svg(summary.strategy_metrics)

    strategy_rows: list[str] = []
    for sm in summary.strategy_metrics:
        strategy_rows.append(
            "<tr>"
            f"<td><code>{html.escape(sm.strategy.value)}</code></td>"
            f"<td>{sm.total_runs}</td>"
            f"<td>{sm.eligible_runs_denominator}</td>"
            f"<td>{sm.blocked_runs}</td>"
            f"<td>{sm.infrastructure_failures}</td>"
            f"<td>{html.escape(_fmt_rate(sm.verified_repair_rate))}</td>"
            f"<td>{html.escape(_fmt_rate(sm.root_cause_localization_rate))}</td>"
            f"<td>{html.escape(_fmt_rate(sm.inconclusive_rate))}</td>"
            f"<td>{html.escape(_fmt_rate(sm.regression_failure_rate))}</td>"
            f"<td>{_fmt_float(sm.mean_experiments)}</td>"
            f"<td>{_fmt_float(sm.mean_tool_calls)}</td>"
            f"<td>{_fmt_float(sm.mean_model_calls)}</td>"
            f"<td>{_fmt_float(sm.mean_source_code_edits)}</td>"
            f"<td>{_fmt_float(sm.mean_time_to_supported_root_cause_seconds, 's')}</td>"
            f"<td>{_fmt_float(sm.mean_total_duration_seconds, 's')}</td>"
            f"<td>{_fmt_int_or_null(sm.total_input_tokens)} / {_fmt_int_or_null(sm.total_output_tokens)}</td>"
            "</tr>"
        )

    efficiency_rows: list[str] = []
    for sm in summary.strategy_metrics:
        efficiency_rows.append(
            "<tr>"
            f"<td><code>{html.escape(sm.strategy.value)}</code></td>"
            f"<td>{sm.verified_repair_rate.numerator}/{sm.total_runs}</td>"
            f"<td>{_fmt_int_or_null(sm.total_tokens_all_runs)}</td>"
            f"<td>{_fmt_float(sm.tokens_per_verified_repair)}</td>"
            f"<td>{_fmt_float(sm.total_duration_all_runs_seconds, 's')}</td>"
            f"<td>{_fmt_float(sm.seconds_per_verified_repair, 's')}</td>"
            f"<td>{_fmt_float(sm.model_calls_per_verified_repair)}</td>"
            f"<td>{sm.wasted_source_edits_unverified}</td>"
            "</tr>"
        )

    case_rows: list[str] = []
    for res in results:
        status_cls = (
            "badge-pass"
            if res.verified_fixed
            else ("badge-warn" if res.is_blocked or res.is_inconclusive else "badge-fail")
        )
        case_rows.append(
            "<tr>"
            f"<td><code>{html.escape(res.case_id)}</code></td>"
            f"<td>{html.escape(res.category)}</td>"
            f"<td><code>{html.escape(res.strategy.value)}</code></td>"
            f"<td>{res.repeat_index}</td>"
            f'<td><span class="badge {status_cls}">{html.escape(res.final_status.value)}</span></td>'
            f"<td>{'Yes' if res.verified_fixed else 'No'}</td>"
            f"<td>{'Yes' if res.root_cause_localized else 'No'} ({res.localization_score:.2f})</td>"
            f"<td>{res.experiments_executed}</td>"
            f"<td>{res.tool_calls}</td>"
            f"<td>{res.model_calls}</td>"
            f"<td>{res.source_code_edits}</td>"
            f"<td>{res.regression_failures}</td>"
            f"<td>{_fmt_int_or_null(res.input_tokens)} / {_fmt_int_or_null(res.output_tokens)}</td>"
            f"<td>{res.total_duration_seconds:.2f}s</td>"
            f"<td class=\"notes-cell\">{html.escape(res.notes)}</td>"
            f"<td><code>{html.escape(res.report_path)}</code></td>"
            "</tr>"
        )

    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>HypoCode Benchmark Report — {html.escape(summary.benchmark_id)}</title>
  <style>
    :root {{
      --bg: #020617;
      --panel: #0f172a;
      --border: #1e293b;
      --text: #e2e8f0;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --pass: #22c55e;
      --warn: #f59e0b;
      --fail: #ef4444;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      padding: 28px 36px;
      background: var(--bg);
      color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      line-height: 1.5;
    }}
    h1, h2 {{ margin-top: 0; color: #f8fafc; }}
    code {{
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      background: #1e293b;
      padding: 2px 6px;
      border-radius: 4px;
      font-size: 0.9em;
    }}
    .smoke-warning {{
      background: #451a03;
      border: 2px solid var(--warn);
      color: #fde68a;
      padding: 16px 20px;
      border-radius: 8px;
      margin-bottom: 22px;
    }}
    .disclaimer {{
      background: var(--panel);
      border-left: 4px solid var(--accent);
      padding: 12px 16px;
      color: var(--muted);
      border-radius: 4px;
      margin-bottom: 24px;
      font-size: 0.92rem;
    }}
    .meta-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
      gap: 12px;
      margin-bottom: 28px;
    }}
    .meta-card {{
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 12px 16px;
    }}
    .meta-card .label {{ font-size: 0.78rem; color: var(--muted); text-transform: uppercase; }}
    .meta-card .value {{ font-size: 1.05rem; font-weight: 600; margin-top: 4px; }}
    .charts-grid {{
      display: grid;
      grid-template-columns: 1fr;
      gap: 20px;
      margin-bottom: 30px;
    }}
    .table-wrap {{
      overflow-x: auto;
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 8px;
      margin-bottom: 28px;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 0.86rem;
    }}
    th, td {{
      padding: 10px 12px;
      border-bottom: 1px solid var(--border);
      text-align: left;
      vertical-align: top;
      white-space: nowrap;
    }}
    th {{ background: #162033; color: #cbd5e1; font-weight: 600; }}
    td.notes-cell {{ white-space: normal; max-width: 340px; color: var(--muted); }}
    .badge {{
      display: inline-block;
      padding: 2px 8px;
      border-radius: 999px;
      font-size: 0.78rem;
      font-weight: 600;
    }}
    .badge-pass {{ background: rgba(34, 197, 94, 0.18); color: #86efac; }}
    .badge-warn {{ background: rgba(245, 158, 11, 0.18); color: #fcd34d; }}
    .badge-fail {{ background: rgba(239, 68, 68, 0.18); color: #fca5a5; }}
  </style>
</head>
<body>
  <h1>HypoCode Empirical Evaluation Report</h1>
  {smoke_banner}
  <div class="disclaimer">
    <strong>Methodology &amp; Split Note:</strong> {html.escape(summary.engineering_split_disclaimer)}
    Blocked cases and infrastructure errors are tracked explicitly and excluded from debugging rate denominators.
    Token counts reported as <code>null</code> indicate unavailable provider telemetry (never fabricated).
  </div>

  <div class="meta-grid">
    <div class="meta-card"><div class="label">Benchmark ID</div><div class="value"><code>{html.escape(summary.benchmark_id)}</code></div></div>
    <div class="meta-card"><div class="label">Split</div><div class="value">{html.escape(summary.split.value)}</div></div>
    <div class="meta-card"><div class="label">Provider / Model</div><div class="value">{html.escape(summary.provider_kind.value)} / {html.escape(summary.model_name)}</div></div>
    <div class="meta-card"><div class="label">Repeats</div><div class="value">{summary.repeats}</div></div>
    <div class="meta-card"><div class="label">Created At (UTC)</div><div class="value">{html.escape(summary.created_at)}</div></div>
  </div>

  <h2>Strategy Comparison Charts</h2>
  <div class="charts-grid">
    {rates_svg}
    {effort_svg}
  </div>

  <h2>Aggregated Strategy Metrics (Explicit Denominators)</h2>
  <div class="table-wrap">
    <table>
      <thead>
        <tr>
          <th>Strategy</th>
          <th>Total</th>
          <th>Eligible Denom</th>
          <th>Blocked</th>
          <th>Infra Err</th>
          <th>Verified Repair</th>
          <th>Root-Cause Loc</th>
          <th>Inconclusive</th>
          <th>Regression Fail</th>
          <th>Mean Exps</th>
          <th>Mean Tools</th>
          <th>Mean Model</th>
          <th>Mean Edits</th>
          <th>Mean TTRC</th>
          <th>Mean Time</th>
          <th>Tokens (In / Out)</th>
        </tr>
      </thead>
      <tbody>
        {"".join(strategy_rows)}
      </tbody>
    </table>
  </div>

  <h2>Resource Efficiency &amp; Sustainability Accounting (All Attempted Runs Included)</h2>
  <div class="table-wrap">
    <table>
      <thead>
        <tr>
          <th>Strategy</th>
          <th>Verified Fixes</th>
          <th>Total Tokens (All Runs)</th>
          <th>Tokens / Verified Fix</th>
          <th>Total Time (All Runs)</th>
          <th>Seconds / Verified Fix</th>
          <th>Model Calls / Verified Fix</th>
          <th>Wasted Edits (Unverified Runs)</th>
        </tr>
      </thead>
      <tbody>
        {"".join(efficiency_rows)}
      </tbody>
    </table>
  </div>

  <h2>Per-Case Run Breakdown</h2>
  <div class="table-wrap">
    <table>
      <thead>
        <tr>
          <th>Case ID</th>
          <th>Category</th>
          <th>Strategy</th>
          <th>Repeat</th>
          <th>Status</th>
          <th>Verified Fixed</th>
          <th>Localized</th>
          <th>Exps</th>
          <th>Tools</th>
          <th>Model</th>
          <th>Edits</th>
          <th>Regressions</th>
          <th>Tokens (In / Out)</th>
          <th>Duration</th>
          <th>Notes</th>
          <th>Artifacts</th>
        </tr>
      </thead>
      <tbody>
        {"".join(case_rows)}
      </tbody>
    </table>
  </div>
</body>
</html>
"""
    if output_path is not None:
        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(doc, encoding="utf-8")
    return doc
