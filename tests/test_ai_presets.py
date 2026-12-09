import dataclasses
import pytest

from src.config import config as cfg
from src.translation import presets


def test_supported_protocols_and_all_presets_registered():
    assert presets.SUPPORTED_PROTOCOLS == (
        "openai_chat",
        "openai_responses",
        "anthropic_messages",
        "gemini",
    )

    expected_specs = {
        "openai": (
            "OpenAI",
            "openai_responses",
            "https://api.openai.com",
            "/v1/responses",
            "/v1/models",
            "bearer",
            "bearer",
            True,
            False,
        ),
        "claude": (
            "Claude (Anthropic)",
            "anthropic_messages",
            "https://api.anthropic.com",
            "/v1/messages",
            "/v1/models",
            "x-api-key-anthropic",
            "x-api-key-anthropic",
            True,
            False,
        ),
        "gemini": (
            "Google Gemini",
            "gemini",
            "https://generativelanguage.googleapis.com",
            "/v1beta/models/{model}:generateContent",
            "/v1beta/models?pageSize=1000",
            "x-goog-api-key",
            "x-goog-api-key",
            True,
            True,
        ),
        "deepseek": (
            "DeepSeek",
            "anthropic_messages",
            "https://api.deepseek.com",
            "/anthropic/v1/messages",
            "/models",
            "x-api-key",
            "bearer",
            False,
            False,
        ),
        "glm": (
            "智谱 GLM",
            "anthropic_messages",
            "https://open.bigmodel.cn",
            "/api/anthropic/v1/messages",
            "/api/paas/v4/models",
            "x-api-key",
            "bearer",
            True,
            False,
        ),
        "qwen": (
            "通义千问 Qwen",
            "anthropic_messages",
            "https://dashscope.aliyuncs.com",
            "/apps/anthropic/v1/messages",
            "/compatible-mode/v1/models",
            "x-api-key",
            "bearer",
            True,
            False,
        ),
        "kimi": (
            "Kimi (Moonshot)",
            "anthropic_messages",
            "https://api.moonshot.cn",
            "/anthropic/v1/messages",
            "/v1/models",
            "bearer-anthropic",
            "bearer-anthropic",
            True,
            False,
        ),
        "grok": (
            "xAI Grok",
            "openai_responses",
            "https://api.x.ai",
            "/v1/responses",
            "/v1/models",
            "bearer",
            "bearer",
            True,
            False,
        ),
        "minimax": (
            "MiniMax",
            "anthropic_messages",
            "https://api.minimaxi.com",
            "/anthropic/v1/messages",
            "/v1/models",
            "x-api-key",
            "bearer",
            False,
            False,
        ),
        "mimo": (
            "小米 MiMo",
            "anthropic_messages",
            "https://api.xiaomimimo.com",
            "/anthropic/v1/messages",
            "/v1/models",
            "api-key",
            "api-key",
            False,
            False,
        ),
        "hunyuan": (
            "腾讯混元",
            "anthropic_messages",
            "https://tokenhub.tencentmaas.com",
            "/v1/messages",
            "/v1/models",
            "x-api-key",
            "bearer",
            True,
            False,
        ),
        "custom": (
            "自定义兼容渠道 (CPA / OneAPI / OpenRouter / Ollama)",
            "openai_chat",
            "",
            "",
            "/v1/models",
            "auto",
            "auto",
            True,
            False,
        ),
    }

    assert set(presets.PROVIDER_PRESETS.keys()) == set(expected_specs.keys())

    for pid, spec in expected_specs.items():
        p = presets.PROVIDER_PRESETS[pid]
        assert isinstance(p, presets.ProviderPreset)
        assert p.id == pid
        assert (
            p.name,
            p.default_protocol,
            p.default_base_url,
            p.default_chat_path,
            p.default_models_path,
            p.auth_header_style,
            p.models_auth_header_style,
            p.supports_vision,
            p.supports_audio,
        ) == spec
        assert p.default_protocol in presets.SUPPORTED_PROTOCOLS
        assert isinstance(p.description, str) and p.description

    with pytest.raises(dataclasses.FrozenInstanceError):
        presets.PROVIDER_PRESETS["openai"].name = "mutated"  # type: ignore[misc]

    payload = presets.list_presets_payload()
    assert len(payload) == 12
    assert [item["id"] for item in payload] == list(presets.PROVIDER_PRESETS.keys())
    required_keys = {
        "id",
        "name",
        "default_protocol",
        "default_base_url",
        "default_chat_path",
        "default_models_path",
        "auth_header_style",
        "models_auth_header_style",
        "supports_vision",
        "supports_audio",
        "description",
    }
    assert required_keys.issubset(set(payload[0].keys()))


