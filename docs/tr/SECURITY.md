[English](../SECURITY.md) · Türkçe

# Güvenlik — komuta-stack-ui

## Tehdit modeli

Servis internete açıktır ve **linki bilen herkes** adrese ulaşabilir. Panel (`/ui`) ve makine yolları (`/bridge/*`, `/mcp`, `/hook/*`, çekirdek `stack_kit`) kendi korumalarına dayanır; ağ konumuna veya gizli adrese güvenilmez.

- Panelin varsayılanı kapalıdır: kimlik yoksa 403 (komuta) veya giriş/kurulum (parola).
- Makine yollarının korumaları (token, HMAC) panelden bağımsız çalışır; yüzeyler köprü kapısıyla tümden kapatılabilir (404).
- Parola, token, kurulum kodu hiçbir yanıt/hata/manifest çıktısında görünmez. **Tek istisna:** kurulum kodu günlüğe yazılır (açılışta ve kurulum sayfası açıldığında en sık 5 dakikada bir) (Komuta konsolu → Loglar); günlük erişimi olan herkes ilk kurulumu yapabilir, bu yüzden kodu kullandıktan sonra hemen panelde parolanızı belirleyin.

## İlk kurulum

- Kurulum kodu: 12 karakter, `secrets.choice` ile (yaklaşık 60 bit), tek kullanımlık, süreç başına yeni; sabit zamanlı karşılaştırma; IP başına 15 dk'da 5 hata → 429; süreç toplamı 200 hata → 15 dk süreli kilit (423). Kilit 15 dakika sonra kendiliğinden kalkar; yeniden başlatma yeni kod üretir.
- `UI_SETUP_CODE` ile kendi kodunuzu verebilirsiniz (günlüğe yazılmaz).
- Kurulum beklerken `/ui/setup` açılınca kod yeniden log'a yazılabilir (en sık `UI_SETUP_CODE_RELOG_SECONDS`, varsayılan 5 dk, süreç geneli). Bu, kodu günlüğe erişimi olanlara yeniden gösterir; yanıtlara/sayfaya asla girmez. Günlük erişimi olan herkes kurulumu yapabileceğinden kodu görünce hemen parolayı belirleyin; `UI_SETUP_CODE` kullanırsanız kod hiç log'lanmaz.
- Parola: ≥ 10 karakter, yaygın/tekdüze parola reddi; `hashlib.scrypt(n=2^14, r=8, p=1, dklen=32)`, 16 bayt rastgele tuz; `DATA_DIR/ui-auth.json` izin 600, atomik yazım. Düz metin saklanmaz, log'lanmaz.
- Parola değişimi ve "tüm oturumları kapat" oturum sürümünü artırır: imzalı tüm çerezler geçersiz olur.

## Korumayı kapatma

Varsayılan açık. Kapatmak: girişli oturum + mevcut parola + `KORUMAYI KAPAT` ifadesi. Kapalıyken: her sayfada kırmızı bant, her açılışta log uyarısı, denetim kaydı, kimlik/parola ayarları anonimce değiştirilemez, yazma uçlarında CSRF + Origin sürer. `UI_FORCE_PROTECTION=1` kapatmayı tamamen yasaklar (dosya kurcalansa da koruma açık sayılır). Önerilmez: yalnız güvenilir, kapalı ağda kullanın.

## Köprü kapısı (panelden)

Çekirdekteki `BridgeGate`'in panel uçları: kimlikli + CSRF'li. Yeni token/hook sırrı yalnız o yanıtta bir kez döner; token için yalnız `sha256(tuz:token)` saklanır (sabit zamanlı doğrulama), hook sırrı HMAC için gerekli olduğundan 600 izinli dosyada durur ama geri gösterilmez. Her değişiklik denetim kaydında.

## Panel genel korumaları

