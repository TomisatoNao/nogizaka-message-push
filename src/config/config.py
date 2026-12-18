# ============================================================
# config.py — 配置兼容门面（过渡层，由 loader / models / store 驱动）
# ============================================================
# 保留旧式 ``import src.config.config as cfg`` 及 ``cfg.VAR`` / ``cfg.reload()``
# 向后兼容；新代码及已迁移模块统一通过 ``src.config.store.get_config()`` 消费。
# ============================================================

from __future__ import annotations

from collections.abc import Mapping as _Mapping
import sys as _sys
import types as _types
from typing import Any as _Any

from src.config import loader as _loader
from src.config.loader import (
    _BASE_DIR as _BASE_DIR,
    _CONFIG_PATH,
    _CONTAINER_KEYS,
    _DEFAULTS as _DEFAULTS,
    _EXAMPLE_PATH,
    _KEY_TO_VAR,
    _SCHEMA_PATH,
    _TYPE_CONVERTERS,
    _VAR_TO_KEY,
    _build_paths as _build_paths,
    _build_qq_official_bots as _build_qq_official_bots,
    _build_tg_bots as _build_tg_bots,
    _deep_merge as _deep_merge,
    _env as _env,
    _env_bool as _env_bool,
    _match_account_credentials as _match_account_credentials,
    _migrate_legacy_data_dirs as _migrate_legacy_data_dirs,
    _normalize_config as _normalize_config,
    _recursive_merge_dir as _recursive_merge_dir,
    _split_napcat_api as _split_napcat_api,
    apply_env_overrides,
    tg_token_env_key as tg_token_env_key,
)
from src.config.models import CycleSnapshot, _deep_freeze as _deep_freeze
from src.config.store import get_store

_config_lock = get_store()._lock  # noqa: SLF001
_compat_mutation_version: int = 0
_extra_compat_attrs: set[str] = set()
_INTERNAL_PROXY_SKIP: frozenset[str] = frozenset({
    "_compat_mutation_version",
    "_config",
    "_CONFIG_PATH",
    "_EXAMPLE_PATH",
    "_SCHEMA_PATH",
})


def _load_config() -> dict:
    """兼容入口：按当前模块 ``_CONFIG_PATH`` 等路径加载配置字典。"""
    return _loader._load_config(
        config_path=_CONFIG_PATH,
        example_path=_EXAMPLE_PATH,
        schema_path=_SCHEMA_PATH,
    )


def _mutate_container(old: _Any, new: _Any) -> None:
    """将 new 的值原位写入 old 容器（保持引用不变，供热重载兼容）。"""
    if isinstance(old, dict) and isinstance(new, dict):
        old.update(new)
        for k in list(old.keys()):
            if k not in new:
                del old[k]
    elif isinstance(old, list) and isinstance(new, (list, set, tuple)):
        old[:] = list(new)
    elif isinstance(old, set) and isinstance(new, (list, set, tuple)):
        old.update(new)
        to_remove = [item for item in old if item not in new]
        for item in to_remove:
            old.discard(item)


def _apply_config(cfg: dict) -> None:
    """将加载后的配置字典应用到模块级变量（容器原地更新）。"""
    global _compat_mutation_version
    mod = _sys.modules[__name__]
    mod_dict = mod.__dict__

    for json_key, var_name in _KEY_TO_VAR.items():
        val = cfg.get(json_key)
        if json_key in _TYPE_CONVERTERS and val is not None:
            val = _TYPE_CONVERTERS[json_key](val)

        existing = mod_dict.get(var_name)
        if json_key in _CONTAINER_KEYS and existing is not None and type(existing).__name__ == type(val).__name__:
            _mutate_container(existing, val)
        else:
            mod_dict[var_name] = val

    if "napcat_photo" in cfg:
        mod_dict["NAPCAT_PHOTO"] = cfg["napcat_photo"]

    _compat_mutation_version += 1