def test_proxy_auto_bypasses_loopback_private_and_docker_hosts(monkeypatch):
    proxy = "http://127.0.0.1:7890"

    local_urls = [
        "http://127.0.0.1:8317/v1",
        "http://localhost:11434/v1",
        "http://[::1]:8317/v1",
        "http://host.docker.internal:8317/v1",
        "http://192.168.1.50:11434/v1",
        "http://10.0.0.8:8000/v1",
        "http://172.16.0.5:8000/v1",
        "http://169.254.1.10:8080/v1",
        "http://ollama:11434/v1",
    ]
    for url in local_urls:
        assert presets.is_private_or_loopback_host(url) is True, url
        assert presets.resolve_proxy_for_url(url, "auto", proxy) is None, url

    public_urls = [
        "https://api.openai.com/v1",
        "https://api.deepseek.com/anthropic/v1/messages",
        "https://generativelanguage.googleapis.com/v1beta/models",
        "https://8.8.8.8/v1",
    ]
    for url in public_urls:
        assert presets.is_private_or_loopback_host(url) is False, url
        assert presets.resolve_proxy_for_url(url, "auto", proxy) == proxy, url

    # Explicit overrides
    assert presets.resolve_proxy_for_url("https://api.openai.com/v1", "false", proxy) is None
    assert presets.resolve_proxy_for_url("http://127.0.0.1:8317/v1", "true", proxy) == proxy
    assert presets.resolve_proxy_for_url("https://api.openai.com/v1", "true", "") is None

    # Falls back to cfg.PROXY when global_proxy is None
    monkeypatch.setattr(cfg, "PROXY", "http://proxy.internal.test:8080", raising=False)
    assert presets.resolve_proxy_for_url("https://api.openai.com/v1", "auto") == "http://proxy.internal.test:8080"
    assert presets.resolve_proxy_for_url("http://127.0.0.1:8317/v1", "auto") is None


