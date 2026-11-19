import os

import pytest

TOKEN = "test-token-0123456789abcdef"


@pytest.fixture(autouse=True)
def clean_env(monkeypatch, tmp_path):
    for var in list(os.environ):
        if var.startswith(("UI_", "BRIDGE_", "WEBHOOKS_OUT", "MCP_", "HOOKS_")) or var in (
            "HOOK_SECRET", "DATA_DIR", "PLUGINS_DIR", "TELEGRAM_BOT_TOKEN", "ALLOWED_CHAT_IDS",
        ):
            monkeypatch.delenv(var, raising=False)
    # every test gets its own DATA_DIR so ui-auth.json / bridge-gate.json never leak between tests
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))


@pytest.fixture
def anyio_backend():
    return "asyncio"
