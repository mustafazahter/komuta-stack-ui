<div align="center">

<img src="assets/komuta-stack-banner.svg" alt="Komuta Stack" width="100%">

# 🖥️ komuta-stack-ui

**Optional, small and elegant admin panel (`/ui`) for [Komuta](https://komuta.io) stacks.**
Komuta sign-in or password, a one-time setup code, CSRF, strict CSP, settings and write-only secret stores, a bridge-gate panel, a shared design language.

[![Komuta Stack](https://img.shields.io/badge/Komuta-Stack-0A7EA4)](https://komuta.io/docs/stacks/stacks)
[![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Needs komuta-stack-kit](https://img.shields.io/badge/needs-komuta--stack--kit-0A7EA4)](https://github.com/mustafazahter/komuta-stack-kit)
[![Zero build](https://img.shields.io/badge/build-none-success)](docs/UI.md)
[![Tests](https://img.shields.io/badge/tests-pytest-success)](tests/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

English · [Türkçe](README.tr.md) · [Guide](docs/UI.md) · [Security](docs/SECURITY.md) · [Migration](docs/MIGRATION.md)

</div>

---

The core library [`komuta-stack-kit`](https://github.com/mustafazahter/komuta-stack-kit) stays lean; add this package when you want a panel. `stack_ui` depends on `stack_kit` (one direction only). It needs no build step and makes no external requests (no CDN, no web fonts).

## Contents

- [What is in it?](#what-is-in-it)
- [Quick start](#quick-start)
- [Auth modes](#auth-modes)
- [Adding it to a stack repo](#adding-it-to-a-stack-repo)
- [Tests](#tests)
- [FAQ](#faq)

## What is in it?

| | |
|---|---|
| 🔐 Auth | `komuta` (Komuta's `x-komuta-identity` ES256 JWT), `password` (one-time setup code + scrypt), `auto`, `off` (local only) |
| 🛡️ Secure by default | closed without identity; CSRF, `Origin`, strict CSP, rate limits, constant-time comparisons |
| 🧯 Protection switch | switched off with the password + `KORUMAYI KAPAT`, red banner while off; `UI_FORCE_PROTECTION=1` keeps it always on |
| 🔌 Bridge gate | `/bridge`, `/mcp`, `/hook` on/off, token and webhook secret shown once (the core's `BridgeGate`) |
| 🗝️ Stores | settings (override env, audit record), write-only secrets (mode 600, `…son4`) |
| 🎨 Design language | `komuta-ui.css` + `komuta-ui.js`: light/dark theme, platinum/steel blue, mobile bottom menu, accessibility |

## Quick start

```python
from stack_kit import create_app
from stack_ui import mount_ui

app = create_app(stack)
mount_ui(app, stack, title="My stack", static_dir="ui", default_auth="password")
```

Run the example (verified on this machine):

```bash
cd stack-ui
uv venv --python 3.12
uv pip install -e ../stack-kit -e ".[dev]"
BRIDGE_TOKEN=dev-token-change-me-0123456789 DATA_DIR=/tmp/ui-demo-data .venv/bin/python examples/ui_stack.py
```

`http://127.0.0.1:8080/ui/` → **First-time setup**: take the setup code from the process log (`Kurulum kodu / setup code ...: XXXX-XXXX-XXXX`) and set your password (≥ 10 characters, stored as an scrypt hash). On Komuta the code is in the service's **Loglar** (Logs) tab.

## Auth modes

| `UI_AUTH` (or `default_auth` when unset) | When |
|---|---|
| `komuta` (default) | published on Komuta with [sign-in protection](https://komuta.io/docs/services/stack-manifest-access); machine paths (`/health`, `/bridge/`, `/mcp`, `/hook/`) without sign-in, with their own tokens |
| `password` | your own server; first-time setup if there is no `UI_PASSWORD` |
| `auto` | Komuta identity if present, otherwise password |
| `off` | local trials only, with `UI_ALLOW_INSECURE=1` |

Details and all environment variables: [docs/UI.md](docs/UI.md).

## Adding it to a stack repo

```bash
../stack-kit/scripts/sync-kit.sh ../ai-bot               # core
scripts/sync-ui.sh ../ai-bot --skills                    # panel + the add-ui-page and configure-access skills
```

Add `cryptography>=42` to the stack's `requirements.txt`. An existing skill that has diverged is kept as it is; the new version is placed next to it as `SKILL.md.ui-new`.

## Tests

```bash
.venv/bin/python -m pytest -q
```

## FAQ

<details><summary><b>I forgot my password.</b></summary>

On the sign-in page press **Parolamı unuttum** ("I forgot my password", `/ui/reset`). A single-use code, valid for 15 minutes, is written to the service log (Komuta console → Loglar, search for `sıfırlama`); enter the code and the new password, and on save all old sessions are closed. If the password comes from the `UI_PASSWORD` environment variable, change it there.
</details>

<details><summary><b>Why is the setup code in the log?</b></summary>

So that the panel stays yours even if someone else finds the link first: only someone who can see the service's log (your Komuta account) knows the code. The code is single-use and changes on every restart.
</details>

<details><summary><b>Does the core kit work without this package?</b></summary>

Yes. `stack_kit` works independently of the panel; the bridge gate can also be managed with the CLI (`python -m stack_kit gate ...`).
</details>

## License

[MIT](LICENSE)
