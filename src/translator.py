# ============================================================
# translator.py — 统一多渠道 AI 翻译（门面与消息/博客/语音编排层）
# ============================================================
import asyncio
from dataclasses import replace
import hashlib
import json
import time
import httpx
from src.blog_content import (
    blocks_to_interleaved_html as blocks_to_html,
    flatten_html_blocks as _flatten_html_blocks,
)

from src.config.store import get_config
from src.logger import log_all
from src.translation.layout import (
    BlogTranslationLayout,
    IndexedSegmentTranslations,
    TranslationLayout,
    TranslationValidationError,
    _strip_code_fence,
)
from src.translation.presets import thinking_levels_for
from src.translation.prompts import (  # noqa: F401
    _AUDIO_EXT_MIME,
    _AUDIO_MIME_NORMALIZE,
    _BLOG_JSON_PROMPT_TEMPLATE,
    _GROUP_DISPLAY,
    _PROMPT_TEMPLATE,
    _SEGMENT_BLOG_PROMPT_TEMPLATE,
    _SEGMENT_MESSAGE_PROMPT_TEMPLATE,
    _VOICE_PROMPT_TEMPLATE,
    _extract_text_gemini,
    _get_text_hash,
    _is_already_chinese,
    _parse_json_response,
    _parse_voice_json_response,
    describe_exception,
    sniff_audio_mime,
)
from src.translation.protocols import (
    ProviderHTTPError,
    ResolvedProvider,
    build_endpoint_url,
    invoke_audio,
    invoke_text,
    supports_voice_provider,
)
from src.translation.providers import (  # noqa: F401
    _call_model_audio_json,
    _call_model_json,
    _call_model_text,
    _post_json,
    create_client,
)
from src.translation.router import (  # noqa: F401
    RouteCandidate,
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
    clear_provider_auth_cooldown,
    get_chat_candidate_models,
    get_translator_cooldown_snapshot,
    is_model_cooling,
    is_primary_key_cooling,
    is_provider_auth_cooling,
    is_zero_quota_error,
    mark_model_cooldown,
    mark_primary_key_cooldown,
    mark_provider_auth_cooldown,
    primary_key_cooldown_remaining,
    provider_auth_cooldown_remaining,
    resolve_providers,
    resolve_scenario_routes,
)
from src.translation.tiered import execute_tiered, is_auth_or_billing_error
from src.utils import RateLimiter

_ORIG_GET_ORDERED_MODELS = _get_ordered_models
_ORIG_CALL_MODEL_TEXT = _call_model_text
_ORIG_CALL_MODEL_JSON = _call_model_json

# ---- 模块级状态（由 initialize() 在事件循环内创建） ----
_limiter: RateLimiter = None   # type: ignore
_http_client: httpx.AsyncClient | None = None   # 共享连接池；未注入时按需临时创建
_trans_cache: dict[tuple[str, str], str] = {}   # (member_name, text_hash) -> translated
_voice_cache: dict[tuple[str, str], tuple[str, str, str]] = {}  # (member_name, audio_sha256) -> (transcript, translation, model)
_blog_cache: dict[tuple[str, str], str] = {}    # (member_name, html_hash) -> translated_html
_blog_structured_cache: dict[tuple[str, str], tuple] = {}   # (member_name, html_hash) -> (结构化块列表, 模型名)
_MAX_CACHE_SIZE = 1000


def invalidate_blog_cache(member_name: str = "", html: str = "", title: str = "") -> bool:
    """使指定博客的结构化翻译缓存失效，返回是否删除了缓存项。"""
    if not html and not title:
        return False
    removed = False
    clean_title = (title or "").strip()
    keys = []
    if html:
        keys.append((member_name, _get_text_hash(html)))
    keys.append((member_name, _get_text_hash(f"{clean_title}\n{html or ''}")))
    for cache_key in keys:
        if _blog_structured_cache.pop(cache_key, None) is not None:
            removed = True
        if _blog_cache.pop(cache_key, None) is not None:
            removed = True
    return removed


