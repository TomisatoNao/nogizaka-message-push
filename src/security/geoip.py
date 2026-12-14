"""
src/security/geoip.py — 离线 GeoIP 双库融合查询（ip2region v3 + GeoLite2 MMDB）

提供线程安全的惰性库加载、LRU 缓存与优雅降级：
  - 内网 / 回环 / 链路本地地址直接返回 ``GeoInfo(label="内网 / 局域网")``；
  - 优先搜索 ``data/geoip/``，其次 ``assets/geoip/`` 及 ``/app/assets/geoip/``：
      * ``ip2region_v4.xdb`` / ``ip2region_v6.xdb``（强项：国内省/市/运营商精细信息）
      * ``GeoLite2-Country.mmdb`` / ``Country.mmdb`` / ``GeoLite2-City.mmdb``（强项：海外 Geofeed 路由与代理 IP 国家码）
  - 融合规则：国内（``CN``）保留 ``ip2region`` 省市运营商明细；海外国家码冲突时以 MMDB 为准；
  - 缺失库文件、未安装可选引擎或解析异常时静默降级，绝不影响主流程。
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
    "中国香港": "HK",
    "hong kong": "HK",
    "台湾": "TW",
    "中国台湾": "TW",
    "taiwan": "TW",
    "澳门": "MO",
    "中国澳门": "MO",
    "macao": "MO",
    "macau": "MO",
    "日本": "JP",
    "japan": "JP",
    "韩国": "KR",
    "south korea": "KR",
    "republic of korea": "KR",
    "korea": "KR",
    "美国": "US",
    "united states": "US",
    "united states of america": "US",
    "usa": "US",
    "土耳其": "TR",
    "türkiye": "TR",
    "turkiye": "TR",
    "turkey": "TR",
    "俄罗斯": "RU",
    "russia": "RU",
    "russian federation": "RU",
    "英国": "GB",
    "united kingdom": "GB",
    "great britain": "GB",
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
    "泰国": "TH",
    "thailand": "TH",
    "越南": "VN",
    "vietnam": "VN",
    "viet nam": "VN",
    "马来西亚": "MY",
    "malaysia": "MY",
    "印度尼西亚": "ID",
    "indonesia": "ID",
    "菲律宾": "PH",
    "philippines": "PH",
    "意大利": "IT",
    "italy": "IT",
    "西班牙": "ES",
    "spain": "ES",
    "瑞典": "SE",
    "sweden": "SE",
    "瑞士": "CH",
    "switzerland": "CH",
    "波兰": "PL",
    "poland": "PL",
    "乌克兰": "UA",
    "ukraine": "UA",
    "爱尔兰": "IE",
    "ireland": "IE",
    "芬兰": "FI",
    "finland": "FI",
    "挪威": "NO",
    "norway": "NO",
    "丹麦": "DK",
    "denmark": "DK",
    "新西兰": "NZ",
    "new zealand": "NZ",
    "墨西哥": "MX",
    "mexico": "MX",
    "阿根廷": "AR",
    "argentina": "AR",
    "南非": "ZA",
    "south africa": "ZA",
    "阿联酋": "AE",
    "united arab emirates": "AE",
    "uae": "AE",
    "沙特阿拉伯": "SA",
    "saudi arabia": "SA",
    "以色列": "IL",
    "israel": "IL",
}

_COUNTRY_CODE_TO_ZH: dict[str, str] = {
    "CN": "中国",
    "HK": "中国香港",
    "TW": "中国台湾",
    "MO": "中国澳门",
    "JP": "日本",
    "KR": "韩国",
    "US": "美国",
    "SG": "新加坡",
    "GB": "英国",
    "DE": "德国",
    "FR": "法国",
    "CA": "加拿大",
    "AU": "澳大利亚",
    "NL": "荷兰",
    "RU": "俄罗斯",
    "TR": "土耳其",
    "IN": "印度",
    "BR": "巴西",
    "TH": "泰国",
    "VN": "越南",
    "MY": "马来西亚",
    "ID": "印度尼西亚",
    "PH": "菲律宾",
    "IT": "意大利",
    "ES": "西班牙",
    "SE": "瑞典",
    "CH": "瑞士",
    "PL": "波兰",
    "UA": "乌克兰",
    "IE": "爱尔兰",
    "FI": "芬兰",
    "NO": "挪威",
    "DK": "丹麦",
    "NZ": "新西兰",
    "MX": "墨西哥",
    "AR": "阿根廷",
    "ZA": "南非",
    "AE": "阿联酋",
    "SA": "沙特阿拉伯",
    "IL": "以色列",
    "NG": "尼日利亚",
}

_REGION_EN_TO_ZH: dict[str, str] = {
    "tokyo": "东京",
    "osaka": "大阪",
    "kanagawa": "神奈川",
    "aichi": "爱知",
    "fukuoka": "福冈",
    "hokkaido": "北海道",
    "kyoto": "京都",
    "saitama": "埼玉",
    "chiba": "千叶",
    "california": "加利福尼亚",
    "virginia": "弗吉尼亚",
    "new york": "纽约",
    "texas": "得克萨斯",
    "oregon": "俄勒冈",
    "washington": "华盛顿",
    "illinois": "伊利诺伊",
    "florida": "佛罗里达",
    "georgia": "佐治亚",
    "massachusetts": "马萨诸塞",
    "new jersey": "新泽西",
    "los angeles": "洛杉矶",
    "san jose": "圣何塞",
    "san francisco": "旧金山",
    "seattle": "西雅图",
    "ashburn": "阿什本",
    "dallas": "达拉斯",
    "chicago": "芝加哥",
    "miami": "迈阿密",
    "singapore": "新加坡",
    "hong kong": "香港",
    "taipei": "台北",
    "seoul": "首尔",
    "busan": "釜山",
    "london": "伦敦",
    "frankfurt": "法兰克福",
    "berlin": "柏林",
    "munich": "慕尼黑",
    "amsterdam": "阿姆斯特丹",
    "paris": "巴黎",
    "istanbul": "伊斯坦布尔",
    "moscow": "莫斯科",
    "toronto": "多伦多",
    "vancouver": "温哥华",
    "sydney": "悉尼",
    "melbourne": "墨尔本",
    "dublin": "都柏林",
    "stockholm": "斯德哥尔摩",
    "zurich": "苏黎世",
    "warsaw": "华沙",
    "bangkok": "曼谷",
    "kuala lumpur": "吉隆坡",
    "jakarta": "雅加达",
    "manila": "马尼拉",
    "mumbai": "孟买",
    "sao paulo": "圣保罗",
    "beijing": "北京",
    "shanghai": "上海",
    "tianjin": "天津",
    "chongqing": "重庆",
    "guangdong": "广东",
    "zhejiang": "浙江",
    "jiangsu": "江苏",
    "sichuan": "四川",
    "hubei": "湖北",
    "fujian": "福建",
    "shandong": "山东",
    "henan": "河南",
    "hebei": "河北",
    "hunan": "湖南",
    "anhui": "安徽",
    "jiangxi": "江西",
    "shaanxi": "陕西",
    "liaoning": "辽宁",
    "jilin": "吉林",
    "heilongjiang": "黑龙江",
    "yunnan": "云南",
    "guizhou": "贵州",
    "shanxi": "山西",
    "guangxi": "广西",
    "inner mongolia": "内蒙古",
    "xinjiang": "新疆",
    "gansu": "甘肃",
    "hainan": "海南",
    "ningxia": "宁夏",
    "qinghai": "青海",
    "tibet": "西藏",
    "shenzhen": "深圳",
    "guangzhou": "广州",
    "hangzhou": "杭州",
    "chengdu": "成都",
    "nanjing": "南京",
    "wuhan": "武汉",
    "suzhou": "苏州",
    "xi'an": "西安",
    "xian": "西安",
    "xiamen": "厦门",
    "qingdao": "青岛",
    "changsha": "长沙",
    "zhengzhou": "郑州",
    "jinan": "济南",
    "fuzhou": "福州",
    "ningbo": "宁波",
    "wuxi": "无锡",
    "hefei": "合肥",
    "kunming": "昆明",
    "dalian": "大连",
    "shenyang": "沈阳",
    "harbin": "哈尔滨",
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


@lru_cache(maxsize=4096)
def is_private_lan_ip(ip_str: str) -> bool:
    """判断 IP 是否属于内网 / 局域网 / 回环 / 链路本地 / 保留地址（绝不误判 RFC 5737 测试公网段）。"""
    text = str(ip_str or "").strip()
    if not text or text == "?":
        return False
    try:
        ip_obj = ipaddress.ip_address(text)
    except ValueError:
        return False
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    if ip_obj.is_unspecified or ip_obj.is_multicast:
        return True
    return _is_private_or_lan(ip_obj)


def _normalize_region_part(value: str) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    return _REGION_EN_TO_ZH.get(text.lower(), text)


def normalize_geo_fields(country: str, province: str, city: str) -> tuple[str, str, str]:
    """统一国家/省市名称展示口径（如 Japan/US -> 日本/美国，Tokyo -> 东京）并去除冗余重复层级。"""
    raw_country = str(country or "").strip()
    code = _infer_country_code(raw_country)
    norm_country = _COUNTRY_CODE_TO_ZH.get(code, raw_country) if code else raw_country
    norm_province = _normalize_region_part(province)
    norm_city = _normalize_region_part(city)

    if norm_province and (
        norm_province == norm_country
        or (norm_country == "中国香港" and norm_province == "香港")
        or (norm_country == "中国台湾" and norm_province == "台湾")
        or (norm_country == "中国澳门" and norm_province == "澳门")
    ):
        norm_province = ""
    if norm_city and (norm_city == norm_province or norm_city == norm_country):
        norm_city = ""
    return norm_country, norm_province, norm_city


def format_geo_display(country: str, province: str, city: str) -> str:
    """将归一化后的国家/省/市拼装为统一的中文展示标签。"""
    c, p, ci = normalize_geo_fields(country, province, city)
    parts: list[str] = []
    for item in (c, p, ci):
        if item and item not in parts:
            parts.append(item)
    return " · ".join(parts)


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


_MMDB_FILENAMES: tuple[str, ...] = (
    "GeoLite2-Country.mmdb",
    "Country.mmdb",
    "GeoLite2-City.mmdb",
)


def _resolve_xdb_path(version: int, db_dir: Path | None) -> Path | None:
    filename = "ip2region_v6.xdb" if version == 6 else "ip2region_v4.xdb"
    for directory in _candidate_dirs(db_dir):
        candidate = directory / filename
        if candidate.is_file():
            return candidate
    return None


def _resolve_mmdb_path(db_dir: Path | None) -> Path | None:
    for directory in _candidate_dirs(db_dir):
        for filename in _MMDB_FILENAMES:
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


class _MmdbSlot:
    """Thread-safe wrapper around a single ``maxminddb.Reader`` instance."""

    def __init__(self, reader: Any) -> None:
        self.reader = reader
        self.lock = threading.Lock()

    def get(self, ip_str: str) -> Any:
        with self.lock:
            return self.reader.get(ip_str)

    def close(self) -> None:
        with self.lock:
            close_fn = getattr(self.reader, "close", None)
            if callable(close_fn):
                try:
                    close_fn()
                except Exception:
                    pass


_geo_lock = threading.Lock()
_searchers: dict[tuple[int, str], _SearcherSlot | None] = {}
_mmdb_slots: dict[str, _MmdbSlot | None] = {}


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


def _get_mmdb_slot(db_dir: Path | None) -> _MmdbSlot | None:
    mmdb_path = _resolve_mmdb_path(db_dir)
    if mmdb_path is None:
        return None

    cache_key = str(mmdb_path)
    with _geo_lock:
        if cache_key in _mmdb_slots:
            return _mmdb_slots[cache_key]

        try:
            import maxminddb

            reader = maxminddb.open_database(cache_key)
            slot = _MmdbSlot(reader)
        except Exception:
            _mmdb_slots[cache_key] = None
            return None

        _mmdb_slots[cache_key] = slot
        return slot


def _pick_localized_name(node: Any) -> str:
    if not isinstance(node, dict):
        return ""
    names = node.get("names")
    if isinstance(names, dict):
        for lang in ("zh-CN", "zh", "en"):
            val = str(names.get(lang) or "").strip()
            if val:
                return val
    return ""


def _parse_mmdb_record(record: Any) -> GeoInfo:
    if not isinstance(record, dict):
        return _EMPTY_GEO

    country_node = record.get("country")
    reg_node = record.get("registered_country")

    country_code = ""
    chosen_node: Any = None
    for candidate_node in (country_node, reg_node):
        if not isinstance(candidate_node, dict):
            continue
        raw_iso = str(candidate_node.get("iso_code") or "").strip().upper()
        if _COUNTRY_CODE_RE.fullmatch(raw_iso):
            country_code = raw_iso
            chosen_node = candidate_node
            break

    if not country_code:
        return _EMPTY_GEO

    country = _pick_localized_name(chosen_node) or country_code
    province = ""
    subdivisions = record.get("subdivisions")
    if isinstance(subdivisions, (list, tuple)) and subdivisions:
        province = _pick_localized_name(subdivisions[0])
    city = _pick_localized_name(record.get("city"))

    label_parts: list[str] = []
    for item in (country, province, city, country_code):
        if item and item not in label_parts:
            label_parts.append(item)

    return GeoInfo(
        country=country,
        province=province,
        city=city,
        isp="",
        label=" · ".join(label_parts),
        country_code=country_code,
    )


def _merge_geo_info(ip2_info: GeoInfo, mmdb_info: GeoInfo) -> GeoInfo:
    has_mmdb = bool(mmdb_info.country_code or mmdb_info.label)
    has_ip2 = bool(ip2_info.country_code or ip2_info.label)
    if not has_mmdb:
        return ip2_info
    if not has_ip2:
        return mmdb_info

    # Both agree on the country code: keep ip2region if it has richer province/city/ISP detail (especially CN)
    if ip2_info.country_code and ip2_info.country_code == mmdb_info.country_code:
        if ip2_info.province or ip2_info.city or (ip2_info.isp and ip2_info.isp != ip2_info.country_code):
            return ip2_info
        return mmdb_info

    # Overseas mismatch (e.g. reassigned / anycast / proxy blocks like 82.40.42.174): prefer Geofeed-backed MMDB
    if mmdb_info.country_code:
        return mmdb_info
    return ip2_info


@lru_cache(maxsize=4096)
def _lookup_public_cached(norm_ip: str, version: int, db_dir_str: str | None) -> GeoInfo:
    db_dir = Path(db_dir_str) if db_dir_str is not None else None

    ip2_info = _EMPTY_GEO
    slot = _get_searcher_slot(version, db_dir)
    if slot is not None:
        try:
            ip2_info = parse_region_string(slot.search(norm_ip))
        except Exception:
            ip2_info = _EMPTY_GEO

    mmdb_info = _EMPTY_GEO
    mmdb_slot = _get_mmdb_slot(db_dir)
    if mmdb_slot is not None:
        try:
            mmdb_info = _parse_mmdb_record(mmdb_slot.get(norm_ip))
        except Exception:
            mmdb_info = _EMPTY_GEO

    return _merge_geo_info(ip2_info, mmdb_info)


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
    """清空 GeoIP 查询 LRU 缓存并关闭已加载的 xdb/mmdb 检索句柄（测试/热更新隔离）。"""
    _lookup_public_cached.cache_clear()
    with _geo_lock:
        slots = list(_searchers.values())
        _searchers.clear()
        mmdb_slots = list(_mmdb_slots.values())
        _mmdb_slots.clear()
    for slot in slots:
        if slot is not None:
            slot.close()
    for mslot in mmdb_slots:
        if mslot is not None:
            mslot.close()


__all__ = [
    "GeoInfo",
    "format_geo_display",
    "is_private_lan_ip",
    "lookup_ip",
    "normalize_geo_fields",
    "parse_region_string",
    "reset_geoip_cache",
]
