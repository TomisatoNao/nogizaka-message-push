"""Resilient synchronous HTTP client for social fetchers and probe APIs.

Provides two protections over bare ``httpx.Client(proxy=...)``:
1. Cleans up failed HTTP CONNECT/TLS tunnel connections in sync ``httpcore.HTTPProxy``
   (mirroring ``src/proxy_transport.py`` for the async pool).
2. Retries transient proxy/TLS read/connect errors (such as
   ``SSL: UNEXPECTED_EOF_WHILE_READING``) for idempotent requests (GET/HEAD).
"""

from __future__ import annotations

import logging
import random
import ssl
import time
from typing import Any

import httpcore
import httpx
from httpcore._sync.http_proxy import ForwardHTTPConnection, TunnelHTTPConnection

log = logging.getLogger("collink")

_IDEMPOTENT_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
_TRANSIENT_ERRORS = (
    httpx.ConnectError,
    httpx.ReadError,
    httpx.RemoteProtocolError,
    ssl.SSLError,
    OSError,
)


def _close_tunnel_safely(conn: TunnelHTTPConnection) -> None:
    try:
        conn.close()
    except Exception as cleanup_error:
        log.debug(
            "sync proxy tunnel cleanup failed: %s",
            type(cleanup_error).__name__,
        )


class _SyncClosingTunnelConnection(TunnelHTTPConnection):
    def handle_request(self, request: httpcore.Request) -> httpcore.Response:
        try:
            return super().handle_request(request)
        except BaseException:
            if not self._connected:
                _close_tunnel_safely(self)
            raise


class _SyncClosingHTTPProxy(httpcore.HTTPProxy):
    def create_connection(self, origin: httpcore.Origin):
        if origin.scheme == b"http":
            return ForwardHTTPConnection(
                proxy_origin=self._proxy_url.origin,
                proxy_headers=self._proxy_headers,
                remote_origin=origin,
                keepalive_expiry=self._keepalive_expiry,
                network_backend=self._network_backend,
                proxy_ssl_context=self._proxy_ssl_context,
            )
        return _SyncClosingTunnelConnection(
            proxy_origin=self._proxy_url.origin,
            proxy_headers=self._proxy_headers,
            remote_origin=origin,
            ssl_context=self._ssl_context,
            proxy_ssl_context=self._proxy_ssl_context,
            keepalive_expiry=self._keepalive_expiry,
            http1=self._http1,
            http2=self._http2,
            network_backend=self._network_backend,
        )


class SyncClosingHTTPProxyTransport(httpx.HTTPTransport):
    """Sync HTTP proxy transport that closes failed CONNECT/TLS tunnels cleanly."""

    def __init__(self, **kwargs: Any):
        super().__init__(**kwargs)
        pool = self._pool
        if not isinstance(pool, httpcore.HTTPProxy):
            return
        self._pool = _SyncClosingHTTPProxy(
            proxy_url=pool._proxy_url,
            proxy_headers=pool._proxy_headers,
            ssl_context=pool._ssl_context,
            proxy_ssl_context=pool._proxy_ssl_context,
            max_connections=pool._max_connections,
            max_keepalive_connections=pool._max_keepalive_connections,
            keepalive_expiry=pool._keepalive_expiry,
            http1=pool._http1,
            http2=pool._http2,
            network_backend=pool._network_backend,
        )


def _is_retryable_network_error(exc: BaseException) -> bool:
    if isinstance(exc, (httpx.ConnectError, httpx.ReadError, httpx.RemoteProtocolError, ssl.SSLError)):
        return True
    if isinstance(exc, OSError):
        msg = str(exc).upper()
        return any(
            token in msg
            for token in (
                "UNEXPECTED_EOF",
                "EOF OCCURRED",
                "RESET BY PEER",
                "CONNECTION RESET",
                "BROKEN PIPE",
                "SSL",
            )
        )
    return False


class SocialHttpClient(httpx.Client):
    """``httpx.Client`` subclass with transient TLS/proxy retry for idempotent requests."""

    def __init__(
        self,
        *,
        retries: int = 2,
        retry_backoff: float = 0.35,
        **kwargs: Any,
    ):
        self._retries = max(0, int(retries))
        self._retry_backoff = max(0.0, float(retry_backoff))
        super().__init__(**kwargs)

    def request(self, method: str, url: Any, **kwargs: Any) -> httpx.Response:  # type: ignore[override]
        upper_method = str(method or "GET").upper()
        max_attempts = (self._retries + 1) if upper_method in _IDEMPOTENT_METHODS else 1
        last_exc: BaseException | None = None
        for attempt in range(max_attempts):
            try:
                return super().request(method, url, **kwargs)
            except _TRANSIENT_ERRORS as exc:
                last_exc = exc
                if attempt >= max_attempts - 1 or not _is_retryable_network_error(exc):
                    raise
                if self._retry_backoff > 0:
                    delay = self._retry_backoff * (attempt + 1) * random.uniform(0.75, 1.25)  # nosec B311
                    time.sleep(delay)
        assert last_exc is not None  # pragma: no cover
        raise last_exc


def new_social_http_client(
    *,
    proxy: str | None = None,
    retries: int = 2,
    retry_backoff: float = 0.35,
    **kwargs: Any,
) -> SocialHttpClient:
    """Create a ``SocialHttpClient`` configured with sync proxy tunnel cleanup."""
    clean_proxy = str(proxy or "").strip() or None
    if clean_proxy and "mounts" not in kwargs:
        try:
            scheme = httpx.URL(clean_proxy).scheme
        except Exception:
            scheme = ""
        if scheme in ("http", "https"):
            transport_kwargs: dict[str, Any] = {
                "proxy": clean_proxy,
                "trust_env": kwargs.get("trust_env", True),
            }
            if "limits" in kwargs:
                transport_kwargs["limits"] = kwargs["limits"]
            if "verify" in kwargs:
                transport_kwargs["verify"] = kwargs["verify"]
            try:
                kwargs["mounts"] = {
                    "all://": SyncClosingHTTPProxyTransport(**transport_kwargs)
                }
            except Exception as exc:
                log.debug("Falling back to default httpx proxy transport: %s", type(exc).__name__)
    return SocialHttpClient(
        proxy=clean_proxy,
        retries=retries,
        retry_backoff=retry_backoff,
        **kwargs,
    )


__all__ = [
    "SocialHttpClient",
    "SyncClosingHTTPProxyTransport",
    "new_social_http_client",
]
