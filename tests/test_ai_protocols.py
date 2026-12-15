import base64
import json
from pathlib import Path
import httpx
import pytest

from src.config import config as cfg
from src.translation import protocols
from src.translation.protocols import ProviderHTTPError, ResolvedProvider


def _provider(
    protocol: str,
    base_url: str,
    *,
    id: str = "p1",
    name: str = "P1",
    preset: str = "custom",
    auth_mode: str = "api_key",
    api_key: str = "sk-test-secret",
    models_endpoint: str = "",
    chat_path: str = "",
    use_proxy: str = "auto",
    extra_headers: dict[str, str] | None = None,
) -> ResolvedProvider:
    return ResolvedProvider(
        id=id,
        name=name,
        preset=preset,
        protocol=protocol,
        base_url=base_url,
        models_endpoint=models_endpoint,
        auth_mode=auth_mode,
        api_key=api_key,
        api_key_env="AI_PROVIDER_P1_API_KEY",
        use_proxy=use_proxy,
        extra_headers=extra_headers if extra_headers is not None else {},
        chat_path=chat_path,
    )


def test_build_endpoint_url_all_protocols_dedup_proxy_and_presets():
    # OpenAI Chat: bare host, /v1 dedup, reverse proxy prefix, full URL passthrough
    assert (
        protocols.build_endpoint_url(_provider("openai_chat", "http://127.0.0.1:8317"))
        == "http://127.0.0.1:8317/v1/chat/completions"
    )
    assert (
        protocols.build_endpoint_url(_provider("openai_chat", "http://127.0.0.1:8317/v1"))
        == "http://127.0.0.1:8317/v1/chat/completions"
    )
    assert (
        protocols.build_endpoint_url(_provider("openai_chat", "http://127.0.0.1:8317/v1/"))
        == "http://127.0.0.1:8317/v1/chat/completions"
    )
    assert (
        protocols.build_endpoint_url(_provider("openai_chat", "https://proxy.example.com/openai/v1"))
        == "https://proxy.example.com/openai/v1/chat/completions"
    )
    assert (
        protocols.build_endpoint_url(_provider("openai_chat", "http://127.0.0.1:8317/v1/chat/completions"))
        == "http://127.0.0.1:8317/v1/chat/completions"
    )

    # OpenAI Responses
    assert (
        protocols.build_endpoint_url(_provider("openai_responses", "http://127.0.0.1:8317/v1"))
        == "http://127.0.0.1:8317/v1/responses"
    )
    assert (
        protocols.build_endpoint_url(_provider("openai_responses", "https://proxy.example.com/openai/v1"))
        == "https://proxy.example.com/openai/v1/responses"
    )
    assert (
        protocols.build_endpoint_url(_provider("openai_responses", "https://api.openai.com/v1/responses"))
        == "https://api.openai.com/v1/responses"
    )

    # Anthropic Messages (Claude & custom)
    assert (
        protocols.build_endpoint_url(_provider("anthropic_messages", "https://api.anthropic.com", preset="claude"))
        == "https://api.anthropic.com/v1/messages"
    )
    assert (
        protocols.build_endpoint_url(_provider("anthropic_messages", "https://proxy.example.com/anthropic/v1"))
        == "https://proxy.example.com/anthropic/v1/messages"
    )
    assert (
        protocols.build_endpoint_url(_provider("anthropic_messages", "https://api.anthropic.com/v1/messages"))
        == "https://api.anthropic.com/v1/messages"
    )

    # Gemini (including models/ prefix stripping, reverse-proxy /v1beta dedup, full URL passthrough)
    assert (
        protocols.build_endpoint_url(
            _provider("gemini", "https://generativelanguage.googleapis.com", preset="gemini"),
            "gemini-2.5-flash",
        )
        == "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
    )
    assert (
        protocols.build_endpoint_url(
            _provider("gemini", "https://generativelanguage.googleapis.com", preset="gemini"),
            "models/gemini-2.5-flash",
        )
        == "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
    )
    assert (
        protocols.build_endpoint_url(
            _provider("gemini", "https://proxy.example.com/gemini/v1beta", preset="gemini"),
            "gemini-3-flash-preview",
        )
        == "https://proxy.example.com/gemini/v1beta/models/gemini-3-flash-preview:generateContent"
    )
    full_gem = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
    assert (
        protocols.build_endpoint_url(_provider("gemini", full_gem, preset="gemini"), "gemini-2.5-flash")
        == full_gem
    )

    # Models endpoints & leaf stripping
    assert (
        protocols.build_endpoint_url(_provider("openai_chat", "http://127.0.0.1:8317/v1"), kind="models")
        == "http://127.0.0.1:8317/v1/models"
    )
    assert (
        protocols.build_endpoint_url(
            _provider("openai_chat", "https://proxy.example.com/openai/v1"),
            kind="models",
        )
        == "https://proxy.example.com/openai/v1/models"
    )
    assert (
        protocols.build_endpoint_url(
            _provider("openai_chat", "http://127.0.0.1:8317/v1/chat/completions"),
            kind="models",
        )
        == "http://127.0.0.1:8317/v1/models"
    )
    assert (
        protocols.build_endpoint_url(
            _provider("gemini", "https://generativelanguage.googleapis.com", preset="gemini"),
            kind="models",
        )
        == "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000"
    )
    assert (
        protocols.build_endpoint_url(
            _provider("openai_chat", "http://127.0.0.1:8317", models_endpoint="https://custom.host/list"),
            kind="models",
        )
        == "https://custom.host/list"
    )

    # Preset-specific paths: DeepSeek, GLM, Qwen
    deepseek = _provider("anthropic_messages", "https://api.deepseek.com", preset="deepseek")
    assert protocols.build_endpoint_url(deepseek, kind="chat") == "https://api.deepseek.com/anthropic/v1/messages"
    assert protocols.build_endpoint_url(deepseek, kind="models") == "https://api.deepseek.com/models"

    glm = _provider("anthropic_messages", "https://open.bigmodel.cn", preset="glm")
    assert protocols.build_endpoint_url(glm, kind="chat") == "https://open.bigmodel.cn/api/anthropic/v1/messages"
    assert protocols.build_endpoint_url(glm, kind="models") == "https://open.bigmodel.cn/api/paas/v4/models"

    qwen = _provider("anthropic_messages", "https://dashscope.aliyuncs.com", preset="qwen")
    assert protocols.build_endpoint_url(qwen, kind="chat") == "https://dashscope.aliyuncs.com/apps/anthropic/v1/messages"
    assert protocols.build_endpoint_url(qwen, kind="models") == "https://dashscope.aliyuncs.com/compatible-mode/v1/models"

    # Explicit chat_path override
    override = _provider("openai_chat", "https://gateway.example.com", chat_path="/custom/chat")
    assert protocols.build_endpoint_url(override, kind="chat") == "https://gateway.example.com/custom/chat"


