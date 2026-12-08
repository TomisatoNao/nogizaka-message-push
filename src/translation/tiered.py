"""Tiered thinking escalation (none -> low -> high) for structured translation calls."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
import json
from typing import TypeVar

from src.translation.layout import TranslationValidationError
from src.translation.protocols import ProviderHTTPError

T = TypeVar("T")

DEFAULT_THINKING_LEVELS: tuple[str, ...] = ("none", "low", "high")

_AUTH_OR_BILLING_MARKERS: tuple[str, ...] = (
    "api_key_invalid",
    "api key not valid",
    "invalid_api_key",
    "invalid api key",
    "authentication",
    "unauthorized",
    "permission_denied",
    "permission denied",
    "forbidden",
    "billing",
    "insufficient_quota",
    "insufficient quota",
    "insufficient_balance",
    "insufficient balance",
    "credit balance",
    "payment required",
    "account_deactivated",
    "account deactivated",
    "quota exceeded",
    "exceeded your current quota",
    "spending limit",
    "key_expired",
    "expired api key",
)

_THINKING_PARAM_400_MARKERS: tuple[str, ...] = (
    "thinkingbudget",
    "thinking_budget",
    "thinkingconfig",
    "thinking_config",
    "thinkinglevel",
    "thinking_level",
    "enable_thinking",
    "disable_thinking",
    "budget_tokens",
    "reasoning_effort",
    "reasoning.effort",
    "cannot be disabled",
    "thinking",
    "reasoning",
    "effort",
)


def is_auth_or_billing_error(status_code: int, body: str) -> bool:
    """Return True if an HTTP error indicates authentication, permission, or billing failure."""
    code = int(status_code)
    if 200 <= code < 300:
        return False
    if code in (401, 402, 403):
        return True
    low = (body or "").lower()
    return any(marker in low for marker in _AUTH_OR_BILLING_MARKERS)


def is_thinking_param_400(status_code: int, body: str) -> bool:
    """Return True if an HTTP 400 error rejects a thinking/reasoning parameter."""
    if int(status_code) != 400:
        return False
    if is_auth_or_billing_error(status_code, body):
        return False
    low = (body or "").lower()
    return any(marker in low for marker in _THINKING_PARAM_400_MARKERS)


async def execute_tiered(
    levels: Sequence[str],
    call_fn: Callable[[str], Awaitable[str]],
    parse_fn: Callable[[str], T],
    *,
    on_escalate: Callable[[str, str, Exception], None] | None = None,
) -> T:
    """Run *call_fn* and *parse_fn* across thinking *levels*, escalating only on safe triggers.

    Escalation triggers ONLY on:
      - ``TranslationValidationError`` or ``json.JSONDecodeError`` from ``parse_fn``
      - HTTP 400 thinking-parameter rejections (``ProviderHTTPError`` matching
        ``is_thinking_param_400`` and not ``is_auth_or_billing_error``)

    HTTP 401/403/429/5xx, auth/billing 400s, non-thinking 400s, and network/timeout
    exceptions stop immediately without escalating.
    """
    level_list = list(levels)
    if not level_list:
        raise ValueError("levels must be non-empty")

    for idx, level in enumerate(level_list):
        has_next = idx + 1 < len(level_list)
        next_level = level_list[idx + 1] if has_next else ""
        try:
            raw = await call_fn(level)
            return parse_fn(raw)
        except ProviderHTTPError as exc:
            if (
                has_next
                and not is_auth_or_billing_error(exc.status_code, exc.body)
                and is_thinking_param_400(exc.status_code, exc.body)
            ):
                if on_escalate is not None:
                    on_escalate(level, next_level, exc)
                continue
            raise
        except (TranslationValidationError, json.JSONDecodeError) as exc:
            if has_next:
                if on_escalate is not None:
                    on_escalate(level, next_level, exc)
                continue
            raise

    # Unreachable because the final iteration always returns or re-raises.
    raise RuntimeError("execute_tiered exited unexpectedly")
