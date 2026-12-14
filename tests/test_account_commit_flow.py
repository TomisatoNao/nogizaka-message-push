"""tests/test_account_commit_flow.py — 账号原子提交轮换与未保存账号 smart_parse group 提示测试。"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from fastapi.testclient import TestClient
import httpx
import json5
import pytest

from src import webui
import src.config.config as cfg
from src.webui_modules import asgi_app, config_service, system_handlers

ROOT = Path(__file__).resolve().parent.parent

BASE_CONFIG = {
    "channels": {"napcat": False, "tg": False, "qq_official": False},
    "web_admin": {"enabled": True, "host": "127.0.0.1", "port": 46046},
    "accounts": {"nogizaka_main": {"group": "nogizaka46", "auth": "web"}},
    "monitor": [],
}


def test_extract_touched_account_ids_matches_web_mobile_and_prefixed_keys() -> None:
    raw = {
        "accounts": {
            "nogi_main": {"group": "nogizaka46", "auth": "web"},
            "saku_mob": {"group": "sakurazaka46", "auth": "mobile"},
            "hinata_idle": {"group": "hinatazaka46", "auth": "web"},
        }
    }
    touched = [
        "NOGI_MAIN_TOKEN",
        "ACCOUNT_SAKU_MOB_REFRESH_TOKEN",
        "TG_BOT_MAIN_TOKEN",
        "AI_PROVIDER_OPENAI_API_KEY",
    ]
    assert config_service.extract_touched_account_ids(raw, touched) == ["nogi_main", "saku_mob"]


def test_config_commit_rotates_account_creds_for_new_and_existing_accounts(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "config.json"
    env_path = tmp_path / ".env"
    config_path.write_text(webui.serialize_config(BASE_CONFIG), encoding="utf-8")
    env_path.write_text("", encoding="utf-8")

    monkeypatch.setattr(webui, "CONFIG_PATH", config_path)
    monkeypatch.setattr(webui, "ENV_PATH", env_path)
    monkeypatch.setattr(webui, "SCHEMA_PATH", ROOT / "config" / "config.schema.json")
    monkeypatch.setattr(webui, "_enforce_host_check", True)
    monkeypatch.setattr(cfg, "AUTH_ENABLED", False)
    monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)
    monkeypatch.delenv("SAKU_NEW_TOKEN", raising=False)
    monkeypatch.delenv("SAKU_NEW_COOKIE", raising=False)
    monkeypatch.setattr(
        webui,
        "_trigger_reload_report",
        lambda: {"reloaded": True, "reload": {"config": "loaded", "components": "pending"}},
    )

    rotated: list[str] = []
    monkeypatch.setattr(webui, "_rotate_account_creds", lambda acc_id: rotated.append(acc_id))

    client = TestClient(asgi_app.create_fastapi_app(), base_url="http://127.0.0.1:46046")
    cfg_resp = client.get("/api/config")
    assert cfg_resp.status_code == 200
    revision = cfg_resp.json()["revision"]

    new_cfg = json.loads(json.dumps(BASE_CONFIG))
    new_cfg["accounts"]["saku_new"] = {"group": "sakurazaka46", "auth": "web"}

    commit_resp = client.put(
        "/api/config/commit",
        json={
            "config": new_cfg,
            "secret_updates": {
                "SAKU_NEW_TOKEN": "jwt.token.placeholder",
                "SAKU_NEW_COOKIE": "session=sess_new_123",
            },
            "expected_revision": revision,
        },
    )
    assert commit_resp.status_code == 200
    body = commit_resp.json()
    assert body["ok"] is True
    assert "SAKU_NEW_TOKEN" in body["updated"]
    assert "SAKU_NEW_COOKIE" in body["updated"]
    assert rotated == ["saku_new"]

    saved_cfg = json5.loads(config_path.read_text(encoding="utf-8"))
    assert saved_cfg["accounts"]["saku_new"] == {"group": "sakurazaka46", "auth": "web"}
    env_text = env_path.read_text(encoding="utf-8")
    assert "SAKU_NEW_TOKEN='jwt.token.placeholder'" in env_text
    assert "SAKU_NEW_COOKIE='session=sess_new_123'" in env_text


def test_smart_parse_uses_group_hint_for_unsaved_account(monkeypatch: pytest.MonkeyPatch) -> None:
    captured_calls: list[dict] = []

    class _FakeResponse:
        status_code = 200
        headers = httpx.Headers([("set-cookie", "session=sess_mock_abc; Path=/; HttpOnly")])

        def json(self) -> dict:
            return {"access_token": "eyJhbGciOiJIUzI1NiJ9.eyJleHAiOjE5MDAwMDAwMDB9.sig"}

    class _FakeAsyncClient:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def post(self, url: str, headers: dict, json: dict):
            captured_calls.append({"url": url, "headers": headers, "json": json})
            return _FakeResponse()

    monkeypatch.setattr(system_handlers.httpx, "AsyncClient", _FakeAsyncClient)

    raw_signin = 'curl "signin" --data-raw "{\\"token\\":\\"oauth_tok\\",\\"device_uuid\\":\\"00000000\\"}"'

    res_saku = asyncio.run(
        system_handlers.smart_parse_credentials_text(
            raw_signin,
            account="unsaved_saku",
            group="sakurazaka46",
        )
    )
    assert res_saku["token"] == "eyJhbGciOiJIUzI1NiJ9.eyJleHAiOjE5MDAwMDAwMDB9.sig"
    assert res_saku["cookie"] == "session=sess_mock_abc"
    assert captured_calls[-1]["url"] == "https://api.message.sakurazaka46.com/v2/signin"
    assert captured_calls[-1]["headers"]["origin"] == "https://message.sakurazaka46.com"

    res_yodel = asyncio.run(
        system_handlers.smart_parse_credentials_text(
            raw_signin,
            account="unsaved_yodel",
            group="yodel",
        )
    )
    assert res_yodel["token"] == "eyJhbGciOiJIUzI1NiJ9.eyJleHAiOjE5MDAwMDAwMDB9.sig"
    assert captured_calls[-1]["url"] == "https://api.service.yodel-app.com/v2/signin"
    assert captured_calls[-1]["headers"]["origin"] == "https://service.yodel-app.com"
