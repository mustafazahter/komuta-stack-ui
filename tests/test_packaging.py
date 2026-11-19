"""stack-ui is separate from the kit: vendoring script, independence, kit stays panel-free."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT.parent / "stack-kit"


def test_sync_ui_vendors_package_and_keeps_custom_skills(tmp_path):
    subprocess.run([str(KIT / "scripts" / "sync-kit.sh"), str(tmp_path)], check=True, capture_output=True)
    custom = tmp_path / ".claude" / "skills" / "configure-access"
    custom.mkdir(parents=True)
    (custom / "SKILL.md").write_text("mine\n")
    r = subprocess.run([str(ROOT / "scripts" / "sync-ui.sh"), str(tmp_path), "--skills"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "stack_ui" / "assets" / "komuta-ui.css").exists()
    assert (tmp_path / "stack_ui" / "VENDORED.txt").exists()
    assert (custom / "SKILL.md").read_text() == "mine\n" and (custom / "SKILL.md.ui-new").exists()
    assert (tmp_path / ".claude" / "skills" / "add-ui-page" / "SKILL.md").exists()
    # the vendored pair works without any installed package
    code = ("import stack_ui, stack_kit; from stack_ui import mount_ui; "
            "assert stack_ui.__file__.startswith(%r); assert stack_kit.__file__.startswith(%r); print('ok')"
            % (str(tmp_path.resolve()), str(tmp_path.resolve())))
    out = subprocess.run([sys.executable, "-I", "-c", f"import sys; sys.path.insert(0, {str(tmp_path)!r}); {code}"],
                         capture_output=True, text=True)
    assert out.stdout.strip() == "ok", out.stderr
    # re-running sync-kit leaves stack_ui alone
    subprocess.run([str(KIT / "scripts" / "sync-kit.sh"), str(tmp_path)], check=True, capture_output=True)
    assert (tmp_path / "stack_ui" / "assets" / "komuta-ui.css").exists()


def test_stack_ui_depends_on_kit_not_reverse():
    for py in (KIT / "stack_kit").glob("*.py"):
        assert "stack_ui" not in py.read_text(), py.name
    assert not (KIT / "stack_kit" / "ui").exists()
    assert "komuta-stack-kit" in (ROOT / "pyproject.toml").read_text()
