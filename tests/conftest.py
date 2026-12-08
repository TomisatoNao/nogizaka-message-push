"""Shared pytest fixtures for the test suite.

See ``docs/testing-guidelines.md`` for test layering, Playwright reuse, and
parallel-safety rules.
"""

from __future__ import annotations

import pytest


@pytest.fixture(scope="module")
def chromium_browser():
    """Module-scoped headless Playwright Chromium instance.

    Scope is intentionally ``module`` rather than ``session``:
    - Keeps cold Chromium launches to once per browser test module (~93% fewer
      launches than per-test launching) while isolating memory per module.
    - Tears down ``sync_playwright()``'s internal greenlet event loop when each
      module finishes, preventing ``Playwright Sync API inside the asyncio
      loop`` conflicts when bare ``pytest`` runs sync browser tests alongside
      ``@pytest.mark.asyncio`` tests.

    Tests using this fixture MUST create their own ``browser.new_context(...)``
    (or ``browser.new_page(...)``) and close that context/page in ``finally``,
    and MUST NOT close the shared ``browser`` itself.
    """
    playwright_sync = pytest.importorskip("playwright.sync_api")
    try:
        with playwright_sync.sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                yield browser
            finally:
                browser.close()
    except Exception as exc:
        if exc.__class__.__name__ in {"Error", "PlaywrightError"} and "executable" in str(exc).lower():
            pytest.skip(f"Playwright Chromium 不可用：{exc}")
        raise