def test_build_auth_headers_styles_keyless_models_and_safe_extra_headers():
    # Keyless omits auth headers even when api_key is accidentally non-empty
    keyless = _provider("openai_chat", "http://127.0.0.1:11434", auth_mode="none", api_key="should-not-leak")
    h_none = protocols.build_auth_headers(keyless)
    assert "Authorization" not in h_none
    assert "x-api-key" not in h_none
    assert "api-key" not in h_none
    assert "x-goog-api-key" not in h_none

    # bearer (OpenAI)
    p_openai = _provider("openai_responses", "https://api.openai.com", preset="openai", api_key="sk-oa")
    assert protocols.build_auth_headers(p_openai) == {"Authorization": "Bearer sk-oa"}
    assert protocols.build_auth_headers(p_openai, for_models=True) == {"Authorization": "Bearer sk-oa"}

    # x-api-key-anthropic (Claude)
    p_claude = _provider("anthropic_messages", "https://api.anthropic.com", preset="claude", api_key="sk-ant")
    assert protocols.build_auth_headers(p_claude) == {
        "x-api-key": "sk-ant",
        "anthropic-version": "2023-06-01",
    }
    assert protocols.build_auth_headers(p_claude, for_models=True) == {
        "x-api-key": "sk-ant",
        "anthropic-version": "2023-06-01",
    }

    # x-api-key for chat, bearer for models (DeepSeek / GLM / Qwen)
    p_ds = _provider("anthropic_messages", "https://api.deepseek.com", preset="deepseek", api_key="sk-ds")
    assert protocols.build_auth_headers(p_ds) == {"x-api-key": "sk-ds"}
    assert protocols.build_auth_headers(p_ds, for_models=True) == {"Authorization": "Bearer sk-ds"}

    # bearer-anthropic (Kimi)
    p_kimi = _provider("anthropic_messages", "https://api.moonshot.cn", preset="kimi", api_key="sk-kimi")
    assert protocols.build_auth_headers(p_kimi) == {
        "Authorization": "Bearer sk-kimi",
        "anthropic-version": "2023-06-01",
    }
    assert protocols.build_auth_headers(p_kimi, for_models=True) == {
        "Authorization": "Bearer sk-kimi",
        "anthropic-version": "2023-06-01",
    }

    # x-goog-api-key (Gemini)
    p_gem = _provider("gemini", "https://generativelanguage.googleapis.com", preset="gemini", api_key="AIza-test")
    assert protocols.build_auth_headers(p_gem) == {"x-goog-api-key": "AIza-test"}
    assert protocols.build_auth_headers(p_gem, for_models=True) == {"x-goog-api-key": "AIza-test"}

    # api-key (MiMo)
    p_mimo = _provider("anthropic_messages", "https://api.xiaomimimo.com", preset="mimo", api_key="mimo-key")
    assert protocols.build_auth_headers(p_mimo) == {"api-key": "mimo-key"}
    assert protocols.build_auth_headers(p_mimo, for_models=True) == {"api-key": "mimo-key"}

    # Safe extra_headers merged; hop-by-hop & CRLF-injected headers stripped
    p_extra = _provider(
        "openai_chat",
        "https://openrouter.ai/api/v1",
        api_key="sk-or",
        extra_headers={
            "HTTP-Referer": "https://sakamichi.local",
            "X-Title": "Sakamichi Monitor",
            "Host": "evil.example.com",
            "Content-Length": "999",
            "X-Inject": "ok\r\nX-Evil: 1",
            "Bad\nName": "value",
        },
    )
    h_extra = protocols.build_auth_headers(p_extra)
    assert h_extra["Authorization"] == "Bearer sk-or"
    assert h_extra["HTTP-Referer"] == "https://sakamichi.local"
    assert h_extra["X-Title"] == "Sakamichi Monitor"
    assert "Host" not in h_extra
    assert "Content-Length" not in h_extra
    assert "X-Inject" not in h_extra
    assert "Bad\nName" not in h_extra


