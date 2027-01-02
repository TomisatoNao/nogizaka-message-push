"""Automated security guardrails enforcing AGENTS.md and shared primitives.

These fast, offline static and in-memory contract checks run inside the
non-browser unit-test CI job (~0.3s total) to prevent regressions:
  1. Deny-by-default auth coverage across all non-public FastAPI /api/* routes;
  2. AST ban on dangerous primitives in src/ (urlopen, eval, exec, shell=True, unsafe yaml.load);
  3. AST ban on raw exception interpolation in HTTP 500 responses in asgi_routes_*.py;
  4. Dockerfile / .dockerignore / docker-compose.yml / deploy_release.py alignment;
  5. Unit tests for src/security/primitives.py and src/browser_pool.py::open_isolated_page.
"""

from __future__ import annotations

import ast
import asyncio
from pathlib import Path
import re

from fastapi.testclient import TestClient
import pytest

import src.config.config as cfg
from src.browser_pool import open_isolated_page
from src.security import primitives
from src.webui_modules import auth_handlers
from src.webui_modules.asgi_app import create_fastapi_app

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"

# 明确登记的公开/认证/签名路由；其余所有 /api/* 路由在匿名状态下必须返回 401/403。
PUBLIC_OR_SELF_GUARDED_API_ROUTES: frozenset[str] = frozenset({
    "/api/health",
    "/api/health/status",
    "/api/health/live",
    "/api/auth/me",
    "/api/auth/login",
    "/api/auth/refresh",
    "/api/auth/token-session",
    "/api/auth/logout",
    "/api/themes",
    "/api/themes/starter.zip",
    "/api/themes/spa-guide.md",
    "/api/social/media/{token:path}",
})


def _iter_fastapi_routes(routes):
    for route in routes:
        orig = getattr(route, "original_router", None)
        if orig is not None and hasattr(orig, "routes"):
            yield from _iter_fastapi_routes(orig.routes)
        elif hasattr(route, "routes"):
            yield from _iter_fastapi_routes(route.routes)
        else:
            yield route


def _materialize_path(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "1", path)


def test_all_non_public_api_routes_reject_anonymous_requests(monkeypatch):
    app = create_fastapi_app()
    monkeypatch.setattr(cfg, "AUTH_ENABLED", True)
    monkeypatch.setattr(cfg, "AUTH_ARCHIVE_PUBLIC", False)
    monkeypatch.setattr(auth_handlers._auth, "has_users", lambda: True)
    monkeypatch.delenv("WEB_ADMIN_TOKEN", raising=False)
    monkeypatch.setattr(auth_handlers, "current_user", lambda _h: None)

    # 避免测试循环触发限流/访问采集 DB 写入
    from src.security import collector, limiter

    class _NoopCollector:
        def record(self, *_args, **_kwargs) -> None:
            return None

    class _AllowDecision:
        allowed = True
        status_code = 200
        reason = ""
        retry_after = None

    monkeypatch.setattr(collector, "get_collector", lambda: _NoopCollector())
    monkeypatch.setattr(limiter.get_enforcer(), "check_request", lambda *_a, **_kw: _AllowDecision())
    monkeypatch.setattr(limiter.get_enforcer(), "record_response", lambda *_a, **_kw: None)

    discovered_api_routes: list[tuple[str, str]] = []
    for route in _iter_fastapi_routes(app.routes):
        path = str(getattr(route, "path", "") or "")
        if not path.startswith("/api/"):
            continue
        methods = sorted(m for m in (getattr(route, "methods", set()) or set()) if m != "HEAD")
        for method in methods:
            discovered_api_routes.append((method, path))

    assert len(discovered_api_routes) > 50, f"Unexpectedly few API routes discovered: {len(discovered_api_routes)}"

    client = TestClient(app, raise_server_exceptions=False)
    violations: list[str] = []
    checked = 0
    for method, path in discovered_api_routes:
        if path in PUBLIC_OR_SELF_GUARDED_API_ROUTES or path.startswith("/api/archive/"):
            continue
        url = _materialize_path(path)
        headers = {"Host": "127.0.0.1"}
        if method in ("POST", "PUT", "PATCH", "DELETE"):
            headers["Origin"] = "http://127.0.0.1"
        resp = client.request(method, url, headers=headers)
        checked += 1
        if resp.status_code not in (401, 403):
            violations.append(f"{method} {path} -> HTTP {resp.status_code}")

    assert checked > 30, f"Expected >30 guarded API endpoints to be verified, checked={checked}"
    assert not violations, (
        "Found API routes that did not reject anonymous requests with 401/403:\n"
        + "\n".join(f"  - {item}" for item in violations)
    )


