"""Tests for Task 1: security config schema, defaults, WEBUI_PROXY_SECRET, and src.security settings."""
from __future__ import annotations

import json
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _restore_security_settings():
    yield
    try:
        from src.security import reload_security_config

        reload_security_config(None)
    except ImportError:
        pass


def test_default_security_settings_and_schema(tmp_path: Path):
    from src.security import get_security_settings, reload_security_config
    from src.webui_modules.config_service import validate_config, validate_secret_values

    s = get_security_settings()
    assert s.enabled is True
    assert s.analytics_enabled is True
    assert s.daily_summary_stats is True

    assert s.ip_resolution.header_mode == "auto"
    assert s.ip_resolution.trusted_hops == 1
    assert s.ip_resolution.proxy_secret_header == "X-Proxy-Secret"
    assert s.ip_resolution.trust_cf_header is False
    assert list(s.ip_resolution.trusted_proxies) == [
        "127.0.0.0/8",
        "::1/128",
        "10.0.0.0/8",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "fc00::/7",
        "fe80::/10",
    ]

    assert s.rate_limit.enabled is True
    assert s.rate_limit.api_per_minute == 240
    assert s.rate_limit.auth_per_minute == 20

    assert s.auto_ban.enabled is True
    assert s.auto_ban.scan_window_seconds == 120
    assert s.auto_ban.scan_threshold == 30
    assert s.auto_ban.probe_window_seconds == 300
    assert s.auto_ban.probe_threshold == 5
    assert s.auto_ban.ban_seconds == 1800

    assert s.retention.detail_days == 30
    assert s.retention.max_detail_rows == 500000

    assert s.alerts.enabled is True
    assert s.alerts.on_auto_ban is True
    assert s.alerts.on_admin_new_ip is True
    assert s.alerts.cooldown_seconds == 1800

    assert validate_secret_values({"WEBUI_PROXY_SECRET": "s3cr3t-key-123"}) == []
    assert (
        validate_config(
            {
                "accounts": {},
                "monitor": [],
                "security": {"ip_resolution": {"trusted_proxies": ["127.0.0.0/8", "::1/128"]}},
            }
        )
        == []
    )
    errs = validate_config({
        "accounts": {},
        "monitor": [],
        "security": {"ip_resolution": {"trusted_proxies": ["not-a-cidr"]}},
    })
    assert errs  # invalid CIDR must fail validation

    custom = reload_security_config({"security": {"rate_limit": {"api_per_minute": 120}}})
    assert custom.rate_limit.api_per_minute == 120
    assert custom.rate_limit.auth_per_minute == 20
    assert get_security_settings().rate_limit.api_per_minute == 120

    restored = reload_security_config(None)
    assert restored.rate_limit.api_per_minute == 240


def test_schema_accepts_tg_push_security_alert_and_validates_security_fields():
    from src.webui_modules.config_service import validate_config

    valid_raw = {
        "accounts": {},
        "monitor": [],
        "tg_bots": [
            {
                "name": "sec_bot",
                "target_chat": "-100123456",
                "push_security_alert": True,
            }
        ],
        "security": {
            "enabled": True,
            "analytics_enabled": False,
            "ip_resolution": {
                "header_mode": "x_forwarded_for",
                "trusted_proxies": ["10.0.0.0/8", "2001:db8::/32"],
                "trusted_hops": 2,
                "proxy_secret_header": "X-Custom-Proxy-Secret",
                "trust_cf_header": False,
            },
            "rate_limit": {"enabled": True, "api_per_minute": 300, "auth_per_minute": 10},
            "auto_ban": {
                "enabled": True,
                "scan_window_seconds": 60,
                "scan_threshold": 20,
                "probe_window_seconds": 180,
                "probe_threshold": 3,
                "ban_seconds": 900,
            },
            "retention": {"detail_days": 14, "max_detail_rows": 100000},
            "alerts": {
                "enabled": True,
                "on_auto_ban": True,
                "on_admin_new_ip": False,
                "cooldown_seconds": 0,
            },
            "daily_summary_stats": False,
        },
    }
    assert validate_config(valid_raw) == []

    bad_mode = validate_config({
        "accounts": {},
        "monitor": [],
        "security": {"ip_resolution": {"header_mode": "invalid_mode"}},
    })
    assert bad_mode

    bad_rate = validate_config({
        "accounts": {},
        "monitor": [],
        "security": {"rate_limit": {"api_per_minute": 0}},
    })
    assert bad_rate

    bad_push_type = validate_config({
        "accounts": {},
        "monitor": [],
        "tg_bots": [{"name": "sec_bot", "push_security_alert": "yes"}],
    })
    assert bad_push_type


def test_proxy_secret_redaction_and_serialization():
    from src.webui_modules.config_service import (
        _is_secret_preview_value,
        redact_config_preview,
        serialize_config,
    )

    assert _is_secret_preview_value("WEBUI_PROXY_SECRET", "top-secret-value") is True
    preview = redact_config_preview({"WEBUI_PROXY_SECRET": "top-secret-value"})
    assert preview["WEBUI_PROXY_SECRET"] == "[redacted]"

    serialized = serialize_config(
        {
            "security": {
                "enabled": True,
                "rate_limit": {"api_per_minute": 240, "auth_per_minute": 20},
            }
        }
    )
    assert "// ── 安全与访客 ──" in serialized
    assert '"security": {' in serialized
    assert '"rate_limit":' in serialized


def test_config_reload_triggers_security_reload_and_lifecycle_stubs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    import src.config.config as cfg
    from src.security import (
        get_security_settings,
        init_security,
        shutdown_security,
    )

    assert isinstance(cfg.SECURITY, dict)
    assert cfg.SECURITY["rate_limit"]["api_per_minute"] == 240

    custom_cfg_path = tmp_path / "config.json"
    custom_cfg_path.write_text(
        json.dumps(
            {
                "channels": {"napcat": False, "qq_official": False, "tg": False},
                "accounts": {},
                "monitor": [],
                "security": {"rate_limit": {"api_per_minute": 99}},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(cfg, "_CONFIG_PATH", custom_cfg_path)
    try:
        assert cfg.reload() is True
        assert get_security_settings().rate_limit.api_per_minute == 99
    finally:
        monkeypatch.undo()
        cfg.reload()

    init_security(db_path=tmp_path / "security.db")
    shutdown_security(timeout=0.5)
