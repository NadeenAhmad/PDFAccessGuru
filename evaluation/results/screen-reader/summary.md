# What assistive technologies get

Every original and every tool's output, read with pdf.js 4.10.38, the PDF viewer of Firefox, exactly as it builds
the accessibility tree that screen readers use: the structure elements, their text, the alt text of figures,
table header cells, and the document's language and title. Built by `evaluation/screen_reader_summary.py` from
`screen-reader/screen_reader_view.mjs`; one row per file and version in `files.csv`.

- *Without text*: files with no text the viewer can read (for example scanned pages).
- *Structure*: files with text whose structure the viewer exposes. *Text reached*: median share of the text
  (decoration left out) that belongs to a structure element.
- *Headings*: files with at least one heading; *no level skipped*: of these, the files whose heading levels never
  jump by more than one.
- *Alt text* of all exposed figures: *meaningful* = neither empty nor generic ("image 1", "Figure 6", ...);
  this is not a judgement of quality (see the expert judgement for that).
- *Header cells*: exposed tables with at least one header cell. *Language*, *title*: files that have one.
- Acrobat Pro ran only on the untagged files, and GPT-6 Luna only on the Kumar set (see *Files*).

## 156 untagged files (Kumar and SafeDocs)

| Version | Files | Without text | Structure | Text reached | Headings | No level skipped | Figures | Alt text: meaningful / generic / none | Tables | Header cells | Lists | Language | Title |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Original | 156 | 19 | 0% | 0% | 0% | 0% | 0 | 0% / 0% / 0% | 0 | 0% | 0% | 13% | 45% |
| Acrobat Pro | 156 | 20 | 97% | 100% | 65% | 57% | 1,513 | 1% / 1% / 98% | 225 | 67% | 22% | 13% | 44% |
| opendataloader-pdf | 152 | 20 | 99% | 100% | 79% | 98% | 2,312 | 0% / 100% / 0% | 146 | 98% | 50% | 13% | 44% |
| PDFAccessGuru without AI | 156 | 19 | 100% | 100% | 81% | 100% | 914 | 47% / 53% / 0% | 122 | 87% | 34% | 100% | 92% |
| PDFAccessGuru with AI (Gemma 4 26B) | 156 | 19 | 100% | 100% | 81% | 100% | 914 | 100% / 0% / 0% | 122 | 87% | 34% | 100% | 92% |
| PDFAccessGuru with AI (GPT-6 Luna) | 20 | 0 | 100% | 100% | 100% | 100% | 69 | 100% / 0% / 0% | 9 | 100% | 60% | 100% | 65% |

## All 316 files

| Version | Files | Without text | Structure | Text reached | Headings | No level skipped | Figures | Alt text: meaningful / generic / none | Tables | Header cells | Lists | Language | Title |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Original | 316 | 19 | 54% | 92% | 21% | 95% | 1,144 | 25% / 0% / 75% | 323 | 28% | 20% | 37% | 41% |
| Acrobat Pro | 156 | 20 | 97% | 100% | 65% | 57% | 1,513 | 1% / 1% / 98% | 225 | 67% | 22% | 13% | 44% |
| opendataloader-pdf | 312 | 20 | 100% | 100% | 86% | 97% | 5,400 | 0% / 100% / 0% | 266 | 98% | 62% | 37% | 40% |
| PDFAccessGuru without AI | 316 | 19 | 100% | 100% | 62% | 100% | 2,084 | 50% / 50% / 1% | 447 | 44% | 38% | 100% | 93% |
| PDFAccessGuru with AI (Gemma 4 26B) | 316 | 19 | 100% | 100% | 62% | 100% | 2,084 | 99% / 0% / 1% | 447 | 44% | 38% | 100% | 93% |
| PDFAccessGuru with AI (GPT-6 Luna) | 107 | 0 | 100% | 100% | 54% | 100% | 290 | 94% / 1% / 4% | 50 | 64% | 35% | 100% | 87% |
