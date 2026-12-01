# ============================================================
# translator.py — Gemini 翻译（解耦段落级对照引擎与模型 Failover）
# ============================================================
import asyncio
import base64
import hashlib
import json
import time
import httpx
from src.blog_content import (
    blocks_to_interleaved_html as blocks_to_html,
    flatten_html_blocks as _flatten_html_blocks,
)

import src.config.config as cfg
from src.logger import log_all
from src.utils import RateLimiter

# ---- 模块级状态（由 initialize() 在事件循环内创建） ----
_limiter: RateLimiter = None   # type: ignore
_http_client: httpx.AsyncClient | None = None   # 共享连接池；未注入时按需临时创建
_trans_cache: dict[tuple[str, str], str] = {}   # (member_name, text_hash) -> translated
_voice_cache: dict[tuple[str, str], tuple[str, str, str]] = {}  # (member_name, audio_sha256) -> (transcript, translation, model)
_blog_cache: dict[tuple[str, str], str] = {}    # (member_name, html_hash) -> translated_html
_blog_structured_cache: dict[tuple[str, str], tuple] = {}   # (member_name, html_hash) -> (结构化块列表, 模型名)
_MAX_CACHE_SIZE = 1000


def _safe_float_config(name: str, default: float, minimum: float = 0.0) -> float:
    """读取翻译运行参数并提供安全兜底。

    配置文件支持热重载，运行时值可能来自用户编辑，不能假设一定是合法数字。
    """
    try:
        value = float(getattr(cfg, name, default))
    except (TypeError, ValueError):
        return default
    return max(minimum, value)


def _model_timeout() -> float:
    """单次模型 HTTP 请求超时（秒）。"""
    return _safe_float_config("TRANSLATE_TIMEOUT", 90.0, minimum=1.0)


def _blog_total_timeout() -> float:
    """单篇博客翻译的总预算（秒）。

    总预算独立于单模型超时，避免多个模型逐一等待后让 Web 请求无限期阻塞。
    """
    return _safe_float_config("TRANSLATE_TOTAL_TIMEOUT", 180.0, minimum=1.0)


def create_client(timeout: float | None = None) -> httpx.AsyncClient:
    """创建与主循环一致的翻译 HTTP 客户端。

    WebUI 手动翻译运行在独立线程/事件循环中，不能直接复用主循环的
    ``AsyncClient``。该工厂保证它仍使用相同的代理、重定向和连接池策略。
    """
    req_timeout = timeout if timeout is not None else _model_timeout()
    proxy_url = getattr(cfg, "PROXY", "") or None
    return httpx.AsyncClient(
        timeout=req_timeout,
        proxy=proxy_url,
        follow_redirects=True,
        limits=httpx.Limits(max_connections=4, max_keepalive_connections=2),
    )


def invalidate_blog_cache(member_name: str = "", html: str = "") -> bool:
    """使指定博客的结构化翻译缓存失效，返回是否删除了缓存项。"""
    if not html:
        return False
    cache_key = (member_name, _get_text_hash(html))
    removed = False
    if _blog_structured_cache.pop(cache_key, None) is not None:
        removed = True
    if _blog_cache.pop(cache_key, None) is not None:
        removed = True
    return removed


def describe_exception(exc: BaseException) -> str:
    """将网络/模型异常归一化为不泄露凭据的可检索错误码。"""
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError, httpx.TimeoutException)):
        return "timeout"
    if isinstance(exc, httpx.ProxyError):
        return "proxy_error"
    if isinstance(exc, httpx.ConnectError):
        return "connect_error"
    if isinstance(exc, httpx.HTTPStatusError):
        status = getattr(getattr(exc, "response", None), "status_code", None)
        return f"http_{status}" if status else "http_error"
    if isinstance(exc, httpx.HTTPError):
        return "http_error"
    if isinstance(exc, (json.JSONDecodeError, ValueError, TypeError)):
        return "invalid_response"
    return type(exc).__name__.lower() or "unknown_error"

_GROUP_DISPLAY: dict[str, str] = {
    "nogizaka46": "乃木坂46",
    "hinatazaka46": "日向坂46",
    "sakurazaka46": "櫻坂46",
    "yodel": "吉本坂46",
}

_PROMPT_TEMPLATE = (
    "你是一名专业、精准的日中翻译器。\n"
    "以下是{group_name}成员{member_name}发送的一条消息正文，请将其翻译为简体中文。\n\n"
    "【核心翻译原则（极其重要，违者视为严重错误）】：\n"
    "1. 忠实直译，严禁脑补扩写（绝对硬性红线）：\n"
    "   - 严格忠实于原文：原文说了什么就翻译什么，字面含义是什么就翻译什么。\n"
    "   - 【绝对严禁】自行脑补、续写、扩写、编造或添加任何原文中不存在的问候、天气、反问、寒暄或对话内容！\n"
    "   - 当原文仅为简短词句、拟声词或叹词（如「いひひ」「えへへ」「うーん」）时，【仅需翻译该词本身】（如「嘻嘻」「嘿嘿」「唔……」），严禁添加任何额外句子！\n"
    "2. 角色定位：\n"
    "   - 你只是中立的文本翻译器，绝不是偶像本人也不是粉丝，严禁以第一人称或反问口吻与用户聊天互动。\n"
    "3. 专有名词与人名爱称规范：\n"
    "   - 假名爱称：平假名/片假名昵称（如「xxちゃん」「xxたん」）保留日文假名+酱（如「xx酱」），严禁擅自硬译为生僻汉字。\n"
    "   - 汉字全名：仅在原文出现完整汉字姓名时才使用标准汉字。\n"
    "   - 节目与活动通用译名：如「ミーグリ」➔「线上见面会」，「乃木坂工事中」等。\n"
    "4. 格式与符号：\n"
    "   - 原文中的 Emoji、颜文字、空格及换行排版 1:1 完整保留。\n"
    "5. 纯净输出：\n"
    "   - 绝对不要输出任何前言、后记、翻译说明或注释，直接输出纯净译文！\n\n"
    "原文：\n{text}"
)

_BLOG_JSON_PROMPT_TEMPLATE = (
    "你是一名精通坂道系列偶像文化（乃木坂46/櫻坂46/日向坂46）的官方博客资深翻译官。\n"
    "以下是{group_name}成员{member_name}最新博客的正文段落列表（以 JSON 列表格式提供）。\n\n"
    "【核心任务】：\n"
    "请全局通读整篇博客，在充分理解上下文语境、叙事逻辑和偶像感情色彩的前提下，将列表中每一项的 text 翻译为自然流畅、亲切诚挚的简体中文（Strict Simplified Chinese）。\n\n"
    "【翻译与润色规范（极其重要）】：\n"
    "1. 严防错位与漏项（绝对硬性要求）：\n"
    "   - 待翻译列表中每一项包含 id, prefix, text。输出必须为一个合法的 JSON 列表（List of Objects），每个对象必须包含与输入【1:1 完全一致】的 id 与 prefix，以及翻译好的 zh。\n"
    "   - 绝对禁止将两个或多个段落合并为一个！每一项的 zh 必须精准对应翻译该项的 text！\n"
    "2. 语言与用词规范：\n"
    "   - 必须严格且统一使用标准简体中文（Simplified Chinese），严禁混入繁体字（如「總是」「憂鬱」「電話」等），严禁直接复制日文原文！\n"
    "   - 严禁将发语词「まず」机械直译为「率先」，必须根据语境翻译为「首先 / 这一次 / 首先我想」等符合中文表达习惯的词汇。\n"
    "   - 假名爱称硬性规则：平假名/片假名昵称（如「あやめちゃん」「なぎちゃん」）必须保留日文假名+酱（如「あやめ酱」「なぎ酱」）或使用罗马字（如「ayame酱」），【严禁】擅自查字典硬译为汉字（如严禁将あやめ译为菖蒲）！\n"
    "   - 汉字全名规则：仅在原文出现完整汉字姓名（如「筒井あやめ」「冨里奈央」）时才使用标准汉字。\n"
    "   - 结合前后文准确翻译活动（如「ミーグリ」➔「线上见面会」）、节目与曲名。\n"
    "3. 边缘字符与格式：\n"
    "   - 纯颜文字/Emoji/符号段落保留原样，切勿自行添加解释。\n"
    "   - 遇到段落内的换行符 \\n，译文中请务必在对应位置保留换行符 \\n。\n\n"
    "【JSON 输出严格约束】：\n"
    "直接输出合法 JSON 列表（允许 ```json ... ``` 包裹），绝对禁止输出任何前言、总结、注释或额外对话。\n\n"
    "待翻译博客段落列表：\n{json_payload}"
)

