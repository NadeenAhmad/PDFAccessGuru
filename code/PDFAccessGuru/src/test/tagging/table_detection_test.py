"""1.2: tables with only horizontal rules (LaTeX booktabs), rules drawn as thin filled rectangles or
pictures, and captioned tables without any rules are tagged as tables with a header row; running
text in two columns, lists, references and charts are not."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pikepdf
import pymupdf as fitz

from pdfaccessguru.pipeline.PDFAccessGuruDetect.verapdf.verapdf_runner import run_verapdf
from pdfaccessguru.tagging.builder import tag_document

_TEXT = ("The survey shows clearly that the method works well for most of the documents we tested in "
         "the study, also for long ones.")
_HEADER = ("Method", "Precision", "Recall", "F1 score")
_ROWS = (("Baseline", "0.71", "0.64", "0.67"), ("Rules only", "0.78", "0.70", "0.74"),
         ("Vision model", "0.83", "0.79", "0.81"), ("Ours", "0.88", "0.85", "0.86"))
_COLUMNS = (72, 190, 280, 360)


def _kids(element) -> list:
    kids = element.get("/K")
    return list(kids) if isinstance(kids, pikepdf.Array) else [kids] if kids is not None else []


def _tables(path: Path) -> list[list[list[str]]]:
    """Every Table of a tagged file as rows of cell tags ("TH"/"TD"), with the TH cells' scope checked."""
    found = []

    def walk(element):
        for kid in _kids(element):
            if not isinstance(kid, pikepdf.Dictionary) or "/S" not in kid:
                continue
            if kid.get("/S") == pikepdf.Name.Table:
                rows = []
                for row in _kids(kid):
                    if isinstance(row, pikepdf.Dictionary) and row.get("/S") == pikepdf.Name.TR:
                        cells = [str(cell.S)[1:] for cell in _kids(row)]
                        for cell in _kids(row):
                            if cell.S == pikepdf.Name.TH:
                                assert cell.A.Scope == pikepdf.Name.Column
                        rows.append(cells)
                found.append(rows)
            walk(kid)
    with pikepdf.open(path) as pdf:
        walk(pdf.Root.StructTreeRoot)
    return found


def _tag(document: fitz.Document, folder: Path) -> Path:
    document.save(folder / "in.pdf")
    with pikepdf.open(folder / "in.pdf") as pdf:
        tag_document(pdf)
        pdf.save(folder / "out.pdf")
    return folder / "out.pdf"


def _page() -> tuple[fitz.Document, fitz.Page]:
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    page.insert_text((72, 80), "1 Results", fontsize=16, fontname="hebo")
    page.insert_textbox(fitz.Rect(72, 100, 523, 160), _TEXT + " " + _TEXT, fontsize=10)
    return document, page


def _rule(page: fitz.Page, y: float, filled: bool = False, width: float = 0.8) -> None:
    if filled:                                          # as Ghostscript writes \toprule: a thin filled rectangle
        page.draw_rect(fitz.Rect(70, y, 440, y + width), color=None, fill=(0, 0, 0))
    else:
        page.draw_line((70, y), (440, y), width=width)


def _booktabs(page: fitz.Page, top: float, rules: bool = True, filled: bool = False, caption: bool = True) -> None:
    """A results table as LaTeX booktabs sets it: caption above, a rule above, under the header and below."""
    if caption:
        page.insert_text((72, top), "Table 1: Results of the four methods on the test set.", fontsize=9)
    y = top + 14
    if rules:
        _rule(page, y, filled, 0.8)
    for x, text in zip(_COLUMNS, _HEADER):
        page.insert_text((x, y + 12), text, fontsize=9, fontname="hebo")
    y += 16
    if rules:
        _rule(page, y, filled, 0.5)
    for row in _ROWS:
        for x, text in zip(_COLUMNS, row):
            page.insert_text((x, y + 12), text, fontsize=9)
        y += 13
    if rules:
        _rule(page, y + 4, filled, 0.8)
    page.insert_textbox(fitz.Rect(72, y + 24, 523, y + 90), _TEXT, fontsize=10)


def _expect_results_table(out: Path) -> None:
    tables = _tables(out)
    assert len(tables) == 1
    rows = tables[0]
    assert rows[0] == ["TH"] * 4                                       # the header row
    assert rows[1:] == [["TD"] * 4] * 4
    rules = Counter(v.rule_id for v in run_verapdf(str(out)))
    assert not [rule for rule in rules if rule.startswith(("7.2-4", "7.5"))]       # no table rule fails


def test_a_booktabs_table_with_only_horizontal_rules_is_a_table_with_a_header_row(tmp_path):
    document, page = _page()
    _booktabs(page, 200)
    _expect_results_table(_tag(document, tmp_path))


