#!/bin/bash
# Sets up both tools for the iTagPDF comparison in evaluation/work/itagpdf/ (nothing outside it):
#   - iTagPDF: its public code (Hugging Face space peyajm29/iTagPDF) at the commit used, its Python packages as used
#     (constraints-itagpdf.txt, Python 3.12), and the YOLOv11 layout weights its README names, checked by SHA-256;
#   - PDFAccessGuru 1.2.4 from PyPI (Python 3.13, constraints-ours.txt).
# Two changes to iTagPDF's code, made by setup_itagpdf.py: its three hard-coded "gpt-4o" model names read ITAG_MODEL
# (so both tools use the same model), and PDF pages are rendered with PyMuPDF instead of pdf2image (same DPI; there
# was no poppler for the Mac used). iTagPDF also needs tesseract, Java and Maven (it builds pdftagger.jar on first use).
#
#   bash evaluation/itagpdf/setup_itagpdf.sh
set -eu
cd "$(dirname "$0")"
WORK=${PDFACCESSGURU_EVAL_WORK:-$PWD/../work}/itagpdf
COMMIT=c85cca0e21e67a917724bb08f9f7e8a4c43dd63e
WEIGHTS=https://github.com/moured/YOLOv11-Document-Layout-Analysis/releases/download/doclaynet_weights/yolov11x_best.pt
WEIGHTS_SHA256=d64763cce41b76ddb4f4e6e84366049e2bbb0ef73b84ab35f15590ac7c81e4aa
mkdir -p "$WORK"
for tool in tesseract java mvn uv git; do command -v $tool >/dev/null || { echo "missing: $tool"; exit 1; }; done

if [ ! -d "$WORK/itagpdf-code" ]; then
  git clone -q https://huggingface.co/spaces/peyajm29/iTagPDF "$WORK/itagpdf-code"
  git -C "$WORK/itagpdf-code" checkout -q $COMMIT
  python3 setup_itagpdf.py "$WORK/itagpdf-code"
fi
if [ ! -x "$WORK/venv-itag/bin/python" ]; then
  uv venv -q -p 3.12 "$WORK/venv-itag"
  grep -v '^#' constraints-itagpdf.txt > "$WORK/itag-packages.txt"
  VIRTUAL_ENV="$WORK/venv-itag" uv pip install -q -r "$WORK/itag-packages.txt"
fi
mkdir -p "$WORK/weights"
[ -f "$WORK/weights/yolov11x_best.pt" ] || curl -sSL -o "$WORK/weights/yolov11x_best.pt" "$WEIGHTS"
echo "$WEIGHTS_SHA256  $WORK/weights/yolov11x_best.pt" | shasum -a 256 -c -

if [ ! -x "$WORK/venv-ours/bin/python" ]; then
  uv venv -q -p 3.13 "$WORK/venv-ours"
  VIRTUAL_ENV="$WORK/venv-ours" uv pip install -q --no-build -c constraints-ours.txt "pdfaccessguru==1.2.4"
fi
"$WORK/venv-ours/bin/python" -c "import pdfaccessguru; print('PDFAccessGuru', pdfaccessguru.__version__)"
echo "ready: $WORK"
