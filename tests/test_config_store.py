"""Unit tests for immutable AppConfig, ConfigStore, reload hooks, and compat proxy."""

from __future__ import annotations

import subprocess
import sys
from types import MappingProxyType

import pytest

from src.config.models import AppConfig
from src.config.store import (
    ConfigStore,
    get_config,
    override_config,
    register_reload_hook,
    unregister_reload_hook,
)


def test_importing_store_and_models_has_no_io_or_sys_exit():
    """Importing src.config.models and src.config.store must not load config.json or trigger sys.exit."""
    code = (
        "import sys; "
        "import src.config.models; "
        "import src.config.store; "
        "assert 'src.config.config' not in sys.modules; "
        "print('OK')"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.stdout.strip() == "OK"


def test_app_config_is_frozen_and_deep_freezes_containers():
    cfg_obj = AppConfig.from_mapping({
        "translate_timeout": 42,
        "accounts": {"acc1": {"group_type": "nogizaka46"}},
        "monitor_list": [{"m_id": "1", "m_name": "Demo"}],
        "skip_publish_types": ["birthday", "greeting"],
    })
    assert cfg_obj.translation.translate_timeout == 42.0
    assert isinstance(cfg_obj.monitor.accounts, MappingProxyType)
    assert isinstance(cfg_obj.monitor.monitor_list, tuple)
    assert cfg_obj.monitor.skip_publish_types == frozenset({"birthday", "greeting"})

    with pytest.raises(AttributeError):
        cfg_obj.translation.translate_timeout = 99  # type: ignore[misc]
    with pytest.raises(TypeError):
        cfg_obj.monitor.accounts["acc1"] = {}  # type: ignore[index]


def test_override_config_restores_previous_snapshot():
    before = get_config().translation.translate_timeout
    with override_config({"translate_timeout": 17}):
        assert get_config().translation.translate_timeout == 17.0
    assert get_config().translation.translate_timeout == before


def test_register_reload_hook_runs_on_reload_and_isolates_errors():
    store = ConfigStore()
    calls: list[str] = []

    def broken_hook() -> None:
        calls.append("broken")
        raise RuntimeError("simulated hook failure")

    def healthy_hook() -> None:
        calls.append(f"healthy:{store.current().translation.translate_timeout}")

    store.register_reload_hook(broken_hook)
    store.register_reload_hook(healthy_hook)
    store.register_reload_hook(healthy_hook)  # idempotent

    ok = store.reload(loader_fn=lambda: {"translate_timeout": 55})
    assert ok is True
    assert calls == ["broken", "healthy:55.0"]
    assert store.current().translation.translate_timeout == 55.0


def test_global_register_and_unregister_reload_hook():
    seen: list[int] = []

    def hook() -> None:
        seen.append(1)

    register_reload_hook(hook)
    unregister_reload_hook(hook)
    assert seen == []


def test_compat_proxy_monkeypatch_syncs_to_get_config(monkeypatch):
    import src.config.config as cfg

    monkeypatch.setattr(cfg, "TRANSLATE_TIMEOUT", 12)
    monkeypatch.setattr(cfg, "TRANSIENT_NETWORK_ALERT_THRESHOLD", 7, raising=False)
    snap = get_config()
    assert snap.translation.translate_timeout == 12.0
    assert snap.get_extra("TRANSIENT_NETWORK_ALERT_THRESHOLD") == 7


def test_batch1_translation_and_security_reload_effectiveness():
    """Reloading ConfigStore updates translation and security config consumers immediately."""
    from src.security import get_security_settings
    from src.translation.router import _model_timeout

    store = ConfigStore()
    store.reload(loader_fn=lambda: {"translate_timeout": 33})
    assert store.current().translation.translate_timeout == 33.0

    with override_config({"translate_timeout": 21, "security": {"rate_limit": {"api_per_minute": 88}}}):
        assert _model_timeout() == 21.0
        assert get_config().security.security["rate_limit"]["api_per_minute"] == 88
    assert get_security_settings() is not None


def test_get_config_paths_tuple_order_and_app_unpacking():
    """get_config_paths() returns (base_dir, config_path, example_path, schema_path)."""
    from pathlib import Path

    from src.config.store import get_config_paths

    base_dir, config_path, example_path, schema_path = get_config_paths()
    assert base_dir.is_dir()
    assert config_path.name == "config.json"
    assert config_path.parent == base_dir / "config"
    assert example_path.name == "config.example.json"
    assert schema_path.name == "config.schema.json"

    app_src = (Path(__file__).resolve().parents[1] / "src" / "app.py").read_text(encoding="utf-8")
    assert "get_config_paths()[0]" not in app_src
    assert "_, config_path, _, _ = get_config_paths()" in app_src
