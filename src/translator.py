# ============================================================
# translator.py — Gemini 翻译（门面与消息/博客/语音编排层）
# ============================================================
import asyncio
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
from src.translation.prompts import (  # noqa: F401
    _AUDIO_EXT_MIME,
    _AUDIO_MIME_NORMALIZE,
    _BLOG_JSON_PROMPT_TEMPLATE,
    _GROUP_DISPLAY,
    _PROMPT_TEMPLATE,
    _VOICE_PROMPT_TEMPLATE,
    _extract_text_gemini,
    _get_text_hash,
    _is_already_chinese,
    _parse_json_response,
    _parse_voice_json_response,
    describe_exception,
    sniff_audio_mime,
)
from src.translation.providers import (  # noqa: F401
    _call_model_audio_json,
    _call_model_json,
    _call_model_text,
    _post_json,
    create_client,
)
from src.translation.router import (  # noqa: F401
    _blog_total_timeout,
    _get_active_models,
    _get_ordered_models,
    _get_round_robin_models,
    _is_chat_capable_model,
    _is_primary_key_invalid_response,
    _model_cooldowns,
    _model_timeout,
    _safe_float_config,
    clear_all_model_cooldowns,
    clear_model_cooldown,
    clear_primary_key_cooldown,
    get_chat_candidate_models,
    get_translator_cooldown_snapshot,
    is_model_cooling,
    is_primary_key_cooling,
    mark_model_cooldown,
    mark_primary_key_cooldown,
    primary_key_cooldown_remaining,
)
from src.utils import RateLimiter

# ---- 模块级状态（由 initialize() 在事件循环内创建） ----
_limiter: RateLimiter = None   # type: ignore
_http_client: httpx.AsyncClient | None = None   # 共享连接池；未注入时按需临时创建
_trans_cache: dict[tuple[str, str], str] = {}   # (member_name, text_hash) -> translated
_voice_cache: dict[tuple[str, str], tuple[str, str, str]] = {}  # (member_name, audio_sha256) -> (transcript, translation, model)
_blog_cache: dict[tuple[str, str], str] = {}    # (member_name, html_hash) -> translated_html
_blog_structured_cache: dict[tuple[str, str], tuple] = {}   # (member_name, html_hash) -> (结构化块列表, 模型名)
_MAX_CACHE_SIZE = 1000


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


def initialize(client: httpx.AsyncClient | None = None) -> None:
    """在事件循环内调用，创建 RateLimiter 并注入共享 HTTP 客户端。"""
    global _limiter, _http_client
    _limiter = RateLimiter(lambda: cfg.GEMINI_MIN_INTERVAL)
    _http_client = client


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
    payload_text = json.dumps(items_list, ensure_ascii=False, separators=(",", ":"))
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


async def translate_blog_with_title(
    html: str,
    title: str = "",
    member_name: str = "",
    group_type: str = "",
    custom_client: httpx.AsyncClient = None,
    *,
    request_id: str = "",
    source: str = "unknown",
) -> tuple[list[dict], str, str]:
    """
    结构化博客翻译接口（含标题同批翻译，解耦存储）。

    返回 (有序块列表, 中文标题译文, 翻译模型名)：
      - 有序块列表：[{"type": "text", "jp": "...", "zh": "..."}, {"type": "img", "src": "..."}]
      - 中文标题译文：与原文一起在同一批次内结合正文语境翻译；无需翻译或与原标题相同时返回 ""。
    """
    started = time.monotonic()
    clean_title = (title or "").strip()
    trace_id = request_id or f"blog-{_get_text_hash(html or clean_title or str(time.time()))[:12]}"
    if (not html and not clean_title) or (not getattr(cfg, "GEMINI_PRIMARY_API_KEY", "") and not getattr(cfg, "GEMINI_API_KEY", "") and not getattr(cfg, "ZHIPU_API_KEY", "")):
        log_all(
            f"⚠️ 博客翻译跳过 | trace={trace_id} | source={source} | "
            f"reason={'empty_html' if (not html and not clean_title) else 'no_api_key'}",
            is_debug=True,
        )
        return [], "", ""

    cache_key = (member_name, _get_text_hash(f"{clean_title}\n{html or ''}"))
    if cache_key in _blog_structured_cache:
        log_all(
            f"⚡ 命中博客结构化翻译内存缓存 | trace={trace_id} | source={source} | "
            f"member={member_name}",
            is_debug=True,
        )
        cached = _blog_structured_cache[cache_key]
        if len(cached) == 3:
            return cached
        return cached[0], "", cached[1]

    # 1. 节点化拆解：段落文本块 + 图片块（按原文顺序交替）
    blocks = _flatten_html_blocks(html, group_type) if html else []

    # 2. 收集需翻译的标题与文本块（跳过纯中文/符号块），顺序键 → 全局块索引
    items_to_translate: dict[str, str] = {}
    if clean_title and not _is_already_chinese(clean_title):
        items_to_translate["title"] = clean_title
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
        return [], "", ""  # 无需翻译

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
    keys_sorted = sorted(items_to_translate.keys(), key=lambda x: -1 if x == "title" else (int(x) if x.isdigit() else 999))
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

    raw_title_zh = (translated_map.get("title") or "").strip()
    title_zh = raw_title_zh if (raw_title_zh and "[翻译失败]" not in raw_title_zh and raw_title_zh != clean_title) else ""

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
        return [], "", ""

    result = (structured, title_zh, model_name)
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
    结构化博客翻译接口（兼容旧调用方）：返回 (有序块列表, 翻译模型名)。
    """
    blocks, _title_zh, model_name = await translate_blog_with_title(
        html,
        title="",
        member_name=member_name,
        group_type=group_type,
        custom_client=custom_client,
        request_id=request_id,
        source=source,
    )
    return blocks, model_name


async def translate_blog_html(html: str, member_name: str = "", group_type: str = "", custom_client: httpx.AsyncClient = None) -> str:
    """HTML 博客翻译接口（兼容旧调用）：返回交织的日中对照 HTML。"""
    blocks, _ = await translate_blog_structured(html, member_name, group_type, custom_client)
    return blocks_to_html(blocks)
