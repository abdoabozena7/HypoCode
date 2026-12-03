from metricpipe import LatencyCollector, render_latency_lines, summarize_route


def test_empty_route_renders_zero_latency_line() -> None:
    summary = summarize_route("/healthz", [])
    lines = render_latency_lines([summary])
    assert lines == ['http_latency_ms{route="/healthz"} count=0 p50=0.0 p95=0.0 max=0.0']


def test_recorded_second_durations_export_true_milliseconds_without_double_scaling() -> None:
    collector = LatencyCollector()
    for sec in (0.100, 0.150, 0.200, 0.250):
        collector.record_seconds("/v1/search", sec)

    summary = summarize_route("/v1/search", collector.drain_route("/v1/search"))
    lines = render_latency_lines([summary])
    assert lines == [
        'http_latency_ms{route="/v1/search"} count=4 p50=150.0 p95=250.0 max=250.0'
    ]
