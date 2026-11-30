<div align="center">

<img src="assets/komuta-stack-banner.svg" alt="Komuta Stack" width="100%">

# 🖥️ komuta-stack-ui

**[Komuta](https://komuta.io/tr) stack'leri için isteğe bağlı, küçük ve şık yönetim paneli (`/ui`).**
Komuta girişi veya parola, ilk kurulum kodu, CSRF, sıkı CSP, ayar ve yalnız-yazılır sır depoları, köprü kapısı paneli, ortak tasarım dili.

[![Komuta Stack](https://img.shields.io/badge/Komuta-Stack-0A7EA4)](https://komuta.io/tr/docs/stacks/stacks)
[![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Needs komuta-stack-kit](https://img.shields.io/badge/needs-komuta--stack--kit-0A7EA4)](https://github.com/mustafazahter/komuta-stack-kit)
[![Zero build](https://img.shields.io/badge/build-none-success)](docs/tr/UI.md)
[![Tests](https://img.shields.io/badge/tests-pytest-success)](tests/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

[English](README.md) · Türkçe · [Kılavuz](docs/tr/UI.md) · [Güvenlik](docs/tr/SECURITY.md) · [Geçiş](docs/tr/MIGRATION.md)

</div>

---

Çekirdek kütüphane [`komuta-stack-kit`](https://github.com/mustafazahter/komuta-stack-kit) yalın kalır; panel istediğinizde bu paketi ekleyin. `stack_ui`, `stack_kit`'e bağımlıdır (tek yönlü). Derleme adımı gerektirmez ve dışarıya istek atmaz (CDN, web yazı tipi kullanmaz).

## İçindekiler

- [Ne var?](#ne-var)
- [Hızlı başlangıç](#hızlı-başlangıç)
- [Kimlik modları](#kimlik-modları)
- [Stack reposuna ekleme](#stack-reposuna-ekleme)
- [Test](#test)
- [SSS](#sss)

## Ne var?

| | |
|---|---|
| 🔐 Kimlik | `komuta` (Komuta'nın `x-komuta-identity` ES256 JWT'si), `password` (ilk kurulum kodu + scrypt), `auto`, `off` (yalnız yerel) |
| 🛡️ Güvenli varsayılan | kimlik yoksa kapalı; CSRF, `Origin`, sıkı CSP, hız sınırları, sabit zamanlı karşılaştırmalar |
| 🧯 Koruma anahtarı | parola + `KORUMAYI KAPAT` ile kapatılır, kapalıyken kırmızı bant; `UI_FORCE_PROTECTION=1` korumayı hep açık tutar |
| 🔌 Köprü kapısı | `/bridge`, `/mcp`, `/hook` aç/kapat, token ve webhook sırrı bir kez gösterilir (çekirdekteki `BridgeGate`) |
| 🗝️ Depolar | ayarlar (env'i ezer, denetim kaydı), yalnız-yazılır sırlar (izin 600, `…son4`) |
| 🎨 Tasarım dili | `komuta-ui.css` + `komuta-ui.js`: açık/koyu tema, platin/çelik mavisi, mobil alt menü, erişilebilirlik |

## Hızlı başlangıç

```python
from stack_kit import create_app
from stack_ui import mount_ui

app = create_app(stack)
mount_ui(app, stack, title="Benim stack'im", static_dir="ui", default_auth="password")
```

Örneği çalıştırın (bu makinede doğrulandı):

```bash
cd stack-ui
uv venv --python 3.12
uv pip install -e ../stack-kit -e ".[dev]"
BRIDGE_TOKEN=dev-token-change-me-0123456789 DATA_DIR=/tmp/ui-demo-data .venv/bin/python examples/ui_stack.py
```

`http://127.0.0.1:8080/ui/` → **İlk kurulum**: kurulum kodunu sürecin günlüğünden (`Kurulum kodu / setup code ...: XXXX-XXXX-XXXX`) alın, parolanızı belirleyin. Komuta'da kod, servisin **Loglar** sekmesindedir.

## Kimlik modları

| `UI_AUTH` (yoksa `default_auth`) | Ne zaman |
|---|---|
| `komuta` (varsayılan) | Komuta'da [giriş korumalı](https://komuta.io/tr/docs/services/stack-manifest-access) yayın; makine yolları (`/health`, `/bridge/`, `/mcp`, `/hook/`) girişsiz, kendi token'larıyla |
| `password` | kendi sunucunuz; `UI_PASSWORD` yoksa ilk kurulum |
| `auto` | Komuta kimliği varsa o, yoksa parola |
| `off` | yalnız yerel deneme, `UI_ALLOW_INSECURE=1` ile |

Ayrıntı ve tüm ortam değişkenleri: [docs/tr/UI.md](docs/tr/UI.md).

## Stack reposuna ekleme

```bash
../stack-kit/scripts/sync-kit.sh ../ai-bot               # çekirdek
scripts/sync-ui.sh ../ai-bot --skills                    # panel + add-ui-page, configure-access skill'leri
```

Stack'in `requirements.txt`'ine `cryptography>=42` ekleyin. Var olan ve farklılaşmış bir skill olduğu gibi korunur; yeni sürüm `SKILL.md.ui-new` olarak yanına konur.

## Test

```bash
.venv/bin/python -m pytest -q
```

## SSS

<details><summary><b>Parolamı unuttum.</b></summary>

Parolayı unuttunuz: giriş sayfasında **Parolamı unuttum**'a basın (`/ui/reset`). Servis günlüğüne (Komuta konsolu → Loglar, `sıfırlama` diye aratın) tek kullanımlık, 15 dakika geçerli bir kod yazılır; kodu ve yeni parolayı girin, kaydedince tüm eski oturumlar kapanır. Parola `UI_PASSWORD` ortam değişkeninden geliyorsa orada değiştirin.
</details>

<details><summary><b>Kurulum kodu neden günlükte?</b></summary>

Linki başkası önce bulsa bile panel sizde kalsın diye: kodu yalnız servisin günlüğünü görebilen (Komuta hesabınız) bilir. Kod tek kullanımlıktır ve her yeniden başlatmada değişir.
</details>

<details><summary><b>Çekirdek kit bu paket olmadan çalışır mı?</b></summary>

Evet. `stack_kit` panelden bağımsız çalışır; köprü kapısı CLI ile de yönetilir (`python -m stack_kit gate ...`).
</details>

## Lisans

[MIT](LICENSE)
