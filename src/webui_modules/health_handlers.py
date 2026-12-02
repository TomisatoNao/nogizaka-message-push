"""src/webui_modules/health_handlers.py — 健康、就绪与存活探针 HTTP 处理。"""

from __future__ import annotations

from typing import Any


def handle_health_probe(
    handler: Any,
    path: str,
    *,
    on_poll_cb: Any,
    runtime_metadata: dict[str, Any],
) -> None:
    """处理 ``/api/health``、``/api/health/status`` 与 ``/api/health/live`` 探针。"""
    is_live_probe = path == "/api/health/live"
    if on_poll_cb is None:
        # 独立运行/单测模式：没有嵌入式巡查回调时只证明 WebUI 本身可用。
        handler._send_json({
            "ok": True,
            "status": "healthy",
            "startup_state": "STANDALONE",
            "ready": True,
            "monitor_healthy": True,
            "monitor_reason": "standalone",
            **runtime_metadata,
        }, 200)
        return

    try:
        from src.health import get_tracker
        tracker_snapshot = get_tracker().snapshot()
        startup = tracker_snapshot.get("startup") or {}
        monitor = tracker_snapshot.get("monitor") or {}
        state = startup.get("state", "READY")
        monitor_healthy = bool(monitor.get("monitor_healthy", True))
        monitor_reason = str(monitor.get("monitor_reason", "unknown"))
    except Exception as exc:
        if is_live_probe:
            handler._send_json({
                "ok": False,
                "status": "unavailable",
                "startup_state": "UNKNOWN",
                "ready": False,
                "monitor_healthy": False,
                "monitor_reason": f"health_snapshot_error:{type(exc).__name__}",
                **runtime_metadata,
            }, 503)
        else:
            handler._send_json({
                "ok": True,
                "status": "healthy",
                "startup_state": "STANDALONE",
                "ready": True,
                "monitor_healthy": True,
                "monitor_reason": "snapshot_unavailable",
                **runtime_metadata,
            }, 200)
        return

    is_ready = state in ("READY", "SETUP_REQUIRED")
    reasons = list(startup.get("reasons", []))
    if is_live_probe:
        live_ok = is_ready and monitor_healthy
        live_reasons = reasons
        if not monitor_healthy:
            live_reasons.append(f"后台巡查不可用: {monitor_reason}")
        handler._send_json({
            "ok": live_ok,
            "status": "healthy" if live_ok else ("degraded" if is_ready else "starting"),
            "startup_state": state,
            "ready": is_ready,
            "monitor_healthy": monitor_healthy,
            "monitor_reason": monitor_reason,
            "monitor": monitor,
            "reasons": live_reasons,
            **runtime_metadata,
        }, 200 if live_ok else 503)
        return

    if state == "STARTING":
        handler._send_json({
            "ok": False,
            "status": "starting",
            "startup_state": "STARTING",
            "ready": False,
            "monitor_healthy": monitor_healthy,
            "monitor_reason": monitor_reason,
            "monitor": monitor,
            "reasons": reasons,
            **runtime_metadata,
        }, 503)
        return
    if state == "DEGRADED":
        handler._send_json({
            "ok": False,
            "status": "degraded",
            "startup_state": "DEGRADED",
            "ready": False,
            "monitor_healthy": monitor_healthy,
            "monitor_reason": monitor_reason,
            "monitor": monitor,
            "reasons": reasons,
            **runtime_metadata,
        }, 503)
        return
    handler._send_json({
        "ok": is_ready,
        "status": "healthy" if is_ready else "unknown",
        "startup_state": state,
        "ready": is_ready,
        "monitor_healthy": monitor_healthy,
        "monitor_reason": monitor_reason,
        "monitor": monitor,
        "reasons": reasons,
        **runtime_metadata,
    }, 200 if is_ready else 503)