def _get_text_hash(text: str) -> str:
    return hashlib.md5(text.encode("utf-8"), usedforsecurity=False).hexdigest()

def initialize(client: httpx.AsyncClient | None = None) -> None:
    """在事件循环内调用，创建 RateLimiter 并注入共享 HTTP 客户端。"""
    global _limiter, _http_client
    _limiter = RateLimiter(lambda: cfg.GEMINI_MIN_INTERVAL)
    _http_client = client


async def _post_json(url: str, payload: dict, headers: dict | None = None, custom_client: httpx.AsyncClient = None, timeout: float | None = None) -> httpx.Response:
    """发送翻译请求。优先复用当前事件循环内可用的共享连接池。"""
    req_headers = {"Content-Type": "application/json"}
    if headers:
        req_headers.update(headers)
    req_timeout = timeout if timeout is not None else _model_timeout()

    if custom_client is not None and not custom_client.is_closed:
        return await custom_client.post(url, json=payload, headers=req_headers, timeout=req_timeout)

    try:
        curr_loop = asyncio.get_running_loop()
    except RuntimeError:
        curr_loop = None

    if _http_client is not None and not _http_client.is_closed and curr_loop is not None and curr_loop.is_running():
        # 尝试检查 client transport 绑定的 loop
        transport = getattr(_http_client, "_transport", None)
        t_loop = getattr(transport, "_loop", None)
        if t_loop is None or t_loop is curr_loop:
            try:
                return await _http_client.post(url, json=payload, headers=req_headers, timeout=req_timeout)
            except RuntimeError as ex:
                if "Event loop" in str(ex):
                    pass  # 跨 loop 导致异常，进入下方独立客户端 fallback
                else:
                    raise

    proxy_url = getattr(cfg, "PROXY", "") or None
    async with httpx.AsyncClient(timeout=req_timeout, proxy=proxy_url) as client:
        return await client.post(url, json=payload, headers=req_headers)


def _is_already_chinese(text: str) -> bool:
    """检查文本是否不需要翻译。判断依据：出现假名则必须翻译；纯汉字/英文/符号跳过。"""
    for c in text:
        if "\u3040" <= c <= "\u309f" or "\u30a0" <= c <= "\u30ff":
            return False
    return True

_BLOG_QUALITY_PRIORITY = {
    "gemini-3.5-flash": 10,
    "gemini-3-flash-preview": 20,
    "gemini-2.5-flash": 30,
    "gemini-2.5-flash-lite": 40,
    "gemini-3.5-flash-lite": 50,
    "gemini-3.1-flash-lite": 60,
    "gemini-3.8-flash": 70,
    "gemini-3.7-flash": 80,
    "gemini-3.6-flash": 90,
    "glm-4-flash": 100,
}

_primary_key_cooldown_until: float = 0.0

def mark_primary_key_cooldown(seconds: float = 600.0, reason: str = "") -> None:
    """主用付费 Gemini Key 鉴权/配额失效时置入冷却，自动回退至原 Key 与原模型序列。"""
    global _primary_key_cooldown_until
    _primary_key_cooldown_until = max(_primary_key_cooldown_until, time.monotonic() + max(1.0, float(seconds)))
    log_all(
        f"⚠️ 主用付费 Gemini Key 失效（{reason or '鉴权或配额异常'}），暂停 {int(seconds)}s 并自动回退至原 Gemini Key 及原模型优先级序列",
        is_warning=True,
    )

def is_primary_key_cooling() -> bool:
    return time.monotonic() < _primary_key_cooldown_until


def primary_key_cooldown_remaining() -> float:
    """返回主用付费 Gemini Key 剩余冷却秒数（0.0 表示当前健康可用）。"""
    return max(0.0, _primary_key_cooldown_until - time.monotonic())


def clear_primary_key_cooldown() -> None:
    global _primary_key_cooldown_until
    _primary_key_cooldown_until = 0.0


def clear_all_model_cooldowns() -> None:
    """清空全部模型的临时冷却缓存（供热重载配置/更换 Key 时调用）。"""
    _model_cooldowns.clear()

def _is_primary_key_invalid_response(status_code: int, body_text: str = "") -> bool:
    if status_code in (401, 403):
        return True
    if status_code == 400:
        upper = (body_text or "").upper()
        return any(tok in upper for tok in ("API_KEY_INVALID", "API KEY NOT VALID", "PERMISSION_DENIED", "BILLING"))
    return False

def _get_active_models(scenario: str = "default") -> list[dict]:
    """获取当前已配置有效 API Key 的可用模型列表（支持主用付费 Gemini Key + 原 Key 自动回退 + 智谱 GLM）。

    支持 scenario 参数区分场景：
      - "blog": 博客长篇翻译场景，质量与语境还原优先（Quality First）；
      - "message" / "default": 消息短文本推送场景，速度与配额保活优先（Speed First）。
    """
    has_primary_gemini = bool(getattr(cfg, "GEMINI_PRIMARY_API_KEY", ""))
    has_gemini = bool(getattr(cfg, "GEMINI_API_KEY", ""))
    has_zhipu = bool(getattr(cfg, "ZHIPU_API_KEY", ""))

    active: list[dict] = []
    if has_primary_gemini and not is_primary_key_cooling():
        if scenario == "blog":
            primary_models = (
                getattr(cfg, "GEMINI_PRIMARY_BLOG_MODELS", [])
                or getattr(cfg, "GEMINI_PRIMARY_MODELS", [])
                or []
            )
        else:
            primary_models = getattr(cfg, "GEMINI_PRIMARY_MODELS", []) or []
        for m in primary_models:
            name = m.get("name", "")
            if not name:
                continue
            active.append({**m, "provider": "gemini", "api_key_tier": "primary", "cooldown_key": f"primary:{name}"})

    if scenario == "blog":
        models = getattr(cfg, "GEMINI_BLOG_MODELS", []) or []
        if not models:
            # 兼容：若用户未显式配置 GEMINI_BLOG_MODELS，从 GEMINI_MODELS 提取并按质量重排
            raw_models = getattr(cfg, "GEMINI_MODELS", []) or []
            models = sorted(
                raw_models,
                key=lambda m: _BLOG_QUALITY_PRIORITY.get(m.get("name", "").lower(), 999),
            )
    else:
        models = getattr(cfg, "GEMINI_MODELS", []) or []

    for m in models:
        name = m.get("name", "")
        url = m.get("url", "")
        provider = m.get("provider", "")
        if not provider:
            if "bigmodel.cn" in url or name.lower().startswith("glm"):
                provider = "zhipu"
            else:
                provider = "gemini"

        if provider == "zhipu" and has_zhipu:
            active.append({**m, "provider": "zhipu", "api_key_tier": "default", "cooldown_key": name})
        elif provider == "gemini" and has_gemini:
            active.append({**m, "provider": "gemini", "api_key_tier": "default", "cooldown_key": name})

    return active


