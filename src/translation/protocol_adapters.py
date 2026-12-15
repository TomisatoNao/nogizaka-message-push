"""src/translation/protocol_adapters.py — 4 大 AI 协议策略适配器与注册表。"""

from __future__ import annotations

import re
from typing import Any, Protocol, runtime_checkable

from src.translation.presets import (
    anthropic_thinking_control,
    gemini_thinking_config,
    openai_reasoning_effort,
)
from src.translation.types import ANTHROPIC_VERSION, ResolvedProvider

_GEMINI_GENERATE_RE = re.compile(r"/models/[^/]+:(?:stream)?generateContent$", re.IGNORECASE)


def _clean_gemini_model(model: str) -> str:
    cleaned = (model or "").strip()
    if cleaned.lower().startswith("models/"):
        cleaned = cleaned[len("models/"):]
    return cleaned


def _unwrap_json_schema(schema: dict[str, Any]) -> tuple[str, bool, dict[str, Any]]:
    """Accept either raw JSON Schema or ``{name, strict, schema}`` wrapper."""
    if (
        isinstance(schema.get("schema"), dict)
        and isinstance(schema.get("name"), str)
        and "type" not in schema
    ):
        return (
            schema["name"] or "structured_output",
            bool(schema.get("strict", True)),
            schema["schema"],
        )
    return "structured_output", True, schema


def _sanitize_gemini_schema(schema: Any) -> Any:
    """Strip JSON Schema keywords unsupported by Gemini ``responseSchema``."""
    if isinstance(schema, list):
        return [_sanitize_gemini_schema(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    cleaned: dict[str, Any] = {}
    for key, val in schema.items():
        if key in ("$schema", "additionalProperties", "strict", "title", "default"):
            continue
        cleaned[key] = _sanitize_gemini_schema(val)
    return cleaned


@runtime_checkable
class AIProtocolAdapter(Protocol):
    """Unified adapter contract for AI chat/vision/audio wire protocols."""

    protocol_id: str
    default_chat_path: str
    default_models_path: str
    default_auth_style: str
    supports_json_object: bool
    supports_native_audio: bool

    def prepare_chat_headers(self, headers: dict[str, str]) -> None: ...

    def is_full_chat_path(self, path_lower: str, raw_path: str) -> bool: ...

    def build_text_payload(
        self,
        provider: ResolvedProvider,
        model: str,
        *,
        system_text: str,
        turns: list[dict[str, Any]],
        json_schema: dict[str, Any] | None,
        gemini_schema: dict[str, Any] | None,
        effective_mode: str,
        thinking: str,
        temperature: float,
        max_tokens: int,
    ) -> dict[str, Any]: ...

    def build_vision_payload(
        self,
        model: str,
        *,
        prompt: str,
        image_b64: str,
        mime_type: str,
        max_tokens: int,
        temperature: float,
    ) -> dict[str, Any]: ...

    def build_audio_payload(
        self,
        model: str,
        *,
        prompt: str,
        audio_b64: str,
        mime_type: str,
    ) -> dict[str, Any]: ...

    def extract_text(self, data: dict[str, Any]) -> str: ...


class OpenAIChatAdapter:
    protocol_id = "openai_chat"
    default_chat_path = "/v1/chat/completions"
    default_models_path = "/v1/models"
    default_auth_style = "bearer"
    supports_json_object = True
    supports_native_audio = False

    def prepare_chat_headers(self, headers: dict[str, str]) -> None:
        return None

    def is_full_chat_path(self, path_lower: str, _raw_path: str) -> bool:
        return path_lower.endswith("/chat/completions")

    def build_text_payload(
        self,
        provider: ResolvedProvider,
        model: str,
        *,
        system_text: str,
        turns: list[dict[str, Any]],
        json_schema: dict[str, Any] | None,
        gemini_schema: dict[str, Any] | None,
        effective_mode: str,
        thinking: str,
        temperature: float,
        max_tokens: int,
    ) -> dict[str, Any]:
        del gemini_schema
        chat_msgs: list[dict[str, Any]] = []
        if system_text:
            chat_msgs.append({"role": "system", "content": system_text})
        chat_msgs.extend(turns)
        payload: dict[str, Any] = {
            "model": model,
            "messages": chat_msgs,
            "max_tokens": max_tokens,
        }
        effort = openai_reasoning_effort(provider.preset, model, thinking)
        if effort is not None:
            payload["reasoning_effort"] = effort
        if effort is None or effort == "none":
            payload["temperature"] = temperature
        if effective_mode == "json_schema" and json_schema:
            name, strict, body_schema = _unwrap_json_schema(json_schema)
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": name,
                    "strict": strict,
                    "schema": body_schema,
                },
            }
        elif effective_mode == "json_object":
            payload["response_format"] = {"type": "json_object"}
        return payload

    def build_vision_payload(
        self,
        model: str,
        *,
        prompt: str,
        image_b64: str,
        mime_type: str,
        max_tokens: int,
        temperature: float,
    ) -> dict[str, Any]:
        data_uri = f"data:{mime_type};base64,{image_b64}"
        return {
            "model": model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "image_url", "image_url": {"url": data_uri}},
                        {"type": "text", "text": prompt},
                    ],
                }
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

    def build_audio_payload(
        self,
        model: str,
        *,
        prompt: str,
        audio_b64: str,
        mime_type: str,
    ) -> dict[str, Any]:
        raise NotImplementedError(f"Native audio invocation is not supported for protocol {self.protocol_id!r}")

    def extract_text(self, data: dict[str, Any]) -> str:
        choices = data.get("choices") or []
        if not choices:
            return ""
        msg = choices[0].get("message") or {}
        content = msg.get("content")
        if isinstance(content, str):
            return content.strip()
        if isinstance(content, list):
            chunks = [
                str(block.get("text", ""))
                for block in content
                if isinstance(block, dict)
                and block.get("text")
                and block.get("type") not in ("thinking", "reasoning", "thought", "redacted_thinking")
            ]
            return "".join(chunks).strip()
        return ""


