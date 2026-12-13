"""1.2: fixes from user feedback: problem counts of very long check reports, a tag tree without its parent tree,
fonts whose letters other programs cannot read, the title block, fixed and new problems, the review page, progress."""

from __future__ import annotations

import importlib
import io
import re

import pikepdf
import pymupdf as fitz
import pytest
from pikepdf import Array, Dictionary, Name, String

from pdfaccessguru.external_tools import find_verapdf
from pdfaccessguru.model.verapdf_violation import VeraPdfViolation
from pdfaccessguru.pipeline.PDFAccessGuruDetect.verapdf import verapdf_runner
from pdfaccessguru.pipeline.PDFAccessGuruDetect.verapdf.verapdf_runner import (
    VeraPdfFindings, merge_findings, parse_report, per_rule_limit, rule_counts, total_count,
)

title_module = importlib.import_module(
    "pdfaccessguru.pipeline.PDFAccessGuruCorrect.correctors.syntax."
    "syntax_correctors_2_siju_li.7_1_t09_missing_metadata_stream_dc_title")
figure_module = importlib.import_module(
    "pdfaccessguru.pipeline.PDFAccessGuruCorrect.correctors.syntax."
    "syntax_correctors_5_brian_karle.7_3_t01_figure_structure_alternate_description_missing")
actual_text_module = importlib.import_module(
    "pdfaccessguru.pipeline.PDFAccessGuruCorrect.correctors.syntax."
    "syntax_correctors_3_robin_hart.7_2_t21_natural_language_actual_text_attribute_undefined")

needs_verapdf = pytest.mark.skipif(find_verapdf() is None, reason="veraPDF is not installed")


def _finding(rule_id: str, context: str = "root") -> VeraPdfViolation:
    clause, number = rule_id.rsplit("-", 1)
    return VeraPdfViolation(rule_id, clause, number, "", context, "")


# --- veraPDF lists at most about 10,000 problems ---------------------------------------------------------------

_REPORT = """<report><jobs><job><validationReport><details>
<rule clause="7.1" testNumber="3" status="failed" failedChecks="5">
  <check status="failed"><context>a</context></check><check status="failed"><context>b</context></check></rule>
<rule clause="7.3" testNumber="1" status="failed" failedChecks="3">
  <check status="failed"><context>f</context></check></rule>
</details></validationReport></job></jobs></report>"""


def test_the_real_number_of_each_rule_counts_also_when_veraPDF_lists_fewer():
    findings = parse_report(_REPORT)
    assert len(findings) == 3
    assert rule_counts(findings) == {"7.1-3": 5, "7.3-1": 3}
    assert total_count(findings) == 8 and findings.cut_short
    assert rule_counts([_finding("7.1-3")]) == {"7.1-3": 1}           # plain lists as before


def test_a_cut_short_report_is_checked_again_with_a_limit_per_rule(monkeypatch):
    second = """<report><details>
<rule clause="7.1" testNumber="3" status="failed" failedChecks="5"><check status="failed"><context>a</context></check></rule>
<rule clause="7.3" testNumber="1" status="failed" failedChecks="3">
  <check status="failed"><context>f</context></check><check status="failed"><context>g</context></check>
  <check status="failed"><context>h</context></check></rule></details></report>"""
    calls = []

    def run(path, flavour, cancel=None, per_rule=-1):
        calls.append(per_rule)
        return _REPORT if per_rule == -1 else second

    monkeypatch.setattr(verapdf_runner, "_run_verapdf", run)
    monkeypatch.setattr(verapdf_runner, "verify_pdf_path", lambda path: None)
    findings = verapdf_runner.run_verapdf("file.pdf")
    assert calls[0] == -1 and calls[1] > 0
    contexts = {(finding.rule_id, finding.context) for finding in findings}
    assert contexts == {("7.1-3", "a"), ("7.1-3", "b"), ("7.3-1", "f"), ("7.3-1", "g"), ("7.3-1", "h")}
    assert rule_counts(findings) == {"7.1-3": 5, "7.3-1": 3}


