# Repository Agent Instructions

## Frontend work

Before changing anything under `src/webui_static/`, read:

- [`docs/frontend-design-guidelines.md`](docs/frontend-design-guidelines.md) — mandatory design and implementation rules;
- [`docs/frontend-design-optimization-plan.md`](docs/frontend-design-optimization-plan.md) — current optimization priorities and scope boundaries.

Frontend agents must preserve existing HTML IDs, API paths, configuration semantics and event entry points unless the task explicitly authorizes a contract change. Prefer shared theme tokens and component classes over new hard-coded colors, layout inline styles or page-specific overrides. Validate both light/dark themes and desktop/mobile layouts, then run the relevant tests and static checks before reporting completion.

Do not treat a screenshot-only difference as permission to change behavior, data, backend APIs or configuration schema. If a proposed visual change needs to cross those boundaries, stop and document the required separate plan.

## Vue 3 Frontend & Theme Policy

When working on the Vue 3 frontend (`frontend/`) and its theme subsystem (`src/webui_modules/theme_handlers.py`):

- **Single builtin theme (`sakamichi`)**: Only maintain and polish the sole builtin theme **坂道时光归档 (`sakamichi`)**. Legacy V1 static HTML/JS/CSS pages, `/v2/*` route prefixes, and former builtin skins (`editorial`, `glass`, `cinema`, `workbench`) have been removed by user decision — do NOT re-introduce them (`/` and `/index.html` redirect `302` -> `/archive`; `/v2/*` returns HTTP `404`).
- **Preserve Komari-style `.zip` custom theme upload & switching**: Always keep the complete custom theme package lifecycle intact — admin `.zip` upload (`sakamichi-theme.json` + `tokens.css` + static assets), Zip Slip / Zip Bomb / extension validation, site-wide theme activation (`/api/themes/activate`), uninstall (`/api/themes/<id>`), static asset serving (`/themes/<id>/*`), and the Komari-style card gallery in `ThemeManagerPanel.vue`. All built-in components must continue using `--skin-*` CSS variables so external `.zip` theme packages can cleanly override styling and switch seamlessly.
- **Backward compatibility & silent fallback**: If legacy state (`data/themes/active.json`) or an already-installed custom theme references removed builtin skin IDs (`editorial`, `glass`, `cinema`, `workbench`), silently fall back to `sakamichi` without errors.

## SPA Theme Development & Maintenance

Before creating, modifying, or reviewing any standalone `type: "spa"` custom theme package (`.zip` with `index.html` taking over `/archive`), read and strictly follow:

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

## Security Guardrails & Default Primitives

When adding or modifying backend handlers, outbound HTTP calls, file serving, card rendering, or container configuration, use the shared default primitives instead of ad-hoc checks. The hard red lines below are automatically enforced by `tests/test_security_contract.py` and `ruff.toml`:

- **Safe file path resolution**: Resolve user-controlled relative paths via `src.security.primitives.safe_resolve_path()` (blocks `..`, absolute/drive paths, NUL bytes, hidden segments, escaping symlinks, and disallowed extensions).
- **Safe outbound HTTP / SSRF checks**: Validate external URLs via `src.security.primitives.validate_outbound_url()` / `is_cloud_metadata_host()` and use `download_url_bounded()` for bounded streaming downloads. Never use `urllib.request.urlopen`, `eval`, `exec`, `subprocess(..., shell=True)`, or unsafe `yaml.load` in `src/`.
- **Isolated Playwright rendering**: Always open card/HTML rendering pages via `src.browser_pool.open_isolated_page()` so external `http://`/`https://` requests are aborted by default and pages/contexts are always closed.
- **Deny-by-default API routes & sanitized 500s**: Every new `/api/*` route must call `require_guard` / `guard_or_reject` unless explicitly justified and added to `PUBLIC_OR_SELF_GUARDED_API_ROUTES` in `tests/test_security_contract.py`. Never interpolate raw exception objects (`{e}` / `str(e)`) into HTTP 500 JSON responses in `src/webui_modules/asgi_routes_*.py` (log details server-side and return `type(e).__name__`).
- **Docker / Deploy alignment**: Never `COPY config/` wholesale in `Dockerfile` (copy only example/schema templates), keep `config/config.json` and `.env` in `.dockerignore`, and keep `${VAR}` tokens in `docker-compose.yml` aligned with `tools/deploy_release.py`'s allowlist.

