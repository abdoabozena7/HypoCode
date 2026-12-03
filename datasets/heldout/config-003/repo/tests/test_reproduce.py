from netconf import build_timeout_config


def test_default_profile_builds_valid_millisecond_timeouts() -> None:
    cfg = build_timeout_config(profile="standard")
    assert cfg.connect_timeout_ms == 1000
    assert cfg.read_timeout_ms == 3000
    assert cfg.total_timeout_ms == 5000


def test_explicit_total_timeout_override_in_seconds_is_converted_to_milliseconds() -> None:
    cfg = build_timeout_config(
        overrides={"connect_timeout": "1500ms", "read_timeout": "2s", "total_timeout": "4s"},
        profile="standard",
    )
    assert cfg.connect_timeout_ms == 1500
    assert cfg.read_timeout_ms == 2000
    assert cfg.total_timeout_ms == 4000