def _sync_env_vars_to_module(cfg: dict[str, _Any]) -> None:
    mod_dict = _sys.modules[__name__].__dict__
    apply_env_overrides(cfg, include_legacy_qq_bot=True)
    for key in (
        "enable_napcat_qq",
        "enable_qq_official_bot",
        "enable_tg_bot",
        "debug_log_qq_payload",
        "napcat_api_base",
        "napcat_api_token",
        "qq_bot_api",
        "napcat_forward_user_id",
        "napcat_forward_nickname",
    ):
        var_name = _KEY_TO_VAR[key]
        mod_dict[var_name] = cfg[key]
    qq_bots = mod_dict.get("QQ_OFFICIAL_BOTS")
    if isinstance(qq_bots, list) and isinstance(cfg.get("qq_official_bots"), list):
        _mutate_container(qq_bots, cfg["qq_official_bots"])
    else:
        mod_dict["QQ_OFFICIAL_BOTS"] = cfg.get("qq_official_bots", [])


# ================================================================
# 首次加载（模块导入时初始化模块级兼容变量，同时同步至 ConfigStore）
# ================================================================

_config: dict[str, _Any] = _load_config()
_apply_config(_config)
_sync_env_vars_to_module(_config)


def _compat_snapshot_for_store() -> tuple[int, dict[str, _Any]]:
    """供 ConfigStore 读取当前兼容模块级属性与版本号（含 monkeypatch 变更）。"""
    mod_dict = _sys.modules[__name__].__dict__
    flat: dict[str, _Any] = {}
    for json_key, var_name in _KEY_TO_VAR.items():
        if var_name in mod_dict:
            flat[json_key] = mod_dict[var_name]
    if "NAPCAT_PHOTO" in mod_dict:
        flat["napcat_photo"] = mod_dict["NAPCAT_PHOTO"]
    for extra_name in _extra_compat_attrs:
        if extra_name in mod_dict:
            flat[extra_name] = mod_dict[extra_name]
    return _compat_mutation_version, flat


def _apply_from_store_reload(new_raw: dict[str, _Any]) -> None:
    global _compat_mutation_version
    _mutate_container(_config, new_raw)
    _apply_config(new_raw)
    _compat_mutation_version += 1


class _ConfigModuleProxy(_types.ModuleType):
    """拦截 monkeypatch.setattr(cfg, ...) 以递增版本号，保持 ConfigStore 零成本同步。"""

    def __setattr__(self, name: str, value: _Any) -> None:
        super().__setattr__(name, value)
        if name not in _INTERNAL_PROXY_SKIP and (name in _VAR_TO_KEY or name.isupper()):
            if name not in _VAR_TO_KEY:
                _extra_compat_attrs.add(name)
            globals()["_compat_mutation_version"] = _compat_mutation_version + 1

    def __delattr__(self, name: str) -> None:
        super().__delattr__(name)
        if name not in _INTERNAL_PROXY_SKIP and (name in _VAR_TO_KEY or name.isupper()):
            _extra_compat_attrs.discard(name)
            globals()["_compat_mutation_version"] = _compat_mutation_version + 1


_self_mod = _sys.modules[__name__]
_self_mod.__class__ = _ConfigModuleProxy
get_store().register_compat_bridge(_compat_snapshot_for_store, _apply_from_store_reload)


# ================================================================
# 公开 API（委托至 ConfigStore）
# ================================================================

def get_cycle_snapshot() -> CycleSnapshot:
    """获取当前配置的隔离只读周期快照（线程安全，递归深度只读）。"""
    return get_store().current().monitor.to_cycle_snapshot()


def reload() -> bool:
    """触发原子配置热重载，并同步更新兼容容器及注册钩子。"""
    def _loader_with_compat_paths() -> dict[str, _Any]:
        return _loader.load_resolved_config_dict(
            config_path=_CONFIG_PATH,
            example_path=_EXAMPLE_PATH,
            schema_path=_SCHEMA_PATH,
            include_legacy_qq_bot=False,
        )

    return get_store().reload(loader_fn=_loader_with_compat_paths)


def get(key: str) -> _Any:
    """按 JSON key 读取当前配置值。"""
    return getattr(_sys.modules[__name__], _KEY_TO_VAR.get(key, key), None)


def get_account_display_name(account_id: str, accounts: _Mapping[str, _Any] | None = None) -> str:
    """获取账号的用户可见显示名；未设置时回退到不可变 account_id。"""
    acc_map = globals().get("ACCOUNTS") if accounts is None else accounts
    if isinstance(acc_map, _Mapping):
        acc = acc_map.get(account_id)
        if isinstance(acc, _Mapping):
            name = str(acc.get("name") or "").strip()
            if name:
                return name
    return account_id


# 注册至 sys.modules 内存单例，无缝支持旧式 import config.config as cfg
_sys.modules.setdefault("config.config", _self_mod)