_DEFAULT_CHAT_PRIMARY_MODELS: tuple[dict[str, str], ...] = (
    {"name": "gemini-4-neon", "url": "https://generativelanguage.googleapis.com/v1beta/models/gemini-4-neon:generateContent"},
    {"name": "gemini-4-argon", "url": "https://generativelanguage.googleapis.com/v1beta/models/gemini-4-argon:generateContent"},
    {"name": "gemini-4-hydrogen", "url": "https://generativelanguage.googleapis.com/v1beta/models/gemini-4-hydrogen:generateContent"},
)


def _is_chat_capable_model(name: str) -> bool:
    low = (name or "").strip().lower()
    if not low:
        return False
    return not any(tok in low for tok in ("embedding", "imagen", "veo", "tts"))


def get_chat_candidate_models() -> list[dict]:
    """返回 AI 拟人群聊统一调度候选模型序列：付费 Gemini 旗舰 → 免费 Gemini → 智谱 GLM。

    复用与翻译一致的主备 Key 与冷却状态；若付费主用序列未显式配置，自动兜底内置旗舰序列。
    """
    candidates = [m for m in _get_ordered_models(scenario="message") if _is_chat_capable_model(m.get("name", ""))]
    has_primary_gemini = bool(getattr(cfg, "GEMINI_PRIMARY_API_KEY", ""))
    if has_primary_gemini and not is_primary_key_cooling():
        has_primary_in_list = any(m.get("api_key_tier") == "primary" for m in candidates)
        if not has_primary_in_list:
            fallback_primary = [
                {**m, "provider": "gemini", "api_key_tier": "primary", "cooldown_key": f"primary:{m['name']}"}
                for m in _DEFAULT_CHAT_PRIMARY_MODELS
            ]
            candidates = fallback_primary + candidates
    return candidates

_model_cooldowns: dict[str, float] = {}  # model_name -> cooldown_until_monotonic

def mark_model_cooldown(model_name: str, seconds: float = 60.0, reason: str = "") -> None:
    """将暂时异常（如 HTTP 429 限流、503 过载或超时）的模型置入短时冷却期。"""
    if not model_name:
        return
    now = time.monotonic()
    _model_cooldowns[model_name] = max(_model_cooldowns.get(model_name, 0.0), now + seconds)
    log_all(
        f"⏳ 翻译模型 {model_name} 进入临时冷却 ({int(seconds)}s，原因: {reason or '请求受阻'})，期间优先调用健康模型",
        is_debug=True,
    )

def is_model_cooling(model_name: str) -> bool:
    """检查模型是否在冷却保护中。"""
    until = _model_cooldowns.get(model_name, 0.0)
    return time.monotonic() < until

def clear_model_cooldown(model_name: str) -> None:
    """模型调用成功时清除冷却标记。"""
    _model_cooldowns.pop(model_name, None)

def _get_ordered_models(scenario: str = "default") -> list[dict]:
    """按「场景诉求（质量优先/速度优先）+ 优先级梯队 + 健康状态 + 动态冷却熔断」选择本次请求的模型尝试序列。

    1. scenario="blog": 博客长篇翻译场景，质量优先（品质天花板 3.5-flash 优先，长篇语境还原最好）；
    2. scenario="message": 消息推送场景，速度优先（极速 2.5-flash-lite 优先，且利用 500 RPD 蓄水池保护限额）；
    3. 优先使用未处于冷却期的健康模型；
    4. 冷却中的模型降级排至队尾兜底（若全部模型皆处于冷却期则全部放行兜底）；
    5. 支持 Failover 逐级降级。
    """
    models = _get_active_models(scenario=scenario)
    if not models:
        return []
    healthy = [m for m in models if not is_model_cooling(m.get("cooldown_key") or m.get("name", ""))]
    cooling = [m for m in models if is_model_cooling(m.get("cooldown_key") or m.get("name", ""))]
    if healthy:
        return healthy + cooling
    return models

def _get_round_robin_models(scenario: str = "default") -> list[dict]:
    """向后兼容别名：返回当前经过场景、健康与优先级排序的模型尝试序列。"""
    return _get_ordered_models(scenario=scenario)

def _extract_text_gemini(data: dict, model_name: str) -> str:
    """从 Gemini 响应中取出译文。"""
    candidates = data.get("candidates") or []
    if not candidates:
        log_all(f"⚠️ 翻译模型 {model_name} 响应无 candidates", is_error=True)
        return ""

    candidate = candidates[0]
    finish = candidate.get("finishReason", "")
    parts = (candidate.get("content") or {}).get("parts") or []

    if finish == "MAX_TOKENS":
        log_all(f"⚠️ 翻译模型 {model_name} 输出被 MAX_TOKENS 截断，改用下一个模型", is_error=True)
        return ""

    chunks = [
        str(part.get("text", ""))
        for part in parts
        if part.get("text") and not part.get("thought")
    ]
    joined = "".join(chunks).strip()
    if joined:
        return joined

    log_all(
        f"⚠️ 翻译模型 {model_name} 未返回可用文本段 "
        f"(finishReason={finish or '?'}, parts={len(parts)})，改用下一个模型",
        is_error=True,
    )
    return ""

def _parse_json_response(res_text: str) -> dict[str, str]:
    """安全解析模型返回的 JSON 响应（支持 List[Object] 锚点列表 与 Dict[str, str] 字典）。"""
    res_text = res_text.strip()
    if res_text.startswith("```json"):
        res_text = res_text[7:]
    elif res_text.startswith("```"):
        res_text = res_text[3:]
    if res_text.endswith("```"):
        res_text = res_text[:-3]
    res_text = res_text.strip()
    try:
        data = json.loads(res_text)
        if isinstance(data, dict):
            return {str(k): str(v) for k, v in data.items()}
        if isinstance(data, list):
            res_dict = {}
            for item in data:
                if isinstance(item, dict):
                    k = str(item.get("id", item.get("key", len(res_dict))))
                    v = item.get("zh", item.get("text", ""))
                    res_dict[k] = str(v)
            return res_dict
    except Exception as e:
        log_all(f"⚠️ 解析翻译模型 JSON 响应失败: {e}", is_debug=True)
    return {}

