"""tests/test_webui_ai_endpoints.py — Admin /api/ai/* management endpoints tests."""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import quote

from fastapi.testclient import TestClient
import pytest

from src import webui
import src.config.config as cfg
from src.translation.protocols import ProviderHTTPError, ResolvedProvider
from src.webui_modules import asgi_app, auth_handlers

_EXPECTED_PRESET_IDS = {
    "openai",
    "claude",
    "gemini",
    "deepseek",
    "glm",
    "qwen",
    "kimi",
    "grok",
    "minimax",
    "mimo",
    "hunyuan",
    "custom",
}


def _make_client(monkeypatch: pytest.MonkeyPatch, *, admin_token: str = "test-admin-secret") -> TestClient:
    monkeypatch.setattr(webui, "_enforce_host_check", False)
    monkeypatch.setattr(cfg, "AUTH_ENABLED", False)
    if admin_token:
        monkeypatch.setenv("WEB_ADMIN_TOKEN", admin_token)
    else:
        monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)
    app = asgi_app.create_fastapi_app()
    return TestClient(app, base_url="http://127.0.0.1:46046")


def test_ai_endpoints_require_admin_guard_401_and_403(monkeypatch: pytest.MonkeyPatch):
    client = _make_client(monkeypatch, admin_token="super-secret-admin")

    # 1. Anonymous requests with WEB_ADMIN_TOKEN configured -> 401 on all 3 endpoints
    assert client.get("/api/ai/presets").status_code == 401
    assert client.post("/api/ai/providers/models", json={"provider_id": "p1"}).status_code == 401
    assert client.post("/api/ai/providers/test", json={"provider_id": "p1"}).status_code == 401

    # 2. Wrong token -> 401
    bad_headers = {"X-Auth-Token": "wrong-token"}
    assert client.get("/api/ai/presets", headers=bad_headers).status_code == 401
    assert client.post("/api/ai/providers/models", json={"provider_id": "p1"}, headers=bad_headers).status_code == 401
    assert client.post("/api/ai/providers/test", json={"provider_id": "p1"}, headers=bad_headers).status_code == 401

    # 3. Non-admin authenticated user with AUTH_ENABLED -> 403 on all 3 endpoints
    monkeypatch.setattr(cfg, "AUTH_ENABLED", True)
    monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)
    monkeypatch.setattr(
        auth_handlers,
        "current_user",
        lambda _handler: {"username": "viewer1", "role": "viewer", "via": "session"},
    )
    assert client.get("/api/ai/presets").status_code == 403
    assert client.post("/api/ai/providers/models", json={"provider_id": "p1"}).status_code == 403
    assert client.post("/api/ai/providers/test", json={"provider_id": "p1"}).status_code == 403


