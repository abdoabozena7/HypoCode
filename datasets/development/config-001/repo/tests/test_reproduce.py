from cfgstack import load_runtime_settings


def test_env_overrides_positive_numbers_and_names() -> None:
    cfg = load_runtime_settings(
        file_config={"max_retries": 5},
        environ={"APP_SERVICE_NAME": "billing-api", "APP_TIMEOUT_SECONDS": "30.0"},
    )
    assert cfg.service_name == "billing-api"
    assert cfg.max_retries == 5
    assert cfg.timeout_seconds == 30.0
    assert cfg.verify_ssl is True


def test_disabling_ssl_and_zero_retries_via_environment_overrides_defaults() -> None:
    cfg = load_runtime_settings(
        file_config={"verify_ssl": True, "max_retries": 4},
        environ={
            "APP_VERIFY_SSL": "false",
            "APP_MAX_RETRIES": "0",
            "APP_CORS_ORIGINS": "",
        },
    )
    assert cfg.verify_ssl is False
    assert cfg.max_retries == 0
    assert cfg.cors_origins == ()
