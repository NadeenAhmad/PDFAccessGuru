"""
The results of the iTagPDF comparison, from results/itagpdf/runs/ (run 1 of each tool; run 2 = PDFAccessGuru again).

    python evaluation/itagpdf/make_table.py

Writes results/itagpdf/summary.md and results/itagpdf/files.csv.
"""

from __future__ import annotations

import csv
import json
import statistics
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / "results" / "itagpdf"
TOOLS = (("ours", "ours", "PDFAccessGuru"), ("itag", "itagpdf", "iTagPDF"))
KINDS = (("class", "Abstract, CCS Concepts, Keywords, Acknowledgments, References"), ("section", "Sections (1, 2, ...)"),
         ("subsection", "Subsections (1.1, ...)"), ("subsubsection", "Sub-sub-sections (1.1.1, ...)"),
         ("paragraph", "\\paragraph headings (unnumbered, run into the text)"))
SAME = ("headings_found", "wrong_headings", "misplaced_headings", "heading_levels_right", "pdfua_problems",
        "figure_tags", "table_tags", "th_cells", "text_reachable")


def frac(value: str) -> tuple[int, int]:
    a, b = value.split("/")
    return int(a), int(b)


def pct(a: int, b: int) -> str:
    return f"{a / b:.0%}" if b else "–"