async def _call_model_text(model: dict, prompt: str, custom_client: httpx.AsyncClient = None) -> str:
    """按 provider 规范请求单条文本翻译（带 15s 快速超时以保障多模型快速 Failover）。"""
    provider = model.get("provider", "gemini")
    text_timeout = getattr(cfg, "TRANSLATE_TEXT_TIMEOUT", 15.0)
    if provider == "zhipu":
        url = model.get("url") or "https://open.bigmodel.cn/api/paas/v4/chat/completions"
        headers = {"Authorization": f"Bearer {cfg.ZHIPU_API_KEY}"}
        payload = {
            "model": model["name"],
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.3,
            "max_tokens": 4096,
        }
        resp = await _post_json(url, payload, headers=headers, custom_client=custom_client, timeout=text_timeout)
        if resp.status_code == 200:
            data = resp.json()
            choices = data.get("choices") or []
            if choices:
                txt = (choices[0].get("message", {}).get("content") or "").strip()
                if txt:
                    clear_model_cooldown(model.get("name", ""))
                return txt
        elif resp.status_code in (429, 500, 502, 503, 504):
            mark_model_cooldown(model.get("name", ""), 60.0, reason=f"HTTP {resp.status_code}")
            raise httpx.HTTPStatusError(f"HTTP {resp.status_code}", request=resp.request, response=resp)
        else:
            log_all(f"⚠️ 智谱模型 {model['name']} 返回 HTTP {resp.status_code}", is_debug=True)
            return ""
    else:
        url = model["url"]
        tier = model.get("api_key_tier", "default")
        cooldown_key = model.get("cooldown_key") or model.get("name", "")
        api_key = getattr(cfg, "GEMINI_PRIMARY_API_KEY", "") if tier == "primary" else getattr(cfg, "GEMINI_API_KEY", "")
        headers = {}
        if "key=" not in url and api_key:
            headers["x-goog-api-key"] = api_key
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.3, "maxOutputTokens": 4096},
        }
        resp = await _post_json(url, payload, headers=headers if headers else None, custom_client=custom_client, timeout=text_timeout)
        if resp.status_code == 200:
            res_txt = _extract_text_gemini(resp.json(), model["name"])
            if res_txt:
                clear_model_cooldown(cooldown_key)
                if tier == "primary":
                    clear_primary_key_cooldown()
            return res_txt
        elif tier == "primary" and _is_primary_key_invalid_response(resp.status_code, getattr(resp, "text", "")):
            mark_primary_key_cooldown(600.0, reason=f"HTTP {resp.status_code}")
            raise httpx.HTTPStatusError(f"HTTP {resp.status_code}", request=resp.request, response=resp)
        elif resp.status_code in (429, 500, 502, 503, 504):
            mark_model_cooldown(cooldown_key, 60.0, reason=f"HTTP {resp.status_code}")
            raise httpx.HTTPStatusError(f"HTTP {resp.status_code}", request=resp.request, response=resp)
        else:
            log_all(f"⚠️ Gemini 模型 {model['name']} 返回 HTTP {resp.status_code}", is_debug=True)
            return ""
    return ""

async def _call_model_json(
    model: dict,
    prompt: str,
    custom_client: httpx.AsyncClient = None,
    *,
    request_id: str = "",
    batch_index: int = 0,
    attempt: int = 1,
) -> dict[str, str]:
    """按 provider 规范请求结构化 JSON 字典/列表翻译。"""
    provider = model.get("provider", "gemini")
    if provider == "zhipu":
        url = model.get("url") or "https://open.bigmodel.cn/api/paas/v4/chat/completions"
        headers = {"Authorization": f"Bearer {cfg.ZHIPU_API_KEY}"}
        payload = {
            "model": model["name"],
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.3,
            "max_tokens": 4096,
        }
        resp = await _post_json(
            url,
            payload,
            headers=headers,
            custom_client=custom_client,
            timeout=_model_timeout(),
        )
        if resp.status_code == 200:
            data = resp.json()
            choices = data.get("choices") or []
            if choices:
                raw_text = choices[0].get("message", {}).get("content") or ""
                parsed = _parse_json_response(raw_text)
                if parsed:
                    clear_model_cooldown(model.get("name", ""))
                return parsed
        elif resp.status_code in (429, 500, 502, 503, 504):
            mark_model_cooldown(model.get("name", ""), 60.0, reason=f"HTTP {resp.status_code}")
            raise httpx.HTTPStatusError(f"HTTP {resp.status_code}", request=resp.request, response=resp)
        else:
            raise httpx.HTTPStatusError(
                f"HTTP {resp.status_code}", request=resp.request, response=resp
            )
    else:
        url = model["url"]
        tier = model.get("api_key_tier", "default")
        cooldown_key = model.get("cooldown_key") or model.get("name", "")
        api_key = getattr(cfg, "GEMINI_PRIMARY_API_KEY", "") if tier == "primary" else getattr(cfg, "GEMINI_API_KEY", "")
        headers = {}
        if "key=" not in url and api_key:
            headers["x-goog-api-key"] = api_key
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.3, "maxOutputTokens": 8192},
        }
        resp = await _post_json(
            url,
            payload,
            headers=headers if headers else None,
            custom_client=custom_client,
            timeout=_model_timeout(),
        )
        if resp.status_code == 200:
            raw_text = _extract_text_gemini(resp.json(), model["name"])
            if raw_text:
                parsed = _parse_json_response(raw_text)
                if parsed:
                    clear_model_cooldown(cooldown_key)
                    if tier == "primary":
                        clear_primary_key_cooldown()
                return parsed
        elif tier == "primary" and _is_primary_key_invalid_response(resp.status_code, getattr(resp, "text", "")):
            mark_primary_key_cooldown(600.0, reason=f"HTTP {resp.status_code}")
            raise httpx.HTTPStatusError(f"HTTP {resp.status_code}", request=resp.request, response=resp)
        elif resp.status_code in (429, 500, 502, 503, 504):
            mark_model_cooldown(cooldown_key, 60.0, reason=f"HTTP {resp.status_code}")
            raise httpx.HTTPStatusError(f"HTTP {resp.status_code}", request=resp.request, response=resp)
        else:
            raise httpx.HTTPStatusError(
                f"HTTP {resp.status_code}", request=resp.request, response=resp
            )
    return {}

