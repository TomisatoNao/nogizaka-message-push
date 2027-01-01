"""首次启动与配置未完成时的低噪声/无副作用回归测试。"""

from __future__ import annotations

import pytest
from pathlib import Path
import httpx

from src import app, health, logger


class _NoCallClient:
    """健康检查在首次运行不应调用任何外部推送探针。"""

    async def get(self, *_args, **_kwargs):
        raise AssertionError("首次运行未启用推送通道，不应发起 NapCat 探针请求")


@pytest.mark.asyncio
async def test_first_run_health_check_is_setup_state_without_errors(monkeypatch):
    """示例配置的默认状态不会把未配置账号/目标记录成 ERROR。"""
    monkeypatch.setattr("src.config.config.ENABLE_NAPCAT_QQ", False)
    monkeypatch.setattr("src.config.config.ENABLE_QQ_OFFICIAL_BOT", False)
    monkeypatch.setattr("src.config.config.ENABLE_TG_BOT", False)
    monkeypatch.setattr("src.config.config.MESSAGE_MONITOR_ENABLED", False)
    monkeypatch.setattr("src.config.config.MONITOR_LIST", [])
    monkeypatch.setattr("src.config.config.ACCOUNTS", {"preset": {}})
    monkeypatch.setattr("src.config.config.BLOG_MONITOR", {"enabled": False})
    monkeypatch.setattr("src.config.config.PLATFORMS", {})
    monkeypatch.setattr("src.config.config.QQ_BOT_API", "http://127.0.0.1:3000/send_group_msg")

    logs: list[tuple[str, dict]] = []
    monkeypatch.setattr(app, "log_all", lambda content, **kwargs: logs.append((str(content), kwargs)))
    health.initialize()

    result = await app._health_check(_NoCallClient())

    assert result is True
    assert not any(item.get("is_error") for _, item in logs)
    assert any("推送通道尚未启用" in text for text, _ in logs)
    assert any("Message 监控尚未启用" in text for text, _ in logs)
    startup = health.get_tracker().snapshot()["startup"]
    assert startup["state"] == "SETUP_REQUIRED"
    assert "尚未启用推送通道" in startup["reasons"]
    assert "尚未启用监控任务" in startup["reasons"]


@pytest.mark.asyncio
async def test_init_accounts_only_runs_for_referenced_monitors(monkeypatch):
    """账号池预设不应在 Message 未启用或未被监控项引用时触发刷新。"""
    monkeypatch.setattr("src.config.config.MESSAGE_MONITOR_ENABLED", False)
    monkeypatch.setattr("src.config.config.MONITOR_LIST", [])
    monkeypatch.setattr(app, "log_all", lambda *_args, **_kwargs: None)

    def should_not_read_token(*_args, **_kwargs):
        raise AssertionError("未启用 Message 时不应读取账号 Token")

    monkeypatch.setattr(app, "get_token_remaining_seconds", should_not_read_token)
    await app._init_accounts()


@pytest.mark.asyncio
async def test_incomplete_enabled_monitor_is_warning_not_error(monkeypatch):
    monkeypatch.setattr("src.config.config.ENABLE_NAPCAT_QQ", False)
    monkeypatch.setattr("src.config.config.ENABLE_QQ_OFFICIAL_BOT", False)
    monkeypatch.setattr("src.config.config.ENABLE_TG_BOT", False)
    monkeypatch.setattr("src.config.config.MESSAGE_MONITOR_ENABLED", True)
    monkeypatch.setattr("src.config.config.MONITOR_LIST", [{
        "account_id": "demo", "m_id": "1", "m_name": "测试成员",
        "target_groups": [], "tg_chat_id": "",
    }])
    monkeypatch.setattr("src.config.config.ACCOUNTS", {"demo": {"auth_method": "web"}})
    monkeypatch.setattr("src.config.config.BLOG_MONITOR", {"enabled": False})
    monkeypatch.setattr("src.config.config.PLATFORMS", {})
    monkeypatch.setattr("src.config.config.QQ_BOT_API", "http://127.0.0.1:3000/send_group_msg")

    import src.config.credentials as credentials
    monkeypatch.setattr(credentials, "ACCOUNT_CREDS", {})
    logs: list[tuple[str, dict]] = []
    monkeypatch.setattr(app, "log_all", lambda content, **kwargs: logs.append((str(content), kwargs)))
    health.initialize()

    result = await app._health_check(_NoCallClient())

    assert result is False
    assert not any(item.get("is_error") for _, item in logs)
    assert any(item.get("is_warning") and "凭证" in text for text, item in logs)
    assert health.get_tracker().snapshot()["startup"]["state"] == "SETUP_REQUIRED"


