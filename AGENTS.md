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
