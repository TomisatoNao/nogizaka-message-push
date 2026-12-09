"""NapCat 冨里奈央 AI 拟人对话模块与 CPA 接入测试。"""

from __future__ import annotations

import asyncio
import socket

import pytest

from src.platforms.napcat_chat import NapCatChatService
from src.platforms.napcat_listener import NapCatInboundListener


@pytest.fixture(autouse=True)
def _default_ai_key(monkeypatch):
    import src.config.config as cfg

    monkeypatch.setattr(cfg, "GEMINI_API_KEY", "AIza-default-test-key", raising=False)
    monkeypatch.setattr(cfg, "GEMINI_PRIMARY_API_KEY", "", raising=False)
    monkeypatch.setattr(cfg, "ZHIPU_API_KEY", "", raising=False)


def _chat_config(**chat_overrides):
    inbound_overrides = {}
    for k in ("listen_host", "listen_port"):
        if k in chat_overrides:
            inbound_overrides[k] = chat_overrides.pop(k)
    return {
        "enable_napcat_qq": True,
        "napcat_routes": [{"group_id": 123456}],
        "napcat_inbound": {
            "enabled": True,
            "queue_size": 4,
            "workers": 1,
            "cooldown_seconds": 0,
            **inbound_overrides,
        },
        "napcat_ai_chat": {
            "enabled": True,
            "cpa_base_url": "http://127.0.0.1:8317",
            "cpa_api_key": "test-key",
            "cpa_model": "luna",
            "require_at": True,
            "trigger_keywords": ["奈央", "奈央酱", "なおなお"],
            "cooldown_user_seconds": 2.0,
            "cooldown_group_seconds": 1.0,
            "max_context_turns": 4,
            "context_ttl_seconds": 30.0,
            **chat_overrides,
        },
    }


def test_extract_trigger_and_text():
    service = NapCatChatService(config_provider=lambda: _chat_config(require_at=True))

    # 1. OneBot segment @ 触发
    event_seg = {
        "message": [
            {"type": "at", "data": {"qq": "111222"}},
            {"type": "text", "data": {"text": "  今天开心吗？  "}},
        ],
        "raw_message": "[CQ:at,qq=111222] 今天开心吗？",
    }
    triggered, text = service.extract_trigger_and_text(event_seg, "", self_id="111222")
    assert triggered is True
    assert text == "今天开心吗？"

    # 2. CQ 码 @ 触发
    event_cq = {
        "message": "[CQ:at,qq=111222] 奈央酱吃草莓大福了吗？",
        "raw_message": "[CQ:at,qq=111222] 奈央酱吃草莓大福了吗？",
    }
    triggered, text = service.extract_trigger_and_text(event_cq, event_cq["raw_message"], self_id="111222")
    assert triggered is True
    assert text == "吃草莓大福了吗？"

    # 3. 关键词触发（require_at=False 时无需@）
    service_no_at = NapCatChatService(config_provider=lambda: _chat_config(require_at=False))
    event_kw = {
        "message": [{"type": "text", "data": {"text": "奈央 早上好呀！"}}],
        "raw_message": "奈央 早上好呀！",
    }
    triggered, text = service_no_at.extract_trigger_and_text(event_kw, event_kw["raw_message"], self_id="111222")
    assert triggered is True
    assert text == "早上好呀！"

    # 3.1 纯关键词但在 require_at=True 时不触发（严格要求@）
    triggered_strict, _ = service.extract_trigger_and_text(event_kw, event_kw["raw_message"], self_id="111222")
    assert triggered_strict is False

    # 3.2 @ 且携带关键词前缀时，剥离关键词保留有效提问
    event_at_kw = {
        "message": [
            {"type": "at", "data": {"qq": "111222"}},
            {"type": "text", "data": {"text": " 奈央 早上好呀！"}},
        ],
        "raw_message": "[CQ:at,qq=111222] 奈央 早上好呀！",
    }
    triggered_at_kw, text_at_kw = service.extract_trigger_and_text(event_at_kw, event_at_kw["raw_message"], self_id="111222")
    assert triggered_at_kw is True
    assert text_at_kw == "早上好呀！"

    # 4. 仅 @ 机器人，无提问文字（快捷打招呼）
    event_empty = {
        "message": [{"type": "at", "data": {"qq": "111222"}}],
        "raw_message": "[CQ:at,qq=111222]",
    }
    triggered, text = service.extract_trigger_and_text(event_empty, event_empty["raw_message"], self_id="111222")
    assert triggered is True
    assert text == ""

    # 5. 未提及且无关键词
    event_none = {
        "message": [{"type": "text", "data": {"text": "今天乃木坂有live吗？"}}],
        "raw_message": "今天乃木坂有live吗？",
    }
    triggered, text = service.extract_trigger_and_text(event_none, event_none["raw_message"], self_id="111222")
    assert triggered is False
    assert text == ""