def test_the_limit_per_rule_keeps_small_rules_complete():
    limit = per_rule_limit({"7.1-3": 17334, "7.2-34": 15494, "7.3-1": 36, "7.18.1-2": 228}, 9000)
    assert 36 + 228 + 2 * limit <= 9000 and limit > 4000
    assert per_rule_limit({"7.3-1": 36}, 9000) == 36
    merged = merge_findings(VeraPdfFindings([_finding("7.1-3", "x")] * 3, {"7.1-3": 9}),
                            VeraPdfFindings([_finding("7.1-3", "y")], {"7.1-3": 9}))
    assert len(merged) == 3 and rule_counts(merged)["7.1-3"] == 9


def test_fixes_are_judged_by_the_real_numbers():
    from pdfaccessguru.pipeline.stages import stage_of
    from pdfaccessguru.pipeline.transaction import judge_fix

    # listed: 7.2-34 disappeared and 7.1-3 took its place in veraPDF's list; really, 7.1-3 stayed the same
    before = VeraPdfFindings([_finding("7.2-34")] * 4 + [_finding("7.1-3")] * 2, {"7.2-34": 10, "7.1-3": 10})
    after = VeraPdfFindings([_finding("7.1-3")] * 6, {"7.1-3": 10})
    verdict = judge_fix("7.2-34", stage_of("7.2-34"), before, after, b"", "unused.pdf")
    assert verdict.keep and verdict.fixed == 10 and verdict.revealed == 0


# --- fixed and new problems --------------------------------------------------------------------------------------

def test_fixed_and_new_problems_are_counted_apart():
    from pdfaccessguru.pipeline.reporting.summary import build_detection_phase_summary, build_verification_phase_summary
    from pdfaccessguru.reporting import build_report_metrics
    from pdfaccessguru.reporting.customer_report import build_customer_report_markdown

    before = VeraPdfFindings([_finding("7.2-34")] * 2 + [_finding("7.1-3")], {"7.2-34": 4000, "7.1-3": 100})
    after = [_finding("7.1-3")] * 103
    detection = build_detection_phase_summary(before)
    verification = build_verification_phase_summary(after, detection)
    data = verification.to_dict()
    assert detection.total_detected_violations == 4100
    assert data["total_corrected_violations"] == 3997                  # the old key: the difference, as before
    assert data["total_fixed_violations"] == 4000 and data["total_new_violations"] == 3
    report = {"pdf_path": "a.pdf", "output_path": "a_accessible.pdf", "phases": [
        {"name": "detection", "summary": detection.to_dict()}, {"name": "verification", "summary": data}]}
    metrics = build_report_metrics(report)
    assert metrics.fixed_count == 4000 and metrics.new_count == 3 and metrics.corrected_count == 3997
    english = build_customer_report_markdown(report, language="en")
    assert "- Problems fixed: 4000" in english and "- New problems that appeared while fixing: 3 (" in english
    german = build_customer_report_markdown(report, language="de")
    assert "- Behobene Probleme: 4000" in german and "- Neue Probleme, die beim Beheben aufgetaucht sind: 3 (" in german


def test_old_reports_without_the_new_keys_still_work():
    from pdfaccessguru.reporting import build_report_metrics

    report = {"phases": [{"name": "detection", "summary": {"total_detected_violations": 5,
                                                           "violations_by_name": {"a": 5}}},
                         {"name": "verification", "summary": {"total_detected_violations": 2,
                                                              "violations_by_name": {"a": 1, "b": 1}}}]}
    metrics = build_report_metrics(report)
    assert metrics.fixed_count == 4 and metrics.new_count == 1


# --- a tag tree without its parent tree (Word on a Mac) -------------------------------------------------------------

def _quartz_like_pdf(path) -> None:
    """One page whose text is marked with MCIDs and named by the tag tree, but with no parent tree, no
    /StructParents and no document language (as Word writes it on a Mac)."""
    pdf = pikepdf.new()
    pdf.add_blank_page(page_size=(595, 842))
    page = pdf.pages[0]
    font = pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name.Helvetica,
                                        Encoding=Name.WinAnsiEncoding))
    page.obj.Resources = Dictionary(Font=Dictionary(F1=font))
    lines = ["Der Garten hinter dem Haus ist im Sommer voller Blumen und wird jeden Abend gegossen.",
             "Im Herbst sammeln die Kinder die bunten Blätter und bauen daraus kleine Häuser für Igel."]
    content = b""
    for mcid, line in enumerate(lines):
        content += (f"/P <</MCID {mcid}>> BDC BT /F1 11 Tf 72 {760 - 20 * mcid} Td ({line}) Tj ET EMC\n").encode()
    page.obj.Contents = pdf.make_stream(content)
    root = pdf.make_indirect(Dictionary(Type=Name.StructTreeRoot))
    document = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.Document, P=root))
    paragraphs = [pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.P, P=document, Pg=page.obj, K=mcid))
                  for mcid in range(len(lines))]
    document.K = Array(paragraphs)
    root.K = document
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = Dictionary(Marked=True)
    pdf.save(path)


