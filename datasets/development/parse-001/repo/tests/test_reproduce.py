from telemparse import ingest_csv_batch


def test_ingest_standard_quoted_commas() -> None:
    payload = (
        "host,install_dir,latency_ms,status_code,note\n"
        'srv-01,"/opt/agent,v2",14.5,200,"healthy, steady"\n'
    )
    rows = ingest_csv_batch(payload)
    assert len(rows) == 1
    assert rows[0].install_dir == "/opt/agent,v2"
    assert rows[0].latency_ms == 14.5


def test_ingest_windows_trailing_backslash_and_doubled_quotes() -> None:
    payload = (
        "host,install_dir,latency_ms,status_code,note\n"
        'win-node-07,"C:\\ProgramData\\Agent\\",23.75,200,"said ""ready"" on boot"\n'
    )
    rows = ingest_csv_batch(payload)
    assert len(rows) == 1
    assert rows[0].host == "win-node-07"
    assert rows[0].install_dir == "C:\\ProgramData\\Agent\\"
    assert rows[0].latency_ms == 23.75
    assert rows[0].status_code == 200
    assert rows[0].note == 'said "ready" on boot'