@pytest.mark.asyncio
async def test_enabled_channel_transport_failure_remains_error(monkeypatch):
    monkeypatch.setattr("src.config.config.ENABLE_NAPCAT_QQ", True)
    monkeypatch.setattr("src.config.config.ENABLE_QQ_OFFICIAL_BOT", False)
    monkeypatch.setattr("src.config.config.ENABLE_TG_BOT", False)
    monkeypatch.setattr("src.config.config.MESSAGE_MONITOR_ENABLED", False)
    monkeypatch.setattr("src.config.config.MONITOR_LIST", [])
    monkeypatch.setattr("src.config.config.BLOG_MONITOR", {"enabled": False})
    monkeypatch.setattr("src.config.config.PLATFORMS", {})
    monkeypatch.setattr("src.config.config.QQ_BOT_API", "http://127.0.0.1:3000/send_group_msg")

    class _FailingClient:
        async def get(self, *_args, **_kwargs):
            raise httpx.ConnectError("simulated NapCat outage")

    logs: list[tuple[str, dict]] = []
    monkeypatch.setattr(app, "log_all", lambda content, **kwargs: logs.append((str(content), kwargs)))
    health.initialize()

    result = await app._health_check(_FailingClient())

    assert result is False
    assert any(item.get("is_error") and "NapCat" in text for text, item in logs)
    assert health.get_tracker().snapshot()["startup"]["state"] == "DEGRADED"


@pytest.mark.asyncio
async def test_http_200_without_online_state_is_not_reported_as_healthy(monkeypatch):
    monkeypatch.setattr("src.config.config.ENABLE_NAPCAT_QQ", True)
    monkeypatch.setattr("src.config.config.ENABLE_QQ_OFFICIAL_BOT", False)
    monkeypatch.setattr("src.config.config.ENABLE_TG_BOT", False)
    monkeypatch.setattr("src.config.config.MESSAGE_MONITOR_ENABLED", False)
    monkeypatch.setattr("src.config.config.MONITOR_LIST", [])
    monkeypatch.setattr("src.config.config.BLOG_MONITOR", {"enabled": False})
    monkeypatch.setattr("src.config.config.PLATFORMS", {})
    monkeypatch.setattr("src.config.config.QQ_BOT_API", "http://127.0.0.1:3000/send_group_msg")

    class _UnknownClient:
        async def get(self, *_args, **_kwargs):
            return type("Response", (), {
                "status_code": 200,
                "text": "{}",
                "json": lambda self: {"status": "ok", "retcode": 0, "data": {}},
            })()

    logs: list[tuple[str, dict]] = []
    monkeypatch.setattr(app, "log_all", lambda content, **kwargs: logs.append((str(content), kwargs)))
    health.initialize()

    result = await app._health_check(_UnknownClient())

    assert result is False
    assert any(item.get("is_warning") and "状态未知" in text for text, item in logs)
    assert health.get_tracker().snapshot()["startup"]["state"] == "DEGRADED"


def test_warning_log_is_not_written_to_error_stream(monkeypatch, capsys):
    """WARN 应进入系统日志/实时日志，而不是错误日志文件。"""
    class _Sink:
        def __init__(self):
            self.warning_calls: list[str] = []
            self.error_calls: list[str] = []
            self.info_calls: list[str] = []

        def warning(self, value):
            self.warning_calls.append(value)

        def error(self, value):
            self.error_calls.append(value)

        def info(self, value):
            self.info_calls.append(value)

        def debug(self, _value):
            pass

    system_sink = _Sink()
    error_sink = _Sink()
    monkeypatch.setattr(logger, "system_logger", system_sink)
    monkeypatch.setattr(logger, "error_logger", error_sink)

    logger.log_all("等待凭证配置", is_warning=True)

    output = capsys.readouterr().out
    assert "[WARN ]" in output
    assert system_sink.warning_calls == ["等待凭证配置"]
    assert not error_sink.error_calls


def test_health_snapshot_exposes_startup_state():
    health.initialize()
    health.get_tracker().set_startup_state("READY")
    snapshot = health.get_tracker().snapshot()
    assert snapshot["startup"]["state"] == "READY"
    assert snapshot["startup"]["reasons"] == []
    assert snapshot["napcat_session"]["api_reachable"] is None
    assert snapshot["napcat_send"]["state"] == "unknown"


def test_status_page_exposes_startup_state():
    root = Path(__file__).resolve().parent.parent / "frontend" / "src"
    openapi_ts = (root / "core" / "api" / "openapi.generated.ts").read_text(encoding="utf-8")
    admin_view = (root / "skins" / "sakamichi" / "SakamichiAdminView.vue").read_text(encoding="utf-8")
    assert "startup_state" in openapi_ts
    assert "delivery_backlog" in admin_view


