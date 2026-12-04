"""
1.1.8: macOS has /usr/bin/java even without Java. It was taken for Java, so the helper download skipped Java and
failed ("could not be downloaded") on Macs without Java. Now the stub only counts if macOS knows a real Java; else
the bundled Java is downloaded. Everything here is simulated in a temporary folder: the computer's own Java is
neither used nor changed.
"""

from __future__ import annotations

import sys

import pytest

from pdfaccessguru import external_tools, tool_installer

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the stub and the fake programs are shell scripts")


def _script(path, text: str):
    path.write_text("#!/bin/sh\n" + text)
    path.chmod(0o755)
    return path


@pytest.fixture
def mac(tmp_path, monkeypatch):
    """A pretend Mac: a java stub on the PATH and a java_home tool, both fake; an empty tools folder."""
    bin_folder = tmp_path / "bin"
    bin_folder.mkdir()
    stub = _script(bin_folder / "java", 'echo "The operation couldn\'t be completed. Unable to locate a Java Runtime." >&2\n'
                                        "exit 1\n")
    monkeypatch.setenv("PATH", str(bin_folder))
    monkeypatch.delenv("JAVA_HOME", raising=False)
    monkeypatch.setenv("PDFACCESSGURU_TOOLS_DIR", str(tmp_path / "tools"))
    monkeypatch.setattr(external_tools, "_is_mac", lambda: True)
    monkeypatch.setattr(external_tools, "MAC_JAVA_STUB", stub)
    monkeypatch.setattr(external_tools, "_MAC_JAVA_FOUND", {})

    def java_home(says_java: bool):
        text = ('echo "/Library/Java/JavaVirtualMachines/some.jdk/Contents/Home"\nexit 0\n' if says_java else
                'echo "The operation couldn\'t be completed. Unable to locate a Java Runtime." >&2\nexit 1\n')
        monkeypatch.setattr(external_tools, "MAC_JAVA_HOME_TOOL", _script(tmp_path / "java_home", text))
        monkeypatch.setattr(external_tools, "_MAC_JAVA_FOUND", {})

    return stub, java_home


def test_the_macos_stub_without_java_is_not_taken_for_java(mac):
    stub, java_home = mac
    java_home(says_java=False)
    assert external_tools.find_java() is None
    assert tool_installer.tools_missing()


def test_the_macos_stub_with_a_real_java_behind_it_is_used(mac):
    stub, java_home = mac
    java_home(says_java=True)
    assert external_tools.find_java() == stub


def test_the_helper_download_installs_java_when_only_the_stub_is_there(mac, monkeypatch):
    stub, java_home = mac
    java_home(says_java=False)
    installed = []
    monkeypatch.setattr(tool_installer, "install_java", lambda progress=print: installed.append("java") or stub)
    monkeypatch.setattr(tool_installer, "find_verapdf", lambda: stub)            # the rest is there
    monkeypatch.setattr(tool_installer, "find_fallback_fonts", lambda: stub)
    tool_installer.ensure_tools(progress=lambda text: None)
    assert installed == ["java"]


def test_other_systems_take_java_from_the_path_as_before(mac, monkeypatch):
    stub, java_home = mac
    java_home(says_java=False)
    monkeypatch.setattr(external_tools, "_is_mac", lambda: False)
    assert external_tools.find_java() == stub


def test_the_java_installed_by_pdfaccessguru_comes_first(mac):
    stub, java_home = mac
    java_home(says_java=False)
    target = external_tools.managed_java_home() / "bin"
    target.mkdir(parents=True)
    assert external_tools.find_java() is None
    _script(target / "java", "exit 0\n")
    assert external_tools.find_java() == target / "java"
