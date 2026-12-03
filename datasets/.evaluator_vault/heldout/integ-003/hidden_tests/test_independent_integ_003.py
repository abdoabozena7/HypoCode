from metricpipe import LatencyCollector, render_latency_lines, summarize_route


def test_raw_seconds_samples_still_scale_to_milliseconds_in_exporter() -> None:
    collector = LatencyCollector()
    collector.record_raw("/v1/jobs", 0.5, unit="s")
    collector.record_raw("/v1/jobs", 1.2, unit="s")

    summary = summarize_route("/v1/jobs", collector.drain_route("/v1/jobs"))
    assert summary.unit == "s"
    lines = render_latency_lines([summary])
    assert lines == ['http_latency_ms{route="/v1/jobs"} count=2 p50=500.0 p95=1200.0 max=1200.0']


def test_mixed_ms_and_s_samples_normalize_consistently() -> None:
    collector = LatencyCollector()
    collector.record_raw("/v1/mixed", 200.0, unit="ms")
    collector.record_raw("/v1/mixed", 0.4, unit="s")

    summary = summarize_route("/v1/mixed", collector.drain_route("/v1/mixed"))
    lines = render_latency_lines([summary])
    assert lines == ['http_latency_ms{route="/v1/mixed"} count=2 p50=200.0 p95=400.0 max=400.0']


def test_mixed_s_first_then_ms_also_exports_exact_milliseconds() -> None:
    collector = LatencyCollector()
    collector.record_raw("/v1/rev", 0.3, unit="s")
    collector.record_raw("/v1/rev", 600.0, unit="ms")

    summary = summarize_route("/v1/rev", collector.drain_route("/v1/rev"))
    lines = render_latency_lines([summary])
    assert lines == ['http_latency_ms{route="/v1/rev"} count=2 p50=300.0 p95=600.0 max=600.0']