class OpenAIResponsesAdapter:
    protocol_id = "openai_responses"
    default_chat_path = "/v1/responses"
    default_models_path = "/v1/models"
    default_auth_style = "bearer"
    supports_json_object = True
    supports_native_audio = False

    def prepare_chat_headers(self, headers: dict[str, str]) -> None:
        return None

    def is_full_chat_path(self, path_lower: str, _raw_path: str) -> bool:
        return path_lower.endswith("/responses")

    def build_text_payload(
        self,
        provider: ResolvedProvider,
        model: str,
        *,
        system_text: str,
        turns: list[dict[str, Any]],
        json_schema: dict[str, Any] | None,
        gemini_schema: dict[str, Any] | None,
        effective_mode: str,
        thinking: str,
        temperature: float,
        max_tokens: int,
    ) -> dict[str, Any]:
        del gemini_schema
        payload: dict[str, Any] = {
            "model": model,
            "input": turns,
            "max_output_tokens": max_tokens,
        }
        if system_text:
            payload["instructions"] = system_text
        effort = openai_reasoning_effort(provider.preset, model, thinking)
        if effort is not None:
            payload["reasoning"] = {"effort": effort}
        if effort is None or effort == "none":
            payload["temperature"] = temperature
        if effective_mode == "json_schema" and json_schema:
            name, strict, body_schema = _unwrap_json_schema(json_schema)
            payload["text"] = {
                "format": {
                    "type": "json_schema",
                    "name": name,
                    "strict": strict,
                    "schema": body_schema,
                }
            }
        elif effective_mode == "json_object":
            payload["text"] = {"format": {"type": "json_object"}}
        return payload

    def build_vision_payload(
        self,
        model: str,
        *,
        prompt: str,
        image_b64: str,
        mime_type: str,
        max_tokens: int,
        temperature: float,
    ) -> dict[str, Any]:
        data_uri = f"data:{mime_type};base64,{image_b64}"
        return {
            "model": model,
            "input": [
                {
                    "role": "user",
                    "content": [
                        {"type": "input_image", "image_url": data_uri},
                        {"type": "input_text", "text": prompt},
                    ],
                }
            ],
            "temperature": temperature,
            "max_output_tokens": max_tokens,
        }

    def build_audio_payload(
        self,
        model: str,
        *,
        prompt: str,
        audio_b64: str,
        mime_type: str,
    ) -> dict[str, Any]:
        raise NotImplementedError(f"Native audio invocation is not supported for protocol {self.protocol_id!r}")

    def extract_text(self, data: dict[str, Any]) -> str:
        output = data.get("output")
        if isinstance(output, list) and output:
            chunks: list[str] = []
            for item in output:
                if not isinstance(item, dict):
                    continue
                item_type = str(item.get("type") or "").lower()
                if item_type in ("reasoning", "thinking", "thought"):
                    continue
                if item_type in ("output_text", "text") and item.get("text"):
                    chunks.append(str(item["text"]))
                    continue
                for part in item.get("content") or []:
                    if not isinstance(part, dict):
                        continue
                    part_type = str(part.get("type") or "").lower()
                    if part.get("thought") or part_type in (
                        "reasoning",
                        "thinking",
                        "thought",
                        "summary_text",
                    ):
                        continue
                    if part_type in ("output_text", "text") and part.get("text"):
                        chunks.append(str(part["text"]))
            joined = "".join(chunks).strip()
            if joined:
                return joined
        out_text = data.get("output_text")
        if isinstance(out_text, str):
            return out_text.strip()
        return ""