@pytest.mark.asyncio
async def test_invoke_text_all_four_protocols_thinking_schemas_and_errors(monkeypatch):
    seen: list[tuple[str, dict, dict | None]] = []

    async def fake_post(url, payload, headers=None, custom_client=None, timeout=None):
        seen.append((url, payload, headers))
        req = httpx.Request("POST", url)
        if "/chat/completions" in url:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "reasoning_content": "hidden chain of thought",
                                "content": "chat-ok",
                            }
                        }
                    ]
                },
                request=req,
            )
        if "/responses" in url:
            return httpx.Response(
                200,
                json={
                    "output": [
                        {"type": "reasoning", "summary": [{"type": "summary_text", "text": "secret thought"}]},
                        {"type": "message", "content": [{"type": "output_text", "text": "resp-ok"}]},
                    ]
                },
                request=req,
            )
        if "/messages" in url:
            return httpx.Response(
                200,
                json={
                    "content": [
                        {"type": "thinking", "thinking": "internal"},
                        {"type": "text", "text": "anth-ok"},
                    ]
                },
                request=req,
            )
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"thought": True, "text": "gem-thought"},
                                {"text": "gem-ok"},
                            ]
                        }
                    }
                ]
            },
            request=req,
        )

    monkeypatch.setattr("src.translator._post_json", fake_post)

    sample_schema = {
        "type": "object",
        "properties": {"segments": {"type": "array", "items": {"type": "string"}}},
        "required": ["segments"],
        "additionalProperties": False,
    }
    sample_gemini_schema = {
        "type": "OBJECT",
        "properties": {"segments": {"type": "ARRAY", "items": {"type": "STRING"}}},
        "required": ["segments"],
    }

    # 1. OpenAI Chat with json_schema & system_prompt
    res_chat = await protocols.invoke_text(
        _provider("openai_chat", "https://api.openai.com", preset="openai"),
        "gpt-4o",
        prompt="hi",
        system_prompt="be concise",
        json_schema=sample_schema,
    )
    assert res_chat == "chat-ok"
    assert seen[-1][1]["messages"][0] == {"role": "system", "content": "be concise"}
    assert seen[-1][1]["response_format"]["type"] == "json_schema"
    assert seen[-1][1]["response_format"]["json_schema"]["schema"] == sample_schema

    # 2. OpenAI Responses with reasoning.effort + text.format
    res_resp = await protocols.invoke_text(
        _provider("openai_responses", "https://api.openai.com", preset="openai"),
        "gpt-5.2",
        prompt="hi",
        system_prompt="sys",
        json_schema=sample_schema,
        thinking="low",
    )
    assert res_resp == "resp-ok"
    assert seen[-1][1]["reasoning"] == {"effort": "low"}
    assert seen[-1][1]["instructions"] == "sys"
    assert seen[-1][1]["text"]["format"]["type"] == "json_schema"
    assert seen[-1][1]["text"]["format"]["schema"] == sample_schema

    # 3. Anthropic Messages (Claude 4.6 adaptive thinking + output_config effort & format)
    res_anth = await protocols.invoke_text(
        _provider("anthropic_messages", "https://api.anthropic.com", preset="claude"),
        "claude-opus-4-6",
        prompt="hi",
        system_prompt="sys-anth",
        json_schema=sample_schema,
        thinking="low",
    )
    assert res_anth == "anth-ok"
    assert seen[-1][1]["system"] == "sys-anth"
    assert seen[-1][1]["thinking"] == {"type": "adaptive"}
    assert seen[-1][1]["output_config"]["effort"] == "low"
    assert seen[-1][1]["output_config"]["format"] == {"type": "json_schema", "schema": sample_schema}
    assert seen[-1][2]["anthropic-version"] == "2023-06-01"

    # 4. Anthropic Messages (Claude 4.5 budget_tokens ensures max_tokens > budget_tokens)
    await protocols.invoke_text(
        _provider("anthropic_messages", "https://api.anthropic.com", preset="claude"),
        "claude-sonnet-4-5",
        prompt="hi",
        thinking="high",
        max_tokens=4096,
    )
    assert seen[-1][1]["thinking"] == {"type": "enabled", "budget_tokens": 8192}
    assert seen[-1][1]["max_tokens"] > 8192

    # 5. Gemini 4 with thinkingLevel + gemini_schema + systemInstruction
    res_gem = await protocols.invoke_text(
        _provider("gemini", "https://generativelanguage.googleapis.com", preset="gemini"),
        "gemini-4-neon",
        prompt="hi",
        system_prompt="sys-gem",
        gemini_schema=sample_gemini_schema,
        thinking="high",
    )
    assert res_gem == "gem-ok"
    assert seen[-1][1]["systemInstruction"] == {"parts": [{"text": "sys-gem"}]}
    assert seen[-1][1]["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "high"}
    assert seen[-1][1]["generationConfig"]["responseMimeType"] == "application/json"
    assert seen[-1][1]["generationConfig"]["responseSchema"] == sample_gemini_schema


@pytest.mark.asyncio
async def test_invoke_text_raises_provider_http_error_redacted_and_bubbles_thinking_400(monkeypatch):
    # Non-200 error redacts api_key
    async def fail_401(url, payload, headers=None, custom_client=None, timeout=None):
        req = httpx.Request("POST", url)
        return httpx.Response(401, text="Invalid key sk-super-secret-xyz", request=req)

    monkeypatch.setattr("src.translator._post_json", fail_401)
    p = _provider("openai_chat", "https://api.openai.com", id="oa1", preset="openai", api_key="sk-super-secret-xyz")
    with pytest.raises(ProviderHTTPError) as exc_info:
        await protocols.invoke_text(p, "gpt-4o", prompt="hi")
    assert exc_info.value.status_code == 401
    assert exc_info.value.provider_id == "oa1"
    assert exc_info.value.model == "gpt-4o"
    assert "sk-super-secret-xyz" not in exc_info.value.body
    assert "sk-super-secret-xyz" not in str(exc_info.value)

    # HTTP 400 thinking error MUST bubble up (NOT silently retried)
    calls = 0

    async def fail_thinking_400(url, payload, headers=None, custom_client=None, timeout=None):
        nonlocal calls
        calls += 1
        req = httpx.Request("POST", url)
        return httpx.Response(400, text="thinkingLevel is not supported on this model", request=req)

    monkeypatch.setattr("src.translator._post_json", fail_thinking_400)
    with pytest.raises(ProviderHTTPError) as exc_think:
        await protocols.invoke_text(
            _provider("gemini", "https://generativelanguage.googleapis.com", id="gem-think", preset="gemini"),
            "gemini-3-pro-preview",
            prompt="hi",
            thinking="high",
            json_mode=True,
        )
    assert exc_think.value.status_code == 400
    assert calls == 1


@pytest.mark.asyncio
async def test_invoke_text_schema_400_compat_fallback_and_cache(monkeypatch):
    protocols._UNSUPPORTED_SCHEMA_MODELS.clear()
    protocols._UNSUPPORTED_JSON_OBJECT_MODELS.clear()
    seen_payloads: list[dict] = []

    async def fake_post(url, payload, headers=None, custom_client=None, timeout=None):
        seen_payloads.append(payload)
        req = httpx.Request("POST", url)
        if "response_format" in payload:
            return httpx.Response(400, text="response_format json_schema is unsupported", request=req)
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok": true}'}}]}, request=req)

    monkeypatch.setattr("src.translator._post_json", fake_post)
    p = _provider("openai_chat", "https://gw.example.com", id="compat-gw", preset="openai")
    schema = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}

    # First call hits 400 on response_format, strips and retries once -> succeeds
    out1 = await protocols.invoke_text(p, "gpt-4o", prompt="hi", json_schema=schema)
    assert out1 == '{"ok": true}'
    assert len(seen_payloads) == 2
    assert "response_format" in seen_payloads[0]
    assert "response_format" not in seen_payloads[1]

    # Second call skips response_format immediately from compat cache (only 1 POST)
    out2 = await protocols.invoke_text(p, "gpt-4o", prompt="hi again", json_schema=schema)
    assert out2 == '{"ok": true}'
    assert len(seen_payloads) == 3
    assert "response_format" not in seen_payloads[2]