def test_chat_rate_limiting():
    service = NapCatChatService(config_provider=lambda: _chat_config())

    # 首次不限流
    assert service.check_rate_limit("123456", "999") is False

    # 立即再次触发应被单人限流
    assert service.check_rate_limit("123456", "999") is True

    # 同群不同人应被单群限流 (group cooldown = 1.0s)
    assert service.check_rate_limit("123456", "888") is True


def test_context_sliding_window_and_ttl():
    service = NapCatChatService(config_provider=lambda: _chat_config(max_context_turns=4, context_ttl_seconds=1.0))

    # 初始上下文为空
    assert service.get_context("123456", "999") == []

    # 追加两轮（4条消息）
    service.append_context("123456", "999", "你好", "你好呀～")
    service.append_context("123456", "999", "今天吃了什么", "吃了甜甜圈！")

    ctx = service.get_context("123456", "999")
    assert len(ctx) == 4
    assert ctx[0]["content"] == "你好"

    # 追加第3轮，由于 max_context_turns=4，最早的应被截断
    service.append_context("123456", "999", "喜欢拍照吗", "最喜欢胶片机啦！")
    ctx2 = service.get_context("123456", "999")
    assert len(ctx2) == 4
    assert ctx2[0]["content"] == "今天吃了什么"
    assert ctx2[-1]["content"] == "最喜欢胶片机啦！"


@pytest.mark.asyncio
async def test_empty_query_fast_greeting():
    service = NapCatChatService(config_provider=lambda: _chat_config())
    reply = await service.call_cpa("123456", "999", "")
    assert "戳戳脸颊" in reply


@pytest.mark.asyncio
async def test_cpa_call_and_code_sanitizing(monkeypatch):
    from src import translator
    import src.config.config as cfg
    import httpx

    translator.clear_primary_key_cooldown()
    translator.clear_all_model_cooldowns()
    monkeypatch.setattr(cfg, "GEMINI_PRIMARY_API_KEY", "", raising=False)
    monkeypatch.setattr(cfg, "GEMINI_API_KEY", "AIza-free-test", raising=False)
    monkeypatch.setattr(cfg, "ZHIPU_API_KEY", "", raising=False)
    monkeypatch.setattr(
        cfg,
        "GEMINI_MODELS",
        [{"name": "gemini-3.1-flash-lite", "url": "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.1-flash-lite:generateContent"}],
        raising=False,
    )
    monkeypatch.setattr(cfg, "PROXY", "", raising=False)
    service = NapCatChatService(config_provider=lambda: _chat_config())

    mock_gemini_resp = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {"text": "```python\ndef foo(): pass\n``` 诶嘿嘿，奈央不写代码，奈央想吃草莓大福！"}
                    ]
                }
            }
        ]
    }

    async def fake_post(self, url, **kwargs):
        return httpx.Response(200, json=mock_gemini_resp, request=httpx.Request("POST", str(url)))

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    reply = await service.call_cpa("123456", "999", "你能帮我写个脚本吗？")
    assert "```" not in reply
    assert "草莓大福" in reply
    assert service._last_provider_label == "gemini-3.1-flash-lite(gemini-free)"


