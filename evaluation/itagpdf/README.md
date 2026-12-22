# iTagPDF comparison

PDFAccessGuru and iTagPDF on 10 ASSETS papers from arXiv (section 9 of the [evaluation README](../README.md)).

1. `python evaluation/itagpdf/get_papers.py`: the papers of `papers.json` (PDF and LaTeX source, CC BY 4.0) into
   `evaluation/work/itagpdf/papers/`, checked against the SHA-1 of the files used.
2. `bash evaluation/itagpdf/setup_itagpdf.sh`: iTagPDF from its public code at the commit used, with its Python
   packages (`constraints-itagpdf.txt`) and layout weights; PDFAccessGuru from PyPI (`constraints-ours.txt`).
   `setup_itagpdf.py` makes the only two changes to iTagPDF's code: the same AI model as PDFAccessGuru, and page
   images rendered with PyMuPDF instead of poppler.
3. `OPENROUTER_API_KEY=... bash evaluation/itagpdf/run_all.sh`: both tools on every paper (`run_compare.py`),
   PDFAccessGuru a second time, every output scored against the LaTeX source (`score_compare.py`), then the table
   (`make_table.py`, writes `results/itagpdf/summary.md` and `files.csv`).

**How a heading is counted:** the source headings (`\section` to `\paragraph`, plus the headings the ACM class
prints itself: Abstract, CCS Concepts, Keywords, Acknowledgments, References) and the heading tags are matched in
reading order, by text similarity of at least 0.8. A heading tag that matches no source heading is a *wrong heading*;
one that matches a source heading out of order is *misplaced*. *Levels right*: between two neighbouring found
headings, the tags go deeper, stay or go back up as in the source.