def test_status_page_exposes_separate_napcat_readiness_states():
    root = Path(__file__).resolve().parent.parent / "frontend" / "src"
    channels_mgr = (root / "components" / "shared" / "AdminChannelsManager.vue").read_text(encoding="utf-8")
    diag_panel = (root / "components" / "shared" / "AdminDeliveryDiagnosticsPanel.vue").read_text(encoding="utf-8")
    assert "napcat_send_timeout_seconds" in channels_mgr
    assert "diagSummary" in (root / "skins" / "sakamichi" / "SakamichiAdminView.vue").read_text(encoding="utf-8")
    assert "delivery" in diag_panel.lower()


def test_initial_admin_banner_is_emitted_once():
    banner = app._initial_admin_banner("admin", "test-password", 46047)

    assert banner.count("已为您自动创建初始管理员账号") == 1
    assert banner.count("=" * 70) == 2
    assert banner.count("初始密码: test-password") == 1
    assert banner.endswith("=" * 70 + "\n")


def test_health_probe_distinguishes_starting_from_ready():
    """验证 /api/health/status 在启动中返回 503 未就绪，自检通过后返回 200 已就绪。"""
    import json
    import urllib.error
    import urllib.request
    from src import webui

    health.initialize()
    health.get_tracker().set_startup_state("STARTING")

    # 启动带有 on_poll 回调的嵌入式 WebUI
    server = webui.start_webui(host="127.0.0.1", port=0, on_poll=lambda: None)
    assert server is not None
    base = f"http://127.0.0.1:{server.server_address[1]}"

    try:
        # 1. 状态为 STARTING 时，探针应返回 503 且 ready=False
        try:
            with urllib.request.urlopen(base + "/api/health/status", timeout=5) as resp:
                raise AssertionError(f"STARTING 状态应返回 503，实际返回 {resp.status}")
        except urllib.error.HTTPError as e:
            assert e.code == 503
            body = json.loads(e.read().decode("utf-8"))
            assert body["ok"] is False
            assert body["ready"] is False
            assert body["status"] == "starting"
            assert isinstance(body["version"], str) and body["version"]
            assert isinstance(body["git_sha"], str) and body["git_sha"]
            assert isinstance(body["build_time"], str) and body["build_time"]

        # 2. 状态为 DEGRADED 时，探针必须返回 503 且 ready=False，阻止部署脚本判定为就绪
        health.get_tracker().set_startup_state("DEGRADED", ["Telegram 连接超时"])
        try:
            with urllib.request.urlopen(base + "/api/health/status", timeout=5) as resp:
                raise AssertionError(f"DEGRADED 状态应返回 503，实际返回 {resp.status}")
        except urllib.error.HTTPError as e:
            assert e.code == 503
            body = json.loads(e.read().decode("utf-8"))
            assert body["ok"] is False
            assert body["ready"] is False
            assert body["status"] == "degraded"
            assert body["startup_state"] == "DEGRADED"
            assert "Telegram 连接超时" in body["reasons"]

        # 3. 状态转换为 READY 后，探针应返回 200 且 ready=True
        health.get_tracker().set_startup_state("READY")
        with urllib.request.urlopen(base + "/api/health/status", timeout=5) as resp:
            assert resp.status == 200
            body = json.loads(resp.read().decode("utf-8"))
            assert body["ok"] is True
            assert body["ready"] is True
            assert body["status"] == "healthy"

        # 4. 状态为 SETUP_REQUIRED 时（初次安装等待配置），探针返回 200 且 ready=True
        health.get_tracker().set_startup_state("SETUP_REQUIRED", ["等待配置"])
        with urllib.request.urlopen(base + "/api/health/status", timeout=5) as resp:
            assert resp.status == 200
            body = json.loads(resp.read().decode("utf-8"))
            assert body["ok"] is True
            assert body["ready"] is True
    finally:
        server.shutdown()


