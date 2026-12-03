import pytest
from netconf import ConfigValidationError, build_timeout_config


def test_minute_and_millisecond_mixed_overrides() -> None:
    cfg = build_timeout_config(
        overrides={"connect_timeout": "750ms", "read_timeout": "15s", "total_timeout": "1m"},
        profile="fast",
    )
    assert cfg.connect_timeout_ms == 750
    assert cfg.read_timeout_ms == 15_000
    assert cfg.total_timeout_ms == 60_000


def test_numeric_millisecond_override_for_total_timeout() -> None:
    cfg = build_timeout_config(overrides={"total_timeout": 6500}, profile="standard")
    assert cfg.total_timeout_ms == 6500


def test_genuinely_invalid_hierarchy_still_raises_validation_error() -> None:
    with pytest.raises(ConfigValidationError):
        build_timeout_config(
            overrides={"connect_timeout": "3s", "total_timeout": "2500ms"},
            profile="standard",
        )
    with pytest.raises(ConfigValidationError):
        build_timeout_config(
            overrides={"read_timeout": "4s", "total_timeout": "3s"},
            profile="standard",
        )