def test_gemini_thinking_distinguishes_25_budget_and_3_4_level():
    assert presets.gemini_thinking_config("gemini-2.5-flash", "none") == {"thinkingBudget": 0}
    assert presets.gemini_thinking_config("gemini-2.5-flash", "low") == {"thinkingBudget": 1024}
    assert presets.gemini_thinking_config("gemini-2.5-flash", "high") == {"thinkingBudget": 8192}
    assert presets.thinking_levels_for("gemini", "gemini", "gemini-2.5-flash") == ["none", "low", "high"]

    assert presets.gemini_thinking_config("models/gemini-2.5-pro", "none") == {"thinkingBudget": 128}
    assert presets.gemini_thinking_config("gemini-2.5-pro", "low") == {"thinkingBudget": 1024}
    assert presets.gemini_thinking_config("gemini-2.5-pro", "high") == {"thinkingBudget": 8192}
    assert presets.thinking_levels_for("gemini", "gemini", "gemini-2.5-pro") == ["none", "low", "high"]

    assert presets.gemini_thinking_config("gemini-3-flash-preview", "none") == {"thinkingLevel": "minimal"}
    assert presets.gemini_thinking_config("gemini-3-flash-preview", "low") == {"thinkingLevel": "low"}
    assert presets.gemini_thinking_config("gemini-3-flash-preview", "high") == {"thinkingLevel": "high"}
    assert presets.thinking_levels_for("gemini", "gemini", "gemini-3-flash-preview") == ["none", "low", "high"]

    assert presets.gemini_thinking_config("gemini-3-pro-preview", "none") == {"thinkingLevel": "low"}
    assert presets.gemini_thinking_config("gemini-3-pro-preview", "low") == {"thinkingLevel": "low"}
    assert presets.gemini_thinking_config("gemini-3-pro-preview", "high") == {"thinkingLevel": "high"}
    assert presets.thinking_levels_for("gemini", "gemini", "gemini-3-pro-preview") == ["low", "high"]

    assert presets.gemini_thinking_config("gemini-4-neon", "none") == {"thinkingLevel": "low"}
    assert presets.gemini_thinking_config("gemini-4-neon", "low") == {"thinkingLevel": "low"}
    assert presets.gemini_thinking_config("gemini-4-neon", "high") == {"thinkingLevel": "high"}
    assert presets.thinking_levels_for("gemini", "gemini", "gemini-4-neon") == ["low", "high"]

    assert presets.gemini_thinking_config("gemini-2.0-flash", "low") is None
    assert presets.thinking_levels_for("gemini", "gemini", "gemini-2.0-flash") == ["none"]


