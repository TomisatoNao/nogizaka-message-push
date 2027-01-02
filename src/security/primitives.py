"""src/security/primitives.py — 共享安全默认原语（路径穿越防护、SSRF/云元数据校验、有界下载）。

所有涉及以下高危边界的新代码与重构应优先复用本模块，避免各业务 handler 重复手写校验：
  1. ``safe_resolve_path``：用户可控相对路径的安全解析（防 ``..``、绝对路径、隐藏段、软链越界与非法后缀）；
  2. ``is_cloud_metadata_host`` / ``validate_outbound_url``：统一出站 URL 与云元数据/私网校验；
  3. ``download_url_bounded``：基于 ``httpx`` 的有界流式下载（强制校验跳转前后 URL 与最大字节数）。
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
import ipaddress
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

import httpx

CLOUD_METADATA_HOSTS: frozenset[str] = frozenset({
    "169.254.169.254",
    "169.254.170.2",
    "100.100.100.200",
    "fd00:ec2::254",
    "metadata.google.internal",
    "metadata.goog",
    "metadata.azure.com",
})


def _extract_hostname(host_or_url: object) -> str:
    text = str(host_or_url or "").strip()
    if not text:
        return ""
    if "://" in text:
        try:
            host = urlsplit(text).hostname or ""
        except ValueError:
            return ""
    else:
        host = text
        if host.startswith("[") and host.endswith("]"):
            host = host[1:-1]
    return host.strip().lower().rstrip(".")


def is_cloud_metadata_host(host_or_url: object) -> bool:
    """判断给定主机名、IP 或完整 URL 是否指向已知云元数据服务地址。"""
    host = _extract_hostname(host_or_url)
    if not host:
        return False
    return host in CLOUD_METADATA_HOSTS


def safe_resolve_path(
    root: Path,
    rel: str | Path,
    *,
    allowed_exts: Collection[str] | None = None,
    reject_hidden: bool = True,
    reject_symlinks: bool = True,
) -> Path | None:
    """在 ``root`` 目录内安全解析相对路径，任何越界/软链/隐藏段/非法后缀均返回 ``None``。"""
    raw = str(rel or "")
    if not raw or "\x00" in raw:
        return None
    normalized = raw.replace("\\", "/")
    if normalized.startswith("/") or (len(normalized) >= 2 and normalized[1] == ":" and normalized[0].isalpha()):
        return None

    posix_rel = PurePosixPath(normalized)
    if posix_rel.is_absolute():
        return None
    parts = [p for p in posix_rel.parts if p and p != "."]
    if not parts:
        return None
    for part in parts:
        if part == "..":
            return None
        if reject_hidden and part.startswith("."):
            return None

    try:
        resolved_root = root.resolve()
        current = root
        if reject_symlinks:
            for part in parts:
                current = current / part
                if current.is_symlink():
                    return None
        else:
            current = root.joinpath(*parts)
        resolved = current.resolve()
        if not resolved.is_relative_to(resolved_root):
            return None
    except (OSError, ValueError):
        return None

    if allowed_exts is not None:
        allowed_norm = {
            ext.lower() if ext.startswith(".") else f".{ext.lower()}"
            for ext in allowed_exts
        }
        if resolved.suffix.lower() not in allowed_norm:
            return None

    return resolved


def validate_outbound_url(
    url: object,
    *,
    allow_private_ips: bool = True,
    allowed_schemes: Collection[str] = ("http", "https"),
    allowed_hosts: Collection[str] | None = None,
    reject_userinfo: bool = True,
    max_length: int = 4096,
) -> str:
    """校验出站 URL 是否符合安全边界，违规时抛出 ``ValueError``。"""
    text = str(url or "").strip()
    if not text:
        raise ValueError("URL 不能为空")
    if len(text) > max_length:
        raise ValueError(f"URL 长度超过上限 ({max_length})")

    try:
        parsed = urlsplit(text)
        scheme = parsed.scheme.lower()
        hostname = (parsed.hostname or "").lower().rstrip(".")
    except ValueError as exc:
        raise ValueError("URL 格式无效") from exc

    schemes_norm = {s.lower() for s in allowed_schemes}
    if scheme not in schemes_norm:
        raise ValueError(f"不支持的 URL 协议: {scheme or 'empty'}")
    if not hostname:
        raise ValueError("URL 缺少主机名")
    if reject_userinfo and (parsed.username or parsed.password):
        raise ValueError("URL 不允许包含用户名或密码")
    if is_cloud_metadata_host(hostname):
        raise ValueError("禁止访问云元数据地址")

    if allowed_hosts is not None:
        hosts_norm = {h.strip().lower().rstrip(".") for h in allowed_hosts if h and h.strip()}
        if hostname not in hosts_norm:
            raise ValueError(f"不允许的目标主机: {hostname}")

    if not allow_private_ips:
        if hostname == "localhost" or hostname.endswith(".localhost"):
            raise ValueError("禁止访问本地回环地址")
        try:
            addr = ipaddress.ip_address(hostname)
        except ValueError:
            addr = None
        if addr is not None:
            if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
                addr = addr.ipv4_mapped
            if (
                addr.is_loopback
                or addr.is_private
                or addr.is_link_local
                or addr.is_multicast
                or addr.is_unspecified
                or addr.is_reserved
            ):
                raise ValueError(f"禁止访问内网或保留 IP 地址: {hostname}")

    return text


def download_url_bounded(
    url: str,
    *,
    max_bytes: int = 10 * 1024 * 1024,
    timeout: float = 10.0,
    headers: Mapping[str, str] | None = None,
    allow_private_ips: bool = False,
    allowed_hosts: Collection[str] | None = None,
    follow_redirects: bool = True,
) -> bytes:
    """基于 ``httpx`` 的有界流式 GET 下载，校验初始与跳转后 URL 并限制最大字节数。"""
    clean_url = validate_outbound_url(
        url,
        allow_private_ips=allow_private_ips,
        allowed_hosts=allowed_hosts,
    )
    if max_bytes <= 0:
        raise ValueError("max_bytes 必须为正整数")

    with httpx.Client(timeout=timeout, follow_redirects=follow_redirects) as client:
        with client.stream("GET", clean_url, headers=dict(headers) if headers else None) as resp:
            resp.raise_for_status()
            validate_outbound_url(
                str(resp.url),
                allow_private_ips=allow_private_ips,
                allowed_hosts=allowed_hosts,
            )
            chunks: list[bytes] = []
            total = 0
            for chunk in resp.iter_bytes():
                if not chunk:
                    continue
                total += len(chunk)
                if total > max_bytes:
                    raise ValueError(f"响应体超过最大允许大小 ({max_bytes} 字节)")
                chunks.append(chunk)
            return b"".join(chunks)


__all__ = [
    "CLOUD_METADATA_HOSTS",
    "download_url_bounded",
    "is_cloud_metadata_host",
    "safe_resolve_path",
    "validate_outbound_url",
]
