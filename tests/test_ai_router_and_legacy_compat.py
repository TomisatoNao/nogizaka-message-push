"""Tests for unified multi-provider router, cooldowns, legacy virtual synthesis, and Gemini thinkingConfig."""

from __future__ import annotations

import pytest

from src.config import config as cfg
from src.translation import providers as providers_mod
from src.translation import router


@pytest.fixture(autouse=True)
def _reset_router_state():
    router.clear_all_model_cooldowns()
    router.clear_primary_key_cooldown()
    if hasattr(router, "clear_provider_auth_cooldown"):
        router.clear_provider_auth_cooldown()
    providers_mod._UNSUPPORTED_THINKING_MODELS.clear()
    providers_mod._UNSUPPORTED_JSON_MODE_MODELS.clear()
    yield
    router.clear_all_model_cooldowns()
    router.clear_primary_key_cooldown()
    if hasattr(router, "clear_provider_auth_cooldown"):
        router.clear_provider_auth_cooldown()
    providers_mod._UNSUPPORTED_THINKING_MODELS.clear()
    providers_mod._UNSUPPORTED_JSON_MODE_MODELS.clear()


def test_legacy_mode_synthesizes_live_providers_and_never_revives_cpa(monkeypatch):
    monkeypatch.setattr(cfg, "AI_PROVIDERS", [], raising=False)
    monkeypatch.setattr(cfg, "AI_ROUTES", {}, raising=False)
    monkeypatch.setattr(cfg, "GEMINI_PRIMARY_API_KEY", "pk-primary", raising=False)
    monkeypatch.setattr(cfg, "GEMINI_API_KEY", "gk-default", raising=False)
    monkeypatch.setattr(cfg, "ZHIPU_API_KEY", "zk-zhipu", raising=False)
    monkeypatch.setattr(
        cfg,
        "NAPCAT_AI_CHAT",
        {
            "enabled": True,
            "cpa_base_url": "http://127.0.0.1:8317",
            "cpa_api_key": "sk-unused-cpa",
            "cpa_model": "gpt-5.6-luna",
            "cpa_endpoint": "/v1/chat/completions",
        },
        raising=False,
    )
    monkeypatch.setattr(
        cfg,
        "GEMINI_PRIMARY_MODELS",
        [
            {
                "name": "gemini-4-neon",
                "url": "https://generativelanguage.googleapis.com/v1beta/models/gemini-4-neon:generateContent",
            },
        ],
        raising=False,
    )
    monkeypatch.setattr(
        cfg,
        "GEMINI_MODELS",
        [
            {
                "name": "gemini-2.5-flash-lite",
                "url": "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-lite:generateContent",
            },
            {
                "name": "gemini-3.5-flash",
                "url": "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash:generateContent",
            },
            {
                "name": "glm-4-flash",
                "url": "https://open.bigmodel.cn/api/paas/v4/chat/completions",
            },
        ],
        raising=False,
    )
    monkeypatch.setattr(cfg, "GEMINI_BLOG_MODELS", [], raising=False)
    monkeypatch.setattr(cfg, "GEMINI_PRIMARY_BLOG_MODELS", [], raising=False)
    monkeypatch.setattr(
        cfg,
        "GEMINI_TAG_MODELS",
        [
            {
                "name": "gemini-3.5-flash-lite",
                "url": "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent",
            },
        ],
        raising=False,
    )

    resolved, is_legacy = router.resolve_providers()
    assert is_legacy is True
    assert [p.id for p in resolved] == [
        "legacy_gemini_primary",
        "legacy_gemini",
        "legacy_zhipu",
    ]
    zhipu = resolved[2]
    assert zhipu.protocol == "openai_chat"
    assert zhipu.base_url == "https://open.bigmodel.cn/api/paas/v4"
    assert zhipu.api_key == "zk-zhipu"
    assert all("cpa" not in p.id for p in resolved)

    # Message preserves exact legacy priority order
    msg_routes = router.resolve_scenario_routes("message")
    assert [(c.provider.id, c.model) for c in msg_routes] == [
        ("legacy_gemini_primary", "gemini-4-neon"),
        ("legacy_gemini", "gemini-2.5-flash-lite"),
        ("legacy_gemini", "gemini-3.5-flash"),
        ("legacy_zhipu", "glm-4-flash"),
    ]

    # Blog reorders default Gemini models by quality priority while keeping primary first
    blog_routes = router.resolve_scenario_routes("blog")
    assert [(c.provider.id, c.model) for c in blog_routes] == [
        ("legacy_gemini_primary", "gemini-4-neon"),
        ("legacy_gemini", "gemini-3.5-flash"),
        ("legacy_gemini", "gemini-2.5-flash-lite"),
        ("legacy_zhipu", "glm-4-flash"),
    ]

    # Chat never includes cpa_model
    chat_routes = router.resolve_scenario_routes("chat")
    assert all(c.model != "gpt-5.6-luna" and "cpa" not in c.provider.id for c in chat_routes)
    assert [(c.provider.id, c.model) for c in chat_routes] == [
        ("legacy_gemini_primary", "gemini-4-neon"),
        ("legacy_gemini", "gemini-2.5-flash-lite"),
        ("legacy_gemini", "gemini-3.5-flash"),
        ("legacy_zhipu", "glm-4-flash"),
    ]

    # Voice includes Gemini-protocol routes only (skips zhipu)
    voice_routes = router.resolve_scenario_routes("voice")
    assert all(c.provider.protocol == "gemini" for c in voice_routes)
    assert [(c.provider.id, c.model) for c in voice_routes] == [
        ("legacy_gemini_primary", "gemini-4-neon"),
        ("legacy_gemini", "gemini-2.5-flash-lite"),
        ("legacy_gemini", "gemini-3.5-flash"),
    ]

    # Tagging uses GEMINI_TAG_MODELS in legacy mode
    tag_routes = router.resolve_scenario_routes("tagging")
    assert [(c.provider.id, c.model) for c in tag_routes] == [
        ("legacy_gemini", "gemini-3.5-flash-lite"),
    ]