class AnthropicMessagesAdapter:
    protocol_id = "anthropic_messages"
    default_chat_path = "/v1/messages"
    default_models_path = "/v1/models"
    default_auth_style = "x-api-key-anthropic"
    supports_json_object = False
    supports_native_audio = False

    def prepare_chat_headers(self, headers: dict[str, str]) -> None:
        headers.setdefault("anthropic-version", ANTHROPIC_VERSION)

    def is_full_chat_path(self, path_lower: str, _raw_path: str) -> bool:
        return path_lower.endswith("/messages")

    def build_text_payload(
        self,
        provider: ResolvedProvider,
        model: str,
        *,
        system_text: str,
        turns: list[dict[str, Any]],
        json_schema: dict[str, Any] | None,
        gemini_schema: dict[str, Any] | None,
        effective_mode: str,
        thinking: str,
        temperature: float,
        max_tokens: int,
    ) -> dict[str, Any]:
        del gemini_schema
        anth_msgs = [
            {
                "role": "assistant" if t["role"] in ("assistant", "model") else "user",
                "content": t["content"],
            }
            for t in turns
        ]
        thinking_ctrl = anthropic_thinking_control(provider.preset, model, thinking)
        effective_max_tokens = max_tokens
        thinking_active = False
        output_config: dict[str, Any] = {}

        if thinking_ctrl:
            t_obj = thinking_ctrl.get("thinking")
            if isinstance(t_obj, dict):
                t_type = t_obj.get("type")
                if t_type in ("enabled", "adaptive"):
                    thinking_active = True
                budget = t_obj.get("budget_tokens")
                if isinstance(budget, int) and effective_max_tokens <= budget:
                    effective_max_tokens = budget + max(max_tokens, 1024)
            oc_obj = thinking_ctrl.get("output_config")
            if isinstance(oc_obj, dict):
                output_config.update(oc_obj)

        payload: dict[str, Any] = {
            "model": model,
            "messages": anth_msgs,
            "max_tokens": effective_max_tokens,
        }
        if system_text:
            payload["system"] = system_text
        if not thinking_active:
            payload["temperature"] = temperature
        if thinking_ctrl and "thinking" in thinking_ctrl:
            payload["thinking"] = thinking_ctrl["thinking"]

        if effective_mode == "json_schema" and json_schema:
            _, _, body_schema = _unwrap_json_schema(json_schema)
            output_config["format"] = {
                "type": "json_schema",
                "schema": body_schema,
            }
        if output_config:
            payload["output_config"] = output_config
        return payload

    def build_vision_payload(
        self,
        model: str,
        *,
        prompt: str,
        image_b64: str,
        mime_type: str,
        max_tokens: int,
        temperature: float,
    ) -> dict[str, Any]:
        return {
            "model": model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": mime_type,
                                "data": image_b64,
                            },
                        },
                        {"type": "text", "text": prompt},
                    ],
                }
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

    def build_audio_payload(
        self,
        model: str,
        *,
        prompt: str,
        audio_b64: str,
        mime_type: str,
    ) -> dict[str, Any]:
        raise NotImplementedError(f"Native audio invocation is not supported for protocol {self.protocol_id!r}")

    def extract_text(self, data: dict[str, Any]) -> str:
        content = data.get("content") or []
        chunks = [
            str(block.get("text", ""))
            for block in content
            if isinstance(block, dict)
            and block.get("type") == "text"
            and block.get("text")
        ]
        return "".join(chunks).strip()


