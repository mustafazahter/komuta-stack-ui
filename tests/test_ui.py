"""Admin UI: Komuta identity JWT, password sessions, CSRF, headers, static files, stores."""

import base64
import json
import logging
import os
import stat
import time

import httpx
import pytest
from cryptography.hazmat.primitives import hashes, hmac as chmac
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from fastapi import APIRouter, Depends
from fastapi.testclient import TestClient

from stack_kit import BridgeConfig, Stack, create_app
from stack_ui import (
    SecretStore, Setting, SettingsStore, UIConfig, UIUser, current_user, mount_ui, secrets_router, settings_router,
)
from stack_ui import identity as ident_mod

from .conftest import TOKEN

HOST = "mystack.komuta.app"


# --------------------------------------------------------------------------- JWT helpers


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


class Issuer:
    def __init__(self, kid: str = "k1"):
        self.kid = kid
        self.key = ec.generate_private_key(ec.SECP256R1())

    def jwk(self) -> dict:
        n = self.key.public_key().public_numbers()
        return {"kty": "EC", "crv": "P-256", "alg": "ES256", "use": "sig", "kid": self.kid,
                "x": b64(n.x.to_bytes(32, "big")), "y": b64(n.y.to_bytes(32, "big"))}

    def token(self, header: dict | None = None, **claims) -> str:
        now = int(time.time())
        body = {"iss": "komuta-access", "aud": HOST, "sub": "user-123", "email": "Ada@Example.com",
                "sid": "sess-1", "iat": now, "nbf": now, "exp": now + 300}
        body.update(claims)
        body = {k: v for k, v in body.items() if v is not None}
        head = {"alg": "ES256", "typ": "JWT", "kid": self.kid, **(header or {})}
        signing = f"{b64(json.dumps(head).encode())}.{b64(json.dumps(body).encode())}"
        der = self.key.sign(signing.encode(), ec.ECDSA(hashes.SHA256()))
        r, s = decode_dss_signature(der)
        return f"{signing}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"


class KeyServer:
    def __init__(self, *issuers):
        self.issuers = list(issuers)
        self.hits = 0
        self.fail = False

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.hits += 1
        assert str(request.url) == ident_mod.DEFAULT_KEYS_URL
        if self.fail:
            return httpx.Response(503)
        return httpx.Response(200, json={"keys": [i.jwk() for i in self.issuers]})


def komuta_client(issuer_server: KeyServer, **cfg) -> TestClient:
    stack = Stack("ui", "1.0.0")

    @stack.tool("ui.ping")
    def ping():
        return "pong"

    app = create_app(stack, config=BridgeConfig(token=TOKEN), load_plugins=False)
    config = UIConfig(auth="komuta", keys_transport=httpx.MockTransport(issuer_server.handler), **cfg)
    mount_ui(app, stack, title="UI test", config=config)
    return TestClient(app, base_url=f"https://{HOST}")


@pytest.fixture
def issuer():
    return Issuer()


@pytest.fixture
def keys(issuer):
    return KeyServer(issuer)


# --------------------------------------------------------------------------- komuta mode


def test_valid_identity(issuer, keys):
    with komuta_client(keys) as c:
        r = c.get("/ui/api/me", headers={"x-komuta-identity": issuer.token()})
        assert r.status_code == 200, r.text
        assert r.json()["user"] == {"id": "user-123", "email": "Ada@Example.com", "method": "komuta"}
        assert r.json()["stack"] == {"name": "ui", "version": "1.0.0"}
        page = c.get("/ui/", headers={"x-komuta-identity": issuer.token()})
        assert page.status_code == 200 and "text/html" in page.headers["content-type"]
        assert "skui_csrf=" in page.headers.get("set-cookie", "")
        status = c.get("/ui/api/status", headers={"x-komuta-identity": issuer.token()}).json()
        assert [t["name"] for t in status["tools"]] == ["ui.ping"]
        assert keys.hits == 1  # key set cached