def test_rules_drawn_as_thin_filled_rectangles_frame_a_table(tmp_path):
    document, page = _page()
    _booktabs(page, 200, filled=True)
    _expect_results_table(_tag(document, tmp_path))


def test_rules_drawn_as_thin_pictures_make_a_grid(tmp_path):
    document, page = _page()
    page.insert_text((72, 200), "Table 1: Results of the four methods on the test set.", fontsize=9)
    line = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 1, 1), False)
    line.clear_with(0)
    rows = [_HEADER] + list(_ROWS)
    for index in range(len(rows) + 1):                 # every rule a 1x1 picture stretched into a line
        page.insert_image(fitz.Rect(70, 210 + 16 * index, 440, 210.5 + 16 * index), pixmap=line)
    for x in (70, 185, 275, 355, 440):
        page.insert_image(fitz.Rect(x, 210, x + 0.5, 210 + 16 * len(rows)), pixmap=line)
    for index, row in enumerate(rows):
        for x, text in zip(_COLUMNS, row):
            page.insert_text((x, 222 + 16 * index), text, fontsize=9, fontname="hebo" if index == 0 else "helv")
    tables = _tables(_tag(document, tmp_path))
    assert len(tables) == 1 and len(tables[0]) == 5 and all(len(row) == 4 for row in tables[0])


def test_a_table_without_caption_needs_rules_above_under_the_header_and_below(tmp_path):
    document, page = _page()
    _booktabs(page, 200, caption=False)
    _expect_results_table(_tag(document, tmp_path))


def test_a_captioned_table_without_any_rules_is_found_from_its_columns(tmp_path):
    document, page = _page()
    _booktabs(page, 200, rules=False)
    _expect_results_table(_tag(document, tmp_path))


def test_aligned_columns_without_caption_or_rules_stay_text(tmp_path):
    document, page = _page()
    _booktabs(page, 200, rules=False, caption=False)
    assert _tables(_tag(document, tmp_path)) == []


def test_two_columns_of_running_text_between_rules_are_no_table(tmp_path):
    document, page = _page()
    page.insert_text((72, 176), "Table 4: A table that follows on the next page.", fontsize=9)
    page.draw_line((72, 190), (523, 190), width=0.8)
    page.draw_line((72, 206), (523, 206), width=0.5)
    page.insert_text((72, 202), "A short note on the method", fontsize=9, fontname="hebo")
    for column in (72, 306):
        page.insert_textbox(fitz.Rect(column, 212, column + 217, 420), (_TEXT + " ") * 6, fontsize=9)
    page.draw_line((72, 426), (523, 426), width=0.8)
    assert _tables(_tag(document, tmp_path)) == []


def test_a_bulleted_list_and_a_reference_list_are_no_tables(tmp_path):
    document, page = _page()
    page.insert_text((72, 190), "Table 2: Things we learned (see the list below).", fontsize=9)
    for index in range(4):
        page.insert_text((80, 212 + 14 * index), "•", fontsize=9)
        page.insert_text((100, 212 + 14 * index), f"Point number {index + 1} of what we learned", fontsize=9)
    page.insert_text((72, 300), "References", fontsize=12, fontname="hebo")
    page.draw_line((72, 306), (523, 306), width=0.5)
    for index in range(4):
        page.insert_text((72, 322 + 14 * index), f"[{index + 1}]", fontsize=9)
        page.insert_text((100, 322 + 14 * index), f"A. Author and B. Author. 202{index}. A paper title. In Proc.",
                         fontsize=9)
    page.draw_line((72, 380), (523, 380), width=0.5)
    page.draw_line((72, 384), (523, 384), width=0.5)
    out = _tag(document, tmp_path)
    assert _tables(out) == []
    with pikepdf.open(out) as pdf:
        assert "/L" in str([kid.S for kid in _kids(_kids(pdf.Root.StructTreeRoot)[0])])


def test_a_chart_with_grid_lines_and_aligned_labels_is_no_table(tmp_path):
    document, page = _page()
    page.insert_text((72, 190), "Table 3: Scores of the methods (chart).", fontsize=9)
    for index, name in enumerate(("Baseline", "Rules only", "Vision model", "Ours")):
        y = 210 + 26 * index
        page.draw_line((70, y - 4), (440, y - 4), color=(0.6, 0.6, 0.6), width=0.5)         # grid lines
        page.insert_text((72, y + 12), name, fontsize=9)
        page.draw_rect(fitz.Rect(160, y, 160 + 60 * (index + 1), y + 16), color=None, fill=(0.1, 0.3, 0.6))
        page.insert_text((170 + 60 * (index + 1), y + 12), f"0.{70 + 5 * index}", fontsize=9)
    page.draw_line((70, 310), (440, 310), color=(0.6, 0.6, 0.6), width=0.5)
    assert _tables(_tag(document, tmp_path)) == []
