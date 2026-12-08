import json
from pathlib import Path
import sys

import json5

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import config as cfg
from src.webui_modules import config_service, system_handlers


BASE_VALID_CONFIG = {
    "channels": {"napcat": False, "tg": False, "qq_official": False},
    "accounts": {
        "nogi_acc": {"auth": "web", "group": "nogizaka46"},
    },
    "monitor": [
        {"id": "1", "name": "冨里奈央", "account": "nogi_acc", "groups": [12345]},
    ],
}


def test_secret_whitelist_accepts_ai_provider_keys_and_rejects_arbitrary():
    assert config_service.validate_secret_values({"AI_PROVIDER_DEEPSEEK_API_KEY": "sk-test"}) == []
    assert config_service.validate_secret_values({"AI_PROVIDER_LOCAL_CPA_API_KEY": "cpa-123"}) == []
    errs = config_service.validate_secret_values({"RANDOM_UNSAFE_KEY": "abc"})
    assert errs


def test_default_provider_api_key_env():
    assert config_service.default_provider_api_key_env("local-cpa") == "AI_PROVIDER_LOCAL_CPA_API_KEY"
    assert config_service.default_provider_api_key_env("deepseek") == "AI_PROVIDER_DEEPSEEK_API_KEY"
    assert config_service.default_provider_api_key_env("my.custom--gateway_1") == "AI_PROVIDER_MY_CUSTOM_GATEWAY_1_API_KEY"
    assert config_service.default_provider_api_key_env("") == ""


def test_validate_ai_config_enforces_auth_mode_url_and_extra_headers():
    bad_cloud_keyless = {
        "ai_providers": [{
            "id": "openai_main", "name": "OpenAI", "preset": "openai",
            "protocol": "openai_responses", "base_url": "https://api.openai.com",
            "auth_mode": "none", "api_key_env": "", "enabled": True,
        }],
        "ai_routes": {},
    }
    assert any("auth_mode" in e or "免密钥" in e for e in config_service.validate_ai_config(bad_cloud_keyless))

    good_ollama = {
        "ai_providers": [{
            "id": "ollama", "name": "Ollama", "preset": "custom",
            "protocol": "openai_chat", "base_url": "http://127.0.0.1:11434",
            "auth_mode": "none", "api_key_env": "", "enabled": True, "use_proxy": "false",
        }],
        "ai_routes": {"message": [{"provider_id": "ollama", "model": "qwen2.5:14b", "thinking": "none", "enabled": True}]},
    }
    assert config_service.validate_ai_config(good_ollama) == []

    bad_header_and_cred_url = {
        "ai_providers": [{
            "id": "bad1", "name": "Bad", "preset": "custom",
            "protocol": "openai_chat", "base_url": "https://user:pass@example.com/v1",
            "auth_mode": "api_key", "api_key_env": "AI_PROVIDER_BAD1_API_KEY",
            "extra_headers": {"Authorization": "Bearer leak"},
        }],
        "ai_routes": {},
    }
    errs = config_service.validate_ai_config(bad_header_and_cred_url)
    assert len(errs) >= 2

    # Control characters & disallowed scheme & other forbidden auth headers
    bad_scheme_and_headers = {
        "ai_providers": [
            {
                "id": "bad_scheme", "name": "BadScheme", "preset": "custom",
                "protocol": "openai_chat", "base_url": "ftp://127.0.0.1:8317",
                "auth_mode": "api_key", "api_key_env": "AI_PROVIDER_BAD_SCHEME_API_KEY",
                "extra_headers": {"x-api-key": "secret", "X-Goog-Api-Key": "secret2", "api-key": "s3", "Cookie": "a=b"},
            },
            {
                "id": "bad_ctrl", "name": "BadCtrl", "preset": "custom",
                "protocol": "openai_chat", "base_url": "http://127.0.0.1:8317/\r\nX-Injected: 1",
                "auth_mode": "api_key", "api_key_env": "UNSAFE_ENV_NAME",
            },
        ],
        "ai_routes": {},
    }
    errs2 = config_service.validate_ai_config(bad_scheme_and_headers)
    assert len(errs2) >= 6