@pytest.mark.asyncio
async def test_listener_dispatches_to_chat_when_no_urls():
    sent_messages = []

    async def mock_sender(gid, chain):
        sent_messages.append((gid, chain))

    port_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    port_socket.bind(("127.0.0.1", 0))
    port = port_socket.getsockname()[1]
    port_socket.close()

    config = _chat_config(listen_host="127.0.0.1", listen_port=port)
    listener = NapCatInboundListener(
        config_provider=lambda: config,
        event_token="test-secret",
    )
    listener.chat_service._sender = mock_sender

    assert await listener.start() is True
    try:
        # 发送仅包含 @机器人 的打招呼事件（触发快速回帖）
        event = {
            "post_type": "message",
            "message_type": "group",
            "group_id": 123456,
            "user_id": 987654,
            "self_id": 111222,
            "message_id": 1001,
            "message": [
                {"type": "at", "data": {"qq": "111222"}},
            ],
            "raw_message": "[CQ:at,qq=111222]",
        }

        result = listener.accept_event(event, source="test")
        assert result == "chat_queued"

        for _ in range(40):
            if sent_messages:
                break
            await asyncio.sleep(0.025)

        assert len(sent_messages) == 1
        gid, chain = sent_messages[0]
        assert gid == 123456
        assert any("戳戳脸颊" in str(seg.get("data", {}).get("text", "")) for seg in chain)
    finally:
        await listener.stop()


def test_missing_credentials_disables_chat(monkeypatch):
    import src.config.config as cfg

    monkeypatch.setattr(cfg, "GEMINI_PRIMARY_API_KEY", "", raising=False)
    monkeypatch.setattr(cfg, "GEMINI_API_KEY", "", raising=False)
    monkeypatch.setattr(cfg, "ZHIPU_API_KEY", "", raising=False)
    s1 = NapCatChatService(config_provider=lambda: _chat_config())
    assert s1.is_enabled() is False

    # 配置任意免费 Gemini Key 即就绪
    monkeypatch.setattr(cfg, "GEMINI_API_KEY", "AIza-free-ok", raising=False)
    assert s1.is_enabled() is True


def test_allowed_groups_filtering():
    service = NapCatChatService(config_provider=lambda: _chat_config(allowed_groups=[123456]))

    # 白名单内的群允许
    event_ok = {
        "message": [{"type": "at", "data": {"qq": "111222"}}],
        "raw_message": "[CQ:at,qq=111222] 你好",
        "group_id": 123456,
        "user_id": 999,
        "self_id": 111222,
    }
    accepted, reason = service.try_accept_event(event_ok)
    assert accepted is True
    assert reason == "queued"

    # 白名单外的群拒绝
    event_rejected = dict(event_ok, group_id=999999)
    accepted2, reason2 = service.try_accept_event(event_rejected)
    assert accepted2 is False
    assert reason2 == "group_not_allowed"


def test_message_id_deduplication():
    service = NapCatChatService(config_provider=lambda: _chat_config(cooldown_user_seconds=0, cooldown_group_seconds=0))
    event = {
        "message": [{"type": "at", "data": {"qq": "111222"}}, {"type": "text", "data": {"text": "你好"}}],
        "raw_message": "[CQ:at,qq=111222] 你好",
        "group_id": 123456,
        "user_id": 999,
        "self_id": 111222,
        "message_id": "msg_duplicate_test_1001",
    }
    # 第一次正常入队
    acc1, r1 = service.try_accept_event(event)
    assert acc1 is True
    assert r1 == "queued"

    # 相同 message_id 再次上报被拒绝
    acc2, r2 = service.try_accept_event(event)
    assert acc2 is False
    assert r2 == "duplicate"


def test_query_length_truncation():
    service = NapCatChatService(config_provider=lambda: _chat_config(max_query_length=50))
    event = {
        "message": [{"type": "at", "data": {"qq": "111222"}}, {"type": "text", "data": {"text": "A" * 200}}],
        "raw_message": "[CQ:at,qq=111222] " + "A" * 200,
        "group_id": 123456,
        "user_id": 999,
        "self_id": 111222,
        "message_id": "msg_len_1",
    }
    acc, r = service.try_accept_event(event)
    assert acc is True
    job = service._queue.get_nowait()
    assert len(job.text) == 50


