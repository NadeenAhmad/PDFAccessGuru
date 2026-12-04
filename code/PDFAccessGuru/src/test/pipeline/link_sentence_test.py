"""
1.1.8: link descriptions are made of whole words inside the link area, and a link whose text is only an address or
a word like "here" gets the sentence it stands in. Before, every letter that touched the link area counted, so the
bottom of the line above came in, cut where the area ended: "Seats are limited to 30 peo www.example.org/...".
"""

from __future__ import annotations

import pymupdf as fitz
import pikepdf

from pdfaccessguru.pipeline.PDFAccessGuruCorrect.correctors.descriptions.links import (
    describe_links,
    link_text_and_sentence,
)

URL = "https://www.example.org/course/signup"


def _page(lines: list[str], size: float = 12, leading: float = 15.1, top: float = 177.5):
    """A page with lines of text, set like a word processor: each line box touches the next one."""
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    for number, line in enumerate(lines):
        page.insert_text((67, top + size + number * leading), line, fontsize=size, fontname="helv")
    return document, page


def _link(page, area, uri: str = URL, quads=None) -> None:
    page.insert_link({"kind": fitz.LINK_URI, "from": fitz.Rect(area), "uri": uri})


def _describe(document, path) -> list[str]:
    document.save(path)
    with pikepdf.open(path) as pdf:
        describe_links(pdf)
        return [str(annotation.Contents) for page in pdf.pages for annotation in page.obj.get("/Annots", [])]


def test_a_link_area_touching_the_line_above_takes_none_of_its_letters_and_gets_its_sentence(tmp_path):
    # a course flyer: the address is the link; its area reaches a little into the line above
    document, page = _page(["Seats are limited to 30 people. Please sign up by 20 May 2027 on the course page:",
                            "www.example.org/course/signup. You will get a certificate after the last lesson."])
    address = page.search_for("www.example.org/course/signup")[0]
    _link(page, (address.x0, address.y0 - 1.5, address.x1 - 3, address.y1))    # touches the line above, cuts the end
    texts = _describe(document, tmp_path / "flyer.pdf")
    assert texts == ["Please sign up by 20 May 2027 on the course page: www.example.org/course/signup"]
    assert "peo" not in texts[0] and "Seats" not in texts[0]


def test_a_word_cut_by_the_link_area_is_taken_whole(tmp_path):
    document, page = _page(["Read the Annual report 2023 before the meeting."])
    words = page.search_for("Annual report 2023")[0]
    _link(page, (words.x0 + 2, words.y0, words.x1 - 6, words.y1), "https://example.com/report")
    assert _describe(document, tmp_path / "cut.pdf") == ["Annual report 2023 (link to example.com/report)"]


def test_a_link_called_here_gets_its_sentence(tmp_path):
    document, page = _page(["To download the annual report, click here. It has 40 pages."])
    _link(page, page.search_for("here")[0], "https://example.com/report.pdf")
    assert _describe(document, tmp_path / "here.pdf") == [
        "To download the annual report, click here (link to example.com/report.pdf)"]


def test_an_address_that_is_a_sentence_of_its_own_is_described_complete(tmp_path):
    # a reference list: the address stands after the last full stop of the entry; nothing is cut from it
    doi = "https://doi.org/10.1016/j.jclepro.2021.126789"
    document, page = _page(["Smith, J. (2021). Energy use in the glass industry. Journal of Cleaner Production,",
                            f"290, 126789. {doi}"])
    _link(page, page.search_for(doi)[0], doi)
    assert _describe(document, tmp_path / "reference.pdf") == [doi]


def test_a_link_over_two_lines_with_quadpoints_takes_only_its_own_words(tmp_path):
    document, page = _page(["The rules are explained in the guide on accessible",
                            "documents of the university, which everyone should read."])
    first = page.search_for("accessible")[0]
    second = page.search_for("documents")[0]
    _link(page, first | second, "https://example.org/guide")        # one area over both lines, as some programs do
    document.save(tmp_path / "two-lines.pdf")
    with pikepdf.open(tmp_path / "two-lines.pdf") as pdf:
        annotation = pdf.pages[0].obj.Annots[0]
        height = pdf.pages[0].mediabox[3]
        quads = []
        for box in (first, second):                                   # PDF coordinates: y from the bottom
            quads += [box.x0, height - box.y0, box.x1, height - box.y0, box.x0, height - box.y1, box.x1, height - box.y1]
        annotation["/QuadPoints"] = pikepdf.Array(quads)
        describe_links(pdf)
        assert str(annotation.Contents) == "accessible documents (link to example.org/guide)"


def test_the_sentence_leaves_out_a_list_bullet_and_stays_in_its_paragraph(tmp_path):
    document, page = _page(["• Website of the project: www.example.org/project"])
    _link(page, page.search_for("www.example.org/project")[0], "https://www.example.org/project")
    assert _describe(document, tmp_path / "bullet.pdf") == ["Website of the project: www.example.org/project"]