def test_legacy_chat_prepends_default_primary_models_when_primary_list_empty(monkeypatch):
    monkeypatch.setattr(cfg, "AI_PROVIDERS", [], raising=False)
    monkeypatch.setattr(cfg, "AI_ROUTES", {}, raising=False)
    monkeypatch.setattr(cfg, "GEMINI_PRIMARY_API_KEY", "pk-primary", raising=False)
    monkeypatch.setattr(cfg, "GEMINI_API_KEY", "gk-default", raising=False)
    monkeypatch.setattr(cfg, "ZHIPU_API_KEY", "", raising=False)
    monkeypatch.setattr(cfg, "GEMINI_PRIMARY_MODELS", [], raising=False)
    monkeypatch.setattr(
        cfg,
        "GEMINI_MODELS",
        [
            {
                "name": "gemini-2.5-flash",
                "url": "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent",
            },
        ],
        raising=False,
    )

    chat_routes = router.resolve_scenario_routes("chat")
    assert [c.model for c in chat_routes] == [
        "gemini-4-neon",
        "gemini-4-argon",
        "gemini-4-hydrogen",
        "gemini-2.5-flash",
    ]
    assert chat_routes[0].provider.id == "legacy_gemini_primary"


def test_explicit_providers_keyless_custom_active_and_unset_cloud_inactive(monkeypatch):
    monkeypatch.delenv("AI_PROVIDER_UNSET_OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("AI_PROVIDER_DEEPSEEK_API_KEY", "sk-ds-live")

    ai_providers = [
        {
            "id": "ollama",
            "name": "Local Ollama",
            "preset": "custom",
            "protocol": "openai_chat",
            "base_url": "http://127.0.0.1:11434",
            "auth_mode": "none",
            "api_key_env": "",
            "enabled": True,
        },
        {
            "id": "unset_openai",
            "name": "OpenAI (No Key)",
            "preset": "openai",
            "protocol": "openai_responses",
            "base_url": "https://api.openai.com",
            "auth_mode": "api_key",
            "api_key_env": "AI_PROVIDER_UNSET_OPENAI_API_KEY",
            "enabled": True,
        },
        {
            "id": "deepseek",
            "name": "DeepSeek",
            "preset": "deepseek",
            "protocol": "anthropic_messages",
            "base_url": "https://api.deepseek.com",
            "auth_mode": "api_key",
            "api_key_env": "AI_PROVIDER_DEEPSEEK_API_KEY",
            "enabled": True,
        },
        {
            "id": "disabled_ds",
            "name": "Disabled",
            "preset": "deepseek",
            "protocol": "anthropic_messages",
            "base_url": "https://api.deepseek.com",
            "auth_mode": "api_key",
            "api_key_env": "AI_PROVIDER_DEEPSEEK_API_KEY",
            "enabled": False,
        },
    ]
    monkeypatch.setattr(cfg, "AI_PROVIDERS", ai_providers, raising=False)
    monkeypatch.setattr(cfg, "GEMINI_API_KEY", "legacy-key-ignored", raising=False)

    resolved, is_legacy = router.resolve_providers()
    assert is_legacy is False
    assert [p.id for p in resolved] == ["ollama", "deepseek"]
    assert resolved[0].auth_mode == "none"
    assert resolved[0].api_key == ""
    assert resolved[1].api_key == "sk-ds-live"


def test_explicit_scenario_fallback_chains(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER_P_GEMINI_API_KEY", "gk-1")
    monkeypatch.setenv("AI_PROVIDER_P_OPENAI_API_KEY", "sk-1")

    monkeypatch.setattr(
        cfg,
        "AI_PROVIDERS",
        [
            {
                "id": "p_openai",
                "name": "OpenAI",
                "preset": "openai",
                "protocol": "openai_responses",
                "base_url": "https://api.openai.com",
                "auth_mode": "api_key",
                "api_key_env": "AI_PROVIDER_P_OPENAI_API_KEY",
            },
            {
                "id": "p_gemini",
                "name": "Gemini",
                "preset": "gemini",
                "protocol": "gemini",
                "base_url": "https://generativelanguage.googleapis.com",
                "auth_mode": "api_key",
                "api_key_env": "AI_PROVIDER_P_GEMINI_API_KEY",
            },
            {
                "id": "ollama",
                "name": "Ollama",
                "preset": "custom",
                "protocol": "openai_chat",
                "base_url": "http://127.0.0.1:11434",
                "auth_mode": "none",
            },
        ],
        raising=False,
    )
    monkeypatch.setattr(
        cfg,
        "AI_ROUTES",
        {
            "message": [
                {"provider_id": "p_openai", "model": "gpt-5-mini", "thinking": "none"},
                {"provider_id": "p_openai", "model": "text-embedding-3-small", "thinking": "none"},
                {"provider_id": "p_gemini", "model": "gemini-2.5-flash", "thinking": "auto"},
                {"provider_id": "ollama", "model": "qwen2.5:14b", "thinking": "none"},
            ],
            "blog": [
                {"provider_id": "p_gemini", "model": "gemini-2.5-flash", "thinking": "low"},
                {"provider_id": "p_gemini", "model": "gemini-3-flash-preview", "thinking": "auto"},
            ],
            # chat, voice, tagging intentionally omitted
        },
        raising=False,
    )
    # Legacy tag models exist, but explicit mode must NOT fall back to them
    monkeypatch.setattr(cfg, "GEMINI_API_KEY", "gk-legacy", raising=False)
    monkeypatch.setattr(
        cfg,
        "GEMINI_TAG_MODELS",
        [{"name": "gemini-3.5-flash-lite", "url": "https://example.com/tag"}],
        raising=False,
    )

    # Chat falls back to chat-capable entries in message (excludes embedding)
    chat_routes = router.resolve_scenario_routes("chat")
    assert [(c.provider.id, c.model) for c in chat_routes] == [
        ("p_openai", "gpt-5-mini"),
        ("p_gemini", "gemini-2.5-flash"),
        ("ollama", "qwen2.5:14b"),
    ]

    # Voice falls back to protocol=="gemini" in message then blog (deduplicated)
    voice_routes = router.resolve_scenario_routes("voice")
    assert [(c.provider.id, c.model) for c in voice_routes] == [
        ("p_gemini", "gemini-2.5-flash"),
        ("p_gemini", "gemini-3-flash-preview"),
    ]

    # Tagging is empty in explicit mode when ai_routes.tagging is omitted
    assert router.resolve_scenario_routes("tagging") == []

    # Blog falls back to message when ai_routes.blog is empty
    monkeypatch.setattr(
        cfg,
        "AI_ROUTES",
        {
            "message": [
                {"provider_id": "ollama", "model": "qwen2.5:14b", "thinking": "none"},
            ],
            "blog": [],
        },
        raising=False,
    )
    blog_fallback = router.resolve_scenario_routes("blog")
    assert [(c.provider.id, c.model) for c in blog_fallback] == [("ollama", "qwen2.5:14b")]


def test_provider_auth_cooldown_skips_all_sibling_models_but_preserves_other_providers(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER_P1_API_KEY", "k1")
    monkeypatch.setenv("AI_PROVIDER_P2_API_KEY", "k2")
    monkeypatch.setattr(
        cfg,
        "AI_PROVIDERS",
        [
            {
                "id": "p1",
                "name": "Provider 1",
                "preset": "openai",
                "protocol": "openai_responses",
                "base_url": "https://api.openai.com",
                "auth_mode": "api_key",
                "api_key_env": "AI_PROVIDER_P1_API_KEY",
            },
            {
                "id": "p2",
                "name": "Provider 2",
                "preset": "deepseek",
                "protocol": "anthropic_messages",
                "base_url": "https://api.deepseek.com",
                "auth_mode": "api_key",
                "api_key_env": "AI_PROVIDER_P2_API_KEY",
            },
        ],
        raising=False,
    )
    monkeypatch.setattr(
        cfg,
        "AI_ROUTES",
        {
            "message": [
                {"provider_id": "p1", "model": "m1"},
                {"provider_id": "p1", "model": "m2"},
                {"provider_id": "p2", "model": "m3"},
            ],
        },
        raising=False,
    )

    assert [c.cooldown_key for c in router.resolve_scenario_routes("message")] == [
        "p1:m1",
        "p1:m2",
        "p2:m3",
    ]

    router.mark_provider_auth_cooldown("p1", seconds=300.0, reason="HTTP 401")
    assert router.is_provider_auth_cooling("p1") is True
    assert router.provider_auth_cooldown_remaining("p1") > 0.0
    assert router.is_provider_auth_cooling("p2") is False

    # Both sibling models on p1 are skipped; p2 remains
    after_auth = router.resolve_scenario_routes("message")
    assert [c.cooldown_key for c in after_auth] == ["p2:m3"]

    # Clearing restores p1
    router.clear_provider_auth_cooldown("p1")
    assert router.is_provider_auth_cooling("p1") is False
    assert router.provider_auth_cooldown_remaining("p1") == 0.0
    assert [c.cooldown_key for c in router.resolve_scenario_routes("message")] == [
        "p1:m1",
        "p1:m2",
        "p2:m3",
    ]


def test_model_cooldown_demotes_only_single_model_keeping_siblings_healthy(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER_P1_API_KEY", "k1")
    monkeypatch.setenv("AI_PROVIDER_P2_API_KEY", "k2")
    monkeypatch.setattr(
        cfg,
        "AI_PROVIDERS",
        [
            {
                "id": "p1",
                "preset": "openai",
                "protocol": "openai_responses",
                "base_url": "https://api.openai.com",
                "auth_mode": "api_key",
                "api_key_env": "AI_PROVIDER_P1_API_KEY",
            },
            {
                "id": "p2",
                "preset": "deepseek",
                "protocol": "anthropic_messages",
                "base_url": "https://api.deepseek.com",
                "auth_mode": "api_key",
                "api_key_env": "AI_PROVIDER_P2_API_KEY",
            },
        ],
        raising=False,
    )
    monkeypatch.setattr(
        cfg,
        "AI_ROUTES",
        {
            "message": [
                {"provider_id": "p1", "model": "m1"},
                {"provider_id": "p1", "model": "m2"},
                {"provider_id": "p2", "model": "m3"},
            ],
        },
        raising=False,
    )

    router.mark_model_cooldown("p1:m1", seconds=60.0, reason="HTTP 429")
    ordered = router.resolve_scenario_routes("message")
    # p1:m2 and p2:m3 stay healthy in front; only p1:m1 is demoted to the tail
    assert [c.cooldown_key for c in ordered] == ["p1:m2", "p2:m3", "p1:m1"]


def test_primary_key_cooldown_synced_with_legacy_gemini_primary_provider_cooldown():
    assert router.is_primary_key_cooling() is False
    assert router.is_provider_auth_cooling("legacy_gemini_primary") is False
    assert router.provider_auth_cooldown_remaining("legacy_gemini_primary") == 0.0

    # Mark via legacy API -> reflected in new provider API
    router.mark_primary_key_cooldown(180.0, reason="HTTP 403")
    assert router.is_primary_key_cooling() is True
    assert router.is_provider_auth_cooling("legacy_gemini_primary") is True
    assert router.provider_auth_cooldown_remaining("legacy_gemini_primary") > 100.0
    assert router.primary_key_cooldown_remaining() > 100.0

    # Clear via legacy API -> clears new provider API too
    router.clear_primary_key_cooldown()
    assert router.is_primary_key_cooling() is False
    assert router.is_provider_auth_cooling("legacy_gemini_primary") is False
    assert router.provider_auth_cooldown_remaining("legacy_gemini_primary") == 0.0

    # Mark via new provider API -> reflected in legacy API
    router.mark_provider_auth_cooldown("legacy_gemini_primary", 240.0, reason="HTTP 401")
    assert router.is_primary_key_cooling() is True
    assert router.primary_key_cooldown_remaining() > 100.0

    # Clear all via clear_provider_auth_cooldown(None) -> clears legacy too
    router.clear_provider_auth_cooldown()
    assert router.is_primary_key_cooling() is False
    assert router.primary_key_cooldown_remaining() == 0.0


def test_providers_build_gemini_generation_config_uses_thinking_level_for_gemini_3_and_4():
    cfg_3_flash = providers_mod._build_gemini_generation_config(
        "gemini-3-flash-preview", max_output_tokens=2048
    )
    assert cfg_3_flash["thinkingConfig"] == {"thinkingLevel": "minimal"}

    cfg_35_flash = providers_mod._build_gemini_generation_config(
        "gemini-3.5-flash", max_output_tokens=2048
    )
    assert cfg_35_flash["thinkingConfig"] == {"thinkingLevel": "minimal"}

    cfg_4_neon = providers_mod._build_gemini_generation_config(
        "gemini-4-neon", max_output_tokens=2048
    )
    assert cfg_4_neon["thinkingConfig"] == {"thinkingLevel": "low"}

    cfg_25_flash = providers_mod._build_gemini_generation_config(
        "gemini-2.5-flash", max_output_tokens=2048
    )
    assert cfg_25_flash["thinkingConfig"] == {"thinkingBudget": 0}

    cfg_25_pro = providers_mod._build_gemini_generation_config(
        "gemini-2.5-pro", max_output_tokens=2048
    )
    assert cfg_25_pro["thinkingConfig"] == {"thinkingBudget": 128}

    cfg_20 = providers_mod._build_gemini_generation_config(
        "gemini-2.0-flash", max_output_tokens=2048
    )
    assert "thinkingConfig" not in cfg_20


def test_resolve_providers_accepts_raw_config_and_all_cooling_fallback(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER_P1_API_KEY", "k1")
    raw = {
        "ai_providers": [
            {
                "id": "p1",
                "preset": "openai",
                "protocol": "openai_chat",
                "base_url": "https://api.openai.com",
                "auth_mode": "api_key",
                "api_key_env": "AI_PROVIDER_P1_API_KEY",
            },
            {
                "id": "local_ollama",
                "preset": "custom",
                "protocol": "openai_chat",
                "base_url": "http://127.0.0.1:11434",
                "auth_mode": "none",
            },
        ]
    }
    resolved, is_legacy = router.resolve_providers(raw_config=raw)
    assert is_legacy is False
    assert [p.id for p in resolved] == ["p1", "local_ollama"]

    # Explicit get_chat_candidate_models + all-models-cooling fallback
    monkeypatch.setattr(cfg, "AI_PROVIDERS", raw["ai_providers"], raising=False)
    monkeypatch.setattr(
        cfg,
        "AI_ROUTES",
        {
            "message": [
                {"provider_id": "p1", "model": "gpt-4o-mini"},
                {"provider_id": "local_ollama", "model": "qwen2.5:14b"},
            ]
        },
        raising=False,
    )
    router.mark_model_cooldown("p1:gpt-4o-mini", 60.0)
    router.mark_model_cooldown("local_ollama:qwen2.5:14b", 60.0)
    # All cooling -> still returns all candidates in original order as fallback
    fallback = router.resolve_scenario_routes("message")
    assert [c.cooldown_key for c in fallback] == ["p1:gpt-4o-mini", "local_ollama:qwen2.5:14b"]

    chat_dicts = router.get_chat_candidate_models()
    assert [d["cooldown_key"] for d in chat_dicts] == ["p1:gpt-4o-mini", "local_ollama:qwen2.5:14b"]


def test_zero_quota_429_triggers_long_6h_cooldown():
    assert router.is_zero_quota_error(
        429,
        "Quota exceeded for metric: generativelanguage.googleapis.com/generate_content_free_tier_requests, limit: 0, model: gemini-4-neon",
    ) is True
    assert router.is_zero_quota_error(429, "Quota exceeded, limit: 20") is False
    assert router.is_zero_quota_error(500, "limit: 0") is False

    router.mark_model_cooldown("gemini_default:gemini-4-neon", 60.0, reason="HTTP 429 (零配额 limit: 0)")
    snap = router.get_translator_cooldown_snapshot()
    entry = next(m for m in snap["models"] if m["name"] == "gemini_default:gemini-4-neon")
    assert entry["remaining_seconds"] >= 21000
    assert "零配额" in entry["reason"]


def test_disabling_provider_blocks_all_its_models_across_all_5_scenarios_without_legacy_fallback(monkeypatch):
    monkeypatch.setenv("GEMINI_PRIMARY_API_KEY", "legacy-primary-should-not-leak")
    monkeypatch.setenv("GEMINI_API_KEY", "legacy-default-should-not-leak")
    monkeypatch.setenv("AI_PROVIDER_P1_API_KEY", "sk-p1")
    monkeypatch.setenv("AI_PROVIDER_P2_API_KEY", "sk-p2")

    raw_providers = [
        {
            "id": "p1",
            "name": "Disabled Provider",
            "preset": "gemini",
            "protocol": "gemini",
            "base_url": "https://generativelanguage.googleapis.com",
            "auth_mode": "api_key",
            "api_key_env": "AI_PROVIDER_P1_API_KEY",
            "enabled": False,
        },
        {
            "id": "p2",
            "name": "Active Provider",
            "preset": "deepseek",
            "protocol": "anthropic_messages",
            "base_url": "https://api.deepseek.com",
            "auth_mode": "api_key",
            "api_key_env": "AI_PROVIDER_P2_API_KEY",
            "enabled": True,
        },
    ]
    monkeypatch.setattr(cfg, "AI_PROVIDERS", raw_providers, raising=False)
    monkeypatch.setattr(
        cfg,
        "AI_ROUTES",
        {
            "message": [
                {"provider_id": "p1", "model": "gemini-4-neon", "enabled": True},
                {"provider_id": "p2", "model": "deepseek-chat", "enabled": True},
            ],
            "blog": [
                {"provider_id": "p1", "model": "gemini-4-neon", "enabled": True},
                {"provider_id": "p2", "model": "deepseek-chat", "enabled": True},
            ],
            "chat": [
                {"provider_id": "p1", "model": "gemini-4-neon", "enabled": True},
                {"provider_id": "p2", "model": "deepseek-chat", "enabled": True},
            ],
            "tagging": [
                {"provider_id": "p1", "model": "gemini-2.5-flash", "enabled": True},
            ],
            "voice": [
                {"provider_id": "p1", "model": "gemini-2.5-flash", "enabled": True},
            ],
        },
        raising=False,
    )

    for scenario in ("message", "blog", "chat"):
        cands = router.resolve_scenario_routes(scenario)
        assert [c.cooldown_key for c in cands] == ["p2:deepseek-chat"]

    # Tagging and voice had only disabled p1 models -> p1 must never appear
    assert all(c.provider.id != "p1" for c in router.resolve_scenario_routes("tagging"))
    assert all(c.provider.id != "p1" for c in router.resolve_scenario_routes("voice"))

    # Disabling ALL providers must stay in explicit mode (no silent fallback to legacy env keys)
    all_disabled = [dict(p, enabled=False) for p in raw_providers]
    monkeypatch.setattr(cfg, "AI_PROVIDERS", all_disabled, raising=False)
    provs, is_legacy = router.resolve_providers()
    assert provs == []
    assert is_legacy is False
    assert router.resolve_scenario_routes("message") == []


def test_explicit_voice_falls_back_when_configured_voice_routes_lack_audio_capability(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER_RELAY_API_KEY", "k-relay")
    monkeypatch.setenv("AI_PROVIDER_DS_API_KEY", "k-ds")
    monkeypatch.setenv("AI_PROVIDER_GEM_API_KEY", "k-gem")
    monkeypatch.setattr(
        cfg,
        "AI_PROVIDERS",
        [
            {
                "id": "relay",
                "name": "Relay",
                "preset": "custom",
                "protocol": "openai_chat",
                "base_url": "https://relay.example.com/v1",
                "auth_mode": "api_key",
                "api_key_env": "AI_PROVIDER_RELAY_API_KEY",
                "enabled": True,
            },
            {
                "id": "deepseek",
                "name": "DeepSeek",
                "preset": "deepseek",
                "protocol": "anthropic_messages",
                "base_url": "https://api.deepseek.com",
                "auth_mode": "api_key",
                "api_key_env": "AI_PROVIDER_DS_API_KEY",
                "enabled": True,
            },
            {
                "id": "gem",
                "name": "Gemini",
                "preset": "gemini",
                "protocol": "gemini",
                "base_url": "https://generativelanguage.googleapis.com",
                "auth_mode": "api_key",
                "api_key_env": "AI_PROVIDER_GEM_API_KEY",
                "enabled": True,
            },
        ],
        raising=False,
    )
    monkeypatch.setattr(
        cfg,
        "AI_ROUTES",
        {
            "message": [
                {"provider_id": "relay", "model": "deepseek-v4-1-flash-1017", "enabled": True},
                {"provider_id": "deepseek", "model": "deepseek-flash", "enabled": True},
            ],
            "blog": [
                {"provider_id": "gem", "model": "gemini-2.5-flash", "enabled": True},
            ],
            "voice": [
                {"provider_id": "relay", "model": "deepseek-v4-1-flash-1017", "enabled": True},
            ],
        },
        raising=False,
    )

    cands = router.resolve_scenario_routes("voice")
    assert [(c.provider.id, c.model) for c in cands] == [
        ("deepseek", "deepseek-flash"),
        ("gem", "gemini-2.5-flash"),
    ]


def test_provider_auth_cooldown_escalates_exponentially_and_resets_on_clear():
    expected_windows = [600.0, 1200.0, 2400.0, 3600.0, 3600.0]
    for expected in expected_windows:
        router.mark_provider_auth_cooldown("aliyun_test", seconds=600.0, reason="HTTP 403")
        rem = router.provider_auth_cooldown_remaining("aliyun_test")
        assert expected - 5.0 < rem <= expected

    router.clear_provider_auth_cooldown("aliyun_test")
    assert router.provider_auth_cooldown_remaining("aliyun_test") == 0.0
    router.mark_provider_auth_cooldown("aliyun_test", seconds=600.0, reason="HTTP 403")
    rem_after_reset = router.provider_auth_cooldown_remaining("aliyun_test")
    assert 595.0 < rem_after_reset <= 600.0


def test_model_transient_cooldown_escalates_and_resets_on_clear():
    expected_windows = [60.0, 120.0, 240.0, 480.0, 600.0, 600.0]
    for expected in expected_windows:
        router.mark_model_cooldown("qny:z-ai/glm-5.4", seconds=60.0, reason="响应超时")
        snap = router.get_translator_cooldown_snapshot()
        entry = next(m for m in snap["models"] if m["name"] == "qny:z-ai/glm-5.4")
        assert expected - 5.0 < entry["remaining_seconds"] <= expected + 1.0

    router.clear_model_cooldown("qny:z-ai/glm-5.4")
    router.mark_model_cooldown("qny:z-ai/glm-5.4", seconds=60.0, reason="响应超时")
    snap_reset = router.get_translator_cooldown_snapshot()
    entry_reset = next(m for m in snap_reset["models"] if m["name"] == "qny:z-ai/glm-5.4")
    assert 55.0 < entry_reset["remaining_seconds"] <= 61.0


@pytest.mark.asyncio
async def test_blog_translation_caps_early_candidate_timeout_to_preserve_fallback_headroom(monkeypatch):
    import json
    import time

    from src import translator
    from src.translation.types import ResolvedProvider

    monkeypatch.setattr(translator, "_model_timeout", lambda: 90.0)
    monkeypatch.setattr(cfg, "GEMINI_MIN_INTERVAL", 0.0, raising=False)
    monkeypatch.setattr(translator, "_limiter", None)

    def _make_cand(pid: str, model: str):
        prov = ResolvedProvider(
            id=pid,
            name=pid,
            preset="openai",
            protocol="openai_chat",
            base_url="https://example.invalid/v1",
            api_key="test-key",
            auth_mode="api_key",
        )
        return router.RouteCandidate(
            provider=prov,
            model=model,
            thinking="none",
            cooldown_key=f"{pid}:{model}",
            label=f"{pid}:{model}",
            legacy_dict={"name": model, "provider_id": pid},
        )

    cands = [
        _make_cand("p1", "m1"),
        _make_cand("p2", "m2"),
        _make_cand("p3", "m3"),
    ]
    monkeypatch.setattr(translator, "_resolve_candidates_for_scenario", lambda _s: cands)

    seen_timeouts: list[tuple[str, float]] = []

    async def fake_invoke_text(_prov, model, **kwargs):
        seen_timeouts.append((model, float(kwargs["timeout"])))
        if model in ("m1", "m2"):
            raise TimeoutError("simulated timeout")
        return json.dumps({"0": "你好"}, ensure_ascii=False)

    monkeypatch.setattr(translator, "invoke_text", fake_invoke_text)

    deadline = time.monotonic() + 180.0
    parsed, used_model = await translator._do_translate_gemini_json(
        {"0": "こんにちは"},
        member_name="测试成员",
        group_type="nogizaka",
        deadline=deadline,
    )

    assert used_model == "m3"
    assert parsed == {"0": "你好"}
    assert [m for m, _ in seen_timeouts] == ["m1", "m2", "m3"]
    assert seen_timeouts[0][1] <= 45.0
    assert seen_timeouts[1][1] <= 60.0
    assert seen_timeouts[2][1] >= 80.0

