"""1.2.2: headings set into the start of a paragraph, author names under the title, and section
numbers set apart from their title."""

from __future__ import annotations

from pathlib import Path

import pikepdf
import pymupdf as fitz

from pdfaccessguru.pipeline.transaction import compare_pages
from pdfaccessguru.tagging.builder import tag_document
from pdfaccessguru.tagging.layout import _person_names, analyse

TEXT = ["the studies we found cover children and adults, and most of them were small",
        "pilot studies with fewer than twenty people taking part in them overall."]


def _run_in(page, top: float, lead: str, lead_font: str = "heit", lines: list[str] = TEXT) -> float:
    """A paragraph whose first words are set in another font ("Age Group." in italic)."""
    page.insert_text((72, top), lead, fontsize=10, fontname=lead_font)
    page.insert_text((72 + fitz.get_text_length(lead + " ", fontname=lead_font, fontsize=10), top), lines[0],
                     fontsize=10, fontname="helv")
    for line in lines[1:]:
        top += 13.5
        page.insert_text((72, top), line, fontsize=10, fontname="helv")
    return top + 24


def _tags(source: Path, target: Path) -> list[tuple[str, str]]:
    """Tag a file (the pages must look the same); returns (tag, text) of the Document's children."""
    before = source.read_bytes()
    with pikepdf.open(source) as pdf:
        tag_document(pdf)
        pdf.save(target)
    assert compare_pages(before, str(target), compare_all=True, check_text=True) is None
    with pikepdf.open(target) as pdf:
        kids = pdf.Root.StructTreeRoot.K[0].K
        return [str(kid.S) for kid in kids if isinstance(kid, pikepdf.Dictionary)]


def _items(path: Path) -> list:
    with fitz.open(path) as pdf:
        return [item for page in analyse(pdf) for item in page]


def test_headings_set_into_a_paragraph_get_a_heading_of_their_own(tmp_path):
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    page.insert_text((72, 70), "1 Results", fontsize=14, fontname="hebo")
    top = _run_in(page, 100, "Age Group.")
    top = _run_in(page, top, "Type of Technology:")
    top = _run_in(page, top, "Note:")                                 # a label, no heading
    top = _run_in(page, top, "Nature", lines=["published the first of these studies in 2019, and the",
                                              "others followed in the years after that one."])
    document.save(tmp_path / "in.pdf")

    items = [item for item in _items(tmp_path / "in.pdf") if item.kind in ("H", "P")]
    texts = [(item.kind, item.text[:24]) for item in items]
    assert texts[:5] == [("H", "1 Results"), ("H", "Age Group"), ("P", TEXT[0][:24]),
                         ("H", "Type of Technology"), ("P", TEXT[0][:24])]
    assert ("P", "Note: " + TEXT[0][:18]) in texts
    assert any(kind == "P" and text.startswith("Nature published") for kind, text in texts)
    levels = [item.level for item in items if item.kind == "H"]
    assert levels == [1, 2, 2]

    tags = _tags(tmp_path / "in.pdf", tmp_path / "out.pdf")
    assert tags[:5] == ["/H1", "/H2", "/P", "/H2", "/P"]


def test_a_single_bold_start_is_no_heading_style(tmp_path):
    """One paragraph that starts with bold words: the document does not use it as a heading style."""
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    page.insert_text((72, 70), "1 Results", fontsize=14, fontname="hebo")
    _run_in(page, 100, "Important finding.", lead_font="hebo")
    document.save(tmp_path / "in.pdf")
    kinds = [item.kind for item in _items(tmp_path / "in.pdf") if item.kind in ("H", "P")]
    assert kinds == ["H", "P"]


def test_author_names_under_the_title_are_text(tmp_path):
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    page.insert_text((72, 70), "Assistive Technologies for Everyone", fontsize=18, fontname="hebo")
    for top, name in ((100, "Leona Holloway"), (125, "Thanh-Toan Do"), (150, "Kim Marriott")):
        page.insert_text((72, top), name, fontsize=12, fontname="helv")
    page.insert_text((72, 185), "ABSTRACT", fontsize=11, fontname="hebo")
    page.insert_text((72, 205), "We looked at many tools and found that most of them help.", fontsize=10, fontname="helv")
    page.insert_text((72, 230), "1 INTRODUCTION", fontsize=11, fontname="hebo")
    page.insert_text((72, 250), "Tools are needed by many people in many places every day.", fontsize=10, fontname="helv")
    document.save(tmp_path / "in.pdf")
    kinds = {item.text: item.kind for item in _items(tmp_path / "in.pdf")}
    assert kinds["Assistive Technologies for Everyone"] == "H"
    for name in ("Leona Holloway", "Thanh-Toan Do", "Kim Marriott"):
        assert all(kind == "P" for text, kind in kinds.items() if name in text)
    assert kinds["ABSTRACT"] == kinds["1 INTRODUCTION"] == "H"


def test_a_title_and_one_subtitle_stay_headings(tmp_path):
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    page.insert_text((72, 70), "Annual Report", fontsize=20, fontname="hebo")
    page.insert_text((72, 100), "Public Transport Services", fontsize=14, fontname="hebo")
    page.insert_text((72, 140), "1 Introduction", fontsize=12, fontname="hebo")
    page.insert_text((72, 160), "Tools are needed by many people in many places every day.", fontsize=10, fontname="helv")
    document.save(tmp_path / "in.pdf")
    kinds = {item.text: item.kind for item in _items(tmp_path / "in.pdf")}
    assert kinds["Public Transport Services"] == "H"


def test_person_names():
    assert _person_names("Leona Holloway") == 1
    assert _person_names("J. A. Smith∗, Ann Lee and Bo Li") == 3
    assert _person_names("Ludwig van Beethoven") == 1
    assert _person_names("CCS CONCEPTS") == 0
    assert _person_names("1 Introduction") == 0
    assert _person_names("Results") == 0
    assert _person_names("Table of contents and more things here today") == 0


def test_a_section_number_set_apart_joins_its_title(tmp_path):
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    page.insert_text((72, 70), "6 Discussion", fontsize=12, fontname="hebo")
    page.insert_text((72, 90), "Tools are needed by many people in many places every day.", fontsize=10, fontname="helv")
    page.insert_text((72, 120), "6.1", fontsize=12, fontname="hebo")
    page.insert_text((110, 120), "What are the Similarities and Differences in", fontsize=12, fontname="hebo")
    page.insert_text((110, 135), "Needs Between the Groups?", fontsize=12, fontname="hebo")
    page.insert_text((72, 160), "Tools are needed by many people in many places every day.", fontsize=10, fontname="helv")
    document.save(tmp_path / "in.pdf")
    headings = [(item.text, item.level) for item in _items(tmp_path / "in.pdf") if item.kind == "H"]
    assert headings[1][0].startswith("6.1 What are the Similarities")
    assert headings[1][0].endswith("Between the Groups?")
    assert [level for _, level in headings] == [1, 2]
