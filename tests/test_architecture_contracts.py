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