@pytest.mark.asyncio
async def test_startup_degraded_auto_recovers_to_ready_when_napcat_comes_online(monkeypatch):
    """启动时 NapCat 不可达进入 DEGRADED，后续会话恢复 online 时应自动回到 READY。"""
    monkeypatch.setattr("src.config.config.ENABLE_NAPCAT_QQ", True)
    monkeypatch.setattr("src.config.config.ENABLE_QQ_OFFICIAL_BOT", False)
    monkeypatch.setattr("src.config.config.ENABLE_TG_BOT", False)
    monkeypatch.setattr("src.config.config.MESSAGE_MONITOR_ENABLED", False)
    monkeypatch.setattr("src.config.config.MONITOR_LIST", [])
    monkeypatch.setattr("src.config.config.BLOG_MONITOR", {"enabled": True})
    monkeypatch.setattr("src.config.config.PLATFORMS", {})
    monkeypatch.setattr("src.config.config.QQ_BOT_API", "http://127.0.0.1:3000/send_group_msg")

    class _FailingClient:
        async def get(self, *_args, **_kwargs):
            raise httpx.ConnectError("simulated NapCat outage")

    logs: list[tuple[str, dict]] = []
    monkeypatch.setattr(app, "log_all", lambda content, **kwargs: logs.append((str(content), kwargs)))
    health.initialize()

    result = await app._health_check(_FailingClient())
    assert result is False
    tracker = health.get_tracker()
    assert tracker.snapshot()["startup"]["state"] == "DEGRADED"
    assert tracker.monitor_snapshot()["monitor_reason"] == "startup_degraded"

    # 非 online 状态不应触发恢复
    assert app._reconcile_napcat_startup_recovery("offline") is None
    assert tracker.snapshot()["startup"]["state"] == "DEGRADED"

    # NapCat 恢复 online 后应自动恢复为 READY 并清空降级原因
    recovered = app._reconcile_napcat_startup_recovery("online")
    assert recovered == "READY"
    startup = tracker.snapshot()["startup"]
    assert startup["state"] == "READY"
    assert startup["reasons"] == []
    assert tracker.monitor_snapshot()["monitor_reason"] != "startup_degraded"
    assert any("已自动恢复：READY" in text for text, _ in logs)


@pytest.mark.asyncio
async def test_startup_degraded_recovers_to_setup_required_when_setup_reasons_remain(monkeypatch):
    """启动时同时存在 NapCat 故障与未配置项，NapCat 上线后应回到 SETUP_REQUIRED 并保留提示。"""
    monkeypatch.setattr("src.config.config.ENABLE_NAPCAT_QQ", True)
    monkeypatch.setattr("src.config.config.ENABLE_QQ_OFFICIAL_BOT", False)
    monkeypatch.setattr("src.config.config.ENABLE_TG_BOT", False)
    monkeypatch.setattr("src.config.config.MESSAGE_MONITOR_ENABLED", False)
    monkeypatch.setattr("src.config.config.MONITOR_LIST", [])
    monkeypatch.setattr("src.config.config.BLOG_MONITOR", {"enabled": False})
    monkeypatch.setattr("src.config.config.PLATFORMS", {})
    monkeypatch.setattr("src.config.config.QQ_BOT_API", "http://127.0.0.1:3000/send_group_msg")

    class _FailingClient:
        async def get(self, *_args, **_kwargs):
            raise httpx.ConnectError("simulated NapCat outage")

    monkeypatch.setattr(app, "log_all", lambda *_args, **_kwargs: None)
    health.initialize()

    await app._health_check(_FailingClient())
    tracker = health.get_tracker()
    startup_before = tracker.snapshot()["startup"]
    assert startup_before["state"] == "DEGRADED"
    assert "NapCat 无法连接" in startup_before["reasons"]
    assert "尚未启用监控任务" in startup_before["reasons"]

    recovered = app._reconcile_napcat_startup_recovery("online")
    assert recovered == "SETUP_REQUIRED"
    startup_after = tracker.snapshot()["startup"]
    assert startup_after["state"] == "SETUP_REQUIRED"
    assert startup_after["reasons"] == ["尚未启用监控任务"]


def test_startup_degraded_stays_degraded_when_other_degraded_reasons_remain(monkeypatch):
    """存在其他启动降级项时，NapCat 恢复 online 仅移除 NapCat 项，保持 DEGRADED。"""
    monkeypatch.setattr(app, "log_all", lambda *_args, **_kwargs: None)
    health.initialize()
    tracker = health.get_tracker()
    tracker.set_startup_state(
        "DEGRADED",
        degraded_reasons=["NapCat 无法连接", "Telegram Bot 无法连接"],
        setup_reasons=[],
    )

    recovered = app._reconcile_napcat_startup_recovery("online")
    assert recovered is None
    startup = tracker.snapshot()["startup"]
    assert startup["state"] == "DEGRADED"
    assert startup["reasons"] == ["Telegram Bot 无法连接"]


def test_legacy_positional_set_startup_state_supports_clear_degraded_reasons():
    """兼容旧版位置参数 set_startup_state('DEGRADED', [...]) 调用并支持自动清除。"""
    health.initialize()
    tracker = health.get_tracker()
    tracker.set_startup_state("DEGRADED", ["NapCat 无法连接"])

    recovered = tracker.clear_startup_degraded_reasons(lambda r: r.startswith("NapCat"))
    assert recovered == "READY"
    startup = tracker.snapshot()["startup"]
    assert startup["state"] == "READY"
    assert startup["reasons"] == []
