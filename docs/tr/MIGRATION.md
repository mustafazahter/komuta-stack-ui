[English](../MIGRATION.md) · Türkçe

# Geçiş: `stack_kit.ui` → `stack_ui` (komuta-stack-ui)

Yönetim paneli kit çekirdeğinden ayrıldı. `stack_kit` artık panelsizdir (HTML/CSS/JS, parola, `cryptography` yok); panel isteğe bağlı **komuta-stack-ui** paketindedir. `stack_ui`, `stack_kit`'e bağımlıdır; tersi yoktur.

## Vendor

```bash
../stack-kit/scripts/sync-kit.sh <stack-repo>            # stack_kit/ (artık stack_ui'ye dokunmaz)
../stack-ui/scripts/sync-ui.sh <stack-repo> --skills      # stack_ui/ + add-ui-page, configure-access
```

Stack'in `requirements.txt`'ine `cryptography>=42` ekleyin (`UI_AUTH=komuta`/`auto` için gerekir).

## İçe aktarma eşlemesi

| Eski | Yeni |
|---|---|
| `from stack_kit.ui import mount_ui, UIConfig, UIUser, UIRuntime, current_user, require_csrf` | `from stack_ui import mount_ui, UIConfig, UIUser, UIRuntime, current_user, require_csrf` |
| `from stack_kit.ui import settings_router, secrets_router` | `from stack_ui import settings_router, secrets_router` |
| `from stack_kit.ui import SecretStore, SettingsStore, Setting, secret_store, settings_store, mask, data_dir` | `from stack_ui import ...` (aynı adlar) |
| `from stack_kit.ui import UIAuthError, safe_next, KOMUTA_SETUP_STEPS` | `from stack_ui import ...` |
| `from stack_kit.ui import verify_identity, KeySet, KomutaIdentity, IdentityError, DEFAULT_KEYS_URL` | `from stack_ui import ...` |
| `from stack_kit.ui import identity` / `stack_kit.ui.identity.HAVE_CRYPTOGRAPHY` | `from stack_ui import identity` / `stack_ui.identity.HAVE_CRYPTOGRAPHY` |
| `stack_kit.ui.stores` | `stack_ui.stores` |
| `stack_kit/ui_assets/...` (dosya yolu) | `stack_ui/assets/...` |
| URL `/ui/_kit/...` | değişmedi |
| — | yeni: `stack_ui.auth` (`AuthStore`, `password_problem`), `from stack_kit import BridgeGate` (çekirdek) |

## Davranış değişiklikleri

- `UIConfig.auth` varsayılanı artık `None` (= `mount_ui(default_auth=...)`, o da varsayılan `"komuta"`). `UI_AUTH=komuta` ile çalışan stack'ler (mt5-trader) aynen çalışır.
- `UI_AUTH=password` ve `UI_PASSWORD` yoksa panel artık kapalı değil, **ilk kurulum** (`/ui/setup` + günlükteki kurulum kodu) açar.
- Yeni: `default_auth="auto"`, parola değiştirme, tüm oturumları kapatma, koruma kapatma (`UI_FORCE_PROTECTION`), panelden köprü kapısı (`/ui/api/bridge`), örnek `/ui/access.html`.
- `create_app(..., gates=BridgeGate(...))` çekirdekte; varsayılan hepsi açık.
- Yeni `mount_ui` seçenekleri: `bridge_panel=False` (panelden köprü kapısı/token yönetimi yok, uçlar 404) ve `allow_protection_off=False` (koruma kapatılamaz). Para hareketi yapan stack'lerde (mt5-trader) ikisi de önerilir: `mount_ui(..., bridge_panel=False, allow_protection_off=False)`.

