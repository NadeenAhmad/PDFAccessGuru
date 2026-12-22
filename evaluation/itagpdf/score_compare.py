"""Scores tagged PDFs of ONE arXiv paper against its LaTeX source (the source gives the right answer).

  - PDF/UA check (veraPDF, as for every tool in the paper) and the share of text a screen reader can reach;
  - headings: source headings (\\section..\\paragraph + ACM class headings) aligned with the heading
    tags in reading order; levels right = deeper/same/up between neighbours as in the source;
  - figures and tables: tags against the source's figure and table environments; figures with alt text;
    tables with header cells;
  - title and language set.

    evaluation/work/venv/bin/python evaluation/itagpdf/score_compare.py <paper folder with src/> <label=pdf> ...

Run with the evaluation's Python (evaluation/work/venv, made by run_all.sh), so the PDF/UA check is the same
check_one.py as for every other tool in this evaluation. Prints the scores as JSON.
"""
import difflib
import json
import re
import subprocess
import sys
from pathlib import Path

import pdfplumber
import pikepdf

CHECK_ONE = Path(__file__).resolve().parent.parent / "check_one.py"


def norm(text: str) -> str:
    """Lower case, letters and digits only, NO spaces (extracted tag text often has none)."""
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def strip_number(text: str) -> str:
    return re.sub(r"^(\d+|[a-z])?(\d+)*", "", text) if re.match(r"^\d", text) else text


def latex(paper: Path) -> str:
    src = paper / "src"
    readme = src / "00README.json"   # arXiv's own list of the file it compiled
    top = [x["filename"] for x in json.loads(readme.read_text()).get("sources", []) if x.get("usage") == "toplevel"] \
        if readme.exists() else []
    main = src / top[0] if top else next(p for p in sorted(src.glob("*.tex")) if "\\documentclass" in p.read_text(errors="ignore"))

    def inline(path: Path, depth=0) -> str:
        text = re.sub(r"(?<!\\)%.*", "", path.read_text(errors="ignore"))
        if depth > 5:
            return text
        def repl(m):
            name = m.group(1).strip()
            target = src / (name if name.endswith(".tex") else name + ".tex")
            return inline(target, depth + 1) if target.exists() else ""
        return re.sub(r"\\(?:input|include)\{([^}]+)\}", repl, text)
    return inline(main)


def clean(title: str) -> str:
    """LaTeX title text: drop labels/footnotes/citations, keep the first argument of \\texorpdfstring."""
    title = re.sub(r"\\texorpdfstring\{((?:[^{}]|\{[^{}]*\})*)\}\{(?:[^{}]|\{[^{}]*\})*\}", r"\1", title)
    title = re.sub(r"\\(label|footnote|cite[a-z]*|ref|hspace|vspace)\*?(\[[^]]*\])?\{(?:[^{}]|\{[^{}]*\})*\}", "", title)
    return re.sub(r"\\[a-zA-Z]+\*?|[{}~]", " ", title)


LEVELS = {"section": 1, "subsection": 2, "subsubsection": 3, "paragraph": 4}