@pytest.mark.asyncio
async def test_invoke_vision_all_four_protocols(monkeypatch):
    payloads: list[dict] = []

    async def fake_post(url, payload, headers=None, custom_client=None, timeout=None):
        payloads.append(payload)
        req = httpx.Request("POST", url)
        if "/chat/completions" in url:
            return httpx.Response(200, json={"choices": [{"message": {"content": "自拍 制服"}}]}, request=req)
        if "/responses" in url:
            return httpx.Response(200, json={"output_text": "自拍 制服"}, request=req)
        if "/messages" in url:
            return httpx.Response(200, json={"content": [{"type": "text", "text": "自拍 制服"}]}, request=req)
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": "自拍 制服"}]}}]},
            request=req,
        )

    monkeypatch.setattr("src.translator._post_json", fake_post)

    assert (
        await protocols.invoke_vision(
            _provider("openai_chat", "https://api.example.com"),
            "gpt-4o",
            prompt="tag",
            image_b64="AAAA",
            mime_type="image/jpeg",
        )
        == "自拍 制服"
    )
    assert (
        await protocols.invoke_vision(
            _provider("openai_responses", "https://api.openai.com", preset="openai"),
            "gpt-5.2",
            prompt="tag",
            image_b64="AAAA",
            mime_type="image/png",
        )
        == "自拍 制服"
    )
    assert (
        await protocols.invoke_vision(
            _provider("anthropic_messages", "https://api.anthropic.com", preset="claude"),
            "claude-sonnet-4-5",
            prompt="tag",
            image_b64="AAAA",
            mime_type="image/jpeg",
        )
        == "自拍 制服"
    )
    assert (
        await protocols.invoke_vision(
            _provider("gemini", "https://generativelanguage.googleapis.com", preset="gemini"),
            "gemini-2.5-flash",
            prompt="tag",
            image_b64="AAAA",
            mime_type="image/jpeg",
        )
        == "自拍 制服"
    )

    assert payloads[0]["messages"][0]["content"][0]["type"] == "image_url"
    assert payloads[0]["messages"][0]["content"][0]["image_url"]["url"] == "data:image/jpeg;base64,AAAA"

    assert payloads[1]["input"][0]["content"][0]["type"] == "input_image"
    assert payloads[1]["input"][0]["content"][0]["image_url"] == "data:image/png;base64,AAAA"

    assert payloads[2]["messages"][0]["content"][0]["type"] == "image"
    assert payloads[2]["messages"][0]["content"][0]["source"] == {
        "type": "base64",
        "media_type": "image/jpeg",
        "data": "AAAA",
    }

    assert payloads[3]["contents"][0]["parts"][0] == {
        "inlineData": {"mimeType": "image/jpeg", "data": "AAAA"}
    }