def test_the_parent_tree_is_rebuilt_from_the_tag_tree(tmp_path):
    from pdfaccessguru.pipeline.PDFAccessGuruCorrect.correctors.structure_repair.parent_tree import rebuild_parent_tree

    _quartz_like_pdf(tmp_path / "in.pdf")
    with pikepdf.open(tmp_path / "in.pdf") as pdf:
        assert rebuild_parent_tree(pdf) == 2
        key = int(pdf.pages[0].obj.StructParents)
        nums = pdf.Root.StructTreeRoot.ParentTree.Nums
        owners = nums[list(nums).index(key) + 1]
        assert [str(owner.S) for owner in owners] == ["/P", "/P"]
        assert rebuild_parent_tree(pdf) == 0                           # a file with a parent tree is left alone


@needs_verapdf
def test_setting_the_language_never_makes_content_untagged(tmp_path):
    """The language fix only sets /Lang; with the parent tree rebuilt no content is untagged before or after."""
    from pdfaccessguru.pipeline.PDFAccessGuruCorrect.correctors.structure_repair.parent_tree import rebuild_parent_tree

    _quartz_like_pdf(tmp_path / "in.pdf")
    before = rule_counts(verapdf_runner.run_verapdf(str(tmp_path / "in.pdf")))
    assert before["7.1-3"] >= 2 and before["7.2-34"] >= 2
    with pikepdf.open(tmp_path / "in.pdf") as pdf:
        rebuild_parent_tree(pdf)
        pdf.save(tmp_path / "tree.pdf")
    with pikepdf.open(tmp_path / "tree.pdf") as pdf:
        language = actual_text_module._determine_language_code(None, pdf)
        assert language.startswith("de")                                # from the text, not the "en-US" default
        pdf.Root.Lang = String(language)
        pdf.save(tmp_path / "lang.pdf")
    after = rule_counts(verapdf_runner.run_verapdf(str(tmp_path / "lang.pdf")))
    assert after["7.1-3"] == 0 and after["7.2-34"] == 0
    assert all(after[rule] <= before[rule] for rule in after)


@needs_verapdf
def test_a_partly_tagged_file_without_parent_tree_gets_better_in_every_rule(tmp_path, monkeypatch):
    from pdfaccessguru.pipeline.pipeline import run_pipeline

    monkeypatch.setenv("PDFACCESSGURU_AI", "none")
    _quartz_like_pdf(tmp_path / "in.pdf")
    report = run_pipeline(str(tmp_path / "in.pdf"), str(tmp_path / "out.pdf"))
    phases = {phase["name"]: phase.get("summary") for phase in report["phases"] if phase.get("summary")}
    before, after = phases["detection"]["violations_by_name"], phases["verification"]["violations_by_name"]
    assert "content-neither-artifact-nor-tagged-content" in before
    assert "content-neither-artifact-nor-tagged-content" not in after
    assert all(count <= before.get(name, 0) for name, count in after.items())


# --- fonts whose letters other programs cannot read ("(cid:12)") ---------------------------------------------------

def _cff_font(names: list[str]) -> bytes:
    """A small CFF (Type 1C) font program whose built-in encoding puts these glyphs at codes 10, 11, ..."""
    from fontTools.fontBuilder import FontBuilder
    from fontTools.misc.psCharStrings import T2CharString

    builder = FontBuilder(1000, isTTF=False)
    glyphs = [".notdef"] + names
    builder.setupGlyphOrder(glyphs)
    builder.setupCharacterMap({})
    box = T2CharString(program=[100, 0, "rmoveto", 400, 0, "rlineto", 0, 600, "rlineto", -400, 0, "rlineto", "endchar"])
    builder.setupCFF("TestRoman", {"FullName": "TestRoman"}, {name: box for name in glyphs}, {})
    builder.setupHorizontalMetrics({name: (500, 100) for name in glyphs})
    builder.setupHorizontalHeader()
    builder.setupPost()
    cff = builder.font["CFF "].cff
    encoding = [".notdef"] * 256
    for offset, name in enumerate(names):
        encoding[10 + offset] = name
    cff.topDictIndex[0].Encoding = encoding
    data = io.BytesIO()
    cff.compile(data, builder.font)
    return data.getvalue()