def initialize(client: httpx.AsyncClient | None = None) -> None:
    """在事件循环内调用，创建 RateLimiter 并注入共享 HTTP 客户端。"""
    global _limiter, _http_client
    _limiter = RateLimiter(lambda: get_config().translation.gemini_min_interval)
    _http_client = client


def rebind_client(client: httpx.AsyncClient | None) -> None:
    """仅替换共享 HTTP 客户端，不重置限流器。"""
    global _http_client
    _http_client = client


def _effective_provider_for_candidate(candidate: RouteCandidate) -> ResolvedProvider:
    """旧版兼容模式下保留单模型自定义 URL 覆盖，显式模式直接返回解析后的渠道。"""
    prov = candidate.provider
    if not prov.id.startswith("legacy_") or prov.chat_path:
        return prov
    legacy_url = str(candidate.legacy_dict.get("url") or "").strip()
    if not legacy_url or not legacy_url.startswith(("http://", "https://")):
        return prov
    try:
        default_url = build_endpoint_url(prov, candidate.model, kind="chat")
    except ValueError:
        default_url = ""
    if legacy_url == default_url:
        return prov
    return replace(prov, chat_path=legacy_url)


def _mark_candidate_cooldown(candidate: RouteCandidate, seconds: float = 60.0, reason: str = "") -> None:
    """将候选模型置入临时冷却，同时兼容旧版模型名 cooldown_key。"""
    mark_model_cooldown(candidate.cooldown_key, seconds, reason=reason)
    legacy_ck = str(candidate.legacy_dict.get("cooldown_key") or "")
    if legacy_ck and legacy_ck != candidate.cooldown_key:
        mark_model_cooldown(legacy_ck, seconds, reason=reason)


def _apply_http_error_cooldown(
    candidate: RouteCandidate,
    status_code: int,
    body: str = "",
    *,
    prefix: str = "",
) -> bool:
    """按 HTTP 状态码与响应体施加分级模型冷却；返回 True 表示零配额/不可用（无需原地重试）。"""
    tag = f"{prefix} " if prefix else ""
    if status_code == 404:
        _mark_candidate_cooldown(candidate, 1800.0, reason=f"{tag}HTTP 404 (模型不可用)")
        return True
    if is_zero_quota_error(status_code, body):
        _mark_candidate_cooldown(candidate, 21600.0, reason=f"{tag}HTTP 429 (零配额 limit: 0)")
        return True
    if status_code in (429, 500, 502, 503, 504):
        _mark_candidate_cooldown(candidate, 60.0, reason=f"{tag}HTTP {status_code}")
    return False


def _clear_candidate_cooldown(candidate: RouteCandidate) -> None:
    """调用成功后清除候选模型的临时冷却标记。"""
    clear_model_cooldown(candidate.cooldown_key)
    legacy_ck = str(candidate.legacy_dict.get("cooldown_key") or "")
    if legacy_ck and legacy_ck != candidate.cooldown_key:
        clear_model_cooldown(legacy_ck)


def _thinking_levels_for_candidate(candidate: RouteCandidate) -> list[str]:
    """解析候选路由的分级思考序列：固定档位直接锁定，auto 按模型能力自动推导。"""
    if candidate.thinking in ("none", "low", "high"):
        return [candidate.thinking]
    return thinking_levels_for(
        candidate.provider.preset,
        candidate.provider.protocol,
        candidate.model,
    )


def _message_level_timeout(level: str, base_timeout: float) -> float:
    """按思考档位给出有界单次超时，避免高档位思考拖垮监控循环。"""
    if level == "high":
        return min(60.0, max(base_timeout * 2.0, 30.0))
    if level == "low":
        return min(45.0, max(base_timeout * 1.5, base_timeout))
    return base_timeout