@pytest.mark.asyncio
async def test_invoke_audio_gemini_and_non_audio_not_implemented(monkeypatch):
    seen: list[dict] = []

    async def fake_post(url, payload, headers=None, custom_client=None, timeout=None):
        seen.append(payload)
        req = httpx.Request("POST", url)
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": "こんにちは"}]}}]},
            request=req,
        )

    monkeypatch.setattr("src.translator._post_json", fake_post)

    raw_audio = b"RIFFfakeaudio"
    out = await protocols.invoke_audio(
        _provider("gemini", "https://generativelanguage.googleapis.com", preset="gemini"),
        "gemini-2.5-flash",
        prompt="transcribe",
        audio_bytes=raw_audio,
        mime_type="audio/mp4",
    )
    assert out == "こんにちは"
    expected_b64 = base64.b64encode(raw_audio).decode("ascii")
    assert seen[0]["contents"][0]["parts"][0] == {
        "inlineData": {"mimeType": "audio/mp4", "data": expected_b64}
    }

    for proto in ("openai_chat", "openai_responses", "anthropic_messages"):
        with pytest.raises(NotImplementedError):
            await protocols.invoke_audio(
                _provider(proto, "https://api.example.com"),
                "m1",
                prompt="transcribe",
                audio_bytes=raw_audio,
                mime_type="audio/mp4",
            )


def test_deepseek_asr_capability_and_url_helpers():
    ds_anth = _provider("anthropic_messages", "https://api.deepseek.com/anthropic/v1/messages", preset="deepseek")
    ds_custom = _provider("openai_chat", "https://api.deepseek.com/v1", preset="custom")
    other = _provider("openai_chat", "https://relay.example.com/v1", preset="custom")
    gem = _provider("gemini", "https://generativelanguage.googleapis.com", preset="gemini")

    assert protocols.is_deepseek_asr_provider(ds_anth) is True
    assert protocols.is_deepseek_asr_provider(ds_custom) is True
    assert protocols.is_deepseek_asr_provider(other) is False
    assert protocols.supports_voice_provider(gem) is True
    assert protocols.supports_voice_provider(ds_anth) is True
    assert protocols.supports_voice_provider(ds_custom) is True
    assert protocols.supports_voice_provider(other) is False
    assert protocols.build_deepseek_asr_url(ds_anth) == "https://api.deepseek.com/v1/tools/asr"
    assert protocols.build_deepseek_asr_url(ds_custom) == "https://api.deepseek.com/v1/tools/asr"


