"""1.2: titles that say nothing (preprint stamps) and chart descriptions that name none of the chart's labels."""

from __future__ import annotations

import importlib
from types import SimpleNamespace

import pikepdf
import pytest

from pdfaccessguru.LLM import descriptions
from pdfaccessguru.pipeline.meaning import MeaningResult, fix_titles
from pdfaccessguru.pipeline.titles import is_junk_title

title_module = importlib.import_module(
    "pdfaccessguru.pipeline.PDFAccessGuruCorrect.correctors.syntax."
    "syntax_correctors_2_siju_li.7_1_t09_missing_metadata_stream_dc_title")
figure_module = importlib.import_module(
    "pdfaccessguru.pipeline.PDFAccessGuruCorrect.correctors.syntax."
    "syntax_correctors_5_brian_karle.7_3_t01_figure_structure_alternate_description_missing")

STAMP = "arXiv:2505.22983v1  [cs.HC]  29 May 2025"
REAL = "Vision-Based Assistive Technologies for People with Cerebral Visual Impairment"


@pytest.mark.parametrize("title", [STAMP, "arXiv:math/0601001v2 [math.AG] 1 Jan 2006", "Microsoft Word - report.docx",
                                   "thesis.pdf", "Untitled", "", None, "   "])
def test_titles_that_say_nothing(title):
    assert is_junk_title(title)


@pytest.mark.parametrize("title", [REAL, "On arXiv: a study of preprints", "Annual Report 2025"])
def test_real_titles(title):
    assert not is_junk_title(title)


def test_the_title_fix_does_not_keep_a_preprint_stamp():
    assert title_module._usable_existing_title(STAMP) is None
    assert title_module._usable_existing_title(REAL) == REAL


def test_the_title_fix_writes_the_old_title_field_too():
    pdf = pikepdf.new()
    pdf.docinfo["/Title"] = STAMP
    title_module._sync_info_title(pdf, REAL)
    assert str(pdf.docinfo["/Title"]) == REAL


def _pdf_with(xmp_title: str | None, info_title: str | None) -> pikepdf.Pdf:
    pdf = pikepdf.new()
    pdf.add_blank_page()
    if info_title is not None:
        pdf.docinfo["/Title"] = info_title
    if xmp_title is not None:
        with pdf.open_metadata(set_pikepdf_as_editor=False, update_docinfo=False) as meta:
            meta["dc:title"] = xmp_title
    return pdf


def test_a_good_xmp_title_is_copied_into_the_old_field():
    pdf, result = _pdf_with(REAL, STAMP), MeaningResult()
    fix_titles(pdf, result)
    assert str(pdf.docinfo["/Title"]) == REAL and result.title_synced and not result.title_cleared
    assert pdf.open_metadata().get("dc:title") == REAL


def test_a_stamp_as_xmp_title_is_removed_so_the_normal_fix_writes_the_real_one():
    pdf, result = _pdf_with(STAMP, STAMP), MeaningResult()
    fix_titles(pdf, result)
    assert pdf.open_metadata().get("dc:title") is None
    assert "/Title" not in pdf.docinfo
    assert result.title_cleared


def test_nothing_changes_when_both_titles_agree_or_xmp_is_missing():
    for pdf in (_pdf_with(REAL, REAL), _pdf_with(None, STAMP)):
        result = MeaningResult()
        fix_titles(pdf, result)
        assert not result.title_synced and not result.title_cleared


# ------------------------------------------------------------------ chart labels

CHART_WORDS = ("Adults", "and", "Children", "7", "No", "Participants", "4", "Unclear", "4", "Children", "Only", "2")


def test_every_level_asks_for_the_charts_own_labels():
    for level in descriptions.LEVELS:
        assert "label" in descriptions.system_prompt(level)


def test_a_chart_description_without_labels_is_noticed():
    vague = "A horizontal bar chart showing the age groups. The largest group has 7, two groups have 4 each."
    assert figure_module._unnamed_chart_labels(vague, CHART_WORDS)[:3] == ["Adults", "Children", "Participants"]


def test_a_chart_description_with_labels_passes():
    named = "A horizontal bar chart: Adults and Children 7 studies, No Participants and Unclear 4 each, Children Only 2."
    assert figure_module._unnamed_chart_labels(named, CHART_WORDS) == []


def test_pictures_that_are_no_charts_are_not_checked():
    assert figure_module._unnamed_chart_labels("An icon of a person walking.", CHART_WORDS) == []
    assert figure_module._unnamed_chart_labels("A bar chart of the results.", ("Figure", "3")) == []


def test_the_ai_is_asked_once_more_and_the_named_answer_is_kept(monkeypatch):
    answers = ["A bar chart. The largest group has 7 studies and two groups have 4.",
               "A bar chart: Adults and Children 7, No Participants 4, Unclear 4, Children Only 2."]
    notes = []

    def fake_generate(context_json, image, abbreviations=None, language=None, again=False, note=None):
        notes.append(note)
        return answers[len(notes) - 1]
    monkeypatch.setattr(figure_module, "generate_figure_alt_text", fake_generate)
    monkeypatch.setattr("pdfaccessguru.LLM.fallback.ai_available", lambda: True)
    figure = SimpleNamespace(image=None, pdf=None, inside_words=CHART_WORDS)
    text = figure_module._alt_text_from_ai("{}", figure, SimpleNamespace(violation=None, affected_element=None))
    assert text == answers[1]
    assert notes[0] is None and "Adults" in notes[1]


def test_the_first_answer_stays_when_the_second_names_no_label_either(monkeypatch):
    vague = "A bar chart. The largest group has 7 studies."
    monkeypatch.setattr(figure_module, "generate_figure_alt_text", lambda *a, **k: vague)
    monkeypatch.setattr("pdfaccessguru.LLM.fallback.ai_available", lambda: True)
    figure = SimpleNamespace(image=None, pdf=None, inside_words=CHART_WORDS)
    assert figure_module._alt_text_from_ai("{}", figure, SimpleNamespace(violation=None, affected_element=None)) == vague
