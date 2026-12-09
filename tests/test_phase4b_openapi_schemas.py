"""Phase 4B 契约测试：验证 Pydantic response_model、OpenAPI Schema 与生成 TS 契约一致性。"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from src import webui
import src.config.config as cfg
from src.webui_modules import asgi_app
from src.webui_modules.asgi_schemas import (
    ArchiveHomeResponse,
    ArchiveTasksResponse,
    AuthMeResponse,
    ConfigGetResponse,
    HealthStatusResponse,
    LogsQueryResponse,
    RouteDiagnosticsResponse,
    StatusResponse,
    StorageSummaryResponse,
)

ROOT = Path(__file__).resolve().parents[1]


def test_phase4b_openapi_exports_all_core_pydantic_schemas():
    app = asgi_app.create_fastapi_app()
    schema = app.openapi()
    schemas = schema.get("components", {}).get("schemas", {})

    required = {
        "HealthStatusResponse",
        "RouteDiagnosticsResponse",
        "LogsQueryResponse",
        "StatusResponse",
        "StorageSummaryResponse",
        "AuthMeResponse",
        "AuthUserInfo",
        "ConfigGetResponse",
        "ArchiveHomeResponse",
        "ArchiveTasksResponse",
    }
    missing = required - set(schemas.keys())
    assert not missing, f"Missing OpenAPI component schemas: {missing}"


def test_phase4b_runtime_responses_validate_against_pydantic_models(monkeypatch):
    monkeypatch.setattr(webui, "_on_poll_cb", None)
    monkeypatch.setattr(webui, "_enforce_host_check", True)
    monkeypatch.setattr(cfg, "AUTH_ENABLED", False)
    monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)

    app = asgi_app.create_fastapi_app()
    with TestClient(app, base_url="http://127.0.0.1:46046") as client:
        HealthStatusResponse.model_validate(client.get("/api/health/status").json())
        RouteDiagnosticsResponse.model_validate(client.get("/api/route-diagnostics").json())
        LogsQueryResponse.model_validate(client.get("/api/logs?source=issues").json())
        StatusResponse.model_validate(client.get("/api/status").json())
        AuthMeResponse.model_validate(client.get("/api/auth/me").json())
        ConfigGetResponse.model_validate(client.get("/api/config").json())
        ArchiveHomeResponse.model_validate(client.get("/api/archive/home").json())
        ArchiveTasksResponse.model_validate(client.get("/api/archive/tasks").json())
        StorageSummaryResponse.model_validate(
            {
                "ok": True,
                "app_total": {"bytes": 1024, "human": "1.0 KB"},
                "disk": {"free": 100},
                "breakdown": {},
            }
        )


def test_phase4b_generated_frontend_openapi_types_stay_in_sync():
    ts_path = ROOT / "frontend" / "src" / "core" / "api" / "openapi.generated.ts"
    assert ts_path.is_file(), "frontend/src/core/api/openapi.generated.ts must exist"
    content = ts_path.read_text(encoding="utf-8")
    for schema_name in (
        "HealthStatusResponse:",
        "RouteDiagnosticsResponse:",
        "LogsQueryResponse:",
        "StatusResponse:",
        "StorageSummaryResponse:",
        "AuthMeResponse:",
        "ConfigGetResponse:",
        "ArchiveHomeResponse:",
        "ArchiveTasksResponse:",
    ):
        assert schema_name in content, f"openapi.generated.ts missing {schema_name}; run npm run gen:api"
