# PDFAccessGuru and iTagPDF on 10 arXiv papers

Built by `evaluation/itagpdf/make_table.py` from `results/itagpdf/runs/`. Both tools used Gemma 4 26B through OpenRouter; iTagPDF also had each paper's LaTeX source. Scores are against the LaTeX source. PDFAccessGuru ran twice; the table uses run 1 of each tool.

| Measure | PDFAccessGuru | iTagPDF |
|---|---|---|
| Headings found in the right place | 320 of 378 (85%) | 240 of 378 (63%) |
| - Abstract, CCS Concepts, Keywords, Acknowledgments, References | 46 of 48 | 38 of 48 |
| - Sections (1, 2, ...) | 82 of 88 | 80 of 88 |
| - Subsections (1.1, ...) | 126 of 132 | 122 of 132 |
| - Sub-sub-sections (1.1.1, ...) | 66 of 93 | 0 of 93 |
| - \paragraph headings (unnumbered, run into the text) | 0 of 17 | 0 of 17 |
| Wrong headings (text that is no heading) | 20 | 58 |
| Real headings in the wrong place | 7 | 7 |
| Heading levels right | 100% | 100% |
| PDF/UA problems per paper, median (range) | 1 (0–29) | 559.5 (136–1355) |
| Papers with no PDF/UA problem | 5 of 10 | 0 of 10 |
| Text a screen reader can reach (mean) | 97.4% | 98.1% |
| Figure tags / with alt text (figures in the source) | 58 / 58 (46) | 52 / 52 (46) |
| Table tags (tables in the source) | 28 (30) | 30 (30) |
| Same result in a second run | 9 of 10 papers | run once |
| Time per paper (mean) | 1.8 min | 4.3 min |
| Online cost per paper (mean) | USD 0.0025 | USD 0.0569 |
| Needs the LaTeX source | no | yes |
| Papers it failed on | 0 | 0 |

## Per paper

Headings in the source; then per tool: found / wrong / misplaced / PDF/UA problems. For PDFAccessGuru, "a / b" means run 1 and run 2 differed.

| Paper | Headings | PDFAccessGuru | iTagPDF |
|---|---|---|---|
| [2208.11071v1](https://arxiv.org/abs/2208.11071v1) | 39 | 32 · 0 · 1 · 0 | 24 · 2 · 0 · 577 |
| [2208.11170v1](https://arxiv.org/abs/2208.11170v1) | 36 | 24 · 15 · 1 · 0 | 20 · 4 · 1 · 442 |
| [2209.13718v1](https://arxiv.org/abs/2209.13718v1) | 26 | 25 · 1 · 1 · 0 | 23 · 7 · 0 · 402 |
| [2309.10167v2](https://arxiv.org/abs/2309.10167v2) | 16 | 15 · 0 · 1 · 0 | 14 · 5 · 0 · 136 |
| [2310.07057v1](https://arxiv.org/abs/2310.07057v1) | 42 | 40 · 0 · 1 · 29 | 22 · 5 · 1 · 416 |
| [2408.04500v2](https://arxiv.org/abs/2408.04500v2) | 40 | 34 · 2 · 0 · 0 | 28 · 8 · 0 · 1355 |
| [2409.03086v1](https://arxiv.org/abs/2409.03086v1) | 37 | 27 · 0 · 1 · 2 | 19 · 6 · 1 · 735 |
| [2409.08494v1](https://arxiv.org/abs/2409.08494v1) | 46 | 43 · 0 · 0 · 2 / 4 | 36 · 4 · 1 · 542 |
| [2507.21837v2](https://arxiv.org/abs/2507.21837v2) | 63 | 51 · 1 · 0 · 7 | 30 · 9 · 3 · 698 |
| [2508.03651v1](https://arxiv.org/abs/2508.03651v1) | 33 | 29 · 1 · 1 · 2 | 24 · 8 · 0 · 669 |
