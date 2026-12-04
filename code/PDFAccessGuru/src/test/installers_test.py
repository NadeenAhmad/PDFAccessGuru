"""1.1.7: the installers stop at the first step that does not work, check that PDFAccessGuru starts, say which
version is installed, print the line that opens the app, and warn when they run as administrator."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

INSTALLERS = Path(__file__).resolve().parents[2] / "installers"


def _fake_uv(tmp_path: Path, uv_fails: bool = False, version_fails: bool = False, shortcut_fails: bool = False,
             root: bool = False) -> dict:
    """A fake uv that 'installs' a fake pdfaccessguru, so install.sh runs without the internet."""
    tools = tmp_path / "fake"
    tools.mkdir()
    tool_bin = tmp_path / "home" / ".local" / "bin"
    pdfaccessguru = (
        "#!/bin/sh\n"
        f'if [ "$1" = "--version" ]; then {"exit 3" if version_fails else "echo PDFAccessGuru 9.9.9"}; exit 0; fi\n'
        f'if [ "$1" = "shortcut" ]; then {"exit 2" if shortcut_fails else "echo Shortcut created: somewhere"}; fi\n'
    )
    uv = (
        "#!/bin/sh\n"
        'case "$1 $2" in\n'
        f'  "tool install") {"echo uv: could not install >&2; exit 2" if uv_fails else ""}\n'
        f'     mkdir -p "{tool_bin}"; cat > "{tool_bin}/pdfaccessguru" <<\'EOF\'\n{pdfaccessguru}EOF\n'
        f'     chmod +x "{tool_bin}/pdfaccessguru"; echo "$@" > "{tmp_path}/uv-args";;\n'
        '  "tool update-shell") ;;\n'
        f'  "tool dir") echo "{tool_bin}";;\n'
        "esac\n"
    )
    (tools / "uv").write_text(uv)
    (tools / "uv").chmod(0o755)
    if root:
        (tools / "id").write_text("#!/bin/sh\necho 0\n")
        (tools / "id").chmod(0o755)
    (tmp_path / "home").mkdir(exist_ok=True)
    return {"PATH": f"{tools}:/usr/bin:/bin", "HOME": str(tmp_path / "home"),
            "PDFACCESSGURU_SHORTCUT_DIR": str(tmp_path / "apps")}


def _run(env: dict) -> subprocess.CompletedProcess:
    return subprocess.run(["/bin/sh", str(INSTALLERS / "install.sh")], env=env, capture_output=True, text=True,
                          timeout=60)


pytestmark_unix = pytest.mark.skipif(sys.platform == "win32", reason="install.sh is for macOS and Linux")


@pytestmark_unix
def test_install_sh_says_which_version_is_installed_and_how_to_open_it(tmp_path):
    result = _run(_fake_uv(tmp_path))
    assert result.returncode == 0, result.stdout + result.stderr
    out = result.stdout
    assert "Step 2 of 4" in out and "Step 3 of 4" in out and "Step 4 of 4" in out
    assert "Done. PDFAccessGuru 9.9.9 is installed." in out
    open_line = out.split("paste this line here and press Enter:\n", 1)[1].splitlines()[0].strip()
    if sys.platform == "darwin":
        assert open_line == f'open "{tmp_path / "apps"}/PDFAccessGuru.app"'
    else:
        assert open_line == f'"{tmp_path / "home" / ".local" / "bin"}/pdfaccessguru-app"'
    assert "administrator" not in out
    assert (tmp_path / "uv-args").read_text().split() == ["tool", "install", "--upgrade", "--no-build", "--python",
                                                          "3.13", "pdfaccessguru"]


@pytestmark_unix
@pytest.mark.parametrize("problem, message", [
    ({"uv_fails": True}, "PDFAccessGuru was NOT installed: step 2 did not work"),
    ({"shortcut_fails": True}, "could not be added to your apps (step 3). You can still open it with this line:"),
    ({"version_fails": True}, "PDFAccessGuru was installed, but it does not start (step 4)."),
])
def test_install_sh_stops_at_the_first_step_that_does_not_work(tmp_path, problem, message):
    result = _run(_fake_uv(tmp_path, **problem))
    assert result.returncode == 1
    assert message in result.stdout and "Done." not in result.stdout
    assert "To try again, copy this one line" in result.stdout and "install.sh | sh" in result.stdout
    if problem.get("uv_fails"):
        assert "Step 3 of 4" not in result.stdout                 # nothing after the step that failed


@pytestmark_unix
def test_install_sh_warns_as_root_but_does_not_stop(tmp_path):
    result = _run(_fake_uv(tmp_path, root=True))
    assert result.returncode == 0
    assert result.stdout.count("PDFAccessGuru is installed for root only") == 2      # at the start and at the end
    assert "Done. PDFAccessGuru 9.9.9 is installed." in result.stdout


# --- install.ps1: there is no Windows machine for the tests, so its rules are checked in the text ---------------

PS1 = (INSTALLERS / "install.ps1").read_text(encoding="utf-8")


def test_install_ps1_is_plain_ascii_and_has_balanced_brackets():
    assert PS1.isascii()                       # Windows PowerShell 5.1 reads files without a BOM as ANSI
    code = re.sub(r"#.*", "", re.sub(r"'[^']*'", "''", PS1))
    code = re.sub(r'"(?:`.|[^"`])*"', '""', code)
    for opening, closing in ("{}", "()", "[]"):
        assert code.count(opening) == code.count(closing), opening


def test_install_ps1_checks_every_program_it_runs():
    lines = [line.strip() for line in PS1.splitlines() if not line.strip().startswith("#")]
    native = [index for index, line in enumerate(lines)
              if re.search(r"& \$(uv|exe) |powershell -ExecutionPolicy", line)
              and "update-shell" not in line and not line.startswith("$installLine")]
    assert len(native) == 5                    # uv installer, uv tool install, uv tool dir, shortcut, --version
    for index in native:
        following = " ".join(lines[index:index + 6])
        assert "$LASTEXITCODE -ne 0" in following, lines[index]
    assert PS1.count("$global:LASTEXITCODE = 1") == 5          # a program that cannot start counts as failed
    assert "exit 1" in PS1 and PS1.count("Stop-Install ") == 5          # one per step that can fail


def test_install_ps1_says_which_version_is_installed_and_how_to_open_it():
    assert "& $exe --version" in PS1 and "-notmatch '^PDFAccessGuru \\d'" in PS1
    assert 'Write-Host "Done. $version is installed."' in PS1
    assert 'Join-Path $toolBin "pdfaccessguru-app.exe"' in PS1 and 'Write-Host "  $openLine"' in PS1
    assert "if ($parent -eq \"cmd\")" in PS1                   # quotes for Command Prompt or PowerShell
    assert "Start menu and the desktop" in PS1


def test_install_ps1_warns_as_administrator_but_does_not_stop():
    assert "[Security.Principal.WindowsBuiltInRole]::Administrator" in PS1
    assert "Win32_ComputerSystem" in PS1 and "PDFAccessGuru is installed for this account only." in PS1
    warning = PS1.index("$adminNote =")
    assert "exit" not in PS1[warning:PS1.index('Write-Host "Installing PDFAccessGuru ..."')]
    assert PS1.count("Write-Host $adminNote -ForegroundColor Yellow") == 2        # at the start and at the end


def test_both_installers_say_copy_only_this_one_line():
    assert "Copy only this one line (not this file)" in PS1 and "Command Prompt or PowerShell" in PS1
    assert "Copy only this one line (not this file)" in (INSTALLERS / "install.sh").read_text(encoding="utf-8")


def test_the_update_line_in_the_app_is_the_line_in_the_installer():
    from pdfaccessguru.updates import INSTALL_LINE_UNIX, INSTALL_LINE_WINDOWS

    assert INSTALL_LINE_WINDOWS in PS1
    assert INSTALL_LINE_UNIX in (INSTALLERS / "install.sh").read_text(encoding="utf-8")
    assert os.access(INSTALLERS / "install.sh", os.R_OK)