def main() -> int:
    papers: dict = {}
    for folder in sorted((RESULTS / "runs").glob("*-r[12]")):
        paper, run = folder.name.rsplit("-r", 1)
        runs = {x["tool"]: x for x in json.loads((folder / "runs.json").read_text(encoding="utf-8"))}
        papers.setdefault(paper, {})[run] = (json.loads((folder / "scores.json").read_text(encoding="utf-8")), runs)
    done = [p for p, rr in papers.items() if rr["1"][0].get("ours") and rr["1"][0].get("itag")]
    stats = {}
    for key, tool, _ in TOOLS:
        s = dict(found=0, src=0, wrong=0, mis=0, lv=0, lvn=0, ua=[], zero=0, reach=[], sec=[], cost=[], fig=0,
                 alt=0, figsrc=0, tab=0, tabsrc=0, same=0, kinds={})
        for p in done:
            x, runs = papers[p]["1"][0][key], papers[p]["1"][1][tool]
            second = papers[p].get("2", ({}, {}))[0].get(key)
            s["same"] += second is not None and all(x[k] == second[k] for k in SAME)
            s["found"] += x["headings_found"]; s["src"] += x["headings_in_source"]
            s["wrong"] += x["wrong_headings"]; s["mis"] += x["misplaced_headings"]
            a, b = frac(x["heading_levels_right"]); s["lv"] += a; s["lvn"] += b
            s["ua"].append(x["pdfua_problems"]); s["zero"] += x["pdfua_problems"] == 0
            s["reach"].append(x["text_reachable"]); s["sec"].append(runs["seconds"]); s["cost"].append(runs["cost_usd"])
            s["fig"] += x["figure_tags"]; s["alt"] += x["figures_with_alt"]; s["figsrc"] += x["figures_in_source"]
            s["tab"] += x["table_tags"]; s["tabsrc"] += x["tables_in_source"]
            for kind, value in x["headings_found_by_kind"].items():
                a, b = frac(value); total = s["kinds"].setdefault(kind, [0, 0]); total[0] += a; total[1] += b
        stats[key] = s
    o, i, n = stats["ours"], stats["itag"], len(done)
    rows = [
        ("Headings found in the right place", f"{o['found']} of {o['src']} ({pct(o['found'], o['src'])})",
         f"{i['found']} of {i['src']} ({pct(i['found'], i['src'])})"),
        *((f"- {label}", f"{o['kinds'][k][0]} of {o['kinds'][k][1]}", f"{i['kinds'][k][0]} of {i['kinds'][k][1]}")
          for k, label in KINDS),
        ("Wrong headings (text that is no heading)", o["wrong"], i["wrong"]),
        ("Real headings in the wrong place", o["mis"], i["mis"]),
        ("Heading levels right", pct(o["lv"], o["lvn"]), pct(i["lv"], i["lvn"])),
        ("PDF/UA problems per paper, median (range)", f"{statistics.median(o['ua']):g} ({min(o['ua'])}–{max(o['ua'])})",
         f"{statistics.median(i['ua']):g} ({min(i['ua'])}–{max(i['ua'])})"),
        ("Papers with no PDF/UA problem", f"{o['zero']} of {n}", f"{i['zero']} of {n}"),
        ("Text a screen reader can reach (mean)", f"{statistics.mean(o['reach']):.1%}", f"{statistics.mean(i['reach']):.1%}"),
        ("Figure tags / with alt text (figures in the source)", f"{o['fig']} / {o['alt']} ({o['figsrc']})",
         f"{i['fig']} / {i['alt']} ({i['figsrc']})"),
        ("Table tags (tables in the source)", f"{o['tab']} ({o['tabsrc']})", f"{i['tab']} ({i['tabsrc']})"),
        ("Same result in a second run", f"{o['same']} of {n} papers", "run once"),
        ("Time per paper (mean)", f"{statistics.mean(o['sec']) / 60:.1f} min", f"{statistics.mean(i['sec']) / 60:.1f} min"),
        ("Online cost per paper (mean)", f"USD {statistics.mean(o['cost']):.4f}", f"USD {statistics.mean(i['cost']):.4f}"),
        ("Needs the LaTeX source", "no", "yes"),
        ("Papers it failed on", str(n - len([p for p in done if papers[p]['1'][1]['ours']['exit'] == 0])),
         str(n - len([p for p in done if papers[p]['1'][1]['itagpdf']['exit'] == 0]))),
    ]
    lines = ["# PDFAccessGuru and iTagPDF on 10 arXiv papers", "",
             "Built by `evaluation/itagpdf/make_table.py` from `results/itagpdf/runs/`. Both tools used Gemma 4 26B "
             "through OpenRouter; iTagPDF also had each paper's LaTeX source. Scores are against the LaTeX source. "
             "PDFAccessGuru ran twice; the table uses run 1 of each tool.", "",
             "| Measure | PDFAccessGuru | iTagPDF |", "|---|---|---|"]
    lines += [f"| {a} | {b} | {c} |" for a, b, c in rows]
    lines += ["", "## Per paper", "", "Headings in the source; then per tool: found / wrong / misplaced / PDF/UA problems. "
              "For PDFAccessGuru, \"a / b\" means run 1 and run 2 differed.", "",
              "| Paper | Headings | PDFAccessGuru | iTagPDF |", "|---|---|---|---|"]
    table = []
    for p in sorted(papers):
        r1 = papers[p]["1"][0]
        cells = []
        for key, _, _ in TOOLS:
            x1 = r1.get(key)
            x2 = papers[p].get("2", ({}, {}))[0].get(key) or x1
            both = lambda k: str(x1[k]) if x1[k] == x2[k] else f"{x1[k]} / {x2[k]}"
            cells.append(" · ".join(both(k) for k in ("headings_found", "wrong_headings", "misplaced_headings",
                                                      "pdfua_problems")))
            table.append({"paper": p, "tool": key, **{k: x1[k] for k in SAME}, "figures_with_alt": x1["figures_with_alt"],
                          "headings_in_source": x1["headings_in_source"],
                          **{f"found_{k}": x1["headings_found_by_kind"][k] for k, _ in KINDS}})
        lines.append(f"| [{p}](https://arxiv.org/abs/{p}) | {r1['truth']['headings']} | {cells[0]} | {cells[1]} |")
    (RESULTS / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    with (RESULTS / "files.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(table[0]))
        writer.writeheader()
        writer.writerows(table)
    print((RESULTS / "summary.md").read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
