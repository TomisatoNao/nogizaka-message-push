"""src/webui_modules/router.py — WebUI 声明式路由表与统一请求中间件。

提供精确路径与前缀路由注册，以及统一的鉴权（``need_auth`` / ``need_admin``）
和 JSON 请求体解析短路机制（解析失败时直接终止，从机制上杜绝双份 HTTP 响应）。
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class RouteSpec:
    """单条声明式路由规格。"""

    method: str
    path: str
    handler_fn: Callable[..., Any]
    is_prefix: bool = False
    need_auth: bool = False
    need_admin: bool | None = None
    parse_json: bool = False


class RouteTable:
    """轻量零依赖 HTTP 路由分发器。"""

    def __init__(self) -> None:
        self._exact: dict[tuple[str, str], RouteSpec] = {}
        self._prefixes: dict[str, list[RouteSpec]] = {}

    def add(
        self,
        method: str,
        paths: str | Iterable[str],
        handler_fn: Callable[..., Any],
        *,
        need_auth: bool = False,
        need_admin: bool | None = None,
        parse_json: bool = False,
    ) -> None:
        """注册一个或多个精确路径路由。"""
        m = method.upper()
        path_list = [paths] if isinstance(paths, str) else list(paths)
        for p in path_list:
            self._exact[(m, p)] = RouteSpec(
                method=m,
                path=p,
                handler_fn=handler_fn,
                is_prefix=False,
                need_auth=need_auth,
                need_admin=need_admin,
                parse_json=parse_json,
            )

    def add_prefix(
        self,
        method: str,
        prefix: str,
        handler_fn: Callable[..., Any],
        *,
        need_auth: bool = False,
        need_admin: bool | None = None,
        parse_json: bool = False,
    ) -> None:
        """注册前缀匹配路由（按注册顺序优先匹配）。"""
        m = method.upper()
        self._prefixes.setdefault(m, []).append(
            RouteSpec(
                method=m,
                path=prefix,
                handler_fn=handler_fn,
                is_prefix=True,
                need_auth=need_auth,
                need_admin=need_admin,
                parse_json=parse_json,
            )
        )

    def match(self, method: str, path: str) -> tuple[RouteSpec, str] | None:
        """查找匹配路由，返回 ``(RouteSpec, sub_path)``；未命中返回 ``None``。"""
        m = method.upper()
        exact = self._exact.get((m, path))
        if exact is not None:
            return exact, ""
        for spec in self._prefixes.get(m, ()):
            if path.startswith(spec.path):
                return spec, path[len(spec.path):]
        return None

    def dispatch(self, method: str, path: str, handler: Any) -> bool:
        """执行路由匹配、统一中间件校验与处理函数调用；命中返回 True。"""
        matched = self.match(method, path)
        if matched is None:
            return False

        spec, sub = matched
        if spec.need_admin is not None:
            if not handler._guard(need_admin=spec.need_admin):
                return True
        elif spec.need_auth:
            if not handler._check_auth():
                return True

        if spec.parse_json:
            body = handler._read_body_json()
            if body is None:
                return True
            if spec.is_prefix:
                spec.handler_fn(handler, sub, body)
            else:
                spec.handler_fn(handler, body)
            return True

        if spec.is_prefix:
            spec.handler_fn(handler, sub)
        else:
            spec.handler_fn(handler)
        return True
