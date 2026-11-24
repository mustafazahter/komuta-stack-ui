"""First-time setup, password change, session revocation, protection switch, bridge gate via the panel."""

import json
import logging
import os
import re
import time
import stat

import pytest
from fastapi.testclient import TestClient

from stack_kit import BridgeConfig, BridgeGate, Stack, create_app
from stack_ui import UIConfig, mount_ui, password_problem
from stack_ui.auth import hash_password, verify_password_hash

from .conftest import TOKEN

STRONG = "kirmizi-elma-42-dag"


def make_app(tmp_path, *, default_auth="password", ui=None, bridge=None, gates=None):
    stack = Stack("acc")
    app = create_app(stack, config=bridge or BridgeConfig(token=TOKEN), load_plugins=False,
                     gates=gates or BridgeGate(path=tmp_path / "bridge-gate.json"))
    cfg = ui or UIConfig(auth_path=str(tmp_path / "ui-auth.json"))
    runtime = mount_ui(app, stack, config=cfg, default_auth=default_auth)
    return app, runtime


def origin(c):
    return {"Origin": str(c.base_url)}


def csrf(c):
    return {"X-CSRF-Token": c.cookies.get("skui_csrf") or "", **origin(c)}


def do_setup(c, runtime, password=STRONG, code=None):
    c.get("/ui/setup")  # sets the CSRF cookie like a browser would
    return c.post("/ui/setup", json={"code": code or runtime.setup_code, "password": password, "password2": password},
                  headers=origin(c))


# --------------------------------------------------------------------------- first-time setup


