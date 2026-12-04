#!/bin/sh
# PDFAccessGuru installer for macOS: download the .zip, open it and double-click this file.
#
# It runs the same one-line installer as the README (install.sh from GitHub) in this Terminal window:
# it installs uv and PDFAccessGuru for you (no admin rights needed), adds PDFAccessGuru to the
# Applications folder in your home folder, and checks that it starts. The window stays open until you
# press Return, so you can read every step.
#
# The file is not signed (signing costs money), so macOS asks once before it opens it: right-click the
# file and choose Open, or open System Settings > Privacy & Security and select Open Anyway.
# Some work computers block such files. Then use the one line from the README instead:
#   curl -LsSf https://raw.githubusercontent.com/NadeenAhmad/PDFAccessGuru/main/code/PDFAccessGuru/installers/install.sh | sh
# It comes in a .zip because a .zip keeps its permission to run.
url="https://raw.githubusercontent.com/NadeenAhmad/PDFAccessGuru/main/code/PDFAccessGuru/installers/install.sh"
cd "$HOME" 2>/dev/null || cd /
printf '%s\n\n' "Installing PDFAccessGuru. This window shows each step and stays open until you press Return."
installer="$(mktemp "${TMPDIR:-/tmp}/pdfaccessguru-install.XXXXXX")" || installer=""
if [ -n "$installer" ] && curl -LsSf "$url" -o "$installer"; then
    /bin/sh "$installer"
    result=$?
else
    printf '%s\n' "The installer could not be downloaded. Please check your internet connection and try again."
    result=1
fi
if [ -n "$installer" ]; then rm -f "$installer"; fi
if [ "$result" -ne 0 ]; then
    printf '\n%s\n%s\n' "PDFAccessGuru was not installed completely. The messages above say which step did not work." \
        "You can also install it with the line on https://github.com/NadeenAhmad/PDFAccessGuru#install"
fi
printf '\n%s' "Press Return to close this window. "
read -r answer || true
exit "$result"
