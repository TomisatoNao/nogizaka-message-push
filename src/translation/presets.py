"""Provider presets, URL/proxy routing policy, and per-model capability metadata."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import ipaddress
import json
import re
from typing import Any
from urllib.parse import urlparse

from src.config.store import get_config

SUPPORTED_PROTOCOLS: tuple[str, ...] = (
    "openai_chat",
    "openai_responses",
    "anthropic_messages",
    "gemini",
)

_THINKING_LEVELS: tuple[str, ...] = ("none", "low", "high")
_LOW_BUDGET_TOKENS = 1024
_HIGH_BUDGET_TOKENS = 8192


@dataclass(frozen=True)
class ProviderPreset:
    id: str
    name: str
    default_protocol: str
    default_base_url: str
    default_chat_path: str
    default_models_path: str
    auth_header_style: str
    models_auth_header_style: str
    supports_vision: bool
    supports_audio: bool
    description: str


PROVIDER_PRESETS: dict[str, ProviderPreset] = {
    "openai": ProviderPreset(
        id="openai",
        name="OpenAI",
        default_protocol="openai_responses",
        default_base_url="https://api.openai.com",
        default_chat_path="/v1/responses",
        default_models_path="/v1/models",
        auth_header_style="bearer",
        models_auth_header_style="bearer",
        supports_vision=True,
        supports_audio=False,
        description="OpenAI 官方 Responses / Chat API（GPT-5、GPT-4o、o3/o4 系列）",
    ),
    "claude": ProviderPreset(
        id="claude",
        name="Claude (Anthropic)",
        default_protocol="anthropic_messages",
        default_base_url="https://api.anthropic.com",
        default_chat_path="/v1/messages",
        default_models_path="/v1/models",
        auth_header_style="x-api-key-anthropic",
        models_auth_header_style="x-api-key-anthropic",
        supports_vision=True,
        supports_audio=False,
        description="Anthropic Claude 官方 Messages API（支持扩展/自适应思考与结构化输出）",
    ),
    "gemini": ProviderPreset(
        id="gemini",
        name="Google Gemini",
        default_protocol="gemini",
        default_base_url="https://generativelanguage.googleapis.com",
        default_chat_path="/v1beta/models/{model}:generateContent",
        default_models_path="/v1beta/models?pageSize=1000",
        auth_header_style="x-goog-api-key",
        models_auth_header_style="x-goog-api-key",
        supports_vision=True,
        supports_audio=True,
        description="Google Gemini 原生 API（支持视觉、原生音频转写、2.5/3/4 代思考控制）",
    ),
    "deepseek": ProviderPreset(
        id="deepseek",
        name="DeepSeek",
        default_protocol="anthropic_messages",
        default_base_url="https://api.deepseek.com",
        default_chat_path="/anthropic/v1/messages",
        default_models_path="/models",
        auth_header_style="x-api-key",
        models_auth_header_style="bearer",
        supports_vision=False,
        supports_audio=False,
        description="DeepSeek 官方 Anthropic 兼容端点（deepseek-chat / deepseek-reasoner）",
    ),
    "glm": ProviderPreset(
        id="glm",
        name="智谱 GLM",
        default_protocol="anthropic_messages",
        default_base_url="https://open.bigmodel.cn",
        default_chat_path="/api/anthropic/v1/messages",
        default_models_path="/api/paas/v4/models",
        auth_header_style="x-api-key",
        models_auth_header_style="bearer",
        supports_vision=True,
        supports_audio=False,
        description="智谱开放平台 GLM 系列（支持 Anthropic 兼容端点与思考控制）",
    ),
    "qwen": ProviderPreset(
        id="qwen",
        name="通义千问 Qwen",
        default_protocol="anthropic_messages",
        default_base_url="https://dashscope.aliyuncs.com",
        default_chat_path="/apps/anthropic/v1/messages",
        default_models_path="/compatible-mode/v1/models",
        auth_header_style="x-api-key",
        models_auth_header_style="bearer",
        supports_vision=True,
        supports_audio=False,
        description="阿里云百炼通义千问（支持 Qwen3/QwQ 思考模式与多模态识图）",
    ),
    "kimi": ProviderPreset(
        id="kimi",
        name="Kimi (Moonshot)",
        default_protocol="anthropic_messages",
        default_base_url="https://api.moonshot.cn",
        default_chat_path="/anthropic/v1/messages",
        default_models_path="/v1/models",
        auth_header_style="bearer-anthropic",
        models_auth_header_style="bearer-anthropic",
        supports_vision=True,
        supports_audio=False,
        description="月之暗面 Kimi 官方 API（Kimi K2/K2.5 与思考模型）",
    ),
    "grok": ProviderPreset(
        id="grok",
        name="xAI Grok",
        default_protocol="openai_responses",
        default_base_url="https://api.x.ai",
        default_chat_path="/v1/responses",
        default_models_path="/v1/models",
        auth_header_style="bearer",
        models_auth_header_style="bearer",
        supports_vision=True,
        supports_audio=False,
        description="xAI Grok 官方 Responses API（Grok 4 / Grok 3 系列）",
    ),
    "minimax": ProviderPreset(
        id="minimax",
        name="MiniMax",
        default_protocol="anthropic_messages",
        default_base_url="https://api.minimaxi.com",
        default_chat_path="/anthropic/v1/messages",
        default_models_path="/v1/models",
        auth_header_style="x-api-key",
        models_auth_header_style="bearer",
        supports_vision=False,
        supports_audio=False,
        description="MiniMax 开放平台 Anthropic 兼容端点（MiniMax-M2 系列）",
    ),
    "mimo": ProviderPreset(
        id="mimo",
        name="小米 MiMo",
        default_protocol="anthropic_messages",
        default_base_url="https://api.xiaomimimo.com",
        default_chat_path="/anthropic/v1/messages",
        default_models_path="/v1/models",
        auth_header_style="api-key",
        models_auth_header_style="api-key",
        supports_vision=False,
        supports_audio=False,
        description="小米 MiMo 官方 API（支持 MiMo-V2 混合思考模式）",
    ),
    "hunyuan": ProviderPreset(
        id="hunyuan",
        name="腾讯混元",
        default_protocol="anthropic_messages",
        default_base_url="https://tokenhub.tencentmaas.com",
        default_chat_path="/v1/messages",
        default_models_path="/v1/models",
        auth_header_style="x-api-key",
        models_auth_header_style="bearer",
        supports_vision=True,
        supports_audio=False,
        description="腾讯混元 TokenHub（支持 TurboS / T1 推理模型）",
    ),
    "custom": ProviderPreset(
        id="custom",
        name="自定义兼容渠道 (CPA / OneAPI / OpenRouter / Ollama)",
        default_protocol="openai_chat",
        default_base_url="",
        default_chat_path="",
        default_models_path="/v1/models",
        auth_header_style="auto",
        models_auth_header_style="auto",
        supports_vision=True,
        supports_audio=False,
        description="自定义中转网关或本地模型服务，支持任意协议、免密钥模式与代理策略覆盖",
    ),
}


def list_presets_payload() -> list[dict[str, Any]]:
    """Return JSON-serializable preset metadata for management APIs."""
    return [asdict(preset) for preset in PROVIDER_PRESETS.values()]


_LOCAL_HOSTNAMES = frozenset(
    {
        "localhost",
        "host.docker.internal",
        "gateway.docker.internal",
        "host.containers.internal",
    }
)
_LOCAL_SUFFIXES = (".localhost", ".local", ".internal", ".lan", ".home.arpa")
_CGNAT_NET = ipaddress.ip_network("100.64.0.0/10")


def is_private_or_loopback_host(url: str) -> bool:
    """Return True if *url* targets loopback, RFC1918/link-local IPs, or Docker/LAN hosts."""
    if not url or not isinstance(url, str):
        return False
    parsed = urlparse(url.strip())
    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        return False

    if hostname in _LOCAL_HOSTNAMES or hostname.endswith(_LOCAL_SUFFIXES):
        return True

    ip_candidate = hostname.split("%", 1)[0]
    try:
        ip_obj = ipaddress.ip_address(ip_candidate)
    except ValueError:
        # Single-label hostnames (e.g., "ollama", "cpa") are Docker/LAN service names.
        return "." not in hostname

    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped

    if (
        ip_obj.is_loopback
        or ip_obj.is_private
        or ip_obj.is_link_local
        or ip_obj.is_unspecified
        or ip_obj.is_reserved
    ):
        return True

    return isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj in _CGNAT_NET


def resolve_proxy_for_url(
    url: str,
    use_proxy: str = "auto",
    global_proxy: str | None = None,
) -> str | None:
    """Resolve effective HTTP proxy URL for *url* according to *use_proxy* policy."""
    raw_proxy = get_config().runtime.proxy if global_proxy is None else global_proxy
    proxy = str(raw_proxy or "").strip() or None
    if not proxy:
        return None

    if isinstance(use_proxy, bool):
        policy = "true" if use_proxy else "false"
    else:
        policy = str(use_proxy or "auto").strip().lower()

    if policy in {"false", "0", "no", "off"}:
        return None
    if policy in {"true", "1", "yes", "on"}:
        return proxy
    return None if is_private_or_loopback_host(url) else proxy


_NON_CHAT_MODEL_RE = re.compile(
    r"(?:"
    r"embedding|whisper|dall-e|dalle|imagen|moderation|realtime|transcribe|"
    r"rerank|cogview|cogvideo|cosyvoice|paraformer|sensevoice|sambert|"
    r"wanx|sora|veo|lyria|chirp|babbage|davinci|curie|computer-use|"
    r"gpt-image|chatgpt-image|image-gen|grok-[\w.]*-image|"
    r"nano-banana|robotics|genie|"
    r"(?:^|[-_/:.])(?:image|tts|asr|embed|aqa|audio|speech|music|ocr|video)(?:$|[-_/:.])"
    r")",
    re.IGNORECASE,
)

_PRESET_MODEL_ALLOWLIST: dict[str, re.Pattern[str]] = {
    "openai": re.compile(r"^(?:gpt-|o[1-9](?:$|[-.])|chatgpt-|codex-)", re.IGNORECASE),
    "claude": re.compile(r"^claude-", re.IGNORECASE),
    "gemini": re.compile(r"^(?:models/)?(?:gemini-|gemma-)", re.IGNORECASE),
    "deepseek": re.compile(r"^deepseek-", re.IGNORECASE),
    "glm": re.compile(r"^(?:glm-|codegeex-|charglm-)", re.IGNORECASE),
    "qwen": re.compile(r"^(?:qwen|qwq|qvq)", re.IGNORECASE),
    "kimi": re.compile(r"^(?:kimi-|moonshot-)", re.IGNORECASE),
    "grok": re.compile(r"^grok-", re.IGNORECASE),
    "minimax": re.compile(r"^(?:minimax-|abab)", re.IGNORECASE),
    "mimo": re.compile(r"^mimo-", re.IGNORECASE),
    "hunyuan": re.compile(r"^hunyuan-", re.IGNORECASE),
}


def filter_discovered_models(
    preset_id: str,
    models: list[dict[str, str]],
) -> list[dict[str, str]]:
    """Filter out non-chat models (embeddings/TTS/ASR/image/moderation/realtime) and deduplicate."""
    preset_key = (preset_id or "custom").strip().lower()
    allow_re = _PRESET_MODEL_ALLOWLIST.get(preset_key)

    filtered: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in models or []:
        model_id = str(item.get("id") or "").strip()
        if not model_id or model_id in seen:
            continue
        if _NON_CHAT_MODEL_RE.search(model_id):
            continue
        if allow_re is not None and not allow_re.search(model_id):
            continue
        seen.add(model_id)
        display_name = str(item.get("display_name") or "").strip() or model_id
        filtered.append({"id": model_id, "display_name": display_name})
    return filtered


def _normalize_model_id(model: str) -> str:
    raw = (model or "").strip().lower()
    if "/" in raw:
        raw = raw.rsplit("/", 1)[-1]
    return raw


def _normalize_level(level: str) -> str | None:
    lvl = (level or "none").strip().lower()
    return lvl if lvl in _THINKING_LEVELS else None


_GEMINI_25_RE = re.compile(r"^gemini-2\.5(?:-|$)")
_GEMINI_3_PLUS_RE = re.compile(r"^gemini-(?:[3-9]|\d{2,})(?:[.-]|$)")
_GEMINI_NO_MINIMAL_FLASH_RE = re.compile(r"^gemini-3[.-][7-9]-flash\b")


def gemini_thinking_config(model: str, level: str) -> dict[str, Any] | None:
    """Return Gemini ``generationConfig.thinkingConfig`` payload for *(model, level)*."""
    lvl = _normalize_level(level)
    if lvl is None:
        return None
    norm = _normalize_model_id(model)

    if _GEMINI_25_RE.match(norm):
        is_flash = "flash" in norm
        if lvl == "none":
            return {"thinkingBudget": 0 if is_flash else 128}
        if lvl == "low":
            return {"thinkingBudget": _LOW_BUDGET_TOKENS}
        return {"thinkingBudget": _HIGH_BUDGET_TOKENS}

    if _GEMINI_3_PLUS_RE.match(norm):
        is_minimal_flash = "flash" in norm and not _GEMINI_NO_MINIMAL_FLASH_RE.match(norm)
        if lvl == "none":
            return {"thinkingLevel": "minimal" if is_minimal_flash else "low"}
        if lvl == "low":
            return {"thinkingLevel": "low"}
        return {"thinkingLevel": "high"}

    return None


_CLAUDE_ADAPTIVE_RE = re.compile(
    r"^claude-(?:(?:opus|sonnet|haiku)-)?(?:4[.-](?:[6-9]|[1-9]\d)(?:[.-]|$)|[5-9](?:[.-]|$))"
)
_CLAUDE_EXTENDED_RE = re.compile(
    r"^claude-(?:3[.-]7|(?:opus|sonnet|haiku)-4(?:[.-]|$)|4(?:[.-]|$))"
)
_GLM_HYBRID_RE = re.compile(r"^glm-(?:4[.-][5-9]|[5-9])v?(?:[.-]|$)")
_QWEN_ALWAYS_THINK_RE = re.compile(r"^(?:qwq|qvq)|-thinking(?:$|-)")
_QWEN_HYBRID_RE = re.compile(r"^(?:qwen[3-9]|qwen-(?:plus|turbo|flash))(?:[.-]|$)")
_KIMI_HYBRID_RE = re.compile(r"^kimi-(?:k2[.-]5|k[3-9])(?:[.-]|$)")
_MINIMAX_THINK_RE = re.compile(r"^minimax-m[1-9]")
_MIMO_HYBRID_RE = re.compile(r"^mimo-v[2-9]")
_HUNYUAN_HYBRID_RE = re.compile(r"^hunyuan-(?:turbos|a13b|2)(?:[.-]|$)")


def _budget_thinking(level: str, *, can_disable: bool) -> dict[str, Any]:
    if level == "none" and can_disable:
        return {"thinking": {"type": "disabled"}}
    if level == "high":
        return {"thinking": {"type": "enabled", "budget_tokens": _HIGH_BUDGET_TOKENS}}
    return {"thinking": {"type": "enabled", "budget_tokens": _LOW_BUDGET_TOKENS}}


def anthropic_thinking_control(
    preset_id: str,
    model: str,
    level: str,
) -> dict[str, Any] | None:
    """Return Anthropic Messages top-level thinking control fields for *(preset_id, model, level)*."""
    lvl = _normalize_level(level)
    if lvl is None:
        return None
    preset = (preset_id or "custom").strip().lower()
    norm = _normalize_model_id(model)

    # Claude (official or routed via custom gateway)
    if preset == "claude" or norm.startswith("claude-"):
        if _CLAUDE_ADAPTIVE_RE.match(norm):
            if lvl == "none":
                return {"thinking": {"type": "disabled"}}
            return {
                "thinking": {"type": "adaptive"},
                "output_config": {"effort": lvl},
            }
        if _CLAUDE_EXTENDED_RE.match(norm):
            return _budget_thinking(lvl, can_disable=True)
        return None

    # DeepSeek Anthropic endpoint switches thinking by model name and ignores thinking params
    if preset == "deepseek" or norm.startswith("deepseek-"):
        return None

    # Zhipu GLM
    if preset == "glm" or norm.startswith("glm-"):
        if norm.startswith("glm-z1"):
            return _budget_thinking(lvl, can_disable=False)
        if _GLM_HYBRID_RE.match(norm):
            return _budget_thinking(lvl, can_disable=True)
        return None

    # Alibaba Qwen
    if preset == "qwen" or norm.startswith(("qwen", "qwq", "qvq")):
        if _QWEN_ALWAYS_THINK_RE.search(norm):
            return _budget_thinking(lvl, can_disable=False)
        if "-instruct" in norm:
            return None
        if _QWEN_HYBRID_RE.match(norm):
            return _budget_thinking(lvl, can_disable=True)
        return None

    # Kimi (Moonshot)
    if preset == "kimi" or norm.startswith(("kimi-", "moonshot-")):
        if norm.startswith("kimi-") and "thinking" in norm:
            return _budget_thinking(lvl, can_disable=False)
        if _KIMI_HYBRID_RE.match(norm):
            return _budget_thinking(lvl, can_disable=True)
        return None

    # MiniMax M1/M2 reasoning series
    if preset == "minimax" or norm.startswith(("minimax-", "abab")):
        if _MINIMAX_THINK_RE.match(norm):
            return _budget_thinking(lvl, can_disable=False)
        return None

    # Xiaomi MiMo-V2 hybrid thinking
    if preset == "mimo" or norm.startswith("mimo-"):
        if _MIMO_HYBRID_RE.match(norm):
            return _budget_thinking(lvl, can_disable=True)
        return None

    # Tencent Hunyuan
    if preset == "hunyuan" or norm.startswith("hunyuan-"):
        if norm.startswith("hunyuan-t1"):
            return _budget_thinking(lvl, can_disable=False)
        if _HUNYUAN_HYBRID_RE.match(norm):
            return _budget_thinking(lvl, can_disable=True)
        return None

    return None


_OPENAI_GPT5_CHAT_RE = re.compile(r"^gpt-[5-9]\d*(?:\.\d+)?-chat(?:$|-)")
_OPENAI_GPT5_PRO_RE = re.compile(r"^gpt-[5-9]\d*(?:\.\d+)?-(?:pro|codex)(?:$|-)")
_OPENAI_GPT5_NONE_RE = re.compile(r"^gpt-(?:5\.[1-9]\d*|[6-9]\d*)(?:[.-]|$)")
_OPENAI_GPT5_BASE_RE = re.compile(r"^gpt-5(?:-mini|-nano|-20\d\d|$)")
_OPENAI_OSERIES_RE = re.compile(r"^(?:o1(?:-pro|-20\d\d|$)|o[3-9](?:$|[-.])|codex-mini)")


def openai_reasoning_effort(
    preset_id: str,
    model: str,
    level: str,
) -> str | None:
    """Return OpenAI/xAI reasoning effort value (``none``/``minimal``/``low``/``high``) or ``None``."""
    lvl = _normalize_level(level)
    if lvl is None:
        return None
    preset = (preset_id or "custom").strip().lower()
    norm = _normalize_model_id(model)

    # xAI Grok: grok-3-mini supports low/high; grok-4 rejects reasoning_effort
    if preset == "grok" or norm.startswith("grok-"):
        if norm.startswith("grok-3-mini"):
            return "high" if lvl == "high" else "low"
        return None

    # OpenAI GPT-5/6 & o-series (direct or via custom gateway such as CPA/OpenRouter)
    if preset in {"openai", "custom"} or norm.startswith(("gpt-", "o1", "o3", "o4", "codex-")):
        if _OPENAI_GPT5_CHAT_RE.match(norm):
            return None
        if _OPENAI_GPT5_PRO_RE.match(norm):
            return "high" if lvl == "high" else "low"
        if _OPENAI_GPT5_NONE_RE.match(norm):
            return lvl
        if _OPENAI_GPT5_BASE_RE.match(norm):
            return "minimal" if lvl == "none" else lvl
        if _OPENAI_OSERIES_RE.match(norm):
            return "high" if lvl == "high" else "low"

    # Gemini routed via OpenAI-compatible gateway
    if norm.startswith("gemini-"):
        if _GEMINI_25_RE.match(norm):
            if lvl == "none":
                return "none" if "flash" in norm else "low"
            return lvl
        if _GEMINI_3_PLUS_RE.match(norm):
            if lvl == "none":
                return "minimal" if "flash" in norm else "low"
            return lvl

    return None


def thinking_levels_for(preset_id: str, protocol: str, model: str) -> list[str]:
    """Return deduplicated thinking escalation levels (subset of ``['none', 'low', 'high']``)."""
    proto = (protocol or "").strip().lower()

    def _control_for(lvl: str) -> Any:
        if proto == "gemini":
            return gemini_thinking_config(model, lvl)
        if proto == "anthropic_messages":
            return anthropic_thinking_control(preset_id, model, lvl)
        if proto in {"openai_chat", "openai_responses"}:
            return openai_reasoning_effort(preset_id, model, lvl)
        return None

    controls = {lvl: _control_for(lvl) for lvl in _THINKING_LEVELS}
    if all(val is None for val in controls.values()):
        return ["none"]

    # Map each distinct serialized control to its canonical level name.
    # If "none" collapses to the exact same non-None control as "low" (thinking
    # cannot be disabled), prefer the truthful "low" label over "none".
    keys = {lvl: json.dumps(val, sort_keys=True) for lvl, val in controls.items()}
    result: list[str] = []
    if keys["none"] != keys["low"]:
        result.append("none")
        result.append("low")
    else:
        result.append("none" if controls["none"] is None else "low")
    if keys["high"] != keys["low"]:
        result.append("high")
    return result


_OPENAI_SCHEMA_RE = re.compile(
    r"^(?:gpt-(?:4o|4\.1|[5-9])|o1(?:-pro|-20\d\d|$)|o[3-9](?:$|[-.])|codex-)"
)
_OPENAI_JSON_OBJ_RE = re.compile(r"^(?:gpt-4(?:-turbo|-1106|-0125)|gpt-3\.5-turbo)")
_CLAUDE_SCHEMA_RE = re.compile(r"^claude-(?:(?:opus|sonnet|haiku)-)?[4-9](?:[.-]|$)")
_GROK_SCHEMA_RE = re.compile(r"^grok-(?:[3-9]|2-1212)(?:[.-]|$)")


def json_schema_mode(preset_id: str, protocol: str, model: str) -> str:
    """Return structured JSON capability mode: ``'json_schema'``, ``'json_object'``, or ``'prompt'``."""
    preset = (preset_id or "custom").strip().lower()
    proto = (protocol or "").strip().lower()
    norm = _normalize_model_id(model)

    if proto == "gemini":
        return "prompt" if norm.startswith("gemma-") else "json_schema"

    if proto == "anthropic_messages":
        if (preset in {"claude", "custom"}) and _CLAUDE_SCHEMA_RE.match(norm):
            return "json_schema"
        return "prompt"

    if proto == "openai_responses":
        if preset == "grok" or norm.startswith("grok-"):
            return "json_schema" if _GROK_SCHEMA_RE.match(norm) else "json_object"
        if preset == "openai":
            if _OPENAI_JSON_OBJ_RE.match(norm) or norm in {"o1-mini", "o1-preview"}:
                return "json_object"
            return "json_schema"
        return "json_schema"

    if proto == "openai_chat":
        if preset == "openai":
            if _OPENAI_SCHEMA_RE.match(norm):
                return "json_schema"
            if _OPENAI_JSON_OBJ_RE.match(norm):
                return "json_object"
            return "prompt"
        if preset == "gemini":
            return "prompt" if norm.startswith("gemma-") else "json_schema"
        if preset == "grok":
            return "json_schema" if _GROK_SCHEMA_RE.match(norm) else "json_object"
        if preset in {"kimi", "qwen", "deepseek", "glm"}:
            return "json_object"
        if preset == "custom":
            if _OPENAI_SCHEMA_RE.match(norm) or _GROK_SCHEMA_RE.match(norm):
                return "json_schema"
            if norm.startswith("gemini-"):
                return "json_schema"
            if norm.startswith(("kimi-", "moonshot-", "qwen", "deepseek-", "glm-")):
                return "json_object"
            return "prompt"
        return "prompt"

    return "prompt"