def test_anthropic_thinking_control_across_providers():
    # Claude 4.5 extended thinking
    assert presets.anthropic_thinking_control("claude", "claude-sonnet-4-5", "none") == {"thinking": {"type": "disabled"}}
    assert presets.anthropic_thinking_control("claude", "claude-sonnet-4-5", "low") == {
        "thinking": {"type": "enabled", "budget_tokens": 1024}
    }
    assert presets.anthropic_thinking_control("claude", "claude-sonnet-4-5", "high") == {
        "thinking": {"type": "enabled", "budget_tokens": 8192}
    }
    assert presets.thinking_levels_for("claude", "anthropic_messages", "claude-sonnet-4-5") == ["none", "low", "high"]

    # Dated Claude 4.0 IDs must use budget_tokens (not adaptive)
    assert presets.anthropic_thinking_control("claude", "claude-sonnet-4-20250514", "low") == {
        "thinking": {"type": "enabled", "budget_tokens": 1024}
    }
    assert presets.anthropic_thinking_control("claude", "claude-opus-4-20250514", "high") == {
        "thinking": {"type": "enabled", "budget_tokens": 8192}
    }

    # Claude 4.6 adaptive thinking (bare and dated)
    assert presets.anthropic_thinking_control("claude", "claude-opus-4-6", "none") == {"thinking": {"type": "disabled"}}
    assert presets.anthropic_thinking_control("claude", "claude-opus-4-6", "low") == {
        "thinking": {"type": "adaptive"},
        "output_config": {"effort": "low"},
    }
    assert presets.anthropic_thinking_control("claude", "claude-opus-4-6", "high") == {
        "thinking": {"type": "adaptive"},
        "output_config": {"effort": "high"},
    }
    assert presets.anthropic_thinking_control("claude", "claude-opus-4-6-20260205", "low") == {
        "thinking": {"type": "adaptive"},
        "output_config": {"effort": "low"},
    }
    assert presets.thinking_levels_for("claude", "anthropic_messages", "claude-opus-4-6") == ["none", "low", "high"]

    # Legacy Claude 3.5 (no thinking)
    assert presets.anthropic_thinking_control("claude", "claude-3-5-sonnet-20241022", "low") is None
    assert presets.thinking_levels_for("claude", "anthropic_messages", "claude-3-5-sonnet-20241022") == ["none"]

    # DeepSeek (Anthropic endpoint switches mode by model name, ignores thinking param)
    assert presets.anthropic_thinking_control("deepseek", "deepseek-chat", "low") is None
    assert presets.anthropic_thinking_control("deepseek", "deepseek-reasoner", "high") is None
    assert presets.thinking_levels_for("deepseek", "anthropic_messages", "deepseek-chat") == ["none"]

    # GLM
    assert presets.anthropic_thinking_control("glm", "glm-4.5", "none") == {"thinking": {"type": "disabled"}}
    assert presets.anthropic_thinking_control("glm", "glm-4.5", "low") == {
        "thinking": {"type": "enabled", "budget_tokens": 1024}
    }
    assert presets.thinking_levels_for("glm", "anthropic_messages", "glm-4.5") == ["none", "low", "high"]
    assert presets.anthropic_thinking_control("glm", "glm-4.5v", "low") == {
        "thinking": {"type": "enabled", "budget_tokens": 1024}
    }
    assert presets.thinking_levels_for("glm", "anthropic_messages", "glm-4.6v") == ["none", "low", "high"]
    assert presets.thinking_levels_for("glm", "anthropic_messages", "glm-z1-air") == ["low", "high"]
    assert presets.thinking_levels_for("glm", "anthropic_messages", "glm-4-flash") == ["none"]

    # Qwen
    assert presets.anthropic_thinking_control("qwen", "qwen3-max", "none") == {"thinking": {"type": "disabled"}}
    assert presets.anthropic_thinking_control("qwen", "qwen3-max", "high") == {
        "thinking": {"type": "enabled", "budget_tokens": 8192}
    }
    assert presets.thinking_levels_for("qwen", "anthropic_messages", "qwen3-max") == ["none", "low", "high"]
    assert presets.thinking_levels_for("qwen", "anthropic_messages", "qwq-plus") == ["low", "high"]
    assert presets.thinking_levels_for("qwen", "anthropic_messages", "qwen2.5-72b-instruct") == ["none"]

    # Kimi
    assert presets.anthropic_thinking_control("kimi", "kimi-k2.5", "none") == {"thinking": {"type": "disabled"}}
    assert presets.thinking_levels_for("kimi", "anthropic_messages", "kimi-k2.5") == ["none", "low", "high"]
    assert presets.thinking_levels_for("kimi", "anthropic_messages", "kimi-k2-thinking") == ["low", "high"]
    assert presets.thinking_levels_for("kimi", "anthropic_messages", "moonshot-v1-8k") == ["none"]

    # MiniMax
    assert presets.anthropic_thinking_control("minimax", "MiniMax-M2.5", "low") == {
        "thinking": {"type": "enabled", "budget_tokens": 1024}
    }
    assert presets.thinking_levels_for("minimax", "anthropic_messages", "MiniMax-M2.5") == ["low", "high"]
    assert presets.thinking_levels_for("minimax", "anthropic_messages", "abab6.5s-chat") == ["none"]

    # MiMo
    assert presets.anthropic_thinking_control("mimo", "mimo-v2-flash", "none") == {"thinking": {"type": "disabled"}}
    assert presets.anthropic_thinking_control("mimo", "mimo-v2-flash", "high") == {
        "thinking": {"type": "enabled", "budget_tokens": 8192}
    }
    assert presets.thinking_levels_for("mimo", "anthropic_messages", "mimo-v2-flash") == ["none", "low", "high"]

    # Hunyuan
    assert presets.anthropic_thinking_control("hunyuan", "hunyuan-turbos-latest", "none") == {
        "thinking": {"type": "disabled"}
    }
    assert presets.thinking_levels_for("hunyuan", "anthropic_messages", "hunyuan-turbos-latest") == [
        "none",
        "low",
        "high",
    ]
    assert presets.thinking_levels_for("hunyuan", "anthropic_messages", "hunyuan-t1-latest") == ["low", "high"]
    assert presets.thinking_levels_for("hunyuan", "anthropic_messages", "hunyuan-lite") == ["none"]