def source_truth(tex: str) -> dict:
    """Headings in source order: \\section to \\paragraph (levels 1-4) and the headings the ACM class prints itself
    (Abstract, CCS Concepts, Keywords before the first section; Acknowledgments, References after the last)."""
    body = tex.split("\\begin{document}", 1)[-1]   # appendix headings count too (they are in the PDF)
    found = []   # (position in source, heading)
    for name, pattern in (("abstract", r"\\begin\{abstract\}"), ("ccsconcepts", r"\\ccsdesc"), ("keywords", r"\\keywords")):
        m = re.search(pattern, tex)
        if m:   # printed by \\maketitle, before the first section
            found.append((-3 + len(found), {"level": 1, "text": name, "kind": "class"}))
    for m in re.finditer(r"\\(section|subsection|subsubsection|paragraph)\*?\{((?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*)\}", body):
        found.append((m.start(), {"level": LEVELS[m.group(1)], "text": norm(clean(m.group(2))), "kind": m.group(1)}))
    m = re.search(r"\\begin\{acks\}", body)
    if m:
        found.append((m.start(), {"level": 1, "text": "acknowledgments", "kind": "class"}))
    m = re.search(r"\\bibliography\{|\\begin\{thebibliography\}|\\printbibliography", body)
    if m:
        found.append((m.start(), {"level": 1, "text": "references", "kind": "class"}))
    heads = [h for _, h in sorted(found, key=lambda x: x[0])]
    title = re.search(r"\\title(?:\[[^]]*\])?\{((?:[^{}]|\{[^{}]*\})*)\}", tex)
    return {"headings": [h for h in heads if h["text"]], "figures": len(re.findall(r"\\begin\{figure\*?\}", body)),
            "tables": len(re.findall(r"\\begin\{table\*?\}", body)), "images": len(re.findall(r"\\includegraphics", body)),
            "title": norm(clean(title.group(1))) if title else ""}


def walk(pdf_path: Path) -> dict:
    """Tag tree in reading order: (type, text, alt) of every element; text from the marked content of its MCIDs."""
    out = []
    with pdfplumber.open(pdf_path) as pdf:
        chars = {}
        for i, page in enumerate(pdf.pages):
            for c in page.chars:
                if c.get("mcid") is not None:
                    chars.setdefault((i, c["mcid"]), []).append(c["text"])
        try:
            from pdfplumber import structure
            from pdfplumber.structure import PDFStructTree
            if not getattr(structure, "_objr_patch", False):   # pdfplumber reads a link annotation behind an
                make = PDFStructTree._make_element             # object reference (OBJR) as a tag and crashes on its
                def _make(self, obj):                          # colour array; such entries are no tags: skip them
                    if isinstance(obj, dict) and "S" not in obj:
                        return None, []
                    return make(self, obj)
                PDFStructTree._make_element = _make
                structure._objr_patch = True
            tree = PDFStructTree(pdf)
        except Exception as error:  # untagged
            return {"elements": [], "error": str(error)}

        def text_of(el, page=None):
            page = el.page_number - 1 if el.page_number is not None else page
            parts = ["".join(chars.get((page, m), [])) for m in (el.mcids or [])]
            parts += [text_of(ch, page) for ch in el.children]
            return " ".join(p for p in parts if p)

        def visit(el, page=None):
            page = el.page_number - 1 if el.page_number is not None else page
            out.append({"type": el.type, "text": text_of(el, page)[:300], "alt": el.alt_text or ""})
            for ch in el.children:
                visit(ch, page)
        for el in tree:
            visit(el)
    return {"elements": out}