@pytest.mark.asyncio
async def test_invoke_audio_deepseek_asr_passthrough_and_chunking(monkeypatch):
    seen_calls: list[tuple[str, str, dict[str, str], bytes, str]] = []

    async def fake_multipart(url, files, headers=None, custom_client=None, timeout=None):
        fname, data, mime = files["file"]
        seen_calls.append((url, fname, dict(headers or {}), data, mime))
        req = httpx.Request("POST", url)
        return httpx.Response(
            200,
            json={"request_id": "r1", "text": f"文字:{fname}", "duration_ms": 1200},
            request=req,
        )

    monkeypatch.setattr(protocols, "_post_multipart", fake_multipart)
    monkeypatch.setattr(protocols.shutil, "which", lambda _cmd: None)

    ds_prov = _provider(
        "anthropic_messages",
        "https://api.deepseek.com",
        id="deepseek",
        preset="deepseek",
        api_key="sk-ds-secret",
    )
    ogg_sample = b"OggS\x00\x02\x00\x00\x00\x00\x00\x00OpusHead\x01\x01\x38\x01" + b"\x00" * 32
    out = await protocols.invoke_audio(
        ds_prov,
        "deepseek-flash",
        prompt="transcribe",
        audio_bytes=ogg_sample,
        mime_type="audio/ogg",
    )
    assert json.loads(out) == {"transcript": "文字:voice.ogg", "translation": ""}
    assert len(seen_calls) == 1
    assert seen_calls[0][0] == "https://api.deepseek.com/v1/tools/asr"
    assert seen_calls[0][2]["Authorization"] == "Bearer sk-ds-secret"
    assert "x-api-key" not in seen_calls[0][2]

    # Verify ffmpeg segmented transcode path concatenates multiple chunks
    seen_calls.clear()
    monkeypatch.setattr(protocols.shutil, "which", lambda cmd: f"/usr/bin/{cmd}" if cmd == "ffmpeg" else None)

    def fake_run(cmd, capture_output=True, timeout=60, check=False):
        out_pattern = cmd[-1]
        out_dir = Path(out_pattern).parent
        (out_dir / "seg_000.ogg").write_bytes(b"OggSseg0")
        (out_dir / "seg_001.ogg").write_bytes(b"OggSseg1")
        return protocols.subprocess.CompletedProcess(cmd, 0, b"", b"")

    monkeypatch.setattr(protocols.subprocess, "run", fake_run)
    m4a_sample = b"\x00\x00\x00\x18ftypM4A \x00\x00\x00\x00m4abody"
    out2 = await protocols.invoke_audio(
        ds_prov,
        "deepseek-flash",
        prompt="transcribe",
        audio_bytes=m4a_sample,
        mime_type="audio/mp4",
    )
    assert json.loads(out2) == {"transcript": "文字:seg_000.ogg 文字:seg_001.ogg", "translation": ""}
    assert len(seen_calls) == 2