def test_openai_reasoning_effort_across_openai_and_grok():
    # OpenAI GPT-5.1+ / GPT-6 supports explicit "none"
    assert presets.openai_reasoning_effort("openai", "gpt-5.2", "none") == "none"
    assert presets.openai_reasoning_effort("openai", "gpt-5.2", "low") == "low"
    assert presets.openai_reasoning_effort("openai", "gpt-5.2", "high") == "high"
    assert presets.thinking_levels_for("openai", "openai_responses", "gpt-5.2") == ["none", "low", "high"]
    assert presets.openai_reasoning_effort("custom", "gpt-5.6-luna", "none") == "none"
    assert presets.openai_reasoning_effort("openai", "gpt-6", "high") == "high"

    # OpenAI GPT-5.0 uses "minimal" instead of "none"
    assert presets.openai_reasoning_effort("openai", "gpt-5", "none") == "minimal"
    assert presets.openai_reasoning_effort("openai", "gpt-5-mini", "none") == "minimal"
    assert presets.openai_reasoning_effort("openai", "gpt-5-2025-08-07", "none") == "minimal"
    assert presets.openai_reasoning_effort("openai", "gpt-5", "low") == "low"
    assert presets.thinking_levels_for("openai", "openai_responses", "gpt-5") == ["none", "low", "high"]

    # OpenAI GPT-5 chat aliases do not take reasoning_effort; pro/codex require low/high
    assert presets.openai_reasoning_effort("openai", "gpt-5.2-chat-latest", "low") is None
    assert presets.openai_reasoning_effort("openai", "gpt-5.2-pro", "none") == "low"
    assert presets.thinking_levels_for("openai", "openai_responses", "gpt-5.2-pro") == ["low", "high"]

    # OpenAI o-series cannot disable reasoning
    assert presets.openai_reasoning_effort("openai", "o3-mini", "none") == "low"
    assert presets.openai_reasoning_effort("openai", "o3-mini", "low") == "low"
    assert presets.openai_reasoning_effort("openai", "o4-mini", "high") == "high"
    assert presets.thinking_levels_for("openai", "openai_responses", "o3-mini") == ["low", "high"]

    # OpenAI non-reasoning models
    assert presets.openai_reasoning_effort("openai", "gpt-4o", "low") is None
    assert presets.thinking_levels_for("openai", "openai_chat", "gpt-4o") == ["none"]

    # xAI Grok
    assert presets.openai_reasoning_effort("grok", "grok-4", "low") is None
    assert presets.thinking_levels_for("grok", "openai_responses", "grok-4") == ["none"]
    assert presets.openai_reasoning_effort("grok", "grok-3-mini", "none") == "low"
    assert presets.openai_reasoning_effort("grok", "grok-3-mini", "high") == "high"
    assert presets.thinking_levels_for("grok", "openai_responses", "grok-3-mini") == ["low", "high"]


def test_filter_discovered_models_strips_non_chat_and_preserves_custom():
    raw = [
        {"id": "gpt-5.2", "display_name": "GPT-5.2"},
        {"id": "gpt-5.2", "display_name": "GPT-5.2 Duplicate"},
        {"id": "text-embedding-3-large", "display_name": "Embedding"},
        {"id": "whisper-1", "display_name": "Whisper"},
        {"id": "tts-1-hd", "display_name": "TTS"},
        {"id": "qwen3-asr-flash", "display_name": "ASR"},
        {"id": "dall-e-3", "display_name": "DALL-E"},
        {"id": "imagen-3.0-generate-002", "display_name": "Imagen"},
        {"id": "omni-moderation-latest", "display_name": "Moderation"},
        {"id": "gpt-4o-realtime-preview", "display_name": "Realtime"},
        {"id": "grok-2-image-1212", "display_name": "Grok Image"},
        {"id": "custom-cpa-luna", "display_name": "CPA Luna"},
    ]
    openai_filtered = [m["id"] for m in presets.filter_discovered_models("openai", raw)]
    assert openai_filtered == ["gpt-5.2"]

    custom_filtered = [m["id"] for m in presets.filter_discovered_models("custom", raw)]
    assert custom_filtered == ["gpt-5.2", "custom-cpa-luna"]


