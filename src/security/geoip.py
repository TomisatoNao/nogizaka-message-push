"""
src/security/geoip.py — 离线 GeoIP 查询（基于 py-ip2region v3）

提供线程安全的惰性 vectorIndex 加载、LRU 缓存与优雅降级：
  - 内网 / 回环 / 链路本地地址直接返回 ``GeoInfo(label="内网 / 局域网")``；
  - 优先搜索 ``data/geoip/ip2region_v4.xdb``，其次 ``assets/geoip/ip2region_v4.xdb`` 及
    ``/app/assets/geoip/ip2region_v4.xdb``（支持可选 ``ip2region_v6.xdb``）；
  - 缺失 ``.xdb`` 或解析异常时静默降级返回空 ``GeoInfo()``；
  - 保留结构化 ``GeoInfo`` 字段供后续扩展（本次不实施按国家/地区封锁规则）。
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import ipaddress
from pathlib import Path
import re
import threading
from typing import Any

_BASE_DIR = Path(__file__).resolve().parent.parent.parent
_CONTAINER_ASSETS_GEOIP = Path("/app/assets/geoip")

_PRIVATE_LAN_NETWORKS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("fc00::/7"),
)

_EMPTY_REGION_TOKENS = frozenset({"", "0"})
_COUNTRY_CODE_RE = re.compile(r"^[A-Za-z]{2}$")
_COUNTRY_NAME_TO_CODE: dict[str, str] = {
    "中国": "CN",
    "china": "CN",
    "香港": "HK",
    "hong kong": "HK",
    "台湾": "TW",
    "taiwan": "TW",
    "澳门": "MO",
    "macao": "MO",
    "macau": "MO",
    "日本": "JP",
    "japan": "JP",
    "韩国": "KR",
    "south korea": "KR",
    "korea": "KR",
    "美国": "US",
    "united states": "US",
    "usa": "US",
    "土耳其": "TR",
    "türkiye": "TR",
    "turkey": "TR",
    "俄罗斯": "RU",
    "russia": "RU",
    "英国": "GB",
    "united kingdom": "GB",
    "uk": "GB",
    "新加坡": "SG",
    "singapore": "SG",
    "德国": "DE",
    "germany": "DE",
    "法国": "FR",
    "france": "FR",
    "加拿大": "CA",
    "canada": "CA",
    "澳大利亚": "AU",
    "australia": "AU",
    "荷兰": "NL",
    "netherlands": "NL",
    "印度": "IN",
    "india": "IN",
    "尼日利亚": "NG",
    "nigeria": "NG",
    "巴西": "BR",
    "brazil": "BR",
}


def _infer_country_code(country: str) -> str:
    text = str(country or "").strip()
    if not text:
        return ""
    if _COUNTRY_CODE_RE.fullmatch(text):
        return text.upper()
    return _COUNTRY_NAME_TO_CODE.get(text.lower(), "")


@dataclass(frozen=True)
class GeoInfo:
    """结构化 IP 归属地信息（支持国家码解析与离线地区拦截）。"""

    country: str = ""
    province: str = ""
    city: str = ""
    isp: str = ""
    label: str = ""
    country_code: str = ""


_PRIVATE_GEO = GeoInfo(label="内网 / 局域网")
_EMPTY_GEO = GeoInfo()


def _clean_region_part(value: str) -> str:
    text = str(value or "").strip()
    if text in _EMPTY_REGION_TOKENS:
        return ""
    return text


def parse_region_string(raw: str) -> GeoInfo:
    """解析 ip2region 竖线分隔文本（兼容传统格式 ``中国|0|上海市|上海市|电信`` 与 v3 格式 ``Japan|Tokyo|0|0|JP``）。"""
    text = str(raw or "").strip()
    if not text:
        return _EMPTY_GEO

    parts = text.split("|")
    country_code = ""
    is_v3_with_iso = len(parts) >= 5 and bool(_COUNTRY_CODE_RE.fullmatch(parts[4].strip()))
    if is_v3_with_iso:
        country = _clean_region_part(parts[0])
        province = _clean_region_part(parts[1])
        city = _clean_region_part(parts[2])
        isp = _clean_region_part(parts[3])
        country_code = parts[4].strip().upper()
    elif len(parts) >= 5:
        country = _clean_region_part(parts[0])
        province = _clean_region_part(parts[2])
        city = _clean_region_part(parts[3])
        isp = _clean_region_part(parts[4])
        country_code = _infer_country_code(country)
    elif len(parts) == 4:
        country = _clean_region_part(parts[0])
        province = _clean_region_part(parts[1])
        city = _clean_region_part(parts[2])
        isp = _clean_region_part(parts[3])
        country_code = _infer_country_code(country)
    else:
        return _EMPTY_GEO

    label_candidates = (
        (country, province, city, isp, country_code)
        if is_v3_with_iso
        else (country, province, city, isp)
    )
    label_parts: list[str] = []
    for item in label_candidates:
        if item and item not in label_parts:
            label_parts.append(item)

    if not label_parts:
        return _EMPTY_GEO

    return GeoInfo(
        country=country,
        province=province,
        city=city,
        isp=isp,
        label=" · ".join(label_parts),
        country_code=country_code,
    )


def _is_private_or_lan(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if ip_obj.is_loopback or ip_obj.is_link_local:
        return True
    for net in _PRIVATE_LAN_NETWORKS:
        if ip_obj.version == net.version and ip_obj in net:
            return True
    return False


def _candidate_dirs(db_dir: Path | None) -> list[Path]:
    if db_dir is not None:
        return [Path(db_dir)]
    candidates = [
        _BASE_DIR / "data" / "geoip",
        _BASE_DIR / "assets" / "geoip",
        _CONTAINER_ASSETS_GEOIP,
    ]
    deduped: list[Path] = []
    seen: set[str] = set()
    for p in candidates:
        key = str(p)
        if key not in seen:
            seen.add(key)
            deduped.append(p)
    return deduped


def _resolve_xdb_path(version: int, db_dir: Path | None) -> Path | None:
    filename = "ip2region_v6.xdb" if version == 6 else "ip2region_v4.xdb"
    for directory in _candidate_dirs(db_dir):
        candidate = directory / filename
        if candidate.is_file():
            return candidate
    return None


class _SearcherSlot:
    """Thread-safe wrapper around a single ``ip2region.searcher.Searcher`` instance."""

    def __init__(self, searcher: Any) -> None:
        self.searcher = searcher
        self.lock = threading.Lock()

    def search(self, ip_str: str) -> str:
        with self.lock:
            return str(self.searcher.search(ip_str) or "")

    def close(self) -> None:
        with self.lock:
            close_fn = getattr(self.searcher, "close", None)
            if callable(close_fn):
                try:
                    close_fn()
                except Exception:
                    pass


_geo_lock = threading.Lock()
_searchers: dict[tuple[int, str], _SearcherSlot | None] = {}


def _get_searcher_slot(version: int, db_dir: Path | None) -> _SearcherSlot | None:
    xdb_path = _resolve_xdb_path(version, db_dir)
    if xdb_path is None:
        return None

    cache_key = (version, str(xdb_path))
    with _geo_lock:
        if cache_key in _searchers:
            return _searchers[cache_key]

        try:
            import ip2region.searcher as ip2_searcher
            import ip2region.util as ip2_util

            ip_ver = ip2_util.IPv6 if version == 6 else ip2_util.IPv4
            v_index = ip2_util.load_vector_index_from_file(str(xdb_path))
            searcher = ip2_searcher.new_with_vector_index(ip_ver, str(xdb_path), v_index)
            slot = _SearcherSlot(searcher)
        except Exception:
            _searchers[cache_key] = None
            return None

        _searchers[cache_key] = slot
        return slot


@lru_cache(maxsize=4096)
def _lookup_public_cached(norm_ip: str, version: int, db_dir_str: str | None) -> GeoInfo:
    db_dir = Path(db_dir_str) if db_dir_str is not None else None
    slot = _get_searcher_slot(version, db_dir)
    if slot is None:
        return _EMPTY_GEO
    try:
        raw_region = slot.search(norm_ip)
    except Exception:
        return _EMPTY_GEO
    return parse_region_string(raw_region)


def lookup_ip(ip: str, *, db_dir: Path | None = None) -> GeoInfo:
    """查询单个 IP 的离线归属地；内网直接标注，缺失库文件或异常时返回空 ``GeoInfo``。"""
    text = str(ip or "").strip()
    if not text or text == "?":
        return _EMPTY_GEO

    try:
        ip_obj = ipaddress.ip_address(text)
    except ValueError:
        return _EMPTY_GEO

    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped

    if ip_obj.is_unspecified or ip_obj.is_multicast:
        return _EMPTY_GEO

    if _is_private_or_lan(ip_obj):
        return _PRIVATE_GEO

    db_dir_str = str(Path(db_dir)) if db_dir is not None else None
    return _lookup_public_cached(str(ip_obj), ip_obj.version, db_dir_str)


def reset_geoip_cache() -> None:
    """清空 GeoIP 查询 LRU 缓存并关闭已加载的 xdb 检索句柄（测试/热更新隔离）。"""
    _lookup_public_cached.cache_clear()
    with _geo_lock:
        slots = list(_searchers.values())
        _searchers.clear()
    for slot in slots:
        if slot is not None:
            slot.close()


__all__ = [
    "GeoInfo",
    "lookup_ip",
    "parse_region_string",
    "reset_geoip_cache",
]