@pytest.mark.parametrize("label,make", [
    ("expired", lambda i: i.token(iat=int(time.time()) - 900, nbf=int(time.time()) - 900, exp=int(time.time()) - 600)),
    ("not yet valid", lambda i: i.token(nbf=int(time.time()) + 600, exp=int(time.time()) + 900)),
    ("wrong aud", lambda i: i.token(aud="other.komuta.app")),
    ("wrong iss", lambda i: i.token(iss="someone-else")),
    ("no sid", lambda i: i.token(sid=None)),
    ("no sub", lambda i: i.token(sub=None)),
    ("too long lived", lambda i: i.token(exp=int(time.time()) + 86400)),
    ("alg none", lambda i: i.token().rsplit(".", 2)[0].replace(
        i.token().split(".")[0], b64(json.dumps({"alg": "none", "kid": "k1"}).encode())) + "."),
    ("tampered payload", lambda i: ".".join([i.token().split(".")[0], b64(json.dumps(
        {"iss": "komuta-access", "aud": HOST, "sub": "admin", "sid": "x", "exp": int(time.time()) + 60}).encode()),
        i.token().split(".")[2]])),
    ("bad signature", lambda i: i.token()[:-6] + ("AAAAAA" if not i.token().endswith("AAAAAA") else "BBBBBB")),
    ("garbage", lambda i: "not-a-jwt"),
])
def test_invalid_identities_are_403(issuer, keys, label, make):
    with komuta_client(keys) as c:
        token = make(issuer)
        r = c.get("/ui/api/me", headers={"x-komuta-identity": token})
        assert r.status_code == 403, label
        assert r.json()["error"]["code"] == "ui_unauthorized"
        page = c.get("/ui/", headers={"x-komuta-identity": token})
        assert page.status_code == 403 and "text/html" in page.headers["content-type"]


def test_hs256_with_public_key_as_secret_is_refused(issuer, keys):
    jwk = issuer.jwk()
    head = b64(json.dumps({"alg": "HS256", "kid": "k1"}).encode())
    now = int(time.time())
    body = b64(json.dumps({"iss": "komuta-access", "aud": HOST, "sub": "x", "sid": "s", "exp": now + 60}).encode())
    mac = chmac.HMAC(jwk["x"].encode(), hashes.SHA256())
    mac.update(f"{head}.{body}".encode())
    token = f"{head}.{body}.{b64(mac.finalize())}"
    with komuta_client(keys) as c:
        assert c.get("/ui/api/me", headers={"x-komuta-identity": token}).status_code == 403


def test_convenience_headers_are_not_trusted(keys):
    with komuta_client(keys) as c:
        r = c.get("/ui/api/me", headers={"x-komuta-user-id": "admin", "x-komuta-user-email": "boss@example.com"})
        assert r.status_code == 403
        assert c.get("/ui/").status_code == 403


def test_unknown_kid_refreshes_once_then_rotation_works(issuer, keys):
    other = Issuer("k2")
    with komuta_client(keys) as c:
        runtime = c.app.state.ui
        runtime.keys.min_refresh = 0
        assert c.get("/ui/api/me", headers={"x-komuta-identity": other.token()}).status_code == 403
        assert keys.hits == 2  # initial fetch + one refresh for the unknown kid
        keys.issuers.append(other)  # Komuta rotates keys
        assert c.get("/ui/api/me", headers={"x-komuta-identity": other.token()}).status_code == 200
        assert keys.hits == 3


def test_unknown_kid_refresh_is_rate_limited(issuer, keys):
    stranger = Issuer("kx")
    with komuta_client(keys) as c:
        for _ in range(5):
            c.get("/ui/api/me", headers={"x-komuta-identity": stranger.token()})
        assert keys.hits == 1  # min_refresh (30 s) protects the key endpoint


def test_key_server_down_closes_ui(issuer, keys):
    keys.fail = True
    with komuta_client(keys) as c:
        assert c.get("/ui/api/me", headers={"x-komuta-identity": issuer.token()}).status_code == 403


