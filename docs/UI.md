English · [Türkçe](tr/UI.md)

# Admin UI (`/ui`) and design language

Every stack can carry a small admin panel: status, setup, settings, secrets. `stack_ui` (the separate, optional package **komuta-stack-ui**; it depends on `stack_kit`, never the reverse) provides the shared infrastructure (identity, CSRF, security headers, static files, settings and secret stores); the stack writes its own pages as plain HTML/CSS/JS. **No build step, no external requests** (no CDN, no web fonts, no analytics).

Contents

1. [Quick start](#1-quick-start)
2. [Auth modes](#2-auth-modes)
3. [Python API](#3-python-api)
4. [URL layout and security](#4-url-layout-and-security)
5. [Design tokens](#5-design-tokens)
6. [Components](#6-components)
7. [JS helpers (`KUI`)](#7-js-helpers-kui)
8. [Add a new page](#8-add-a-new-page)
9. [Environment variables](#9-environment-variables)
10. [The stack's own static folder](#10-the-stacks-own-static-folder)
11. [Verifying endpoints](#11-verifying-endpoints)
12. [Combined service (two stacks, one `/ui`)](#12-combined-service-two-stacks-one-ui)

## 1. Quick start

```python
from stack_kit import create_app                     # core: komuta-stack-kit
from stack_ui import Setting, mount_ui, secret_store, secrets_router, settings_router, settings_store

settings = settings_store([Setting("MAX_LOT", "float", default=0.1, min=0.01, max=5)])
secrets = secret_store()

app = create_app(stack)
mount_ui(app, stack, title="My stack", static_dir="ui", api_router=[
    settings_router(settings),
    secrets_router(secrets, ["TELEGRAM_BOT_TOKEN", "LLM_API_KEY"]),
])
```

A working example (`default_auth="password"`, with first-time setup; run on this machine and tried in a browser):

```bash
uv venv --python 3.12 && uv pip install -e ../stack-kit -e ".[dev]"   # in the stack-ui repo; includes cryptography
BRIDGE_TOKEN=dev-token-change-me-0123456789 DATA_DIR=/tmp/ui-demo-data .venv/bin/python examples/ui_stack.py
# browser: http://127.0.0.1:8080/ui/ → first-time setup; the setup code is in this process's log
```

If `static_dir` is not given, the kit's example page (`stack_ui/assets/example/`) opens: overview, settings, secrets and a component gallery.

## 2. Auth modes

`UI_AUTH` decides. A wrong or missing configuration **closes** the UI (403); it never leaves it open.

### `komuta` (default)

The service is published on Komuta with sign-in protection, and Komuta forwards the visitor's identity in the `x-komuta-identity` header as an ES256-signed JWT. The kit checks:

- `alg` only `ES256` (none, HS256, RS256 are rejected);
- `kid` is in the published key set (`UI_IDENTITY_KEYS_URL`, default `https://api.komuta.io/api/devopszon/access-protection/identity-keys`; JWKS format, 5 min cache; refresh at most every 30 s for an unknown `kid`);
- the signature is verified with the P-256 public key;
- `iss == "komuta-access"`, `aud` is the service's own host: `UI_ALLOWED_HOSTS` → the host of `UI_PUBLIC_URL` → the request `Host` header. `X-Forwarded-Host` is **not used**, because the client can change it (only with `UI_TRUST_FORWARDED_HOST=1`, behind a proxy that writes it itself). If `UI_ALLOWED_HOSTS`/`UI_PUBLIC_URL` are missing, a warning is logged at startup and a permanent info banner shows in the panel. `exp`/`nbf` (60 s clock skew), lifetime ≤ 15 min; without `iat` the remaining validity must be ≤ 10 min; `sid` and `sub` are required;
- if `UI_ALLOWED_EMAILS` is set, `email` must be in the list;
- the `x-komuta-user-id` / `x-komuta-user-email` headers are **ignored**.

The `cryptography` package is required (a komuta-stack-ui dependency; a stack that vendors it must add `cryptography` to `requirements.txt`); without it the UI stays closed and an error is logged.

On the Komuta side (console or Komuta MCP; it cannot be expressed in the manifest): turn on sign-in for the service, turn on identity forwarding, and exempt the machine paths from sign-in: `/health`, `/bridge/`, `/mcp`, `/hook/`. These paths keep working with their own token/HMAC protection; `/ui` stays behind sign-in.

### Default mode: `default_auth`

If the `UI_AUTH` environment variable is not set, `mount_ui(..., default_auth=...)` decides: `"komuta"` (default; like mt5-trader), `"password"` (like ai-bot, with first-time setup) or `"auto"` (Komuta identity if a valid `x-komuta-identity` is present, otherwise a password session). `UI_AUTH` always takes precedence.

### `password` (self-hosters)

**First-time setup.** If there is no `UI_PASSWORD` and no stored password, the panel opens the `/ui/setup` page. So that whoever finds the link first cannot take over the panel, the form asks for a **setup code**:

- The code is written to the log **once** when the service starts: `Kurulum kodu / setup code (one-time, changes on restart): XXXX-XXXX-XXXX`. On Komuta: console → service → **Loglar** (Logs) tab. The code is 12 characters (`A-Z` and `2-9`, no look-alike characters), generated with `secrets`, single-use, and renewed on restart; it appears in no other log, response or error output. To supply your own code, use `UI_SETUP_CODE`.
- Because the Komuta Logs tab shows the last few minutes by default, the code must stay findable later: while waiting for first-time setup, every time `/ui/setup` is opened, if at least `UI_SETUP_CODE_RELOG_SECONDS` (default 300) seconds have passed since the last write, the code is written to the log again in the same format (`Kurulum kodu / setup code: XXXX (kurulum sayfası açıldı)`). The interval is process-wide (refresh spam does not fill the log). The code goes only to the log: it never enters the page HTML, responses or the API. A code supplied with `UI_SETUP_CODE` is never logged; it is not logged after setup finishes either. The hint on the page: search for `kod` in Logs, pick a wide time range, and if you cannot find it, refresh the page. If `mount_ui(setup_hint=...)` is given, it is shown as an extra line on the setup page too.
- The comparison is constant-time; case and dashes/spaces do not matter. 5 wrong attempts per IP in 15 min → 429; 200 wrong attempts in total across the process → setup is locked for **15 min** (423, `Retry-After`), then opens by itself. If you lose the code, or do not want to wait while the lock is on, restart the service: a new code is generated.
- Password rule: at least 10 characters; common weak passwords and uniform sequences are rejected. The password is hashed with `hashlib.scrypt` (`n=2^14, r=8, p=1`, 16-byte salt, 32-byte output) and stored in `DATA_DIR/ui-auth.json` (mode 600); plain text is kept nowhere. A correct code with a weak password does not spend the code.
- When setup finishes, the user enters the panel signed in (`next` and `#route` are preserved).
- If `UI_PASSWORD` is given, first-time setup is skipped and the password changes only through the env.
- Forgot your password: on the sign-in page press **Parolamı unuttum** ("I forgot my password", `/ui/reset`). A single-use code, valid for 15 minutes, is written to the service log (Komuta console → Loglar, search for `sıfırlama`); enter the code and the new password, and on save all old sessions are closed. If the password comes from the `UI_PASSWORD` environment variable, change it there. The code lives in memory and appears only in the log; an open page does not show the code; a valid code cannot be replaced by opening the page from outside (the same code is rewritten to the log at most every 30 s); wrong codes are limited per IP (5 per 900 s) and the process locks at 200 errors in total. Settings: `UI_RESET_CODE_TTL` (900 s), `UI_RESET_CODE_RELOG_SECONDS` (30 s). Endpoints: `GET/POST /ui/reset`. The limit is per IP; if the service sits behind a single intermediary (proxy), all visitors look like the same IP, and if one enters 5 wrong codes the others must also wait for a while (the code can still be read only from the log, so security is not weakened).

**Changing the password, and sessions.** `POST /ui/api/auth/password` (`{"current", "new"}`; if there is no stored password, for example when a Komuta user sets one for the first time, only `new`). On change the session version increases: **all** other sessions drop, and the user who changed it gets a new cookie. `POST /ui/api/auth/sessions/revoke` signs everyone out (including the caller).

- Without `UI_PASSWORD` (at least 8 characters) the UI is closed.
- If an unauthenticated page is requested, the visitor is redirected to `/ui/login?next=<requested path>`; after sign-in they return to that path **and its `#route`**. `next` can only be `/ui/` paths of this application (another domain, `//`, `..`, `/ui/api/`, `/ui/login` are rejected → `/ui/`).
- `/ui/login` → signed session cookie `skui_session` (HttpOnly, SameSite=Strict, Path=/ui, Secure on HTTPS; `UI_COOKIE_SECURE=auto|true|false`), lifetime `UI_SESSION_TTL` (12 h).
- The password is compared in constant time; 5 wrong attempts per IP in 5 min → 429.
- The cookie signing key is derived from `UI_SESSION_SECRET` (if missing, random per process: sessions drop on restart) and from the password digest: when the password changes, all sessions become invalid.
- Sign-out (`POST /ui/logout`) revokes the session in this process.

### Switching protection off (default ON)

`POST /ui/api/auth/protection` `{"enabled": false, "password": "...", "confirm": "KORUMAYI KAPAT"}`: only from a signed-in session, with the current password and the exact confirmation phrase (`KORUMAYI KAPAT` is Turkish for "turn protection off"). While off, anyone who knows the link opens the panel (user `anonymous`, method `unprotected`), a permanent red banner shows on every page (one click turns it back on: `{"enabled": true}`), a log warning is written at every startup, and changes go to the audit record (`GET /ui/api/auth/audit`). While off, the CSRF + Origin check on write endpoints still applies and password/session settings cannot be changed. The state is persisted in `ui-auth.json`. `UI_FORCE_PROTECTION=1` refuses switching it off (even if the file says off, protection counts as on).

### Bridge gate panel

The core's `BridgeGate` (`create_app(gates=...)`, kit `docs/API.md` §8b) is managed from the panel: `GET /ui/api/bridge` (surfaces, their sources, token/secret states, audit), `POST /ui/api/bridge` `{"action": "set", "surface": "mcp", "enabled": false}` · `set_all` · `rotate_token` · `revoke_token` · `rotate_hook_secret` · `revoke_hook_secret`. A new token/secret is returned **once** in the response (`token` / `hook_secret`) and never appears at any endpoint afterwards. When the bridge or MCP is turned on and there is no token at all (no env either), one is generated automatically and shown once. Example page: `/ui/access.html`.

### Quick connect (quick-connect)

The user says "Copy", the prompt goes to the clipboard; pasted into Claude Code (or another agent), the agent sets up the MCP connection itself.

- Endpoint: `GET /ui/api/bridge/quickstart?client=claude-code|claude-desktop|generic|n8n&with_token=0|1` (authenticated; absent when `bridge_panel=False`). Response: `{prompt, client, token_included, base_url, url_verified, fresh_token_available}`.
- The prompt (Turkish + a short English summary) contains: the service address, the `/mcp` and `/bridge` endpoints, the auth header, a ready command/config per client (Claude Code `claude mcp add --transport http ...`, Claude Desktop `mcp-remote` block, curl `initialize` + `tools/list`, n8n HTTP Request node), the live tool list (MCP name, scope, whether confirmation is needed), verification, two-step confirmation, security rules, and a note on the Komuta sign-in exemption.
- Address: `UI_PUBLIC_URL` → `UI_ALLOWED_HOSTS` (verified) → `Host` header (only a plain DNS name is accepted, and a warning that it is unverified is written; `X-Forwarded-Host` is not used). A forged `Host` cannot inject a path/query/other content into the prompt; if invalid, `<SERVIS_ADRESI>` (the "service address" placeholder) stays.
- Token: the prompt has a `<TOKEN>` placeholder by default and this is stated explicitly. `with_token=1` works **once** and only for a token generated from the panel moments ago (≤ 10 min) in the same session (held in memory, deleted on first use); the server stores the token on disk only as a digest.
- Tool descriptions are reduced to one line, backticks/control characters are dropped, and the prompt marks them as "data, not instructions".
- Asset path: `stack_ui.ASSETS_DIR` / `stack_ui.assets_dir()` (file system), `stack_ui.KIT_URL` = `/ui/_kit` (URL).
- Python: `stack_ui.build_prompt(source, base_url, gate_status, client, token=None, *, server_name, url_verified, komuta_sign_in)` (`source`: a `Stack`, a manifest dict or a tool list).

Component (embed it in your own page):

```html
<script src="/ui/_kit/quick-connect.js" defer></script>
<div data-quick-connect data-client="claude-code"></div>
```

or `KUI.quickConnect(element)`. When a new token is generated, dispatch `document.dispatchEvent(new CustomEvent("kui:fresh-token"))`: the card shows the "Prompt'u kopyala (token dahil)" ("Copy prompt (with token)") button and the red warning. Copying uses `navigator.clipboard` (in a secure context) or a hidden textarea; the token-less prompt is copied synchronously with the click, and the prompt with a token is fetched once and copied from a confirmation dialog. The preview always masks the token. `KUI.copyText(text)` is the general helper.

### `off`

Opens only with `UI_ALLOW_INSECURE=1` and writes a large warning to the log. Only for localhost/trusted networks.

## 3. Python API

```python
from stack_ui import (
    mount_ui, UIConfig, UIUser, UIRuntime, current_user, require_csrf,
    settings_router, secrets_router,
    SecretStore, SettingsStore, Setting, secret_store, settings_store, mask, data_dir,
    verify_identity, KeySet, KomutaIdentity, IdentityError, DEFAULT_KEYS_URL,
)
```

| Name | Signature / meaning |
|---|---|
| `mount_ui` | `mount_ui(app, stack=None, *, title=None, static_dir=None, api_router=None, config=None, index="index.html", no_access_page=None, setup_hint=None, root_redirect=True, default_auth="komuta", bridge_panel=True, allow_protection_off=True, login_card_width=None, setup_card_width=None, login_hint=None) -> UIRuntime`. `login_card_width` / `setup_card_width`: width of the sign-in and first-time setup card (px, 280–960; default 440 / 600: the first-time setup and password reset card shows two password fields side by side, so it is wider), delivered as a CSS variable via `/ui/_kit/auth-vars.css` (CSP compatible; on your own page `--kui-auth-card-width`, `--kui-login-card-width`, `--kui-setup-card-width` can also be used). `login_hint`: the hint under the sign-in form; if not given, when the password comes from the `UI_PASSWORD` env it shows text saying so, and when it was set from the panel only the **Parolamı unuttum** link is shown instead of a hint. `bridge_panel=False`: `/ui/api/bridge*` is not mounted at all (404), and the example access page hides the bridge section; for stacks where a bridge token generated from the panel would be over-privileged (for example transaction stacks that have a `confirmed:true` shortcut). `allow_protection_off=False`: removes the switch-protection-off flow entirely (same as `UI_FORCE_PROTECTION=1`). Called **once** after `create_app` (a second call raises `RuntimeError`). `api_router`: one or more `APIRouter`s; they are added under `/ui/api` with identity + CSRF protection. `no_access_page` and `setup_hint`: see "No-access page" below. |
| `safe_next(value)` | Limits the post-sign-in redirect target to `/ui/` paths (no open redirect). |
| `UIAuthError` | An identity error carrying `status`, `code`, `message` (the custom access page receives it). |
| `UIConfig` | Fields: `auth`, `allow_insecure`, `identity_keys_url`, `allowed_hosts`, `allowed_emails`, `password`, `session_secret`, `session_ttl`, `cookie_secure`, `login_fail_limit` (5), `login_fail_window` (300), `key_cache_ttl` (300), `leeway` (60), `keys_transport` (tests). `UIConfig.from_env()`. |
| `current_user` | FastAPI dependency → `UIUser(id, email, method, session)`; `user.label` (email or id), `user.public()`. Without identity: 401 (`ui_login_required`) / 403 (`ui_unauthorized`, `ui_forbidden`, `ui_disabled`). |
| `require_csrf` | For POST/PUT/PATCH/DELETE: the `X-CSRF-Token` header = the `skui_csrf` cookie, and `Origin`/`Referer` from the same host. `mount_ui` adds it to its own routers automatically. |
| `settings_router(store, *, prefix="/settings")` | `GET /ui/api/settings`, `PUT /ui/api/settings/{name}` `{"value": ...}`, `DELETE /ui/api/settings/{name}` (back to env/default), `GET /ui/api/settings/audit`. An invalid value → 422 `invalid_value`. |
| `secrets_router(store, names, *, prefix="/secrets")` | `GET /ui/api/secrets` → `[{name, set, preview, source}]`, `PUT /ui/api/secrets/{name}` `{"value": "..."}`, `DELETE`. Only `names` are accepted; the value is **never** returned. |
| `SecretStore(path=None)` | `DATA_DIR/ui-secrets.json`, mode 600, atomic write. `set(name, value)`, `delete`, `get(name)` (server-internal only), `get_or_env(name)`, `has(name)` / `has_secret(name)`, `preview(name)` (`…last4`, shown as `…son4` in the code; for values shorter than 12 characters only `…`), `names()`, `describe(names)`. Name: `[A-Z][A-Z0-9_]*`. Stored values are added to log masking. On a corrupted file it refuses to write (so secrets are not lost). |
| `SettingsStore(schema, path=None)` | SQLite `DATA_DIR/ui-settings.db` (mode 600). Order: saved in the panel → environment variable → default. `get(name)`, `resolve(name)` (`source`: `ui`/`env`/`default`), `all()`, `set(name, value, *, actor)`, `reset(name, *, actor)`, `audit(limit)`. Every change is written to the audit record (who, when, old, new). |
| `Setting(name, type="str", default=None, description="", choices=[], min=None, max=None, pattern=None, env=None, max_length=1000)` | `type`: `str`, `int`, `float`, `bool`, `choice`. `env`: the name of the environment variable it overrides (same name by default). Infinity/NaN are rejected. |
| `secret_store(path=None)` / `settings_store(schema, path=None)` | Shortcuts (`secret_store` is a single instance per file). |
| `verify_identity(token, *, keys, audiences, leeway=60)` | Verifies the JWT → `KomutaIdentity(sub, email, sid, exp, claims)`; error → `IdentityError(reason)` (the token is not logged). |

### No-access page

Without identity, HTML requests get a 403 page (API requests stay JSON). With `UI_AUTH=komuta`, the default page briefly shows the 3 steps of Komuta setup (turn on sign-in, turn on identity forwarding, open the machine paths without sign-in; `KOMUTA_SETUP_STEPS`). The stack can add its own hint or replace the page entirely; there is no need to override the handler:

```python
mount_ui(app, stack, setup_hint="Kurulum: README → Yönetim arayüzü")          # one line on the default page
mount_ui(app, stack, no_access_page="<!doctype html><title>{{title}}</title><p>{{message}}</p><p>{{hint}}</p>")
mount_ui(app, stack, no_access_page=lambda request, error: f"<p>{error.code}</p>")   # or async; it may also return a Response
```

`{{title}}`, `{{message}}`, `{{code}}`, `{{hint}}` in the template are inserted HTML-escaped; `{{details}}` inserts a ready-made `<details>` "Ayrıntı" ("Detail") section (the Komuta setup steps + the error code). The default page shows the short message and keeps the steps and the code in this collapsible section. From Python: `stack_ui.details_html(steps, code)`. Your own page is also under CSP: link `/ui/_kit/komuta-ui.css` instead of inline style/script.

Root address: with `root_redirect=True` (default), `GET`/`HEAD /` returns `303 → /ui/` without asking for identity (the identity check is done by `/ui/`); if the application has a `/` route defined before `mount_ui`, that one wins, and `root_redirect=False` turns the redirect off; `/health`, `/bridge/*`, `/mcp`, `/hook/*` are not affected.

Built-in endpoints: `GET /ui/api/me` → `{user, title, auth, protection, password, stack}`, `GET /ui/api/auth`, `GET /ui/api/auth/audit`, `POST /ui/api/auth/password`, `POST /ui/api/auth/sessions/revoke`, `POST /ui/api/auth/protection`, (with the `create_app` gate) `GET|POST /ui/api/bridge`, `GET /ui/api/status` → stack name/version/uptime, tools, hooks, commands, plugin errors, the last 20 events, webhook counters.

Your own endpoints:

```python
from fastapi import APIRouter, Depends
from stack_ui import UIUser, current_user

router = APIRouter()

@router.post("/bots/{name}/stop")
async def stop_bot(name: str, user: UIUser = Depends(current_user)):
    ...  # anything that changes state; the CSRF check is already added by mount_ui
    return {"ok": True}

mount_ui(app, stack, api_router=router)        # → POST /ui/api/bots/{name}/stop
```

If you trigger a job that moves money from the UI, call the tool with `stack.call(...)`: a `confirm=True` tool first returns `needs_confirmation`; get confirmation on the page with `KUI.confirm` and make the second call with `confirm_id`.

## 4. URL layout and security

| Path | Access |
|---|---|
| `/ui/_kit/*` | Public (open-source design files): `komuta-ui.css`, `komuta-ui.js`, `icons.svg`, `login.js`, `example/*` |
| `/ui/login` | In password/auto mode |
| `/ui/setup` | Only while first-time setup is needed (asks for the setup code) |
| `/ui/`, `/ui/*` | Signed in; `static_dir` files (hidden `.` files and escaping the directory are rejected) |
| `/ui/api/*` | Signed in + CSRF on state-changing requests; `Cache-Control: no-store` |

On all `/ui` responses: `Content-Security-Policy` (`default-src 'self'`, **no** inline script/style, `frame-ancestors 'none'`), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`, `Permissions-Policy`, and `Strict-Transport-Security` on HTTPS. So `style="..."` and inline `<script>` **do not work** in pages: use a class for style and a separate `.js` file for code.

## 5. Design tokens

Look: plain, a mostly white light theme + a dark theme; the accent is **platinum / steel blue**. No gold, brown, orange, beige or purple; no serif type and no cards with a coloured left rule. System font stack (no external fonts), table numbers use `tabular-nums`.

| Token | Light | Dark | Use |
|---|---|---|---|
| `--bg` | `#f4f6f8` | `#0a0d11` | page background |
| `--surface` / `-2` / `-3` | `#fff` / `#f7f8fa` / `#eceff3` | `#11161c` / `#151b22` / `#1b222b` | card, inner box, fill |
| `--ink` / `--ink-2` / `--muted` | `#0e141b` / `#3d4753` / `#5d6874` | `#e9edf2` / `#b7c0ca` / `#8e99a5` | text |
| `--line` / `--line-strong` | 8% / 14% ink | 7% / 13% white | thin lines (via box-shadow) |
| `--accent` | `#355b85` (7:1 on white) | `#9cbbdc` | primary button, link, focus |
| `--accent-soft` / `-ink` | `#e6edf5` / `#24425f` | `#18232f` / `#b9d0e8` | info badge, callout |
| `--platinum` / `-ink` | `#dfe4ea` / `#2d3640` | `#232b35` / `#d6dde5` | neutral badge, brand mark |
| `--success`, `--danger` (+ `-soft`) | green, red | their light tones | status |
| `--r-sm/md/lg/xl/pill` | 8 / 12 / 18 / 24 / 999 px | | corner radii |
| `--s-1 … --s-8` | 4 / 8 / 12 / 16 / 24 / 32 / 48 / 64 px | | spacing |
| `--t-xs … --t-3xl` | 12 / 14 / 16 / 18 / 22 / 28 / 36 px | | font size |
| `--ease`, `--ease-out` | `cubic-bezier(.32,.72,0,1)`, `(.16,1,.3,1)` | | all transitions |
| `--focus` | 3 px steel-blue ring | | `:focus-visible` |

Theme: `prefers-color-scheme` is followed; if the user chooses with the `[data-theme-toggle]` button, `<html data-theme="light|dark">` and `localStorage` (`kui-theme`) are used. `komuta-ui.js` loads in `<head>` without `defer` so that the theme is applied before the first paint.

## 6. Components

Live gallery: `/ui/_kit/example/components.html` (`/ui/components.html` while the example page is open).

| Class | What |
|---|---|
| `.app` > `.sidebar` + `.main` > `.topbar` + `.content` | application skeleton; below 860 px the sidebar is hidden and `.bottombar` (bottom menu, at most 5 links) appears |
| `.brand`, `.brand-mark`, `.nav`, `.nav-label` | brand and menu (`aria-current="page"` automatic) |
| `.page-head`, `.eyebrow` | page title + short description |
| `.grid .grid-2/3/4`, `.span-2`, `.stack`, `.stack-sm`, `.row`, `.row-between` | layout |
| `.card`, `.card-head`, `.card-sub`, `.card-flush`, `.card-inset`; `a.card` rises 2 px on hover | cards (thin ring + soft shadow + top light; no left rule) |
| `.stat`, `.stat-label`, `.stat-value`, `.stat-foot` | number boxes |
| `.btn` + `.btn-primary`, `.btn-danger`, `.btn-ghost`, `.btn-sm`, `.btn-icon`, `.btn-block`, `.btn-trail` | buttons: rise 1 px on hover, shrink on press, at least 44 px high, `aria-busy="true"` spinner |
| `.form`, `.field`, `label`, `.input`, `.select`, `.textarea`, `.hint`, `.error-text[data-error-for]`, `.input-group`, `.check`, `.switch`, `.form-actions` | forms (`aria-invalid="true"` red ring) |
| `.segmented` (`aria-pressed`) | selection bar |
| `.badge` + `-accent/-success/-danger/-outline`, `.dot` + `-success/-danger/-accent`, `.dot-live` | badges, status dot |
| `.table-wrap` > `.table`, `.t-right`, `.t-mono`, `.num` | table (horizontal scroll on mobile) |
| `.list` | row list |
| `.empty`, `.skeleton`, `.callout`, `.callout-danger` | empty state, loading, info box |
| `.toasts` > `.toast` | notification (via JS) |
| `dialog.modal`, `.modal-body`, `.modal-foot` | confirmation dialog (via JS) |
| `.auth`, `.auth-card` | sign-in/message page |
| `.icon` + `<use href="/ui/_kit/icons.svg#name">` | thin-line icons: mark, home, grid, sliders, key, tool, activity, plug, list, clock, shield, user, logout, sun, moon, check, x, alert, info, refresh, arrow-right, lock, trash, message |
| `.kui-banners` | sticky container for the protection-off and configuration banners; its height is published as `--kui-banner-offset`, and `.topbar` and `.sidebar` sit below it (use `top: var(--kui-banner-offset, 0px)` on your own sticky bars) |
| `.hide-mobile` / `.show-mobile` | hide at 860 px and below / show only at 860 px and below (same breakpoint as sidebar ↔ bottom menu) |
| `.visually-hidden`, `.skip-link`, `.muted`, `.small`, `.t-center`, `.t-right` | helpers |

Motion: `.enter` animates only `transform` (not opacity) and applies only when `prefers-reduced-motion: no-preference`; no animation uses `fill-mode: both`. So even if animations never run in a hidden/background tab, the content stays visible.

Accessibility: text contrast is AA (accent 7:1 on white, secondary text 5.2:1+), a visible focus ring on every interaction, `skip-link`, 44 px touch targets, `prefers-reduced-motion` stops all motion. No horizontal scroll at 375 px width (measured in a browser).

## 7. JS helpers (`KUI`)

| Function | What it does |
|---|---|
| `KUI.api(path, {method, body})` | `fetch` wrapper. `"/status"` → `/ui/api/status`; paths starting with `/ui/...` are used as they are. JSON body, `X-CSRF-Token` automatic, `no-store`. Error → `KUI.ApiError {status, code, message}`; in password mode, if the session drops it redirects to `/ui/login`. |
| `KUI.toast(msg, {kind, timeout})` | `kind`: `info`, `success`, `danger`. Returns a dismiss function. `KUI.errorToast(err)` |
| `KUI.confirm({title, body, confirmText, cancelText, danger})` | `<dialog>` confirmation → `Promise<boolean>`. Esc/backdrop = cancel. For a dangerous action the focus starts on "Vazgeç" ("Cancel"). |
| `KUI.formData(form)`, `KUI.setErrors(form, {field: message})`, `KUI.busy(button, promise)` | form helpers (`data-type="number"`) |
| `KUI.poll(fn, ms, {immediate, onError})` | polls while the tab is visible; returns `stop()` |
| `KUI.el(tag, attrs, ...children)`, `KUI.icon(name)`, `KUI.$`, `KUI.$all`, `KUI.clear` | DOM builder (text is always `textContent`; closed to XSS) |
| `KUI.number`, `KUI.duration`, `KUI.timeAgo` | formatting |
| `KUI.markNav()` | marks the active item in `.nav` and `.bottombar` with `aria-current="page"`: path match + `#route` (hash routing). A `#/bots` link is also active at `#/bots/42`; if no hash matches, the hash-less link, and if there is none, the first hash link. Re-runs by itself on `hashchange`. |
| `KUI.copy(text)` / `KUI.copyText(text)` | copy to the clipboard: `navigator.clipboard` in a secure context, a hidden textarea + `execCommand` on HTTP; `Promise<boolean>`. Call it synchronously inside a click handler (a browser rule). |
| `KUI.showOnce(secret, {title, note, label})` | shows a newly generated secret masked (revealed with "Göster", "Show"), gives a "Kopyala" ("Copy") button, and wipes the value from memory when closed. |
| `KUI.quickConnect(el, {enabled, token, client})` | quick-connect card; returns a controller: `refresh()`, `setEnabled(bool)`, `setToken(token)`. `token`: if the page has a token generated moments ago, the "with token" copy is made with it. |
| `KUI.loadMe()` | fills `[data-title]`, `[data-user]`, `[data-stack-version]`; `[data-logout]` is visible only in password mode |
| `KUI.setTheme("light"|"dark")`, `KUI.theme()` | theme |

## 8. Add a new page

1. Create a folder in the stack repo (for example `ui/`) and pass `mount_ui(..., static_dir="ui")`.
2. Copy `stack_ui/assets/example/index.html` as `ui/index.html`; keep the skeleton (sidebar, top bar, bottom menu) and change what is inside `<main class="content">`. Add the menu link **both** in `.nav` **and** in `.bottombar`.
3. Write the page code in a separate file (`ui/bots.js`) and load it with `<script src="bots.js" defer></script>`. Do not write inline script/style (CSP blocks it).
4. For data, write an `APIRouter`, use the `current_user` dependency and pass it with `mount_ui(api_router=...)`. Call it from the browser with `KUI.api("/bots")`.
5. Money-moving/irreversible buttons: `KUI.confirm({danger: true})` + a `confirm=True` tool on the server.
6. Test: set up `UIConfig(auth="password", password=...)` or `UIConfig(auth="off", allow_insecure=True)` with `TestClient` and call your endpoints (example: `tests/test_ui.py`).

## 9. Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `UI_AUTH` | `mount_ui(default_auth)` → `komuta` | `komuta`, `password`, `auto`, `off` |
| `UI_SETUP_CODE` | random (in the log) | first-time setup code (if given it is not logged) |
| `UI_SETUP_CODE_RELOG_SECONDS` | `300` | interval for re-logging the code when the setup page is opened (process-wide) |
| `UI_RESET_CODE_TTL` | `900` | validity of the password reset code (s, single-use) |
| `UI_RESET_CODE_RELOG_SECONDS` | `30` | interval for rewriting a valid reset code to the log (s) |
| `UI_FORCE_PROTECTION` | `false` | forbids switching protection off |
| `UI_PUBLIC_URL` | — | trusted external address of the panel/service (quick-connect prompt) |
| `UI_ALLOW_INSECURE` | `false` | required to enable `off` mode |
| `UI_IDENTITY_KEYS_URL` | Komuta key address | JWKS address |
| `UI_ALLOWED_HOSTS` | — | hosts accepted for `aud` (recommended) |
| `UI_TRUST_FORWARDED_HOST` | `false` | trust `X-Forwarded-Host` for `aud` (only behind a proxy that writes it itself) |
| `UI_ALLOWED_EMAILS` | — | allowed emails (if empty, everyone Komuta allows) |
| `UI_PASSWORD` | — | password from the env (at least 8 characters; if given, first-time setup is skipped) |
| `UI_SESSION_SECRET` | random | session signing key (provide it for persistent sessions) |
| `UI_SESSION_TTL` | `43200` | session lifetime (s) |
| `UI_COOKIE_SECURE` | `auto` | `auto` (HTTPS or `X-Forwarded-Proto: https`), `true`, `false` |
| `DATA_DIR` | `data` | `ui-auth.json`, `ui-secrets.json`, `ui-settings.db` (and the core's `bridge-gate.json`) |

## 10. The stack's own static folder

`/ui/_kit/*` serves only the kit's files. The stack's own pages are served under `/ui/` with `static_dir`:

```python
mount_ui(app, stack, static_dir=Path(__file__).parent / "ui")      # ui/index.html → /ui/ , ui/bots.js → /ui/bots.js
```

- Every request goes through the identity check first (except the sign-in page and `/ui/_kit/`).
- The path is resolved, and requests that leave `static_dir` (`..`, `%2e%2e`, escaping via a symlink) get 404; files starting with `.` (`.env`, `.git`) are not served; directory requests go to `index.html`; `index=` changes the `/ui/` file.
- The CSRF cookie is added to HTML responses; all responses get the security headers.
- If you put the folder inside the Python package (`src/<package>/ui/`), give the path with `Path(__file__)`; do not use a relative path that depends on the working directory (in Docker `WORKDIR` may differ).
- **If you need a custom pattern** (for example several folders, or falling back unknown paths to `index.html` in an SPA): add your own route **before** `mount_ui` and use the same protections:

```python
from fastapi import Depends, Request
from fastapi.responses import FileResponse
from stack_ui import UIUser, current_user

PAGES = Path(__file__).parent / "ui"

@app.get("/ui/app/{path:path}", include_in_schema=False)
async def spa(path: str, user: UIUser = Depends(current_user)):
    target = (PAGES / path).resolve()
    if not target.is_relative_to(PAGES.resolve()) or not target.is_file() or target.name.startswith("."):
        target = PAGES / "index.html"          # SPA fallback
    return FileResponse(target)

mount_ui(app, stack, static_dir=PAGES)
```

The route being under `/ui/` automatically brings the security headers (CSP etc.) and, on identity errors, the same access page.

## 11. Verifying endpoints

Newer FastAPI versions (0.165 on this machine) do not list added routers as explicit routes in `app.routes` (an `_IncludedRouter` object comes back), so verifying by "listing the routes" is not reliable. Instead **call** the endpoints with `TestClient` (this example was run, and is also covered by `tests/test_ui_review.py::test_docs_verification_snippet`):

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

To try with a real identity, use password mode: first `POST /ui/login` (JSON `{"password": ...}`), then on write requests the header `X-CSRF-Token: <skui_csrf cookie>`.

## 12. Combined service (two stacks, one `/ui`)

If two stacks run in the same process (for example mt5-trader's combined image, `BRIDGES=...=local`), there is a single FastAPI application and **one** `mount_ui`; each stack provides its own API router, and the pages are tabbed in a single folder:

```python
app = create_app(stack)                                    # single application (shared Stack registry)
mount_ui(app, stack, title="mt5 + ai", static_dir=UI_DIR, api_router=[
    mt5_router,                                            # /ui/api/mt5/...  → APIRouter(prefix="/mt5")
    ai_router,                                             # /ui/api/ai/...   → APIRouter(prefix="/ai")
    settings_router(settings),
])
```

- Gather the pages under a single `static_dir` (`ui/index.html`, `ui/mt5.html`, `ui/ai.html`, or `#/mt5`, `#/ai` routes in one page); put one tab per stack in the menu (`KUI.markNav` also marks hash routes).
- Give the routers a prefix so they do not collide (`APIRouter(prefix="/mt5")`).
- Limits: one title, one identity configuration (the `UI_*` variables are shared by both stacks), one session; `/ui/api/status` shows only the stack given to `mount_ui` (if the tools of both stacks are in the same `Stack` registry, both appear). If you need a separate title, a separate allow list or a separate password, publish them as two separate services. The settings/secret stores share the same `DATA_DIR`: give setting and secret names a stack prefix (`MT5_MAX_LOT`, `AI_LLM_API_KEY`).
