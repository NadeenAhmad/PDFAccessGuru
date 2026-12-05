"""
What assistive technologies get, step 3: per-file table and summary of what Firefox's PDF viewer (pdf.js) exposes.

    python evaluation/screen_reader_summary.py      (reads work/screen-reader/view.jsonl)

Writes results/screen-reader/files.csv (one row per file and version; counts only, no document text) and
results/screen-reader/summary.md.
"""

from __future__ import annotations

import csv
import json
import statistics

from paths import RESULTS, WORK

SOURCE = WORK / "screen-reader" / "view.jsonl"
OUT = RESULTS / "screen-reader"
NAMES = {"original": "Original", "acrobat": "Acrobat Pro", "opendataloader-pdf": "opendataloader-pdf",
         "pdfaccessguru-rules": "PDFAccessGuru without AI", "pdfaccessguru-gemma": "PDFAccessGuru with AI (Gemma 4 26B)",
         "pdfaccessguru-luna": "PDFAccessGuru with AI (GPT-6 Luna)"}
COLUMNS = ["set", "run_id", "version", "tagged_before", "pages", "pages_read", "text_characters", "text_reached",
           "decoration_characters", "structure", "headings", "heading_levels", "heading_level_skips", "figures",
           "figures_with_alt_text", "figures_with_generic_alt_text", "tables", "tables_with_header_cells", "lists",
           "links", "language", "title_set", "elements_with_language"]


def measures(files: list[dict]) -> dict:
    n = len(files)
    with_text = [f for f in files if f["chars"]]
    with_headings = [f for f in files if f["headings"]]
    figures = sum(f["figures"] for f in files)
    tables = sum(f["tables"] for f in files)
    share = lambda part, whole: part / whole if whole else 0.0
    return {
        "files": n,
        "without_text": n - len(with_text),
        "structure": share(sum(f["structured"] for f in with_text), len(with_text)),
        "text_reached": statistics.median(f["chars_reached"] / f["chars"] for f in with_text) if with_text else 0.0,
        "headings": share(len(with_headings), n),
        "headings_no_skip": share(sum(1 for f in with_headings if f["heading_skips"] == 0), len(with_headings)),
        "figures": figures,
        "alt_meaningful": share(sum(f["figures_alt"] - f["figures_generic_alt"] for f in files), figures),
        "alt_generic": share(sum(f["figures_generic_alt"] for f in files), figures),
        "alt_none": share(sum(f["figures"] - f["figures_alt"] for f in files), figures),
        "tables": tables,
        "tables_with_header_cells": share(sum(f["tables_with_th"] for f in files), tables),
        "lists": share(sum(1 for f in files if f["lists"]), n),
        "language": share(sum(1 for f in files if f["lang"]), n),
        "title": share(sum(1 for f in files if f["title"]), n),
    }


def main() -> None:
    rows = [json.loads(line) for line in open(SOURCE, encoding="utf-8") if line.strip()]
    failed = [r for r in rows if not r["ok"]]
    rows = [r for r in rows if r["ok"]]
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "files.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(COLUMNS)
        for r in sorted(rows, key=lambda r: (r["set"], r["run_id"], r["version"])):
            reached = f"{r['chars_reached'] / r['chars']:.4f}" if r["chars"] else ""
            writer.writerow([r["set"], r["run_id"], r["version"], r["tagged_before"], r["pages"], r["pages_read"],
                             r["chars"], reached, r["chars_artifact"], r["structured"], r["headings"],
                             " ".join(map(str, r["heading_levels"])), r["heading_skips"], r["figures"],
                             r["figures_alt"], r["figures_generic_alt"], r["tables"], r["tables_with_th"], r["lists"],
                             r["links"], r["lang"], bool(r["title"]), r["elements_lang"]])

    untagged = {r["run_id"] for r in rows if r["version"] == "original" and not r["tagged_before"]
                and r["set"] != "reference"}
    everything = {r["run_id"] for r in rows if r["version"] == "original"}
    pct = lambda x: f"{100 * x:.0f}%"
    lines = [
        "# What assistive technologies get",
        "",
        "Every original and every tool's output, read with pdf.js 4.10.38, the PDF viewer of Firefox, exactly as it builds",
        "the accessibility tree that screen readers use: the structure elements, their text, the alt text of figures,",
        "table header cells, and the document's language and title. Built by `evaluation/screen_reader_summary.py` from",
        "`screen-reader/screen_reader_view.mjs`; one row per file and version in `files.csv`.",
        "",
        "- *Without text*: files with no text the viewer can read (for example scanned pages).",
        "- *Structure*: files with text whose structure the viewer exposes. *Text reached*: median share of the text",
        "  (decoration left out) that belongs to a structure element.",
        "- *Headings*: files with at least one heading; *no level skipped*: of these, the files whose heading levels never",
        "  jump by more than one.",
        "- *Alt text* of all exposed figures: *meaningful* = neither empty nor generic (\"image 1\", \"Figure 6\", ...);",
        "  this is not a judgement of quality (see the expert judgement for that).",
        "- *Header cells*: exposed tables with at least one header cell. *Language*, *title*: files that have one.",
        "- Acrobat Pro ran only on the untagged files, and GPT-6 Luna only on the Kumar set (see *Files*).",
        "",
    ]
    if failed:
        lines += [f"{len(failed)} files could not be read and are left out.", ""]
    for title, ids in [("156 untagged files (Kumar and SafeDocs)", untagged), ("All 316 files", everything)]:
        lines += [f"## {title}", "",
                  "| Version | Files | Without text | Structure | Text reached | Headings | No level skipped | Figures | "
                  "Alt text: meaningful / generic / none | Tables | Header cells | Lists | Language | Title |",
                  "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for version in NAMES:
            files = [r for r in rows if r["version"] == version and r["run_id"] in ids]
            if not files:
                continue
            m = measures(files)
            lines.append(
                f"| {NAMES[version]} | {m['files']} | {m['without_text']} | {pct(m['structure'])} | {pct(m['text_reached'])} "
                f"| {pct(m['headings'])} | {pct(m['headings_no_skip'])} | {m['figures']:,} | {pct(m['alt_meaningful'])} / "
                f"{pct(m['alt_generic'])} / {pct(m['alt_none'])} | {m['tables']} | {pct(m['tables_with_header_cells'])} | "
                f"{pct(m['lists'])} | {pct(m['language'])} | {pct(m['title'])} |")
        lines.append("")
    (OUT / "summary.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
