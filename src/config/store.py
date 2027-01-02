"""src/config/store.py — 原子切换 ConfigStore、热重载订阅钩子与测试配置覆盖上下文。"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
import sys
import threading
from typing import Any

from src.config.loader import (
    _BASE_DIR,
    _CONFIG_PATH,
    _EXAMPLE_PATH,
    _SCHEMA_PATH,
    _VAR_TO_KEY,
    load_resolved_config_dict,
    tg_token_env_key,
)
from src.config.models import AppConfig, CycleSnapshot

ReloadHook = Callable[[], None]


class ConfigStore:
    """进程级不可变配置存储（惰性加载、原子切换、无导入期 I/O）。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._current: AppConfig | None = None
        self._override_stack: list[AppConfig] = []
        self._reload_hooks: list[ReloadHook] = []
        self._compat_sync_fn: Callable[[], tuple[int, Mapping[str, Any]]] | None = None
        self._compat_apply_fn: Callable[[dict[str, Any]], None] | None = None
        self._compat_version: int = -1
        self._compat_cached: AppConfig | None = None

    def register_compat_bridge(
        self,
        sync_fn: Callable[[], tuple[int, Mapping[str, Any]]],
        apply_fn: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        """由兼容门面 `src.config.config` 注册同步桥，保证 monkeypatch 透明可见。"""
        with self._lock:
            self._compat_sync_fn = sync_fn
            self._compat_apply_fn = apply_fn
            self._compat_version = -1
            self._compat_cached = None

    def current(self) -> AppConfig:
        """返回当前线程安全的不可变 AppConfig 快照。"""
        with self._lock:
            if self._override_stack:
                return self._override_stack[-1]

            if self._compat_sync_fn is not None:
                version, raw_mapping = self._compat_sync_fn()
                if self._compat_cached is not None and version == self._compat_version:
                    return self._compat_cached
                built = AppConfig.from_mapping(raw_mapping)
                self._compat_cached = built
                self._compat_version = version
                self._current = built
                return built

            if self._current is None:
                raw = load_resolved_config_dict()
                self._current = AppConfig.from_mapping(raw)
            return self._current

    def register_reload_hook(self, hook: ReloadHook) -> None:
        """注册热重载回调（幂等去重）。"""
        with self._lock:
            if hook not in self._reload_hooks:
                self._reload_hooks.append(hook)

    def unregister_reload_hook(self, hook: ReloadHook) -> None:
        """注销热重载回调。"""
        with self._lock:
            self._reload_hooks = [item for item in self._reload_hooks if item is not hook]

    def reload(
        self,
        *,
        config_path: Path | None = None,
        example_path: Path | None = None,
        schema_path: Path | None = None,
        loader_fn: Callable[[], dict[str, Any]] | None = None,
    ) -> bool:
        """原子重载配置：校验并构建新快照成功后再替换，然后触发已注册钩子。"""
        with self._lock:
            try:
                if loader_fn is not None:
                    new_raw = loader_fn()
                else:
                    new_raw = load_resolved_config_dict(
                        config_path=config_path,
                        example_path=example_path,
                        schema_path=schema_path,
                        include_legacy_qq_bot=False,
                    )

                new_cfg = AppConfig.from_mapping(new_raw)
                if self._compat_apply_fn is not None:
                    self._compat_apply_fn(new_raw)
                self._current = new_cfg
                self._compat_cached = None
                self._compat_version = -1
                hooks = list(self._reload_hooks)
            except SystemExit as exc:
                self._log_reload_failure(f"🚨 配置重载失败（保留旧配置）: {exc.code}")
                return False
            except Exception as exc:
                self._log_reload_failure(
                    f"🚨 配置重载失败（保留旧配置）: {type(exc).__name__}: {exc}",
                    exc=exc,
                )
                return False

        for hook in hooks:
            try:
                hook()
            except Exception as exc:  # nosec B110
                self._log_reload_failure(
                    f"⚠️ 配置重载钩子执行失败 ({getattr(hook, '__name__', repr(hook))}): "
                    f"{type(exc).__name__}: {exc}",
                    exc=exc,
                )
        return True

    @staticmethod
    def _log_reload_failure(message: str, *, exc: Exception | None = None) -> None:
        logger_mod = sys.modules.get("src.logger")
        if logger_mod is not None and hasattr(logger_mod, "log_all"):
            if exc is not None:
                logger_mod.log_all(message, is_error=True, exc=exc, module="config")
            else:
                logger_mod.log_all(message, is_error=True, module="config")
            return
        print(message)

    @contextmanager
    def override(self, cfg_or_updates: AppConfig | Mapping[str, Any]) -> Iterator[AppConfig]:
        """在上下文内临时覆盖当前配置（退出自动恢复，适合隔离单元测试）。"""
        if isinstance(cfg_or_updates, AppConfig):
            pushed = cfg_or_updates
        else:
            base = self.current().to_flat_dict()
            for key, val in cfg_or_updates.items():
                norm_k = _VAR_TO_KEY.get(key, key)
                base[norm_k] = val
            pushed = AppConfig.from_mapping(base)

        with self._lock:
            self._override_stack.append(pushed)
        try:
            yield pushed
        finally:
            with self._lock:
                self._override_stack.pop()


_DEFAULT_STORE = ConfigStore()


def get_store() -> ConfigStore:
    """获取进程级默认 ConfigStore 实例。"""
    return _DEFAULT_STORE


def get_config() -> AppConfig:
    """获取当前不可变 AppConfig 快照（O(1) 读取）。"""
    return _DEFAULT_STORE.current()


def get_cycle_snapshot() -> CycleSnapshot:
    """从当前 AppConfig 快照导出巡查周期只读副本。"""
    return get_config().monitor.to_cycle_snapshot()


def reload_config(
    *,
    config_path: Path | None = None,
    example_path: Path | None = None,
    schema_path: Path | None = None,
) -> bool:
    """触发原子配置热重载并通知所有订阅钩子。"""
    _, default_cfg, default_ex, default_schema = get_config_paths()
    return _DEFAULT_STORE.reload(
        config_path=config_path if config_path is not None else default_cfg,
        example_path=example_path if example_path is not None else default_ex,
        schema_path=schema_path if schema_path is not None else default_schema,
    )


def register_reload_hook(hook: ReloadHook) -> None:
    """向默认 ConfigStore 注册热重载回调。"""
    _DEFAULT_STORE.register_reload_hook(hook)


def unregister_reload_hook(hook: ReloadHook) -> None:
    """从默认 ConfigStore 注销热重载回调。"""
    _DEFAULT_STORE.unregister_reload_hook(hook)


@contextmanager
def override_config(cfg_or_updates: AppConfig | Mapping[str, Any]) -> Iterator[AppConfig]:
    """在作用域内临时覆盖配置快照的测试辅助上下文管理器。"""
    with _DEFAULT_STORE.override(cfg_or_updates) as pushed:
        yield pushed


def get_config_paths() -> tuple[Path, Path, Path, Path]:
    """返回 ``(base_dir, config_path, example_path, schema_path)``。"""
    compat_mod = sys.modules.get("src.config.config")
    if compat_mod is not None:
        return (
            Path(getattr(compat_mod, "_BASE_DIR", _BASE_DIR)),
            Path(getattr(compat_mod, "_CONFIG_PATH", _CONFIG_PATH)),
            Path(getattr(compat_mod, "_EXAMPLE_PATH", _EXAMPLE_PATH)),
            Path(getattr(compat_mod, "_SCHEMA_PATH", _SCHEMA_PATH)),
        )
    return _BASE_DIR, _CONFIG_PATH, _EXAMPLE_PATH, _SCHEMA_PATH


__all__ = [
    "AppConfig",
    "ConfigStore",
    "CycleSnapshot",
    "ReloadHook",
    "get_config",
    "get_config_paths",
    "get_cycle_snapshot",
    "get_store",
    "override_config",
    "register_reload_hook",
    "reload_config",
    "tg_token_env_key",
    "unregister_reload_hook",
]