class GeminiAdapter:
    protocol_id = "gemini"
    default_chat_path = "/v1beta/models/{model}:generateContent"
    default_models_path = "/v1beta/models?pageSize=1000"
    default_auth_style = "x-goog-api-key"
    supports_json_object = True
    supports_native_audio = True

    def prepare_chat_headers(self, headers: dict[str, str]) -> None:
        return None

    def is_full_chat_path(self, _path_lower: str, raw_path: str) -> bool:
        return bool(_GEMINI_GENERATE_RE.search(raw_path))

    def build_text_payload(
        self,
        provider: ResolvedProvider,
        model: str,
        *,
        system_text: str,
        turns: list[dict[str, Any]],
        json_schema: dict[str, Any] | None,
        gemini_schema: dict[str, Any] | None,
        effective_mode: str,
        thinking: str,
        temperature: float,
        max_tokens: int,
    ) -> dict[str, Any]:
        del provider
        contents: list[dict[str, Any]] = []
        for t in turns:
            role = "model" if t["role"] in ("assistant", "model") else "user"
            content = t["content"]
            parts = content if isinstance(content, list) else [{"text": str(content)}]
            contents.append({"role": role, "parts": parts})

        gen_cfg: dict[str, Any] = {
            "temperature": temperature,
            "maxOutputTokens": max_tokens,
        }
        t_cfg = gemini_thinking_config(model, thinking)
        if t_cfg is not None:
            gen_cfg["thinkingConfig"] = t_cfg

        if effective_mode == "json_schema" and (gemini_schema or json_schema):
            gen_cfg["responseMimeType"] = "application/json"
            if gemini_schema is not None:
                gen_cfg["responseSchema"] = gemini_schema
            elif json_schema is not None:
                _, _, body_schema = _unwrap_json_schema(json_schema)
                gen_cfg["responseSchema"] = _sanitize_gemini_schema(body_schema)
        elif effective_mode == "json_object":
            gen_cfg["responseMimeType"] = "application/json"

        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": gen_cfg,
        }
        if system_text:
            payload["systemInstruction"] = {"parts": [{"text": system_text}]}
        return payload

    def build_vision_payload(
        self,
        model: str,
        *,
        prompt: str,
        image_b64: str,
        mime_type: str,
        max_tokens: int,
        temperature: float,
    ) -> dict[str, Any]:
        gen_cfg: dict[str, Any] = {
            "temperature": temperature,
            "maxOutputTokens": max_tokens,
        }
        t_cfg = gemini_thinking_config(model, "none")
        if t_cfg is not None:
            gen_cfg["thinkingConfig"] = t_cfg
        return {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"inlineData": {"mimeType": mime_type, "data": image_b64}},
                        {"text": prompt},
                    ],
                }
            ],
            "generationConfig": gen_cfg,
        }

    def build_audio_payload(
        self,
        model: str,
        *,
        prompt: str,
        audio_b64: str,
        mime_type: str,
    ) -> dict[str, Any]:
        gen_cfg: dict[str, Any] = {
            "temperature": 0.2,
            "maxOutputTokens": 4096,
        }
        t_cfg = gemini_thinking_config(model, "none")
        if t_cfg is not None:
            gen_cfg["thinkingConfig"] = t_cfg
        return {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"inlineData": {"mimeType": mime_type, "data": audio_b64}},
                        {"text": prompt},
                    ],
                }
            ],
            "generationConfig": gen_cfg,
        }

    def extract_text(self, data: dict[str, Any]) -> str:
        candidates = data.get("candidates") or []
        if not candidates:
            return ""
        parts = (candidates[0].get("content") or {}).get("parts") or []
        chunks = [
            str(part.get("text", ""))
            for part in parts
            if isinstance(part, dict) and part.get("text") and not part.get("thought")
        ]
        return "".join(chunks).strip()


PROTOCOL_ADAPTERS: dict[str, AIProtocolAdapter] = {
    "openai_chat": OpenAIChatAdapter(),
    "openai_responses": OpenAIResponsesAdapter(),
    "anthropic_messages": AnthropicMessagesAdapter(),
    "gemini": GeminiAdapter(),
}


def get_protocol_adapter(protocol: str) -> AIProtocolAdapter:
    """Lookup registered adapter for *protocol*."""
    adapter = PROTOCOL_ADAPTERS.get(protocol)
    if adapter is None:
        raise ValueError(f"Unsupported provider protocol: {protocol!r}")
    return adapter
