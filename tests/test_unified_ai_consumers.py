"""Unified tests verifying all 5 AI consumers wired to the 4-protocol multi-provider engine."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

import src.config.config as cfg
from src import tagger, translator
from src.platforms.napcat_chat import NapCatChatService
from src.translation import protocols, router


@pytest.fixture(autouse=True)
def _clean_ai_state(monkeypatch):
    translator._trans_cache.clear()
    translator._voice_cache.clear()
    translator._blog_cache.clear()
    translator._blog_structured_cache.clear()
    router.clear_all_model_cooldowns()
    router.clear_primary_key_cooldown()
    router.clear_provider_auth_cooldown()
    protocols._UNSUPPORTED_SCHEMA_MODELS.clear()
    protocols._UNSUPPORTED_JSON_OBJECT_MODELS.clear()

    monkeypatch.setattr(cfg, "GEMINI_MIN_INTERVAL", 0.0, raising=False)
    monkeypatch.setattr(cfg, "GEMINI_TAG_MIN_INTERVAL", 0.0, raising=False)
    monkeypatch.setattr(cfg, "PROXY", "", raising=False)
    yield
    translator._trans_cache.clear()
    translator._voice_cache.clear()
    translator._blog_cache.clear()
    translator._blog_structured_cache.clear()
    router.clear_all_model_cooldowns()
    router.clear_primary_key_cooldown()
    router.clear_provider_auth_cooldown()
    protocols._UNSUPPORTED_SCHEMA_MODELS.clear()
    protocols._UNSUPPORTED_JSON_OBJECT_MODELS.clear()


def _json_resp(url: str, status: int, body: dict[str, Any] | str) -> httpx.Response:
    req = httpx.Request("POST", url)
    if isinstance(body, dict):
        return httpx.Response(status, json=body, request=req)
    return httpx.Response(status, text=body, request=req)


def test_translator_reexports_unified_router_and_cooldown_apis():
    for attr in (
        "resolve_providers",
        "resolve_scenario_routes",
        "mark_provider_auth_cooldown",
        "is_provider_auth_cooling",
        "provider_auth_cooldown_remaining",
        "clear_provider_auth_cooldown",
    ):
        assert hasattr(translator, attr), f"src.translator must re-export {attr}"
        assert getattr(translator, attr) is getattr(router, attr)


@pytest.mark.asyncio
async def test_translate_text_layout_tiered_escalation_and_cross_provider_429_failover(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER_DS_API_KEY", "sk-ds-test")
    monkeypatch.setenv("AI_PROVIDER_OAI_API_KEY", "sk-oai-test")
    monkeypatch.setattr(cfg, "GEMINI_PRIMARY_API_KEY", "", raising=False)
    monkeypatch.setattr(cfg, "GEMINI_API_KEY", "", raising=False)
    monkeypatch.setattr(cfg, "ZHIPU_API_KEY", "", raising=False)
    monkeypatch.setattr(
        cfg,
        "AI_PROVIDERS",
        [
            {
                "id": "ds",
                "name": "DeepSeek",
                "preset": "deepseek",
                "protocol": "anthropic_messages",
                "base_url": "https://api.deepseek.com",
                "auth_mode": "api_key",
                "api_key_env": "AI_PROVIDER_DS_API_KEY",
            },
            {
                "id": "oai",
                "name": "OpenAI",
                "preset": "openai",
                "protocol": "openai_responses",
                "base_url": "https://api.openai.com",
                "auth_mode": "api_key",
                "api_key_env": "AI_PROVIDER_OAI_API_KEY",
            },
        ],
        raising=False,
    )
    monkeypatch.setattr(
        cfg,
        "AI_ROUTES",
        {
            "message": [
                {"provider_id": "ds", "model": "deepseek-chat", "thinking": "auto"},
                {"provider_id": "oai", "model": "gpt-5-mini", "thinking": "auto"},
            ]
        },
        raising=False,
    )

    recorded: list[tuple[str, dict[str, Any], dict[str, str]]] = []
    oai_attempts = 0

    async def fake_post_json(url, payload, headers=None, custom_client=None, timeout=None):
        nonlocal oai_attempts
        recorded.append((url, payload, dict(headers or {})))
        if "deepseek.com" in url:
            return _json_resp(url, 429, {"error": {"message": "rate limited"}})
        oai_attempts += 1
        if oai_attempts == 1:
            # Malformed / missing segment on level "none" (minimal) -> triggers escalation to "low"
            bad_json = json.dumps({"segments": [{"index": 0, "text": "早安 %%%"}]}, ensure_ascii=False)
            return _json_resp(
                url,
                200,
                {"output": [{"type": "message", "content": [{"type": "output_text", "text": bad_json}]}]},
            )
        good_json = json.dumps(
            {
                "segments": [
                    {"index": 0, "text": "早安 %%%"},
                    {"index": 1, "text": "今天也加油吧！"},
                ]
            },
            ensure_ascii=False,
        )
        return _json_resp(
            url,
            200,
            {"output": [{"type": "message", "content": [{"type": "output_text", "text": good_json}]}]},
        )

    monkeypatch.setattr(translator, "_post_json", fake_post_json)

    src_text = "おはよう %%%\n\n  今日も頑張ろう！"
    out, used_model = await translator.translate_text_with_model(
        src_text, member_name="冨里奈央", group_type="nogizaka46"
    )

    assert out == "早安 %%%\n\n  今天也加油吧！"
    assert used_model == "gpt-5-mini"
    # DeepSeek 429 -> 1 call only (no sleep/retry/escalation) + OpenAI minimal + OpenAI low
    assert len(recorded) == 3
    assert "deepseek.com" in recorded[0][0]
    assert router.is_model_cooling("ds:deepseek-chat") is True
    assert "api.openai.com/v1/responses" in recorded[1][0]
    assert recorded[1][1]["reasoning"] == {"effort": "minimal"}
    assert recorded[2][1]["reasoning"] == {"effort": "low"}


@pytest.mark.asyncio
async def test_translate_text_auth_401_cools_provider_and_skips_sibling_model(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER_P1_API_KEY", "sk-bad")
    monkeypatch.setenv("AI_PROVIDER_P2_API_KEY", "sk-good")
    monkeypatch.setattr(cfg, "GEMINI_PRIMARY_API_KEY", "", raising=False)
    monkeypatch.setattr(cfg, "GEMINI_API_KEY", "", raising=False)
    monkeypatch.setattr(cfg, "ZHIPU_API_KEY", "", raising=False)
    monkeypatch.setattr(
        cfg,
        "AI_PROVIDERS",
        [
            {
                "id": "p1",
                "name": "Bad OpenAI",
                "preset": "openai",
                "protocol": "openai_chat",
                "base_url": "https://p1.example.com",
                "auth_mode": "api_key",
                "api_key_env": "AI_PROVIDER_P1_API_KEY",
            },
            {
                "id": "p2",
                "name": "Good Claude",
                "preset": "claude",
                "protocol": "anthropic_messages",
                "base_url": "https://api.anthropic.com",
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
                {"provider_id": "p1", "model": "gpt-4o-mini", "thinking": "none"},
                {"provider_id": "p1", "model": "gpt-4o", "thinking": "none"},
                {"provider_id": "p2", "model": "claude-sonnet-4-6", "thinking": "none"},
            ]
        },
        raising=False,
    )

    called_models: list[str] = []

    async def fake_post_json(url, payload, headers=None, custom_client=None, timeout=None):
        called_models.append(str(payload.get("model") or ""))
        if "p1.example.com" in url:
            return _json_resp(url, 401, {"error": {"message": "invalid_api_key"}})
        body = json.dumps({"segments": [{"index": 0, "text": "晚上好！"}]}, ensure_ascii=False)
        return _json_resp(url, 200, {"content": [{"type": "text", "text": body}]})

    monkeypatch.setattr(translator, "_post_json", fake_post_json)

    out, used_model = await translator.translate_text_with_model("こんばんは！", member_name="冨里奈央")
    assert out == "晚上好！"
    assert used_model == "claude-sonnet-4-6"
    assert called_models == ["gpt-4o-mini", "claude-sonnet-4-6"]
    assert translator.is_provider_auth_cooling("p1") is True
    assert router.is_model_cooling("p1:gpt-4o-mini") is False


@pytest.mark.asyncio
async def test_translate_blog_with_title_non_gemini_provider_preserves_multiline_and_escalates(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER_CLAUDE_API_KEY", "sk-ant-blog")
    monkeypatch.setattr(cfg, "GEMINI_PRIMARY_API_KEY", "", raising=False)
    monkeypatch.setattr(cfg, "GEMINI_API_KEY", "", raising=False)
    monkeypatch.setattr(cfg, "ZHIPU_API_KEY", "", raising=False)
    monkeypatch.setattr(
        cfg,
        "AI_PROVIDERS",
        [
            {
                "id": "claude_main",
                "name": "Claude",
                "preset": "claude",
                "protocol": "anthropic_messages",
                "base_url": "https://api.anthropic.com",
                "auth_mode": "api_key",
                "api_key_env": "AI_PROVIDER_CLAUDE_API_KEY",
            }
        ],
        raising=False,
    )
    monkeypatch.setattr(
        cfg,
        "AI_ROUTES",
        {
            "blog": [
                {"provider_id": "claude_main", "model": "claude-sonnet-4-6", "thinking": "auto"},
            ]
        },
        raising=False,
    )

    calls: list[dict[str, Any]] = []

    async def fake_post_json(url, payload, headers=None, custom_client=None, timeout=None):
        calls.append(payload)
        if len(calls) == 1:
            # Inject newline inside a segment -> strict validation fails -> escalates none -> low
            bad = json.dumps(
                {
                    "segments": [
                        {"index": 0, "text": "今天的博客"},
                        {"index": 1, "text": "早上好\n乱换行"},
                        {"index": 2, "text": "你好"},
                        {"index": 3, "text": "明天见"},
                    ]
                },
                ensure_ascii=False,
            )
            return _json_resp(url, 200, {"content": [{"type": "text", "text": bad}]})

        good = json.dumps(
            {
                "segments": [
                    {"index": 0, "text": "今天的博客"},
                    {"index": 1, "text": "早上好"},
                    {"index": 2, "text": "你好"},
                    {"index": 3, "text": "明天见"},
                ]
            },
            ensure_ascii=False,
        )
        return _json_resp(url, 200, {"content": [{"type": "text", "text": good}]})

    monkeypatch.setattr(translator, "_post_json", fake_post_json)

    html = '<p>おはよう<br>こんにちは</p><img src="https://img.example/1.jpg"><p>また明日ね</p>'
    blocks, title_zh, used_model = await translator.translate_blog_with_title(
        html,
        title="今日のブログ",
        member_name="冨里奈央",
        group_type="nogizaka46",
    )

    assert len(calls) == 2
    assert calls[0]["thinking"] == {"type": "disabled"}
    assert calls[1]["thinking"] == {"type": "adaptive"}
    assert calls[1]["output_config"]["effort"] == "low"
    assert title_zh == "今天的博客"
    assert used_model == "claude-sonnet-4-6"
    assert blocks == [
        {"type": "text", "jp": "おはよう\nこんにちは", "zh": "早上好\n你好"},
        {"type": "img", "src": "https://img.example/1.jpg"},
        {"type": "text", "jp": "また明日ね", "zh": "明天见"},
    ]


@pytest.mark.asyncio
async def test_transcribe_audio_uses_voice_route_and_skips_non_audio_providers(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER_RELAY_API_KEY", "sk-relay")
    monkeypatch.setenv("AI_PROVIDER_GEM_API_KEY", "AIza-voice-ok")
    monkeypatch.setattr(cfg, "GEMINI_PRIMARY_API_KEY", "", raising=False)
    monkeypatch.setattr(cfg, "GEMINI_API_KEY", "", raising=False)
    monkeypatch.setattr(cfg, "ZHIPU_API_KEY", "", raising=False)
    monkeypatch.setattr(
        cfg,
        "AI_PROVIDERS",
        [
            {
                "id": "relay",
                "name": "Custom Relay",
                "preset": "custom",
                "protocol": "openai_chat",
                "base_url": "https://relay.example.com/v1/chat/completions",
                "auth_mode": "api_key",
                "api_key_env": "AI_PROVIDER_RELAY_API_KEY",
            },
            {
                "id": "gem_voice",
                "name": "Gemini Voice",
                "preset": "gemini",
                "protocol": "gemini",
                "base_url": "https://generativelanguage.googleapis.com",
                "auth_mode": "api_key",
                "api_key_env": "AI_PROVIDER_GEM_API_KEY",
            },
        ],
        raising=False,
    )
    monkeypatch.setattr(
        cfg,
        "AI_ROUTES",
        {
            "voice": [
                {"provider_id": "relay", "model": "deepseek-v4-1-flash-1017"},
                {"provider_id": "gem_voice", "model": "gemini-2.5-flash"},
            ]
        },
        raising=False,
    )

    called_urls: list[str] = []

    async def fake_post_json(url, payload, headers=None, custom_client=None, timeout=None):
        called_urls.append(url)
        body = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": json.dumps(
                                    {"transcript": "おはよう！", "translation": "早上好！"},
                                    ensure_ascii=False,
                                )
                            }
                        ]
                    }
                }
            ]
        }
        return _json_resp(url, 200, body)

    monkeypatch.setattr(translator, "_post_json", fake_post_json)

    sample = b"\x00\x00\x00\x18ftypM4A \x00\x00\x00\x00voice_test"
    ja, zh, model = await translator.transcribe_and_translate_audio_with_model(
        sample, member_name="冨里奈央", group_type="nogizaka46"
    )

    assert (ja, zh, model) == ("おはよう！", "早上好！", "gemini-2.5-flash")
    assert len(called_urls) == 1
    assert "generativelanguage.googleapis.com" in called_urls[0]


@pytest.mark.asyncio
async def test_transcribe_audio_deepseek_asr_then_auto_translate(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER_DS_API_KEY", "sk-ds-ok")
    monkeypatch.setattr(cfg, "GEMINI_PRIMARY_API_KEY", "", raising=False)
    monkeypatch.setattr(cfg, "GEMINI_API_KEY", "", raising=False)
    monkeypatch.setattr(cfg, "ZHIPU_API_KEY", "", raising=False)
    monkeypatch.setattr(
        cfg,
        "AI_PROVIDERS",
        [
            {
                "id": "ds",
                "name": "DeepSeek",
                "preset": "deepseek",
                "protocol": "anthropic_messages",
                "base_url": "https://api.deepseek.com",
                "auth_mode": "api_key",
                "api_key_env": "AI_PROVIDER_DS_API_KEY",
            }
        ],
        raising=False,
    )
    monkeypatch.setattr(
        cfg,
        "AI_ROUTES",
        {
            "message": [{"provider_id": "ds", "model": "deepseek-flash", "thinking": "auto"}],
            "voice": [{"provider_id": "ds", "model": "deepseek-flash", "thinking": "auto"}],
        },
        raising=False,
    )

    asr_urls: list[str] = []
    chat_urls: list[str] = []

    async def fake_multipart(url, files, headers=None, custom_client=None, timeout=None):
        asr_urls.append(url)
        return _json_resp(url, 200, {"request_id": "r1", "text": "こんばんは！", "duration_ms": 1500})

    async def fake_post_json(url, payload, headers=None, custom_client=None, timeout=None):
        chat_urls.append(url)
        return _json_resp(
            url,
            200,
            {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(
                            {"segments": [{"index": 0, "text": "晚上好！"}]},
                            ensure_ascii=False,
                        ),
                    }
                ]
            },
        )

    monkeypatch.setattr(protocols, "_post_multipart", fake_multipart)
    monkeypatch.setattr(translator, "_post_json", fake_post_json)
    monkeypatch.setattr(protocols.shutil, "which", lambda _cmd: None)

    wav_sample = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 32
    ja, zh, model = await translator.transcribe_and_translate_audio_with_model(
        wav_sample, member_name="佐藤 優羽", group_type="hinatazaka46"
    )
    assert (ja, zh, model) == ("こんばんは！", "晚上好！", "deepseek-flash")
    assert asr_urls == ["https://api.deepseek.com/v1/tools/asr"]
    assert chat_urls == ["https://api.deepseek.com/anthropic/v1/messages"]


@pytest.mark.asyncio
async def test_napcat_chat_unified_non_gemini_providers_and_auth_cooldown(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER_ANTH_API_KEY", "sk-ant-chat")
    monkeypatch.setattr(cfg, "GEMINI_PRIMARY_API_KEY", "", raising=False)
    monkeypatch.setattr(cfg, "GEMINI_API_KEY", "", raising=False)
    monkeypatch.setattr(cfg, "ZHIPU_API_KEY", "", raising=False)
    monkeypatch.setattr(
        cfg,
        "AI_PROVIDERS",
        [
            {
                "id": "local_cpa",
                "name": "Local CPA",
                "preset": "custom",
                "protocol": "openai_chat",
                "base_url": "http://127.0.0.1:8317",
                "auth_mode": "none",
                "use_proxy": "auto",
            },
            {
                "id": "anthropic_chat",
                "name": "Claude Chat",
                "preset": "claude",
                "protocol": "anthropic_messages",
                "base_url": "https://api.anthropic.com",
                "auth_mode": "api_key",
                "api_key_env": "AI_PROVIDER_ANTH_API_KEY",
            },
        ],
        raising=False,
    )
    monkeypatch.setattr(
        cfg,
        "AI_ROUTES",
        {
            "chat": [
                {"provider_id": "local_cpa", "model": "gpt-5.6-luna", "thinking": "none"},
                {"provider_id": "local_cpa", "model": "gpt-5.6-sol", "thinking": "none"},
                {"provider_id": "anthropic_chat", "model": "claude-sonnet-4-6", "thinking": "none"},
            ]
        },
        raising=False,
    )

    service = NapCatChatService(
        config_provider=lambda: {
            "napcat_ai_chat": {
                "enabled": True,
                "enable_archive_memory": False,
            }
        }
    )
    assert service.is_enabled() is True

    calls: list[tuple[str, dict[str, Any]]] = []

    async def fake_post_json(url, payload, headers=None, custom_client=None, timeout=None):
        calls.append((url, payload))
        if "127.0.0.1:8317" in url:
            return _json_resp(url, 401, {"error": {"message": "unauthorized"}})
        return _json_resp(
            url,
            200,
            {"content": [{"type": "text", "text": "奈央刚刚吃了草莓大福呀～(ˊᵕˋ˶ )"}]},
        )

    monkeypatch.setattr(translator, "_post_json", fake_post_json)

    reply = await service.call_cpa("123456", "999", "今天吃了什么？")
    assert "草莓大福" in reply
    # local_cpa/gpt-5.6-luna -> 401 -> local_cpa cooled -> gpt-5.6-sol skipped -> anthropic succeeds
    assert len(calls) == 2
    assert calls[0][1]["model"] == "gpt-5.6-luna"
    assert calls[1][1]["model"] == "claude-sonnet-4-6"
    assert "system" in calls[1][1]
    assert translator.is_provider_auth_cooling("local_cpa") is True
    assert service._last_provider_label == "claude-sonnet-4-6(anthropic_chat)"


@pytest.mark.asyncio
async def test_tagger_vision_non_gemini_providers_and_429_failover(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("AI_PROVIDER_OAI_VIS_API_KEY", "sk-oai-vis")
    monkeypatch.setenv("AI_PROVIDER_ANT_VIS_API_KEY", "sk-ant-vis")
    monkeypatch.setattr(cfg, "ENABLE_IMAGE_TAGGING", True, raising=False)
    monkeypatch.setattr(cfg, "ARCHIVE_DIR", str(tmp_path), raising=False)
    monkeypatch.setattr(cfg, "GEMINI_PRIMARY_API_KEY", "", raising=False)
    monkeypatch.setattr(cfg, "GEMINI_API_KEY", "", raising=False)
    monkeypatch.setattr(cfg, "ZHIPU_API_KEY", "", raising=False)
    monkeypatch.setattr(
        cfg,
        "AI_PROVIDERS",
        [
            {
                "id": "oai_vis",
                "name": "OpenAI Vision",
                "preset": "openai",
                "protocol": "openai_chat",
                "base_url": "https://api.openai.com",
                "auth_mode": "api_key",
                "api_key_env": "AI_PROVIDER_OAI_VIS_API_KEY",
            },
            {
                "id": "ant_vis",
                "name": "Claude Vision",
                "preset": "claude",
                "protocol": "anthropic_messages",
                "base_url": "https://api.anthropic.com",
                "auth_mode": "api_key",
                "api_key_env": "AI_PROVIDER_ANT_VIS_API_KEY",
            },
        ],
        raising=False,
    )
    monkeypatch.setattr(
        cfg,
        "AI_ROUTES",
        {
            "tagging": [
                {"provider_id": "oai_vis", "model": "gpt-4o-mini"},
                {"provider_id": "ant_vis", "model": "claude-sonnet-4-6"},
            ]
        },
        raising=False,
    )

    from src.archive import member_dir_name

    img_dir = tmp_path / member_dir_name("冨里奈央") / "2026" / "12" / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    img_file = img_dir / "sample.jpg"
    img_file.write_bytes(b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9")

    seen: list[tuple[str, dict[str, Any]]] = []

    async def fake_post_json(url, payload, headers=None, custom_client=None, timeout=None):
        seen.append((url, payload))
        if "api.openai.com" in url:
            return _json_resp(url, 429, {"error": {"message": "rate limited"}})
        return _json_resp(
            url,
            200,
            {"content": [{"type": "text", "text": "水手服 外景写真 甜美灿笑"}]},
        )

    monkeypatch.setattr(translator, "_post_json", fake_post_json)
    tagger.initialize()

    tags = await tagger.tag_image("冨里奈央", "2026/12/images/sample.jpg", text="海辺で撮ったよ")
    assert tags == "水手服 外景写真 甜美灿笑"
    assert len(seen) == 2

    # OpenAI Vision received image_url content block and got cooled on 429
    oai_content = seen[0][1]["messages"][0]["content"]
    assert oai_content[0]["type"] == "image_url"
    assert oai_content[0]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert router.is_model_cooling("oai_vis:gpt-4o-mini") is True

    # Anthropic Vision received base64 image block
    ant_content = seen[1][1]["messages"][0]["content"]
    assert ant_content[0]["type"] == "image"
    assert ant_content[0]["source"]["type"] == "base64"
    assert ant_content[0]["source"]["media_type"] == "image/jpeg"