def test_json_schema_mode_across_providers():
    assert presets.json_schema_mode("openai", "openai_responses", "gpt-5.2") == "json_schema"
    assert presets.json_schema_mode("openai", "openai_chat", "gpt-4o") == "json_schema"
    assert presets.json_schema_mode("openai", "openai_chat", "gpt-3.5-turbo") == "json_object"

    assert presets.json_schema_mode("claude", "anthropic_messages", "claude-sonnet-4-5") == "json_schema"
    assert presets.json_schema_mode("claude", "anthropic_messages", "claude-opus-4-6") == "json_schema"
    assert presets.json_schema_mode("claude", "anthropic_messages", "claude-3-5-sonnet-20241022") == "prompt"

    assert presets.json_schema_mode("gemini", "gemini", "gemini-2.5-flash") == "json_schema"
    assert presets.json_schema_mode("gemini", "gemini", "gemma-3-27b-it") == "prompt"

    assert presets.json_schema_mode("kimi", "openai_chat", "kimi-k2.5") == "json_object"
    assert presets.json_schema_mode("kimi", "anthropic_messages", "kimi-k2.5") == "prompt"

    assert presets.json_schema_mode("qwen", "openai_chat", "qwen3-max") == "json_object"
    assert presets.json_schema_mode("qwen", "anthropic_messages", "qwen3-max") == "prompt"

    # Prompt fallback for others
    assert presets.json_schema_mode("deepseek", "anthropic_messages", "deepseek-chat") == "prompt"
    assert presets.json_schema_mode("minimax", "anthropic_messages", "MiniMax-M2.5") == "prompt"
    assert presets.json_schema_mode("mimo", "anthropic_messages", "mimo-v2-flash") == "prompt"
    assert presets.json_schema_mode("hunyuan", "anthropic_messages", "hunyuan-turbos-latest") == "prompt"
    assert presets.json_schema_mode("custom", "openai_chat", "llama3.3:70b") == "prompt"
    assert presets.json_schema_mode("custom", "openai_responses", "gpt-5.6-luna") == "json_schema"


def test_filter_discovered_models_excludes_gemini_image_robotics_and_nano_banana():
    raw = [
        {"id": "gemini-3-pro-image-preview", "display_name": "Gemini 3 Pro Image Preview"},
        {"id": "gemini-3.1-flash-image", "display_name": "Gemini 3.1 Flash Image"},
        {"id": "gemini-nano-banana-3", "display_name": "Gemini Nano Banana 3"},
        {"id": "gemini-robotics-er-2-preview", "display_name": "Gemini Robotics ER 2"},
        {"id": "genie-4", "display_name": "Genie 4"},
        {"id": "gemini-3.5-flash-lite", "display_name": "Gemini 3.5 Flash Lite"},
        {"id": "gemini-4-hydrogen", "display_name": "Gemini 4 Hydrogen"},
    ]
    out = presets.filter_discovered_models("gemini", raw)
    assert [m["id"] for m in out] == ["gemini-3.5-flash-lite", "gemini-4-hydrogen"]


def test_gemini_37_38_flash_use_low_minimum_thinking_level():
    assert presets.gemini_thinking_config("gemini-3.5-flash", "none") == {"thinkingLevel": "minimal"}
    assert presets.gemini_thinking_config("gemini-3.6-flash", "none") == {"thinkingLevel": "minimal"}
    assert presets.gemini_thinking_config("gemini-3.7-flash", "none") == {"thinkingLevel": "low"}
    assert presets.gemini_thinking_config("gemini-3.8-flash", "none") == {"thinkingLevel": "low"}
    assert presets.thinking_levels_for("gemini", "gemini", "gemini-3.8-flash") == ["low", "high"]
