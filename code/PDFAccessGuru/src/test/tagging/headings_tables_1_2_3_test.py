"""1.2.3: run-in headings with their number set apart, emphasis that is no heading, affiliations,
appendix levels, the body size of papers with long small-type references, and content of a placed
picture inside a table area."""

from __future__ import annotations

from pathlib import Path

import pikepdf
import pymupdf as fitz

from pdfaccessguru.pipeline.transaction import compare_pages
from pdfaccessguru.tagging.builder import tag_document
from pdfaccessguru.tagging.layout import _person_names, _same_family, analyse

TEXT = ["the studies we found cover children and adults, and most of them were small",
        "pilot studies with fewer than twenty people taking part in them overall."]


def _paragraph(page, top: float, lead: str = "", lead_font: str = "tiit", number: str = "",
               rest_font: str = "helv") -> float:
    """A paragraph, optionally starting with words in another font, and a number left of them."""
    x = 72
    if number:
        page.insert_text((x, top), number, fontsize=10, fontname=lead_font)
        x += 36
    if lead:
        page.insert_text((x, top), lead, fontsize=10, fontname=lead_font)
        x += fitz.get_text_length(lead + " ", fontname=lead_font, fontsize=10)
    page.insert_text((x, top), TEXT[0], fontsize=10, fontname=rest_font)
    page.insert_text((72, top + 13.5), TEXT[1], fontsize=10, fontname="helv")
    return top + 38


def _items(document: fitz.Document, tmp_path: Path) -> list:
    document.save(tmp_path / "in.pdf")
    with fitz.open(tmp_path / "in.pdf") as pdf:
        return [item for page in analyse(pdf) for item in page]


def _headings(items) -> list[tuple[str, int]]:
    return [(item.text, item.level) for item in items if item.kind == "H"]


def test_a_run_in_heading_with_its_number_set_apart(tmp_path):
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    page.insert_text((72, 70), "4.1 Results", fontsize=12, fontname="hebo")
    top = _paragraph(page, 100, number="4.1.1", lead="Quantitative Results.")
    _paragraph(page, top, number="4.1.2", lead="Qualitative Results.")
    texts = [item.text for item in _items(document, tmp_path) if item.kind == "H"]
    assert texts == ["4.1 Results", "4.1.1 Quantitative Results", "4.1.2 Qualitative Results"]


def test_emphasis_in_the_text_font_is_no_heading_when_headings_have_a_typeface(tmp_path):
    """Run-in headings in Times italic; bold words of the Helvetica text and a lead in the text font
    itself (before an italic book title in a reference) stay text."""
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    page.insert_text((72, 70), "1 Results", fontsize=12, fontname="hebo")
    top = _paragraph(page, 100, lead="Quantitative Results.")
    top = _paragraph(page, top, lead="Qualitative Results.")
    top = _paragraph(page, top, lead="Phase 1.", lead_font="hebo")
    top = _paragraph(page, top, lead="Phase 2.", lead_font="hebo")
    top = _paragraph(page, top, lead="Visually Impaired.", lead_font="helv", rest_font="heit")
    _paragraph(page, top, lead="Mental Models.", lead_font="helv", rest_font="heit")
    texts = [item.text for item in _items(document, tmp_path) if item.kind == "H"]
    assert texts == ["1 Results", "Quantitative Results", "Qualitative Results"]


def test_same_family():
    assert _same_family("LinLibertineTB", "LinLibertineT")
    assert _same_family("ABCDEF+Arial-BoldMT", "ArialMT")
    assert _same_family("Times-Italic", "Times-Roman")
    assert not _same_family("LinBiolinumTI", "LinLibertineT")
    assert not _same_family("Times-Italic", "Helvetica")


def test_names_with_symbols():
    assert _person_names("Sungho Lee ♭♮") == 1
    assert _person_names("Kyogu Lee ♭♮♯ †") == 1


def test_affiliations_after_the_author_names_are_text(tmp_path):
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    page.insert_text((72, 70), "Assistive Technologies for Everyone", fontsize=18, fontname="hebo")
    for top, line, size, font in ((105, "Leona Holloway", 12, "helv"), (135, "Department of Computer Science", 10, "hebo"),
                                  (165, "Kim Marriott", 12, "helv"), (195, "Monash University Melbourne", 10, "hebo")):
        page.insert_text((72, top), line, fontsize=size, fontname=font)
    page.insert_text((72, 230), "ABSTRACT", fontsize=11, fontname="hebo")
    page.insert_text((72, 250), "We looked at many tools and found that most of them help.", fontsize=10, fontname="helv")
    page.insert_text((72, 275), "1 INTRODUCTION", fontsize=11, fontname="hebo")
    page.insert_text((72, 295), "Tools are needed by many people in many places every day.", fontsize=10, fontname="helv")
    texts = [item.text for item in _items(document, tmp_path) if item.kind == "H"]
    assert texts == ["Assistive Technologies for Everyone", "ABSTRACT", "1 INTRODUCTION"]