def score(pdf_path: Path, truth: dict, work: Path) -> dict:
    check = work / (pdf_path.parent.name + "-check.json")
    subprocess.run([sys.executable, str(CHECK_ONE), str(pdf_path), str(check)], capture_output=True)
    c = json.loads(check.read_text())
    els = walk(pdf_path)["elements"]
    heads = [e for e in els if re.fullmatch(r"H[1-6]?", e["type"])]
    head_texts = [norm(h["text"]) for h in heads]

    # A heading counts only where it belongs. Source headings and heading tags are aligned in reading order
    # (longest common subsequence over text similarity >= 0.8), so a table cell or chart label with the same
    # words elsewhere cannot count. "anywhere" is a plain text-only count, for reference.
    src = truth["headings"]
    sim = [[difflib.SequenceMatcher(None, s_["text"], strip_number(h)).ratio() >= 0.8 for h in head_texts] for s_ in src]
    n, m = len(src), len(head_texts)
    best = [[0] * (m + 1) for _ in range(n + 1)]
    for a in range(n - 1, -1, -1):
        for b in range(m - 1, -1, -1):
            best[a][b] = max(best[a + 1][b], best[a][b + 1], best[a + 1][b + 1] + 1 if sim[a][b] else 0)
    hit, a, b = [], 0, 0
    while a < n and b < m:
        if sim[a][b] and best[a][b] == best[a + 1][b + 1] + 1:
            hit.append((src[a], b)); a += 1; b += 1
        elif best[a + 1][b] >= best[a][b + 1]:
            a += 1
        else:
            b += 1
    used = {i for _, i in hit}
    anywhere = sum(any(row) for row in sim)
    rest = [i for i in range(len(heads)) if i not in used
            and difflib.SequenceMatcher(None, truth["title"], head_texts[i]).ratio() < 0.8]
    misplaced = [heads[i]["text"][:60] for i in rest if any(sim[a][i] for a in range(n))]   # a real heading, wrong place
    wrong = [heads[i]["text"][:60] for i in rest if not any(sim[a][i] for a in range(n))]   # not a heading at all
    depth = lambda i: int(heads[i]["type"][1:]) if len(heads[i]["type"]) > 1 else 0
    sign = lambda x: (x > 0) - (x < 0)
    # level right = going deeper / same / back up between neighbouring found headings, as in the source
    levels_ok = sum(1 for (a_, i), (b_, j) in zip(hit, hit[1:]) if sign(b_["level"] - a_["level"]) == sign(depth(j) - depth(i)))
    by_kind = {k: f"{sum(1 for s_, _ in hit if s_['kind'] == k)}/{sum(1 for s_ in src if s_['kind'] == k)}"
               for k in ("class", "section", "subsection", "subsubsection", "paragraph")}
    figs = [e for e in els if e["type"] == "Figure"]
    tables = [e for e in els if e["type"] == "Table"]
    with pikepdf.open(pdf_path) as pdf:
        title = str(pdf.docinfo.get("/Title", "")) if pdf.docinfo is not None else ""
        lang = str(pdf.Root.get("/Lang", ""))
        th = sum(1 for o in pdf.objects if isinstance(o, pikepdf.Dictionary) and o.get("/S") == pikepdf.Name.TH)
    return {
        "pdfua_passes": c.get("passes"), "pdfua_problems": c.get("problems"), "pdfua_rules": c.get("rules"),
        "text_reachable": round(c.get("tagged_share") or 0, 3),
        "headings_in_source": len(truth["headings"]), "headings_found": len(hit),
        "headings_found_anywhere_v1": anywhere, "headings_found_by_kind": by_kind,
        "heading_levels_right": f"{levels_ok}/{max(len(hit) - 1, 0)}",
        "heading_tags_total": len(heads), "wrong_headings": len(wrong), "wrong_heading_examples": wrong[:12],
        "misplaced_headings": len(misplaced), "misplaced_examples": misplaced[:12],
        "figures_in_source": truth["figures"], "images_in_source": truth["images"], "figure_tags": len(figs), "figures_with_alt": sum(bool(f["alt"].strip()) for f in figs),
        "tables_in_source": truth["tables"], "table_tags": len(tables), "th_cells": th,
        "title": title[:120], "title_matches_source": difflib.SequenceMatcher(None, norm(title), truth["title"]).ratio() > 0.8,
        "lang": lang, "tag_types": dict(sorted({e["type"]: sum(x["type"] == e["type"] for x in els) for e in els}.items())),
        "alt_examples": [f["alt"][:400] for f in figs[:17]],
    }


if __name__ == "__main__":
    paper = Path(sys.argv[1])
    truth = source_truth(latex(paper))
    work = Path(sys.argv[2].split("=", 1)[1]).parent.parent
    res = {"truth": {k: (v if k != "headings" else len(v)) for k, v in truth.items()}}
    for arg in sys.argv[2:]:
        label, path = arg.split("=", 1)
        res[label] = score(Path(path), truth, work)
    print(json.dumps(res, indent=1, ensure_ascii=False))