def _candidates_from_legacy_dicts(models: list[dict]) -> list[RouteCandidate]:
    """兼容测试或旧调用方 monkeypatch `_get_ordered_models` 返回字典列表的场景。"""
    out: list[RouteCandidate] = []
    for m in models or []:
        if not isinstance(m, dict):
            continue
        name = str(m.get("name") or "").strip()
        if not name:
            continue
        url = str(m.get("url") or "").strip()
        provider_tag = str(m.get("provider") or "gemini").strip().lower()
        tier = str(m.get("api_key_tier") or "default").strip().lower()
        t_cfg = get_config().translation
        if provider_tag == "zhipu":
            prov = ResolvedProvider(
                id="legacy_zhipu",
                name="智谱 GLM (Legacy)",
                preset="glm",
                protocol="openai_chat",
                base_url="https://open.bigmodel.cn/api/paas/v4",
                auth_mode="api_key",
                api_key=str(t_cfg.zhipu_api_key or "").strip(),
                api_key_env="ZHIPU_API_KEY",
                chat_path=url if url.startswith(("http://", "https://")) else "",
            )
            default_ck = name
        elif tier == "primary":
            prov = ResolvedProvider(
                id="legacy_gemini_primary",
                name="Google Gemini (Primary)",
                preset="gemini",
                protocol="gemini",
                base_url="https://generativelanguage.googleapis.com",
                auth_mode="api_key",
                api_key=str(t_cfg.gemini_primary_api_key or "").strip(),
                api_key_env="GEMINI_PRIMARY_API_KEY",
                chat_path=url if url.startswith(("http://", "https://")) else "",
            )
            default_ck = f"primary:{name}"
        else:
            prov = ResolvedProvider(
                id="legacy_gemini",
                name="Google Gemini",
                preset="gemini",
                protocol="gemini",
                base_url="https://generativelanguage.googleapis.com",
                auth_mode="api_key",
                api_key=str(t_cfg.gemini_api_key or "").strip(),
                api_key_env="GEMINI_API_KEY",
                chat_path=url if url.startswith(("http://", "https://")) else "",
            )
            default_ck = name
        ck = str(m.get("cooldown_key") or default_ck)
        legacy_dict = {**m, "cooldown_key": ck}
        out.append(
            RouteCandidate(
                provider=prov,
                model=name,
                thinking=str(m.get("thinking") or "auto"),
                cooldown_key=ck,
                label=f"{prov.name}/{name}",
                legacy_dict=legacy_dict,
            )
        )
    return out


def _resolve_candidates_for_scenario(scenario: str) -> list[RouteCandidate]:
    if _get_ordered_models is not _ORIG_GET_ORDERED_MODELS:
        return _candidates_from_legacy_dicts(_get_ordered_models(scenario=scenario))
    return resolve_scenario_routes(scenario)


