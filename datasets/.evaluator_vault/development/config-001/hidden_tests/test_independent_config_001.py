import pytest
from cfgstack import load_runtime_settings, merge_layers


def test_none_values_in_override_layer_do_not_clobber_lower_layers() -> None:
    merged = merge_layers(
        {"verify_ssl": True, "max_retries": 3},
        {"verify_ssl": False, "max_retries": None},
    )
    assert merged["verify_ssl"] is False
    assert merged["max_retries"] == 3


def test_file_layer_false_can_be_reenabled_by_env_true() -> None:
    cfg = load_runtime_settings(
        file_config={"verify_ssl": False, "max_retries": 0},
        environ={"APP_VERIFY_SSL": "1", "APP_MAX_RETRIES": "2"},
    )
    assert cfg.verify_ssl is True
    assert cfg.max_retries == 2


def test_file_layer_falsy_overrides_defaults_without_env() -> None:
    cfg = load_runtime_settings(
        file_config={"verify_ssl": False, "max_retries": 0, "cors_origins": []},
        environ={},
    )
    assert cfg.verify_ssl is False
    assert cfg.max_retries == 0
    assert cfg.cors_origins == ()


def test_invalid_boolean_in_env_still_raises() -> None:
    with pytest.raises(ValueError):
        load_runtime_settings(environ={"APP_VERIFY_SSL": "maybe"})
