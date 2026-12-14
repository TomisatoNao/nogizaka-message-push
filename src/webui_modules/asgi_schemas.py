"""src/webui_modules/asgi_schemas.py — 阶段 4B 高频 V2 API 的 Pydantic 契约模型。

说明：
  - 所有模型采用 ``ConfigDict(extra="allow")``，保证向下兼容任何动态扩展字段；
  - 路由处理器仍返回原 ``Response`` 对象，FastAPI 仅借由 ``response_model`` 导出
    权威 OpenAPI 3.1 Schema，供前端 ``openapi-typescript`` 自动生成 TypeScript 类型，
    零运行时行为漂移。
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class _FlexibleModel(BaseModel):
    model_config = ConfigDict(extra="allow")


class HealthStatusResponse(_FlexibleModel):
    ok: bool
    status: str
    startup_state: str | None = None
    ready: bool | None = None
    monitor_healthy: bool | None = None
    monitor_reason: str | None = None
    monitor: dict[str, Any] | None = None
    reasons: list[str] | None = None
    version: str | None = None
    git_sha: str | None = None
    build_time: str | None = None


class RouteDiagnosticsResponse(_FlexibleModel):
    ok: bool = True
    diagnostics: list[dict[str, Any]] = Field(default_factory=list)


class LogEntryItem(_FlexibleModel):
    seq: int | None = None
    ts: str | None = None
    level: str | None = None
    text: str | None = None
    module: str | None = None
    count: int | None = None


class LogStatsInfo(_FlexibleModel):
    total: int | None = None
    errors: int | None = None
    warnings: int | None = None
    issues: int | None = None


class LogsQueryResponse(_FlexibleModel):
    ok: bool = True
    source: str | None = None
    lines: list[str] | None = None
    entries: list[LogEntryItem] | None = None
    stats: LogStatsInfo | None = None
    next_seq: int | None = None
    has_more: bool | None = None


class DeliveryBacklogSnapshot(_FlexibleModel):
    routes: int = 0
    messages: int = 0
    members: int = 0
    suspended_routes: int = 0
    suspended_messages: int = 0
    suspended_members: int = 0
    available: bool | None = None


class TokenHealthItem(_FlexibleModel):
    status: str | None = None
    remaining: float | None = None
    message: str | None = None


class SocialMonitorSnapshot(_FlexibleModel):
    running: bool | None = None
    mode: str | None = None
    accounts: dict[str, Any] | None = None
    safety: dict[str, Any] | None = None
    ssr_health: dict[str, Any] | None = None


class TranslatorCooldownModelItem(_FlexibleModel):
    name: str
    remaining_seconds: int = 0
    reason: str = ""


class TranslatorCooldownSnapshot(_FlexibleModel):
    primary_key_cooling: bool = False
    primary_key_remaining_seconds: int = 0
    primary_key_reason: str = ""
    models: list[TranslatorCooldownModelItem] = Field(default_factory=list)


class StatusResponse(_FlexibleModel):
    ok: bool | None = None
    uptime: float | None = None
    now_epoch: float | None = None
    embedded: bool | None = None
    delivery_backlog: DeliveryBacklogSnapshot | None = None
    tokens: dict[str, TokenHealthItem] | None = None
    instagram_monitor: SocialMonitorSnapshot | None = None
    x_monitor: SocialMonitorSnapshot | None = None
    showroom_monitor: SocialMonitorSnapshot | None = None
    translator_cooldowns: TranslatorCooldownSnapshot | None = None
    channels: dict[str, Any] | None = None
    config_application: dict[str, Any] | None = None


class StorageSizeItem(_FlexibleModel):
    bytes: int = 0
    human: str = "0 B"


class StorageSummaryResponse(_FlexibleModel):
    ok: bool = True
    app_total: StorageSizeItem | None = None
    disk: dict[str, Any] | None = None
    breakdown: dict[str, Any] | None = None


class AuthUserInfo(_FlexibleModel):
    username: str
    role: str
    capabilities: list[str] | None = None


class AuthMeResponse(_FlexibleModel):
    ok: bool
    auth_enabled: bool | None = None
    archive_public: bool | None = None
    user: AuthUserInfo | None = None
    capabilities: list[str] | None = None
    refresh_available: bool | None = None


class ConfigGetResponse(_FlexibleModel):
    ok: bool
    revision: str | None = None
    config: dict[str, Any] | None = None
    cred_status: dict[str, Any] | None = None
    qq_bot_status: list[dict[str, Any]] | dict[str, Any] | None = None
    env_status: dict[str, Any] | None = None
    config_path: str | None = None
    can_restart: bool | None = None
    can_poll: bool | None = None
    can_test_push: bool | None = None


class ArchiveHomeResponse(_FlexibleModel):
    ok: bool | None = None
    stats: dict[str, Any] | None = None
    recent_messages: list[dict[str, Any]] | None = None
    recent_blogs: list[dict[str, Any]] | None = None
    members: list[dict[str, Any]] | None = None


class ArchiveTasksResponse(_FlexibleModel):
    ok: bool = True
    tasks: list[dict[str, Any]] = Field(default_factory=list)


class SecurityOverviewSummary(_FlexibleModel):
    pv: int = 0
    uv: int = 0
    blocked_count: int = 0
    rate_limited_count: int = 0
    error_4xx: int = 0
    error_5xx: int = 0
    bytes_sent: int = 0
    active_bans: int = 0
    active_rules: int = 0
    unique_regions: int = 0


class SecurityDailyTrendItem(_FlexibleModel):
    date_key: str
    pv: int = 0
    uv: int = 0
    blocked_count: int = 0
    rate_limited_count: int = 0
    error_4xx: int = 0
    error_5xx: int = 0
    bytes_sent: int = 0
    avg_latency_ms: float = 0.0


class SecurityHourlyTrendItem(_FlexibleModel):
    hour_key: str
    pv: int = 0
    unique_ips: int = 0
    blocked_count: int = 0
    error_4xx: int = 0
    error_5xx: int = 0
    avg_latency_ms: float = 0.0


class SecurityTrendData(_FlexibleModel):
    daily: list[SecurityDailyTrendItem] = Field(default_factory=list)
    hourly: list[SecurityHourlyTrendItem] = Field(default_factory=list)


class SecurityModuleStatItem(_FlexibleModel):
    module: str
    hits: int = 0
    unique_ips: int = 0


class SecurityMemberStatItem(_FlexibleModel):
    member_name: str
    hits: int = 0
    unique_ips: int = 0


class SecurityGeoStatItem(_FlexibleModel):
    geo_country: str = ""
    geo_province: str = ""
    geo_city: str = ""
    label: str = ""
    hits: int = 0
    unique_ips: int = 0


class SecuritySessionContext(_FlexibleModel):
    resolved_ip: str = ""
    peer_ip: str = ""


class SecurityFilterState(_FlexibleModel):
    scope: str = "all"
    exclude_private: bool = False


class SecurityActiveUserItem(_FlexibleModel):
    actor: str
    role: str = ""
    hits: int = 0
    last_seen: float = 0.0


class SecurityTopIpItem(_FlexibleModel):
    ip: str
    geo_label: str = ""
    hits: int = 0
    blocked_hits: int = 0
    last_seen: float = 0.0


class SecurityTopBlockedIpItem(_FlexibleModel):
    ip: str
    geo_label: str = ""
    hits: int = 0
    last_reason: str = ""
    last_seen: float = 0.0


class SecurityOverviewResponse(_FlexibleModel):
    ok: bool = True
    days: int = 7
    filters: SecurityFilterState | None = None
    data_source: str = "aggregated"
    session_context: SecuritySessionContext | None = None
    summary: SecurityOverviewSummary = Field(default_factory=SecurityOverviewSummary)
    trend: SecurityTrendData = Field(default_factory=SecurityTrendData)
    modules: list[SecurityModuleStatItem] = Field(default_factory=list)
    top_members: list[SecurityMemberStatItem] = Field(default_factory=list)
    geo_top: list[SecurityGeoStatItem] = Field(default_factory=list)
    active_users: list[SecurityActiveUserItem] = Field(default_factory=list)
    top_ips: list[SecurityTopIpItem] = Field(default_factory=list)
    top_blocked_ips: list[SecurityTopBlockedIpItem] = Field(default_factory=list)


class SecurityVisitorEventItem(_FlexibleModel):
    id: int
    ts: float
    ip: str
    geo_label: str = ""
    geo_country: str = ""
    geo_province: str = ""
    geo_city: str = ""
    geo_isp: str = ""
    actor: str = ""
    role: str = ""
    method: str
    path_group: str
    raw_path: str
    module: str
    member_name: str = ""
    status: int
    latency_ms: float = 0.0
    bytes_sent: int = 0
    ua_family: str = ""
    device_type: str = ""
    request_id: str = ""
    blocked_reason: str = ""


class SecurityVisitorsResponse(_FlexibleModel):
    ok: bool = True
    total: int = 0
    page: int = 1
    limit: int = 50
    session_context: SecuritySessionContext | None = None
    items: list[SecurityVisitorEventItem] = Field(default_factory=list)


class SecurityRuleItem(_FlexibleModel):
    id: int
    cidr_or_ip: str
    action: str
    note: str = ""
    created_by: str = ""
    created_at: float
    expires_at: float | None = None


class SecurityRulesResponse(_FlexibleModel):
    ok: bool = True
    rules: list[SecurityRuleItem] = Field(default_factory=list)


class SecurityAutoBanItem(_FlexibleModel):
    ip: str
    reason: str
    hit_count: int = 1
    banned_at: float
    expires_at: float
    last_path: str = ""
    sample_ua: str = ""


class SecurityBansResponse(_FlexibleModel):
    ok: bool = True
    bans: list[SecurityAutoBanItem] = Field(default_factory=list)


class SecurityIpDiagnosticResponse(_FlexibleModel):
    ok: bool = True
    peer_ip: str = ""
    peer_trusted: bool = False
    secret_configured: bool = False
    secret_matched: bool = False
    raw_headers: dict[str, str] = Field(default_factory=dict)
    resolved_ip: str = ""
    resolution_source: str = "peer"
    geo_label: str = ""
    warnings: list[str] = Field(default_factory=list)


__all__ = [
    "ArchiveHomeResponse",
    "ArchiveTasksResponse",
    "AuthMeResponse",
    "AuthUserInfo",
    "ConfigGetResponse",
    "DeliveryBacklogSnapshot",
    "HealthStatusResponse",
    "LogEntryItem",
    "LogStatsInfo",
    "LogsQueryResponse",
    "RouteDiagnosticsResponse",
    "SecurityActiveUserItem",
    "SecurityAutoBanItem",
    "SecurityBansResponse",
    "SecurityDailyTrendItem",
    "SecurityFilterState",
    "SecurityGeoStatItem",
    "SecurityHourlyTrendItem",
    "SecurityIpDiagnosticResponse",
    "SecurityMemberStatItem",
    "SecurityModuleStatItem",
    "SecurityOverviewResponse",
    "SecurityOverviewSummary",
    "SecurityRuleItem",
    "SecurityRulesResponse",
    "SecuritySessionContext",
    "SecurityTopBlockedIpItem",
    "SecurityTopIpItem",
    "SecurityTrendData",
    "SecurityVisitorEventItem",
    "SecurityVisitorsResponse",
    "SocialMonitorSnapshot",
    "StatusResponse",
    "StorageSizeItem",
    "StorageSummaryResponse",
    "TokenHealthItem",
    "TranslatorCooldownModelItem",
    "TranslatorCooldownSnapshot",
]
