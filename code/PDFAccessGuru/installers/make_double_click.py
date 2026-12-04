"""
Builds the two double-click installers for a GitHub release (1.1.8). Both run the same one-line installer as the
README, so the newest version is always installed; they rarely need to change.

- Install-PDFAccessGuru.cmd: for Windows (Windows line endings).
- Install-PDFAccessGuru-Mac.zip: "Install PDFAccessGuru.command" for macOS, inside a .zip, because a downloaded .zip
  keeps the file's permission to run (a downloaded .command alone would not run).

GitHub turns spaces in release file names into dots, so the release files have dashes instead.

    python installers/make_double_click.py OUTPUT_FOLDER
"""

from __future__ import annotations

import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
WINDOWS = HERE / "Install PDFAccessGuru.cmd"
MAC = HERE / "Install PDFAccessGuru.command"
WINDOWS_ASSET = "Install-PDFAccessGuru.cmd"
MAC_ASSET = "Install-PDFAccessGuru-Mac.zip"


def build(folder: Path) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    text = WINDOWS.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    text.decode("ascii")                                   # Command Prompt reads it in the old Windows code page
    windows = folder / WINDOWS_ASSET
    windows.write_bytes(text)
    mac = folder / MAC_ASSET
    entry = zipfile.ZipInfo(MAC.name, date_time=(2026, 1, 1, 0, 0, 0))
    entry.create_system = 3                                # Unix, so the permissions below count
    entry.external_attr = (0o100755 << 16)                 # a normal file that may run
    entry.compress_type = zipfile.ZIP_DEFLATED
    with zipfile.ZipFile(mac, "w") as archive:
        archive.writestr(entry, MAC.read_bytes().replace(b"\r\n", b"\n"))
    return [windows, mac]


if __name__ == "__main__":
    for path in build(Path(sys.argv[1])):
        print(path)