## Production Release & Synology NAS Deployment Policy

When releasing changes to production on the Synology NAS, always follow this 4-stage pipeline end-to-end (do not cut corners by deploying unverified `:latest` tags or local unbuilt code):

1. **Sync `main` & pass local CI parity checks**:
   - Merge latest `origin/main` into the feature branch and resolve any conflicts cleanly.
   - Pass `ruff check .`, `pyright`, `python -m compileall -q src config tools tests main.py`, `pytest -m "not browser"`, and (when frontend changed) `vue-tsc` + Vitest + Vite build with fresh `src/webui_static/dist/` committed.
2. **PR & GitHub Actions CI → immutable `sha-xxxxxxx` image**:
   - Push the branch and confirm all 4 CI jobs (`lint-typecheck`, `test` 3.10/3.12, `browser-tests`, `frontend`) are green before merging into `main`.
   - After merging to `main` (and deleting the merged remote feature branch so PR events cannot cancel the `main` push concurrency group), wait for `build-and-push` to publish the verified immutable image `ghcr.io/tomisatonao/nogizaka-message-push:sha-<7-char-sha>`.
3. **Pre-deploy lightweight NAS backup + atomic rollout via `tools/deploy_release.py`**:
   - Before replacing the container on `/volume1/docker/nogizaka-push`, back up only the small stateful files (`config/config.json`, `.env`, `data/*.db`, plus the currently running image tag/digest) into `deploy-backups/pre-<tag>-<timestamp>/` — never copy large media directories.
   - Deploy strictly with `python tools/deploy_release.py --host <NAS_HOST> --user <NAS_USER> --remote-dir /volume1/docker/nogizaka-push --docker-bin /usr/local/bin/docker --tag sha-<7-char-sha>` (passwordless SSH key only; handles `.deploy-lock`, `docker-compose.yml` pinning, `/api/health/status` verification, `.deploy-state`, and automatic rollback on failure).
   - Never commit private NAS LAN IPs, SSH usernames, or secrets into git-tracked files; resolve `<NAS_HOST>` and `<NAS_USER>` from machine-local rules (`~/.gemini/config/GEMINI.md`) or `NAS_HOST` / `NAS_USER` environment variables.
4. **Baseline verification before enabling new features**:
   - Confirm `docker ps` shows `sakamichi-push` on the target `sha-<7-char-sha>` image in `(healthy)` state, `http://127.0.0.1:46046/api/health/status` returns healthy, and `docker logs --tail 80 sakamichi-push` has zero startup/config/import errors with existing production `config/config.json` and `.env` untouched.
   - Only after baseline stability is verified should new features or AI provider routing changes be enabled incrementally.

## Engineering & Architecture Principles (DRY & Unified Pipelines)

- **Reuse & Single Source of Truth**: Cross-channel normalization, subscription inheritance, and delivery/translation policy rules belong in shared modules (such as `src/delivery_policy.py` and `src/social/adapters.py`) rather than duplicated per-module copies. Before adding new normalization, forwarding, or formatting helpers, check existing shared helpers and extend/reuse them cleanly.
- **Passive Parse == Active Push for Single Social Posts**: Passive inbound single-post parsing (NapCat OneBot groups, QQ Official commands, WebUI manual single-link push) and scheduled active social monitoring must share the same `RoutePlanner` / `DeliveryService` / `Adapter` target construction and rendering policies (including `social_card_mode`, `translation_mode`, `forward_user_id`, and media bundle rules), differing only in how the target context is selected.
