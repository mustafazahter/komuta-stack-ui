<div align="center">

<img src="assets/komuta-stack-banner.svg" alt="Komuta Stack" width="100%">

# 🖥️ komuta-stack-ui

**Optional, small admin panel (`/ui`) for Komuta stacks.**
Komuta sign-in or password with a one-time setup code, CSRF, strict CSP, settings and write-only secrets, a bridge-gate panel and a shared design language.

[Türkçe](README.md) · [Guide (TR)](docs/UI.md) · [Security (TR)](docs/SECURITY.md) · [Migration (TR)](docs/MIGRATION.md)

</div>

The core library [`komuta-stack-kit`](../stack-kit) has no panel. Add this package when a stack needs one. `stack_ui` depends on `stack_kit` (never the reverse). No build step, no external requests.

## Quick start

```python
from stack_kit import create_app
from stack_ui import mount_ui

app = create_app(stack)
mount_ui(app, stack, title="My stack", static_dir="ui", default_auth="password")
```

```bash
cd stack-ui
uv venv --python 3.12
uv pip install -e ../stack-kit -e ".[dev]"
BRIDGE_TOKEN=dev-token-change-me-0123456789 DATA_DIR=/tmp/ui-demo-data .venv/bin/python examples/ui_stack.py
```

Open `http://127.0.0.1:8080/ui/` → first-time setup: take the setup code from the process log (on Komuta: the service's Logs tab) and choose the admin password (≥ 10 characters, stored as an scrypt hash).

## Auth modes

`UI_AUTH` (or `mount_ui(default_auth=...)` when unset): `komuta` (default; verifies the `x-komuta-identity` ES256 JWT), `password` (setup code, then password sessions), `auto` (Komuta identity if present, else password), `off` (local only, needs `UI_ALLOW_INSECURE=1`). Protection can be switched off only with the current password and the phrase `KORUMAYI KAPAT` (a red banner stays on every page); `UI_FORCE_PROTECTION=1` forbids it.

## Vendoring

```bash
../stack-kit/scripts/sync-kit.sh ../ai-bot
scripts/sync-ui.sh ../ai-bot --skills
```

Add `cryptography>=42` to the stack's requirements.

## Tests

```bash
.venv/bin/python -m pytest -q
```

## License

[MIT](LICENSE)
