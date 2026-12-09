# Repository Agent Instructions

## Frontend work

Before changing anything under `src/webui_static/`, read:

- [`docs/frontend-design-guidelines.md`](docs/frontend-design-guidelines.md) — mandatory design and implementation rules;
- [`docs/frontend-design-optimization-plan.md`](docs/frontend-design-optimization-plan.md) — current optimization priorities and scope boundaries.

Frontend agents must preserve existing HTML IDs, API paths, configuration semantics and event entry points unless the task explicitly authorizes a contract change. Prefer shared theme tokens and component classes over new hard-coded colors, layout inline styles or page-specific overrides. Validate both light/dark themes and desktop/mobile layouts, then run the relevant tests and static checks before reporting completion.

Do not treat a screenshot-only difference as permission to change behavior, data, backend APIs or configuration schema. If a proposed visual change needs to cross those boundaries, stop and document the required separate plan.

## Vue 3 V2 Frontend & Theme Policy

When working on the Vue 3 V2 frontend (`frontend/`) and its theme subsystem (`src/webui_modules/theme_handlers.py`):

- **Single builtin theme (`editorial`)**: Only maintain and polish the sole builtin theme **日系纸媒杂志 (`editorial`)**. Do NOT re-introduce or add extra builtin layout skins (the former `glass`, `cinema`, and `workbench` skins have been removed by user decision).
- **Preserve Komari-style `.zip` custom theme upload & switching**: Always keep the complete custom theme package lifecycle intact — admin `.zip` upload (`sakamichi-theme.json` + `tokens.css` + static assets), Zip Slip / Zip Bomb / extension validation, site-wide theme activation (`/api/themes/activate`), uninstall (`/api/themes/<id>`), static asset serving (`/v2/themes/<id>/*`), and the Komari-style card gallery in `ThemeManagerPanel.vue`. All V2 components must continue using `--skin-*` CSS variables so external `.zip` theme packages can cleanly override styling and switch seamlessly.
- **Backward compatibility & silent fallback**: If legacy state (`data/themes/active.json`) or an already-installed custom theme references removed builtin skin IDs (`glass`, `cinema`, `workbench`), silently fall back to `editorial` without errors.

## SPA Theme Development & Maintenance

Before creating, modifying, or reviewing any standalone `type: "spa"` custom theme package (`.zip` with `index.html` taking over `/v2/archive`), read and strictly follow:

- [`docs/spa-theme-development-guidelines.md`](docs/spa-theme-development-guidelines.md) — mandatory contract covering package/admin isolation, real backend API schemas, HTTP/1.1 & mobile performance (SWR, `?thumb=1` WebP thumbnails, `AbortController`), Plan-A bilingual typography, iOS Safari layout red lines, and verification gates.

**Theme evolution & sync-update policy**:
- Whenever backend archive APIs (`/api/archive/*`), media/thumbnail fields, or `window.__SAKAMICHI_THEME__` injection contracts change in a meaningful way (new fields, new archive tabs/capabilities, breaking fixes, or performance optimizations), update `docs/spa-theme-development-guidelines.md` in the same change or follow-up PR and note whether existing official/example SPA themes (e.g., `sakamichi-time-archive-spa`) should bump a patch/minor version to adopt the improvement.
- Keep `docs/spa-theme-development-guidelines.md` as the single source of truth: it is served directly via `GET /api/themes/spa-guide.md` for external theme authors and referenced by the Admin Theme Manager UI.
- **Future SPA → Vue 3 unification rule**: Unifying the archive frontend into Vue 3 remains the long-term architectural direction for maintainability and frontend/admin consistency. Before attempting any future migration of `sakamichi-time-spa` into Vue 3, MUST read Section 9 of [`docs/frontend-design-optimization-plan.md`](docs/frontend-design-optimization-plan.md) (postmortem of past shortcut failures and the 5 mandatory 1:1 parity + local screenshot verification red lines; never reuse legacy editorial subcomponents like `BlogFilterBar` / `GalleryFilterBar` inside a 1:1 SPA port).

## Testing & CI Policy

Before adding or modifying tests under `tests/` or workflows under `.github/workflows/`, read and strictly follow:

- [`docs/testing-guidelines.md`](docs/testing-guidelines.md) — mandatory contract for test layering (`not browser` vs `@pytest.mark.browser`), shared Playwright browser reuse, mocking external I/O & sleeps, `pytest-xdist` parallel isolation, and CI job boundaries.

**Hard red lines (automatically enforced by `tests/test_testing_guidelines_contract.py`)**:
- **Never cold-start Chromium per test**: Never call `sync_playwright()` or `chromium.launch()` directly inside `tests/test_*.py`; always consume the module-scoped `chromium_browser` fixture from `tests/conftest.py`, open an isolated `new_context()` per test, close the `context` in `finally`, and never close the shared `browser`.
- **Always mark Playwright tests**: Any test using `chromium_browser` or real Playwright rendering must carry `@pytest.mark.browser` (or module-level `pytestmark = pytest.mark.browser`) so the Playwright-free `test` matrix job (`pytest -m "not browser" -n auto`) stays fast and isolated.
- **No real external network probes or multi-second `sleep`s in unit tests**: Mock outbound HTTP probes and rate-limit/backoff delays; use `tmp_path`, `port=0`, and `monkeypatch` for `pytest-xdist` safety.
- **No duplicate CI steps or silent-pass assertions**: Never add standalone `python tests/test_*.py` steps to `.github/workflows/ci.yml`, and always fail via real `assert` / `pytest.raises` rather than counter-only `check()` helpers.