- **Varsayılan güvenli:** `UI_AUTH=komuta`; geçerli bir Komuta kimliği yoksa arayüz 403 döner. Yanlış yapılandırma (bilinmeyen mod, eksik `UI_PASSWORD`, `cryptography` yok, `off` ama `UI_ALLOW_INSECURE` yok) arayüzü kapatır.
- **Komuta kimliği:** yalnız `x-komuta-identity` JWT'sine güvenilir: ES256 (başka alg reddedilir), yayımlanan JWKS'teki `kid`, `iss=komuta-access`, `aud` = servisin host'u, `exp`/`nbf`/`sid`/`sub`, ömür ≤ 15 dk. `x-komuta-user-id`/`-email` başlıkları **yok sayılır**. Komuta'nın edge'i dışından doğrudan servise ulaşılabiliyorsa bile imzasız/başka servise ait kimlik geçmez.
- **`aud` için host:** sıra `UI_ALLOWED_HOSTS` → `UI_PUBLIC_URL` host'u → istek `Host` başlığı. Giriş ağ geçidi `Host`'a göre yönlendirdiği için dış istemci başka bir servisin host'unu bu servise taşıyamaz; dahili bir çağıran `Host`'u sahtelese bile token'ın `aud`'u eşleşmelidir. `X-Forwarded-Host` istemci kontrolünde olduğundan varsayılan olarak **yok sayılır** (sızma testi: başka bir Komuta servisinin geçerli kimliği bu başlıkla kabul ediliyordu; düzeltildi). Yalnız onu kendisi yazan bir vekil arkasında `UI_TRUST_FORWARDED_HOST=1`. Yine de **`UI_ALLOWED_HOSTS`'u servisinizin public host'u ile verin**; verilmezse açılışta uyarı log'u ve panelde bilgi bandı çıkar.
- **Komuta yol kuralları (önerilen):** giriş koruması açık, kimlik iletme açık; şu yollar girişten **muaf** (makine yolları, kendi korumaları sürer): `/health` (açık), `/bridge/` (Bearer token), `/mcp` (Bearer token), `/hook/` (HMAC/token). `/ui` ve `/ui/api` girişli kalır.
- **Parola modu:** imzalı HttpOnly + SameSite=Strict çerez (HTTPS'te Secure), sabit zamanlı karşılaştırma, IP başına 5 dk'da 5 deneme, parola değişince tüm oturumlar düşer, çıkış oturumu iptal eder.
- **CSRF:** `/ui/api` üzerindeki POST/PUT/PATCH/DELETE çift gönderim (`X-CSRF-Token` = `skui_csrf` çerezi) ve aynı-host `Origin`/`Referer` ister (komuta modunda da: tarayıcı Komuta oturum çerezini kendiliğinden gönderdiği için).
- **Başlıklar:** sıkı CSP (satır içi script/style yok, `frame-ancestors 'none'`), `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: same-origin`; `/ui/api` yanıtları `no-store`.
- **Gizli değerler:** arayüzden girilen sırlar `DATA_DIR/ui-secrets.json` (izin 600, atomik yazım) içinde durur, hiçbir API değerini döndürmez (yalnız `…son4`), log'da maskelenir. Disk şifrelenmez: `DATA_DIR`'i yalnız servis kullanıcısı okuyabilmeli; yedeklerde bu dosyayı sır gibi koruyun.
- **Ayarlar:** şema doğrulamalı; her değişiklik denetim kaydına (kim, ne zaman, eski, yeni) yazılır.
- **Statik dosyalar:** yalnız `static_dir` içinden; `.` ile başlayan dosyalar ve dizin dışına çıkış reddedilir.

## Bilmekte fayda var

- `iat` taşımayan kimlik token'ı, kalan geçerliliği ≤ 10 dk ise kabul edilir (uzun ömürlü token reddedilir).
- Oturum iptal listesi, hız sınırı sayaçları ve kurulum kilidi bir sonraki yeniden başlatmaya kadar bellekte durur; oturum sürümü ise kalıcıdır.
- Giriş yapan herkes aynı yönetici rolünü alır; kimin girebileceğini `UI_ALLOWED_EMAILS` (komuta modu) veya parola ile belirleyin.
- `DATA_DIR` içindeki dosyalar şifrelenmeden saklanır; dizini ve yedeklerini sır gibi koruyun.


## Oturum anahtarı

`UI_SESSION_SECRET` verilmezse rastgele bir anahtar `DATA_DIR/ui-session.key` dosyasına (izin 600) yazılır ve yeniden başlatmalar ile sürüm geçişleri boyunca korunur; oturumlar düşmez. Parola değişince (veya anahtar silinince) tüm oturumlar geçersiz olur. Yazılabilir bir veri dizini yoksa anahtar süreç başına üretilir ve oturumlar yeniden başlatmada biter; kalıcı oturum için `UI_SESSION_SECRET` verin.