@pytest.mark.asyncio
async def test_cpa_http_error_handling(monkeypatch):
    from src import translator
    import src.config.config as cfg
    import httpx

    translator.clear_primary_key_cooldown()
    translator.clear_all_model_cooldowns()
    monkeypatch.setattr(cfg, "GEMINI_PRIMARY_API_KEY", "", raising=False)
    monkeypatch.setattr(cfg, "GEMINI_API_KEY", "AIza-free-test", raising=False)
    monkeypatch.setattr(cfg, "ZHIPU_API_KEY", "", raising=False)
    monkeypatch.setattr(
        cfg,
        "GEMINI_MODELS",
        [{"name": "gemini-3.1-flash-lite", "url": "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.1-flash-lite:generateContent"}],
        raising=False,
    )
    monkeypatch.setattr(cfg, "PROXY", "", raising=False)
    service = NapCatChatService(config_provider=lambda: _chat_config())

    # 当全部模型均返回异常时，优雅返回兜底回复且不抛异常
    async def fake_post_err(self, url, **kwargs):
        return httpx.Response(429, text="rate limited", request=httpx.Request("POST", str(url)))

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post_err)
    res = await service.call_cpa("123456", "999", "你好")
    assert "走神" in res
    assert service._last_provider_label == "unavailable"
    translator.clear_all_model_cooldowns()


@pytest.mark.asyncio
async def test_service_start_stop_cleans_queue():
    service = NapCatChatService(config_provider=lambda: _chat_config(workers=2))
    assert await service.start() is True
    assert service.running is True

    # 停止服务，确保任务队列清空
    await service.stop()
    assert service.running is False
    assert service._queue.empty() is True


def test_default_tomisato_nao_prompt_humanized():
    from src.platforms.napcat_chat import DEFAULT_TOMISATO_NAO_PROMPT

    # 1. 严格禁止把粉丝称呼为闹友/なお友/闹糕
    assert "严禁使用「闹友」、「なお友」、「闹糕」" in DEFAULT_TOMISATO_NAO_PROMPT
    assert "直接使用人称/指示代词「你」（单人）或「你们」（群体/大家）" in DEFAULT_TOMISATO_NAO_PROMPT

    # 2. Few-shot 范例部分绝不可出现任何闹友/なお友/闹糕等虚假标签
    few_shot_part = DEFAULT_TOMISATO_NAO_PROMPT.split("【Few-shot 语感参考范例】")[-1]
    for forbidden in ["闹友", "なお友", "闹糕", "粉丝"]:
        assert forbidden not in few_shot_part

    # 3. 包含核心纪律约束
    assert "严禁输出任何计算机代码" in DEFAULT_TOMISATO_NAO_PROMPT
    assert "严禁承认自己是 AI" in DEFAULT_TOMISATO_NAO_PROMPT


def test_sanitize_ai_reply_filters_forbidden_vocatives():
    from src.platforms.napcat_chat import _sanitize_ai_reply

    # 1. 真实群聊截屏复现：包含“闹友今天过得怎么样呀”
    raw_shot = "来啦来啦！奈央刚好在偷偷吃布丁呢，闹友今天过得怎么样呀？(´v｀)"
    assert _sanitize_ai_reply(raw_shot) == "来啦来啦！奈央刚好在偷偷吃布丁呢，你今天过得怎么样呀？(´v｀)"

    # 2. 句首独立呼唤：闹友，下午好 -> 下午好
    assert _sanitize_ai_reply("闹友，下午好呀～") == "下午好呀～"
    assert _sanitize_ai_reply("闹友！奈央在发呆呢") == "奈央在发呆呢"

    # 3. 群体称呼：闹友们 / なお友们 / 闹糕们 -> 你们
    assert _sanitize_ai_reply("闹友们今天开心吗？") == "你们今天开心吗？"
    assert _sanitize_ai_reply("なお友们在干嘛呢") == "你们在干嘛呢"

    # 4. 其他单独出现的称谓 -> 你
    assert _sanitize_ai_reply("なお友今天吃什么了") == "你今天吃什么了"
    assert _sanitize_ai_reply("闹糕今天怎么样") == "你今天怎么样"
    assert _sanitize_ai_reply("其实闹友你很棒") == "其实你很棒"


