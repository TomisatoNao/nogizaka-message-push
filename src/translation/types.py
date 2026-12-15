"""src/translation/types.py — 翻译核心共享无依赖数据模型与异常。"""

from __future__ import annotations

from dataclasses import dataclass, field

ANTHROPIC_VERSION = "2023-06-01"


@dataclass
class ResolvedProvider:
    id: str
    name: str
    preset: str
    protocol: str
    base_url: str
    models_endpoint: str = ""
    auth_mode: str = "api_key"
    api_key: str = ""
    api_key_env: str = ""
    use_proxy: str = "auto"
    extra_headers: dict[str, str] = field(default_factory=dict)
    chat_path: str = ""


class ProviderHTTPError(Exception):
    """Non-200 HTTP response raised by a provider call (body already secret-redacted)."""

    def __init__(
        self,
        status_code: int,
        body: str = "",
        provider_id: str = "",
        model: str = "",
    ) -> None:
        self.status_code = int(status_code)
        self.body = body
        self.provider_id = provider_id
        self.model = model
        detail = f"HTTP {self.status_code}"
        if provider_id or model:
            target = ":".join(part for part in (provider_id, model) if part)
            detail = f"{detail} ({target})"
        if body:
            snippet = body if len(body) <= 240 else body[:240] + "..."
            detail = f"{detail}: {snippet}"
        super().__init__(detail)