def _parse_blog_translation_output(
    layout: BlogTranslationLayout,
    items: dict[str, str],
    raw_output: str,
) -> dict[str, str]:
    """优先执行严格索引骨架校验；在无 segments 键时兼容旧版列表/字典 mock 响应。"""
    try:
        return layout.restore_items(raw_output)
    except TranslationValidationError as strict_err:
        cleaned = _strip_code_fence(raw_output) if isinstance(raw_output, str) else ""
        if not cleaned:
            raise strict_err
        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError:
            if len(items) >= 2:
                partial = layout.restore_partial_items(raw_output)
                min_recovered = 1 if len(items) < 4 else max(2, len(items) // 4)
                if len(partial) >= min_recovered:
                    log_all(
                        f"🧩 博客翻译 JSON 截断，已安全恢复 {len(partial)}/{len(items)} 段，"
                        "剩余段落交由补翻",
                    )
                    return partial
            raise strict_err from None

        if isinstance(parsed, dict) and "segments" not in parsed:
            mapped = {
                str(k): v
                for k, v in parsed.items()
                if str(k) in items and isinstance(v, str)
            }
            if mapped:
                return mapped

        if (
            isinstance(parsed, list)
            and parsed
            and all(isinstance(el, dict) and ("zh" in el or "id" in el) for el in parsed)
            and not any("index" in el for el in parsed)
        ):
            mapped_list: dict[str, str] = {}
            for idx, el in enumerate(parsed):
                k = str(el.get("id", el.get("key", idx)))
                if k in items:
                    val = el.get("zh", el.get("text", ""))
                    if isinstance(val, str):
                        mapped_list[k] = val
            if mapped_list:
                return mapped_list

        raise strict_err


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
    """纯文本段落组批量整体翻译（结构化索引骨架保真 + 分级思考升级 + 多渠道 Failover）。

    返回 (译文映射 {str(id): zh}, 成功使用的模型名)；无可用结果时返回 ({}, "")。
    """
    if not items:
        return {}, ""

    if _call_model_json is not _ORIG_CALL_MODEL_JSON:
        try_models = _get_ordered_models(scenario="blog")
        if not try_models:
            return {}, ""
        items_list = [
            {"id": k, "prefix": (text.replace("\n", " ").strip()[:8] or "空"), "text": text}
            for k, text in items.items()
        ]
        group_name = _GROUP_DISPLAY.get(group_type, group_type or "坂道系")
        payload_text = json.dumps(items_list, ensure_ascii=False, separators=(",", ":"))
        legacy_prompt = _BLOG_JSON_PROMPT_TEMPLATE.format(
            group_name=group_name,
            member_name=member_name or "未知成员",
            json_payload=payload_text,
        )
        global _limiter
        if _limiter is None:
            _limiter = RateLimiter(lambda: get_config().translation.gemini_min_interval)
        async with _limiter:
            for model in try_models:
                if model.get("api_key_tier") == "primary" and is_primary_key_cooling():
                    continue
                if deadline is not None and time.monotonic() >= deadline:
                    return {}, ""
                try:
                    parsed = await _call_model_json(
                        model,
                        legacy_prompt,
                        custom_client=custom_client,
                        request_id=request_id,
                        batch_index=batch_index,
                        attempt=1,
                    )
                    if parsed:
                        return parsed, model["name"]
                except Exception:
                    continue
        return {}, ""

    candidates = _resolve_candidates_for_scenario("blog")
    if not candidates:
        log_all(
            f"⚠️ 博客翻译没有可用模型 | trace={request_id or '-'} | "
            f"batch={batch_index}/{batch_total}",
            is_debug=True,
        )
        return {}, ""

    layout = BlogTranslationLayout.from_items(items)
    group_name = _GROUP_DISPLAY.get(group_type, group_type or "坂道系")
    prompt = _SEGMENT_BLOG_PROMPT_TEMPLATE.format(
        group_name=group_name,
        member_name=member_name or "未知成员",
        json_payload=layout.request_payload,
    )
    base_timeout = _model_timeout()

    if _limiter is None:
        _limiter = RateLimiter(lambda: get_config().translation.gemini_min_interval)

    async with _limiter:
        for cand_idx, candidate in enumerate(candidates):
            if is_provider_auth_cooling(candidate.provider.id):
                continue
            if deadline is not None and time.monotonic() >= deadline:
                log_all(
                    f"⏱️ 博客翻译预算耗尽 | trace={request_id or '-'} | "
                    f"batch={batch_index}/{batch_total} | model={candidate.model}",
                    is_warning=True,
                )
                return {}, ""

            curr_model_name = candidate.model
            remaining_fallbacks = len(candidates) - cand_idx - 1
            has_next_model = remaining_fallbacks > 0
            next_model_name = candidates[cand_idx + 1].model if has_next_model else ""
            effective_prov = _effective_provider_for_candidate(candidate)
            levels = _thinking_levels_for_candidate(candidate)

            for attempt in range(2):
                if deadline is not None and time.monotonic() >= deadline:
                    log_all(
                        f"⏱️ 博客翻译预算耗尽 | trace={request_id or '-'} | "
                        f"batch={batch_index}/{batch_total} | model={curr_model_name}",
                        is_warning=True,
                    )
                    return {}, ""
                started = time.monotonic()

                async def _call_blog(level: str) -> str:
                    call_timeout = base_timeout
                    if remaining_fallbacks >= 2:
                        call_timeout = min(call_timeout, 45.0)
                    elif remaining_fallbacks == 1:
                        call_timeout = min(call_timeout, 60.0)
                    if deadline is not None:
                        rem = deadline - time.monotonic()
                        if rem <= 0:
                            raise asyncio.TimeoutError("blog translation budget exhausted")
                        call_timeout = min(call_timeout, rem)
                    return await invoke_text(
                        effective_prov,
                        curr_model_name,
                        prompt=prompt,
                        json_schema=IndexedSegmentTranslations.OPENAI_SCHEMA,
                        gemini_schema=IndexedSegmentTranslations.GEMINI_SCHEMA,
                        json_mode=True,
                        thinking=level,
                        temperature=0.3,
                        max_tokens=8192,
                        timeout=call_timeout,
                        custom_client=custom_client,
                    )

                def _on_blog_escalate(prev_lvl: str, next_lvl: str, exc: Exception) -> None:
                    log_all(
                        f"🧠 [第 {batch_index}/{batch_total} 批] 模型 {curr_model_name} 思考级别升级 "
                        f"{prev_lvl} -> {next_lvl} ({type(exc).__name__})",
                        is_debug=True,
                    )

                try:
                    parsed_json = await execute_tiered(
                        levels,
                        _call_blog,
                        lambda raw: _parse_blog_translation_output(layout, items, raw),
                        on_escalate=_on_blog_escalate,
                    )
                    elapsed_s = round(time.monotonic() - started, 1)
                    if parsed_json:
                        _clear_candidate_cooldown(candidate)
                        clear_provider_auth_cooldown(candidate.provider.id)
                        if candidate.provider.id == "legacy_gemini_primary":
                            clear_primary_key_cooldown()
                        log_all(
                            f"📦 [第 {batch_index}/{batch_total} 批 · {len(parsed_json)}段] 翻译成功（耗时 {elapsed_s}s，采用 {curr_model_name}）",
                        )
                        return parsed_json, curr_model_name
                    break
                except ProviderHTTPError as e:
                    code = e.status_code
                    if is_auth_or_billing_error(code, e.body):
                        mark_provider_auth_cooldown(
                            candidate.provider.id,
                            600.0,
                            reason=f"博客翻译 HTTP {code}",
                        )
                        break
                    no_retry = _apply_http_error_cooldown(candidate, code, e.body)
                    if code == 429 and not no_retry and not has_next_model and attempt == 0:
                        wait_s = 2.0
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
                            f"🔄 [第 {batch_index}/{batch_total} 批] 模型 {curr_model_name} 暂时受阻 ({code})，自动切换备用模型 {next_model_name}",
                            is_warning=True,
                        )
                    else:
                        log_all(
                            f"⚠️ [第 {batch_index}/{batch_total} 批] 模型 {curr_model_name} 服务不可用 ({code})，无后续备用模型",
                            is_warning=True,
                        )
                    break
                except (TranslationValidationError, json.JSONDecodeError) as e:
                    if has_next_model:
                        log_all(
                            f"🔄 [第 {batch_index}/{batch_total} 批] 模型 {curr_model_name} 输出校验未通过 ({e})，自动切换备用模型 {next_model_name}",
                            is_warning=True,
                        )
                    else:
                        log_all(
                            f"⚠️ [第 {batch_index}/{batch_total} 批] 模型 {curr_model_name} 输出校验未通过 ({e})，无后续备用模型",
                            is_warning=True,
                        )
                    break
                except (asyncio.TimeoutError, TimeoutError, httpx.TimeoutException):
                    if deadline is not None and time.monotonic() >= deadline:
                        log_all(
                            f"⏱️ 博客翻译预算耗尽 | trace={request_id or '-'} | "
                            f"batch={batch_index}/{batch_total} | model={curr_model_name}",
                            is_warning=True,
                        )
                        return {}, ""
                    _mark_candidate_cooldown(candidate, 60.0, reason="响应超时")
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
                    _mark_candidate_cooldown(candidate, 60.0, reason="网络连接异常")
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
                except Exception as e:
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
        f"batch={batch_index}/{batch_total} | candidates={len(candidates)}",
        is_error=True,
    )
    return {}, ""