def test_legacy_prompt_self_healing():
    from src.platforms.napcat_chat import DEFAULT_TOMISATO_NAO_PROMPT, NapCatChatService

    # 模拟历史 config.json 中写死的旧版带“闹友”的 prompt
    legacy_prompt = (
        "你现在正在自己的粉丝专属群（QQ群）里，称呼粉丝为「闹友」，直接进行对话。\n"
        "群友：奈央晚安！\n奈央：闹友晚安呀～"
    )
    service = NapCatChatService(config_provider=lambda: _chat_config(system_prompt=legacy_prompt))

    # 验证内存中已被静默自愈为最新的规范提示词，彻底剔除旧版脏配置
    active_prompt = service.settings()["system_prompt"]
    assert active_prompt == DEFAULT_TOMISATO_NAO_PROMPT
    assert "严禁使用「闹友」" in active_prompt

@pytest.mark.asyncio
async def test_ai_chat_uses_primary_paid_gemini_and_falls_back_to_free_gemini_and_zhipu(monkeypatch):
    from src import translator
    import src.config.config as cfg
    import httpx

    translator.clear_primary_key_cooldown()
    translator.clear_all_model_cooldowns()
    monkeypatch.setattr(cfg, "GEMINI_PRIMARY_API_KEY", "AQ.fake-paid-chat-key", raising=False)
    monkeypatch.setattr(cfg, "GEMINI_API_KEY", "AIza-free-fallback-key", raising=False)
    monkeypatch.setattr(cfg, "ZHIPU_API_KEY", "zhipu-fallback-key", raising=False)
    monkeypatch.setattr(
        cfg,
        "GEMINI_PRIMARY_MODELS",
        [{"name": "gemini-4-neon", "url": "https://generativelanguage.googleapis.com/v1beta/models/gemini-4-neon:generateContent"}],
        raising=False,
    )
    monkeypatch.setattr(
        cfg,
        "GEMINI_MODELS",
        [
            {"name": "gemini-3.1-flash-lite", "url": "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.1-flash-lite:generateContent"},
            {"name": "glm-4-flash", "provider": "zhipu", "url": "https://open.bigmodel.cn/api/paas/v4/chat/completions"},
        ],
        raising=False,
    )
    monkeypatch.setattr(cfg, "PROXY", "", raising=False)
    service = NapCatChatService(config_provider=lambda: _chat_config())

    seen_calls: list[tuple[str, str]] = []

    async def fake_post(self, url, **kwargs):
        api_key = (kwargs.get("headers") or {}).get("x-goog-api-key", "")
        seen_calls.append((str(url), api_key))
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": "奈央刚吃完**草莓大福**啦～"}]}}]},
            request=httpx.Request("POST", str(url)),
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    reply1 = await service.call_cpa("123456", "999", "今天吃啥啦？", sender_name="小明")
    assert reply1 == "奈央刚吃完草莓大福啦～"
    assert service._last_provider_label == "gemini-4-neon(gemini-primary)"
    assert seen_calls[0][1] == "AQ.fake-paid-chat-key"

    # 主用付费 Key 返回 403 -> 同轮立刻无感回退到免费 Gemini Key
    seen_calls.clear()

    async def fake_post_403(self, url, **kwargs):
        api_key = (kwargs.get("headers") or {}).get("x-goog-api-key", "")
        seen_calls.append((str(url), api_key))
        if api_key == "AQ.fake-paid-chat-key":
            return httpx.Response(403, text="API_KEY_INVALID", request=httpx.Request("POST", str(url)))
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": "免费 Gemini 无感回退回复！"}]}}]},
            request=httpx.Request("POST", str(url)),
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post_403)
    reply2 = await service.call_cpa("123456", "999", "还在吗？")
    assert reply2 == "免费 Gemini 无感回退回复！"
    assert translator.is_primary_key_cooling() is True
    assert translator.primary_key_cooldown_remaining() > 0
    assert service._last_provider_label == "gemini-3.1-flash-lite(gemini-free)"
    assert len(seen_calls) == 2

    # 免费 Gemini 也触发 429 -> 自动兜底至智谱 GLM-4-Flash
    seen_calls.clear()

    async def fake_post_zhipu_fallback(self, url, **kwargs):
        seen_calls.append((str(url), ""))
        if "bigmodel.cn" in str(url):
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": "智谱 GLM 兜底回复！"}}]},
                request=httpx.Request("POST", str(url)),
            )
        return httpx.Response(429, text="quota", request=httpx.Request("POST", str(url)))

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post_zhipu_fallback)
    reply3 = await service.call_cpa("123456", "999", "晚安呀")
    assert reply3 == "智谱 GLM 兜底回复！"
    assert service._last_provider_label == "glm-4-flash(zhipu)"

    translator.clear_primary_key_cooldown()
    translator.clear_all_model_cooldowns()

