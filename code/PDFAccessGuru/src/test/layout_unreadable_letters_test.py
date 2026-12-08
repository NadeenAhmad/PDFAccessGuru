"""1.1.9: letters pdfplumber cannot read ("(cid:12)") are shown as MuPDF reads them; accents over letters are left out."""

import re

import pdfplumber
import pikepdf

from pdfaccessguru.pipeline.PDFAccessGuruCorrect.correctors.structure_repair.layout import Layout
from test.webapp_test import RESOURCES


def _shown(path, page_index=0):
    with pikepdf.open(path) as pdf, pdfplumber.open(path) as document:
        layout = Layout(pdf)
        layout._page(page_index)
        chars = document.pages[page_index].chars
        letter = layout._readable_letters(page_index, chars)
        return [letter(c) for c in chars if re.fullmatch(r"\(cid:\d+\)", c["text"])]


def test_a_font_without_unicode_names_is_read_with_mupdf():
    shown = _shown(RESOURCES / "Thesis_Set/BachelorThesis_HornPDFA_Edited.pdf")
    assert len(shown) > 100 and sum(1 for s in shown if s) / len(shown) > 0.8
    assert not any("cid" in s for s in shown)


def test_an_accent_drawn_over_a_letter_does_not_repeat_the_letter():
    shown = _shown(RESOURCES / "test_Set/functional_hyperlinks_FAILED_W3069372847_0.pdf")
    assert shown.count("e") == 0 and shown.count("B") == 0


def test_spaced_text_never_shows_cid_codes():
    path = RESOURCES / "Thesis_Set/BachelorThesis_HornPDFA_Edited.pdf"
    with pikepdf.open(path) as pdf:
        page = Layout(pdf)._page(0)
        if page is not None and page.spaced:
            assert not any("(cid:" in text for text in page.spaced.values())
