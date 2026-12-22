"""
Downloads the 10 arXiv papers of the iTagPDF comparison (papers.json): the PDF and the LaTeX source of each, checked
against the SHA-1 of the files used. They go to evaluation/work/itagpdf/papers/<id>/ (paper.pdf, source.bin, src/).
All 10 papers are CC BY 4.0; they are not stored in the repository.

    python evaluation/itagpdf/get_papers.py
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import sys
import tarfile
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from paths import WORK  # noqa: E402

HERE = Path(__file__).resolve().parent
PAPERS = WORK / "itagpdf" / "papers"


def fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "pdfaccessguru-evaluation"})
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.read()


def unpack(source: bytes, target: Path) -> None:
    """arXiv sends the source as a gzipped tar, or as one gzipped .tex file."""
    target.mkdir(parents=True, exist_ok=True)
    try:
        with tarfile.open(fileobj=io.BytesIO(source), mode="r:gz") as tar:
            tar.extractall(target, filter="data")
    except tarfile.ReadError:
        (target / "main.tex").write_bytes(gzip.decompress(source))


def main() -> int:
    bad = []
    for paper in json.loads((HERE / "papers.json").read_text(encoding="utf-8")):
        folder = PAPERS / paper["id"]
        folder.mkdir(parents=True, exist_ok=True)
        for name, url, key in (("paper.pdf", f"https://arxiv.org/pdf/{paper['id']}", "pdf_sha1"),
                               ("source.bin", f"https://arxiv.org/e-print/{paper['id']}", "source_sha1")):
            path = folder / name
            if not path.exists():
                path.write_bytes(fetch(url))
                time.sleep(3)                                # arXiv asks for a few seconds between requests
            if hashlib.sha1(path.read_bytes()).hexdigest() != paper[key]:
                bad.append(f"{paper['id']}/{name}")
        if not (folder / "src").exists():
            unpack((folder / "source.bin").read_bytes(), folder / "src")
        print(paper["id"], "ok")
    if bad:
        print("Different from the files used (arXiv may have rebuilt them):", ", ".join(bad))
        return 1
    print(f"All {len(json.loads((HERE / 'papers.json').read_text()))} papers in {PAPERS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
