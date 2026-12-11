"""
src/security/waf.py — 轻量级前置 WAF 请求检测规则引擎

在请求进入业务路由或 SPA 重定向前，对解编码后的路径、查询参数与 User-Agent
进行纯内存、确定性、低误杀风险的高危特征检测：
  1. ``waf_ssrf``：云元数据内网 SSRF 探针（如 ``169.254.169.254``）；
  2. ``waf_traversal``：路径穿越与系统敏感文件读取（如 ``../``、``/etc/passwd``）；
  3. ``waf_probe``：非当前技术栈的高危管理/源码/漏洞指纹探测（如 ``/.git``、``/.env``、``.php``）；
  4. ``waf_injection``：Log4Shell / 高确定性 SQL 注入睡眠与联合查询探针；
  5. ``waf_scanner_ua``：知名漏洞/目录扫描器 User-Agent 指纹。
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from urllib.parse import unquote

PROBE_EXACT_OR_SUBPATH: tuple[str, ...] = (
    "/.git",
    "/.aws",
    "/.svn",
    "/.hg",
    "/wp-admin",
    "/wp-content",
    "/wp-includes",
    "/phpmyadmin",
    "/pma",
    "/actuator",
    "/druid",
    "/nacos",
    "/solr",
    "/cgi-bin",
    "/vendor/phpunit",
    "/rest/api/1.0",
    "/boaform",
)

PROBE_PREFIXES: tuple[str, ...] = (
    "/.env",
    "/.ds_store",
    "/.htaccess",
    "/.htpasswd",
    "/wp-login.php",
    "/xmlrpc.php",
    "/eval-stdin.php",
    "/shell.php",
    "/admin.php",
    "/config.php",
)

_PROBE_SCRIPT_EXTENSIONS: tuple[str, ...] = (
    ".php",
    ".asp",
    ".aspx",
    ".jsp",
    ".jspx",
)

_SSRF_TOKENS: tuple[str, ...] = (
    "169.254.169.254",
    "metadata.google.internal",
    "100.100.100.200/latest/meta-data",
    "fd00:ec2::254",
)

_TRAVERSAL_TOKENS: tuple[str, ...] = (
    "../",
    "..\\",
    "/etc/passwd",
    "/etc/shadow",
    "/proc/self/environ",
    "win.ini",
    "boot.ini",
)

_INJECTION_LITERAL_TOKENS: tuple[str, ...] = (
    "${jndi:",
    "${lower:",
    "${upper:",
)

_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bunion\s+(?:all\s+)?select\b", re.IGNORECASE),
    re.compile(r"\binformation_schema\b", re.IGNORECASE),
    re.compile(r"\b(?:sleep|benchmark)\s*\(\s*\d+", re.IGNORECASE),
    re.compile(r"\bwaitfor\s+delay\b", re.IGNORECASE),
)

_SCANNER_UA_TOKENS: tuple[str, ...] = (
    "sqlmap",
    "nuclei",
    "nikto",
    "masscan",
    "zgrab",
    "nmap",
    "dirbuster",
    "gobuster",
    "ffuf",
    "acunetix",
    "nessus",
    "openvas",
    "wpscan",
    "netsparker",
    "havij",
    "hydra",
    "medusa",
    "jaeles",
    "feroxbuster",
)

_MAX_INSPECT_LEN = 4096


@dataclass(frozen=True)
class WafHit:
    """前置 WAF 规则命中描述。"""

    rule: str
    detail: str


def _clean_path(path: str) -> str:
    return (str(path or "/").split("?", 1)[0] or "/").strip() or "/"


def _unquote_bounded(value: str, rounds: int = 2) -> str:
    current = str(value or "")[:_MAX_INSPECT_LEN]
    for _ in range(max(1, rounds)):
        decoded = unquote(current)
        if decoded == current:
            break
        current = decoded
    return current


def is_sensitive_probe_path(path: str) -> bool:
    """判断路径是否命中高危源码/CMS/中间件探测指纹（支持 URL 解码归一）。"""
    candidates = (_clean_path(path).lower(), _clean_path(_unquote_bounded(path)).lower())
    for low in candidates:
        for prefix in PROBE_PREFIXES:
            if low.startswith(prefix):
                return True
        for base in PROBE_EXACT_OR_SUBPATH:
            if low == base or low.startswith(base + "/"):
                return True
        if not low.startswith("/.well-known/"):
            for ext in _PROBE_SCRIPT_EXTENSIONS:
                if low.endswith(ext):
                    return True
    return False


def inspect_request(
    path: str,
    query_string: str = "",
    user_agent: str = "",
    *,
    block_scanner_ua: bool = True,
) -> WafHit | None:
    """对单次请求执行轻量 WAF 检测；未命中返回 ``None``。"""
    raw_path = str(path or "/")[:_MAX_INSPECT_LEN]
    raw_qs = str(query_string or "")[:_MAX_INSPECT_LEN]
    dec_path = _unquote_bounded(raw_path)
    dec_qs = _unquote_bounded(raw_qs)

    raw_combined = f"{raw_path}?{raw_qs}".lower() if raw_qs else raw_path.lower()
    dec_combined = f"{dec_path}?{dec_qs}".lower() if dec_qs else dec_path.lower()

    for token in _SSRF_TOKENS:
        if token in dec_combined:
            return WafHit(rule="waf_ssrf", detail=token)

    for token in _TRAVERSAL_TOKENS:
        if token in raw_combined or token in dec_combined:
            return WafHit(rule="waf_traversal", detail=token)

    if is_sensitive_probe_path(raw_path) or is_sensitive_probe_path(dec_path):
        return WafHit(rule="waf_probe", detail=_clean_path(dec_path)[:128])

    for token in _INJECTION_LITERAL_TOKENS:
        if token in dec_combined:
            return WafHit(rule="waf_injection", detail=token)

    for pattern in _INJECTION_PATTERNS:
        m = pattern.search(dec_combined)
        if m is not None:
            return WafHit(rule="waf_injection", detail=m.group(0)[:64])

    if block_scanner_ua and user_agent:
        ua_low = str(user_agent)[:512].lower()
        for scanner in _SCANNER_UA_TOKENS:
            if scanner in ua_low:
                return WafHit(rule="waf_scanner_ua", detail=scanner)

    return None


__all__ = [
    "PROBE_EXACT_OR_SUBPATH",
    "PROBE_PREFIXES",
    "WafHit",
    "inspect_request",
    "is_sensitive_probe_path",
]
