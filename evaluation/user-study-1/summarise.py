"""
The numbers of user study 1, from the anonymised session table results/user-study-1/sessions.csv (one row per
participant code; no names, dates, recordings, transcripts or free-text answers).

    python evaluation/user-study-1/summarise.py

Writes results/user-study-1/summary.md.
"""

from __future__ import annotations

import csv
import statistics
from pathlib import Path

RESULTS = Path(__file__).resolve().parent.parent / "results" / "user-study-1"
TLX = ("mental", "physical", "temporal", "performance", "effort", "frustration")


def spread(values: list[float]) -> str:
    sd = statistics.stdev(values) if len(values) > 1 else 0.0
    return (f"median {statistics.median(values):.1f}, mean {statistics.mean(values):.1f} (SD {sd:.1f}), "
            f"range {min(values):g}–{max(values):g}")


def main() -> int:
    with (RESULTS / "sessions.csv").open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    n = len(rows)
    count = lambda key, value: sum(r[key] == value for r in rows)
    values = lambda key: [float(r[key]) for r in rows if r[key] != ""]
    lines = [f"# User study 1: {n} participants ({', '.join(r['participant'] for r in rows)})", "",
             "Built by `evaluation/user-study-1/summarise.py` from `sessions.csv`. More sessions follow; this summary is "
             "rebuilt after each one.", "",
             "| | Task A (example handout, 2 pages) | Task B (own document) |", "|---|---|---|",
             f"| Minutes | {spread(values('minutes_task_a'))} | {spread(values('minutes_task_b'))} |",
             *(f"| Completed {label} | {count('completed_task_a', key)} | {count('completed_task_b', key)} |"
               for key, label in (("yes", "alone"), ("with help", "with a hint"), ("no", "not"))),
             f"| Hints (total) | {sum(values('hints_task_a')):g} | {sum(values('hints_task_b')):g} |",
             f"| Output passes PDF/UA | {count('output_a_passes', 'yes')} of {n} | {count('output_b_passes', 'yes')} of {n} |",
             f"| Opened the review page | {count('review_page_task_a', 'yes')} | {count('review_page_task_b', 'yes')} |",
             f"| Online AI (study key) | {sum('study key' in r['ai_task_a'] for r in rows)} | "
             f"{sum('study key' in r['ai_task_b'] for r in rows)} |", "",
             f"- **Install:** {spread(values('install_minutes'))} minutes; {count('install_help', 'yes')} of {n} needed "
             "a hint (most often: where to find the app after installing).",
             f"- **Guided tour:** {count('tour_at_install', 'went through')} of {n} went through it at the first start; "
             f"{count('tour_reopened', 'yes')} reopened it.",
             f"- **Report:** opened by {count('report_opened', 'yes')} of {n}.",
             "- **Task B documents:** " + ", ".join(
                 f"{r['task_b_document']} ({r['task_b_pages']} page{'' if r['task_b_pages'] == '1' else 's'}, "
                 f"{r['task_b_language']})" for r in rows) + ".",
             "- **Output checks:** veraPDF on the file the participant sent, or the tool's own report on the "
             "participant's screen when the file was not sent (column `output_*_checked_with`).",
             "", "**Questionnaires** (after both tasks)", "",
             f"- **SUS** (0–100, higher is better): {spread(values('sus'))}; "
             f"{sum(v > 68 for v in values('sus'))} of {n} above the average of 68.",
             f"- **Raw NASA-TLX** (0–100, lower is better): {spread(values('tlx_raw'))}.", "",
             "| NASA-TLX scale | " + " | ".join(r["participant"] for r in rows) + " | Median |",
             "|---|" + "---|" * (n + 1)]
    for scale in TLX:
        lines.append(f"| {scale.capitalize()} | " + " | ".join(r[f"tlx_{scale}"] for r in rows)
                     + f" | {statistics.median(values(f'tlx_{scale}')):g} |")
    (RESULTS / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print((RESULTS / "summary.md").read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
