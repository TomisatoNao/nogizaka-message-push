"""Tests for Task 2: tamper-proof right-to-left real IP resolver & diagnostics."""
from __future__ import annotations

import pytest

from src.security import IPResolutionSettings, SecuritySettings, reload_security_config
from src.security.ip_resolver import (
    ResolvedClientIP,
    build_ip_diagnostic,
    resolve_client_ip,
)


@pytest.fixture(autouse=True)
def _restore_security_state(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("WEBUI_PROXY_SECRET", raising=False)
    yield
    reload_security_config(None)


def test_rightmost_xff_defeats_leftmost_spoofing():
    # Client spoofed 1.2.3.4 on the left; Lucky (172.20.0.1) appended real client 70.41.3.18
    res = resolve_client_ip(
        {"X-Forwarded-For": "1.2.3.4, 70.41.3.18"},
        ("172.20.0.1", 50000),
    )
    assert isinstance(res, ResolvedClientIP)
    assert res.ip == "70.41.3.18"
    assert res.peer_ip == "172.20.0.1"
    assert res.peer_trusted is True
    assert res.source == "x_forwarded_for"


def test_proxy_secret_mismatch_falls_back_to_lan_peer_ip(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("WEBUI_PROXY_SECRET", "lucky-secret-xyz")
    res = resolve_client_ip(
        {"X-Forwarded-For": "8.8.8.8", "X-Real-IP": "8.8.8.8"},
        ("192.168.1.88", 51234),
    )
    assert res.ip == "192.168.1.88"
    assert res.source == "peer"
    assert res.peer_trusted is True
    assert res.secret_configured is True
    assert res.secret_matched is False

    ok = resolve_client_ip(
        {"X-Real-IP": "198.51.100.22", "X-Proxy-Secret": "lucky-secret-xyz"},
        ("172.17.0.2", 51234),
    )
    assert ok.ip == "198.51.100.22"
    assert ok.source == "x_real_ip"
    assert ok.secret_configured is True
    assert ok.secret_matched is True
    assert "X-Proxy-Secret" not in ok.raw_headers
    assert "lucky-secret-xyz" not in str(ok.raw_headers)


def test_normalize_ipv4_mapped_and_ports():
    res = resolve_client_ip(
        {"X-Forwarded-For": "[2001:db8::1]:443, ::ffff:10.0.0.5"},
        ("::ffff:172.17.0.1", 9000),
    )
    assert res.peer_ip == "172.17.0.1"
    assert res.peer_trusted is True
    assert res.ip == "2001:db8::1"
    assert res.source == "x_forwarded_for"

    # Port-suffixed IPv4 in X-Forwarded-For and X-Real-IP
    res_v4_port = resolve_client_ip(
        {"X-Forwarded-For": "1.1.1.1, 203.0.113.9:51234"},
        ("172.17.0.1", 9000),
    )
    assert res_v4_port.ip == "203.0.113.9"
    assert res_v4_port.source == "x_forwarded_for"


def test_untrusted_peer_ignores_forwarded_headers_and_warns_diagnostic():
    res = resolve_client_ip(
        {
            "X-Forwarded-For": "198.51.100.77",
            "X-Real-IP": "198.51.100.88",
            "CF-Connecting-IP": "198.51.100.99",
            "X-Forwarded-Proto": "https",
        },
        ("203.0.113.5", 43210),
    )
    assert res.ip == "203.0.113.5"
    assert res.peer_ip == "203.0.113.5"
    assert res.peer_trusted is False
    assert res.source == "peer"

    diag = build_ip_diagnostic(res)
    assert diag["peer_ip"] == "203.0.113.5"
    assert diag["peer_trusted"] is False
    assert diag["resolved_ip"] == "203.0.113.5"
    assert diag["resolution_source"] == "peer"
    assert diag["raw_headers"]["X-Forwarded-For"] == "198.51.100.77"
    assert diag["raw_headers"]["X-Forwarded-Proto"] == "https"
    assert diag["warnings"], "Expected diagnostic warning for untrusted peer"
    assert any("trusted_proxies" in w or "可信" in w for w in diag["warnings"])


def test_diagnostic_warns_on_secret_mismatch_and_never_leaks_secret(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("WEBUI_PROXY_SECRET", "top-secret-value")
    res = resolve_client_ip(
        {
            "X-Forwarded-For": "70.41.3.18",
            "X-Proxy-Secret": "wrong-secret",
            "X-Forwarded-Proto": "https",
        },
        ("172.17.0.1", 5555),
    )
    diag = build_ip_diagnostic(res)
    assert diag["peer_trusted"] is True
    assert diag["secret_configured"] is True
    assert diag["secret_matched"] is False
    assert diag["resolved_ip"] == "172.17.0.1"
    assert diag["resolution_source"] == "peer"
    assert "X-Proxy-Secret" not in diag["raw_headers"]
    assert "wrong-secret" not in str(diag)
    assert "top-secret-value" not in str(diag)
    assert any("WEBUI_PROXY_SECRET" in w or "密钥" in w for w in diag["warnings"])


def test_header_mode_x_real_ip_and_cf_connecting_ip():
    settings_real = SecuritySettings(
        ip_resolution=IPResolutionSettings(header_mode="x_real_ip")
    )
    # Uses X-Real-IP
    ok_real = resolve_client_ip(
        {"X-Real-IP": "203.0.113.9:51234", "X-Forwarded-For": "70.41.3.18"},
        ("172.17.0.1", 8080),
        settings=settings_real,
    )
    assert ok_real.ip == "203.0.113.9"
    assert ok_real.source == "x_real_ip"

    # Does NOT fall back to X-Forwarded-For when header_mode="x_real_ip"
    miss_real = resolve_client_ip(
        {"X-Forwarded-For": "70.41.3.18"},
        ("172.17.0.1", 8080),
        settings=settings_real,
    )
    assert miss_real.ip == "172.17.0.1"
    assert miss_real.source == "peer"

    # header_mode="auto" with trust_cf_header=True prefers CF-Connecting-IP
    settings_cf_auto = SecuritySettings(
        ip_resolution=IPResolutionSettings(header_mode="auto", trust_cf_header=True)
    )
    ok_cf = resolve_client_ip(
        {
            "CF-Connecting-IP": "198.51.100.66",
            "X-Real-IP": "198.51.100.22",
            "X-Forwarded-For": "70.41.3.18",
        },
        ("172.17.0.1", 8080),
        settings=settings_cf_auto,
    )
    assert ok_cf.ip == "198.51.100.66"
    assert ok_cf.source == "cf_connecting_ip"

    # When trust_cf_header=False in auto mode, CF-Connecting-IP is ignored
    settings_no_cf = SecuritySettings(
        ip_resolution=IPResolutionSettings(header_mode="auto", trust_cf_header=False)
    )
    no_cf = resolve_client_ip(
        {"CF-Connecting-IP": "198.51.100.66", "X-Forwarded-For": "70.41.3.18"},
        ("172.17.0.1", 8080),
        settings=settings_no_cf,
    )
    assert no_cf.ip == "70.41.3.18"
    assert no_cf.source == "x_forwarded_for"

    # Explicit header_mode="cf_connecting_ip"
    settings_cf_mode = SecuritySettings(
        ip_resolution=IPResolutionSettings(header_mode="cf_connecting_ip")
    )
    explicit_cf = resolve_client_ip(
        {"CF-Connecting-IP": "2001:db8::9", "X-Real-IP": "198.51.100.22"},
        ("172.17.0.1", 8080),
        settings=settings_cf_mode,
    )
    assert explicit_cf.ip == "2001:db8::9"
    assert explicit_cf.source == "cf_connecting_ip"


def test_multi_hop_trusted_hops_and_all_trusted_fallback():
    settings_2_hops = SecuritySettings(
        ip_resolution=IPResolutionSettings(header_mode="x_forwarded_for", trusted_hops=2)
    )
    # 198.51.100.10 is the outer CDN/proxy hop (unlisted in trusted_proxies),
    # skipped via trusted_hops=2; 203.0.113.9:51234 is the real client.
    res = resolve_client_ip(
        {"X-Forwarded-For": "1.2.3.4, 203.0.113.9:51234, 198.51.100.10"},
        ("172.17.0.1", 8080),
        settings=settings_2_hops,
    )
    assert res.ip == "203.0.113.9"
    assert res.source == "x_forwarded_for"

    # If all entries are skipped or trusted proxies, safely fall back to peer_ip
    res_all_trusted = resolve_client_ip(
        {"X-Forwarded-For": "127.0.0.1, 10.0.0.2, 172.17.0.5"},
        ("172.17.0.1", 8080),
        settings=settings_2_hops,
    )
    assert res_all_trusted.ip == "172.17.0.1"
    assert res_all_trusted.source == "peer"
    diag = build_ip_diagnostic(res_all_trusted)
    assert diag["warnings"]


def test_supports_asgi_raw_headers_case_insensitive_headers_and_invalid_peer():
    from src.webui_modules.asgi_app import _CaseInsensitiveHeaders

    # ASGI raw_headers list[tuple[bytes, bytes]] with multiple XFF lines
    raw_asgi = [
        (b"x-forwarded-for", b"1.2.3.4"),
        (b"x-forwarded-for", b"70.41.3.18, 10.0.0.8"),
        (b"x-proxy-secret", b"custom-sec"),
    ]
    res_asgi = resolve_client_ip(
        raw_asgi,
        ("172.20.0.1", 50000),
        proxy_secret="custom-sec",
    )
    assert res_asgi.ip == "70.41.3.18"
    assert res_asgi.secret_matched is True
    assert res_asgi.raw_headers["X-Forwarded-For"] == "1.2.3.4, 70.41.3.18, 10.0.0.8"

    # _CaseInsensitiveHeaders
    ci_headers = _CaseInsensitiveHeaders([
        (b"x-real-ip", b"203.0.113.9:51234"),
        (b"x-forwarded-proto", b"https"),
    ])
    res_ci = resolve_client_ip(ci_headers, ("127.0.0.1", 40000))
    assert res_ci.ip == "203.0.113.9"
    assert res_ci.source == "x_real_ip"
    assert res_ci.raw_headers["X-Forwarded-Proto"] == "https"

    # Invalid/missing client_address
    res_invalid = resolve_client_ip({"X-Forwarded-For": "70.41.3.18"}, None)
    assert res_invalid.ip == "?"
    assert res_invalid.peer_ip == "?"
    assert res_invalid.peer_trusted is False
    assert res_invalid.source == "peer"