def test_validate_config_accepts_valid_ai_config_and_rejects_bad_refs_or_duplicates():
    valid = json.loads(json.dumps(BASE_VALID_CONFIG))
    valid["ai_providers"] = [
        {
            "id": "gemini_primary",
            "name": "Google Gemini (主)",
            "preset": "gemini",
            "protocol": "gemini",
            "base_url": "https://generativelanguage.googleapis.com",
            "models_endpoint": "/v1beta/models?pageSize=1000",
            "auth_mode": "api_key",
            "api_key_env": "GEMINI_PRIMARY_API_KEY",
            "enabled": True,
            "use_proxy": "auto",
            "extra_headers": {},
        },
        {
            "id": "local-cpa",
            "name": "Local CPA",
            "preset": "custom",
            "protocol": "openai_responses",
            "base_url": "http://host.docker.internal:8317",
            "models_endpoint": "/v1/models",
            "auth_mode": "api_key",
            "api_key_env": "AI_PROVIDER_LOCAL_CPA_API_KEY",
            "enabled": True,
            "use_proxy": "false",
            "extra_headers": {"X-Title": "sakamichi-push"},
        },
        {
            "id": "ollama",
            "name": "Ollama",
            "preset": "custom",
            "protocol": "openai_chat",
            "base_url": "http://ollama:11434",
            "auth_mode": "none",
            "api_key_env": "",
            "enabled": True,
            "use_proxy": "false",
        },
    ]
    valid["ai_routes"] = {
        "message": [{"provider_id": "gemini_primary", "model": "gemini-2.5-flash-lite", "thinking": "auto", "enabled": True}],
        "blog": [{"provider_id": "local-cpa", "model": "gpt-5.6-luna", "thinking": "low", "enabled": True}],
        "chat": [{"provider_id": "ollama", "model": "qwen2.5:14b", "thinking": "none", "enabled": True}],
        "tagging": [{"provider_id": "gemini_primary", "model": "gemini-2.5-flash-lite", "thinking": "none", "enabled": True}],
        "voice": [{"provider_id": "gemini_primary", "model": "gemini-2.5-flash", "thinking": "none", "enabled": True}],
    }
    assert config_service.validate_config(valid) == []

    # Unknown provider_id in ai_routes
    bad_ref = json.loads(json.dumps(valid))
    bad_ref["ai_routes"]["chat"] = [{"provider_id": "missing_provider", "model": "gpt-4o", "enabled": True}]
    errs_ref = config_service.validate_config(bad_ref)
    assert any("missing_provider" in e for e in errs_ref)

    # Duplicate ai_providers[].id
    dup_id = json.loads(json.dumps(valid))
    dup_id["ai_providers"].append({
        "id": "ollama",
        "name": "Ollama 2",
        "preset": "custom",
        "protocol": "openai_chat",
        "base_url": "http://127.0.0.1:11434",
        "auth_mode": "none",
        "api_key_env": "",
    })
    errs_dup = config_service.validate_config(dup_id)
    assert any("ollama" in e and "重复" in e for e in errs_dup)


def test_redact_and_restore_legacy_cpa_api_key():
    raw = {"napcat_ai_chat": {"enabled": True, "cpa_api_key": "sk-secret-cpa-123456"}}
    redacted = config_service.redact_sensitive_config(raw)
    assert redacted["napcat_ai_chat"]["cpa_api_key"] != "sk-secret-cpa-123456"
    assert "****" in redacted["napcat_ai_chat"]["cpa_api_key"]
    restored = config_service.restore_sensitive_config(redacted, raw)
    assert restored["napcat_ai_chat"]["cpa_api_key"] == "sk-secret-cpa-123456"


