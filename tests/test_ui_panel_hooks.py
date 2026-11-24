"""Hooks requested by stack panels: card widths, login hint, details on no-access, assets export, JS helpers."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from stack_kit import BridgeConfig, Stack, create_app
from stack_ui import ASSETS_DIR, KIT_URL, UIConfig, assets_dir, details_html, mount_ui

from .conftest import TOKEN

ASSETS = Path(__file__).resolve().parents[1] / "stack_ui" / "assets"


def app_with(tmp_path, **kw):
    stack = Stack("p")
    app = create_app(stack, config=BridgeConfig(token=TOKEN), load_plugins=False)
    cfg = kw.pop("config", None) or UIConfig(auth_path=str(tmp_path / "ui-auth.json"))
    runtime = mount_ui(app, stack, config=cfg, **kw)
    return app, runtime


def test_card_widths_via_css_variables(tmp_path):
    app, _ = app_with(tmp_path, default_auth="password", login_card_width=520, setup_card_width=600)
    with TestClient(app) as c:
        css = c.get("/ui/_kit/auth-vars.css")
        assert css.status_code == 200 and css.headers["content-type"].startswith("text/css")
        assert "--kui-login-card-width:520px" in css.text and "--kui-setup-card-width:600px" in css.text
        assert "/ui/_kit/auth-vars.css" in c.get("/ui/setup").text
    app2, _ = app_with(tmp_path / "b", default_auth="password")
    with TestClient(app2) as c:
        assert c.get("/ui/_kit/auth-vars.css").text == ":root{}"  # defaults come from komuta-ui.css (440/600px)
    with pytest.raises(ValueError):
        app_with(tmp_path / "c", login_card_width=5000)
    css_text = (ASSETS / "komuta-ui.css").read_text()
    assert "--kui-login-card-width, var(--kui-auth-card-width, 440px)" in css_text


def test_login_hint_follows_password_source(tmp_path):
    env_cfg = UIConfig(auth="password", password="env-password-123", auth_path=str(tmp_path / "a" / "ui-auth.json"))
    app, _ = app_with(tmp_path / "a", config=env_cfg)
    with TestClient(app) as c:
        assert "UI_PASSWORD" in c.get("/ui/login").text
    stored_cfg = UIConfig(auth="password", auth_path=str(tmp_path / "b" / "ui-auth.json"))
    app2, rt2 = app_with(tmp_path / "b", config=stored_cfg)
    rt2.store.set_password("kirmizi-elma-42-dag", actor="t")
    with TestClient(app2) as c:
        page = c.get("/ui/login").text
        assert "/ui/reset" in page and "ilk kurulumda" not in page and "UI_PASSWORD ortam" not in page and "{{hint}}" not in page
    app3, _ = app_with(tmp_path / "c", config=UIConfig(auth="password", password="env-password-123",
                                                         auth_path=str(tmp_path / "c" / "ui-auth.json")),
                       login_hint="<b>Parolayı ekibinizden isteyin</b>")
    with TestClient(app3) as c:
        page = c.get("/ui/login").text
        assert "&lt;b&gt;Parolayı ekibinizden isteyin&lt;/b&gt;" in page


def test_no_access_details(tmp_path):
    app, _ = app_with(tmp_path, config=UIConfig(auth="komuta", auth_path=str(tmp_path / "ui-auth.json")))
    with TestClient(app) as c:
        page = c.get("/ui/").text
        assert '<details class="details">' in page and "ui_unauthorized" in page and "girişi açın" in page
    tpl = "<p>{{message}}</p>{{details}}"
    app2, _ = app_with(tmp_path / "b", config=UIConfig(auth="komuta", auth_path=str(tmp_path / "b" / "ui-auth.json")),
                       no_access_page=tpl)
    with TestClient(app2) as c:
        page = c.get("/ui/").text
        assert page.startswith("<p>") and "<details" in page
    assert details_html(None, None) == "" and "&lt;x&gt;" in details_html(["<x>"])


def test_assets_exported():
    assert ASSETS_DIR == assets_dir() and (ASSETS_DIR / "komuta-ui.css").is_file() and KIT_URL == "/ui/_kit"


def test_js_helpers_exist():
    js = (ASSETS / "komuta-ui.js").read_text()
    for name in ("copy: copyText", "showOnce: showOnce", "--kui-banner-offset", "kui-banners"):
        assert name in js
    assert "innerHTML" not in js
    qc = (ASSETS / "quick-connect.js").read_text()
    assert "function quickConnect(root, opts)" in qc and "setEnabled" in qc and "setToken" in qc
    css = (ASSETS / "komuta-ui.css").read_text()
    assert "top: var(--kui-banner-offset, 0px)" in css