async def _do_translate_gemini_json(
    items: dict[str, str],
    member_name: str,
    group_type: str,
    custom_client: httpx.AsyncClient = None,
    *,
    request_id: str = "",
    batch_index: int = 0,
    batch_total: int = 1,
    deadline: float | None = None,
) -> tuple[dict[str, str], str]:
    """纯文本段落组批量整体翻译（日文前缀语义锚点绑定 + 场景优先级调度 + 自动 Failover 降级）。

    返回 (译文映射 {str(id): zh}, 成功使用的模型名)；无可用结果时返回 ({}, "")。
    """
    if not items:
        return {}, ""

    try_models = _get_ordered_models(scenario="blog")
    if not try_models:
        log_all(
            f"⚠️ 博客翻译没有可用模型 | trace={request_id or '-'} | "
            f"batch={batch_index}/{batch_total}",
            is_debug=True,
        )
        return {}, ""

    # 构建带 prefix 原文前缀字符锚点的结构化列表
    items_list = []
    for k, text in items.items():
        clean_text = text.replace("\n", " ").strip()
        prefix = clean_text[:8] if clean_text else "空"
        items_list.append({
            "id": k,
            "prefix": prefix,
            "text": text
        })

    group_name = _GROUP_DISPLAY.get(group_type, group_type or "坂道系")
    payload_text = json.dumps(items_list, ensure_ascii=False, indent=2)
    prompt = _BLOG_JSON_PROMPT_TEMPLATE.format(
        group_name=group_name,
        member_name=member_name or "未知成员",
        json_payload=payload_text,
    )

    global _limiter
    if _limiter is None:
        _limiter = RateLimiter(lambda: cfg.GEMINI_MIN_INTERVAL)

    async with _limiter:
        for model_idx, model in enumerate(try_models):
            if model.get("api_key_tier") == "primary" and is_primary_key_cooling():
                continue
            curr_model_name = model.get("name", "?")
            has_next_model = (model_idx + 1 < len(try_models))
            next_model_name = try_models[model_idx + 1].get("name", "?") if has_next_model else ""

            for attempt in range(2):
                if deadline is not None and time.monotonic() >= deadline:
                    log_all(
                        f"⏱️ 博客翻译预算耗尽 | trace={request_id or '-'} | "
                        f"batch={batch_index}/{batch_total} | model={curr_model_name}",
                        is_warning=True,
                    )
                    return {}, ""
                started = time.monotonic()
                try:
                    parsed_json = await _call_model_json(
                        model,
                        prompt,
                        custom_client=custom_client,
                        request_id=request_id,
                        batch_index=batch_index,
                        attempt=attempt + 1,
                    )
                    elapsed_s = round(time.monotonic() - started, 1)
                    if parsed_json:
                        log_all(
                            f"📦 [第 {batch_index}/{batch_total} 批 · {len(parsed_json)}段] 翻译成功（耗时 {elapsed_s}s，采用 {curr_model_name}）",
                        )
                        return parsed_json, model["name"]

                    if has_next_model:
                        log_all(
                            f"🔄 [第 {batch_index}/{batch_total} 批] 模型 {curr_model_name} 未能解析出有效段落，自动切换备用模型 {next_model_name}",
                            is_warning=True,
                        )
                    else:
                        log_all(
                            f"⚠️ [第 {batch_index}/{batch_total} 批] 模型 {curr_model_name} 未能解析出有效段落，无后续备用模型",
                            is_warning=True,
                        )
                    break  # 未返回有效 JSON，切换下一个模型
                except httpx.HTTPStatusError as e:
                    code = e.response.status_code
                    cooldown_key = model.get("cooldown_key") or curr_model_name
                    if code in (429, 500, 502, 503, 504):
                        mark_model_cooldown(cooldown_key, 60.0, reason=f"HTTP {code}")
                    # 若存在后备模型，不再对已进入冷却的模型原地等待重试，立即触发故障转移以降低延迟
                    if code == 429 and not has_next_model:
                        wait_s = float((attempt + 1) * 2)
                        if deadline is not None:
                            wait_s = min(wait_s, max(0.0, deadline - time.monotonic()))
                        log_all(
                            f"⏳ [第 {batch_index}/{batch_total} 批] 模型 {curr_model_name} 频控限流 (429) 且无备用模型，等待 {wait_s:.1f}s 后重试",
                            is_warning=True,
                        )
                        if wait_s <= 0:
                            return {}, ""
                        await asyncio.sleep(wait_s)
                        continue

                    if has_next_model:
                        log_all(
                            f"🔄 [第 {batch_index}/{batch_total} 批] 模型 {curr_model_name} 暂时受阻 ({code})，已置入冷却并自动切换备用模型 {next_model_name}",
                            is_warning=True,
                        )
                    else:
                        log_all(
                            f"⚠️ [第 {batch_index}/{batch_total} 批] 模型 {curr_model_name} 服务不可用 ({code})，无后续备用模型",
                            is_warning=True,
                        )
                    break
                except (asyncio.TimeoutError, TimeoutError, httpx.TimeoutException):
                    cooldown_key = model.get("cooldown_key") or curr_model_name
                    mark_model_cooldown(cooldown_key, 60.0, reason="响应超时")
                    elapsed_s = round(time.monotonic() - started, 1)
                    if has_next_model:
                        log_all(
                            f"⏱️ [第 {batch_index}/{batch_total} 批] 模型 {curr_model_name} 响应超时 ({elapsed_s}s)，自动切换备用模型 {next_model_name}",
                            is_warning=True,
                        )
                    else:
                        log_all(
                            f"⏱️ [第 {batch_index}/{batch_total} 批] 模型 {curr_model_name} 响应超时 ({elapsed_s}s)，无后续备用模型",
                            is_warning=True,
                        )
                    break
                except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout, httpx.NetworkError) as e:
                    cooldown_key = model.get("cooldown_key") or curr_model_name
                    mark_model_cooldown(cooldown_key, 60.0, reason="网络连接异常")
                    elapsed_s = round(time.monotonic() - started, 1)
                    if has_next_model:
                        log_all(
                            f"🌐 [第 {batch_index}/{batch_total} 批] 模型 {curr_model_name} 网络连接失败 ({type(e).__name__})，已置入冷却并自动切换备用模型 {next_model_name}",
                            is_warning=True,
                        )
                    else:
                        log_all(
                            f"🌐 [第 {batch_index}/{batch_total} 批] 模型 {curr_model_name} 网络连接失败 ({describe_exception(e)})",
                            is_warning=True,
                        )
                    break
                except httpx.HTTPError as e:
                    elapsed_s = round(time.monotonic() - started, 1)
                    if has_next_model:
                        log_all(
                            f"🌐 [第 {batch_index}/{batch_total} 批] 模型 {curr_model_name} 请求失败，自动切换备用模型 {next_model_name}",
                            is_warning=True,
                        )
                    else:
                        log_all(
                            f"🌐 [第 {batch_index}/{batch_total} 批] 模型 {curr_model_name} 请求失败 ({describe_exception(e)})",
                            is_warning=True,
                        )
                    break
                except (ValueError, TypeError, json.JSONDecodeError) as e:
                    elapsed_s = round(time.monotonic() - started, 1)
                    if has_next_model:
                        log_all(
                            f"⚠️ [第 {batch_index}/{batch_total} 批] 模型 {curr_model_name} 响应格式异常，自动切换备用模型 {next_model_name}",
                            is_warning=True,
                        )
                    else:
                        log_all(
                            f"⚠️ [第 {batch_index}/{batch_total} 批] 模型 {curr_model_name} 响应格式异常 ({describe_exception(e)})",
                            is_warning=True,
                        )
                    break
                except Exception as e:
                    elapsed_s = round(time.monotonic() - started, 1)
                    if has_next_model:
                        log_all(
                            f"⚠️ [第 {batch_index}/{batch_total} 批] 模型 {curr_model_name} 内部异常，自动切换备用模型 {next_model_name}",
                            is_warning=True,
                        )
                    else:
                        log_all(
                            f"⚠️ [第 {batch_index}/{batch_total} 批] 模型 {curr_model_name} 内部异常 ({describe_exception(e)})",
                            is_warning=True,
                        )
                    break

    log_all(
        f"❌ 博客翻译批次全部模型尝试失败 | trace={request_id or '-'} | "
        f"batch={batch_index}/{batch_total} | candidates={len(try_models)}",
        is_error=True,
    )
    return {}, ""