def test_setup_code_logged_once_and_required(tmp_path, caplog):
    caplog.set_level(logging.WARNING)
    app, runtime = make_app(tmp_path)
    code = runtime.setup_code
    assert re.fullmatch(r"[A-Z2-9]{4}-[A-Z2-9]{4}-[A-Z2-9]{4}", code)
    assert sum(code in r.getMessage() for r in caplog.records) == 1
    with TestClient(app) as c:
        r = c.get("/ui/", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/ui/setup"
        assert c.get("/ui/login", follow_redirects=False).headers["location"] == "/ui/setup"
        assert c.get("/ui/api/me").json()["error"]["code"] == "ui_setup_required"
        page = c.get("/ui/setup")
        assert page.status_code == 200 and "Kurulum kodu" in page.text and code not in page.text
        # no code / wrong code -> refused
        assert c.post("/ui/setup", json={"password": STRONG}, headers=origin(c)).status_code == 401
        assert c.post("/ui/setup", json={"code": "AAAA-BBBB-CCCC", "password": STRONG}, headers=origin(c)).status_code == 401
        # correct code, weak password -> refused, code NOT consumed
        assert c.post("/ui/setup", json={"code": code, "password": "password123"}, headers=origin(c)).json()["error"]["code"] == "weak_password"
        r = do_setup(c, runtime, code=code.lower().replace("-", " "))  # case/spacing tolerant
        assert r.status_code == 200 and r.json() == {"ok": True, "next": "/ui/"}
        assert c.get("/ui/api/me").json()["password"] == "stored"  # signed in right away
        # single use
        assert runtime.setup_code is None
        r = c.post("/ui/setup", json={"code": code, "password": "another-strong-pw-9"}, headers=origin(c))
        assert r.status_code == 409
    for record in caplog.records:
        assert STRONG not in record.getMessage()


def test_setup_stores_scrypt_hash_only(tmp_path):
    app, runtime = make_app(tmp_path)
    with TestClient(app) as c:
        do_setup(c, runtime)
    path = tmp_path / "ui-auth.json"
    data = json.loads(path.read_text())
    assert STRONG not in path.read_text()
    assert data["password"]["algo"] == "scrypt" and data["password"]["n"] == 2 ** 14
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert verify_password_hash(data["password"], STRONG) and not verify_password_hash(data["password"], "nope")


def test_setup_code_changes_on_restart_and_env_code(tmp_path, monkeypatch):
    _, r1 = make_app(tmp_path / "a")
    _, r2 = make_app(tmp_path / "a")
    assert r1.setup_code != r2.setup_code
    monkeypatch.setenv("UI_SETUP_CODE", "my-own-code-1234")
    cfg = UIConfig.from_env()
    cfg.auth_path = str(tmp_path / "b" / "ui-auth.json")
    app, r3 = make_app(tmp_path / "b", ui=cfg)
    assert r3.setup_code == "MYOWNCODE1234"
    with TestClient(app) as c:
        assert do_setup(c, r3, code="my-own-code-1234").status_code == 200


def test_setup_rate_limit_and_global_lock(tmp_path):
    cfg = UIConfig(auth_path=str(tmp_path / "ui-auth.json"), setup_fail_limit=3, setup_lock_after=5)
    app, runtime = make_app(tmp_path, ui=cfg)
    with TestClient(app) as c:
        for _ in range(3):
            assert c.post("/ui/setup", json={"code": "WRONG", "password": STRONG}, headers=origin(c)).status_code == 401
        assert c.post("/ui/setup", json={"code": runtime.setup_code, "password": STRONG}, headers=origin(c)).status_code == 429
        runtime.setup_limiter = type(runtime.setup_limiter)(100, 60)  # other IPs keep trying...
        for _ in range(2):
            c.post("/ui/setup", json={"code": "WRONG", "password": STRONG}, headers=origin(c))
        r = c.post("/ui/setup", json={"code": runtime.setup_code, "password": STRONG}, headers=origin(c))
        assert r.status_code == 423  # ...until the setup is locked for this process


def test_env_password_skips_setup(tmp_path):
    cfg = UIConfig(password="env-password-123", auth_path=str(tmp_path / "ui-auth.json"))
    app, runtime = make_app(tmp_path, ui=cfg)
    assert runtime.setup_code is None and runtime.password_source == "env"
    with TestClient(app) as c:
        assert c.get("/ui/setup", follow_redirects=False).headers["location"] == "/ui/login"
        assert c.post("/ui/login", json={"password": "env-password-123"}, headers=origin(c)).status_code == 200
        r = c.post("/ui/api/auth/password", json={"current": "env-password-123", "new": STRONG}, headers=csrf(c))
        assert r.status_code == 409 and r.json()["error"]["code"] == "password_managed_by_env"


def test_default_auth_komuta_stays_default(tmp_path):
    stack = Stack("k")
    app = create_app(stack, config=BridgeConfig(token=TOKEN), load_plugins=False)
    runtime = mount_ui(app, stack, config=UIConfig(auth_path=str(tmp_path / "ui-auth.json")))
    assert runtime.config.auth == "komuta" and runtime.setup_code is None
    with TestClient(app) as c:
        assert c.get("/ui/").status_code == 403


def test_env_ui_auth_overrides_default_auth(tmp_path, monkeypatch):
    monkeypatch.setenv("UI_AUTH", "komuta")
    cfg = UIConfig.from_env()
    cfg.auth_path = str(tmp_path / "ui-auth.json")
    _, runtime = make_app(tmp_path, ui=cfg, default_auth="password")
    assert runtime.config.auth == "komuta"


# --------------------------------------------------------------------------- password change / sessions


def signed_in(tmp_path):
    app, runtime = make_app(tmp_path)
    c = TestClient(app)
    c.__enter__()
    do_setup(c, runtime)
    return app, runtime, c


def test_password_change_signs_everyone_out(tmp_path):
    app, runtime, c = signed_in(tmp_path)
    other = TestClient(app)
    other.post("/ui/login", json={"password": STRONG}, headers=origin(other))
    assert other.get("/ui/api/me").status_code == 200
    assert c.post("/ui/api/auth/password", json={"current": "wrong", "new": "yeni-guclu-parola-7"}, headers=csrf(c)).status_code == 401
    assert c.post("/ui/api/auth/password", json={"current": STRONG, "new": "kisa"}, headers=csrf(c)).status_code == 422
    assert c.post("/ui/api/auth/password", json={"current": STRONG, "new": "yeni-guclu-parola-7"}).status_code == 403  # CSRF
    r = c.post("/ui/api/auth/password", json={"current": STRONG, "new": "yeni-guclu-parola-7"}, headers=csrf(c))
    assert r.status_code == 200
    assert c.get("/ui/api/me").status_code == 200  # the changer got a fresh session
    assert other.get("/ui/api/me").status_code == 401  # everyone else is out
    assert other.post("/ui/login", json={"password": STRONG}, headers=origin(other)).status_code == 401
    assert other.post("/ui/login", json={"password": "yeni-guclu-parola-7"}, headers=origin(other)).status_code == 200
    actions = [a["action"] for a in c.get("/ui/api/auth/audit").json()["audit"]]
    assert actions[:2] == ["password.set", "password.set"]
    c.__exit__(None, None, None)


def test_revoke_all_sessions(tmp_path):
    app, runtime, c = signed_in(tmp_path)
    other = TestClient(app)
    other.post("/ui/login", json={"password": STRONG}, headers=origin(other))
    assert c.post("/ui/api/auth/sessions/revoke", headers=csrf(c)).status_code == 200
    assert other.get("/ui/api/me").status_code == 401
    assert c.get("/ui/api/me").status_code == 401
    c.__exit__(None, None, None)


def test_password_rules():
    assert password_problem("short") and password_problem("password123") and password_problem("aaaaaaaaaaaa")
    assert password_problem(STRONG) is None
    rec = hash_password(STRONG)
    assert rec["salt"] and rec["hash"] and STRONG not in json.dumps(rec)


# --------------------------------------------------------------------------- protection switch


def test_protection_off_requires_password_and_phrase(tmp_path, caplog):
    caplog.set_level(logging.WARNING)
    app, runtime, c = signed_in(tmp_path)
    url = "/ui/api/auth/protection"
    assert c.post(url, json={"enabled": False, "password": STRONG, "confirm": "KORUMAYI KAPAT"}).status_code == 403  # CSRF
    assert c.post(url, json={"enabled": False, "password": "wrong", "confirm": "KORUMAYI KAPAT"}, headers=csrf(c)).status_code == 401
    assert c.post(url, json={"enabled": False, "password": STRONG, "confirm": "korumayı kapat"}, headers=csrf(c)).status_code == 422
    r = c.post(url, json={"enabled": False, "password": STRONG, "confirm": "KORUMAYI KAPAT"}, headers=csrf(c))
    assert r.status_code == 200 and r.json()["protection"] is False
    assert "protection turned OFF" in caplog.text
    # anyone (no cookie) gets in now, marked as unprotected
    stranger = TestClient(app)
    me = stranger.get("/ui/api/me").json()
    assert me["user"]["method"] == "unprotected" and me["protection"] is False
    # writes still need CSRF + same origin
    assert stranger.post(url, json={"enabled": True}).status_code == 403
    assert stranger.post(url, json={"enabled": True}, headers={"Origin": "https://evil.example", "X-CSRF-Token": "x"}).status_code == 403
    # credentials cannot be changed anonymously
    stranger.get("/ui/")
    assert stranger.post("/ui/api/auth/password", json={"new": "x" * 20}, headers=csrf(stranger)).status_code == 403
    # persists across restart, logs a warning at start
    caplog.clear()
    _, runtime2 = make_app(tmp_path)
    assert runtime2.protection_enabled is False and "PROTECTION IS OFF" in caplog.text
    # one click back on
    assert stranger.post(url, json={"enabled": True}, headers=csrf(stranger)).status_code == 200
    assert stranger.get("/ui/api/me").status_code == 401
    actions = [a["action"] for a in c.get("/ui/api/auth/audit").json()["audit"]]
    assert actions[:2] == ["protection.enable", "protection.disable"]
    c.__exit__(None, None, None)


def test_force_protection(tmp_path, monkeypatch):
    app, runtime, c = signed_in(tmp_path)
    runtime.config.force_protection = True
    r = c.post("/ui/api/auth/protection", json={"enabled": False, "password": STRONG, "confirm": "KORUMAYI KAPAT"}, headers=csrf(c))
    assert r.status_code == 403 and r.json()["error"]["code"] == "protection_forced"
    runtime.store.set_protection(False, actor="tamper")  # even if the file says off...
    assert runtime.protection_enabled is True and TestClient(app).get("/ui/api/me").status_code == 401
    monkeypatch.setenv("UI_FORCE_PROTECTION", "1")
    assert UIConfig.from_env().force_protection is True
    c.__exit__(None, None, None)


def test_auto_mode_komuta_identity_or_password(tmp_path):
    app, runtime = make_app(tmp_path, default_auth="auto")
    assert runtime.config.auth == "auto" and runtime.setup_code
    with TestClient(app) as c:
        # no identity -> password flow (setup first)
        assert c.get("/ui/api/me").json()["error"]["code"] == "ui_setup_required"
        # an invalid identity header does not let anyone in; falls back to the password flow
        assert c.get("/ui/api/me", headers={"x-komuta-identity": "bogus.token.x"}).status_code == 401
        do_setup(c, runtime)
        assert c.get("/ui/api/me").json()["user"]["method"] == "password"


# --------------------------------------------------------------------------- bridge gate in the panel


def test_bridge_gate_panel_flow(tmp_path):
    app, runtime, c = signed_in(tmp_path)
    st = c.get("/ui/api/bridge").json()
    assert st["surfaces"] == {"bridge": True, "mcp": True, "hook": True}
    assert st["env_token"] is True and st["panel_token"]["set"] is False
    url = "/ui/api/bridge"
    assert c.post(url, json={"action": "set", "surface": "mcp", "enabled": False}).status_code == 403  # CSRF
    r = c.post(url, json={"action": "set", "surface": "mcp", "enabled": False}, headers=csrf(c))
    assert r.json()["surfaces"]["mcp"] is False
    assert c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}, headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 404
    r = c.post(url, json={"action": "rotate_token"}, headers=csrf(c)).json()
    token = r["token"]
    assert len(token) == 48 and token not in json.dumps(c.get(url).json())
    assert token not in (tmp_path / "bridge-gate.json").read_text()
    assert c.get("/bridge/manifest", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    assert c.get("/bridge/manifest", headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 200
    new = c.post(url, json={"action": "rotate_token"}, headers=csrf(c)).json()["token"]
    assert c.get("/bridge/manifest", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    assert c.get("/bridge/manifest", headers={"Authorization": f"Bearer {new}"}).status_code == 200
    secret = c.post(url, json={"action": "rotate_hook_secret"}, headers=csrf(c)).json()["hook_secret"]
    assert secret not in json.dumps(c.get(url).json())
    assert c.post(url, json={"action": "nope"}, headers=csrf(c)).status_code == 400
    audit = [a["action"] for a in c.get(url).json()["audit"]]
    assert audit[0] == "hook_secret.rotate" and "mcp.disable" in audit
    c.__exit__(None, None, None)


def test_enabling_without_any_token_creates_one_shown_once(tmp_path):
    gate = BridgeGate({"bridge": False, "mcp": False, "hook": False}, path=tmp_path / "bridge-gate.json")
    app, runtime = make_app(tmp_path, bridge=BridgeConfig(), gates=gate)
    assert app.state.config.token is None  # closed gate: no random token generated
    with TestClient(app) as c:
        do_setup(c, runtime)
        assert c.get("/bridge/manifest").status_code == 404
        r = c.post("/ui/api/bridge", json={"action": "set", "surface": "bridge", "enabled": True}, headers=csrf(c)).json()
        assert len(r["token"]) == 48
        assert c.get("/bridge/manifest", headers={"Authorization": f"Bearer {r['token']}"}).status_code == 200
        again = c.post("/ui/api/bridge", json={"action": "set", "surface": "mcp", "enabled": True}, headers=csrf(c)).json()
        assert "token" not in again


def test_new_endpoints_require_identity(tmp_path):
    app, runtime = make_app(tmp_path, ui=UIConfig(password="env-password-123", auth_path=str(tmp_path / "ui-auth.json")))
    with TestClient(app) as c:
        for method, path in [("get", "/ui/api/auth"), ("get", "/ui/api/bridge"), ("post", "/ui/api/bridge"),
                             ("post", "/ui/api/auth/password"), ("post", "/ui/api/auth/protection"),
                             ("post", "/ui/api/auth/sessions/revoke"), ("get", "/ui/api/auth/audit")]:
            assert getattr(c, method)(path).status_code == 401, path


def test_bridge_panel_can_be_left_out(tmp_path):
    stack = Stack("nb")
    app = create_app(stack, config=BridgeConfig(token=TOKEN), load_plugins=False,
                     gates=BridgeGate(path=tmp_path / "bridge-gate.json"))
    runtime = mount_ui(app, stack, config=UIConfig(auth_path=str(tmp_path / "ui-auth.json")),
                       default_auth="password", bridge_panel=False)
    with TestClient(app) as c:
        do_setup(c, runtime)
        assert c.get("/ui/api/me").status_code == 200
        assert c.get("/ui/api/bridge").status_code == 404
        assert c.post("/ui/api/bridge", json={"action": "rotate_token"}, headers=csrf(c)).status_code == 404
        assert c.get("/bridge/manifest", headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 200  # gate itself untouched


def test_protection_off_flow_can_be_removed(tmp_path):
    stack = Stack("np")
    app = create_app(stack, config=BridgeConfig(token=TOKEN), load_plugins=False,
                     gates=BridgeGate(path=tmp_path / "bridge-gate.json"))
    runtime = mount_ui(app, stack, config=UIConfig(auth_path=str(tmp_path / "ui-auth.json")),
                       default_auth="password", allow_protection_off=False)
    with TestClient(app) as c:
        do_setup(c, runtime)
        assert c.get("/ui/api/auth").json()["protection"]["forced"] is True
        r = c.post("/ui/api/auth/protection", json={"enabled": False, "password": STRONG, "confirm": "KORUMAYI KAPAT"},
                   headers=csrf(c))
        assert r.status_code == 403 and r.json()["error"]["code"] == "protection_forced"
        runtime.store.set_protection(False, actor="tamper")
        assert TestClient(app).get("/ui/api/me").status_code == 401



def test_setup_lock_is_timed_and_threshold_high(tmp_path):
    assert UIConfig().setup_lock_after >= 200
    cfg = UIConfig(auth_path=str(tmp_path / "ui-auth.json"), setup_fail_limit=1000, setup_lock_after=3,
                   setup_lock_seconds=60)
    app, runtime = make_app(tmp_path, ui=cfg)
    with TestClient(app) as c:
        for _ in range(3):
            c.post("/ui/setup", json={"code": "WRONG", "password": STRONG}, headers=origin(c))
        r = c.post("/ui/setup", json={"code": runtime.setup_code, "password": STRONG}, headers=origin(c))
        assert r.status_code == 423 and 0 < int(r.headers["retry-after"]) <= 61
        runtime.setup_locked_until = 0  # time passes: the lock expires by itself
        assert do_setup(c, runtime).status_code == 200


def test_setup_page_relogs_code_rate_limited(tmp_path, caplog):
    caplog.set_level(logging.WARNING)
    app, runtime = make_app(tmp_path)
    code = runtime.setup_code
    runtime.setup_code_logged_at -= 301  # the start-up log line is old (user looks hours later)
    with TestClient(app) as c:
        caplog.clear()
        page = c.get("/ui/setup")
        assert code not in page.text and "Loglar" in page.text and "yenile" in page.text
        assert sum(code in r.getMessage() and "kurulum sayfası açıldı" in r.getMessage() for r in caplog.records) == 1
        caplog.clear()
        for _ in range(5):  # refresh spam within 5 minutes: no new log lines
            assert code not in c.get("/ui/setup").text
        assert not any(code in r.getMessage() for r in caplog.records)
        runtime.setup_code_logged_at -= 301
        c.get("/ui/setup")
        assert any(code in r.getMessage() for r in caplog.records)
        # after setup: never again
        do_setup(c, runtime)
        caplog.clear()
        runtime.setup_code_logged_at -= 10_000
        assert c.get("/ui/setup", follow_redirects=False).status_code == 303
        assert not any(code in r.getMessage() for r in caplog.records)
        for path in ("/ui/api/me", "/ui/api/auth", "/ui/login"):
            assert code not in c.get(path).text


def test_env_setup_code_never_logged(tmp_path, caplog):
    caplog.set_level(logging.WARNING)
    cfg = UIConfig(auth_path=str(tmp_path / "ui-auth.json"), setup_code="ENV-CODE-12345", setup_code_relog_seconds=0)
    app, runtime = make_app(tmp_path, ui=cfg)
    with TestClient(app) as c:
        c.get("/ui/setup")
        c.get("/ui/setup")
    assert "ENVCODE12345" not in caplog.text and "ENV-CODE-12345" not in caplog.text


def test_relog_interval_from_env_and_custom_hint(tmp_path, monkeypatch):
    monkeypatch.setenv("UI_SETUP_CODE_RELOG_SECONDS", "42")
    assert UIConfig.from_env().setup_code_relog_seconds == 42
    stack = Stack("h")
    app = create_app(stack, config=BridgeConfig(token=TOKEN), load_plugins=False,
                     gates=BridgeGate(path=tmp_path / "bridge-gate.json"))
    mount_ui(app, stack, config=UIConfig(auth_path=str(tmp_path / "ui-auth.json")), default_auth="password",
             setup_hint="Kodu ekip kanalında da duyuruyoruz <b>")
    with TestClient(app) as c:
        page = c.get("/ui/setup").text
        assert "Kodu ekip kanalında da duyuruyoruz &lt;b&gt;" in page and "{{hint}}" not in page


def test_sessions_survive_a_restart_with_the_same_data_dir(tmp_path):
    """A rolling update must not sign everybody out: the session key lives on the data disk (mode 600)."""
    import os
    import stat
    from fastapi.testclient import TestClient
    from stack_kit import Stack, create_app
    from stack_ui import UIConfig, mount_ui

    def build():
        stack = Stack("t", "1")
        app = create_app(stack, load_plugins=False)
        mount_ui(app, stack, config=UIConfig(auth="password", password="correct-horse-battery-1",
                                             auth_path=str(tmp_path / "ui-auth.json")))
        return app

    first = TestClient(build())
    with first:
        assert first.post("/ui/login", json={"password": "correct-horse-battery-1"}).status_code == 200
        cookies = dict(first.cookies)
    key = tmp_path / "ui-session.key"
    assert key.exists() and stat.S_IMODE(os.stat(key).st_mode) == 0o600
    second = TestClient(build())  # new process, same disk
    with second:
        for k, v in cookies.items():
            second.cookies.set(k, v)
        assert second.get("/ui/api/me").status_code == 200  # still signed in after the "restart"


# --------------------------------------------------------------------------- forgotten password (reset code from the log)

NEW_PASSWORD = "mavi-bulut-77-deniz"


def with_password(tmp_path):
    app, runtime = make_app(tmp_path)
    c = TestClient(app)
    assert do_setup(c, runtime).status_code == 200
    return app, runtime


def reset_post(c, code, password=NEW_PASSWORD, password2=None):
    return c.post("/ui/reset", json={"code": code, "password": password,
                                     "password2": password if password2 is None else password2}, headers=origin(c))


def test_reset_page_writes_a_code_to_the_log_and_never_shows_it(tmp_path, caplog):
    caplog.set_level(logging.WARNING)
    app, runtime = with_password(tmp_path)
    anon = TestClient(app)
    assert "/ui/reset" in anon.get("/ui/login").text            # the login page offers the way out
    page = anon.get("/ui/reset")
    assert page.status_code == 200 and "Sıfırlama kodu" in page.text
    code = runtime.reset_code
    assert code and code not in page.text                      # only the service log carries it
    assert any(code in r.getMessage() and "password reset code" in r.getMessage() for r in caplog.records)
    anon.get("/ui/reset")
    assert runtime.reset_code == code                          # an outsider opening the page cannot rotate it


def test_reset_sets_the_new_password_signs_everyone_out_and_the_code_is_single_use(tmp_path):
    app, runtime = with_password(tmp_path)
    other = TestClient(app)
    other.get("/ui/login")
    assert other.post("/ui/login", json={"password": STRONG}, headers=origin(other)).status_code == 200
    assert other.get("/ui/api/auth").status_code == 200        # a signed-in session that must end

    me = TestClient(app)
    me.get("/ui/reset")
    code = runtime.reset_code
    assert reset_post(me, code, password2="baska-bir-parola-1").status_code == 422     # mismatch
    weak = reset_post(me, code, password="1212121212")
    assert weak.status_code == 422 and weak.json()["error"]["code"] == "weak_password" and weak.json()["error"]["message"]
    assert runtime.reset_code == code                           # a rejected password does not burn the code
    ok = reset_post(me, code.lower())                           # case does not matter
    assert ok.status_code == 200 and ok.json()["ok"] is True
    assert me.get("/ui/api/auth").status_code == 200            # signed in with the new password at once
    assert other.get("/ui/api/auth").status_code == 401         # every earlier session is gone
    fresh = TestClient(app)
    fresh.get("/ui/login")
    assert fresh.post("/ui/login", json={"password": STRONG}, headers=origin(fresh)).status_code == 401
    assert fresh.post("/ui/login", json={"password": NEW_PASSWORD}, headers=origin(fresh)).status_code == 200
    assert runtime.reset_code is None
    assert reset_post(TestClient(app), code).status_code == 401  # single use
    stored = json.loads((tmp_path / "ui-auth.json").read_text())
    assert NEW_PASSWORD not in json.dumps(stored)               # only a scrypt hash is stored
    assert stored["audit"][-1]["actor"] == "reset-code" and stored["audit"][-1]["action"] == "password.set"


def test_reset_wrong_code_is_rate_limited_and_expired_code_is_replaced(tmp_path):
    app, runtime = with_password(tmp_path)
    c = TestClient(app)
    c.get("/ui/reset")
    code = runtime.reset_code
    for _ in range(5):
        assert reset_post(c, "AAAA-BBBB-CCCC").status_code == 401
    assert reset_post(c, code).status_code == 429               # even the right code waits after repeated misses
    (tmp_path / "second").mkdir()
    app2, runtime2 = with_password(tmp_path / "second")
    c2 = TestClient(app2)
    c2.get("/ui/reset")
    old = runtime2.reset_code
    runtime2.reset_expires = time.time() - 1                    # the 15 minutes are over
    assert reset_post(c2, old).status_code == 401
    c2.get("/ui/reset")
    assert runtime2.reset_code and runtime2.reset_code != old   # a new code was issued and logged


def test_reset_is_only_for_a_password_set_in_the_ui(tmp_path):
    # UI_PASSWORD from the environment: change it there
    app, runtime = make_app(tmp_path, ui=UIConfig(auth_path=str(tmp_path / "a.json"), password="env-password-12345"))
    c = TestClient(app)
    assert "/ui/reset" not in c.get("/ui/login").text
    page = c.get("/ui/reset")
    assert page.status_code == 409 and "UI_PASSWORD" in page.text
    assert reset_post(c, "AAAA-BBBB-CCCC").status_code == 409 and runtime.reset_code is None
    # no password yet: first-time setup comes first
    (tmp_path / "b").mkdir()
    app2, _ = make_app(tmp_path / "b")
    assert TestClient(app2).get("/ui/reset", follow_redirects=False).headers["location"] == "/ui/setup"
    # Komuta sign-in has no password to reset
    (tmp_path / "c").mkdir()
    app3, _ = make_app(tmp_path / "c", default_auth="komuta")
    assert TestClient(app3).get("/ui/reset", follow_redirects=False).headers["location"] == "/ui/"


def test_reset_refuses_cross_origin_posts(tmp_path):
    app, runtime = with_password(tmp_path)
    c = TestClient(app)
    c.get("/ui/reset")
    r = c.post("/ui/reset", json={"code": runtime.reset_code, "password": NEW_PASSWORD, "password2": NEW_PASSWORD},
               headers={"Origin": "https://evil.example"})
    assert r.status_code == 403 and runtime.reset_code is not None


def test_setup_page_script_names_every_failure(tmp_path):
    js = (__import__("pathlib").Path(__import__("stack_ui").ASSETS_DIR) / "setup.js").read_text(encoding="utf-8")
    assert "function problem(res, body)" in js and "HTTP" in js   # an answer without our error shape still says something
