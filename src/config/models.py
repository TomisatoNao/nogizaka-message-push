"""src/config/models.py — 不可变强类型领域配置快照（AppConfig 及 7 个子配置）。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from types import MappingProxyType
from typing import Any

from src.config.loader import _DEFAULTS, _VAR_TO_KEY


def _deep_freeze(obj: Any) -> Any:
    """递归将 dict 转换为只读 MappingProxyType，list 转换为 tuple，set 转换为 frozenset。"""
    if isinstance(obj, dict):
        return MappingProxyType({k: _deep_freeze(v) for k, v in obj.items()})
    if isinstance(obj, Mapping):
        return MappingProxyType({k: _deep_freeze(v) for k, v in obj.items()})
    if isinstance(obj, (list, tuple)):
        return tuple(_deep_freeze(v) for v in obj)
    if isinstance(obj, (set, frozenset)):
        return frozenset(_deep_freeze(v) for v in obj)
    return obj


def thaw_value(obj: Any) -> Any:
    """递归将只读配置容器（MappingProxyType / tuple / frozenset）还原为普通 dict / list，供 JSON 序列化或旧接口使用。"""
    if isinstance(obj, Mapping):
        return {k: thaw_value(v) for k, v in obj.items()}
    if isinstance(obj, (tuple, list)):
        return [thaw_value(v) for v in obj]
    if isinstance(obj, frozenset):
        return [thaw_value(v) for v in sorted(obj, key=str)]
    return obj


def _as_bool(raw: Mapping[str, Any], key: str, default: bool = False) -> bool:
    val = raw.get(key, default)
    return default if val is None else bool(val)


def _as_int(raw: Mapping[str, Any], key: str, default: int = 0) -> int:
    val = raw.get(key, default)
    if val is None:
        return default
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _as_float(raw: Mapping[str, Any], key: str, default: float = 0.0) -> float:
    val = raw.get(key, default)
    if val is None:
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _as_str(raw: Mapping[str, Any], key: str, default: str = "") -> str:
    val = raw.get(key, default)
    return default if val is None else str(val)


def _as_mapping(raw: Mapping[str, Any], key: str) -> Mapping[str, Any]:
    val = raw.get(key)
    if isinstance(val, Mapping):
        return _deep_freeze(val)
    return MappingProxyType({})


def _as_tuple(raw: Mapping[str, Any], key: str, default: tuple[Any, ...] = ()) -> tuple[Any, ...]:
    val = raw.get(key)
    if val is None:
        return _deep_freeze(default)
    if isinstance(val, (list, tuple)):
        return _deep_freeze(val)
    if isinstance(val, (set, frozenset)):
        return tuple(_deep_freeze(v) for v in val)
    return _deep_freeze(default)


def _as_frozenset(raw: Mapping[str, Any], key: str, default: tuple[str, ...] = ()) -> frozenset[str]:
    val = raw.get(key)
    if val is None:
        return frozenset(default)
    if isinstance(val, (set, frozenset, list, tuple)):
        return frozenset(str(item) for item in val)
    return frozenset(default)


@dataclass(frozen=True)
class CycleSnapshot:
    """本轮巡查周期的配置隔离只读快照。"""

    monitor_list: tuple[Mapping[str, Any], ...]
    accounts: Mapping[str, Mapping[str, Any]]
    backtrack_hours: int
    skip_publish_types: tuple[str, ...]
    day_interval: tuple[int, int]
    night_interval: tuple[int, int]
    day_start_hour: int
    night_start_hour: int
    sleep_start_hour: int
    sleep_end_hour: int
    message_monitor_enabled: bool


@dataclass(frozen=True)
class MonitorConfig:
    accounts: Mapping[str, Mapping[str, Any]] = field(default_factory=lambda: MappingProxyType({}))
    monitor_list: tuple[Mapping[str, Any], ...] = ()
    message_monitor_enabled: bool = False
    skip_publish_types: frozenset[str] = frozenset({"birthday"})
    media_type_map: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    day_start_hour: int = 7
    night_start_hour: int = 0
    sleep_start_hour: int = 2
    sleep_end_hour: int = 7
    monitor_schedule: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))
    day_interval: tuple[int, int] = (120, 180)
    night_interval: tuple[int, int] = (1500, 1800)
    backtrack_hours: int = 24
    member_fetch_timeout_seconds: float = 60.0
    token_refresh_timeout_seconds: float = 30.0
    message_cycle_timeout_seconds: float = 900.0
    monitor_stale_seconds: float = 1800.0
    monitor_startup_grace_seconds: float = 300.0
    token_refresh_concurrency: int = 2
    token_refresh_network_cooldown_seconds: float = 90.0
    token_refresh_max_cooldown_seconds: float = 600.0
    token_refresh_before_seconds: int = 300
    blog_monitor: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))
    blog_records: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))
    blog_card_mode: str = "card_and_images"
    daily_summary_enabled: bool = False
    daily_summary_hour: int = 23

    def to_cycle_snapshot(self) -> CycleSnapshot:
        """导出巡查主循环只读周期快照。"""
        d_iv = (int(self.day_interval[0]), int(self.day_interval[1])) if len(self.day_interval) >= 2 else (120, 180)
        n_iv = (
            (int(self.night_interval[0]), int(self.night_interval[1]))
            if len(self.night_interval) >= 2
            else (1500, 1800)
        )
        return CycleSnapshot(
            monitor_list=self.monitor_list,
            accounts=self.accounts,
            backtrack_hours=self.backtrack_hours,
            skip_publish_types=tuple(sorted(self.skip_publish_types)),
            day_interval=d_iv,
            night_interval=n_iv,
            day_start_hour=self.day_start_hour,
            night_start_hour=self.night_start_hour,
            sleep_start_hour=self.sleep_start_hour,
            sleep_end_hour=self.sleep_end_hour,
            message_monitor_enabled=self.message_monitor_enabled,
        )


@dataclass(frozen=True)
class TranslationConfig:
    enable_translation: bool = True
    enable_message_translation: bool = True
    enable_voice_transcription: bool = True
    translate_voice_timeout: float = 60.0
    translate_voice_max_bytes: int = 18 * 1024 * 1024
    gemini_api_key: str = ""
    zhipu_api_key: str = ""
    ai_providers: tuple[Mapping[str, Any], ...] = ()
    ai_routes: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))
    gemini_models: tuple[Mapping[str, Any], ...] = ()
    gemini_blog_models: tuple[Mapping[str, Any], ...] = ()
    gemini_primary_api_key: str = ""
    gemini_primary_models: tuple[Mapping[str, Any], ...] = ()
    gemini_primary_blog_models: tuple[Mapping[str, Any], ...] = ()
    gemini_min_interval: float = 7.0
    translate_max_length: int = 2500
    translate_timeout: float = 90.0
    translate_total_timeout: float = 180.0
    enable_image_tagging: bool = False
    gemini_tag_models: tuple[Mapping[str, Any], ...] = ()
    gemini_tag_min_interval: float = 5.0


@dataclass(frozen=True)
class DeliveryConfig:
    enable_napcat_qq: bool = False
    enable_qq_official_bot: bool = False
    enable_tg_bot: bool = False
    qq_bot_api: str = "http://127.0.0.1:3000"
    napcat_api_base: str = "http://127.0.0.1:3000"
    napcat_api_token: str = ""
    napcat_forward_user_id: str = ""
    napcat_forward_nickname: str = "坂道监控"
    qq_user_agent: str = ""
    qq_official_token_url: str = "https://bots.qq.com/app/getAppAccessToken"
    qq_official_api_base: str = "https://api.sgroup.qq.com"
    qq_official_min_interval: float = 1.2
    qq_official_timeout: float = 15.0
    qq_official_media_timeout: float = 60.0
    qq_official_media_max_bytes: int = 26214400
    qq_official_bots: tuple[Mapping[str, Any], ...] = ()
    qq_send_interval: float = 1.5
    napcat_send_timeout_seconds: float = 45.0
    qq_commands_enabled: bool = False
    qq_commands_mode: str = "configured"
    qq_commands_allow: tuple[str | Mapping[str, Any], ...] = ()
    qq_commands_translate_social: bool = True
    napcat_routes: tuple[Mapping[str, Any], ...] = ()
    napcat_inbound: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))
    napcat_photo: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))
    napcat_ai_chat: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))
    onebot_qr: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))
    napcat_media_base_url: str = ""
    napcat_media_signing_secret: str = ""
    tg_bots: tuple[Mapping[str, Any], ...] = ()
    alert_cooldown_seconds: float = 3600.0


@dataclass(frozen=True)
class SocialConfig:
    platforms: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))
    social: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))
    media: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))
    social_card_mode: str = "overview_card_and_media"


@dataclass(frozen=True)
class ArchiveConfig:
    archive_enabled: bool = False
    archive_dir: str = "data/archive"
    archive_media: bool = True
    cred_dir: str = "data/web_credentials"
    time_record_dir: str = "data/time_records"
    sent_ids_dir: str = "data/sent_ids"
    sent_ids_max: int = 500


@dataclass(frozen=True)
class SecurityConfig:
    security: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))
    auth_enabled: bool = False
    auth_archive_public: bool = False
    auth_session_hours: int = 12
    auth_cookie_secure: bool = False


@dataclass(frozen=True)
class RuntimeConfig:
    proxy: str = ""
    web_admin_enabled: bool = False
    web_admin_host: str = "127.0.0.1"
    web_admin_port: int = 46046
    web_admin_origin: str = ""
    http_semaphore_limit: int = 3
    error_log_file: str = "logs/error_debug.log"
    system_log_file: str = "logs/system_info.log"
    response_log_file: str = "logs/response_debug.log"
    audit_log_file: str = "logs/audit.jsonl"
    debug_log_response: bool = True
    debug_log_qq_payload: bool = False
    health_summary_interval: int = 10
    health_error_buffer: int = 50
    health_token_warn_seconds: int = 600


_DOMAIN_FIELD_NAMES: tuple[str, ...] = (
    "monitor",
    "translation",
    "delivery",
    "social",
    "archive",
    "security",
    "runtime",
)


@dataclass(frozen=True)
class AppConfig:
    """不可变应用配置根快照（最多两层 `cfg.<domain>.<field>`）。"""

    monitor: MonitorConfig = field(default_factory=MonitorConfig)
    translation: TranslationConfig = field(default_factory=TranslationConfig)
    delivery: DeliveryConfig = field(default_factory=DeliveryConfig)
    social: SocialConfig = field(default_factory=SocialConfig)
    archive: ArchiveConfig = field(default_factory=ArchiveConfig)
    security: SecurityConfig = field(default_factory=SecurityConfig)
    runtime: RuntimeConfig = field(default_factory=RuntimeConfig)
    extras: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> AppConfig:
        """从合并后的扁平配置字典构造不可变 AppConfig 快照。"""
        merged: dict[str, Any] = dict(_DEFAULTS)
        for k, v in raw.items():
            norm_k = _VAR_TO_KEY.get(k, k)
            merged[norm_k] = v

        day_raw = merged.get("day_interval") or (120, 180)
        night_raw = merged.get("night_interval") or (1500, 1800)
        day_iv = (int(day_raw[0]), int(day_raw[1])) if len(day_raw) >= 2 else (120, 180)
        night_iv = (int(night_raw[0]), int(night_raw[1])) if len(night_raw) >= 2 else (1500, 1800)

        monitor = MonitorConfig(
            accounts=_as_mapping(merged, "accounts"),
            monitor_list=_as_tuple(merged, "monitor_list"),
            message_monitor_enabled=_as_bool(merged, "message_monitor_enabled", False),
            skip_publish_types=_as_frozenset(merged, "skip_publish_types", ("birthday",)),
            media_type_map=_as_mapping(merged, "media_type_map"),
            day_start_hour=_as_int(merged, "day_start_hour", 7),
            night_start_hour=_as_int(merged, "night_start_hour", 0),
            sleep_start_hour=_as_int(merged, "sleep_start_hour", 2),
            sleep_end_hour=_as_int(merged, "sleep_end_hour", 7),
            monitor_schedule=_as_mapping(merged, "monitor_schedule"),
            day_interval=day_iv,
            night_interval=night_iv,
            backtrack_hours=_as_int(merged, "backtrack_hours", 24),
            member_fetch_timeout_seconds=_as_float(merged, "member_fetch_timeout_seconds", 60.0),
            token_refresh_timeout_seconds=_as_float(merged, "token_refresh_timeout_seconds", 30.0),
            message_cycle_timeout_seconds=_as_float(merged, "message_cycle_timeout_seconds", 900.0),
            monitor_stale_seconds=_as_float(merged, "monitor_stale_seconds", 1800.0),
            monitor_startup_grace_seconds=_as_float(merged, "monitor_startup_grace_seconds", 300.0),
            token_refresh_concurrency=_as_int(merged, "token_refresh_concurrency", 2),
            token_refresh_network_cooldown_seconds=_as_float(merged, "token_refresh_network_cooldown_seconds", 90.0),
            token_refresh_max_cooldown_seconds=_as_float(merged, "token_refresh_max_cooldown_seconds", 600.0),
            token_refresh_before_seconds=_as_int(merged, "token_refresh_before_seconds", 300),
            blog_monitor=_as_mapping(merged, "blog_monitor"),
            blog_records=_as_mapping(merged, "blog_records"),
            blog_card_mode=_as_str(merged, "blog_card_mode", "card_and_images"),
            daily_summary_enabled=_as_bool(merged, "daily_summary_enabled", False),
            daily_summary_hour=_as_int(merged, "daily_summary_hour", 23),
        )

        translation = TranslationConfig(
            enable_translation=_as_bool(merged, "enable_translation", True),
            enable_message_translation=_as_bool(merged, "enable_message_translation", True),
            enable_voice_transcription=_as_bool(merged, "enable_voice_transcription", True),
            translate_voice_timeout=_as_float(merged, "translate_voice_timeout", 60.0),
            translate_voice_max_bytes=_as_int(merged, "translate_voice_max_bytes", 18 * 1024 * 1024),
            gemini_api_key=_as_str(merged, "gemini_api_key", ""),
            zhipu_api_key=_as_str(merged, "zhipu_api_key", ""),
            ai_providers=_as_tuple(merged, "ai_providers"),
            ai_routes=_as_mapping(merged, "ai_routes"),
            gemini_models=_as_tuple(merged, "gemini_models"),
            gemini_blog_models=_as_tuple(merged, "gemini_blog_models"),
            gemini_primary_api_key=_as_str(merged, "gemini_primary_api_key", ""),
            gemini_primary_models=_as_tuple(merged, "gemini_primary_models"),
            gemini_primary_blog_models=_as_tuple(merged, "gemini_primary_blog_models"),
            gemini_min_interval=_as_float(merged, "gemini_min_interval", 7.0),
            translate_max_length=_as_int(merged, "translate_max_length", 2500),
            translate_timeout=_as_float(merged, "translate_timeout", 90.0),
            translate_total_timeout=_as_float(merged, "translate_total_timeout", 180.0),
            enable_image_tagging=_as_bool(merged, "enable_image_tagging", False),
            gemini_tag_models=_as_tuple(merged, "gemini_tag_models"),
            gemini_tag_min_interval=_as_float(merged, "gemini_tag_min_interval", 5.0),
        )

        delivery = DeliveryConfig(
            enable_napcat_qq=_as_bool(merged, "enable_napcat_qq", False),
            enable_qq_official_bot=_as_bool(merged, "enable_qq_official_bot", False),
            enable_tg_bot=_as_bool(merged, "enable_tg_bot", False),
            qq_bot_api=_as_str(merged, "qq_bot_api", "http://127.0.0.1:3000"),
            napcat_api_base=_as_str(merged, "napcat_api_base", "http://127.0.0.1:3000"),
            napcat_api_token=_as_str(merged, "napcat_api_token", ""),
            napcat_forward_user_id=_as_str(merged, "napcat_forward_user_id", ""),
            napcat_forward_nickname=_as_str(merged, "napcat_forward_nickname", "坂道监控"),
            qq_user_agent=_as_str(merged, "qq_user_agent", ""),
            qq_official_token_url=_as_str(merged, "qq_official_token_url", "https://bots.qq.com/app/getAppAccessToken"),
            qq_official_api_base=_as_str(merged, "qq_official_api_base", "https://api.sgroup.qq.com"),
            qq_official_min_interval=_as_float(merged, "qq_official_min_interval", 1.2),
            qq_official_timeout=_as_float(merged, "qq_official_timeout", 15.0),
            qq_official_media_timeout=_as_float(merged, "qq_official_media_timeout", 60.0),
            qq_official_media_max_bytes=_as_int(merged, "qq_official_media_max_bytes", 26214400),
            qq_official_bots=_as_tuple(merged, "qq_official_bots"),
            qq_send_interval=_as_float(merged, "qq_send_interval", 1.5),
            napcat_send_timeout_seconds=_as_float(merged, "napcat_send_timeout_seconds", 45.0),
            qq_commands_enabled=_as_bool(merged, "qq_commands_enabled", False),
            qq_commands_mode=_as_str(merged, "qq_commands_mode", "configured"),
            qq_commands_allow=_as_tuple(merged, "qq_commands_allow"),
            qq_commands_translate_social=_as_bool(merged, "qq_commands_translate_social", True),
            napcat_routes=_as_tuple(merged, "napcat_routes"),
            napcat_inbound=_as_mapping(merged, "napcat_inbound"),
            napcat_photo=_as_mapping(merged, "napcat_photo"),
            napcat_ai_chat=_as_mapping(merged, "napcat_ai_chat"),
            onebot_qr=_as_mapping(merged, "onebot_qr"),
            napcat_media_base_url=_as_str(merged, "napcat_media_base_url", ""),
            napcat_media_signing_secret=_as_str(merged, "napcat_media_signing_secret", ""),
            tg_bots=_as_tuple(merged, "tg_bots"),
            alert_cooldown_seconds=_as_float(merged, "alert_cooldown_seconds", 3600.0),
        )

        social = SocialConfig(
            platforms=_as_mapping(merged, "platforms"),
            social=_as_mapping(merged, "social"),
            media=_as_mapping(merged, "media"),
            social_card_mode=_as_str(merged, "social_card_mode", "overview_card_and_media"),
        )

        archive = ArchiveConfig(
            archive_enabled=_as_bool(merged, "archive_enabled", False),
            archive_dir=_as_str(merged, "archive_dir", "data/archive"),
            archive_media=_as_bool(merged, "archive_media", True),
            cred_dir=_as_str(merged, "cred_dir", "data/web_credentials"),
            time_record_dir=_as_str(merged, "time_record_dir", "data/time_records"),
            sent_ids_dir=_as_str(merged, "sent_ids_dir", "data/sent_ids"),
            sent_ids_max=_as_int(merged, "sent_ids_max", 500),
        )

        security = SecurityConfig(
            security=_as_mapping(merged, "security"),
            auth_enabled=_as_bool(merged, "auth_enabled", False),
            auth_archive_public=_as_bool(merged, "auth_archive_public", False),
            auth_session_hours=_as_int(merged, "auth_session_hours", 12),
            auth_cookie_secure=_as_bool(merged, "auth_cookie_secure", False),
        )

        runtime = RuntimeConfig(
            proxy=_as_str(merged, "proxy", ""),
            web_admin_enabled=_as_bool(merged, "web_admin_enabled", False),
            web_admin_host=_as_str(merged, "web_admin_host", "127.0.0.1"),
            web_admin_port=_as_int(merged, "web_admin_port", 46046),
            web_admin_origin=_as_str(merged, "web_admin_origin", ""),
            http_semaphore_limit=_as_int(merged, "http_semaphore_limit", 3),
            error_log_file=_as_str(merged, "error_log_file", "logs/error_debug.log"),
            system_log_file=_as_str(merged, "system_log_file", "logs/system_info.log"),
            response_log_file=_as_str(merged, "response_log_file", "logs/response_debug.log"),
            audit_log_file=_as_str(merged, "audit_log_file", "logs/audit.jsonl"),
            debug_log_response=_as_bool(merged, "debug_log_response", True),
            debug_log_qq_payload=_as_bool(merged, "debug_log_qq_payload", False),
            health_summary_interval=_as_int(merged, "health_summary_interval", 10),
            health_error_buffer=_as_int(merged, "health_error_buffer", 50),
            health_token_warn_seconds=_as_int(merged, "health_token_warn_seconds", 600),
        )

        known_keys: set[str] = set()
        for dom_obj in (monitor, translation, delivery, social, archive, security, runtime):
            for f in fields(dom_obj):
                known_keys.add(f.name)

        extras = {
            k: _deep_freeze(v)
            for k, v in merged.items()
            if k not in known_keys
        }
        return cls(
            monitor=monitor,
            translation=translation,
            delivery=delivery,
            social=social,
            archive=archive,
            security=security,
            runtime=runtime,
            extras=MappingProxyType(extras),
        )

    def to_flat_dict(self) -> dict[str, Any]:
        """导出带默认扁平键名的字典（供 override_config 增量合并新快照）。"""
        flat: dict[str, Any] = {}
        for dom_name in _DOMAIN_FIELD_NAMES:
            dom = getattr(self, dom_name)
            for f in fields(dom):
                flat[f.name] = getattr(dom, f.name)
        for k, v in self.extras.items():
            flat[k] = v
        return flat

    def get_extra(self, name: str, default: Any = None) -> Any:
        """读取扩展/动态配置项（大小写兼容）。"""
        if name in self.extras:
            return self.extras[name]
        lower = name.lower()
        if lower in self.extras:
            return self.extras[lower]
        return default

    def get_var(self, name: str, default: Any = None) -> Any:
        """按兼容变量名或 JSON 键读取配置值，并将冻结容器还原为常规 dict/list。"""
        flat = self.to_flat_dict()
        norm_k = _VAR_TO_KEY.get(name, name)
        if norm_k in flat:
            return thaw_value(flat[norm_k])
        lower = norm_k.lower()
        if lower in flat:
            return thaw_value(flat[lower])
        if name in self.extras:
            return thaw_value(self.extras[name])
        return default
