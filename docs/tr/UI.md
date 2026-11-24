[English](../UI.md) · Türkçe

# Yönetim arayüzü (`/ui`) ve tasarım dili

Her stack küçük bir yönetim paneli taşıyabilir: durum, kurulum, ayarlar, gizli değerler. `stack_ui` (ayrı, isteğe bağlı paket **komuta-stack-ui**; `stack_kit`'e bağımlıdır, tersi değil) ortak altyapıyı verir (kimlik, CSRF, güvenlik başlıkları, statik dosya, ayar ve sır depoları); stack kendi sayfalarını düz HTML/CSS/JS olarak yazar. **Derleme adımı yok, dış istek yok** (CDN, yazı tipi, analitik yok).

İçindekiler

1. [Hızlı başlangıç](#1-hızlı-başlangıç)
2. [Kimlik modları](#2-kimlik-modları)
3. [Python API](#3-python-api)
4. [URL düzeni ve güvenlik](#4-url-düzeni-ve-güvenlik)
5. [Tasarım belirteçleri](#5-tasarım-belirteçleri)
6. [Bileşenler](#6-bileşenler)
7. [JS yardımcıları (`KUI`)](#7-js-yardımcıları-kui)
8. [Yeni sayfa ekle](#8-yeni-sayfa-ekle)
9. [Ortam değişkenleri](#9-ortam-değişkenleri)
10. [Stack'in kendi statik klasörü](#10-stackin-kendi-statik-klasörü)
11. [Uçları doğrulamak](#11-uçları-doğrulamak)
12. [Birleşik servis (iki stack, tek `/ui`)](#12-birleşik-servis-iki-stack-tek-ui)

## 1. Hızlı başlangıç

```python
from stack_kit import create_app                     # çekirdek: komuta-stack-kit
from stack_ui import Setting, mount_ui, secret_store, secrets_router, settings_router, settings_store

settings = settings_store([Setting("MAX_LOT", "float", default=0.1, min=0.01, max=5)])
secrets = secret_store()

app = create_app(stack)
mount_ui(app, stack, title="Benim stack'im", static_dir="ui", api_router=[
    settings_router(settings),
    secrets_router(secrets, ["TELEGRAM_BOT_TOKEN", "LLM_API_KEY"]),
])
```

Çalışan örnek (`default_auth="password"`, ilk kurulumla; bu makinede çalıştırılıp tarayıcıda denendi):

```bash
uv venv --python 3.12 && uv pip install -e ../stack-kit -e ".[dev]"   # stack-ui reposunda; cryptography dahil
BRIDGE_TOKEN=dev-token-change-me-0123456789 DATA_DIR=/tmp/ui-demo-data .venv/bin/python examples/ui_stack.py
# tarayıcı: http://127.0.0.1:8080/ui/ → ilk kurulum; kurulum kodu bu sürecin günlüğünde
```

`static_dir` verilmezse kitin örnek sayfası (`stack_ui/assets/example/`) açılır: genel bakış, ayarlar, gizli değerler ve bileşen galerisi.

## 2. Kimlik modları

`UI_AUTH` belirler. Yanlış/eksik yapılandırma arayüzü **kapatır** (403), asla açık bırakmaz.

### `komuta` (varsayılan)

Servis Komuta'da giriş korumasıyla yayınlanır ve Komuta ziyaretçinin kimliğini `x-komuta-identity` başlığında ES256 imzalı bir JWT olarak iletir. Kit:

- `alg` yalnız `ES256` (none, HS256, RS256 reddedilir);
- `kid` yayımlanan anahtar kümesinde (`UI_IDENTITY_KEYS_URL`, varsayılan `https://api.komuta.io/api/devopszon/access-protection/identity-keys`; JWKS biçimi, 5 dk önbellek; bilinmeyen `kid` için en çok 30 sn'de bir yenileme);
- imza P-256 açık anahtarıyla doğrulanır;
- `iss == "komuta-access"`, `aud` servisin kendi host'u: `UI_ALLOWED_HOSTS` → `UI_PUBLIC_URL`'nin host'u → istek `Host` başlığı. `X-Forwarded-Host` istemci tarafından değiştirilebildiği için **kullanılmaz** (yalnız `UI_TRUST_FORWARDED_HOST=1` ile, onu kendisi yazan bir vekil arkasında). `UI_ALLOWED_HOSTS`/`UI_PUBLIC_URL` yoksa açılışta bir uyarı log'lanır ve panelde kalıcı bir bilgi bandı görünür. `exp`/`nbf` (60 sn saat sapması), ömür ≤ 15 dk; `iat` yoksa kalan geçerlilik ≤ 10 dk olmalı; `sid` ve `sub` zorunlu;
- `UI_ALLOWED_EMAILS` doluysa `email` listede olmalı;
- `x-komuta-user-id` / `x-komuta-user-email` başlıkları **yok sayılır**.

`cryptography` paketi gerekir (komuta-stack-ui bağımlılığı; vendor eden stack `requirements.txt`'e `cryptography` eklemeli); yoksa arayüz kapalı kalır ve log'a hata yazılır.

Komuta tarafı (konsol veya Komuta MCP; manifestte ifade edilemez): servis için girişi açın, kimlik iletmeyi açın ve makine yollarını girişten muaf tutun: `/health`, `/bridge/`, `/mcp`, `/hook/`. Bu yollar kendi token/HMAC korumalarıyla çalışmaya devam eder; `/ui` girişli kalır.

### Varsayılan mod: `default_auth`

`UI_AUTH` ortam değişkeni verilmemişse `mount_ui(..., default_auth=...)` belirler: `"komuta"` (varsayılan; mt5-trader gibi), `"password"` (ai-bot gibi, ilk kurulumla) veya `"auto"` (geçerli `x-komuta-identity` varsa Komuta kimliği, yoksa parola oturumu). `UI_AUTH` her zaman önceliklidir.

### `password` (kendi barındıranlar)

**İlk kurulum.** `UI_PASSWORD` yoksa ve saklı parola yoksa panel `/ui/setup` sayfasını açar. Linki ilk bulan kişinin paneli ele geçirmemesi için form bir **kurulum kodu** ister:

- Kod servis başlarken günlüğe **bir kez** yazılır: `Kurulum kodu / setup code (one-time, changes on restart): XXXX-XXXX-XXXX`. Komuta'da: konsol → servis → **Loglar** sekmesi. Kod 12 karakter (`A-Z` ve `2-9`, karışan harfler yok), `secrets` ile üretilir, tek kullanımlıktır, yeniden başlatınca yenilenir; başka hiçbir log/yanıt/hata çıktısında görünmez. Kendi kodunuzu vermek için `UI_SETUP_CODE`.
- Komuta Loglar sekmesi varsayılan olarak son dakikaları gösterdiği için kod sonradan da bulunabilsin diye: ilk kurulum beklerken `/ui/setup` her açıldığında, son yazımdan en az `UI_SETUP_CODE_RELOG_SECONDS` (varsayılan 300) saniye geçtiyse kod aynı biçimde yeniden log'a yazılır (`Kurulum kodu / setup code: XXXX (kurulum sayfası açıldı)`). Süre süreç geneldir (yenileme spam'i log'u doldurmaz). Kod yalnız log'a gider: sayfa HTML'ine, yanıtlara, API'ye asla girmez. `UI_SETUP_CODE` ile verilen kod hiç log'lanmaz; kurulum bitince de log'lanmaz. Sayfadaki ipucu: Loglar'da `kod` diye arayın, zaman aralığını geniş seçin, bulamazsanız sayfayı yenileyin. `mount_ui(setup_hint=...)` verilirse ek satır olarak kurulum sayfasında da gösterilir.
- Karşılaştırma sabit zamanlı; büyük/küçük harf ve tire/boşluk önemsiz. IP başına 15 dk'da 5 yanlış deneme → 429; süreç toplamında 200 yanlış → kurulum **15 dk** kilitlenir (423, `Retry-After`), sonra kendiliğinden açılır. Kodu kaybederseniz veya kilit sürerken beklemek istemezseniz servisi yeniden başlatın: yeni kod üretilir.
- Parola kuralı: en az 10 karakter, yaygın zayıf parolalar ve tekdüze diziler reddedilir. Parola `hashlib.scrypt` (`n=2^14, r=8, p=1`, 16 bayt tuz, 32 bayt çıktı) ile özetlenip `DATA_DIR/ui-auth.json` (izin 600) içinde saklanır; düz metin hiçbir yerde tutulmaz. Kodu doğru, parolası zayıf deneme kodu harcamaz.
- Kurulum bitince kullanıcı oturum açmış olarak (`next` ve `#rota` korunarak) panele girer.
- `UI_PASSWORD` verilirse ilk kurulum atlanır ve parola yalnız env'den değişir.
- Parolayı unuttunuz: giriş sayfasında **Parolamı unuttum**'a basın (`/ui/reset`). Servis günlüğüne (Komuta konsolu → Loglar, `sıfırlama` diye aratın) tek kullanımlık, 15 dakika geçerli bir kod yazılır; kodu ve yeni parolayı girin, kaydedince tüm eski oturumlar kapanır. Parola `UI_PASSWORD` ortam değişkeninden geliyorsa orada değiştirin. Kod bellektedir ve yalnız günlükte görünür; açık sayfa kodu göstermez; geçerli kod dışarıdan sayfa açılarak değiştirilemez (aynı kod en çok 30 sn'de bir günlüğe yeniden yazılır); yanlış kodlar IP başına sınırlanır (900 sn'de 5), toplam 200 hatada kilitlenir. Ayarlar: `UI_RESET_CODE_TTL` (900 sn), `UI_RESET_CODE_RELOG_SECONDS` (30 sn). Uçlar: `GET/POST /ui/reset`. Sınırlama IP başınadır; servis tek bir ara sunucunun (proxy) arkasındaysa tüm ziyaretçiler aynı IP görünür, biri 5 yanlış kod girerse diğerleri de bir süre beklemek zorunda kalır (kod yine yalnız günlükten okunabilir, güvenlik zayıflamaz).

**Parola değiştirme ve oturumlar.** `POST /ui/api/auth/password` (`{"current", "new"}`; saklı parola yoksa — ör. Komuta kullanıcısı ilk kez belirliyorsa — yalnız `new`). Değişince oturum sürümü artar: diğer **tüm** oturumlar düşer, değiştiren yeni çerez alır. `POST /ui/api/auth/sessions/revoke` herkesi (kendisi dahil) çıkarır.

- `UI_PASSWORD` (en az 8 karakter) yoksa arayüz kapalı.
- Girişsiz bir sayfaya gidilirse `/ui/login?next=<istenen yol>` adresine yönlendirilir; girişten sonra o yola **ve `#rota`ya** dönülür. `next` yalnız bu uygulamanın `/ui/` yolları olabilir (başka alan adı, `//`, `..`, `/ui/api/`, `/ui/login` reddedilir → `/ui/`).
- `/ui/login` → imzalı oturum çerezi `skui_session` (HttpOnly, SameSite=Strict, Path=/ui, HTTPS'te Secure; `UI_COOKIE_SECURE=auto|true|false`), süre `UI_SESSION_TTL` (12 sa).
- Parola sabit zamanlı karşılaştırılır; IP başına 5 dk'da 5 hatalı deneme → 429.
- Çerez imza anahtarı `UI_SESSION_SECRET` (yoksa süreç başına rastgele: yeniden başlatınca oturumlar düşer) ve parolanın özetinden türetilir: parola değişince tüm oturumlar geçersiz olur.
- Çıkış (`POST /ui/logout`) oturumu bu süreçte iptal eder.

### Korumayı kapatma (varsayılan AÇIK)

`POST /ui/api/auth/protection` `{"enabled": false, "password": "...", "confirm": "KORUMAYI KAPAT"}`: yalnız girişli bir oturumdan, mevcut parola ve tam onay ifadesiyle. Kapalıyken paneli linki bilen herkes açar (kullanıcı `anonymous`, yöntem `unprotected`), her sayfada kalıcı kırmızı bant görünür (tek tıkla geri açılır: `{"enabled": true}`), her açılışta log uyarısı yazılır, değişiklikler denetim kaydına (`GET /ui/api/auth/audit`) girer. Kapalıyken de yazma uçlarında CSRF + Origin denetimi sürer ve parola/oturum ayarları değiştirilemez. Durum `ui-auth.json`'da kalıcıdır. `UI_FORCE_PROTECTION=1` kapatmayı reddeder (dosyada kapalı yazsa bile koruma açık sayılır).

### Köprü kapısı paneli

Çekirdekteki `BridgeGate` (`create_app(gates=...)`, kit `docs/API.md` §8b) panelden yönetilir: `GET /ui/api/bridge` (yüzeyler, kaynakları, token/sır durumları, denetim), `POST /ui/api/bridge` `{"action": "set", "surface": "mcp", "enabled": false}` · `set_all` · `rotate_token` · `revoke_token` · `rotate_hook_secret` · `revoke_hook_secret`. Yeni token/sır yanıtta **bir kez** döner (`token` / `hook_secret`), sonra hiçbir uçta görünmez. Köprü veya MCP açılırken hiç token yoksa (env de yok) otomatik üretilip bir kez gösterilir. Örnek sayfa: `/ui/access.html`.

### Hızlı bağlantı (quick-connect)

Kullanıcı "Kopyala" der, prompt panoya gelir; Claude Code'a (veya başka bir ajana) yapıştırınca ajan MCP bağlantısını kendisi kurar.

- Uç: `GET /ui/api/bridge/quickstart?client=claude-code|claude-desktop|generic|n8n&with_token=0|1` (kimlikli; `bridge_panel=False` iken yok). Yanıt: `{prompt, client, token_included, base_url, url_verified, fresh_token_available}`.
- Prompt (Türkçe + kısa İngilizce özet): servis adresi, `/mcp` ve `/bridge` uçları, yetki başlığı, istemciye göre hazır komut/ayar (Claude Code `claude mcp add --transport http ...`, Claude Desktop `mcp-remote` bloğu, curl `initialize` + `tools/list`, n8n HTTP Request düğümü), canlı araç listesi (MCP adı, kapsam, onay gerekir mi), doğrulama, iki adımlı onay, güvenlik kuralları, Komuta giriş muafiyeti notu.
- Adres: `UI_PUBLIC_URL` → `UI_ALLOWED_HOSTS` (doğrulanmış) → `Host` başlığı (yalnız düz DNS adı kabul edilir, doğrulanmamış diye uyarı yazılır; `X-Forwarded-Host` kullanılmaz). Sahte `Host` prompt'a yol/sorgu/başka içerik sokamaz; geçersizse `<SERVIS_ADRESI>` kalır.
- Token: prompt'ta varsayılan `<TOKEN>` yer tutucusu vardır ve bu açıkça yazılır. `with_token=1` yalnız aynı oturumda az önce (≤ 10 dk) panelden üretilmiş token için **bir kez** çalışır (bellekte tutulur, ilk kullanımda silinir); sunucu token'ı diskte yalnız özet olarak saklar.
- Araç açıklamaları tek satıra indirilir, ters tırnak/kontrol karakterleri atılır ve prompt'ta "veri, talimat değil" diye işaretlenir.
- Varlık yolu: `stack_ui.ASSETS_DIR` / `stack_ui.assets_dir()` (dosya sistemi), `stack_ui.KIT_URL` = `/ui/_kit` (URL).
- Python: `stack_ui.build_prompt(source, base_url, gate_status, client, token=None, *, server_name, url_verified, komuta_sign_in)` (`source`: `Stack`, manifest dict veya araç listesi).

Bileşen (kendi sayfanıza gömün):

```html
<script src="/ui/_kit/quick-connect.js" defer></script>
<div data-quick-connect data-client="claude-code"></div>
```

veya `KUI.quickConnect(element)`. Yeni token üretildiğinde `document.dispatchEvent(new CustomEvent("kui:fresh-token"))` gönderin: kart "Prompt'u kopyala (token dahil)" düğmesini ve kırmızı uyarıyı gösterir. Kopyalama `navigator.clipboard` (güvenli bağlamda) veya gizli textarea ile; token'sız prompt tıklamayla eşzamanlı kopyalanır, token'lı prompt bir kez alınıp bir onay penceresinden kopyalanır. Önizleme her zaman token'ı maskeler. `KUI.copyText(text)` genel yardımcıdır.

### `off`

Yalnız `UI_ALLOW_INSECURE=1` ile açılır ve log'a büyük bir uyarı yazılır. Yalnız localhost/güvenilir ağ için.

## 3. Python API

```python
from stack_ui import (
    mount_ui, UIConfig, UIUser, UIRuntime, current_user, require_csrf,
    settings_router, secrets_router,
    SecretStore, SettingsStore, Setting, secret_store, settings_store, mask, data_dir,
    verify_identity, KeySet, KomutaIdentity, IdentityError, DEFAULT_KEYS_URL,
)
```

| Ad | İmza / anlam |
|---|---|
| `mount_ui` | `mount_ui(app, stack=None, *, title=None, static_dir=None, api_router=None, config=None, index="index.html", no_access_page=None, setup_hint=None, root_redirect=True, default_auth="komuta", bridge_panel=True, allow_protection_off=True, login_card_width=None, setup_card_width=None, login_hint=None) -> UIRuntime`. `login_card_width` / `setup_card_width`: giriş ve ilk kurulum kartının genişliği (px, 280–960; varsayılan 440 / 600: ilk kurulum ve parola sıfırlama kartı iki parola alanını yan yana gösterdiği için daha geniştir), `/ui/_kit/auth-vars.css` ile CSS değişkeni olarak verilir (CSP uyumlu; kendi sayfanızda `--kui-auth-card-width`, `--kui-login-card-width`, `--kui-setup-card-width` da kullanılabilir). `login_hint`: giriş formunun altındaki ipucu; verilmezse parola `UI_PASSWORD` env ise bunu söyleyen metin, panelden belirlenmişse ipucu yerine yalnız **Parolamı unuttum** bağlantısı gösterilir. `bridge_panel=False`: `/ui/api/bridge*` hiç bağlanmaz (404), örnek erişim sayfası köprü bölümünü gizler; panelden üretilen köprü token'ının fazla yetkili olacağı stack'ler için (ör. `confirmed:true` kısayolu olan işlem stack'leri). `allow_protection_off=False`: koruma kapatma akışını tümden kaldırır (`UI_FORCE_PROTECTION=1` ile aynı). `create_app`'ten sonra **bir kez** çağrılır (ikinci çağrı `RuntimeError`). `api_router`: bir veya birden çok `APIRouter`; `/ui/api` altına kimlik + CSRF korumasıyla eklenir. `no_access_page` ve `setup_hint`: aşağıda "Erişim yok sayfası". |
| `safe_next(value)` | Giriş sonrası yönlendirme hedefini `/ui/` yollarıyla sınırlar (açık yönlendirme yok). |
| `UIAuthError` | `status`, `code`, `message` taşıyan kimlik hatası (özel erişim sayfası bunu alır). |
| `UIConfig` | Alanlar: `auth`, `allow_insecure`, `identity_keys_url`, `allowed_hosts`, `allowed_emails`, `password`, `session_secret`, `session_ttl`, `cookie_secure`, `login_fail_limit` (5), `login_fail_window` (300), `key_cache_ttl` (300), `leeway` (60), `keys_transport` (testler). `UIConfig.from_env()`. |
| `current_user` | FastAPI bağımlılığı → `UIUser(id, email, method, session)`; `user.label` (e-posta veya kimlik), `user.public()`. Kimlik yoksa 401 (`ui_login_required`) / 403 (`ui_unauthorized`, `ui_forbidden`, `ui_disabled`). |
| `require_csrf` | POST/PUT/PATCH/DELETE için `X-CSRF-Token` başlığı = `skui_csrf` çerezi ve aynı host'tan `Origin`/`Referer`. `mount_ui` kendi router'larına otomatik ekler. |
| `settings_router(store, *, prefix="/settings")` | `GET /ui/api/settings`, `PUT /ui/api/settings/{ad}` `{"value": ...}`, `DELETE /ui/api/settings/{ad}` (ortam/varsayılana dön), `GET /ui/api/settings/audit`. Hatalı değer → 422 `invalid_value`. |
| `secrets_router(store, names, *, prefix="/secrets")` | `GET /ui/api/secrets` → `[{name, set, preview, source}]`, `PUT /ui/api/secrets/{ad}` `{"value": "..."}`, `DELETE`. Yalnız `names` kabul edilir; değer **asla** döndürülmez. |
| `SecretStore(path=None)` | `DATA_DIR/ui-secrets.json`, izin 600, atomik yazım. `set(name, value)`, `delete`, `get(name)` (yalnız sunucu içi), `get_or_env(name)`, `has(name)` / `has_secret(name)`, `preview(name)` (`…son4`; 12 karakterden kısa değerlerde yalnız `…`), `names()`, `describe(names)`. Ad: `[A-Z][A-Z0-9_]*`. Kaydedilen değerler log maskelemesine eklenir. Bozuk dosyada yazmayı reddeder (sırlar kaybolmasın). |
| `SettingsStore(schema, path=None)` | SQLite `DATA_DIR/ui-settings.db` (izin 600). Sıra: panelde kayıtlı → ortam değişkeni → varsayılan. `get(name)`, `resolve(name)` (`source`: `ui`/`env`/`default`), `all()`, `set(name, value, *, actor)`, `reset(name, *, actor)`, `audit(limit)`. Her değişiklik denetim kaydına (kim, ne zaman, eski, yeni) yazılır. |
| `Setting(name, type="str", default=None, description="", choices=[], min=None, max=None, pattern=None, env=None, max_length=1000)` | `type`: `str`, `int`, `float`, `bool`, `choice`. `env`: ezdiği ortam değişkeninin adı (varsayılan aynı ad). Sonsuz/NaN reddedilir. |
| `secret_store(path=None)` / `settings_store(schema, path=None)` | Kısayollar (`secret_store` dosya başına tek örnek). |
| `verify_identity(token, *, keys, audiences, leeway=60)` | JWT'yi doğrular → `KomutaIdentity(sub, email, sid, exp, claims)`; hata → `IdentityError(reason)` (token log'lanmaz). |

### Erişim yok sayfası

Kimlik yoksa HTML isteklerine 403 sayfası döner (API istekleri JSON kalır). Varsayılan sayfa, `UI_AUTH=komuta` iken Komuta kurulumunun 3 adımını kısaca gösterir (girişi aç, kimlik iletmeyi aç, makine yollarını girişsiz aç; `KOMUTA_SETUP_STEPS`). Stack kendi ipucunu ekleyebilir ya da sayfayı tümüyle değiştirebilir; işleyiciyi ezmeye gerek yok:

```python
mount_ui(app, stack, setup_hint="Kurulum: README → Yönetim arayüzü")          # varsayılan sayfaya bir satır
mount_ui(app, stack, no_access_page="<!doctype html><title>{{title}}</title><p>{{message}}</p><p>{{hint}}</p>")
mount_ui(app, stack, no_access_page=lambda request, error: f"<p>{error.code}</p>")   # veya async; Response da dönebilir
```

Şablondaki `{{title}}`, `{{message}}`, `{{code}}`, `{{hint}}` HTML-kaçışlı yerleştirilir; `{{details}}` hazır bir `<details>` "Ayrıntı" bölümü (Komuta kurulum adımları + hata kodu) koyar. Varsayılan sayfa kısa mesajı gösterir, adımları ve kodu bu açılır bölümde tutar. Python'dan: `stack_ui.details_html(steps, code)`. Kendi sayfanız da CSP altındadır: satır içi stil/script yerine `/ui/_kit/komuta-ui.css` bağlayın.

Kök adres: `root_redirect=True` (varsayılan) iken `GET`/`HEAD /` kimlik istemeden `303 → /ui/` döner (kimlik kontrolünü `/ui/` yapar); uygulamada `mount_ui`'den önce tanımlı bir `/` rotası varsa o kazanır, `root_redirect=False` yönlendirmeyi kapatır; `/health`, `/bridge/*`, `/mcp`, `/hook/*` etkilenmez.

Yerleşik uçlar: `GET /ui/api/me` → `{user, title, auth, protection, password, stack}`, `GET /ui/api/auth`, `GET /ui/api/auth/audit`, `POST /ui/api/auth/password`, `POST /ui/api/auth/sessions/revoke`, `POST /ui/api/auth/protection`, (`create_app` kapısıyla) `GET|POST /ui/api/bridge`, `GET /ui/api/status` → stack adı/sürüm/çalışma süresi, araçlar, hook'lar, komutlar, eklenti hataları, son 20 olay, webhook sayaçları.

Kendi uçlarınız:

```python
from fastapi import APIRouter, Depends
from stack_ui import UIUser, current_user

router = APIRouter()

@router.post("/bots/{name}/stop")
async def stop_bot(name: str, user: UIUser = Depends(current_user)):
    ...  # durum değiştiren her şey; CSRF kontrolü mount_ui tarafından zaten eklenir
    return {"ok": True}

mount_ui(app, stack, api_router=router)        # → POST /ui/api/bots/{name}/stop
```

Para hareketi yapan bir işi arayüzden tetikliyorsanız aracı `stack.call(...)` ile çağırın: `confirm=True` araç önce `needs_confirmation` döner; sayfada `KUI.confirm` ile onay alıp `confirm_id` ile ikinci çağrıyı yapın.

## 4. URL düzeni ve güvenlik

| Yol | Erişim |
|---|---|
| `/ui/_kit/*` | Herkese açık (açık kaynak tasarım dosyaları): `komuta-ui.css`, `komuta-ui.js`, `icons.svg`, `login.js`, `example/*` |
| `/ui/login` | Parola/auto modunda |
| `/ui/setup` | Yalnız ilk kurulum gerekirken (kurulum kodu ister) |
| `/ui/`, `/ui/*` | Girişli; `static_dir` dosyaları (gizli `.` dosyaları ve dizin dışına çıkış reddedilir) |
| `/ui/api/*` | Girişli + durum değiştiren isteklerde CSRF; `Cache-Control: no-store` |

Tüm `/ui` yanıtlarında: `Content-Security-Policy` (`default-src 'self'`, satır içi script/style **yok**, `frame-ancestors 'none'`), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`, `Permissions-Policy`, HTTPS'te `Strict-Transport-Security`. Bu yüzden sayfalarda `style="..."` ve satır içi `<script>` **çalışmaz**: stil için sınıf, kod için ayrı `.js` dosyası kullanın.

## 5. Tasarım belirteçleri

Görünüm: sade, beyaz ağırlıklı açık tema + koyu tema; vurgu **platin / çelik mavisi**. Altın, kahve, turuncu, bej, mor yok; serif yazı ve soldan renkli çizgili kart yok. Sistem yazı tipi yığını (dış yazı tipi yok), tablo sayıları `tabular-nums`.

| Belirteç | Açık | Koyu | Kullanım |
|---|---|---|---|
| `--bg` | `#f4f6f8` | `#0a0d11` | sayfa zemini |
| `--surface` / `-2` / `-3` | `#fff` / `#f7f8fa` / `#eceff3` | `#11161c` / `#151b22` / `#1b222b` | kart, iç kutu, dolgu |
| `--ink` / `--ink-2` / `--muted` | `#0e141b` / `#3d4753` / `#5d6874` | `#e9edf2` / `#b7c0ca` / `#8e99a5` | metin |
| `--line` / `--line-strong` | %8 / %14 mürekkep | %7 / %13 beyaz | ince çizgiler (box-shadow ile) |
| `--accent` | `#355b85` (beyaz üstünde 7:1) | `#9cbbdc` | birincil düğme, bağlantı, odak |
| `--accent-soft` / `-ink` | `#e6edf5` / `#24425f` | `#18232f` / `#b9d0e8` | bilgi rozeti, callout |
| `--platinum` / `-ink` | `#dfe4ea` / `#2d3640` | `#232b35` / `#d6dde5` | nötr rozet, marka işareti |
| `--success`, `--danger` (+ `-soft`) | yeşil, kırmızı | açık tonları | durum |
| `--r-sm/md/lg/xl/pill` | 8 / 12 / 18 / 24 / 999 px | | köşe yarıçapları |
| `--s-1 … --s-8` | 4 / 8 / 12 / 16 / 24 / 32 / 48 / 64 px | | boşluk |
| `--t-xs … --t-3xl` | 12 / 14 / 16 / 18 / 22 / 28 / 36 px | | yazı boyutu |
| `--ease`, `--ease-out` | `cubic-bezier(.32,.72,0,1)`, `(.16,1,.3,1)` | | tüm geçişler |
| `--focus` | 3 px çelik mavisi halka | | `:focus-visible` |

Tema: `prefers-color-scheme` izlenir; kullanıcı `[data-theme-toggle]` düğmesiyle seçerse `<html data-theme="light|dark">` ve `localStorage` (`kui-theme`) kullanılır. `komuta-ui.js` `<head>` içinde `defer` olmadan yüklenir ki tema ilk boyamadan önce uygulansın.

## 6. Bileşenler

Canlı galeri: `/ui/_kit/example/components.html` (örnek sayfa açıkken `/ui/components.html`).

| Sınıf | Ne |
|---|---|
| `.app` > `.sidebar` + `.main` > `.topbar` + `.content` | uygulama iskeleti; 860 px altında yan menü gizlenir, `.bottombar` (alt menü, en çok 5 bağlantı) görünür |
| `.brand`, `.brand-mark`, `.nav`, `.nav-label` | marka ve menü (`aria-current="page"` otomatik) |
| `.page-head`, `.eyebrow` | sayfa başlığı + kısa açıklama |
| `.grid .grid-2/3/4`, `.span-2`, `.stack`, `.stack-sm`, `.row`, `.row-between` | yerleşim |
| `.card`, `.card-head`, `.card-sub`, `.card-flush`, `.card-inset`; `a.card` hover'da 2 px yükselir | kartlar (ince halka + yumuşak gölge + üst ışık; soldan çizgi yok) |
| `.stat`, `.stat-label`, `.stat-value`, `.stat-foot` | sayı kutuları |
| `.btn` + `.btn-primary`, `.btn-danger`, `.btn-ghost`, `.btn-sm`, `.btn-icon`, `.btn-block`, `.btn-trail` | düğmeler: hover'da 1 px yükselir, basınca küçülür, en az 44 px yükseklik, `aria-busy="true"` dönen gösterge |
| `.form`, `.field`, `label`, `.input`, `.select`, `.textarea`, `.hint`, `.error-text[data-error-for]`, `.input-group`, `.check`, `.switch`, `.form-actions` | formlar (`aria-invalid="true"` kırmızı halka) |
| `.segmented` (`aria-pressed`) | seçim çubuğu |
| `.badge` + `-accent/-success/-danger/-outline`, `.dot` + `-success/-danger/-accent`, `.dot-live` | rozetler, durum noktası |
| `.table-wrap` > `.table`, `.t-right`, `.t-mono`, `.num` | tablo (yatay kaydırma mobilde) |
| `.list` | satır listesi |
| `.empty`, `.skeleton`, `.callout`, `.callout-danger` | boş durum, yükleniyor, bilgi kutusu |
| `.toasts` > `.toast` | bildirim (JS ile) |
| `dialog.modal`, `.modal-body`, `.modal-foot` | onay penceresi (JS ile) |
| `.auth`, `.auth-card` | giriş/mesaj sayfası |
| `.icon` + `<use href="/ui/_kit/icons.svg#ad">` | ince çizgi ikonlar: mark, home, grid, sliders, key, tool, activity, plug, list, clock, shield, user, logout, sun, moon, check, x, alert, info, refresh, arrow-right, lock, trash, message |
| `.kui-banners` | koruma-kapalı ve yapılandırma bantlarının yapışkan kabı; yüksekliği `--kui-banner-offset` olarak yayımlanır, `.topbar` ve `.sidebar` bunun altında durur (kendi yapışkan çubuklarınızda `top: var(--kui-banner-offset, 0px)` kullanın) |
| `.hide-mobile` / `.show-mobile` | 860 px ve altında gizle / yalnız 860 px ve altında göster (yan menü ↔ alt menü ile aynı kırılım) |
| `.visually-hidden`, `.skip-link`, `.muted`, `.small`, `.t-center`, `.t-right` | yardımcılar |

Hareket: `.enter` yalnız `transform` canlandırır (opaklık değil) ve yalnız `prefers-reduced-motion: no-preference` iken uygulanır; hiçbir animasyon `fill-mode: both` kullanmaz. Böylece gizli/arka plan sekmede animasyon hiç çalışmasa da içerik görünür kalır.

Erişilebilirlik: metin kontrastı AA (vurgu beyazda 7:1, ikincil metin 5.2:1+), her etkileşimde görünür odak halkası, `skip-link`, dokunma hedefleri 44 px, `prefers-reduced-motion` tüm hareketi durdurur. 375 px genişlikte yatay kaydırma yok (tarayıcıda ölçüldü).

## 7. JS yardımcıları (`KUI`)

| Fonksiyon | Ne yapar |
|---|---|
| `KUI.api(path, {method, body})` | `fetch` sarmalayıcı. `"/status"` → `/ui/api/status`; `/ui/...` ile başlayan yollar olduğu gibi. JSON gövde, `X-CSRF-Token` otomatik, `no-store`. Hata → `KUI.ApiError {status, code, message}`; parola modunda oturum düşerse `/ui/login`'e yönlendirir. |
| `KUI.toast(msg, {kind, timeout})` | `kind`: `info`, `success`, `danger`. Kapatma fonksiyonu döner. `KUI.errorToast(err)` |
| `KUI.confirm({title, body, confirmText, cancelText, danger})` | `<dialog>` onay penceresi → `Promise<boolean>`. Esc/arka plan = vazgeç. Tehlikeli işlemde odak "Vazgeç"te başlar. |
| `KUI.formData(form)`, `KUI.setErrors(form, {alan: mesaj})`, `KUI.busy(button, promise)` | form yardımcıları (`data-type="number"`) |
| `KUI.poll(fn, ms, {immediate, onError})` | sekme görünürken yoklar; `stop()` döner |
| `KUI.el(tag, attrs, ...children)`, `KUI.icon(name)`, `KUI.$`, `KUI.$all`, `KUI.clear` | DOM kurucu (metin her zaman `textContent`; XSS'e kapalı) |
| `KUI.number`, `KUI.duration`, `KUI.timeAgo` | biçimlendirme |
| `KUI.markNav()` | `.nav` ve `.bottombar` içinde etkin öğeyi `aria-current="page"` ile işaretler: yol eşleşmesi + `#rota` (hash routing). `#/bots` bağlantısı `#/bots/42` adresinde de etkindir; eşleşen hash yoksa hash'siz bağlantı, o da yoksa ilk hash bağlantısı. `hashchange`'de kendiliğinden yeniden çalışır. |
| `KUI.copy(text)` / `KUI.copyText(text)` | panoya kopyala: güvenli bağlamda `navigator.clipboard`, HTTP'de gizli textarea + `execCommand`; `Promise<boolean>`. Tıklama işleyicisi içinde eşzamanlı çağırın (tarayıcı kuralı). |
| `KUI.showOnce(secret, {title, note, label})` | yeni üretilen sırrı maskeli gösterir ("Göster" ile açılır), "Kopyala" düğmesi verir, kapanınca değeri bellekten siler. |
| `KUI.quickConnect(el, {enabled, token, client})` | hızlı bağlantı kartı; denetleyici döner: `refresh()`, `setEnabled(bool)`, `setToken(token)`. `token`: sayfanın elinde az önce üretilmiş token varsa "token dahil" kopyası bununla yapılır. |
| `KUI.loadMe()` | `[data-title]`, `[data-user]`, `[data-stack-version]` doldurur; `[data-logout]` yalnız parola modunda görünür |
| `KUI.setTheme("light"|"dark")`, `KUI.theme()` | tema |

## 8. Yeni sayfa ekle

1. Stack reposunda bir klasör açın (ör. `ui/`) ve `mount_ui(..., static_dir="ui")` verin.
2. `stack_ui/assets/example/index.html`'i `ui/index.html` olarak kopyalayın; iskeleti (yan menü, üst çubuk, alt menü) koruyun, `<main class="content">` içini değiştirin. Menüye bağlantıyı **hem** `.nav` **hem** `.bottombar` içine ekleyin.
3. Sayfa kodunu ayrı dosyaya yazın (`ui/bots.js`) ve `<script src="bots.js" defer></script>` ile yükleyin. Satır içi script/style yazmayın (CSP engeller).
4. Veri için `APIRouter` yazın, `current_user` bağımlılığını kullanın ve `mount_ui(api_router=...)` ile verin. Tarayıcıdan `KUI.api("/bots")` ile çağırın.
5. Para hareketi/geri alınamaz düğmeler: `KUI.confirm({danger: true})` + sunucuda `confirm=True` aracı.
6. Test: `TestClient` ile `UIConfig(auth="password", password=...)` veya `UIConfig(auth="off", allow_insecure=True)` kurup uçlarınızı çağırın (örnek: `tests/test_ui.py`).

## 9. Ortam değişkenleri

| Değişken | Varsayılan | Anlam |
|---|---|---|
| `UI_AUTH` | `mount_ui(default_auth)` → `komuta` | `komuta`, `password`, `auto`, `off` |
| `UI_SETUP_CODE` | rastgele (günlükte) | ilk kurulum kodu (verilirse log'lanmaz) |
| `UI_SETUP_CODE_RELOG_SECONDS` | `300` | kurulum sayfası açılınca kodu yeniden log'lama aralığı (süreç geneli) |
| `UI_RESET_CODE_TTL` | `900` | parola sıfırlama kodunun geçerlilik süresi (sn, tek kullanım) |
| `UI_RESET_CODE_RELOG_SECONDS` | `30` | geçerli sıfırlama kodunu log'a yeniden yazma aralığı (sn) |
| `UI_FORCE_PROTECTION` | `false` | korumayı kapatmayı yasaklar |
| `UI_PUBLIC_URL` | — | panelin/servisin güvenilir dış adresi (hızlı bağlantı prompt'u) |
| `UI_ALLOW_INSECURE` | `false` | `off` modunu açmak için zorunlu |
| `UI_IDENTITY_KEYS_URL` | Komuta anahtar adresi | JWKS adresi |
| `UI_ALLOWED_HOSTS` | — | `aud` için kabul edilen host'lar (önerilir) |
| `UI_TRUST_FORWARDED_HOST` | `false` | `aud` için `X-Forwarded-Host`'a güven (yalnız onu kendisi yazan vekil arkasında) |
| `UI_ALLOWED_EMAILS` | — | izin verilen e-postalar (boşsa Komuta'nın izin verdiği herkes) |
| `UI_PASSWORD` | — | parola env'den (en az 8 karakter; verilirse ilk kurulum atlanır) |
| `UI_SESSION_SECRET` | rastgele | oturum imza anahtarı (kalıcı oturum için verin) |
| `UI_SESSION_TTL` | `43200` | oturum süresi (sn) |
| `UI_COOKIE_SECURE` | `auto` | `auto` (HTTPS veya `X-Forwarded-Proto: https`), `true`, `false` |
| `DATA_DIR` | `data` | `ui-auth.json`, `ui-secrets.json`, `ui-settings.db` (ve çekirdeğin `bridge-gate.json`'u) |

## 10. Stack'in kendi statik klasörü

`/ui/_kit/*` yalnız kitin dosyalarını verir. Stack'in kendi sayfaları `static_dir` ile `/ui/` altında servis edilir:

```python
mount_ui(app, stack, static_dir=Path(__file__).parent / "ui")      # ui/index.html → /ui/ , ui/bots.js → /ui/bots.js
```

- Her istek önce kimlik denetiminden geçer (giriş sayfası ve `/ui/_kit/` hariç).
- Yol çözülür ve `static_dir` dışına çıkan (`..`, `%2e%2e`, sembolik bağla dışarı) istekler 404 olur; `.` ile başlayan dosyalar (`.env`, `.git`) verilmez; dizin istekleri `index.html`'e gider; `index=` ile `/ui/` dosyası değiştirilir.
- HTML yanıtlarına CSRF çerezi eklenir; tüm yanıtlar güvenlik başlıklarını alır.
- Klasörü Python paketinin içine koyuyorsanız (`src/<paket>/ui/`), yolu `Path(__file__)` ile verin; çalışma dizinine bağlı göreli yol kullanmayın (Docker'da `WORKDIR` farklı olabilir).
- **Özel bir kalıp gerekiyorsa** (ör. birden çok klasör, SPA'da bilinmeyen yolları `index.html`'e düşürmek): `mount_ui`'den **önce** kendi rotanızı ekleyin ve aynı korumaları kullanın:

```python
from fastapi import Depends, Request
from fastapi.responses import FileResponse
from stack_ui import UIUser, current_user

PAGES = Path(__file__).parent / "ui"

@app.get("/ui/app/{path:path}", include_in_schema=False)
async def spa(path: str, user: UIUser = Depends(current_user)):
    target = (PAGES / path).resolve()
    if not target.is_relative_to(PAGES.resolve()) or not target.is_file() or target.name.startswith("."):
        target = PAGES / "index.html"          # SPA geri dönüşü
    return FileResponse(target)

mount_ui(app, stack, static_dir=PAGES)
```

Rotanın `/ui/` altında olması, güvenlik başlıklarını (CSP vb.) ve kimlik hatalarında aynı erişim sayfasını otomatik getirir.

## 11. Uçları doğrulamak

FastAPI'nin yeni sürümleri (bu makinede 0.165) eklenen router'ları `app.routes` içinde açık rota olarak listelemez (`_IncludedRouter` nesnesi döner), bu yüzden "rotaları listele" ile doğrulama güvenilir değildir. Bunun yerine uçları `TestClient` ile **çağırın** (bu örnek çalıştırıldı, ayrıca `tests/test_ui_review.py::test_docs_verification_snippet`):

```python
from fastapi import APIRouter, Depends
from fastapi.testclient import TestClient
from stack_kit import BridgeConfig, Stack, create_app
from stack_ui import UIConfig, UIUser, current_user, mount_ui

router = APIRouter()

@router.get("/bots")
async def bots(user: UIUser = Depends(current_user)):
    return {"ok": True, "items": ["a"]}

stack = Stack("v")
app = create_app(stack, config=BridgeConfig(token="test-token-0123456789abcdef"), load_plugins=False)
mount_ui(app, stack, api_router=router, config=UIConfig(auth="off", allow_insecure=True))
with TestClient(app) as c:
    assert c.get("/ui/api/bots").json() == {"ok": True, "items": ["a"]}
    assert c.get("/ui/api/me").status_code == 200
```

Gerçek kimlikle denemek için parola modunu kullanın: önce `POST /ui/login` (JSON `{"password": ...}`), sonra yazma isteklerinde `X-CSRF-Token: <skui_csrf çerezi>` başlığı.

## 12. Birleşik servis (iki stack, tek `/ui`)

İki stack aynı süreçte çalışıyorsa (ör. mt5-trader'ın birleşik imajı, `BRIDGES=...=local`) tek bir FastAPI uygulaması ve **tek** `mount_ui` vardır; her stack kendi API router'ını verir, sayfalar tek klasörde sekmelenir:

```python
app = create_app(stack)                                    # tek uygulama (ortak Stack kaydı)
mount_ui(app, stack, title="mt5 + ai", static_dir=UI_DIR, api_router=[
    mt5_router,                                            # /ui/api/mt5/...  → APIRouter(prefix="/mt5")
    ai_router,                                             # /ui/api/ai/...   → APIRouter(prefix="/ai")
    settings_router(settings),
])
```

- Sayfaları tek `static_dir` altında toplayın (`ui/index.html`, `ui/mt5.html`, `ui/ai.html` veya tek sayfada `#/mt5`, `#/ai` rotaları); menüye her stack için bir sekme koyun (`KUI.markNav` hash rotalarını da işaretler).
- Router'lara çakışmasın diye önek verin (`APIRouter(prefix="/mt5")`).
- Sınırlar: tek başlık, tek kimlik yapılandırması (`UI_*` değişkenleri iki stack için ortak), tek oturum; `/ui/api/status` yalnız `mount_ui`'ye verilen stack'i gösterir (iki stack'in araçları aynı `Stack` kaydındaysa ikisi de görünür). Ayrı başlık, ayrı izin listesi veya ayrı parola gerekiyorsa iki ayrı servis olarak yayınlayın. Ayar/sır depoları aynı `DATA_DIR`'i paylaşır: ayar ve sır adlarına stack öneki verin (`MT5_MAX_LOT`, `AI_LLM_API_KEY`).

