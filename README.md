<p align="center">
  <img src="code/PDFAccessGuru/src/pdfaccessguru/webapp/static/logo.svg" alt="PDFAccessGuru" width="460">
</p>

<p align="center"><strong>Make PDF files accessible to everyone, including people with disabilities.<br>
Free, on your own computer, in a few minutes.</strong></p>

<p align="center">
  <a href="https://pypi.org/project/pdfaccessguru/"><img src="https://img.shields.io/pypi/v/pdfaccessguru?label=PyPI&color=00594f" alt="PyPI version"></a>
  <img src="https://img.shields.io/badge/python-3.12%20%7C%203.13-0b2a5b" alt="Python 3.12 and 3.13">
  <img src="https://img.shields.io/badge/Windows%20%7C%20macOS%20%7C%20Linux-supported-0b2a5b" alt="Runs on Windows, macOS and Linux">
  <img src="https://img.shields.io/badge/your%20files-stay%20on%20your%20computer-00594f" alt="Your files stay on your computer">
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-AGPL--3.0-0b2a5b" alt="Licence: AGPL-3.0"></a>
</p>

<p align="center">
  <a href="#install"><strong>Install</strong></a> ·
  <a href="#demo">Demo</a> ·
  <a href="#what-it-does">What it does</a> ·
  <a href="#evaluation">Evaluation</a> ·
  <a href="#questions">Questions</a>
</p>

<p align="center">
  <a href="docs/media/demo-short.mp4?raw=true">
    <picture>
      <source media="(prefers-reduced-motion: reduce)" srcset="docs/media/demo-poster.png">
      <img src="docs/media/demo-preview.gif" width="800" alt="Animated preview, 18 seconds, no sound: a PDF file is chosen; done, it passes the automatic check with 155 problems fixed; the picture description the AI wrote is reviewed and corrected; the corrections appear in the report; the reading order as screen readers present it.">
    </picture>
  </a>
  <br>
  <strong>Download and watch the demo:</strong>
  <a href="docs/media/demo-short.mp4?raw=true">short, 1 minute (MP4, 1.8 MB)</a> ·
  <a href="docs/media/demo-full.mp4?raw=true">full, 2½ minutes, with the guided tour (MP4, 3.9 MB)</a>
</p>

## Why

**Most PDFs shut people out.** In a random sample of 1,000 PDF files from the web (the SafeDocs collection),
627 had no tags at all. Without tags, a screen reader cannot tell a heading from a footnote, reads a table
as a jumble of words, and skips pictures. Fixing this by hand takes hours, often in paid software.

PDFAccessGuru does most of the work for you. For example, a lecture handout from the demo:

| | Before | After |
|---|---|---|
| Problems found by the PDF/UA check (veraPDF) | 155 | 0 |
| Headings, lists, tables and reading order | not marked | tagged |
| Picture and link descriptions | missing | written, ready for you to review |
| Title and language | missing | set |

- **It fixes, not only checks.** Many tools list the problems. PDFAccessGuru repairs them, then checks the result against PDF/UA, the international standard for accessible PDF.
- **Private.** Everything runs on your computer. Even the AI can run on your computer; only if you choose an online AI does anything leave it.
- **Safe.** Your original file is never changed. Every fix is checked and undone if it would make the file worse or change how a page looks.
- **You stay in control.** Review and correct everything the tool decided on its own, and get a report in plain words, in the language of the PDF.
- **Fit for official templates.** Colors stay exactly as they are, unless you switch on the contrast fix.
- **Accessible itself.** Works with a keyboard and with screen readers, in light and dark mode, and starts with a short guided tour.

## Demo

The videos have captions and no sound. Download and watch:
[short demo, 1 minute (MP4, 1.8 MB)](docs/media/demo-short.mp4?raw=true) ·
[full demo, 2½ minutes, with the guided tour (MP4, 3.9 MB)](docs/media/demo-full.mp4?raw=true).