def _latex_like_pdf(path, to_unicode: bytes | None = None) -> None:
    names = ["f", "i", "fi", "fl", "bullet"]
    pdf = pikepdf.new()
    pdf.add_blank_page(page_size=(300, 200))
    program = pdf.make_stream(_cff_font(names), Subtype=Name("/Type1C"))
    descriptor = pdf.make_indirect(Dictionary(Type=Name.FontDescriptor, FontName=Name("/ABCDEF+TestRoman"), Flags=4,
                                              FontBBox=Array([0, 0, 500, 700]), ItalicAngle=0, Ascent=700,
                                              Descent=0, CapHeight=700, StemV=80, FontFile3=program))
    font = pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name("/ABCDEF+TestRoman"),
                                        FirstChar=10, LastChar=14, Widths=Array([500] * 5),
                                        FontDescriptor=descriptor))
    if to_unicode is not None:
        font.ToUnicode = pdf.make_stream(to_unicode)
    pdf.pages[0].obj.Resources = Dictionary(Font=Dictionary(F1=font))
    pdf.pages[0].obj.Contents = pdf.make_stream(b"BT /F1 20 Tf 20 100 Td <0C0D0E0A0B> Tj ET")
    pdf.save(path)


def _plumber_text(path) -> str:
    import pdfplumber

    with pdfplumber.open(path) as document:
        return "".join(page.extract_text() or "" for page in document.pages)


def test_a_cff_font_without_tounicode_gets_one_from_its_glyph_names(tmp_path):
    from pdfaccessguru.pipeline.PDFAccessGuruCorrect.correctors.font_repair.text_mapping import add_text_mappings

    _latex_like_pdf(tmp_path / "in.pdf")
    assert "(cid:" in _plumber_text(tmp_path / "in.pdf")
    with pikepdf.open(tmp_path / "in.pdf") as pdf:
        assert add_text_mappings(pdf) == 1
        pdf.save(tmp_path / "out.pdf")
    text = _plumber_text(tmp_path / "out.pdf")
    assert "(cid:" not in text and text.replace(" ", "") == "fifl•fi"     # ligatures as their letters
    with pikepdf.open(tmp_path / "out.pdf") as pdf:
        assert add_text_mappings(pdf) == 0                              # complete now: nothing more to add


def test_existing_tounicode_entries_are_kept(tmp_path):
    from pdfaccessguru.pipeline.PDFAccessGuruCorrect.correctors.font_repair.text_mapping import add_text_mappings

    cmap = (b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /X def 1 begincodespacerange "
            b"<00> <FF> endcodespacerange 1 beginbfchar <0C> <0041> endbfchar endcmap end end")
    _latex_like_pdf(tmp_path / "in.pdf", cmap)
    with pikepdf.open(tmp_path / "in.pdf") as pdf:
        assert add_text_mappings(pdf) == 1
        pdf.save(tmp_path / "out.pdf")
    assert _plumber_text(tmp_path / "out.pdf").replace(" ", "") == "Afl•fi"    # code 12 stays "A"


@needs_verapdf
def test_the_new_tables_do_not_make_the_check_worse(tmp_path):
    from pdfaccessguru.pipeline.PDFAccessGuruCorrect.correctors.font_repair.text_mapping import add_text_mappings

    _latex_like_pdf(tmp_path / "in.pdf")
    with pikepdf.open(tmp_path / "in.pdf") as pdf:
        add_text_mappings(pdf)
        pdf.save(tmp_path / "out.pdf")
    before = rule_counts(verapdf_runner.run_verapdf(str(tmp_path / "in.pdf")))
    after = rule_counts(verapdf_runner.run_verapdf(str(tmp_path / "out.pdf")))
    assert all(after[rule] <= before[rule] for rule in after if rule.startswith("7.21"))


