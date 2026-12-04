#!/bin/sh
# PDFAccessGuru installer for macOS and Linux.
#
# Copy only this one line (not this file), paste it into Terminal and press Enter:
#
#   curl -LsSf https://raw.githubusercontent.com/NadeenAhmad/PDFAccessGuru/main/code/PDFAccessGuru/installers/install.sh | sh
#
# What it does (nothing needs admin rights):
#   1. installs uv, a small program that installs Python tools (only if it is missing),
#   2. installs PDFAccessGuru with its own Python (you do not need Python yourself),
#   3. adds PDFAccessGuru to your Applications folder / app menu,
#   4. checks that PDFAccessGuru starts, and says which version is installed.
# It stops at the first step that does not work and says so. Run it again at any time to update.
# PDFACCESSGURU_SOURCE can point to another package source (e.g. a local wheel file) for testing.
set -u

say() { printf '%s\n' "$*"; }
install_line="curl -LsSf https://raw.githubusercontent.com/NadeenAhmad/PDFAccessGuru/main/code/PDFAccessGuru/installers/install.sh | sh"
fail() {
    say ""
    say "$1"
    if [ -n "${2:-}" ]; then say "$2"; fi
    say "To try again, copy this one line, paste it here and press Enter:"
    say "  $install_line"
    say "If it still does not work, please report it with a screenshot of this window:"
    say "  https://github.com/NadeenAhmad/PDFAccessGuru/issues"
    exit 1
}
source_spec="${PDFACCESSGURU_SOURCE:-pdfaccessguru}"

# As root (for example with sudo), PDFAccessGuru is installed for root, not for the person using
# this computer. Say so clearly, but do not stop.
admin_note=""
if [ "$(id -u)" = "0" ]; then
    admin_note="Please note: this runs as the administrator (root), for example with sudo. PDFAccessGuru is installed for root only. If it is for you, paste the line again in a normal Terminal window, without sudo."
    say ""
    say "$admin_note"
    say ""
fi

say "Installing PDFAccessGuru ..."

if command -v uv >/dev/null 2>&1; then
    uv_cmd="uv"
elif [ -x "$HOME/.local/bin/uv" ]; then
    uv_cmd="$HOME/.local/bin/uv"
else
    say "Step 1 of 4: installing uv (a small helper that installs Python tools) ..."
    curl -LsSf https://astral.sh/uv/install.sh | sh -s -- --quiet
    uv_cmd="$HOME/.local/bin/uv"
    [ -x "$uv_cmd" ] || fail "PDFAccessGuru was NOT installed: step 1 did not work (uv could not be installed)." \
        "Please check your internet connection."
fi

say "Step 2 of 4: installing PDFAccessGuru (this can take a few minutes the first time) ..."
# --no-build: only use ready-made packages, so no compiler is needed on any computer.
"$uv_cmd" tool install --upgrade --no-build --python 3.13 "$source_spec" ||
    fail "PDFAccessGuru was NOT installed: step 2 did not work (see the messages above)." \
        "Please check your internet connection."
"$uv_cmd" tool update-shell >/dev/null 2>&1 || true

tool_bin="$("$uv_cmd" tool dir --bin)" && [ -x "$tool_bin/pdfaccessguru" ] ||
    fail "PDFAccessGuru was NOT installed: the program was not found after step 2."

# The exact line that opens the app, in case the app menu does not show it yet.
if [ "$(uname)" = "Darwin" ]; then
    open_line="open \"${PDFACCESSGURU_SHORTCUT_DIR:-$HOME/Applications}/PDFAccessGuru.app\""
else
    open_line="\"$tool_bin/pdfaccessguru-app\""
fi

say "Step 3 of 4: adding PDFAccessGuru to your apps ..."
"$tool_bin/pdfaccessguru" shortcut ||
    fail "PDFAccessGuru could not be added to your apps (step 3). You can still open it with this line:
  $open_line"

say "Step 4 of 4: checking that PDFAccessGuru starts ..."
version="$("$tool_bin/pdfaccessguru" --version 2>/dev/null)"
case "$version" in
    "PDFAccessGuru "[0-9]*) ;;
    *) fail "PDFAccessGuru was installed, but it does not start (step 4)." ;;
esac

say ""
say "Done. $version is installed."
say "Open PDFAccessGuru from your apps (on a Mac: the Applications folder in your home folder)."
say "If it is not there yet, paste this line here and press Enter:"
say "  $open_line"
say "On the first start it downloads two free helper programs and some fonts (about 77 MB, once)."
if [ -n "$admin_note" ]; then
    say ""
    say "$admin_note"
fi