def test_allowed_hosts_and_forwarded_host(issuer, keys):
    with komuta_client(keys, allowed_hosts=["admin.example.org"]) as c:
        assert c.get("/ui/api/me", headers={"x-komuta-identity": issuer.token()}).status_code == 403
        ok = issuer.token(aud="admin.example.org")
        assert c.get("/ui/api/me", headers={"x-komuta-identity": ok}).status_code == 200
    # X-Forwarded-Host is client-controlled: a token for another Komuta service is NOT accepted by spoofing it
    with komuta_client(keys) as c:
        foreign = issuer.token(aud="other-service.komuta.app")
        r = c.get("/ui/api/me", headers={"x-komuta-identity": foreign, "x-forwarded-host": "other-service.komuta.app"})
        assert r.status_code == 403
        assert c.get("/ui/api/me", headers={"x-komuta-identity": issuer.token()}).status_code == 200  # Host matches
    # ...unless explicitly trusted (UI_TRUST_FORWARDED_HOST=1 behind a proxy that sets it)
    with komuta_client(keys, trust_forwarded_host=True) as c:
        token = issuer.token(aud="public.example.org")
        r = c.get("/ui/api/me", headers={"x-komuta-identity": token, "x-forwarded-host": "public.example.org"})
        assert r.status_code == 200
    # UI_PUBLIC_URL also pins the audience
    with komuta_client(keys, public_url="https://admin.example.net") as c:
        assert c.get("/ui/api/me", headers={"x-komuta-identity": issuer.token()}).status_code == 403
        assert c.get("/ui/api/me", headers={"x-komuta-identity": issuer.token(aud="admin.example.net")}).status_code == 200


def test_allowed_emails(issuer, keys):
    with komuta_client(keys, allowed_emails=["ada@example.com"]) as c:
        assert c.get("/ui/api/me", headers={"x-komuta-identity": issuer.token()}).status_code == 200
        r = c.get("/ui/api/me", headers={"x-komuta-identity": issuer.token(email="eve@example.com")})
        assert r.status_code == 403 and r.json()["error"]["code"] == "ui_forbidden"


def test_missing_cryptography_closes_ui(issuer, keys, monkeypatch, caplog):
    monkeypatch.setattr(ident_mod, "HAVE_CRYPTOGRAPHY", False)
    with komuta_client(keys) as c:
        r = c.get("/ui/api/me", headers={"x-komuta-identity": issuer.token()})
        assert r.status_code == 403 and r.json()["error"]["code"] == "ui_disabled"
        assert "cryptography" in r.json()["error"]["message"]
    assert "CLOSED" in caplog.text