# --- the title block -----------------------------------------------------------------------------------------------

def test_a_four_line_title_is_taken_whole(tmp_path):
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    page.insert_text((290, 220), "Final report", fontsize=18)
    for number, line in enumerate(["A Careful Comparison of", "Methods for Measuring the",
                                   "Water Use of Large", "Greenhouses"]):
        page.insert_text((160, 340 + 32 * number), line, fontsize=24)
    page.insert_text((150, 600), "Jane Example", fontsize=18)
    page.insert_text((72, 700), "Some smaller text on the cover.", fontsize=11)
    document.save(tmp_path / "title.pdf")
    with pikepdf.open(tmp_path / "title.pdf") as pdf:
        assert title_module._title_from_layout(pdf) == (
            "A Careful Comparison of Methods for Measuring the Water Use of Large Greenhouses")


def test_the_title_block_ends_at_a_gap_and_joins_broken_words(tmp_path):
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    page.insert_text((72, 120), "Wasser-", fontsize=24)
    page.insert_text((72, 150), "verbrauch messen", fontsize=24)
    page.insert_text((72, 380), "Another large line further down", fontsize=24)
    document.save(tmp_path / "title.pdf")
    with pikepdf.open(tmp_path / "title.pdf") as pdf:
        assert title_module._title_from_layout(pdf) == "Wasserverbrauch messen"


# --- text boxes that Word tagged as pictures -------------------------------------------------------------------------

def _figure_pdf(with_picture: bool):
    pdf = pikepdf.new()
    pdf.add_blank_page(page_size=(400, 400))
    page = pdf.pages[0]
    font = Dictionary(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name.Helvetica)
    resources = Dictionary(Font=Dictionary(F1=font))
    draw = b""
    if with_picture:
        image = pdf.make_stream(b"\x80" * 12, Type=Name.XObject, Subtype=Name.Image, Width=2, Height=2,
                                ColorSpace=Name.DeviceRGB, BitsPerComponent=8)
        resources.XObject = Dictionary(Im1=image)
        draw = b"q 100 0 0 100 50 50 cm /Im1 Do Q "
    page.obj.Resources = resources
    page.obj.Contents = pdf.make_stream(b"/Span <</MCID 0>> BDC " + draw +
                                        b"BT /F1 10 Tf 60 300 Td (print hello) Tj ET EMC")
    root = pdf.make_indirect(Dictionary(Type=Name.StructTreeRoot))
    figure = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.Figure, P=root))
    paragraph = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.P, P=figure))
    span = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.Span, P=paragraph, Pg=page.obj, K=0))
    paragraph.K = Array([span])
    figure.K = Array([paragraph])
    root.K = figure
    pdf.Root.StructTreeRoot = root
    return pdf, figure


def test_a_text_box_tagged_as_a_picture_becomes_text():
    pdf, figure = _figure_pdf(with_picture=False)
    assert figure_module._is_text_box(pdf, figure, None)
    pdf, figure = _figure_pdf(with_picture=True)
    assert not figure_module._is_text_box(pdf, figure, None)          # a real picture keeps its Figure
    assert figure_module._descendant_page(figure) is not None          # and its page is found from its parts


# --- the review page --------------------------------------------------------------------------------------------------

def _review_pdfs(tmp_path):
    """An original and a 'fixed' copy with an empty picture description and a link description."""
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    page.insert_text((72, 130), "See the project page.", fontsize=11)
    page.insert_link({"kind": fitz.LINK_URI, "from": page.search_for("project page")[0], "uri": "https://example.org"})
    picture = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 40, 30), False)
    picture.clear_with(120)
    page.insert_image(fitz.Rect(72, 160, 272, 310), pixmap=picture)
    original = tmp_path / "original.pdf"
    document.save(original)
    fixed = tmp_path / "fixed.pdf"
    from pdfaccessguru.tagging.builder import tag_document

    with pikepdf.open(original) as pdf:
        tag_document(pdf)
        figure = next(kid for kid in pdf.Root.StructTreeRoot.K[0].K if kid.S == "/Figure")
        figure.Alt = String("")
        pdf.pages[0].obj.Annots[0].Contents = String("Link to example.org")
        pdf.Root.Lang = String("en")
        pdf.docinfo["/Title"] = "Project"
        pdf.save(fixed)
    return original, fixed


