---
name: add-ui-page
description: Add or change a page, component or helper of the shared admin UI in the komuta-stack-ui package (stack_ui, stack_ui/assets) with tests and docs/UI.md. Use when the shared design language or the /ui infrastructure itself must change.
---

# Add a page/component to the stack-ui package

- Python: `stack_ui/__init__.py` (`mount_ui`, identity, CSRF, routers), `identity.py` (Komuta JWT), `stores.py` (secret/settings stores).
- Design: `stack_ui/assets/komuta-ui.css` (tokens + components), `komuta-ui.js` (`window.KUI`), `icons.svg`, `example/index.html` + `example.js`, `example/components.html` (gallery).

1. New component: add it to the CSS using tokens (do not write fixed colours; it must work in both light and dark themes), put an example in the gallery (`example/components.html`), and add it to the `docs/UI.md` §6 table (and the Turkish `docs/tr/UI.md`).
2. No inline script/style (CSP); no external requests; the accent is platinum/steel blue; no gold/brown/orange/beige/purple; touch target ≥ 44 px; a `:focus-visible` ring.
3. Test and look by hand:
   ```bash
   .venv/bin/python -m pytest -q tests/test_ui.py
   UI_AUTH=password UI_PASSWORD=change-me-please BRIDGE_TOKEN=dev-token-change-me-0123456789 \
   DATA_DIR=/tmp/ui-demo-data .venv/bin/python examples/ui_stack.py
   ```
   `http://127.0.0.1:8080/ui/` and `/ui/components.html`: light + dark theme, 375 px width.
4. All tests: `.venv/bin/python -m pytest -q`. Then, for the stack repos, `scripts/sync-ui.sh <repo> [--skills]` (a skill that has diverged is not overwritten; the new version is left next to it as `SKILL.md.ui-new`).
5. When adding a `mount_ui` parameter, stay backward compatible (keyword, with a default); update the `docs/UI.md` §3 table (and `docs/tr/UI.md`).
