English · [Türkçe](tr/MIGRATION.md)

# Migration: `stack_kit.ui` → `stack_ui` (komuta-stack-ui)

The admin panel has been split from the kit core. `stack_kit` is now panel-free (no HTML/CSS/JS, no password, no `cryptography`); the panel lives in the optional **komuta-stack-ui** package. `stack_ui` depends on `stack_kit`; not the other way round.

## Vendoring

```bash
../stack-kit/scripts/sync-kit.sh <stack-repo>            # stack_kit/ (no longer touches stack_ui)
../stack-ui/scripts/sync-ui.sh <stack-repo> --skills      # stack_ui/ + add-ui-page, configure-access
```

Add `cryptography>=42` to the stack's `requirements.txt` (needed for `UI_AUTH=komuta`/`auto`).

## Import mapping

| Old | New |
|---|---|
| `from stack_kit.ui import mount_ui, UIConfig, UIUser, UIRuntime, current_user, require_csrf` | `from stack_ui import mount_ui, UIConfig, UIUser, UIRuntime, current_user, require_csrf` |
| `from stack_kit.ui import settings_router, secrets_router` | `from stack_ui import settings_router, secrets_router` |
| `from stack_kit.ui import SecretStore, SettingsStore, Setting, secret_store, settings_store, mask, data_dir` | `from stack_ui import ...` (same names) |
| `from stack_kit.ui import UIAuthError, safe_next, KOMUTA_SETUP_STEPS` | `from stack_ui import ...` |
| `from stack_kit.ui import verify_identity, KeySet, KomutaIdentity, IdentityError, DEFAULT_KEYS_URL` | `from stack_ui import ...` |
| `from stack_kit.ui import identity` / `stack_kit.ui.identity.HAVE_CRYPTOGRAPHY` | `from stack_ui import identity` / `stack_ui.identity.HAVE_CRYPTOGRAPHY` |
| `stack_kit.ui.stores` | `stack_ui.stores` |
| `stack_kit/ui_assets/...` (file path) | `stack_ui/assets/...` |
| URL `/ui/_kit/...` | unchanged |
| — | new: `stack_ui.auth` (`AuthStore`, `password_problem`), `from stack_kit import BridgeGate` (core) |

## Behaviour changes

- The `UIConfig.auth` default is now `None` (= `mount_ui(default_auth=...)`, which itself defaults to `"komuta"`). Stacks that run with `UI_AUTH=komuta` (mt5-trader) work exactly as before.
- With `UI_AUTH=password` and no `UI_PASSWORD`, the panel is no longer closed; it opens **first-time setup** (`/ui/setup` + the setup code in the log).
- New: `default_auth="auto"`, password change, closing all sessions, switching protection off (`UI_FORCE_PROTECTION`), the bridge gate from the panel (`/ui/api/bridge`), the example `/ui/access.html`.
- `create_app(..., gates=BridgeGate(...))` is in the core; by default everything is on.
- New `mount_ui` options: `bridge_panel=False` (no bridge gate/token management from the panel, endpoints 404) and `allow_protection_off=False` (protection cannot be switched off). Both are recommended for stacks that move money (mt5-trader): `mount_ui(..., bridge_panel=False, allow_protection_off=False)`.