@pytest.mark.asyncio
async def test_fetch_provider_models_openai_and_gemini_formats():
    seen_headers: list[tuple[str, dict[str, str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append((str(request.url), dict(request.headers)))
        if "generativelanguage" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "name": "models/gemini-2.5-flash",
                            "displayName": "Gemini 2.5 Flash",
                            "supportedGenerationMethods": ["generateContent"],
                        },
                        {
                            "name": "models/embedding-001",
                            "displayName": "Embed",
                            "supportedGenerationMethods": ["embedContent"],
                        },
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "data": [
                    {"id": "deepseek-chat"},
                    {"id": "deepseek-embedding"},
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        g_models, g_raw = await protocols.fetch_provider_models(
            _provider(
                "gemini",
                "https://generativelanguage.googleapis.com",
                preset="gemini",
                api_key="AIza-gem",
            ),
            client=client,
        )
        assert g_models == [{"id": "gemini-2.5-flash", "display_name": "Gemini 2.5 Flash"}]
        assert g_raw == 2

        d_models, d_raw = await protocols.fetch_provider_models(
            _provider(
                "anthropic_messages",
                "https://api.deepseek.com",
                preset="deepseek",
                api_key="sk-ds",
            ),
            client=client,
        )
        assert d_models == [{"id": "deepseek-chat", "display_name": "deepseek-chat"}]
        assert d_raw == 2
        # DeepSeek models endpoint uses Bearer auth
        assert seen_headers[1][0] == "https://api.deepseek.com/models"
        assert seen_headers[1][1].get("authorization") == "Bearer sk-ds"


@pytest.mark.asyncio
async def test_test_provider_connection_with_and_without_model_and_secret_redaction():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "gpt-5.2"}]})
        if request.method == "POST" and "fail-auth" in str(request.url):
            return httpx.Response(401, text="Unauthorized for key sk-top-secret-999")
        if request.method == "POST":
            return httpx.Response(200, json={"output_text": "OK"})
        return httpx.Response(404, text="not found")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        # 1. With model: sends ping POST
        res_model = await protocols.test_provider_connection(
            _provider("openai_responses", "https://api.openai.com", preset="openai", api_key="sk-ok"),
            model="gpt-5.2",
            client=client,
        )
        assert res_model["ok"] is True
        assert res_model["model"] == "gpt-5.2"
        assert res_model["error_code"] == ""
        assert isinstance(res_model["latency_ms"], int) and res_model["latency_ms"] >= 0

        # 2. Without model: probes /models GET
        res_no_model = await protocols.test_provider_connection(
            _provider("openai_responses", "https://api.openai.com", preset="openai", api_key="sk-ok"),
            client=client,
        )
        assert res_no_model["ok"] is True
        assert res_no_model["model"] == ""
        assert res_no_model["error_code"] == ""

        # 3. Failure redacts provider.api_key
        res_fail = await protocols.test_provider_connection(
            _provider(
                "openai_responses",
                "https://fail-auth.example.com",
                preset="openai",
                api_key="sk-top-secret-999",
            ),
            model="gpt-5.2",
            client=client,
        )
        assert res_fail["ok"] is False
        assert res_fail["error_code"] == "http_401"
        assert "sk-top-secret-999" not in res_fail["message"]


@pytest.mark.asyncio
async def test_per_provider_proxy_override_uses_resolved_proxy(monkeypatch):
    monkeypatch.setattr(cfg, "PROXY", "http://127.0.0.1:7890", raising=False)
    created_proxies: list[str | None] = []

    class FakeAsyncClient:
        def __init__(self, *, timeout=None, proxy=None, follow_redirects=True, limits=None):
            created_proxies.append(proxy)
            self.is_closed = False

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, json=None, headers=None, timeout=None):
            req = httpx.Request("POST", url)
            return httpx.Response(200, json={"choices": [{"message": {"content": "local-ok"}}]}, request=req)

    monkeypatch.setattr("src.translation.protocols._make_proxy_client", lambda proxy, timeout: FakeAsyncClient(timeout=timeout, proxy=proxy))

    # Loopback with use_proxy="auto" must bypass global cfg.PROXY -> proxy=None
    local_p = _provider("openai_chat", "http://127.0.0.1:8317", auth_mode="none", api_key="", use_proxy="auto")
    out = await protocols.invoke_text(local_p, "local-model", prompt="hi")
    assert out == "local-ok"
    assert created_proxies == [None]


@pytest.mark.asyncio
async def test_gemini_schema_degrades_stepwise_and_effort_400_bubbles(monkeypatch):
    protocols._UNSUPPORTED_SCHEMA_MODELS.clear()
    protocols._UNSUPPORTED_JSON_OBJECT_MODELS.clear()
    seen_gen_cfgs: list[dict] = []

    async def fake_post(url, payload, headers=None, custom_client=None, timeout=None):
        req = httpx.Request("POST", url)
        if "/messages" in url:
            return httpx.Response(400, text="output_config.effort is invalid for this model", request=req)
        gen_cfg = payload.get("generationConfig", {})
        seen_gen_cfgs.append(dict(gen_cfg))
        if "responseSchema" in gen_cfg:
            return httpx.Response(400, text='Unknown name "responseSchema"', request=req)
        if "responseMimeType" in gen_cfg:
            return httpx.Response(400, text='Unknown name "responseMimeType"', request=req)
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}}]},
            request=req,
        )

    monkeypatch.setattr("src.translator._post_json", fake_post)

    # Gemini degrades responseSchema -> responseMimeType -> prompt across 2 bounded retries
    gem_p = _provider("gemini", "https://generativelanguage.googleapis.com", id="gem-deg", preset="gemini")
    out = await protocols.invoke_text(
        gem_p,
        "gemini-2.5-flash",
        prompt="hi",
        gemini_schema={"type": "OBJECT", "properties": {"ok": {"type": "BOOLEAN"}}},
    )
    assert out == '{"ok": true}'
    assert len(seen_gen_cfgs) == 3
    assert "responseSchema" in seen_gen_cfgs[0] and "responseMimeType" in seen_gen_cfgs[0]
    assert "responseSchema" not in seen_gen_cfgs[1] and "responseMimeType" in seen_gen_cfgs[1]
    assert "responseSchema" not in seen_gen_cfgs[2] and "responseMimeType" not in seen_gen_cfgs[2]

    # Claude effort 400 MUST bubble up even when json_schema is attached
    anth_p = _provider("anthropic_messages", "https://api.anthropic.com", id="ant-eff", preset="claude")
    with pytest.raises(ProviderHTTPError) as exc_info:
        await protocols.invoke_text(
            anth_p,
            "claude-opus-4-6",
            prompt="hi",
            thinking="high",
            json_schema={"type": "object", "properties": {"ok": {"type": "boolean"}}},
        )
    assert exc_info.value.status_code == 400