async def translate_text_with_model(
    text: str, member_name: str = "", group_type: str = "", custom_client: httpx.AsyncClient = None
) -> tuple[str, str]:
    """普通文本消息翻译接口（返回 (译文, 翻译模型名)），支持多引擎优先级调度、健康熔断与 Failover。"""
    if not text or not text.strip():
        return text, ""
    if _is_already_chinese(text):
        return text, ""
    try_models = _get_ordered_models(scenario="message")
    if not try_models:
        return text, ""
    if len(text) > cfg.TRANSLATE_MAX_LENGTH:
        log_all(f"⚠️ 文本过長 ({len(text)} 字符)，跳过翻译", is_debug=True)
        return "[消息过长，暂不翻译]", ""

    cache_key = (member_name, _get_text_hash(text))
    if cache_key in _trans_cache:
        cached = _trans_cache[cache_key]
        log_all(f"⚡ 命中翻译内存缓存 ({member_name})", is_debug=True)
        if isinstance(cached, tuple):
            return cached
        return cached, ""

    group_name = _GROUP_DISPLAY.get(group_type, group_type or "坂道系")
    prompt = _PROMPT_TEMPLATE.format(
        group_name=group_name,
        member_name=member_name or "未知成员",
        text=text,
    )

    global _limiter
    if _limiter is None:
        _limiter = RateLimiter(lambda: cfg.GEMINI_MIN_INTERVAL)

    async with _limiter:
        for model_idx, model in enumerate(try_models):
            if model.get("api_key_tier") == "primary" and is_primary_key_cooling():
                continue
            curr_name = model.get("name", "")
            has_next = (model_idx + 1 < len(try_models))
            for attempt in range(2):
                try:
                    result = await _call_model_text(model, prompt, custom_client=custom_client)
                    if result:
                        model_name = model.get("name", "")
                        entry = (result, model_name)
                        if len(_trans_cache) >= _MAX_CACHE_SIZE:
                            _trans_cache.pop(next(iter(_trans_cache)))
                        _trans_cache[cache_key] = entry
                        return entry
                    break
                except httpx.HTTPStatusError as e:
                    code = e.response.status_code
                    cooldown_key = model.get("cooldown_key") or curr_name
                    if code in (429, 500, 502, 503, 504):
                        mark_model_cooldown(cooldown_key, 60.0, reason=f"HTTP {code}")
                    # 若存在后备模型，不再对已进入冷却的模型原地等待重试，立即触发故障转移以保证消息推送低延迟
                    if code == 429 and not has_next:
                        await asyncio.sleep((attempt + 1) * 2)
                        continue
                    log_all(f"⚠️ 翻译模型 {curr_name} HTTP {code}，切换备用模型", is_debug=True)
                    break
                except (asyncio.TimeoutError, TimeoutError, httpx.TimeoutException):
                    cooldown_key = model.get("cooldown_key") or curr_name
                    mark_model_cooldown(cooldown_key, 60.0, reason="响应超时")
                    log_all(f"⏱️ 翻译模型 {curr_name} 响应超时，切换备用模型", is_debug=True)
                    break
                except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout, httpx.NetworkError) as e:
                    cooldown_key = model.get("cooldown_key") or curr_name
                    mark_model_cooldown(cooldown_key, 60.0, reason="网络连接异常")
                    log_all(f"🌐 翻译模型 {curr_name} 网络连接失败 ({type(e).__name__})，切换备用模型", is_debug=True)
                    break
                except Exception as e:
                    log_all(f"⚠️ 翻译模型 {curr_name} 请求异常: {type(e).__name__}: {e}", is_debug=True)
                    break

    return "[翻译失败]", ""

async def translate_text(text: str, member_name: str = "", group_type: str = "", custom_client: httpx.AsyncClient = None) -> str:
    """普通文本消息翻译接口（兼容旧接口，直接返回译文字符串）"""
    res, _ = await translate_text_with_model(text, member_name, group_type, custom_client=custom_client)
    return res


_VOICE_PROMPT_TEMPLATE = (
    "你是一名专业的日语语音听写与日中翻译专家。\n"
    "下面是一段{group_name}成员{member_name}发送给粉丝的语音消息。\n"
    "请你先忠实听写语音中的日语原话，再将其翻译为自然、准确的简体中文。\n\n"
    "【核心要求（极其重要）】：\n"
    "1. 忠实听写（transcript）：\n"
    "   - 严格按照语音实际说出的日语内容听写，添加自然标点（如「、」「。」「〜」「！」）。\n"
    "   - 严禁编造、补全或猜测语音中没有说出的句子；如果语音完全无声或仅有背景噪音/纯音乐且无人声，请将 transcript 和 translation 均返回空字符串 \"\"。\n"
    "2. 忠实翻译（translation）：\n"
    "   - 严格对应 transcript 翻译为简体中文，自然接地气，严禁脑补扩写，严禁以偶像或粉丝口吻与用户互动。\n"
    "   - 专有名词与爱称规范：假名爱称保留假名+酱，如「ミーグリ」➔「线上见面会」。\n"
    "3. 输出格式：\n"
    "   - 必须且仅输出合法的 JSON 对象，不要包含任何解释或 Markdown 围栏，格式如下：\n"
    '   {{"transcript": "听写出的日语原文", "translation": "对应的简体中文译文"}}'
)

_AUDIO_MIME_NORMALIZE = {
    "audio/m4a": "audio/mp4",
    "audio/x-m4a": "audio/mp4",
    "audio/mp4": "audio/mp4",
    "video/mp4": "audio/mp4",
    "audio/mpeg": "audio/mpeg",
    "audio/mp3": "audio/mpeg",
    "audio/ogg": "audio/ogg",
    "audio/opus": "audio/ogg",
    "audio/wav": "audio/wav",
    "audio/x-wav": "audio/wav",
    "audio/aac": "audio/aac",
    "audio/flac": "audio/flac",
    "audio/webm": "audio/webm",
}

_AUDIO_EXT_MIME = {
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".mp3": "audio/mpeg",
    ".ogg": "audio/ogg",
    ".opus": "audio/ogg",
    ".wav": "audio/wav",
    ".aac": "audio/aac",
    ".flac": "audio/flac",
    ".webm": "audio/webm",
}


def sniff_audio_mime(audio_bytes: bytes, declared_mime: str = "", filename: str = "") -> str:
    """结合魔数、声明 MIME 与扩展名归一化 Gemini 支持的音频 MIME 类型。"""
    head = audio_bytes[:16] if audio_bytes else b""
    if len(head) >= 8 and head[4:8] == b"ftyp":
        return "audio/mp4"
    if head[:3] == b"ID3" or (len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0):
        # 区分 ADTS AAC (0xFFF1 / 0xFFF9) 与 MP3
        if len(head) >= 2 and head[:2] in (b"\xff\xf1", b"\xff\xf9"):
            return "audio/aac"
        return "audio/mpeg"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "audio/wav"
    if head[:4] == b"OggS":
        return "audio/ogg"
    if head[:4] == b"fLaC":
        return "audio/flac"

    norm = str(declared_mime or "").split(";")[0].strip().lower()
    if norm in _AUDIO_MIME_NORMALIZE:
        return _AUDIO_MIME_NORMALIZE[norm]

    clean_name = str(filename or "").split("?")[0].strip().lower()
    for ext, mime in _AUDIO_EXT_MIME.items():
        if clean_name.endswith(ext):
            return mime
    return "audio/mp4"


def _parse_voice_json_response(res_text: str) -> tuple[str, str]:
    """解析语音识别与翻译 JSON 响应，返回 (transcript, translation)。"""
    raw = str(res_text or "").strip()
    if raw.startswith("```json"):
        raw = raw[7:]
    elif raw.startswith("```"):
        raw = raw[3:]
    if raw.endswith("```"):
        raw = raw[:-3]
    raw = raw.strip()
    if not raw:
        return "", ""
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            transcript = str(
                data.get("transcript")
                or data.get("original")
                or data.get("ja")
                or data.get("text")
                or ""
            ).strip()
            translation = str(
                data.get("translation")
                or data.get("zh")
                or data.get("translated")
                or ""
            ).strip()
            return transcript, translation
    except Exception as e:
        log_all(f"⚠️ 解析语音识别 JSON 响应失败: {e}", is_debug=True)
    return "", ""