def test_the_review_page_shows_the_same_whole_words(tmp_path):
    document, page = _page(["Seats are limited to 30 people. Please sign up by 20 May 2027 on the course page:",
                            "www.example.org/course/signup. You will get a certificate after the last lesson."])
    address = page.search_for("www.example.org/course/signup")[0]
    _link(page, (address.x0, address.y0 - 1.5, address.x1 - 3, address.y1))
    document.save(tmp_path / "review.pdf")
    with pikepdf.open(tmp_path / "review.pdf") as pdf, fitz.open(tmp_path / "review.pdf") as opened:
        visible, sentence = link_text_and_sentence(opened[0], pdf.pages[0].obj.Annots[0])
    assert visible == "www.example.org/course/signup"
    assert sentence == "Please sign up by 20 May 2027 on the course page: www.example.org/course/signup"

    from pdfaccessguru.webapp import review
    with pikepdf.open(tmp_path / "review.pdf") as pdf, fitz.open(tmp_path / "review.pdf") as opened:
        annotation = pdf.pages[0].obj.Annots[0]
        context = review._annotation_context(opened, 1, annotation, annotation)
    assert context.startswith("Text on the page: Please sign up by 20 May 2027") and "peo " not in context


def test_a_link_without_text_hands_the_ai_the_text_next_to_it(tmp_path):
    document, page = _page(["Download the form here:"])
    end = page.search_for("here:")[0]
    _link(page, (end.x1 + 4, end.y0, end.x1 + 24, end.y1), "javascript:void(0)")   # an icon without text
    document.save(tmp_path / "icon.pdf")
    asked = []
    with pikepdf.open(tmp_path / "icon.pdf") as pdf:
        annotation = pdf.pages[0].obj.Annots[0]
        annotation["/A"] = pikepdf.Dictionary(S=pikepdf.Name.JavaScript, JS=pikepdf.String("void(0)"))
        describe_links(pdf, ask_ai=lambda link, number, nearby: asked.append(nearby) or "Download the form")
        assert str(annotation.Contents) == "Download the form"
    assert asked == ["Download the form here"]


def _to_page(page, area, target: int = 1) -> None:
    page.insert_link({"kind": fitz.LINK_GOTO, "from": fitz.Rect(area), "page": target})


def test_citation_numbers_are_described_by_their_number_not_by_the_word_before(tmp_path):
    document = fitz.open()
    for _ in range(3):
        document.new_page(width=595, height=842)
    page = document[0]
    page.insert_text((67, 100), "as shown before [1] and in", fontsize=11, fontname="helv")
    page.insert_text((67, 130), "the planet", fontsize=11, fontname="helv")
    end = page.search_for("planet")[0]
    page.insert_text((end.x1, 125), "1-4", fontsize=7, fontname="helv")          # set right after the word
    citation = page.search_for("[1]")[0]
    _to_page(page, (citation.x0 + 2, citation.y0, citation.x1 - 2, citation.y1))
    superscript = page.search_for("1-4")[0]
    _to_page(page, superscript, 2)                       # another place than [1]: not one link in two pieces
    page.insert_text((67, 160), "see the results in section 13 of this report", fontsize=11, fontname="helv")
    _to_page(page, page.search_for("13")[0], 2)
    texts = _describe(document, tmp_path / "citations.pdf")
    assert texts == ["[1] (link to page 2)", "1-4 (link to page 3)", "13 (link to page 3)"]


def test_an_address_in_a_page_header_gets_no_sentence(tmp_path):
    document, page = _page(["example-journal.org Journal of Examples November 2014 Volume 3, Number 17"])
    _link(page, page.search_for("example-journal.org")[0], "https://example-journal.org")
    assert _describe(document, tmp_path / "header.pdf") == ["example-journal.org"]


def test_an_email_address_is_described_by_itself(tmp_path):
    document, page = _page(["Corresponding author: Jane Doe, University of Examples, 70569 Stuttgart (jane.doe@example.org)."])
    _link(page, page.search_for("jane.doe@example.org")[0], "mailto:jane.doe@example.org")
    assert _describe(document, tmp_path / "mail.pdf") == ["(jane.doe@example.org)"]


def test_a_figure_number_keeps_its_part_letter(tmp_path):
    document = fitz.open()
    for _ in range(3):
        document.new_page(width=595, height=842)
    page = document[0]
    page.insert_text((67, 100), "as Figure 2b shows", fontsize=11, fontname="helv")
    number = page.search_for("2b")[0]
    _to_page(page, (number.x0, number.y0, number.x0 + 0.55 * number.width, number.y1), 2)   # the link is on "2" only
    assert _describe(document, tmp_path / "figure.pdf") == ["2b (link to page 3)"]