@pytest.mark.asyncio
async def test_fetch_models_error_and_probe_network_error_redact_api_key():
    def handler(request: httpx.Request) -> httpx.Response:
        if "connect-fail" in str(request.url):
            raise httpx.ConnectError("dial tcp failed with token sk-secret-net")
        return httpx.Response(403, text="Forbidden key sk-secret-403")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ProviderHTTPError) as exc_info:
            await protocols.fetch_provider_models(
                _provider("openai_chat", "https://bad.example.com", api_key="sk-secret-403"),
                client=client,
            )
        assert exc_info.value.status_code == 403
        assert "sk-secret-403" not in exc_info.value.body

        probe = await protocols.test_provider_connection(
            _provider("openai_chat", "https://connect-fail.example.com", api_key="sk-secret-net"),
            client=client,
        )
        assert probe["ok"] is False
        assert probe["error_code"] == "connect_error"
        assert "sk-secret-net" not in probe["message"]


@pytest.mark.asyncio
async def test_redact_secret_strips_whitespace_trimmed_and_url_encoded_variants(monkeypatch):
    from urllib.parse import quote

    raw_padded = "  sk-pad+key/123=  "
    trimmed = raw_padded.strip()
    encoded = quote(trimmed, safe="")

    # Direct helper redacts raw, trimmed, and URL-encoded forms
    sample = f"raw={raw_padded} trimmed={trimmed} url={encoded}"
    redacted = protocols._redact_secret(sample, raw_padded)
    assert raw_padded not in redacted
    assert trimmed not in redacted
    assert encoded not in redacted
    assert redacted.count("[REDACTED]") == 3

    # End-to-end invoke_text with whitespace-padded api_key redacts trimmed & encoded echoes
    async def fail_401(url, payload, headers=None, custom_client=None, timeout=None):
        req = httpx.Request("POST", url)
        return httpx.Response(
            401,
            text=f"Auth failed for {trimmed} and ?key={encoded}",
            request=req,
        )

    monkeypatch.setattr("src.translator._post_json", fail_401)
    p = _provider("openai_chat", "https://api.openai.com", api_key=raw_padded)
    with pytest.raises(ProviderHTTPError) as exc_info:
        await protocols.invoke_text(p, "gpt-4o", prompt="hi")
    assert trimmed not in exc_info.value.body
    assert encoded not in exc_info.value.body
    assert trimmed not in str(exc_info.value)


def test_build_auth_headers_blocks_auth_and_cookie_extra_headers():
    p = _provider(
        "openai_chat",
        "https://api.openai.com",
        preset="openai",
        api_key="sk-real",
        extra_headers={
            "Authorization": "Bearer spoofed",
            "Proxy-Authorization": "Basic spoofed",
            "x-api-key": "spoofed",
            "X-Goog-Api-Key": "spoofed",
            "api-key": "spoofed",
            "Cookie": "sid=evil",
            "Set-Cookie": "sid=evil",
            "X-Safe-Header": "allowed",
        },
    )
    h = protocols.build_auth_headers(p)
    assert h == {"Authorization": "Bearer sk-real", "X-Safe-Header": "allowed"}


@pytest.mark.asyncio
async def test_test_provider_connection_falls_back_when_minimal_thinking_rejected(monkeypatch):
    seen_thinking: list[str] = []

    async def fake_invoke_text(provider, model, **kwargs):
        lvl = kwargs.get("thinking", "")
        seen_thinking.append(lvl)
        if lvl == "none":
            raise ProviderHTTPError(
                400,
                '{"error":{"code":400,"message":"Thinking level MINIMAL is not supported for this model."}}',
                provider_id=provider.id,
                model=model,
            )
        return "OK"

    monkeypatch.setattr(protocols, "invoke_text", fake_invoke_text)
    res = await protocols.test_provider_connection(
        _provider("gemini", "https://generativelanguage.googleapis.com", preset="gemini"),
        model="gemini-3.8-flash",
    )
    assert res["ok"] is True
    assert seen_thinking == ["none", "low"]


