# Installing PDFAccessGuru before the session

This takes about 5 minutes. You need an internet connection. You do not need administrator rights or Python.

## 1. Install

**Windows:** open "Windows PowerShell" from the Start menu, paste this line and press Enter:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/NadeenAhmad/PDFAccessGuru/main/code/PDFAccessGuru/installers/install.ps1 | iex"
```

**Mac:** open "Terminal" (in Applications → Utilities), paste this line and press Enter:

```sh
curl -LsSf https://raw.githubusercontent.com/NadeenAhmad/PDFAccessGuru/main/code/PDFAccessGuru/installers/install.sh | sh
```

## 2. Open it once

When the installer says "Done", open **PDFAccessGuru** from the Start menu (Windows) or from the Applications folder
in your home folder (Mac). It opens in your web browser, but runs only on your computer; your files are not uploaded.

The first time, it asks to download two free helper programs and a few free fonts (about 77 MB). Please let it
finish. A short guided tour then shows the steps (1–2 minutes); please go through it, then close the browser tab.
**Please do not try the tool on a PDF yet**: we would like to see how you use it for the first time during the
session.

## 3. Prepare one or two of your own PDF files

Choose one or two PDF files that you created yourself, for example a report, handout or slides. Choose files you
are allowed to show us on screen. If the file contains pictures, the tool can write descriptions for them with an
AI. We will talk about the options at the start of the session, so you can decide then whether an online AI may see
your file.

## Optional: AI on your own computer

If you would like picture descriptions written by an AI that runs only on your computer, install
[Ollama](https://ollama.com) and then run `ollama pull gemma4:e4b` in Terminal or PowerShell (6.6 GB download).
This is not required; we can also provide access to an online AI for the session.

## Problems?

Write to [your email]. We can also install it together at the start of the session.
