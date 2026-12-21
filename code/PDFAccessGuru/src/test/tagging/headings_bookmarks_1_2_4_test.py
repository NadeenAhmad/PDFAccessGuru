"""1.2.4: text drawn right after a run-in heading in one operator, headings set together in one block,
section numbers set apart, run-in styles of slightly different size, the document's bookmarks, PDF 2.0
files (PDF/UA-2 rules), and the file snapshot of the meaning check."""

from __future__ import annotations

import io
from pathlib import Path

import pikepdf
import pymupdf as fitz

from pdfaccessguru.pipeline.transaction import compare_pages
from pdfaccessguru.tagging.builder import tag_document
from pdfaccessguru.tagging.layout import _style, analyse

TEXT = ["the studies we found cover children and adults, and most of them were small",
        "pilot studies with fewer than twenty people taking part in them overall."]
BODY = "Tools are needed by many people in many places every day and in every country."


def _items(document: fitz.Document, tmp_path: Path) -> list:
    document.save(tmp_path / "in.pdf")
    with fitz.open(tmp_path / "in.pdf") as pdf:
        return [item for page in analyse(pdf) for item in page]


def _headings(items) -> list[tuple[str, int]]:
    return [(item.text, item.level) for item in items if item.kind == "H"]


def _run_in_page(path: Path) -> None:
    """Two paragraphs that start with a run-in heading; the text after it is drawn by one TJ that first
    moves on past the heading (as LaTeX writes it)."""
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    page.insert_text((72, 70), "1 Results", fontsize=12, fontname="hebo")
    document.save(path)
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        page = pdf.pages[0]
        fonts = page.Resources.get("/Font") or pikepdf.Dictionary()
        fonts["/FI"] = pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1,
                                         BaseFont=pikepdf.Name("/Times-Italic"))
        fonts["/FR"] = pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1,
                                         BaseFont=pikepdf.Name("/Helvetica"))
        page.Resources["/Font"] = fonts
        stream = b""
        for top, lead in ((742, "Quantitative Results."), (700, "Qualitative Results.")):
            end = 72 + fitz.get_text_length(lead, fontname="tiit", fontsize=10)    # where the heading ends
            stream += (f"BT /FI 10 Tf 1 0 0 1 72 {top} Tm ({lead}) Tj ET\n"
                       f"BT /FR 10 Tf 1 0 0 1 {end:.2f} {top} Tm [-382 ({TEXT[0]})] TJ ET\n"
                       f"BT /FR 10 Tf 1 0 0 1 72 {top - 13.5} Tm ({TEXT[1]}) Tj ET\n").encode()
        page.contents_add(pdf.make_stream(stream))
        pdf.save(path)


def test_text_after_a_run_in_heading_belongs_to_the_paragraph(tmp_path):
    _run_in_page(tmp_path / "in.pdf")
    before = (tmp_path / "in.pdf").read_bytes()
    with pikepdf.open(tmp_path / "in.pdf") as pdf:
        tag_document(pdf)
        pdf.save(tmp_path / "out.pdf")
    assert compare_pages(before, str(tmp_path / "out.pdf"), compare_all=True, check_text=True) is None
    with pikepdf.open(tmp_path / "out.pdf") as pdf:
        page = pdf.pages[0]
        owners = pdf.Root.StructTreeRoot.ParentTree.Nums[1]
        mcid = None
        for operands, operator in pikepdf.parse_content_stream(page):
            if str(operator) == "BDC" and isinstance(operands[1], pikepdf.Dictionary) and "/MCID" in operands[1]:
                mcid = int(operands[1].MCID)
            if str(operator) == "TJ" and "the studies we found" in "".join(
                    str(part) for part in operands[0] if isinstance(part, pikepdf.String)):
                assert str(owners[mcid].S) == "/P"          # not the heading before it
        tags = [str(kid.S) for kid in pdf.Root.StructTreeRoot.K[0].K if isinstance(kid, pikepdf.Dictionary)]
        assert tags[:5] == ["/H1", "/H2", "/P", "/H2", "/P"]


def test_a_numbered_heading_under_a_heading_in_one_block_is_a_heading_of_its_own(tmp_path):
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    page.insert_text((72, 70), "1 Introduction", fontsize=11, fontname="hebo")
    page.insert_text((72, 88), BODY, fontsize=10, fontname="helv")
    page.insert_text((72, 120), "2 Related Work\n2.1 Volunteer and Automatic Descriptions", fontsize=11, fontname="hebo")
    page.insert_text((72, 160), BODY, fontsize=10, fontname="helv")
    assert _headings(_items(document, tmp_path)) == [("1 Introduction", 1), ("2 Related Work", 1),
                                                      ("2.1 Volunteer and Automatic Descriptions", 2)]


def test_section_numbers_and_appendix_letters_set_apart_join_their_title(tmp_path):
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    top = 70
    for number, title in (("1", "Introduction"), ("2", "Related Work"), ("A", "Appendix"), ("A.1", "Survey Demographics")):
        page.insert_text((72, top), number, fontsize=11, fontname="hebo")
        page.insert_text((100, top), title, fontsize=11, fontname="hebo")
        page.insert_text((72, top + 18), BODY, fontsize=10, fontname="helv")
        top += 45
    assert _headings(_items(document, tmp_path)) == [("1 Introduction", 1), ("2 Related Work", 1),
                                                      ("A Appendix", 1), ("A.1 Survey Demographics", 2)]