| | |
|---|---|
| ![The start page: choose PDF files, then choose who writes the descriptions](docs/media/start.png) | ![The result: passes the automatic check, 155 problems fixed, 0 still open, downloads](docs/media/result.png) |
| **Start:** choose your files and options. | **Result:** what was fixed, and the downloads. |
| ![The review page: the picture with its caption, and the description the AI wrote for it, ready to correct](docs/media/check.png) | ![The reading order: the document's headings, paragraphs, lists and picture descriptions in order](docs/media/preview.png) |
| **Review and correct** what the tool wrote. | **Reading order**, as screen readers present it. |

<p align="center"><img src="docs/media/descriptions.png" width="560" alt="Box 2 of the start page: who writes the descriptions (an AI on your computer, simple rules, or an online AI) and how detailed picture descriptions should be (Brief, Standard, or Detailed; Standard is chosen)."><br><strong>Descriptions:</strong> who writes them, and how detailed they are.</p>

## Install

You need about 5 minutes and an internet connection. You do not need admin rights or Python.

**Windows:** open "Command Prompt" or "Windows PowerShell" from the Start menu (the normal way, not with "Run as administrator"). Copy only this one line (not the file it points to), paste it and press Enter. The same line works in both:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/NadeenAhmad/PDFAccessGuru/main/code/PDFAccessGuru/installers/install.ps1 | iex"
```

**Or: download and double-click.** Download [Install-PDFAccessGuru.cmd](https://github.com/NadeenAhmad/PDFAccessGuru/releases/latest/download/Install-PDFAccessGuru.cmd) and double-click it. It runs the same line in a window that stays open until you press a key. If your browser asks whether to keep the file, choose **Keep**. The file is not signed (signing costs money), so the first time Windows says "Windows protected your PC": select **More info**, then **Run anyway** (if it asks "Do you want to run this file?" instead, select **Run**). Some work computers block such files; then use the line above.

**Mac or Linux:** open "Terminal". Copy only this one line, paste it and press Enter:

```sh
curl -LsSf https://raw.githubusercontent.com/NadeenAhmad/PDFAccessGuru/main/code/PDFAccessGuru/installers/install.sh | sh
```

**Or, on a Mac: download and double-click.** Download [Install-PDFAccessGuru-Mac.zip](https://github.com/NadeenAhmad/PDFAccessGuru/releases/latest/download/Install-PDFAccessGuru-Mac.zip), open it, and double-click **Install PDFAccessGuru.command**. It runs the same line in a Terminal window that stays open until you press Return. The file is not signed (signing costs money), so the first time macOS says it cannot check the file: right-click the file and choose **Open**, or open **System Settings → Privacy & Security** and select **Open Anyway**. Some work computers block such files; then use the line above.

When it says "PDFAccessGuru … is installed", open **PDFAccessGuru** from the desktop or the Start menu (Windows), the Applications folder in your home folder (Mac), or your app menu (Linux).
If Windows does not find it yet (its search can take a few minutes), paste the line the installer shows at the end.
The first time, it asks you to download two free helper programs and a few free fonts (about 77 MB). This happens only once.

## Use

1. Open PDFAccessGuru. It opens in your web browser, but runs only on your computer. The first time, a short guided tour shows the steps; you can skip it and reopen it at any time by selecting **Guided tour** at the top.
2. Choose one or more PDF files.
3. Choose the options. Every option has a short explanation:
   - **Who writes the descriptions:** an AI on your computer or simple rules (nothing leaves your computer), or an online AI like ChatGPT. You can choose the model and paste your API key here.
   - **How detailed picture descriptions are:** Brief (one sentence for every picture), Standard (short for simple pictures, fuller for charts and diagrams; the default), or Detailed (more values and parts). This applies when an AI writes them.
   - **Colors:** text that is too close in color to its background, such as light gray on white, is hard to read for people with low vision or color blindness. "Improve color contrast" darkens such text (or lightens it on a dark background) just enough to meet WCAG AA; the color itself stays. It is off by default because many templates, including official ones, must keep their colors. Text with too little contrast is listed in the report either way.
   - **Report:** You always get a report on the changes. You can add a review list of everything the tool decided on its own.
4. Click **Make the PDF accessible**.
5. Download the new PDF and the report. For several files, everything comes in a single ZIP file.
6. Optional: **review and correct** the text the tool wrote, see what it hid as decoration, and look at the **reading order**. Your corrections go into the new PDF and into the report.

The report says in plain words what was fixed and what you still need to do. It is written in the
language of the PDF: English and German are built in; other languages are translated by the AI.
The app works with a keyboard and screen readers, in both light and dark modes.

In a terminal:

```sh
pdfaccessguru fix your-file.pdf                  # writes your-file_accessible.pdf and a report next to it
pdfaccessguru fix a.pdf b.pdf                    # several files; a folder name fixes every PDF in it
pdfaccessguru fix your-file.pdf --fix-contrast   # also improve color contrast (changes text colors)
pdfaccessguru fix your-file.pdf --descriptions brief   # shorter picture descriptions (or: standard, detailed)
pdfaccessguru check your-file.pdf                # only checks, changes nothing
```

## What it does

- **Tags:** files without tags get them (headings with their levels, paragraphs, lists, tables, captions, pictures and charts, formulas, links, reading order); in files with tags for only part of their content, the rest is tagged too. Headers, footers, and page numbers become decoration.
- **Descriptions:** pictures, formulas, links, and form fields get a description. With an AI, it says what a picture means, not how it looks (for a chart: its main message, then the key values), spells out abbreviations that the document defines, and keeps to the level of detail you chose. Without an AI, it uses the caption or the text in the picture.
- **Language and title:** The document language (also for passages in another language) and a title.
- **Fonts and characters:** Missing fonts are embedded; characters get their text values.
- **Structure repairs:** Lists, tables, headings, table of contents, links, comments, and form fields.
- **Meaning:** It lists what a person should look at, such as link text like "click here", very long picture descriptions, or bullet lines that are not marked as a list.
- **Colour contrast:** Always measured; changed only if you switch it on.
- **Protected files:** With the owner password, it allows screen readers to read the file and keeps the protection.

Every change is checked: if a fix would make the file worse or change how a page looks, it is undone (only the color change you switch on changes colors).
Some things only a person can judge, such as whether a picture description is right; the report lists them.
See [known limits](docs/known-limits.md).

## Optional: texts written by an AI

Without an AI, PDFAccessGuru uses simple rules, and the report says so. With an AI, these texts are usually better:

- **On your own computer (free, private):** install [Ollama](https://ollama.com), then run `ollama pull gemma4:e4b`. PDFAccessGuru finds it by itself; if you have several models, choose one in the app. Nothing leaves your computer.
- **An online AI like ChatGPT:** get an API key from OpenAI or OpenRouter (Claude, Gemini, and others). In the app, choose **An online AI like ChatGPT**, paste the API key and select **Save API key**. You can also choose the model there. Pictures and text from your file are then sent to that company. Your API key stays in the settings file on your computer: PDFAccessGuru sends it only to that company and never puts it into the PDF or the report.

In the app, only the online AI sends anything over the internet, and it is never chosen for you. In a terminal, `pdfaccessguru fix --local-only FILE` makes sure nothing is sent.

## Questions

**Is it free?** Yes. It is open-source, and the AI on your computer (Ollama) is free, too.

**Are my files uploaded?** No. PDFAccessGuru runs on your computer; the web browser only shows its pages.
Only if you choose an online AI are pictures and text from your file sent to that AI company.

**Is my PDF then fully accessible?** Often it passes the automatic check, but no tool can judge everything:
A person should review the descriptions and the reading order. The app shows you what to review, and the
report lists it.

**Does it change how my pages look?** No. Pages look the same as before. Only the contrast fix, which you
switch on yourself, changes text colors.

**Does it work with scanned PDFs?** A scanned page is only a picture of text. Run text recognition (OCR) first,
for example with the free [OCRmyPDF](https://ocrmypdf.readthedocs.io), then use PDFAccessGuru.

**Which languages?** Any language in the PDF. The report is written in the language of the PDF: English and
German are built in; other languages are translated by the AI.

## 📬 Contact

For inquiries, feel free to contact:
[nadeen.fathallah@ki.uni-stuttgart.de](mailto:nadeen.fathallah@ki.uni-stuttgart.de).

## Updates

When a new version exists, the app shows "A new version of PDFAccessGuru is available". Click **Update now**. In a terminal: `pdfaccessguru update`.
If the update does not work, run the install line from [Install](#install) again: it installs the newest version and keeps your settings.

## Remove

Run `pdfaccessguru uninstall` in a terminal. Your PDF files and reports are not touched.

## Help and feedback

Run `pdfaccessguru doctor` to see whether everything is installed correctly.
Found a problem or have an idea? [Open an issue](https://github.com/NadeenAhmad/PDFAccessGuru/issues).
Questions and inquiries: [nadeen.fathallah@ki.uni-stuttgart.de](mailto:nadeen.fathallah@ki.uni-stuttgart.de)

## Evaluation

PDFAccessGuru 1.1.0 was tested on 316 public PDF files: the Kumar et al. accessibility benchmark (ASSETS '25), 200
web PDFs from SafeDocs, and the PDF/UA Reference Suite. It was compared with Acrobat Pro, opendataloader-pdf and
PAVE 2.0. The scripts, the lists of test files, all results and the logs are in [`evaluation/`](evaluation), with a
guide to repeating every step.

## For developers

The code is in [`code/PDFAccessGuru`](code/PDFAccessGuru). See its [README](code/PDFAccessGuru/README.md) for setup and tests.

## Contributors and license

PDFAccessGuru was first built at the University of Stuttgart by [Aran Moradi](mailto:armoradi05@gmail.com), Babett Ludwig, Brian Karle,
Florian Walcher, [Marwa Ayache](mailto:marwa.ayache9@gmail.com), Riard Qupevaj, [Robin Hart](mailto:st192860@stud.uni-stuttgart.de) and [Siju Li](mailto:siju.run@gmail.com) (see [CONTRIBUTORS](CONTRIBUTORS.md)).

Licensed under the [GNU Affero General Public License v3.0](LICENSE).
The app uses the font [Atkinson Hyperlegible](https://www.brailleinstitute.org/freefont/) by the Braille Institute of
America (SIL Open Font License 1.1) and checks files with [veraPDF](https://verapdf.org).

---

<p align="center">If PDFAccessGuru saves you time, please <strong>star this repository</strong>: it helps others find it.<br>
Found a problem or have an idea? <a href="https://github.com/NadeenAhmad/PDFAccessGuru/issues">Open an issue</a>.
Questions and inquiries: <a href="mailto:nadeen.fathallah@ki.uni-stuttgart.de">nadeen.fathallah@ki.uni-stuttgart.de</a></p>
