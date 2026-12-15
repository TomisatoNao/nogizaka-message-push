"""Automated architecture contract guardrails (docs/architecture-refactoring-plan.md).

Strictly enforces binary, objective, unambiguous architectural red lines enabled
by completed refactoring phases (Rules #1, #2, #3). Subjective metrics such as
file length, method count, or total lazy imports are intentionally excluded.
"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"


def _iter_imported_modules(path: Path) -> list[tuple[int, str]]:
    """Return all internal module targets imported anywhere (top-level or in-function)."""
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(path))
    rel = path.relative_to(ROOT).as_posix()
    pkg_parts = rel[:-3].replace("/", ".").split(".")
    if not rel.endswith("__init__.py"):
        pkg_parts = pkg_parts[:-1]

    imports: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom):
            if node.level > 0:
                base_parts = pkg_parts[: max(0, len(pkg_parts) - node.level + 1)]
                base = ".".join(base_parts)
                target = f"{base}.{node.module}" if node.module else base
            else:
                target = node.module or ""
            imports.append((node.lineno, target))
            # Handle `from src import notifier` style imports
            if target == "src":
                for alias in node.names:
                    imports.append((node.lineno, f"src.{alias.name}"))
    return imports


def test_rule1_card_renderers_do_not_call_raw_chromium_launch():
    targets = (
        SRC_DIR / "blog_card_renderer.py",
        SRC_DIR / "social" / "card_renderer.py",
    )
    violations: list[str] = []
    for path in targets:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if (
                isinstance(func, ast.Attribute)
                and func.attr == "launch"
                and isinstance(func.value, ast.Attribute)
                and func.value.attr == "chromium"
            ):
                violations.append(
                    f"{path.relative_to(ROOT).as_posix()}:{node.lineno}: direct chromium.launch(); use src.browser_pool"
                )

    assert not violations, (
        "Card renderers must reuse src/browser_pool.py instead of calling chromium.launch():\n"
        + "\n".join(f"  - {v}" for v in violations)
    )


def test_rule2_archive_data_layer_does_not_import_webui():
    files = [SRC_DIR / "archive_query.py", *sorted((SRC_DIR / "archive_modules").glob("*.py"))]
    violations: list[str] = []
    for path in files:
        for lineno, mod in _iter_imported_modules(path):
            if mod == "src.webui" or mod.startswith("src.webui_modules"):
                violations.append(f"{path.relative_to(ROOT).as_posix()}:{lineno}: imports {mod}")

    assert not violations, (
        "Archive data layer must not reverse-depend on WebUI modules:\n"
        + "\n".join(f"  - {v}" for v in violations)
    )


_CONFIG_MIGRATION_ALLOWLIST: frozenset[str] = frozenset({
    "src/app.py",
    "src/app_modules/daily_summary.py",
    "src/app_modules/message_worker.py",
    "src/archive.py",
    "src/archive_modules/io_utils.py",
    "src/archive_modules/media.py",
    "src/archive_tasks.py",
    "src/audit.py",
    "src/config/credentials.py",
    "src/config/watcher.py",
    "src/dedup.py",
    "src/fetcher.py",
    "src/http_pool.py",
    "src/logger.py",
    "src/member_directory.py",
    "src/notifier.py",
    "src/platforms/napcat.py",
    "src/platforms/napcat_chat.py",
    "src/platforms/napcat_commands.py",
    "src/platforms/napcat_listener.py",
    "src/platforms/napcat_session.py",
    "src/platforms/qq_official.py",
    "src/platforms/qq_official_client.py",
    "src/platforms/qq_official_media.py",
    "src/platforms/tgbot.py",
    "src/qq_commands.py",
    "src/qq_openid.py",
    "src/route_diagnostics.py",
    "src/social/downloader.py",
    "src/social/fetchers/instagram_fetcher.py",
    "src/social/fetchers/tiktok_fetcher.py",
    "src/social/fetchers/x_fetcher.py",
    "src/social/ig_session.py",
    "src/social/settings.py",
    "src/social/single_fetcher.py",
    "src/webui.py",
    "src/webui_modules/archive/blogs.py",
    "src/webui_modules/archive/home.py",
    "src/webui_modules/archive/integrity.py",
    "src/webui_modules/archive/letters.py",
    "src/webui_modules/archive/messages.py",
    "src/webui_modules/asgi_routes_static.py",
    "src/webui_modules/auth_handlers.py",
    "src/webui_modules/config_service.py",
    "src/webui_modules/social_handlers.py",
    "src/webui_modules/social_media_service.py",
    "src/webui_modules/system_handlers.py",
})


def test_rule3_config_layer_does_not_import_notifier_or_webui():
    files = sorted((SRC_DIR / "config").glob("*.py"))
    violations: list[str] = []
    for path in files:
        for lineno, mod in _iter_imported_modules(path):
            if (
                mod == "src.notifier"
                or mod.startswith("src.notifier.")
                or mod == "src.webui"
                or mod.startswith("src.webui_modules")
            ):
                violations.append(f"{path.relative_to(ROOT).as_posix()}:{lineno}: imports {mod}")

    assert not violations, (
        "Config layer must not reverse-depend on notifier or WebUI modules:\n"
        + "\n".join(f"  - {v}" for v in violations)
    )


def _top_level_import_graph() -> dict[str, set[str]]:
    """Build top-level internal import dependency graph across all src/**/*.py modules."""
    py_files = sorted(SRC_DIR.rglob("*.py"))

    def path_to_mod(p: Path) -> str:
        rel = p.relative_to(ROOT).as_posix()[:-3].replace("/", ".")
        return rel[:-9] if rel.endswith(".__init__") else rel

    mod_set = {path_to_mod(p): p for p in py_files}
    graph: dict[str, set[str]] = {m: set() for m in mod_set}

    for mod, path in mod_set.items():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        pkg_parts = mod.split(".")
        if not path.name == "__init__.py":
            pkg_parts = pkg_parts[:-1]

        def _resolve(target: str) -> str | None:
            if not target.startswith("src"):
                return None
            parts = target.split(".")
            for i in range(len(parts), 0, -1):
                cand = ".".join(parts[:i])
                if cand in mod_set:
                    return cand
            return None

        for node in tree.body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    res = _resolve(alias.name)
                    if res and res != mod:
                        graph[mod].add(res)
            elif isinstance(node, ast.ImportFrom):
                if node.level > 0:
                    base = ".".join(pkg_parts[: max(0, len(pkg_parts) - node.level + 1)])
                    target = f"{base}.{node.module}" if node.module else base
                else:
                    target = node.module or ""
                res = _resolve(target)
                if res and res != mod:
                    graph[mod].add(res)
                if target == "src":
                    for alias in node.names:
                        sub = _resolve(f"src.{alias.name}")
                        if sub and sub != mod:
                            graph[mod].add(sub)
    return graph


def test_rule4_zero_top_level_import_cycles_in_src():
    """Enforce zero top-level import cycles (Tarjan SCCs of size > 1) across src/."""
    graph = _top_level_import_graph()
    idx = [0]
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    cycles: list[list[str]] = []

    def strongconnect(v: str) -> None:
        indices[v] = lowlink[v] = idx[0]
        idx[0] += 1
        stack.append(v)
        on_stack.add(v)
        for w in sorted(graph.get(v, ())):
            if w not in indices:
                strongconnect(w)
                lowlink[v] = min(lowlink[v], lowlink[w])
            elif w in on_stack:
                lowlink[v] = min(lowlink[v], indices[w])
        if lowlink[v] == indices[v]:
            scc: list[str] = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                scc.append(w)
                if w == v:
                    break
            if len(scc) > 1:
                cycles.append(sorted(scc))

    for mod in sorted(graph):
        if mod not in indices:
            strongconnect(mod)

    assert not cycles, f"Top-level import cycles detected in src/: {cycles}"


def test_rule5_config_migration_ratchet():
    """New or already-migrated src modules must consume src.config.store instead of src.config.config."""
    violations: list[str] = []
    for path in sorted(SRC_DIR.rglob("*.py")):
        rel = path.relative_to(ROOT).as_posix()
        if rel in ("src/config/config.py", "src/config/__init__.py"):
            continue
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
        uses_legacy_cfg = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name in ("src.config.config", "config.config"):
                        uses_legacy_cfg = True
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if mod in ("src.config.config", "config.config"):
                    uses_legacy_cfg = True
                elif mod in ("src.config", "config") and any(
                    a.name in ("config", "cfg") for a in node.names
                ):
                    uses_legacy_cfg = True
                elif node.level > 0 and rel.startswith("src/config/") and mod == "config":
                    uses_legacy_cfg = True
        if uses_legacy_cfg and rel not in _CONFIG_MIGRATION_ALLOWLIST:
            violations.append(rel)

    assert not violations, (
        "Modules outside _CONFIG_MIGRATION_ALLOWLIST must not import src.config.config:\n"
        + "\n".join(f"  - {item}" for item in violations)
    )