def test_run_in_styles_of_slightly_different_size_are_one_style():
    assert _style("LinBiolinumTI|8.9") == _style("LinBiolinumTI|9.1")
    assert _style("LinBiolinumTI|9.0") != _style("LinBiolinumTI|10.0")


def _with_bookmarks(document: fitz.Document, toc: list) -> fitz.Document:
    document.set_toc(toc)
    return document


def test_bookmarks_turn_front_matter_and_chart_labels_into_text(tmp_path):
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    page.insert_text((72, 60), "Assistive Technologies for Everyone", fontsize=18, fontname="hebo")
    page.insert_text((72, 95), "Department of Computer Science", fontsize=11, fontname="tibo")
    page.insert_text((72, 120), "Monash University Melbourne", fontsize=11, fontname="tibo")
    page.insert_text((72, 160), "Abstract", fontsize=11, fontname="hebo")
    page.insert_text((72, 178), BODY, fontsize=10, fontname="helv")
    page.insert_text((72, 210), "1 Introduction", fontsize=11, fontname="hebo")
    page.insert_text((72, 228), BODY, fontsize=10, fontname="helv")
    page.insert_text((72, 260), "Results Overview", fontsize=14, fontname="cobo")      # a label in a chart
    page.insert_text((72, 278), BODY, fontsize=10, fontname="helv")
    page.insert_text((72, 310), "1.1 Scope", fontsize=11, fontname="hebo")
    page.insert_text((72, 328), BODY, fontsize=10, fontname="helv")
    page.insert_text((72, 360), "Limitations", fontsize=10, fontname="helv")             # text, but a bookmark
    page.insert_text((72, 378), BODY, fontsize=10, fontname="helv")
    _with_bookmarks(document, [[1, "Abstract", 1], [1, "1 Introduction", 1], [2, "1.1 Scope", 1],
                               [2, "Limitations", 1]])
    texts = [text for text, _ in _headings(_items(document, tmp_path))]
    assert texts == ["Assistive Technologies for Everyone", "Abstract", "1 Introduction", "1.1 Scope", "Limitations"]


def test_without_bookmarks_nothing_changes(tmp_path):
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    page.insert_text((72, 60), "Assistive Technologies for Everyone", fontsize=18, fontname="hebo")
    page.insert_text((72, 160), "Abstract", fontsize=11, fontname="hebo")
    page.insert_text((72, 178), BODY, fontsize=10, fontname="helv")
    page.insert_text((72, 260), "Results Overview", fontsize=14, fontname="cobo")
    page.insert_text((72, 278), BODY, fontsize=10, fontname="helv")
    texts = [text for text, _ in _headings(_items(document, tmp_path))]
    assert "Results Overview" in texts


def test_pdfua2_rules_get_the_numbers_of_the_fixes():
    from pdfaccessguru.model.verapdf_violation import VeraPdfViolation
    from pdfaccessguru.pipeline.PDFAccessGuruDetect.verapdf.pdfua2_rules import translate
    from pdfaccessguru.pipeline.PDFAccessGuruDetect.verapdf.verapdf_runner import VeraPdfFindings, rule_counts

    def finding(rule_id):
        clause, _, number = rule_id.rpartition("-")
        return VeraPdfViolation(rule_id, clause, number, "", "root", "")
    findings = VeraPdfFindings([finding("8.2.1-1"), finding("8.2.2-1"), finding("8.8-2"), finding("6.2-1")],
                               {"8.2.2-1": 2640, "8.8-2": 162})
    translate(findings)
    assert [item.rule_id for item in findings] == ["7.1-11", "7.1-3", "UA2:8.8-2", "6.2-1"]
    assert rule_counts(findings)["7.1-3"] == 2640 and rule_counts(findings)["UA2:8.8-2"] == 162


def test_pdfua_identification_of_a_pdf_2_file_is_part_2(tmp_path):
    from pdfaccessguru.pipeline.PDFAccessGuruCorrect.correctors.syntax.syntax_correctors_1_aran_moradi.pdfua_identification import (
        write_pdfua_identification,
    )
    document = fitz.open()
    document.new_page()
    document.save(tmp_path / "in.pdf")
    for version, part, rev in (("1.7", "1", None), ("2.0", "2", "2024")):
        with pikepdf.open(tmp_path / "in.pdf") as pdf:
            with pdf.open_metadata() as meta:
                meta["dc:title"] = "A"
            pdf.save(tmp_path / f"{version}.pdf", force_version=version)
        with pikepdf.open(tmp_path / f"{version}.pdf") as pdf:
            write_pdfua_identification(pdf.Root.Metadata, pdf)
            xmp = pdf.Root.Metadata.read_bytes().decode()
        assert f">{part}</pdfuaid:part>" in xmp
        assert (f">{rev}</pdfuaid:rev>" in xmp) if rev else "pdfuaid:rev" not in xmp


def test_texts_always_have_a_file_snapshot(tmp_path):
    """A second Layout of the same document gets its pages from the cache: it still saves the file when its
    text is read (the meaning check read an empty file before: "page 0 not in document")."""
    from pdfaccessguru.pipeline.PDFAccessGuruCorrect.correctors.structure_repair.layout import Layout
    from pdfaccessguru.webapp.review import Texts

    document = fitz.open()
    document.new_page().insert_text((72, 72), BODY, fontsize=10)
    with pikepdf.open(io.BytesIO(document.tobytes())) as pdf:
        Layout(pdf)._page(0)
        texts = Texts(pdf)
        texts._page(0)
        assert texts._data
        with fitz.open(stream=texts._data, filetype="pdf") as copy:
            assert copy.page_count == 1