def test_appendix_numbers_set_the_level(tmp_path):
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    top = 70
    for heading in ("1 Introduction", "1.1 Scope", "A Extended Related Work", "A.1 Toolkits", "A.2 Audio",
                    "B Usage Scenario"):
        page.insert_text((72, top), heading, fontsize=11, fontname="hebo")
        page.insert_text((72, top + 18), "Tools are needed by many people in many places every day.",
                         fontsize=10, fontname="helv")
        top += 45
    assert [level for _, level in _headings(_items(document, tmp_path))] == [1, 2, 1, 2, 2, 1]


def test_long_small_references_do_not_set_the_body_size(tmp_path):
    """A short line of 10 pt text stays text, also when the 7 pt references hold most of the words."""
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    page.insert_text((72, 70), "1 Introduction", fontsize=12, fontname="hebo")
    for index in range(4):
        page.insert_text((72, 95 + index * 13), TEXT[index % 2], fontsize=10, fontname="helv")
    page.insert_text((72, 160), "Tools for everyone and their families", fontsize=10, fontname="helv")
    page.insert_text((72, 190), "References", fontsize=12, fontname="hebo")
    for index in range(40):
        page.insert_text((72, 210 + index * 9), f"[{index + 1}] A. Author and B. Author. 2024. A long title of a "
                         f"paper about tools. In Proceedings of the conference, {index + 1}-{index + 9}.",
                         fontsize=7, fontname="helv")
    kinds = {item.text: item.kind for item in _items(document, tmp_path)}
    assert kinds["Tools for everyone and their families"] == "P"
    assert kinds["References"] == "H"


def _picture_with_old_marks(path: Path) -> None:
    """A one-page PDF with a chart label, its text inside an MCID mark of a tag tree that is not
    placed with it (as LaTeX does when it places a tagged PDF made by another program)."""
    document = fitz.open()
    page = document.new_page(width=300, height=150)
    page.insert_text((20, 40), "Chart label 2024", fontsize=10, fontname="helv")
    for x in range(20, 290, 30):
        page.draw_line((x, 60), (x, 140))
    document.save(path)
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        page = pdf.pages[0]
        ops = pikepdf.parse_content_stream(page)
        marked = [([pikepdf.Name("/NonStruct"), pikepdf.Dictionary(MCID=0)], pikepdf.Operator("BDC"))] + list(ops) \
            + [([], pikepdf.Operator("EMC"))]
        page.obj["/Contents"] = pdf.make_stream(pikepdf.unparse_content_stream(marked))
        pdf.save(path)


def test_a_placed_picture_keeps_no_old_marks_and_every_mark_has_a_tag(tmp_path):
    _picture_with_old_marks(tmp_path / "chart.pdf")
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    page.insert_text((72, 70), "1 Results", fontsize=12, fontname="hebo")
    page.insert_text((72, 95), TEXT[0], fontsize=10, fontname="helv")
    with fitz.open(tmp_path / "chart.pdf") as chart:
        page.show_pdf_page(fitz.Rect(72, 110, 372, 260), chart, 0)
    for y in (110, 160, 210, 260):                         # grid lines around it: found as a table
        page.draw_line((72, y), (372, y))
    for x in (72, 172, 272, 372):
        page.draw_line((x, 110), (x, 260))
    page.insert_text((72, 280), "Figure 1: Our chart.", fontsize=9, fontname="helv")
    document.save(tmp_path / "in.pdf")
    before = (tmp_path / "in.pdf").read_bytes()
    with pikepdf.open(tmp_path / "in.pdf") as pdf:
        tag_document(pdf)
        pdf.save(tmp_path / "out.pdf")
    assert compare_pages(before, str(tmp_path / "out.pdf"), compare_all=True, check_text=True) is None
    with pikepdf.open(tmp_path / "out.pdf") as pdf:
        page = pdf.pages[0]
        forms = [xobject for xobject in page.Resources.XObject.values() if xobject.get("/Subtype") == "/Form"]
        for form in forms:                                 # the old marks are gone
            assert not [op for operands, op in pikepdf.parse_content_stream(form) if str(op) == "BDC"]
        entry = pdf.Root.StructTreeRoot.ParentTree.Nums[1]
        mcids = [operands[1].MCID for operands, op in pikepdf.parse_content_stream(page)
                 if str(op) == "BDC" and isinstance(operands[1], pikepdf.Dictionary) and "/MCID" in operands[1]]
        assert mcids and all(entry[int(mcid)] is not None for mcid in mcids)   # every mark has its tag
