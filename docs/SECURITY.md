English · [Türkçe](tr/SECURITY.md)

# Security — komuta-stack-ui

## Threat model

The service is open to the internet and **anyone who knows the link** can reach the address. The panel (`/ui`) and the machine paths (`/bridge/*`, `/mcp`, `/hook/*`, the core `stack_kit`) rely on their own protections; neither network location nor a secret address is trusted.

- The panel is closed by default: without identity, 403 (komuta) or sign-in/setup (password).
- The protections of the machine paths (token, HMAC) work independently of the panel; the surfaces can be closed entirely with the bridge gate (404).
- The password, token and setup code appear in no response/error/manifest output. **The only exception:** the setup code is written to the log (at startup, and when the setup page is opened, at most every 5 minutes) (Komuta console → Loglar, i.e. Logs); anyone with log access can do the first setup, so set your password in the panel right after you use the code.

## First-time setup

- Setup code: 12 characters, via `secrets.choice` (about 60 bits), single-use, new per process; constant-time comparison; 5 failures per IP in 15 min → 429; 200 failures in total across the process → a 15-minute lock (423). The lock lifts by itself after 15 minutes; a restart generates a new code.
- You can supply your own code with `UI_SETUP_CODE` (it is not written to the log).
- While waiting for setup, when `/ui/setup` is opened the code can be written to the log again (at most every `UI_SETUP_CODE_RELOG_SECONDS`, default 5 min, process-wide). This shows the code again to those with log access; it never enters responses or the page. Since anyone with log access can do the setup, set the password right after you see the code; if you use `UI_SETUP_CODE`, the code is never logged.
- Password: ≥ 10 characters, common/uniform passwords are rejected; `hashlib.scrypt(n=2^14, r=8, p=1, dklen=32)`, 16-byte random salt; `DATA_DIR/ui-auth.json` mode 600, atomic write. Plain text is not stored or logged.
- A password change and "close all sessions" increase the session version: all signed cookies become invalid.

## Switching protection off

On by default. To switch it off: a signed-in session + the current password + the phrase `KORUMAYI KAPAT` (Turkish for "turn protection off"). While off: a red banner on every page, a log warning at every startup, an audit record, identity/password settings cannot be changed anonymously, and CSRF + Origin still apply on write endpoints. `UI_FORCE_PROTECTION=1` forbids switching it off entirely (even if the file is tampered with, protection counts as on). Not recommended: use only on a trusted, closed network.

## Bridge gate (from the panel)

The panel endpoints of the core's `BridgeGate`: authenticated + CSRF. A new token/hook secret is returned once, only in that response; for the token only `sha256(salt:token)` is stored (constant-time verification), and the hook secret, being needed for HMAC, sits in a mode-600 file but is never shown again. Every change is in the audit record.

## General panel protections

- **Secure by default:** `UI_AUTH=komuta`; without a valid Komuta identity the UI returns 403. A wrong configuration (unknown mode, missing `UI_PASSWORD`, no `cryptography`, `off` without `UI_ALLOW_INSECURE`) closes the UI.
- **Komuta identity:** only the `x-komuta-identity` JWT is trusted: ES256 (any other alg is rejected), a `kid` in the published JWKS, `iss=komuta-access`, `aud` = the service's host, `exp`/`nbf`/`sid`/`sub`, lifetime ≤ 15 min. The `x-komuta-user-id`/`-email` headers are **ignored**. Even if the service can be reached directly from outside Komuta's edge, an unsigned identity, or one belonging to another service, does not pass.
- **Host for `aud`:** in order `UI_ALLOWED_HOSTS` → the host of `UI_PUBLIC_URL` → the request `Host` header. Because the entry gateway routes by `Host`, an outside client cannot carry another service's host to this service; even if an internal caller forges `Host`, the token's `aud` must match. `X-Forwarded-Host` is **ignored** by default because the client controls it (penetration test: another Komuta service's valid identity was accepted with this header; fixed). Use `UI_TRUST_FORWARDED_HOST=1` only behind a proxy that writes it itself. Still, **give `UI_ALLOWED_HOSTS` your service's public host**; if not given, a warning log appears at startup and an info banner in the panel.
- **Komuta path rules (recommended):** sign-in protection on, identity forwarding on; these paths are **exempt** from sign-in (machine paths, their own protections remain): `/health` (open), `/bridge/` (Bearer token), `/mcp` (Bearer token), `/hook/` (HMAC/token). `/ui` and `/ui/api` stay behind sign-in.
- **Password mode:** a signed HttpOnly + SameSite=Strict cookie (Secure on HTTPS), constant-time comparison, 5 attempts per IP in 5 min, all sessions drop when the password changes, sign-out revokes the session.
- **CSRF:** POST/PUT/PATCH/DELETE on `/ui/api` require double submit (`X-CSRF-Token` = the `skui_csrf` cookie) and a same-host `Origin`/`Referer` (in komuta mode too: because the browser sends the Komuta session cookie by itself).
- **Headers:** strict CSP (no inline script/style, `frame-ancestors 'none'`), `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: same-origin`; `/ui/api` responses are `no-store`.
- **Secret values:** secrets entered from the UI live in `DATA_DIR/ui-secrets.json` (mode 600, atomic write), no API returns the value (only `…son4`, i.e. the last 4 characters), and they are masked in the log. The disk is not encrypted: `DATA_DIR` must be readable only by the service user; protect this file like a secret in backups.
- **Settings:** schema-validated; every change is written to the audit record (who, when, old, new).
- **Static files:** only from inside `static_dir`; files starting with `.` and escaping the directory are rejected.

## Good to know

- An identity token without `iat` is accepted when its remaining validity is ≤ 10 min (long-lived tokens are rejected).
- The session revocation list, the rate-limit counters and the setup lock live in memory until the next restart; the session version is persistent.
- Everyone who signs in gets the same admin role; control who can sign in with `UI_ALLOWED_EMAILS` (komuta mode) or the password.
- Files in `DATA_DIR` are stored unencrypted; protect the directory and its backups like a secret.

## Session key

If `UI_SESSION_SECRET` is not given, a random key is written to `DATA_DIR/ui-session.key` (mode 600) and kept across restarts and version upgrades; sessions do not drop. When the password changes (or the key is deleted), all sessions become invalid. Without a writable data directory, the key is generated per process and sessions end on restart; give `UI_SESSION_SECRET` for persistent sessions.