@pytest.mark.asyncio
async def test_process_job_includes_native_reply_quote_segment():
    from src.platforms.napcat_chat import NapCatChatJob
    sent = []
    async def mock_sender(gid, chain):
        sent.append((gid, chain))
        return True
    service = NapCatChatService(config_provider=lambda: _chat_config(), sender=mock_sender)
    job = NapCatChatJob(group_id="123456", user_id="999", message_id="-12345678", text="", received_at=0.0)
    await service._process_job(job)
    assert len(sent) == 1
    _, chain = sent[0]
    assert chain[0] == {"type": "reply", "data": {"id": "-12345678"}}
    assert chain[1] == {"type": "at", "data": {"qq": "999"}}


@pytest.mark.asyncio
async def test_explicit_ai_providers_do_not_force_compact_memory_prompt(monkeypatch):
    import src.config.config as cfg
    from src.platforms import napcat_chat_memory

    monkeypatch.setattr(cfg, "GEMINI_PRIMARY_API_KEY", "", raising=False)
    monkeypatch.setattr(cfg, "GEMINI_API_KEY", "", raising=False)
    monkeypatch.setattr(cfg, "ZHIPU_API_KEY", "", raising=False)
    monkeypatch.setenv("AI_PROVIDER_OPENAI_CHAT_API_KEY", "sk-explicit-chat-key")
    monkeypatch.setattr(
        cfg,
        "AI_PROVIDERS",
        [
            {
                "id": "openai_chat",
                "name": "OpenAI Chat",
                "preset": "openai",
                "protocol": "openai_responses",
                "base_url": "https://api.openai.com",
                "auth_mode": "api_key",
                "api_key_env": "AI_PROVIDER_OPENAI_CHAT_API_KEY",
                "enabled": True,
            }
        ],
        raising=False,
    )
    monkeypatch.setattr(
        cfg,
        "AI_ROUTES",
        {"chat": [{"provider_id": "openai_chat", "model": "gpt-5", "thinking": "none", "enabled": True}]},
        raising=False,
    )

    seen_compact: list[bool] = []

    def _fake_memory_prompt(query: str, *, compact: bool = False) -> str:
        seen_compact.append(compact)
        return ""

    monkeypatch.setattr(napcat_chat_memory, "build_persona_memory_prompt", _fake_memory_prompt)

    service = NapCatChatService(config_provider=lambda: _chat_config())

    async def _fake_call_unified(_sys: str, _hist: list, _q: str):
        return "奈央今天超开心哒～", "openai_chat/gpt-5"

    monkeypatch.setattr(service, "_call_unified_models", _fake_call_unified)
    reply = await service.call_cpa("123456", "999", "今天开心吗？")
    assert "开心" in reply
    assert seen_compact == [False]