def test_no_forbidden_dangerous_calls_in_src():
    violations: list[str] = []
    for path in sorted(SRC_DIR.rglob("*.py")):
        rel = path.relative_to(ROOT).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if isinstance(func, ast.Name) and func.id in {"eval", "exec", "urlopen"}:
                violations.append(f"{rel}:{node.lineno}: forbidden {func.id}() call")
            elif isinstance(func, ast.Attribute):
                if func.attr == "urlopen":
                    violations.append(f"{rel}:{node.lineno}: forbidden .urlopen() call; use download_url_bounded")
                elif func.attr == "load" and isinstance(func.value, ast.Name) and func.value.id == "yaml":
                    has_safe_loader = any(
                        kw.arg == "Loader" and "Safe" in ast.dump(kw.value)
                        for kw in node.keywords
                    )
                    if not has_safe_loader:
                        violations.append(f"{rel}:{node.lineno}: yaml.load() without SafeLoader")
                elif (
                    isinstance(func.value, ast.Name)
                    and func.value.id == "subprocess"
                    and any(
                        kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True
                        for kw in node.keywords
                    )
                ):
                    violations.append(f"{rel}:{node.lineno}: subprocess.{func.attr}(..., shell=True)")

    assert not violations, "Forbidden dangerous calls found in src/:\n" + "\n".join(f"  - {v}" for v in violations)


def _is_status_500_call(node: ast.Call) -> bool:
    func = node.func
    fname = func.id if isinstance(func, ast.Name) else (func.attr if isinstance(func, ast.Attribute) else "")
    if fname not in {"json_response", "JSONResponse"}:
        return False
    if len(node.args) >= 2 and isinstance(node.args[1], ast.Constant) and node.args[1].value == 500:
        return True
    return any(
        kw.arg in {"status_code", "status"} and isinstance(kw.value, ast.Constant) and kw.value.value == 500
        for kw in node.keywords
    )


def _leaks_exc_var(node: ast.AST, exc_name: str) -> bool:
    for sub in ast.walk(node):
        if isinstance(sub, ast.FormattedValue):
            if isinstance(sub.value, ast.Name) and sub.value.id == exc_name:
                return True
            if (
                isinstance(sub.value, ast.Call)
                and isinstance(sub.value.func, ast.Name)
                and sub.value.func.id == "str"
                and sub.value.args
                and isinstance(sub.value.args[0], ast.Name)
                and sub.value.args[0].id == exc_name
            ):
                return True
        elif (
            isinstance(sub, ast.Call)
            and isinstance(sub.func, ast.Name)
            and sub.func.id == "str"
            and sub.args
            and isinstance(sub.args[0], ast.Name)
            and sub.args[0].id == exc_name
        ):
            return True
    return False


def test_asgi_routes_do_not_leak_raw_exception_in_500_responses():
    violations: list[str] = []
    for path in sorted((SRC_DIR / "webui_modules").glob("asgi_routes_*.py")):
        rel = path.relative_to(ROOT).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
        for node in ast.walk(tree):
            if not isinstance(node, ast.ExceptHandler) or not node.name:
                continue
            exc_name = node.name
            for stmt in node.body:
                for sub in ast.walk(stmt):
                    if isinstance(sub, ast.Call) and _is_status_500_call(sub) and _leaks_exc_var(sub, exc_name):
                        violations.append(f"{rel}:{sub.lineno}: raw exception '{exc_name}' leaked in HTTP 500 response")

    assert not violations, (
        "Found raw exception interpolation in HTTP 500 responses:\n"
        + "\n".join(f"  - {v}" for v in violations)
    )


