"""
Runs iTagPDF (PDF + LaTeX source) and PDFAccessGuru (PDF only) on ONE arXiv paper, with the same AI model through
OpenRouter (default Gemma 4 26B), and records time and online cost of each.

iTagPDF runs as set up by setup_itagpdf.sh (its code unchanged, except that its hard-coded "gpt-4o" model names read
ITAG_MODEL). PDFAccessGuru runs through ../fix_one.py with the "gemma" setting. The cost is OpenRouter's usage
counter before and after each run. The key is read from OPENROUTER_API_KEY and never printed.

    python evaluation/itagpdf/run_compare.py <paper folder with paper.pdf and src/> <out folder> [--ours-only]

Writes <out>/runs.json, <out>/itagpdf/ (iTagPDF's output, tagged_output.pdf) and <out>/ours/ (fixed.pdf).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from paths import WORK  # noqa: E402

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
PAPER, OUT = Path(ARGS[0]).resolve(), Path(ARGS[1]).resolve()
MODEL = "google/gemma-4-26b-a4b-it"
ITAG = WORK / "itagpdf" / "itagpdf-code" / "pdf-script"
ITAG_PY = WORK / "itagpdf" / "venv-itag" / "bin" / "python"
YOLO = WORK / "itagpdf" / "weights" / "yolov11x_best.pt"
OUR_PY = WORK / "itagpdf" / "venv-ours" / "bin" / "python"          # PDFAccessGuru as installed from PyPI
FIX_ONE = HERE.parent / "fix_one.py"
KEY = os.environ.get("OPENROUTER_API_KEY") or sys.exit("set OPENROUTER_API_KEY")


def usage() -> float:
    request = urllib.request.Request("https://openrouter.ai/api/v1/key", headers={"Authorization": f"Bearer {KEY}"})
    return float(json.load(urllib.request.urlopen(request, timeout=30))["data"]["usage"])


def timed(name: str, command: list, env: dict, log: Path) -> dict:
    before, start = usage(), time.time()
    with open(log, "w") as handle:
        code = subprocess.run(command, env=env, stdout=handle, stderr=subprocess.STDOUT).returncode
    time.sleep(20)                                   # OpenRouter's counter lags a little
    return {"tool": name, "exit": code, "seconds": round(time.time() - start), "cost_usd": round(usage() - before, 5)}


OUT.mkdir(parents=True, exist_ok=True)
base = {k: v for k, v in os.environ.items() if k not in ("OPENAI_API_KEY", "OPENAI_BASE_URL")}
results = []
if "--ours-only" not in sys.argv:
    itag_env = dict(base, OPENAI_API_KEY=KEY, OPENAI_BASE_URL="https://openrouter.ai/api/v1", ITAG_MODEL=MODEL,
                    YOLO_MODEL_PATH=str(YOLO))
    results.append(timed("itagpdf", [str(ITAG_PY), str(ITAG / "pipeline.py"), "--pdf", str(PAPER / "paper.pdf"),
                                     "--latex", str(PAPER), "--output", str(OUT / "itagpdf"), "--no-preflight"],
                         itag_env, OUT / "itagpdf.log"))
results.append(timed("ours", [str(OUR_PY), str(FIX_ONE), str(PAPER / "paper.pdf"), str(OUT / "ours"), "gemma"],
                     base, OUT / "ours.log"))
(OUT / "runs.json").write_text(json.dumps(results, indent=1))
print(json.dumps(results, indent=1))