def test_saving_never_fails_because_of_fields_the_user_did_not_touch(tmp_path):
    from pdfaccessguru.webapp.review import EditError, apply, collect

    original, fixed = _review_pdfs(tmp_path)
    entries = {entry.group: entry for entry in collect(fixed, original)}
    assert entries["pictures"].text == ""
    form = {entry.key: entry.text for entry in collect(fixed, original)}
    form[entries["links"].key] = "Project page on example.org"
    assert apply(fixed, form) == 1                                      # the empty picture field is skipped
    entries = {entry.group: entry for entry in collect(fixed, original)}
    with pytest.raises(EditError) as raised:                            # the user emptied a field: refused,
        apply(fixed, {entries["links"].key: "  "})
    assert raised.value.key == entries["links"].key                     # and it says which one


def test_a_refused_save_shows_the_message_at_the_field_and_keeps_what_was_typed(tmp_path):
    from pdfaccessguru.webapp.review import prepare
    from pdfaccessguru.webapp.server import App, Job, Result

    original, fixed = _review_pdfs(tmp_path)
    app = App.__new__(App)                                              # no server, no update check
    app.token = "token"
    job = Job("job", "fixed.pdf", "en", tmp_path, files={"1/fixed.pdf": fixed})
    result = Result("fixed.pdf", original, state="done", files={"pdf": "1/fixed.pdf"})
    job.results.append(result)
    result.review.data = prepare(fixed, original)
    entries = {entry.group: entry for entry in result.review.data.entries}
    link = entries["links"].key
    fields = {"version": result.review.data.version, "title": "My new title", link: " ",
              entries["pictures"].key: "", "reviewed-links": "1"}
    app._save_review(job, 1, result, fields)
    page = app.check_page(job, 1).decode()
    assert 'role="alert"' in page and f'href="#{link}"' in page
    assert f'id="error-{link}"' in page and re.search(rf'<textarea id="{link}"[^>]*aria-invalid="true"', page)
    assert re.search(rf'aria-describedby="[^"]*error-{link}', page)
    assert 'value="My new title"' in page                               # nothing typed is lost
    assert re.search(r'id="reviewed-links"[^>]*checked', page)
    assert "field.focus()" in page
    with pikepdf.open(fixed) as pdf:
        assert str(pdf.docinfo.Title) == "Project"                      # nothing was saved


def test_every_text_to_review_can_be_ticked_off(tmp_path):
    from pdfaccessguru.reporting.review_list import build_review_groups
    from pdfaccessguru.webapp.server import _remember_review

    report = {"phases": [{"name": "correction", "corrections": [
        {"violation_name": "missing-metadata-stream-dc-title", "lines": [
            {"level": "review", "message": "The document title was taken from the largest text on page 1: 'T'."}]},
        {"violation_name": "content-neither-artifact-nor-tagged-content", "lines": [
            {"level": "review", "message": "The tool added the tags itself."}]}]}]}
    assert sum(len(group.pending) for group in build_review_groups(report)) == 2
    assert _remember_review(report, {}, {}, {}, ["document", "other-tags"])
    assert sum(len(group.pending) for group in build_review_groups(report)) == 0


# --- progress ----------------------------------------------------------------------------------------------------------

def test_the_progress_never_goes_back():
    from pdfaccessguru.pipeline.pipeline import _Progress, _stage_fraction
    from pdfaccessguru.pipeline.stages import STAGES

    shown = []
    progress = _Progress(lambda text, fraction: shown.append((text, fraction)))
    for round_number in (1, 2, 3):
        for index in range(len(STAGES)):
            progress(f"stage {index}", _stage_fraction(round_number, index))
    progress("Checking meaning and structure", 0.92)
    progress("Writing the report", 0.5)
    fractions = [fraction for _, fraction in shown]
    assert fractions == sorted(fractions) and fractions[-1] == 0.92
    assert shown[-1][0] == "Writing the report"                         # the step name still changes
    plan = [_stage_fraction(r, i) for r in (1, 2, 3) for i in range(len(STAGES))]
    assert plan == sorted(plan) and plan[-1] < 0.92