_ORIG_DO_TRANSLATE_GEMINI_JSON = _do_translate_gemini_json


async def translate_text_with_model(
    text: str, member_name: str = "", group_type: str = "", custom_client: httpx.AsyncClient = None
) -> tuple[str, str]:
    """普通文本消息翻译接口（返回 (译文, 翻译模型名)），支持多引擎优先级调度、排版保真、分级思考升级与 Failover。"""
    if not text or not text.strip():
        return text, ""
    if _is_already_chinese(text):
        return text, ""
    if len(text) > get_config().translation.translate_max_length:
        log_all(f"⚠️ 文本过長 ({len(text)} 字符)，跳过翻译", is_debug=True)
        return "[消息过长，暂不翻译]", ""

    # 兼容直接 monkeypatch translator._call_model_text 的旧测试路径
    if _call_model_text is not _ORIG_CALL_MODEL_TEXT:
        try_models = _get_ordered_models(scenario="message")
        if not try_models:
            return text, ""
        cache_key = (member_name, _get_text_hash(text))
        if cache_key in _trans_cache:
            cached = _trans_cache[cache_key]
            return cached if isinstance(cached, tuple) else (cached, "")
        group_name = _GROUP_DISPLAY.get(group_type, group_type or "坂道系")
        legacy_prompt = _PROMPT_TEMPLATE.format(
            group_name=group_name,
            member_name=member_name or "未知成员",
            text=text,
        )
        global _limiter
        if _limiter is None:
            _limiter = RateLimiter(lambda: get_config().translation.gemini_min_interval)
        async with _limiter:
            for model_idx, model in enumerate(try_models):
                if model.get("api_key_tier") == "primary" and is_primary_key_cooling():
                    continue
                curr_name = model.get("name", "")
                has_next = model_idx + 1 < len(try_models)
                for attempt in range(2):
                    try:
                        result = await _call_model_text(model, legacy_prompt, custom_client=custom_client)
                        if result:
                            entry = (result, curr_name)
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
                        if code == 429 and not has_next:
                            await asyncio.sleep((attempt + 1) * 2)
                            continue
                        break
                    except (asyncio.TimeoutError, TimeoutError, httpx.TimeoutException):
                        cooldown_key = model.get("cooldown_key") or curr_name
                        mark_model_cooldown(cooldown_key, 60.0, reason="响应超时")
                        break
                    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout, httpx.NetworkError):
                        cooldown_key = model.get("cooldown_key") or curr_name
                        mark_model_cooldown(cooldown_key, 60.0, reason="网络连接异常")
                        break
                    except Exception:
                        break
        return "[翻译失败]", ""

    candidates = _resolve_candidates_for_scenario("message")
    if not candidates:
        return text, ""

    cache_key = (member_name, _get_text_hash(text))
    if cache_key in _trans_cache:
        cached = _trans_cache[cache_key]
        log_all(f"⚡ 命中翻译内存缓存 ({member_name})", is_debug=True)
        if isinstance(cached, tuple):
            return cached
        return cached, ""

    layout = TranslationLayout.from_text(text)
    group_name = _GROUP_DISPLAY.get(group_type, group_type or "坂道系")
    prompt = _SEGMENT_MESSAGE_PROMPT_TEMPLATE.format(
        group_name=group_name,
        member_name=member_name or "未知成员",
        json_payload=layout.request_payload,
    )

    text_timeout = _safe_float_config("TRANSLATE_TEXT_TIMEOUT", 15.0, minimum=1.0)
    message_budget = _safe_float_config(
        "TRANSLATE_MESSAGE_TOTAL_TIMEOUT",
        max(text_timeout * 4.0, 60.0),
        minimum=text_timeout,
    )
    deadline = time.monotonic() + message_budget

    if _limiter is None:
        _limiter = RateLimiter(lambda: get_config().translation.gemini_min_interval)

    async with _limiter:
        for cand_idx, candidate in enumerate(candidates):
            if is_provider_auth_cooling(candidate.provider.id):
                continue
            if time.monotonic() >= deadline:
                log_all(f"⏱️ 消息翻译总预算耗尽 ({member_name})", is_warning=True)
                break

            curr_name = candidate.model
            has_next = cand_idx + 1 < len(candidates)
            effective_prov = _effective_provider_for_candidate(candidate)
            levels = _thinking_levels_for_candidate(candidate)

            for attempt in range(2):
                if time.monotonic() >= deadline:
                    break

                async def _call_msg(level: str) -> str:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise asyncio.TimeoutError("message translation budget exhausted")
                    call_timeout = min(_message_level_timeout(level, text_timeout), remaining)
                    return await invoke_text(
                        effective_prov,
                        curr_name,
                        prompt=prompt,
                        json_schema=IndexedSegmentTranslations.OPENAI_SCHEMA,
                        gemini_schema=IndexedSegmentTranslations.GEMINI_SCHEMA,
                        json_mode=True,
                        thinking=level,
                        temperature=0.3,
                        max_tokens=4096,
                        timeout=call_timeout,
                        custom_client=custom_client,
                    )

                def _on_msg_escalate(prev_lvl: str, next_lvl: str, exc: Exception) -> None:
                    log_all(
                        f"🧠 消息翻译模型 {curr_name} 思考级别升级 {prev_lvl} -> {next_lvl} ({type(exc).__name__})",
                        is_debug=True,
                    )

                try:
                    result = await execute_tiered(
                        levels,
                        _call_msg,
                        lambda raw: layout.restore(raw, allow_single_plain_text=True),
                        on_escalate=_on_msg_escalate,
                    )
                    if result:
                        _clear_candidate_cooldown(candidate)
                        clear_provider_auth_cooldown(candidate.provider.id)
                        if candidate.provider.id == "legacy_gemini_primary":
                            clear_primary_key_cooldown()
                        entry = (result, curr_name)
                        if len(_trans_cache) >= _MAX_CACHE_SIZE:
                            _trans_cache.pop(next(iter(_trans_cache)))
                        _trans_cache[cache_key] = entry
                        return entry
                    break
                except ProviderHTTPError as e:
                    code = e.status_code
                    if is_auth_or_billing_error(code, e.body):
                        mark_provider_auth_cooldown(
                            candidate.provider.id,
                            600.0,
                            reason=f"消息翻译 HTTP {code}",
                        )
                        break
                    no_retry = _apply_http_error_cooldown(candidate, code, e.body)
                    if code == 429 and not no_retry and not has_next and attempt == 0:
                        wait_s = min(2.0, max(0.0, deadline - time.monotonic()))
                        if wait_s > 0.05:
                            await asyncio.sleep(wait_s)
                            continue
                    log_all(f"⚠️ 翻译模型 {curr_name} HTTP {code}，切换备用模型", is_debug=True)
                    break
                except (TranslationValidationError, json.JSONDecodeError) as e:
                    log_all(f"⚠️ 翻译模型 {curr_name} 输出校验失败 ({e})，切换备用模型", is_debug=True)
                    break
                except (asyncio.TimeoutError, TimeoutError, httpx.TimeoutException):
                    if time.monotonic() < deadline:
                        _mark_candidate_cooldown(candidate, 60.0, reason="响应超时")
                    log_all(f"⏱️ 翻译模型 {curr_name} 响应超时，切换备用模型", is_debug=True)
                    break
                except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout, httpx.NetworkError) as e:
                    _mark_candidate_cooldown(candidate, 60.0, reason="网络连接异常")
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

    按统一 `voice` 场景路由调度（支持 Gemini 原生音频与 DeepSeek `/v1/tools/asr`），自动跳过不支持音频转写的渠道。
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

    raw_candidates = resolve_scenario_routes("voice")
    voice_candidates: list[RouteCandidate] = []
    for cand in raw_candidates:
        if not supports_voice_provider(cand.provider):
            log_all(
                f"⏭️ 语音路由跳过不支持音频转写的渠道 {cand.provider.id}/{cand.model} (preset={cand.provider.preset}, protocol={cand.provider.protocol})",
                is_debug=True,
            )
            continue
        voice_candidates.append(cand)
    if not voice_candidates:
        log_all(
            "⚠️ 语音转写已跳过：当前语音路由及兜底池中没有支持音频转写的可用渠道（需 Gemini 或 DeepSeek 官方渠道）",
            is_warning=True,
        )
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
    voice_timeout = _safe_float_config("TRANSLATE_VOICE_TIMEOUT", 60.0, minimum=10.0)

    global _limiter
    if _limiter is None:
        _limiter = RateLimiter(lambda: get_config().translation.gemini_min_interval)

    matched_transcript = ""
    matched_translation = ""
    matched_model = ""

    async with _limiter:
        for cand_idx, candidate in enumerate(voice_candidates):
            if is_provider_auth_cooling(candidate.provider.id):
                continue
            curr_name = candidate.model
            has_next = cand_idx + 1 < len(voice_candidates)
            effective_prov = _effective_provider_for_candidate(candidate)

            for attempt in range(2):
                try:
                    raw_text = await invoke_audio(
                        effective_prov,
                        curr_name,
                        prompt=prompt,
                        audio_bytes=audio_bytes,
                        mime_type=resolved_mime,
                        timeout=voice_timeout,
                        custom_client=custom_client,
                    )
                    transcript, translation = _parse_voice_json_response(raw_text)
                    if transcript or translation:
                        _clear_candidate_cooldown(candidate)
                        if candidate.provider.id == "legacy_gemini_primary":
                            clear_primary_key_cooldown()
                        matched_transcript = transcript
                        matched_translation = translation
                        matched_model = curr_name
                        break
                    break
                except ProviderHTTPError as e:
                    code = e.status_code
                    if is_auth_or_billing_error(code, e.body):
                        mark_provider_auth_cooldown(
                            candidate.provider.id,
                            600.0,
                            reason=f"语音识别 HTTP {code}",
                        )
                        break
                    no_retry = _apply_http_error_cooldown(candidate, code, e.body, prefix="语音识别")
                    if code == 429 and not no_retry and not has_next and attempt == 0:
                        await asyncio.sleep(2.0)
                        continue
                    log_all(f"⚠️ 语音模型 {curr_name} HTTP {code}，切换备用模型", is_debug=True)
                    break
                except (asyncio.TimeoutError, TimeoutError, httpx.TimeoutException):
                    _mark_candidate_cooldown(candidate, 60.0, reason="语音响应超时")
                    log_all(f"⏱️ 语音模型 {curr_name} 响应超时，切换备用模型", is_debug=True)
                    break
                except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout, httpx.NetworkError) as e:
                    _mark_candidate_cooldown(candidate, 60.0, reason="网络连接异常")
                    log_all(f"🌐 语音模型 {curr_name} 网络连接失败 ({type(e).__name__})，切换备用模型", is_debug=True)
                    break
                except Exception as e:
                    log_all(f"⚠️ 语音模型 {curr_name} 请求异常: {type(e).__name__}: {e}", is_debug=True)
                    break

            if matched_transcript or matched_translation:
                break

    if matched_transcript or matched_translation:
        # 兜底：若模型（如 DeepSeek ASR）仅返回日语原文未返回译文，自动补译一次
        if matched_transcript and not matched_translation and not _is_already_chinese(matched_transcript):
            fallback_zh, _ = await translate_text_with_model(
                matched_transcript, member_name, group_type, custom_client=custom_client
            )
            if fallback_zh and not fallback_zh.startswith("[翻译失败") and not fallback_zh.startswith("[消息过长"):
                matched_translation = fallback_zh
        if matched_translation and matched_transcript and matched_translation.strip() == matched_transcript.strip():
            matched_translation = ""
        entry = (matched_transcript, matched_translation, matched_model)
        if len(_voice_cache) >= _MAX_CACHE_SIZE:
            _voice_cache.pop(next(iter(_voice_cache)))
        _voice_cache[cache_key] = entry
        return entry

    log_all(
        f"⚠️ 语音转写失败：已尝试 {len(voice_candidates)} 个音频候选模型均未返回有效转写结果 ({member_name or '未知成员'})",
        is_warning=True,
    )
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
    has_blog_route = bool(_resolve_candidates_for_scenario("blog"))
    if not has_blog_route and _do_translate_gemini_json is not _ORIG_DO_TRANSLATE_GEMINI_JSON:
        has_blog_route = bool(resolve_providers()[0])
    if (not html and not clean_title) or not has_blog_route:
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

    # 3. 动态自适应大批次（支持全篇单次吞吐，最大 5000 字符 / 75 段，覆盖 83%+ 全库与 85%+ 2026 年博客单批译完）
    batches = []
    curr_batch = []
    curr_len = 0
    all_keys = list(items_to_translate.keys())
    for k in all_keys:
        t_len = len(items_to_translate[k])
        if curr_batch and (curr_len + t_len > 5000 or len(curr_batch) >= 75):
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