def test_docker_and_deploy_security_contracts():
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert not re.search(r"(?m)^\s*COPY\s+config/?\s+", dockerfile), (
        "Dockerfile must not COPY the entire config/ directory; copy only example/schema templates."
    )

    dockerignore_lines = {
        line.strip()
        for line in (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    }
    assert "config/config.json" in dockerignore_lines, ".dockerignore must exclude config/config.json"
    assert ".env" in dockerignore_lines, ".dockerignore must exclude .env"

    compose_text = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    compose_vars: set[str] = set()
    for line in compose_text.splitlines():
        code = line.split("#", 1)[0]
        compose_vars.update(re.findall(r"\$\{([A-Za-z_][A-Za-z0-9_]*)", code))

    deploy_text = (ROOT / "tools" / "deploy_release.py").read_text(encoding="utf-8")
    m = re.search(r"grep -Ev '\^\(([^)]+)\)\$'", deploy_text)
    assert m is not None, "Could not locate Compose variable allowlist regex in tools/deploy_release.py"
    allowed_vars = set(m.group(1).split("|"))
    extra = sorted(compose_vars - allowed_vars)
    assert not extra, f"docker-compose.yml uses variables missing from deploy_release.py allowlist: {extra}"


def test_safe_resolve_path(tmp_path: Path):
    base = tmp_path / "root"
    sub = base / "sub"
    sub.mkdir(parents=True)
    ok_file = sub / "photo.jpg"
    ok_file.write_bytes(b"ok")
    hidden_file = base / ".env"
    hidden_file.write_text("SECRET=1", encoding="utf-8")
    outside = tmp_path / "outside.jpg"
    outside.write_bytes(b"nope")

    assert primitives.safe_resolve_path(base, "sub/photo.jpg", allowed_exts={".jpg", ".png"}) == ok_file.resolve()
    assert primitives.safe_resolve_path(base, "sub/photo.jpg", allowed_exts={".png"}) is None
    assert primitives.safe_resolve_path(base, "../outside.jpg") is None
    assert primitives.safe_resolve_path(base, "..\\outside.jpg") is None
    assert primitives.safe_resolve_path(base, "/etc/passwd") is None
    assert primitives.safe_resolve_path(base, "C:/Windows/win.ini") is None
    assert primitives.safe_resolve_path(base, ".env") is None
    assert primitives.safe_resolve_path(base, "sub/photo.jpg\x00.png") is None
    assert primitives.safe_resolve_path(base, "") is None

    link = base / "link.jpg"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("symlinks not permitted in this environment")
    assert primitives.safe_resolve_path(base, "link.jpg") is None


def test_validate_outbound_url_and_metadata():
    assert primitives.is_cloud_metadata_host("169.254.169.254")
    assert primitives.is_cloud_metadata_host("http://169.254.169.254/latest/meta-data/")
    assert primitives.is_cloud_metadata_host("http://[fd00:ec2::254]/")
    assert primitives.is_cloud_metadata_host("metadata.google.internal.")
    assert not primitives.is_cloud_metadata_host("https://www.nogizaka46.com/")

    assert primitives.validate_outbound_url("https://www.nogizaka46.com/img.jpg", allow_private_ips=False)
    for bad in (
        "",
        "file:///etc/passwd",
        "ftp://example.com/a",
        "https://user:pass@example.com/",
        "http://169.254.169.254/latest/meta-data/",
        "http://metadata.google.internal/computeMetadata/v1/",
        "http://127.0.0.1:8080/internal",
        "http://localhost/admin",
        "http://10.0.0.1/secret",
        "http://192.168.1.1/",
        "http://[::1]/",
    ):
        with pytest.raises(ValueError):
            primitives.validate_outbound_url(bad, allow_private_ips=False)


def test_open_isolated_page_blocks_external_http_and_closes():
    events: list[str] = []
    captured_handler = {}

    class _FakeRoute:
        def __init__(self, url: str) -> None:
            self.request = type("Req", (), {"url": url})()

        async def abort(self) -> str:
            return "aborted"

        async def continue_(self) -> str:
            return "continued"

    class _FakePage:
        async def route(self, pattern: str, handler) -> None:
            assert pattern == "**/*"
            captured_handler["fn"] = handler

        async def close(self) -> None:
            events.append("page_closed")

    class _FakeContext:
        async def new_page(self) -> _FakePage:
            return _FakePage()

        async def close(self) -> None:
            events.append("context_closed")

    class _FakeBrowser:
        async def new_context(self, **kwargs) -> _FakeContext:
            assert kwargs.get("device_scale_factor") == 2
            return _FakeContext()

    async def _run() -> None:
        async with open_isolated_page(_FakeBrowser(), viewport={"width": 680, "height": 200}, device_scale_factor=2):
            fn = captured_handler["fn"]
            assert await fn(_FakeRoute("https://evil.example/ssrf")) == "aborted"
            assert await fn(_FakeRoute("http://169.254.169.254/")) == "aborted"
            assert await fn(_FakeRoute("file:///tmp/card.html")) == "continued"
            assert await fn(_FakeRoute("data:image/png;base64,abc")) == "continued"

    asyncio.run(_run())
    assert events == ["page_closed", "context_closed"]
