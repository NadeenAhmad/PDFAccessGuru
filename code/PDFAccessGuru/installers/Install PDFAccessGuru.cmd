@echo off
rem PDFAccessGuru installer for Windows: download this file and double-click it.
rem
rem It runs the same one-line installer as the README (install.ps1 from GitHub) in this window:
rem it installs uv and PDFAccessGuru for your account (no admin rights needed), adds PDFAccessGuru
rem to the Start menu and the desktop, and checks that it starts. The window stays open until you
rem press a key, so you can read every step.
rem
rem The file is not signed (signing costs money), so Windows asks once before it runs it:
rem "Windows protected your PC" - select "More info", then "Run anyway".
rem Some work computers block such files. Then copy the one line from the README instead:
rem   https://github.com/NadeenAhmad/PDFAccessGuru#install
rem Keep this file ASCII only, with Windows line endings.
title Installing PDFAccessGuru
echo Installing PDFAccessGuru. This window shows each step and stays open until you press a key.
echo.
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/NadeenAhmad/PDFAccessGuru/main/code/PDFAccessGuru/installers/install.ps1 | iex"
set "result=%errorlevel%"
echo.
if not "%result%"=="0" echo PDFAccessGuru was not installed completely. The messages above say which step did not work.
if not "%result%"=="0" echo You can also install it with the line on https://github.com/NadeenAhmad/PDFAccessGuru#install
echo.
pause
exit /b %result%
