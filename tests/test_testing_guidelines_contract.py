"""Automated guardrails enforcing docs/testing-guidelines.md.

These fast static checks run inside the non-browser unit-test CI job so
future test additions cannot silently re-introduce per-test Chromium cold
launches, unmarked browser tests, duplicate CI test steps, or silent-pass
assertion helpers.
"""

from __future__ import annotations

import ast
import configparser
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = ROOT / "tests"
SELF_PATH = Path(__file__).resolve()


def _iter_test_files() -> list[Path]:
    return sorted(
        path for path in TESTS_DIR.glob("test_*.py") if path.resolve() != SELF_PATH
    )


def _has_module_browser_mark(tree: ast.Module) -> bool:
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if not any(isinstance(target, ast.Name) and target.id == "pytestmark" for target in node.targets):
            continue
        segment = ast.dump(node.value)
        if "attr='browser'" in segment:
            return True
    return False


def _has_function_browser_mark(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    for dec in node.decorator_list:
        dumped = ast.dump(dec)
        if "attr='browser'" in dumped or "id='_browser_test'" in dumped:
            return True
    return False


def _calls_real_playwright_renderer(node: ast.FunctionDef | ast.AsyncFunctionDef, source: str) -> bool:
    """Detect test functions that invoke real Playwright card rendering without mocking it."""
    segment = ast.get_source_segment(source, node) or ""
    # Tests that patch/mock the renderer, HTML builder, or Playwright availability are pure unit tests.
    if (
        'patch("src.blog_card_renderer.render_blog_card"' in segment
        or 'patch("src.blog_card_renderer._generate_html"' in segment
        or 'setattr(blog_card_renderer, "is_playwright_available"' in segment
        or 'patch.object(cards, "is_playwright_available"' in segment
        or 'setattr(blog_card_renderer, "render_blog_cards"' in segment
    ):
        return False

    renderer_calls = (
        "render_blog_card(",
        "render_social_card_png_async(",
        "cards._render(",
    )
    return any(token in segment for token in renderer_calls)


def test_pytest_ini_enforces_strict_markers_and_browser_marker():
    parser = configparser.ConfigParser()
    parser.read(ROOT / "pytest.ini", encoding="utf-8")
    assert parser.has_section("pytest")
    addopts = parser.get("pytest", "addopts", fallback="")
    assert "--strict-markers" in addopts, "pytest.ini must enable --strict-markers"
    markers = parser.get("pytest", "markers", fallback="")
    assert re.search(r"(?m)^\s*browser\s*:", markers), "pytest.ini must register the 'browser' marker"


def test_no_raw_sync_playwright_launch_or_shared_browser_close_in_tests():
    violations: list[str] = []
    for path in _iter_test_files():
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if isinstance(func, ast.Attribute):
                if func.attr == "sync_playwright":
                    violations.append(f"{path.name}:{node.lineno}: direct sync_playwright() call; use chromium_browser fixture")
                elif func.attr == "launch" and isinstance(func.value, ast.Attribute) and func.value.attr == "chromium":
                    violations.append(f"{path.name}:{node.lineno}: direct chromium.launch() call; use chromium_browser fixture")
                elif func.attr == "close" and isinstance(func.value, ast.Name) and func.value.id == "chromium_browser":
                    violations.append(f"{path.name}:{node.lineno}: must not close shared chromium_browser fixture")
            elif isinstance(func, ast.Name) and func.id == "sync_playwright":
                violations.append(f"{path.name}:{node.lineno}: direct sync_playwright() call; use chromium_browser fixture")

    assert not violations, (
        "Found forbidden direct Playwright browser launch/close in tests (see docs/testing-guidelines.md):\n"
        + "\n".join(f"  - {item}" for item in violations)
    )


def test_browser_tests_carry_browser_marker():
    violations: list[str] = []
    for path in _iter_test_files():
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
        if _has_module_browser_mark(tree):
            continue
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                arg_names = {arg.arg for arg in node.args.args}
                uses_browser = "chromium_browser" in arg_names or _calls_real_playwright_renderer(node, source)
                if uses_browser and not _has_function_browser_mark(node):
                    violations.append(f"{path.name}::{node.name} (line {node.lineno})")
            elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
                if any("attr='browser'" in ast.dump(dec) for dec in node.decorator_list):
                    continue
                for member in node.body:
                    if not isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        continue
                    if not member.name.startswith("test_"):
                        continue
                    arg_names = {arg.arg for arg in member.args.args}
                    uses_browser = "chromium_browser" in arg_names or _calls_real_playwright_renderer(member, source)
                    if uses_browser and not _has_function_browser_mark(member):
                        violations.append(f"{path.name}::{node.name}::{member.name} (line {member.lineno})")

    assert not violations, (
        "Playwright/Chromium tests must be marked with @pytest.mark.browser (see docs/testing-guidelines.md):\n"
        + "\n".join(f"  - {item}" for item in violations)
    )


def test_ci_avoids_duplicate_standalone_test_steps_and_splits_browser_job():
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")

    # Guard against re-adding ad-hoc standalone script steps that pytest already runs.
    standalone_python = re.findall(r"^\s*run:\s*python\s+tests/test_\S+\.py", workflow, re.M)
    standalone_pytest = re.findall(r"^\s*run:\s*pytest\b[^\n]*\btests/test_\S+\.py", workflow, re.M)
    assert not standalone_python, f"Duplicate standalone python test steps in ci.yml: {standalone_python}"
    assert not standalone_pytest, f"Duplicate per-file pytest steps in ci.yml: {standalone_pytest}"

    # Verify layered CI execution and Playwright caching remain intact.
    assert 'pytest -m "not browser" -n auto' in workflow
    assert "pytest -m browser" in workflow
    assert "actions/cache@v4" in workflow
    assert "~/.cache/ms-playwright" in workflow
    assert "playwright install-deps chromium" in workflow


def test_no_silent_counter_check_helpers_without_assert():
    violations: list[str] = []
    for path in _iter_test_files():
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef) or node.name != "check":
                continue
            has_failure_signal = any(
                isinstance(child, (ast.Assert, ast.Raise))
                for child in ast.walk(node)
            )
            if not has_failure_signal:
                violations.append(f"{path.name}:{node.lineno}: def check(...) has no assert or raise")

    assert not violations, (
        "Custom check() helpers in tests must assert or raise so pytest cannot silently pass:\n"
        + "\n".join(f"  - {item}" for item in violations)
    )
