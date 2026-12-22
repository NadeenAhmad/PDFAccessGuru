"""
The two changes to iTagPDF's code for the comparison (see setup_itagpdf.sh). Each replacement must match once.

    python3 evaluation/itagpdf/setup_itagpdf.py <iTagPDF folder>
"""

from __future__ import annotations

import sys
from pathlib import Path

MODEL = ('model="gpt-4o",', 'model=__import__("os").environ.get("ITAG_MODEL", "gpt-4o"),')
CHANGES = {
    "pdf-script/generate_metadata/alt_text.py": [MODEL],
    "pdf-script/generate_metadata/chunk_mapper.py": [MODEL],
    "pdf-script/generate_metadata/sanity_check.py": [MODEL],
    "pdf-script/generate_metadata/pdf_loader.py": [
        ("from pdf2image import convert_from_path\n",
         "import fitz  # PyMuPDF instead of poppler's pdf2image; same DPI\nfrom PIL import Image\n"),
        ("    pages = convert_from_path(pdf_path, dpi=PDF_DPI)\n",
         "    doc = fitz.open(pdf_path)\n    pages = []\n    for page in doc:\n"
         "        pix = page.get_pixmap(dpi=PDF_DPI, alpha=False)\n"
         "        pages.append(Image.frombytes(\"RGB\", (pix.width, pix.height), pix.samples))\n"),
    ],
}


def main(root: Path) -> int:
    for name, changes in CHANGES.items():
        path = root / name
        text = path.read_text(encoding="utf-8")
        for old, new in changes:
            if text.count(old) != 1:
                raise SystemExit(f"{name}: expected one '{old.strip()}'")
            text = text.replace(old, new)
        path.write_text(text, encoding="utf-8")
        print("changed", name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1])))
