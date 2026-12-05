"""
What assistive technologies get, step 1: list every PDF to read with Firefox's PDF viewer (pdf.js).

For each test file: the original and every tool's output that exists (PDFAccessGuru without AI, with Gemma 4 26B and,
on the Kumar set, with GPT-6 Luna; opendataloader-pdf; Acrobat Pro on the untagged files).

    python evaluation/screen_reader_list.py          (writes work/screen-reader/list.csv)

Then: node evaluation/screen-reader/screen_reader_view.mjs evaluation/work/screen-reader/list.csv \
          evaluation/work/screen-reader/view.jsonl
"""

from __future__ import annotations

import csv
from collections import Counter

from paths import KUMAR, ODL_RUNS, REFERENCE_SUITE, RESULTS, RUNS, SAFEDOCS, WORK

ORIGINALS = {"kumar": KUMAR, "safedocs": SAFEDOCS, "reference": REFERENCE_SUITE}
OUT = WORK / "screen-reader"


def main() -> None:
    rows = []
    for set_name, root in ORIGINALS.items():
        seen = set()
        for row in csv.DictReader(open(RESULTS / "sets" / f"{set_name}.csv", encoding="utf-8")):
            run_id = row.get("run_id")
            if not run_id or run_id in seen or row.get("available", "True") != "True":
                continue
            seen.add(run_id)
            tagged = row["tagged"] == "True"
            versions = {"original": root / row["file"]}
            for setting in ("rules", "gemma", "luna"):
                versions[f"pdfaccessguru-{setting}"] = RUNS / set_name / setting / run_id / "fixed.pdf"
            odl = sorted((ODL_RUNS / set_name / "odl" / run_id).glob("*.pdf"))
            if odl:
                versions["opendataloader-pdf"] = odl[0]
            if not tagged:
                versions["acrobat"] = WORK / "acrobat" / "output" / f"{run_id}AdobeFix.pdf"
            for version, path in versions.items():
                if path.is_file():
                    rows.append({"set": set_name, "run_id": run_id, "tagged_before": tagged, "version": version,
                                 "path": str(path)})
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "list.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["set", "run_id", "tagged_before", "version", "path"], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(len(rows), "files:", dict(Counter((r["set"], r["version"]) for r in rows)))


if __name__ == "__main__":
    main()