def test_default_is_komuta_and_bridge_routes_unaffected(keys, monkeypatch):
    for var in ("UI_AUTH", "UI_PASSWORD"):
        monkeypatch.delenv(var, raising=False)
    stack = Stack("d")
    app = create_app(stack, config=BridgeConfig(token=TOKEN), load_plugins=False)
    runtime = mount_ui(app, stack)
    assert runtime.config.auth == "komuta"
    with TestClient(app) as c:
        assert c.get("/ui/").status_code == 403
        assert c.get("/health").status_code == 200
        assert "content-security-policy" not in c.get("/health").headers
        assert c.get("/bridge/manifest", headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 200


# --------------------------------------------------------------------------- password mode


def password_app(tmp_path, **cfg):
    stack = Stack("pw")
    secrets = SecretStore(tmp_path / "ui-secrets.json")
    settings = SettingsStore([Setting("MAX_LOT", "float", default=0.1, min=0.01, max=5),
                              Setting("MODE", "choice", default="demo", choices=["demo", "dry"])],
                             tmp_path / "ui-settings.db")
    extra = APIRouter()

    @extra.post("/echo")
    async def echo(user: UIUser = Depends(current_user)):
        return {"ok": True, "user": user.id}

    app = create_app(stack, config=BridgeConfig(token=TOKEN), load_plugins=False)
    config = UIConfig(auth="password", password="correct horse battery", **cfg)
    mount_ui(app, stack, config=config, api_router=[settings_router(settings), secrets_router(secrets, ["LLM_API_KEY"]), extra])
    return app, secrets, settings


def login(c: TestClient, password: str = "correct horse battery"):
    return c.post("/ui/login", json={"password": password}, headers={"Origin": str(c.base_url)})


def csrf_headers(c: TestClient) -> dict:
    return {"X-CSRF-Token": c.cookies.get("skui_csrf"), "Origin": str(c.base_url)}


def test_password_login_flow(tmp_path):
    app, _, _ = password_app(tmp_path)
    with TestClient(app, base_url="https://admin.local") as c:
        r = c.get("/ui/", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/ui/login"
        assert c.get("/ui/api/me").status_code == 401
        page = c.get("/ui/login")
        assert page.status_code == 200 and "UI_PASSWORD" in page.text
        r = login(c)
        assert r.status_code == 200 and r.json() == {"ok": True, "next": "/ui/"}
        cookies = r.headers.get_list("set-cookie")
        session = next(h for h in cookies if h.startswith("skui_session="))
        assert "HttpOnly" in session and "SameSite=strict" in session and "Secure" in session and "Path=/ui" in session
        csrf = next(h for h in cookies if h.startswith("skui_csrf="))
        assert "HttpOnly" not in csrf
        me = c.get("/ui/api/me").json()
        assert me["user"]["method"] == "password" and me["auth"] == "password"
        assert c.get("/ui/").status_code == 200
        # logout needs CSRF, then the session no longer works even if replayed
        old = c.cookies.get("skui_session")
        assert c.post("/ui/logout").status_code == 403
        assert c.post("/ui/logout", headers=csrf_headers(c)).status_code == 200
        c.cookies.set("skui_session", old, domain="admin.local", path="/ui")
        assert c.get("/ui/api/me").status_code == 401


def test_password_form_post_and_plain_http_cookie(tmp_path):
    app, _, _ = password_app(tmp_path)
    with TestClient(app, base_url="http://admin.local") as c:
        r = c.post("/ui/login", content=b"password=correct+horse+battery",
                   headers={"Content-Type": "application/x-www-form-urlencoded"}, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/ui/"
        assert "Secure" not in next(h for h in r.headers.get_list("set-cookie") if h.startswith("skui_session="))
        r = c.post("/ui/login", content=b"password=nope", headers={"Content-Type": "application/x-www-form-urlencoded"},
                   follow_redirects=False)
        assert r.headers["location"] == "/ui/login?error=invalid_password"


def test_password_brute_force_limit(tmp_path):
    app, _, _ = password_app(tmp_path)
    with TestClient(app) as c:
        for _ in range(5):
            assert login(c, "wrong-password").status_code == 401
        r = login(c)
        assert r.status_code == 429 and int(r.headers["retry-after"]) > 0


def test_password_cross_origin_login_refused(tmp_path):
    app, _, _ = password_app(tmp_path)
    with TestClient(app) as c:
        r = c.post("/ui/login", json={"password": "correct horse battery"}, headers={"Origin": "https://evil.example"})
        assert r.status_code == 403


def test_tampered_or_expired_session(tmp_path):
    app, _, _ = password_app(tmp_path, session_ttl=1)
    with TestClient(app) as c:
        login(c)
        token = c.cookies.get("skui_session")
        payload, sig = token.split(".")
        forged = b64(json.dumps({"sid": "x", "exp": int(time.time()) + 9999}).encode())
        c.cookies.set("skui_session", f"{forged}.{sig}")
        assert c.get("/ui/api/me").status_code == 401
        c.cookies.set("skui_session", token)
        time.sleep(2.1)
        assert c.get("/ui/api/me").status_code == 401


def test_missing_password_means_setup_short_env_password_closes_ui(tmp_path):
    # since the first-time setup flow: no UI_PASSWORD and no stored password -> setup (still closed for API)
    stack = Stack("pw")
    app = create_app(stack, config=BridgeConfig(token=TOKEN), load_plugins=False)
    mount_ui(app, stack, config=UIConfig(auth="password", password=None))
    with TestClient(app) as c:
        r = c.get("/ui/api/me")
        assert r.status_code == 401 and r.json()["error"]["code"] == "ui_setup_required"
        assert c.post("/ui/login", json={"password": ""}).status_code == 409
    app2 = create_app(Stack("p2"), config=BridgeConfig(token=TOKEN), load_plugins=False)
    mount_ui(app2, config=UIConfig(auth="password", password="short"))
    with TestClient(app2) as c:
        assert c.get("/ui/api/me").json()["error"]["code"] == "ui_disabled"


def test_csrf_on_state_changing_api(tmp_path):
    app, _, _ = password_app(tmp_path)
    with TestClient(app) as c:
        login(c)
        assert c.post("/ui/api/echo").status_code == 403
        assert c.post("/ui/api/echo", headers={"X-CSRF-Token": "wrong"}).status_code == 403
        bad_origin = {**csrf_headers(c), "Origin": "https://evil.example"}
        assert c.post("/ui/api/echo", headers=bad_origin).status_code == 403
        r = c.post("/ui/api/echo", headers=csrf_headers(c))
        assert r.status_code == 200 and r.json()["user"] == "admin"
        assert c.get("/ui/api/me").status_code == 200  # GET needs no token


def test_security_headers_and_no_store(tmp_path):
    app, _, _ = password_app(tmp_path)
    with TestClient(app) as c:
        login(c)
        for path in ("/ui/", "/ui/api/me", "/ui/login", "/ui/_kit/komuta-ui.css"):
            h = c.get(path, follow_redirects=False).headers
            assert "frame-ancestors 'none'" in h["content-security-policy"], path
            assert "script-src 'self'" in h["content-security-policy"]
            assert h["x-frame-options"] == "DENY" and h["x-content-type-options"] == "nosniff"
            assert h["referrer-policy"] == "same-origin"
        assert c.get("/ui/api/me").headers["cache-control"] == "no-store"


def test_static_files_and_traversal(tmp_path):
    pages = tmp_path / "pages"
    pages.mkdir()
    (pages / "index.html").write_text("<!doctype html><title>mine</title>")
    (pages / "app.js").write_text("console.log(1)")
    (pages / ".env").write_text("SECRET=1")
    (tmp_path / "outside.txt").write_text("nope")
    stack = Stack("s")
    app = create_app(stack, config=BridgeConfig(token=TOKEN), load_plugins=False)
    mount_ui(app, stack, static_dir=pages, config=UIConfig(auth="off", allow_insecure=True))
    with TestClient(app) as c:
        assert "mine" in c.get("/ui/").text
        assert c.get("/ui/app.js").headers["content-type"].startswith("text/javascript")
        assert c.get("/ui/.env").status_code == 404
        assert c.get("/ui/..%2Foutside.txt").status_code == 404
        assert c.get("/ui/%2e%2e/outside.txt").status_code == 404
        assert c.get("/ui/_kit/komuta-ui.js").status_code == 200
        assert c.get("/ui/_kit/../ui/__init__.py").status_code == 404
        assert c.get("/ui/_kit/example/example.js").status_code == 200
        assert c.get("/ui/api/nope").status_code == 404
        assert c.get("/ui", follow_redirects=False).headers["location"] == "/ui/"


def test_off_mode_requires_allow_insecure(caplog):
    caplog.set_level(logging.WARNING)
    stack = Stack("o")
    app = create_app(stack, config=BridgeConfig(token=TOKEN), load_plugins=False)
    mount_ui(app, stack, config=UIConfig(auth="off"))
    with TestClient(app) as c:
        assert c.get("/ui/api/me").status_code == 403
    app2 = create_app(Stack("o2"), config=BridgeConfig(token=TOKEN), load_plugins=False)
    mount_ui(app2, config=UIConfig(auth="off", allow_insecure=True))
    with TestClient(app2) as c:
        assert c.get("/ui/api/me").json()["user"]["method"] == "off"
    assert "WITHOUT AUTHENTICATION" in caplog.text


def test_ui_config_from_env(monkeypatch):
    monkeypatch.setenv("UI_AUTH", "Password")
    monkeypatch.setenv("UI_PASSWORD", "from-env-password")
    monkeypatch.setenv("UI_ALLOWED_EMAILS", "a@x.io, b@x.io")
    monkeypatch.setenv("UI_ALLOWED_HOSTS", "admin.x.io")
    monkeypatch.setenv("UI_IDENTITY_KEYS_URL", "https://keys.example/jwks")
    cfg = UIConfig.from_env()
    assert cfg.auth == "password" and cfg.password == "from-env-password"
    assert cfg.allowed_emails == ["a@x.io", "b@x.io"] and cfg.allowed_hosts == ["admin.x.io"]
    assert cfg.identity_keys_url == "https://keys.example/jwks"


# --------------------------------------------------------------------------- stores via API


def test_secrets_api_never_returns_values(tmp_path, monkeypatch):
    app, secrets, _ = password_app(tmp_path)
    value = "sk-live-0123456789abcdefWXYZ"
    with TestClient(app) as c:
        login(c)
        r = c.put("/ui/api/secrets/LLM_API_KEY", json={"value": value}, headers=csrf_headers(c))
        assert r.status_code == 200 and value not in r.text
        assert r.json()["secret"] == {"name": "LLM_API_KEY", "set": True, "preview": "…WXYZ", "source": "ui"}
        listing = c.get("/ui/api/secrets")
        assert value not in listing.text and listing.json()["secrets"][0]["preview"] == "…WXYZ"
        assert c.put("/ui/api/secrets/OTHER", json={"value": "x" * 20}, headers=csrf_headers(c)).status_code == 404
        assert c.put("/ui/api/secrets/LLM_API_KEY", json={"value": ""}, headers=csrf_headers(c)).status_code == 422
        assert c.delete("/ui/api/secrets/LLM_API_KEY", headers=csrf_headers(c)).json()["secret"]["set"] is False
    assert secrets.get("LLM_API_KEY") is None


def test_settings_api_validation_and_audit(tmp_path, monkeypatch):
    monkeypatch.setenv("MAX_LOT", "0.5")
    app, _, settings = password_app(tmp_path)
    with TestClient(app) as c:
        login(c)
        items = {s["name"]: s for s in c.get("/ui/api/settings").json()["settings"]}
        assert items["MAX_LOT"]["value"] == 0.5 and items["MAX_LOT"]["source"] == "env"
        assert c.put("/ui/api/settings/MAX_LOT", json={"value": 9}, headers=csrf_headers(c)).status_code == 422
        r = c.put("/ui/api/settings/MAX_LOT", json={"value": "1.5"}, headers=csrf_headers(c))
        assert r.status_code == 200 and r.json()["setting"]["value"] == 1.5
        assert settings.get("MAX_LOT") == 1.5  # overrides env
        assert c.put("/ui/api/settings/MODE", json={"value": "live"}, headers=csrf_headers(c)).status_code == 422
        assert c.put("/ui/api/settings/NOPE", json={"value": 1}, headers=csrf_headers(c)).status_code == 404
        assert c.delete("/ui/api/settings/MAX_LOT", headers=csrf_headers(c)).json()["setting"]["source"] == "env"
        audit = c.get("/ui/api/settings/audit").json()["audit"]
        assert [(a["action"], a["actor"]) for a in audit] == [("reset", "admin"), ("set", "admin")]
        assert audit[1]["old"] == 0.5 and audit[1]["new"] == 1.5


# --------------------------------------------------------------------------- stores directly


def test_secret_store_file_mode_and_preview(tmp_path):
    store = SecretStore(tmp_path / "s" / "ui-secrets.json")
    store.set("TELEGRAM_BOT_TOKEN", "123456:ABCDEFGHIJKLMNOP")
    mode = stat.S_IMODE(os.stat(store.path).st_mode)
    assert mode == 0o600
    assert store.has_secret("TELEGRAM_BOT_TOKEN") and store.preview("TELEGRAM_BOT_TOKEN") == "…MNOP"
    store.set("SHORT", "abc")
    assert store.preview("SHORT") == "…"
    assert store.names() == ["SHORT", "TELEGRAM_BOT_TOKEN"]
    with pytest.raises(ValueError):
        store.set("bad-name", "x")
    # values written via the store are redacted from logs
    from stack_kit import redact
    assert "ABCDEFGHIJKLMNOP" not in redact("token=123456:ABCDEFGHIJKLMNOP")
    store.path.write_text("{broken")
    with pytest.raises(RuntimeError):
        store.set("X", "y" * 12)


def test_settings_store_schema(tmp_path, monkeypatch):
    with pytest.raises(ValueError):
        Setting("bad name")
    with pytest.raises(ValueError):
        Setting("C", "choice")
    store = SettingsStore([Setting("ON", "bool", default=False), Setting("N", "int", default=1, min=0, max=3),
                           Setting("NAME", "str", default="x", pattern=r"[a-z]+")], tmp_path / "s.db")
    monkeypatch.setenv("ON", "yes")
    assert store.resolve("ON") == {"name": "ON", "value": True, "source": "env"}
    monkeypatch.setenv("N", "not-a-number")
    assert store.resolve("N")["source"] == "default"  # invalid env falls back to default
    assert store.set("N", "2", actor="t") == 2
    for bad in ("4", True, "x"):
        with pytest.raises(ValueError):
            store.set("N", bad)
    with pytest.raises(ValueError):
        store.set("NAME", "ABC")
    with pytest.raises(KeyError):
        store.get("MISSING")
    assert len(store.audit()) == 1
    store.close()
    again = SettingsStore([Setting("N", "int", default=1)], tmp_path / "s.db")
    assert again.get("N") == 2  # persisted



def test_host_warning_logged_and_exposed(issuer, keys, caplog, monkeypatch):
    import logging as _logging

    caplog.set_level(_logging.WARNING)
    with komuta_client(keys) as c:
        me = c.get("/ui/api/me", headers={"x-komuta-identity": issuer.token()}).json()
        assert me["warnings"] == ["allowed_hosts_unset"]
    assert "UI_ALLOWED_HOSTS" in caplog.text
    with komuta_client(keys, allowed_hosts=[HOST]) as c:
        assert c.get("/ui/api/me", headers={"x-komuta-identity": issuer.token()}).json()["warnings"] == []
    monkeypatch.setenv("UI_TRUST_FORWARDED_HOST", "1")
    assert UIConfig.from_env().trust_forwarded_host is True


def test_token_without_iat_must_be_short_lived(issuer, keys):
    now = int(time.time())
    with komuta_client(keys) as c:
        long_lived = issuer.token(iat=None, nbf=None, exp=now + 3600)
        assert c.get("/ui/api/me", headers={"x-komuta-identity": long_lived}).status_code == 403
        nbf_only = issuer.token(iat=None, nbf=now - 10, exp=now + 3600)
        assert c.get("/ui/api/me", headers={"x-komuta-identity": nbf_only}).status_code == 403
        short = issuer.token(iat=None, nbf=None, exp=now + 300)
        assert c.get("/ui/api/me", headers={"x-komuta-identity": short}).status_code == 200


def test_inline_icons_embeds_sprite_and_rewrites_hrefs(tmp_path):
    from stack_ui import inline_icons
    (tmp_path / "icons.svg").write_text('<svg><!-- c --><symbol id="zz" viewBox="0 0 24 24"><path d="M0 0"/></symbol></svg>')
    page = ('<html><body class="x"><svg><use href="/ui/_kit/icons.svg#home"/></svg>'
            '<svg><use href="icons.svg#zz"/></svg></body></html>')
    out = inline_icons(page, tmp_path)
    assert 'class="kui-sprite"' in out
    assert '<symbol id="home"' in out and '<symbol id="zz"' in out
    assert "icons.svg#" not in out and 'href="#home"' in out and 'href="#zz"' in out
    assert out.index("kui-sprite") < out.index('href="#home"')
    assert inline_icons(out, tmp_path) == out  # idempotent
    assert inline_icons("<p>no body</p>") == "<p>no body</p>"


def test_build_id_stamped_in_page_and_header(tmp_path):
    from stack_ui import build_id, stamp_build
    from pathlib import Path
    a = tmp_path / "a"; a.mkdir(); (a / "x.js").write_text("1")
    first = build_id(a)
    assert first == build_id(a)
    (a / "x.js").write_text("2")
    assert build_id(a) != first
    page = stamp_build("<html><head><title>t</title></head><body></body></html>", "abc123")
    assert '<head><meta name="kui-build" content="abc123">' in page
    assert stamp_build(page, "zzz") == page


def test_password_fields_get_an_eye_toggle():
    from stack_ui import ASSETS_DIR
    js = (ASSETS_DIR / "komuta-ui.js").read_text(encoding="utf-8")
    assert "passwordField" in js and 'input[type="password"]' in js
    svg = (ASSETS_DIR / "icons.svg").read_text(encoding="utf-8")
    assert 'id="eye"' in svg and 'id="eye-off"' in svg
    assert "komuta-ui.js" in (ASSETS_DIR / "login.html").read_text(encoding="utf-8")