def test_env_status_reports_ai_providers_without_leaking_values(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER_DEEPSEEK_API_KEY", "sk-ds-secret")
    raw = {
        "ai_providers": [
            {"id": "deepseek", "preset": "deepseek", "protocol": "anthropic_messages", "base_url": "https://api.deepseek.com", "auth_mode": "api_key", "api_key_env": "AI_PROVIDER_DEEPSEEK_API_KEY"},
            {"id": "ollama", "preset": "custom", "protocol": "openai_chat", "base_url": "http://127.0.0.1:11434", "auth_mode": "none", "api_key_env": ""},
        ]
    }
    st = system_handlers.env_status(raw)
    assert st["ai_providers"]["deepseek"]["configured"] is True
    assert st["ai_providers"]["deepseek"]["env_key"] == "AI_PROVIDER_DEEPSEEK_API_KEY"
    assert st["ai_providers"]["deepseek"]["auth_mode"] == "api_key"
    assert st["ai_providers"]["deepseek"]["cooling_remaining"] == 0
    assert st["ai_providers"]["ollama"]["configured"] is True
    assert st["ai_providers"]["ollama"]["auth_mode"] == "none"
    assert st["ai_providers"]["ollama"]["cooling_remaining"] == 0
    assert "sk-ds-secret" not in str(st)


def test_env_status_handles_optional_provider_cooldown(monkeypatch):
    from src import translator as translator_mod

    monkeypatch.setenv("AI_PROVIDER_DEEPSEEK_API_KEY", "sk-ds-secret")
    monkeypatch.setattr(
        translator_mod,
        "provider_auth_cooldown_remaining",
        lambda pid: 12.2 if pid == "deepseek" else 0.0,
        raising=False,
    )
    raw = {
        "ai_providers": [
            {"id": "deepseek", "preset": "deepseek", "protocol": "anthropic_messages", "base_url": "https://api.deepseek.com", "auth_mode": "api_key", "api_key_env": "AI_PROVIDER_DEEPSEEK_API_KEY"},
        ]
    }
    st = system_handlers.env_status(raw)
    assert st["ai_providers"]["deepseek"]["cooling_remaining"] == 13


def test_config_reload_clears_provider_auth_cooldown_if_present(monkeypatch):
    from src import translator as translator_mod

    called = {"count": 0}
    monkeypatch.setattr(
        translator_mod,
        "clear_provider_auth_cooldown",
        lambda: called.__setitem__("count", called["count"] + 1),
        raising=False,
    )
    assert cfg.reload() is True
    assert called["count"] == 1


def test_config_module_has_ai_providers_and_ai_routes_defaults():
    assert cfg._DEFAULTS["ai_providers"] == []
    assert cfg._DEFAULTS["ai_routes"] == {}
    assert "ai_providers" in cfg._CONTAINER_KEYS
    assert "ai_routes" in cfg._CONTAINER_KEYS
    assert hasattr(cfg, "AI_PROVIDERS")
    assert hasattr(cfg, "AI_ROUTES")
    assert isinstance(cfg.AI_PROVIDERS, list)
    assert isinstance(cfg.AI_ROUTES, dict)


def test_serialize_and_example_config_support_ai_fields():
    example_path = Path(__file__).resolve().parent.parent / "config" / "config.example.json"
    example_raw = json5.loads(example_path.read_text(encoding="utf-8"))
    assert config_service.validate_config(example_raw) == []
    assert "ai_providers" in example_raw
    assert "ai_routes" in example_raw

    sample = json.loads(json.dumps(BASE_VALID_CONFIG))
    sample["ai_providers"] = [
        {"id": "ollama", "name": "Ollama", "preset": "custom", "protocol": "openai_chat", "base_url": "http://127.0.0.1:11434", "auth_mode": "none", "api_key_env": ""},
    ]
    sample["ai_routes"] = {
        "message": [{"provider_id": "ollama", "model": "qwen2.5:14b", "thinking": "none", "enabled": True}],
    }
    serialized = config_service.serialize_config(sample)
    assert json5.loads(serialized) == sample


def test_validate_ai_config_chat_path_use_proxy_and_extra_forbidden_headers():
    valid = json.loads(json.dumps(BASE_VALID_CONFIG))
    valid["ai_providers"] = [
        {
            "id": "custom_gw",
            "name": "Custom GW",
            "preset": "custom",
            "protocol": "openai_chat",
            "base_url": "http://127.0.0.1:8317",
            "chat_path": "/custom/v1/chat/completions",
            "models_endpoint": "/custom/v1/models",
            "auth_mode": "none",
            "api_key_env": "",
            "use_proxy": False,
        },
    ]
    assert config_service.validate_config(valid) == []

    # Case-insensitive string & boolean use_proxy accepted by validate_ai_config
    for proxy_val in ("AUTO", "True", "FALSE", True, False):
        cfg_item = {
            "ai_providers": [{
                "id": "p_proxy",
                "preset": "custom",
                "protocol": "openai_chat",
                "base_url": "http://127.0.0.1:11434",
                "auth_mode": "none",
                "use_proxy": proxy_val,
            }]
        }
        assert config_service.validate_ai_config(cfg_item) == []

    # Invalid chat_path & newly aligned forbidden headers rejected
    bad = {
        "ai_providers": [{
            "id": "p_bad",
            "preset": "custom",
            "protocol": "openai_chat",
            "base_url": "http://127.0.0.1:11434",
            "chat_path": "ftp://evil.example/chat",
            "models_endpoint": "//evil.example/models",
            "auth_mode": "none",
            "extra_headers": {
                "Proxy-Authorization": "Basic 123",
                "Set-Cookie": "a=b",
                "Host": "evil.example",
                "Content-Length": "42",
                "Transfer-Encoding": "chunked",
            },
        }]
    }
    errs = config_service.validate_ai_config(bad)
    assert len(errs) >= 7

