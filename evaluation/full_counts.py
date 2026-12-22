"""
veraPDF's full problem counts for the files whose listed count reached veraPDF's list limit.

veraPDF lists at most about 10,000 failed checks per file. Above that, the count in the result tables is the length
of that list, not the number of problems. For every file whose listed count reached the limit, this script asks
veraPDF again for its own count (the sum of failedChecks over all failed rules) and writes results/full-counts.csv.
This concerns 16 original files, 8 Acrobat Pro outputs and 6 opendataloader-pdf outputs; no PDFAccessGuru output
reached the limit. summary.py, acrobat_summary.py and significance.py use the full counts.

    python evaluation/full_counts.py          # needs veraPDF on PATH (or VERAPDF=/path/to/verapdf)

Other scripts only read the file:  from full_counts import full
"""

from __future__ import annotations

import csv
import json
import os
import re
import subprocess
from functools import lru_cache
from pathlib import Path

from paths import KUMAR, ODL_RUNS, ODL_TABLES, RESULTS, RUN_TABLES, SAFEDOCS, WORK

TABLE = RESULTS / "full-counts.csv"
LIMIT = 9990                       # a listed count at or above this reached the list limit


@lru_cache(maxsize=1)
def _table() -> dict:
    if not TABLE.exists():
        return {}
    with TABLE.open(encoding="utf-8") as handle:
        return {(row["run_id"], row["file"]): int(row["full"]) for row in csv.DictReader(handle)}


def full(run_id: str, file: str, listed):
    """veraPDF's own count where the listed count reached the limit, else the listed count.
    file: "original", "acrobat" or "opendataloader-pdf"."""
    if listed in ("", None):
        return listed
    return _table().get((run_id, file), int(float(listed)))


def _verapdf_count(pdf: Path) -> int:
    xml = subprocess.run([os.environ.get("VERAPDF", "verapdf"), "--flavour", "ua1", "--format", "xml",
                          "--maxfailuresdisplayed", "1", str(pdf)], capture_output=True, text=True).stdout
    return sum(int(x) for x in re.findall(r'<rule [^>]*status="failed"[^>]*failedChecks="(\d+)"', xml))


def _original(run_id: str) -> Path:
    set_name = run_id.split("-")[0]
    with (RESULTS / "sets" / f"{set_name}.csv").open(encoding="utf-8") as handle:
        name = next(row["file"] for row in csv.DictReader(handle) if row["run_id"] == run_id)
    return {"kumar": KUMAR, "safedocs": SAFEDOCS}[set_name] / name


def main() -> int:
    rows = []
    originals = {}
    for table in sorted(RUN_TABLES.glob("*__*.csv")):
        if table.stem.endswith("__noharm"):
            continue
        with table.open(encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                if row["problems_before"] and int(float(row["problems_before"])) >= LIMIT:
                    originals[row["run_id"]] = int(float(row["problems_before"]))
    for run_id, listed in sorted(originals.items()):
        rows.append({"run_id": run_id, "file": "original", "listed": listed, "full": _verapdf_count(_original(run_id))})
    for check in sorted((WORK / "runs-acrobat").glob("*/*/check.json")):
        listed = json.loads(check.read_text(encoding="utf-8")).get("problems") or 0
        if listed >= LIMIT:
            run_id = check.parent.name
            pdf = WORK / "acrobat" / "output" / f"{run_id}AdobeFix.pdf"
            rows.append({"run_id": run_id, "file": "acrobat", "listed": listed, "full": _verapdf_count(pdf)})
    for table in sorted(ODL_TABLES.glob("*__odl.csv")):
        with table.open(encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                if row["problems"] and int(float(row["problems"])) >= LIMIT:
                    folder = ODL_RUNS / table.stem.split("__")[0] / "odl" / row["run_id"]
                    pdf = next(folder.glob("*_tagged.pdf"))
                    rows.append({"run_id": row["run_id"], "file": "opendataloader-pdf",
                                 "listed": int(float(row["problems"])), "full": _verapdf_count(pdf)})
    with TABLE.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["run_id", "file", "listed", "full"])
        writer.writeheader()
        writer.writerows(rows)
    print(f"{len(rows)} files in {TABLE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
