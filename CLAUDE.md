# CLAUDE.md — komuta-stack-ui

İsteğe bağlı yönetim paneli paketi (`stack_ui`). `stack_kit`'e (../stack-kit) bağımlıdır; kit bu pakete asla bağımlı olmaz. Kılavuz: `docs/UI.md`, güvenlik: `docs/SECURITY.md`, geçiş: `docs/MIGRATION.md`.

## Harita

- `stack_ui/__init__.py` `mount_ui`, `UIConfig`, kimlik (komuta/password/auto/off), CSRF, ilk kurulum, `/ui/api/auth*`, `/ui/api/bridge`, router'lar
- `stack_ui/identity.py` Komuta JWT (ES256) · `auth.py` scrypt parola, oturum sürümü, koruma anahtarı, kurulum kodu · `stores.py` sır/ayar depoları
- `stack_ui/assets/` tasarım dili (CSS/JS/ikon), `login`/`setup`/`message` sayfaları, `example/` (genel bakış, erişim, bileşenler)
- `tests/`, `examples/ui_stack.py`, `scripts/sync-ui.sh`, `skills-shared/` (stack'lere), `.claude/skills/`

## Komutlar (doğrulandı)

- Kurulum: `uv venv --python 3.12 && uv pip install -e ../stack-kit -e ".[dev]"`
- Test: `.venv/bin/python -m pytest -q`
- Örnek: `BRIDGE_TOKEN=dev-token-change-me-0123456789 DATA_DIR=/tmp/ui-demo-data .venv/bin/python examples/ui_stack.py`
- Vendor: `scripts/sync-ui.sh <stack-repo> [--skills]`

## Asla yapma

- Parola/token/kurulum kodunu yanıt, hata veya log'a yazmak (tek istisna: kurulum kodu başlangıç log'una bir kez).
- Güvenli varsayılanı gevşetmek (kimliksiz panel), CSRF'yi atlamak, sırları API'den geri döndürmek.
- Satır içi script/style, dış CDN/yazı tipi; altın/kahve/turuncu/bej/mor renk.
- `stack_kit` içine panel kodu koymak; git commit/push.