def test_get_ai_presets_returns_all_11_official_plus_custom(monkeypatch: pytest.MonkeyPatch):
    client = _make_client(monkeypatch, admin_token="admin-tok")

    resp = client.get("/api/ai/presets", headers={"X-Auth-Token": "admin-tok"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    presets = data["presets"]
    assert isinstance(presets, list)
    ids = {item["id"] for item in presets}
    assert ids == _EXPECTED_PRESET_IDS
    assert len(presets) == 12

    by_id = {item["id"]: item for item in presets}
    assert by_id["openai"]["default_protocol"] == "openai_responses"
    assert by_id["claude"]["default_protocol"] == "anthropic_messages"
    assert by_id["gemini"]["supports_audio"] is True
    assert by_id["custom"]["default_base_url"] == ""


def test_post_ai_providers_models_saved_provider_and_overrides(monkeypatch: pytest.MonkeyPatch):
    from src.webui_modules import ai_handlers

    client = _make_client(monkeypatch, admin_token="admin-tok")
    headers = {"X-Auth-Token": "admin-tok"}

    saved_key = "sk-saved-env-secret-998877"
    monkeypatch.setenv("AI_PROVIDER_OPENAI_MAIN_API_KEY", saved_key)
    monkeypatch.setattr(
        webui,
        "_load_raw_config",
        lambda: {
            "ai_providers": [
                {
                    "id": "openai_main",
                    "name": "OpenAI Main",
                    "preset": "openai",
                    "protocol": "openai_responses",
                    "base_url": "https://api.openai.com",
                    "auth_mode": "api_key",
                    "api_key_env": "AI_PROVIDER_OPENAI_MAIN_API_KEY",
                    "use_proxy": "auto",
                    "extra_headers": {"X-Workspace": "sakamichi"},
                }
            ]
        },
    )

    captured: list[ResolvedProvider] = []

    async def _fake_fetch_models(provider: ResolvedProvider, **_kwargs: Any):
        captured.append(provider)
        return (
            [
                {"id": "gpt-5", "display_name": "GPT-5"},
                {"id": "gpt-4o", "display_name": "GPT-4o"},
            ],
            5,
        )

    monkeypatch.setattr(ai_handlers, "fetch_provider_models", _fake_fetch_models)

    # 1. Pure saved provider_id reads key from .env
    resp = client.post("/api/ai/providers/models", json={"provider_id": "openai_main"}, headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body == {
        "ok": True,
        "models": [
            {"id": "gpt-5", "display_name": "GPT-5"},
            {"id": "gpt-4o", "display_name": "GPT-4o"},
        ],
        "total_raw": 5,
    }
    assert saved_key not in resp.text
    assert captured[-1].id == "openai_main"
    assert captured[-1].api_key == saved_key
    assert captured[-1].base_url == "https://api.openai.com"

    # 2a. Editing saved provider with same-origin base_url path override + empty api_key keeps saved .env key
    resp2_same = client.post(
        "/api/ai/providers/models",
        json={
            "provider_id": "openai_main",
            "base_url": "https://api.openai.com/v1",
            "api_key": "",
        },
        headers=headers,
    )
    assert resp2_same.status_code == 200
    assert captured[-1].base_url == "https://api.openai.com/v1"
    assert captured[-1].api_key == saved_key

    # 2b. Cross-origin base_url override + empty api_key MUST be rejected (H-03: no .env key exfiltration)
    resp2 = client.post(
        "/api/ai/providers/models",
        json={
            "provider_id": "openai_main",
            "base_url": "https://relay.example.com/v1",
            "api_key": "",
        },
        headers=headers,
    )
    assert resp2.status_code == 400
    assert any("禁止复用已保存密钥" in e for e in resp2.json().get("errors", []))

    # 3. Editing saved provider with overridden unsaved api_key uses override key
    override_key = "sk-override-unsaved-112233"
    resp3 = client.post(
        "/api/ai/providers/models",
        json={
            "provider_id": "openai_main",
            "api_key": override_key,
        },
        headers=headers,
    )
    assert resp3.status_code == 200
    assert captured[-1].api_key == override_key
    assert override_key not in resp3.text


def test_post_ai_providers_models_unsaved_forms_and_local_keyless(monkeypatch: pytest.MonkeyPatch):
    from src.webui_modules import ai_handlers

    client = _make_client(monkeypatch, admin_token="admin-tok")
    headers = {"X-Auth-Token": "admin-tok"}
    monkeypatch.setattr(webui, "_load_raw_config", lambda: {})

    captured: list[ResolvedProvider] = []

    async def _fake_fetch_models(provider: ResolvedProvider, **_kwargs: Any):
        captured.append(provider)
        return ([{"id": "qwen3:8b", "display_name": "qwen3:8b"}], 1)

    monkeypatch.setattr(ai_handlers, "fetch_provider_models", _fake_fetch_models)

    # 1. Local custom keyless Ollama (loopback http:// allowed)
    resp_local = client.post(
        "/api/ai/providers/models",
        json={
            "preset": "custom",
            "protocol": "openai_chat",
            "base_url": "http://127.0.0.1:11434/v1",
            "models_endpoint": "/v1/models",
            "auth_mode": "none",
            "use_proxy": "false",
            "extra_headers": {"X-Client": "nogi-webui"},
        },
        headers=headers,
    )
    assert resp_local.status_code == 200
    assert resp_local.json()["ok"] is True
    assert resp_local.json()["total_raw"] == 1
    assert captured[-1].preset == "custom"
    assert captured[-1].auth_mode == "none"
    assert captured[-1].api_key == ""
    assert captured[-1].base_url == "http://127.0.0.1:11434/v1"
    assert captured[-1].extra_headers == {"X-Client": "nogi-webui"}

    # 2. Docker/LAN hostname http://ollama:11434/v1 allowed
    resp_docker = client.post(
        "/api/ai/providers/models",
        json={
            "preset": "custom",
            "protocol": "openai_chat",
            "base_url": "http://ollama:11434/v1",
            "auth_mode": "none",
        },
        headers=headers,
    )
    assert resp_docker.status_code == 200
    assert captured[-1].base_url == "http://ollama:11434/v1"


@pytest.mark.parametrize(
    "payload",
    [
        # Invalid URL scheme
        {
            "preset": "custom",
            "protocol": "openai_chat",
            "base_url": "ftp://127.0.0.1:11434/v1",
            "auth_mode": "none",
        },
        # Embedded user:pass@ credentials in base_url
        {
            "preset": "custom",
            "protocol": "openai_chat",
            "base_url": "https://admin:secret@relay.example.com/v1",
            "auth_mode": "none",
        },
        # Cloud preset with auth_mode="none" forbidden
        {
            "preset": "openai",
            "protocol": "openai_responses",
            "base_url": "https://api.openai.com",
            "auth_mode": "none",
        },
        # Auth header in extra_headers forbidden
        {
            "preset": "custom",
            "protocol": "openai_chat",
            "base_url": "http://127.0.0.1:11434/v1",
            "auth_mode": "none",
            "extra_headers": {"Authorization": "Bearer leaked"},
        },
        # x-api-key in extra_headers forbidden
        {
            "preset": "custom",
            "protocol": "anthropic_messages",
            "base_url": "http://127.0.0.1:8080",
            "auth_mode": "none",
            "extra_headers": {"X-Api-Key": "leaked"},
        },
        # Missing api_key when auth_mode="api_key"
        {
            "preset": "openai",
            "protocol": "openai_responses",
            "base_url": "https://api.openai.com",
            "auth_mode": "api_key",
        },
        # Invalid models_endpoint scheme
        {
            "preset": "custom",
            "protocol": "openai_chat",
            "base_url": "http://127.0.0.1:11434/v1",
            "models_endpoint": "file:///etc/passwd",
            "auth_mode": "none",
        },
        # Unknown saved provider_id with no unsaved fields
        {
            "provider_id": "nonexistent_provider",
        },
    ],
)
def test_post_ai_providers_models_rejects_invalid_payloads_with_400(
    monkeypatch: pytest.MonkeyPatch,
    payload: dict[str, Any],
):
    client = _make_client(monkeypatch, admin_token="admin-tok")
    monkeypatch.setattr(webui, "_load_raw_config", lambda: {"ai_providers": []})

    resp = client.post(
        "/api/ai/providers/models",
        json=payload,
        headers={"X-Auth-Token": "admin-tok"},
    )
    assert resp.status_code == 400
    data = resp.json()
    assert data["ok"] is False
    assert isinstance(data.get("errors"), list) and data["errors"]


def test_post_ai_providers_models_502_redacts_unsaved_api_key(monkeypatch: pytest.MonkeyPatch):
    from src.webui_modules import ai_handlers

    client = _make_client(monkeypatch, admin_token="admin-tok")
    monkeypatch.setattr(webui, "_load_raw_config", lambda: {})
    secret_key = "sk-models-leak-test-abc123456"

    async def _failing_fetch(_provider: ResolvedProvider, **_kwargs: Any):
        raise ProviderHTTPError(
            401,
            f"invalid key {secret_key} and encoded {quote(secret_key, safe='')}",
            provider_id="unsaved",
        )

    monkeypatch.setattr(ai_handlers, "fetch_provider_models", _failing_fetch)

    resp = client.post(
        "/api/ai/providers/models",
        json={
            "preset": "openai",
            "protocol": "openai_responses",
            "base_url": "https://api.openai.com",
            "auth_mode": "api_key",
            "api_key": secret_key,
        },
        headers={"X-Auth-Token": "admin-tok"},
    )
    assert resp.status_code == 502
    data = resp.json()
    assert data["ok"] is False
    assert secret_key not in resp.text
    assert quote(secret_key, safe="") not in resp.text
    assert "[REDACTED]" in json.dumps(data, ensure_ascii=False)


def test_post_ai_providers_test_success_and_strict_api_key_redaction(monkeypatch: pytest.MonkeyPatch):
    from src.webui_modules import ai_handlers

    client = _make_client(monkeypatch, admin_token="admin-tok")
    headers = {"X-Auth-Token": "admin-tok"}
    monkeypatch.setattr(webui, "_load_raw_config", lambda: {})

    # 1. Successful probe returns latency + model + status
    async def _ok_probe(provider: ResolvedProvider, *, model: str = "", **_kwargs: Any):
        assert provider.preset == "deepseek"
        assert model == "deepseek-chat"
        return {
            "ok": True,
            "latency_ms": 142,
            "model": model,
            "message": "连接成功: OK",
            "error_code": "",
        }

    monkeypatch.setattr(ai_handlers, "test_provider_connection", _ok_probe)

    resp_ok = client.post(
        "/api/ai/providers/test",
        json={
            "preset": "deepseek",
            "protocol": "anthropic_messages",
            "base_url": "https://api.deepseek.com",
            "auth_mode": "api_key",
            "api_key": "sk-deepseek-valid-999",
            "model": "deepseek-chat",
        },
        headers=headers,
    )
    assert resp_ok.status_code == 200
    assert resp_ok.json() == {
        "ok": True,
        "latency_ms": 142,
        "model": "deepseek-chat",
        "message": "连接成功: OK",
        "error_code": "",
    }
    assert "sk-deepseek-valid-999" not in resp_ok.text

    # 2. Failed probe strictly strips unsaved api_key (even if probe echoes it back)
    leaked_key = "sk-unsaved-secret-xyz987654"

    async def _leaky_probe(_provider: ResolvedProvider, *, model: str = "", **_kwargs: Any):
        return {
            "ok": False,
            "latency_ms": 88,
            "model": model,
            "message": f"HTTP 401: Unauthorized key={leaked_key} url_key={quote(leaked_key, safe='')}",
            "error_code": f"http_401_{leaked_key}",
        }

    monkeypatch.setattr(ai_handlers, "test_provider_connection", _leaky_probe)

    resp_fail = client.post(
        "/api/ai/providers/test",
        json={
            "preset": "openai",
            "protocol": "openai_responses",
            "base_url": "https://api.openai.com",
            "auth_mode": "api_key",
            "api_key": leaked_key,
            "model": "gpt-5",
        },
        headers=headers,
    )
    assert resp_fail.status_code == 200
    fail_data = resp_fail.json()
    assert fail_data["ok"] is False
    assert fail_data["latency_ms"] == 88
    assert fail_data["model"] == "gpt-5"
    assert leaked_key not in resp_fail.text
    assert quote(leaked_key, safe="") not in resp_fail.text
    assert "[REDACTED]" in fail_data["message"]
    assert leaked_key not in fail_data["error_code"]

    # 3. Invalid config on /api/ai/providers/test returns 400 and never echoes api_key
    resp_bad = client.post(
        "/api/ai/providers/test",
        json={
            "preset": "openai",
            "protocol": "openai_responses",
            "base_url": "https://user:pass@api.openai.com",
            "auth_mode": "api_key",
            "api_key": leaked_key,
        },
        headers=headers,
    )
    assert resp_bad.status_code == 400
    bad_data = resp_bad.json()
    assert bad_data["ok"] is False
    assert leaked_key not in resp_bad.text
    assert bad_data["error_code"] == "invalid_config"


def test_post_ai_providers_test_saved_provider_redacts_env_key_and_exception(
    monkeypatch: pytest.MonkeyPatch,
):
    from src.webui_modules import ai_handlers

    client = _make_client(monkeypatch, admin_token="admin-tok")
    headers = {"X-Auth-Token": "admin-tok"}

    env_secret = "sk-env-provider-secret-554433"
    monkeypatch.setenv("AI_PROVIDER_CLAUDE_MAIN_API_KEY", env_secret)
    monkeypatch.setattr(
        webui,
        "_load_raw_config",
        lambda: {
            "ai_providers": [
                {
                    "id": "claude_main",
                    "name": "Claude Main",
                    "preset": "claude",
                    "protocol": "anthropic_messages",
                    "base_url": "https://api.anthropic.com",
                    "auth_mode": "api_key",
                    "api_key_env": "AI_PROVIDER_CLAUDE_MAIN_API_KEY",
                    "enabled": False,
                }
            ]
        },
    )

    async def _raising_probe(_provider: ResolvedProvider, *, model: str = "", **_kwargs: Any):
        raise RuntimeError(f"upstream failed using key={env_secret} for model={model}")

    monkeypatch.setattr(ai_handlers, "test_provider_connection", _raising_probe)

    resp = client.post(
        "/api/ai/providers/test",
        json={"provider_id": "claude_main", "model": "claude-sonnet-4-6"},
        headers=headers,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is False
    assert data["model"] == "claude-sonnet-4-6"
    assert env_secret not in resp.text
    assert "[REDACTED]" in data["message"]
    assert isinstance(data["latency_ms"], int) and data["latency_ms"] >= 0
    assert data["error_code"] != ""


def test_ai_endpoints_present_in_openapi_schema(monkeypatch: pytest.MonkeyPatch):
    client = _make_client(monkeypatch, admin_token="admin-tok")
    assert client.get("/api/openapi.json").status_code == 401
    resp = client.get("/api/openapi.json", headers={"X-Auth-Token": "admin-tok"})
    assert resp.status_code == 200
    paths = resp.json().get("paths", {})
    assert "/api/ai/presets" in paths and "get" in paths["/api/ai/presets"]
    assert "/api/ai/providers/models" in paths and "post" in paths["/api/ai/providers/models"]
    assert "/api/ai/providers/test" in paths and "post" in paths["/api/ai/providers/test"]


def test_legacy_webui_handler_ai_endpoints_parity(monkeypatch: pytest.MonkeyPatch):
    import threading
    import httpx
    from src.webui_modules import ai_handlers

    monkeypatch.setattr(webui, "_enforce_host_check", False)
    monkeypatch.setattr(cfg, "AUTH_ENABLED", False)
    monkeypatch.setenv("WEB_ADMIN_TOKEN", "legacy-admin-secret")
    monkeypatch.setattr(webui, "_load_raw_config", lambda: {"ai_providers": []})

    async def _fake_fetch_models(provider: ResolvedProvider, **_kwargs: Any):
        return ([{"id": "gpt-5", "display_name": "GPT-5"}], 3)

    leaked_secret = "sk-legacy-probe-secret+123/abc"

    async def _fake_test_conn(provider: ResolvedProvider, *, model: str = "", **_kwargs: Any):
        return {
            "ok": False,
            "latency_ms": 55,
            "model": model,
            "message": f"HTTP 401: bad key={leaked_secret} encoded={quote(leaked_secret, safe='')}",
            "error_code": "http_401",
        }

    monkeypatch.setattr(ai_handlers, "fetch_provider_models", _fake_fetch_models)
    monkeypatch.setattr(ai_handlers, "test_provider_connection", _fake_test_conn)

    server = webui._ThreadingHTTPServer(("127.0.0.1", 0), webui._Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{port}"
    headers = {"X-Auth-Token": "legacy-admin-secret", "Origin": base_url}

    try:
        with httpx.Client(base_url=base_url, timeout=10.0) as client:
            # 1. Admin auth rejection (401) without token
            assert client.get("/api/ai/presets").status_code == 401
            assert client.post("/api/ai/providers/models", json={"provider_id": "p1"}, headers={"Origin": base_url}).status_code == 401
            assert client.post("/api/ai/providers/test", json={"provider_id": "p1"}, headers={"Origin": base_url}).status_code == 401

            # 2. GET /api/ai/presets -> 200 with all 12 presets
            r_presets = client.get("/api/ai/presets", headers=headers)
            assert r_presets.status_code == 200
            presets_data = r_presets.json()
            assert presets_data["ok"] is True
            assert {item["id"] for item in presets_data["presets"]} == _EXPECTED_PRESET_IDS

            # 3. POST /api/ai/providers/models -> 200
            r_models = client.post(
                "/api/ai/providers/models",
                json={
                    "preset": "custom",
                    "protocol": "openai_chat",
                    "base_url": "http://127.0.0.1:11434/v1",
                    "auth_mode": "none",
                },
                headers=headers,
            )
            assert r_models.status_code == 200
            assert r_models.json() == {
                "ok": True,
                "models": [{"id": "gpt-5", "display_name": "GPT-5"}],
                "total_raw": 3,
            }

            # 4. POST /api/ai/providers/test -> 200 with strict secret redaction
            r_test = client.post(
                "/api/ai/providers/test",
                json={
                    "preset": "openai",
                    "protocol": "openai_responses",
                    "base_url": "https://api.openai.com",
                    "auth_mode": "api_key",
                    "api_key": f"  {leaked_secret}  ",
                    "model": "gpt-5",
                },
                headers=headers,
            )
            assert r_test.status_code == 200
            test_data = r_test.json()
            assert test_data["ok"] is False
            assert test_data["latency_ms"] == 55
            assert test_data["model"] == "gpt-5"
            assert leaked_secret not in r_test.text
            assert quote(leaked_secret, safe="") not in r_test.text
            assert "[REDACTED]" in test_data["message"]

            # 5. Non-dict JSON body -> 400
            r_list = client.post("/api/ai/providers/models", json=["bad"], headers=headers)
            assert r_list.status_code == 400
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)


