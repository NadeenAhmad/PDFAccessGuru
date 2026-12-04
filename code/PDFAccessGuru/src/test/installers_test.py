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


# --- 1.1.8: the double-click installers, offered next to the one line ---------------------------------------------

CMD = INSTALLERS / "Install PDFAccessGuru.cmd"
COMMAND = INSTALLERS / "Install PDFAccessGuru.command"
README = INSTALLERS.parents[2] / "README.md"


def test_the_windows_double_click_file_runs_the_same_line_and_keeps_its_window_open():
    from pdfaccessguru.updates import INSTALL_LINE_WINDOWS

    data = CMD.read_bytes()
    assert data.isascii() and b"\r\n" in data and b"\n" not in data.replace(b"\r\n", b"")   # Windows line endings only
    lines = data.decode("ascii").split("\r\n")
    assert lines[0] == "@echo off"
    commands = [line for line in lines if line and not line.lower().startswith("rem")]
    assert INSTALL_LINE_WINDOWS in commands                    # exactly the line from the README, nothing else installs
    after = commands[commands.index(INSTALL_LINE_WINDOWS) + 1:]
    assert after[0] == 'set "result=%errorlevel%"'            # the installer's own result is kept ...
    assert "pause" in after and after[-1] == "exit /b %result%"   # ... the window waits for a key, then reports it
    assert all("|" not in line for line in lines if line.lower().startswith("rem"))
    assert not any(line.startswith(("if ", "(")) and line.count("(") != line.count(")") for line in commands)


@pytestmark_unix
def test_the_mac_double_click_file_runs_install_sh_and_waits_before_the_window_closes(tmp_path):
    from pdfaccessguru.updates import INSTALL_LINE_UNIX

    assert os.access(COMMAND, os.X_OK) and COMMAND.read_text(encoding="utf-8").startswith("#!/bin/sh\n")
    url = INSTALL_LINE_UNIX.split()[2]
    assert f'url="{url}"' in COMMAND.read_text(encoding="utf-8")
    fake = tmp_path / "fake"
    fake.mkdir()
    installer = '#!/bin/sh\necho "Done. PDFAccessGuru 9.9.9 is installed."\nexit 0\n'
    (fake / "curl").write_text(f'#!/bin/sh\n[ "$2" = "{url}" ] && [ "$3" = "-o" ] || exit 22\n'
                               f'cat > "$4" <<\'EOF\'\n{installer}EOF\n')
    (fake / "curl").chmod(0o755)
    env = {"PATH": f"{fake}:/usr/bin:/bin", "HOME": str(tmp_path), "TMPDIR": str(tmp_path)}
    result = subprocess.run(["/bin/sh", str(COMMAND)], env=env, input="\n", capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Done. PDFAccessGuru 9.9.9 is installed." in result.stdout
    assert result.stdout.rstrip().endswith("Press Return to close this window.")
    assert not list(tmp_path.glob("pdfaccessguru-install.*"))       # the downloaded installer is removed

    (fake / "curl").write_text("#!/bin/sh\nexit 6\n")                # no internet
    result = subprocess.run(["/bin/sh", str(COMMAND)], env=env, input="\n", capture_output=True, text=True, timeout=60)
    assert result.returncode == 1 and "could not be downloaded" in result.stdout
    assert "Press Return to close this window." in result.stdout


def test_the_release_files_keep_line_endings_and_the_permission_to_run(tmp_path):
    import importlib.util
    import zipfile

    spec = importlib.util.spec_from_file_location("make_double_click", INSTALLERS / "make_double_click.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    windows, mac = module.build(tmp_path)
    assert windows.name == "Install-PDFAccessGuru.cmd" and windows.read_bytes() == CMD.read_bytes()
    with zipfile.ZipFile(mac) as archive:
        [entry] = archive.infolist()
        assert entry.filename == "Install PDFAccessGuru.command"
        assert (entry.external_attr >> 16) & 0o777 == 0o755 and entry.create_system == 3
        assert archive.read(entry) == COMMAND.read_bytes()


def test_the_readme_offers_both_files_under_the_one_line_and_explains_the_warning_once():
    text = README.read_text(encoding="utf-8")
    base = "https://github.com/NadeenAhmad/PDFAccessGuru/releases/latest/download/"
    windows, mac = text.index(base + "Install-PDFAccessGuru.cmd"), text.index(base + "Install-PDFAccessGuru-Mac.zip")
    assert text.index("install.ps1 | iex") < windows < text.index("install.sh | sh") < mac     # each under its line
    assert "Windows protected your PC" in text and "**More info**, then **Run anyway**" in text
    assert "System Settings → Privacy & Security" in text and "**Open Anyway**" in text and "choose **Open**" in text
    assert text.count("Some work computers block such files; then use the line above.") == 2
