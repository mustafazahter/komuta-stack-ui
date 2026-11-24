# CLAUDE.md — komuta-stack-ui

Optional admin panel package (`stack_ui`). It depends on `stack_kit` (../stack-kit); the kit never depends on this package. Docs are English-primary: guide `docs/UI.md`, security `docs/SECURITY.md`, migration `docs/MIGRATION.md`; Turkish translations live in `docs/tr/` and `README.tr.md`. Agent-facing files (CLAUDE.md, AGENTS.md, SKILL.md) are English only.

## Map

- `stack_ui/__init__.py` `mount_ui`, `UIConfig`, identity (komuta/password/auto/off), CSRF, first-time setup, `/ui/api/auth*`, `/ui/api/bridge`, routers
- `stack_ui/identity.py` Komuta JWT (ES256) · `auth.py` scrypt password, session version, protection switch, setup code · `stores.py` secret/settings stores
- `stack_ui/assets/` design language (CSS/JS/icons), `login`/`setup`/`message` pages, `example/` (overview, access, components)
- `tests/`, `examples/ui_stack.py`, `scripts/sync-ui.sh`, `skills-shared/` (for stacks), `.claude/skills/`

## Commands (verified)

- Setup: `uv venv --python 3.12 && uv pip install -e ../stack-kit -e ".[dev]"`
- Test: `.venv/bin/python -m pytest -q`
- Example: `BRIDGE_TOKEN=dev-token-change-me-0123456789 DATA_DIR=/tmp/ui-demo-data .venv/bin/python examples/ui_stack.py`
- Vendor: `scripts/sync-ui.sh <stack-repo> [--skills]`

## Never do

- Write the password/token/setup code to a response, error or log (the one exception: the setup code goes to the startup log once).
- Loosen the secure default (a panel without identity), skip CSRF, or return secrets from the API.
- Inline script/style, an external CDN/web font; gold/brown/orange/beige/purple colours.
- Put panel code inside `stack_kit`; git commit/push.
