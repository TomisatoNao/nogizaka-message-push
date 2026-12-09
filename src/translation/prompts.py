"""src/translation/prompts.py — 翻译提示词模板、文本工具与模型响应解析器。"""

from __future__ import annotations

import asyncio
import hashlib
import json

import httpx

from src.logger import log_all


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

_SEGMENT_MESSAGE_PROMPT_TEMPLATE = (
    "你是一名专业、精准的坂道系（乃木坂46/櫻坂46/日向坂46）日中翻译器。\n"
    "以下是{group_name}成员{member_name}发送的一条消息（输入 JSON 包含完整上下文 full_text 与按行拆分的索引段落 segments）。\n"
    "请结合完整语境，将 segments 中每一项的 text 精准翻译为自然流畅的简体中文。\n\n"
    "【核心翻译原则（极其重要，违者视为严重错误）】：\n"
    "1. 忠实直译，严禁脑补扩写（绝对硬性红线）：\n"
    "   - 严格忠实于原文：原文说了什么就翻译什么，严禁自行脑补、续写、扩写或编造任何不存在的问候、寒暄或对话。\n"
    "   - 当某段仅为简短词句、拟声词或叹词（如「いひひ」「えへへ」「うーん」）时，仅翻译该词本身。\n"
    "   - 你只是中立的文本翻译器，绝不是偶像本人也不是粉丝，严禁以第一人称或反问口吻与用户聊天互动。\n"
    "2. 严格分段与排版保真（绝对硬性要求）：\n"
    "   - 输入 segments 中每一项包含从 0 开始的 index 与单行原文 text。\n"
    '   - 必须且仅输出合法 JSON 对象：{{"segments": [{{"index": 0, "text": "对应译文"}}, ...]}}。\n'
    "   - 必须保证 index 与输入 1:1 完全一致，严禁遗漏、重复、越界、合并或拆分任何段。\n"
    "   - 每条译文 text 内部严禁包含任何换行符（\\n 或 \\r），原有的空行与首尾缩进骨架由系统自动还原。\n"
    "3. 专有名词、人名爱称与特殊占位符：\n"
    "   - 昵称占位符 `%%%`：原文中的 `%%%` 是系统订阅者昵称占位符，必须在译文对应位置原样逐字保留 `%%%`，严禁删除、翻译、改写或替换。\n"
    "   - 假名爱称：平假名/片假名昵称（如「xxちゃん」「xxたん」）保留日文假名+酱（如「xx酱」），严禁擅自硬译为生僻汉字。\n"
    "   - 汉字全名：仅在原文出现完整汉字姓名时才使用标准汉字。\n"
    "   - 节目与活动通用译名：如「ミーグリ」➔「线上见面会」，「乃木坂工事中」等。\n"
    "   - 原文中的 Emoji、颜文字与标点符号完整保留。\n"
    "4. 纯净 JSON 输出：\n"
    "   - 仅输出合法 JSON 对象，绝对不要输出任何前言、后记、解释或注释。\n\n"
    "待翻译消息输入：\n{json_payload}"
)

_SEGMENT_BLOG_PROMPT_TEMPLATE = (
    "你是一名精通坂道系列偶像文化（乃木坂46/櫻坂46/日向坂46）的官方博客资深翻译官。\n"
    "以下是{group_name}成员{member_name}最新博客的结构化输入（JSON 包含完整上下文 items 与按行拆分的全局索引列表 segments）。\n\n"
    "【核心任务】：\n"
    "请全局通读整篇博客，在充分理解上下文语境、叙事逻辑和偶像感情色彩的前提下，将 segments 中每一项的 text 翻译为自然流畅、亲切诚挚的简体中文（Strict Simplified Chinese）。\n\n"
    "【翻译与格式规范（极其重要）】：\n"
    "1. 严格索引对齐与单行约束（绝对硬性要求）：\n"
    "   - 输入 segments 中每一项包含从 0 开始的全局 index 与单行原文 text。\n"
    '   - 必须且仅输出合法 JSON 对象：{{"segments": [{{"index": 0, "text": "对应译文"}}, ...]}}。\n'
    "   - 必须保证 index 与输入 1:1 完全一致，严禁遗漏、重复、越界、错位、合并或拆分任何段。\n"
    "   - 每条译文 text 内部严禁插入任何换行符（\\n 或 \\r），原有的标题键值、段落与空行骨架会由系统自动还原。\n"
    "2. 语言与用词规范：\n"
    "   - 必须严格且统一使用标准简体中文（Simplified Chinese），严禁混入繁体字，严禁直接复制日文原文。\n"
    "   - 严禁将发语词「まず」机械直译为「率先」，须根据语境译为「首先 / 这一次 / 首先我想」等自然中文。\n"
    "   - 假名爱称（如「あやめちゃん」「なぎちゃん」）必须保留日文假名+酱（如「あやめ酱」「なぎ酱」），严禁擅自硬译为汉字；仅原文出现完整汉字姓名时使用标准汉字。\n"
    "   - 结合上下文准确翻译活动（如「ミーグリ」➔「线上见面会」）、节目与曲名。\n"
    "3. 特殊占位符与边缘字符：\n"
    "   - 昵称占位符 `%%%`：若原文中出现 `%%%`，必须在译文对应位置原样逐字保留 `%%%`，严禁删除、翻译、改写或替换。\n"
    "   - 纯颜文字/Emoji/符号段保留原样，切勿自行添加解释。\n"
    "4. 纯净 JSON 输出：\n"
    "   - 直接输出合法 JSON 对象，绝对禁止输出任何前言、总结、注释或额外对话。\n\n"
    "待翻译博客输入：\n{json_payload}"
)

def _get_text_hash(text: str) -> str:
    return hashlib.md5(text.encode("utf-8"), usedforsecurity=False).hexdigest()


def _is_already_chinese(text: str) -> bool:
    """检查文本是否不需要翻译。判断依据：出现假名则必须翻译；纯汉字/英文/符号跳过。"""
    for c in text:
        if "\u3040" <= c <= "\u309f" or "\u30a0" <= c <= "\u30ff":
            return False
    return True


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
