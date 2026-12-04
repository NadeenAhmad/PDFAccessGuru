import platform
from pathlib import Path

import pytest

from pdfaccessguru import shortcuts, updates


@pytest.mark.skipif(platform.system() == "Windows", reason="Windows shortcuts need PowerShell; tested in CI on Windows")
def test_shortcut_is_created_and_removed(tmp_path, monkeypatch):
    launcher = tmp_path / "bin" / "pdfaccessguru-app"
    launcher.parent.mkdir()
    launcher.write_text("#!/bin/sh\n")
    monkeypatch.setattr(shortcuts, "_app_launcher", lambda: launcher)
    monkeypatch.setenv("PDFACCESSGURU_SHORTCUT_DIR", str(tmp_path / "apps"))

    target = shortcuts.create_shortcut()
    assert target.exists()
    text = "".join(p.read_text(errors="ignore") for p in ([target] if target.is_file() else target.rglob("*")) if p.is_file())
    assert str(launcher) in text
    if platform.system() == "Darwin":                  # the icon is in the app and named in Info.plist
        assert (target / "Contents" / "Resources" / "PDFAccessGuru.icns").stat().st_size > 10_000
        assert "<key>CFBundleIconFile</key><string>PDFAccessGuru</string>" in text
    else:
        assert "Icon=" in text and (shortcuts.ICONS / "app-icon.png").is_file()
    shortcuts.create_shortcut()                        # writing it again (refresh) works too
    shortcuts.remove_shortcut()
    assert not target.exists()


def test_uv_install_is_updated_with_uv(tmp_path, monkeypatch):
    (tmp_path / "uv-receipt.toml").write_text("")
    monkeypatch.setattr(updates.sys, "prefix", str(tmp_path))
    monkeypatch.setattr(updates.shutil, "which", lambda name: f"/usr/local/bin/{name}" if name == "uv" else None)
    assert updates.update_command() == ["/usr/local/bin/uv", "tool", "upgrade", "--no-build", "--no-cache", "pdfaccessguru"]


@pytest.mark.skipif(platform.system() == "Windows", reason="Windows shortcuts need PowerShell; tested in CI on Windows")
def test_an_existing_shortcut_is_refreshed_once_per_version(tmp_path, monkeypatch):
    import json

    launcher = tmp_path / "bin" / "pdfaccessguru-app"
    launcher.parent.mkdir()
    launcher.write_text("#!/bin/sh\n")
    monkeypatch.setattr(shortcuts, "_app_launcher", lambda: launcher)
    monkeypatch.setenv("PDFACCESSGURU_SHORTCUT_DIR", str(tmp_path / "apps"))
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"tour_seen": True}))
    monkeypatch.setattr(updates, "settings_file", lambda: settings)
    made = []
    monkeypatch.setattr(shortcuts, "create_shortcut", lambda **options: made.append(options))
    shortcuts.refresh_after_update()
    assert made == []                                  # no shortcut yet: nothing is created
    shortcuts.shortcut_path().mkdir(parents=True)
    shortcuts.refresh_after_update()
    shortcuts.refresh_after_update()
    assert len(made) == 1                              # once for this version
    assert json.loads(settings.read_text())["tour_seen"] is True


def _windows(tmp_path, monkeypatch) -> list[dict]:
    """Pretend to be on Windows: the PowerShell call that writes the .lnk files is recorded and imitated."""
    launcher = tmp_path / "bin" / "pdfaccessguru-app.exe"
    launcher.parent.mkdir()
    launcher.write_text("")
    monkeypatch.setattr(shortcuts.platform, "system", lambda: "Windows")
    monkeypatch.setattr(shortcuts, "_app_launcher", lambda: launcher)
    monkeypatch.setenv("PDFACCESSGURU_SHORTCUT_DIR", str(tmp_path / "Start Menu"))
    calls = []

    def run(command, check, env):
        calls.append({"command": command, "env": env})
        for name in ("PAG_LNK", "PAG_DESKTOP_LNK"):
            if env[name]:
                Path(env[name]).write_text("shortcut")

    monkeypatch.setattr(shortcuts.subprocess, "run", run)
    return calls


def test_on_windows_the_installer_adds_a_desktop_icon_next_to_the_start_menu_entry(tmp_path, monkeypatch):
    calls = _windows(tmp_path, monkeypatch)
    start_menu = shortcuts.create_shortcut()
    desktop = shortcuts.desktop_shortcut_path()
    assert start_menu == tmp_path / "Start Menu" / "PDFAccessGuru.lnk" and start_menu.is_file()
    assert desktop == tmp_path / "Start Menu" / "Desktop" / "PDFAccessGuru.lnk" and desktop.is_file()
    script = calls[0]["command"][-1]
    assert "$env:PAG_LNK, $env:PAG_DESKTOP_LNK" in script and "if (-not $lnk) { continue }" in script
    assert calls[0]["env"]["PAG_TARGET"].endswith("pdfaccessguru-app.exe")
    shortcuts.remove_shortcut()                        # uninstall and "shortcut --remove" remove both
    assert not start_menu.exists() and not desktop.exists()


def test_an_update_refreshes_the_desktop_icon_only_if_it_is_still_there(tmp_path, monkeypatch):
    import json

    calls = _windows(tmp_path, monkeypatch)
    settings = tmp_path / "settings.json"
    monkeypatch.setattr(updates, "settings_file", lambda: settings)
    shortcuts.create_shortcut(desktop=False)           # an older version made only the Start menu entry
    shortcuts.refresh_after_update()
    assert calls[-1]["env"]["PAG_DESKTOP_LNK"] == ""   # a deleted desktop icon does not come back
    assert not shortcuts.desktop_shortcut_path().exists()
    shortcuts.create_shortcut()
    settings.write_text(json.dumps({"shortcut_version": "0.0.1"}))
    shortcuts.refresh_after_update()
    assert calls[-1]["env"]["PAG_DESKTOP_LNK"] == str(shortcuts.desktop_shortcut_path())


def test_the_shortcut_command_names_both_places_on_windows(tmp_path, monkeypatch, capsys):
    from pdfaccessguru import cli

    _windows(tmp_path, monkeypatch)
    assert cli._cmd_shortcut(cli.build_parser().parse_args(["shortcut"])) == 0
    out = capsys.readouterr().out
    assert "Shortcut created:" in out and "Desktop icon created:" in out and "Desktop" in out


def test_no_desktop_icon_on_mac_and_linux(monkeypatch):
    monkeypatch.setattr(shortcuts.platform, "system", lambda: "Darwin")
    assert shortcuts.desktop_shortcut_path() is None