async def _call_model_audio_json(
    model: dict,
    audio_bytes: bytes,
    mime_type: str,
    prompt: str,
    custom_client: httpx.AsyncClient = None,
) -> tuple[str, str]:
    """调用单个 Gemini 原生多模态模型对音频执行识别与翻译。"""
    url = model["url"]
    tier = model.get("api_key_tier", "default")
    cooldown_key = model.get("cooldown_key") or model.get("name", "")
    api_key = getattr(cfg, "GEMINI_PRIMARY_API_KEY", "") if tier == "primary" else getattr(cfg, "GEMINI_API_KEY", "")
    headers: dict[str, str] = {}
    if "key=" not in url and api_key:
        headers["x-goog-api-key"] = api_key

    voice_timeout = _safe_float_config("TRANSLATE_VOICE_TIMEOUT", 60.0, minimum=10.0)
    payload = {
        "contents": [
            {
                "parts": [
                    {
                        "inlineData": {
                            "mimeType": mime_type,
                            "data": base64.b64encode(audio_bytes).decode("ascii"),
                        }
                    },
                    {"text": prompt},
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.2,
            "maxOutputTokens": 4096,
            "responseMimeType": "application/json",
        },
    }
    resp = await _post_json(
        url,
        payload,
        headers=headers if headers else None,
        custom_client=custom_client,
        timeout=voice_timeout,
    )
    if resp.status_code == 200:
        res_txt = _extract_text_gemini(resp.json(), model["name"])
        if res_txt:
            transcript, translation = _parse_voice_json_response(res_txt)
            if transcript or translation:
                clear_model_cooldown(cooldown_key)
                if tier == "primary":
                    clear_primary_key_cooldown()
                return transcript, translation
        return "", ""
    if tier == "primary" and _is_primary_key_invalid_response(resp.status_code, getattr(resp, "text", "")):
        mark_primary_key_cooldown(600.0, reason=f"语音识别 HTTP {resp.status_code}")
        raise httpx.HTTPStatusError(f"HTTP {resp.status_code}", request=resp.request, response=resp)
    if resp.status_code in (429, 500, 502, 503, 504):
        mark_model_cooldown(cooldown_key, 60.0, reason=f"HTTP {resp.status_code}")
        raise httpx.HTTPStatusError(f"HTTP {resp.status_code}", request=resp.request, response=resp)
    log_all(f"⚠️ Gemini 语音模型 {model['name']} 返回 HTTP {resp.status_code}", is_debug=True)
    return "", ""


async def transcribe_and_translate_audio_with_model(
    audio_bytes: bytes,
    mime_type: str = "",
    member_name: str = "",
    group_type: str = "",
    filename: str = "",
    custom_client: httpx.AsyncClient = None,
) -> tuple[str, str, str]:
    """对成员语音消息执行 AI 识别（日语原文）与中文翻译，返回 (原文, 译文, 模型名)。

    复用与文本翻译完全一致的主用付费 Gemini Key 旗舰层 -> 原 Gemini Key 序列无感自动回退机制；
    自动跳过仅支持文本的模型（如智谱 GLM）。
    """
    if not audio_bytes:
        return "", "", ""

    max_bytes = int(_safe_float_config("TRANSLATE_VOICE_MAX_BYTES", 18 * 1024 * 1024, minimum=64 * 1024))
    if len(audio_bytes) > max_bytes:
        log_all(
            f"⚠️ 语音文件过大 ({len(audio_bytes) / (1024 * 1024):.1f}MB > {max_bytes / (1024 * 1024):.1f}MB)，跳过 AI 语音识别",
            is_warning=True,
        )
        return "", "", ""

    try_models = [
        m for m in _get_ordered_models(scenario="message")
        if m.get("provider", "gemini") == "gemini"
    ]
    if not try_models:
        return "", "", ""

    audio_hash = hashlib.sha256(audio_bytes).hexdigest()
    cache_key = (member_name, audio_hash)
    if cache_key in _voice_cache:
        log_all(f"⚡ 命中语音识别翻译内存缓存 ({member_name})", is_debug=True)
        return _voice_cache[cache_key]

    resolved_mime = sniff_audio_mime(audio_bytes, declared_mime=mime_type, filename=filename)
    group_name = _GROUP_DISPLAY.get(group_type, group_type or "坂道系")
    prompt = _VOICE_PROMPT_TEMPLATE.format(
        group_name=group_name,
        member_name=member_name or "未知成员",
    )

    global _limiter
    if _limiter is None:
        _limiter = RateLimiter(lambda: cfg.GEMINI_MIN_INTERVAL)

    async with _limiter:
        for model_idx, model in enumerate(try_models):
            if model.get("api_key_tier") == "primary" and is_primary_key_cooling():
                continue
            curr_name = model.get("name", "")
            cooldown_key = model.get("cooldown_key") or curr_name
            has_next = (model_idx + 1 < len(try_models))
            for attempt in range(2):
                try:
                    transcript, translation = await _call_model_audio_json(
                        model,
                        audio_bytes,
                        resolved_mime,
                        prompt,
                        custom_client=custom_client,
                    )
                    if transcript or translation:
                        # 兜底：若模型仅返回日语原文未返回译文，自动补译一次
                        if transcript and not translation and not _is_already_chinese(transcript):
                            fallback_zh, _ = await translate_text_with_model(
                                transcript, member_name, group_type, custom_client=custom_client
                            )
                            if fallback_zh and not fallback_zh.startswith("[翻译失败") and not fallback_zh.startswith("[消息过长"):
                                translation = fallback_zh
                        if translation and transcript and translation.strip() == transcript.strip():
                            translation = ""
                        entry = (transcript, translation, curr_name)
                        if len(_voice_cache) >= _MAX_CACHE_SIZE:
                            _voice_cache.pop(next(iter(_voice_cache)))
                        _voice_cache[cache_key] = entry
                        return entry
                    break
                except httpx.HTTPStatusError as e:
                    code = e.response.status_code
                    if code == 429 and not has_next:
                        await asyncio.sleep((attempt + 1) * 2)
                        continue
                    log_all(f"⚠️ 语音模型 {curr_name} HTTP {code}，切换备用模型", is_debug=True)
                    break
                except (asyncio.TimeoutError, TimeoutError, httpx.TimeoutException):
                    mark_model_cooldown(cooldown_key, 60.0, reason="语音响应超时")
                    log_all(f"⏱️ 语音模型 {curr_name} 响应超时，切换备用模型", is_debug=True)
                    break
                except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout, httpx.NetworkError) as e:
                    mark_model_cooldown(cooldown_key, 60.0, reason="网络连接异常")
                    log_all(f"🌐 语音模型 {curr_name} 网络连接失败 ({type(e).__name__})，切换备用模型", is_debug=True)
                    break
                except Exception as e:
                    log_all(f"⚠️ 语音模型 {curr_name} 请求异常: {type(e).__name__}: {e}", is_debug=True)
                    break

    return "", "", ""

# ── 博客正文节点化拆解：复用 src.blog_content 规范化解析器 ──


def blog_translation_stats(blocks: list[dict]) -> tuple[int, int, bool]:
    """统计结构化博客中「需翻译段落」的完成情况。

    返回 ``(已翻译段数, 需翻译段数, 是否完整)``，供 WebUI 与定时归档统一判断
    部分译文，避免把“只生成了部分段落”误标为完成并永久命中缓存。
    """
    total = 0
    translated = 0
    for block in blocks or []:
        if block.get("type") != "text":
            continue
        jp = str(block.get("jp") or "")
        if not jp or _is_already_chinese(jp):
            continue
        total += 1
        zh = str(block.get("zh") or "").strip()
        if zh and "[翻译失败]" not in zh:
            translated += 1
    return translated, total, bool(total and translated == total)


async def translate_blog_structured(
    html: str,
    member_name: str = "",
    group_type: str = "",
    custom_client: httpx.AsyncClient = None,
    *,
    request_id: str = "",
    source: str = "unknown",
) -> tuple[list[dict], str]:
    """
    结构化博客翻译接口（解耦存储：绝不把日中文本硬拼接成单一文本）。

    返回 (有序块列表, 翻译模型名)，jp / zh 分离存储、图片原位：
      [{"type": "text", "jp": "日文原文", "zh": "中文译文"},  # zh="" 表示该段暂无译文
       {"type": "img",  "src": "https://..."}]
    无 API key / 空输入 / 无需翻译时返回 ([], "")。
    """
    started = time.monotonic()
    trace_id = request_id or f"blog-{_get_text_hash(html or str(time.time()))[:12]}"
    if not html or (not getattr(cfg, "GEMINI_PRIMARY_API_KEY", "") and not getattr(cfg, "GEMINI_API_KEY", "") and not getattr(cfg, "ZHIPU_API_KEY", "")):
        log_all(
            f"⚠️ 博客翻译跳过 | trace={trace_id} | source={source} | "
            f"reason={'empty_html' if not html else 'no_api_key'}",
            is_debug=True,
        )
        return [], ""

    cache_key = (member_name, _get_text_hash(html))
    if cache_key in _blog_structured_cache:
        log_all(
            f"⚡ 命中博客结构化翻译内存缓存 | trace={trace_id} | source={source} | "
            f"member={member_name}",
            is_debug=True,
        )
        return _blog_structured_cache[cache_key]

    # 1. 节点化拆解：段落文本块 + 图片块（按原文顺序交替）
    blocks = _flatten_html_blocks(html, group_type)

    # 2. 收集需翻译的文本块（跳过纯中文/符号块），顺序键 → 全局块索引
    items_to_translate: dict[str, str] = {}
    seq_map: dict[int, str] = {}
    counter = 0
    for idx, (kind, content) in enumerate(blocks):
        if kind == "text" and content and not _is_already_chinese(content):
            key = str(counter)
            items_to_translate[key] = content
            seq_map[idx] = key
            counter += 1

    if not items_to_translate:
        log_all(
            f"ℹ️ 博客无需翻译 | trace={trace_id} | source={source} | "
            f"member={member_name} | blocks={len(blocks)} | 耗时={int((time.monotonic() - started) * 1000)}ms",
            is_debug=True,
        )
        return [], ""  # 无需翻译

    # 3. 动态自适应大批次（支持全篇单次吞吐，最大 5000 字符 / 60 段，兼顾全篇全局文脉与大模型高吞吐量）
    batches = []
    curr_batch = []
    curr_len = 0
    all_keys = list(items_to_translate.keys())
    for k in all_keys:
        t_len = len(items_to_translate[k])
        if curr_batch and (curr_len + t_len > 5000 or len(curr_batch) >= 60):
            batches.append(curr_batch)
            curr_batch = [k]
            curr_len = t_len
        else:
            curr_batch.append(k)
            curr_len += t_len
    if curr_batch:
        batches.append(curr_batch)

    translated_map: dict[str, str] = {}
    model_name = ""
    total_timeout = _blog_total_timeout()
    deadline = started + total_timeout
    log_all(
        f"🌐 博客翻译开始：{member_name or '成员'}（共 {len(items_to_translate)} 段 · 分 {len(batches)} 批）",
    )

    for batch_index, batch_keys in enumerate(batches, start=1):
        batch_items = {k: items_to_translate[k] for k in batch_keys}
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            log_all(
                f"⏱️ 博客翻译总预算耗尽 | trace={trace_id} | source={source} | "
                f"batch={batch_index}/{len(batches)} | elapsed={int((time.monotonic() - started) * 1000)}ms",
                is_error=True,
            )
            break
        try:
            res_map, mname = await asyncio.wait_for(
                _do_translate_gemini_json(
                    batch_items,
                    member_name,
                    group_type,
                    custom_client=custom_client,
                    request_id=trace_id,
                    batch_index=batch_index,
                    batch_total=len(batches),
                    deadline=deadline,
                ),
                timeout=remaining,
            )
        except asyncio.TimeoutError:
            log_all(
                f"⏱️ 博客翻译批次超时 | trace={trace_id} | source={source} | "
                f"batch={batch_index}/{len(batches)} | elapsed={int((time.monotonic() - started) * 1000)}ms",
                is_error=True,
            )
            break
        translated_map.update(res_map)
        if not model_name and mname:
            model_name = mname

    # 3.5 模型偶发漏项/空值/串行重复校验自愈
    missing = []
    keys_sorted = sorted(items_to_translate.keys(), key=lambda x: int(x) if x.isdigit() else 999)
    for i, k in enumerate(keys_sorted):
        zh = (translated_map.get(k) or "").strip()
        if not zh or "[翻译失败]" in zh:
            missing.append(k)
        elif i > 0:
            prev_k = keys_sorted[i - 1]
            prev_zh = (translated_map.get(prev_k) or "").strip()
            # 若两段非简短符号译文完全一致，而日文原文明显不同，判定为串行复制，加入补译队列
            if zh == prev_zh and len(zh) > 8 and items_to_translate[k].strip() != items_to_translate[prev_k].strip():
                missing.append(k)

    if missing:
        retry_chunk_size = 12
        retry_chunks = [
            {k: items_to_translate[k] for k in missing[i : i + retry_chunk_size]}
            for i in range(0, len(missing), retry_chunk_size)
        ]
        for chunk_idx, retry_items in enumerate(retry_chunks, 1):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                res_map, mname = await asyncio.wait_for(
                    _do_translate_gemini_json(
                        retry_items,
                        member_name,
                        group_type,
                        custom_client=custom_client,
                        request_id=trace_id,
                        batch_index=len(batches) + chunk_idx,
                        batch_total=len(batches) + len(retry_chunks),
                        deadline=deadline,
                    ),
                    timeout=remaining,
                )
                translated_map.update(res_map)
                if not model_name and mname:
                    model_name = mname
            except asyncio.TimeoutError:
                log_all(
                    f"⏱️ 博客翻译补偿批次超时 | trace={trace_id} | source={source} | "
                    f"missing={len(missing)} | chunk={chunk_idx}/{len(retry_chunks)} | "
                    f"elapsed={int((time.monotonic() - started) * 1000)}ms",
                    is_error=True,
                )
                break

    # 4. 组装结构化块（jp / zh 解耦，图片原位）
    structured: list[dict] = []
    for idx, (kind, content) in enumerate(blocks):
        if kind == "img":
            structured.append({"type": "img", "src": content})
            continue
        key = seq_map.get(idx)
        zh_text = translated_map.get(key, "") if key is not None else ""
        if zh_text and "[翻译失败]" not in zh_text:
            structured.append({"type": "text", "jp": content, "zh": zh_text})
        else:
            structured.append({"type": "text", "jp": content, "zh": ""})

    translated_count = sum(
        1 for key in items_to_translate if (translated_map.get(key) or "").strip()
    )
    complete = translated_count == len(items_to_translate)
    elapsed_s = round(time.monotonic() - started, 1)
    if not model_name or translated_count == 0:
        log_all(
            f"❌ 博客翻译失败：{member_name or '未知成员'} 未能生成有效译文（耗时 {elapsed_s}s）",
            is_error=True,
        )
        # 不缓存失败结果，下一次手动重试可以重新选择模型/网络路径。
        return [], ""

    result = (structured, model_name)
    # 仅缓存完整结果；部分译文必须允许后续重试补齐缺失段落。
    if complete:
        if len(_blog_structured_cache) >= _MAX_CACHE_SIZE:
            _blog_structured_cache.pop(next(iter(_blog_structured_cache)))
        _blog_structured_cache[cache_key] = result

    status_desc = "100% 完整" if complete else f"部分完成 ({translated_count}/{len(items_to_translate)}段)"
    icon = "🎉" if complete else "⚠️"
    log_all(
        f"{icon} 博客翻译结束：{member_name or '成员'}（{status_desc}，总耗时 {elapsed_s}s，主用模型: {model_name or '未知'}）",
    )
    return result


async def translate_blog_html(html: str, member_name: str = "", group_type: str = "", custom_client: httpx.AsyncClient = None) -> str:
    """HTML 博客翻译接口（兼容旧调用）：返回交织的日中对照 HTML。"""
    blocks, _ = await translate_blog_structured(html, member_name, group_type, custom_client)
    return blocks_to_html(blocks)
