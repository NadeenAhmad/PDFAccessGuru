"""
1.1.8: every text the tool writes into a PDF (picture, formula, link and form-field descriptions, the title) is in
the document's language: the element's /Lang, else the document's (as its text shows), else recognised from the text.
Never the language of the app: with the app in German, some picture descriptions came out German in an English
report (a document can say "de", as word processors set it on a German computer, while its text is English).
"""

from __future__ import annotations

import importlib
import json

import pymupdf as fitz
import pikepdf
import pytest
from pikepdf import Dictionary, Name

from pdfaccessguru.pipeline.text_language import (
    answer_in_language,
    document_language,
    instruction,
    rule_language,
    text_language,
)

ENGLISH = ("The results of the survey show that most readers prefer the new layout of the report. "
           "Several of them asked for larger headings and a clearer table of contents in the next edition.")
GERMAN = ("Die Ergebnisse der Umfrage zeigen, dass die meisten Teilnehmenden das neue Layout des Berichts bevorzugen. "
          "Einige wünschten sich größere Überschriften und ein übersichtlicheres Inhaltsverzeichnis.")


def _pdf(tmp_path, text: str, paragraphs: int = 6, lang: str | None = None, name: str = "doc.pdf") -> pikepdf.Pdf:
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    box = fitz.Rect(60, 60, 535, 800)
    page.insert_textbox(box, "\n\n".join([text] * paragraphs), fontsize=9, fontname="helv")
    document.save(tmp_path / name)
    pdf = pikepdf.open(tmp_path / name)
    if lang is not None:
        pdf.Root["/Lang"] = pikepdf.String(lang)
    return pdf


def test_without_a_document_language_it_is_recognised_from_the_text(tmp_path):
    assert document_language(_pdf(tmp_path, GERMAN)) == "de"
    assert document_language(_pdf(tmp_path, ENGLISH, name="en.pdf")) == "en"


def test_the_document_language_wins_unless_most_of_the_text_is_clearly_another_language(tmp_path):
    assert document_language(_pdf(tmp_path, ENGLISH, lang="de-DE")) == "en"          # Word on a German computer
    assert document_language(_pdf(tmp_path, ENGLISH, paragraphs=2, lang="de-DE", name="short.pdf")) == "de"   # too little to overrule
    assert document_language(_pdf(tmp_path, GERMAN, lang="de", name="de.pdf")) == "de"


def test_the_element_language_comes_first(tmp_path):
    pdf = _pdf(tmp_path, ENGLISH, lang="en")
    section = Dictionary(Type=Name.StructElem, S=Name.Sect, Lang=pikepdf.String("de-AT"))
    figure = Dictionary(Type=Name.StructElem, S=Name.Figure, P=section)
    assert text_language(pdf, figure) == "de" and rule_language(pdf, figure) == "de"
    assert text_language(pdf, Dictionary(S=Name.Figure)) == "en"
    assert rule_language(_pdf(tmp_path, ENGLISH, lang="fr", paragraphs=2, name="fr.pdf")) == "en"   # no French words built in


def test_the_language_never_comes_from_the_app_or_the_computer(tmp_path, monkeypatch):
    monkeypatch.setenv("LANG", "de_DE.UTF-8")
    monkeypatch.setenv("LC_ALL", "de_DE.UTF-8")
    monkeypatch.setenv("LANGUAGE", "de")
    assert text_language(_pdf(tmp_path, ENGLISH)) == "en"


def test_the_ai_is_told_the_language_explicitly(tmp_path):
    from pdfaccessguru.LLM import descriptions

    said = instruction("en", "the alt text")
    assert said.startswith("Write the alt text in English (language code en)")
    system = descriptions.system_prompt(language="en")
    assert said in system and "Write in the language of the document." not in system
    assert descriptions.user_prompt("{}", [], "de").endswith("Write the alt text in German.")


def test_an_answer_in_another_language_is_recognised():
    assert answer_in_language("A bar chart of the sales per year; they grow from 10 to 40 million euros.", "en")
    assert not answer_in_language("Ein Balkendiagramm der Umsätze pro Jahr; sie steigen von 10 auf 40 Millionen Euro.", "en")
    assert answer_in_language("Logo", "en")                       # too short to say


def _figure_module():
    return importlib.import_module("pdfaccessguru.pipeline.PDFAccessGuruCorrect.correctors.syntax."
                                   "syntax_correctors_5_brian_karle.7_3_t01_figure_structure_alternate_description_missing")


def test_a_picture_description_in_the_wrong_language_is_asked_for_once_more(monkeypatch):
    module = _figure_module()
    answers = iter(["Ein Balkendiagramm der Umsätze pro Jahr; sie steigen von 10 auf 40 Millionen Euro.",
                    "A bar chart of the sales per year; they grow from 10 to 40 million euros."])
    prompts = []

    def fake(context_json, image, abbreviations=None, language=None, again=False):
        prompts.append((language, again))
        return next(answers)

    monkeypatch.setattr(module, "generate_figure_alt_text", fake)
    monkeypatch.setattr("pdfaccessguru.LLM.fallback.ai_available", lambda: True)
    rendered = type("R", (), {"pdf": None, "image": None})()
    violation = type("V", (), {"violation": type("N", (), {"name": "figure"})()})()
    text = module._alt_text_from_ai("{}", rendered, violation, "en")
    assert text.startswith("A bar chart") and prompts == [("en", False), ("en", True)]


def test_the_figure_context_names_the_language_to_write_in(tmp_path, monkeypatch):
    module = _figure_module()
    pdf = _pdf(tmp_path, ENGLISH, lang="de-DE")
    figure = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.Figure))
    rendered = type("R", (), {"page_index": 0, "crop_bbox": (0, 0, 1, 1), "page_text": ENGLISH})()
    context = json.loads(module._render_figure_context(pdf, figure, rendered, None, text_language(pdf, figure)))
    assert context["document_language"] == "en"


@pytest.mark.parametrize("text, words", [(GERMAN, ("Abbildung", "Link zu")), (ENGLISH, ("Picture", "Link to"))])
def test_simple_rules_use_the_language_of_the_text_also_before_the_document_has_one(tmp_path, text, words):
    from pdfaccessguru.pipeline.PDFAccessGuruCorrect.correctors.descriptions.links import describe_links
    from pdfaccessguru.pipeline.PDFAccessGuruCorrect.correctors.descriptions.pictures import describe_picture

    pdf = _pdf(tmp_path, text)
    assert pdf.Root.get("/Lang") is None
    figure = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.Figure))
    assert describe_picture(pdf, figure, None, None) == (words[0], "none")
    pdf.pages[0].obj["/Annots"] = pikepdf.Array([pdf.make_indirect(Dictionary(
        Type=Name.Annot, Subtype=Name.Link, Rect=[10, 10, 20, 20], A=Dictionary(S=Name.URI, URI=pikepdf.String("https://example.org"))))])
    describe_links(pdf)
    assert str(pdf.pages[0].obj.Annots[0].Contents) == f"{words[1]} example.org"


def test_formulas_form_fields_and_the_title_follow_the_document_language(tmp_path, monkeypatch):
    from pdfaccessguru.tagging.formulas import formula_spoken_text

    assert formula_spoken_text("E = mc^2 (3)", "de") == "Gleichung 3: E gleich mc hoch 2"
    assert formula_spoken_text("E = mc^2 (3)") == "Equation 3: E equals mc to the power of 2"

    fields = importlib.import_module("pdfaccessguru.pipeline.PDFAccessGuruCorrect.correctors.syntax."
                                     "syntax_correctors_6_florian_walcher.correct_form_field_missing_alt_entry")
    monkeypatch.setenv("PDFACCESSGURU_AI", "none")
    from pdfaccessguru.LLM.client import settings
    settings(refresh=True)
    pdf = _pdf(tmp_path, GERMAN, lang="de-DE")
    field = Dictionary(T=pikepdf.String("first_name"), FT=Name.Tx)
    fields.correct_form_field_missing_alt_entry(type("V", (), {"affected_element": field})(), pdf)
    assert str(field.TU) == "Textfeld: First name"
    system, _ = fields.build_prompt_form_field_tu("Text Input", "first_name", "", "de")
    assert "Write the label in German" in system

    title = importlib.import_module("pdfaccessguru.pipeline.PDFAccessGuruCorrect.correctors.syntax."
                                    "syntax_correctors_2_siju_li.7_1_t09_missing_metadata_stream_dc_title")
    assert title.FALLBACK_TITLES["de"] == "Dokument ohne Titel"


def test_a_job_in_the_german_app_writes_english_descriptions_for_an_english_file(tmp_path, monkeypatch):
    """The whole way through the app: the app's language is German, the file is English, no AI."""
    import time

    from test.webapp_test import _request, _upload, app as app_fixture  # noqa: F401

    from pdfaccessguru.webapp.server import App, _handler
    import threading
    from http.server import ThreadingHTTPServer

    monkeypatch.setenv("PDFACCESSGURU_AI", "none")
    monkeypatch.setattr("pdfaccessguru.updates.settings_file", lambda: tmp_path / "settings.json")
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    page.insert_textbox(fitz.Rect(60, 60, 535, 400), "\n\n".join([ENGLISH] * 6), fontsize=9, fontname="helv")
    page.insert_text((60, 450), "More details: www.example.org/survey", fontsize=9, fontname="helv")
    page.insert_link({"kind": fitz.LINK_URI, "from": page.search_for("www.example.org/survey")[0],
                      "uri": "https://www.example.org/survey"})
    pixmap = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 40, 40), False)
    pixmap.clear_with(120)
    page.insert_image(fitz.Rect(60, 500, 200, 640), pixmap=pixmap)
    data = document.tobytes()

    application = App()
    application.server = ThreadingHTTPServer(("127.0.0.1", 0), _handler(application))
    threading.Thread(target=application.server.serve_forever, daemon=True).start()
    try:
        status, _ = _upload(application, data, ai="none", language_ui="de")
        assert status == 303
        job = next(iter(application.jobs.values()))
        for _ in range(1200):
            if job.state != "running":
                break
            time.sleep(0.25)
        assert job.state == "done", job.error
        output = job.files[job.results[0].files["pdf"]]
    finally:
        application.server.shutdown()
        application.server.server_close()
    with pikepdf.open(output) as pdf:
        assert str(pdf.Root.Lang).startswith("en")
        links = [str(a.Contents) for a in pdf.pages[0].obj.Annots if a.get("/Subtype") == Name.Link]
        alts = []
        stack = [pdf.Root.StructTreeRoot.get("/K")]
        while stack:
            node = stack.pop()
            if isinstance(node, pikepdf.Array):
                stack.extend(node)
            elif isinstance(node, Dictionary) and node.get("/S") is not None:
                if node.get("/Alt") is not None:
                    alts.append(str(node.Alt))
                stack.append(node.get("/K"))
    assert links == ["More details: www.example.org/survey"]
    assert alts and all("Abbildung" not in alt for alt in alts) and any(alt.startswith("Picture") for alt in alts)


# --- 1.1.8, the user's decision: picture descriptions follow the text around the picture ----------------------------

def test_a_picture_follows_the_text_around_it_even_against_the_document_entry(tmp_path):
    from pdfaccessguru.pipeline.text_language import mark_language

    pdf = _pdf(tmp_path, ENGLISH, paragraphs=2, lang="de-DE")        # too short to correct the entry
    figure = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.Figure))
    assert text_language(pdf, figure) == "de"                         # without the text around it: the entry
    assert text_language(pdf, figure, nearby=ENGLISH) == "en"
    assert rule_language(pdf, figure, nearby=ENGLISH) == "en"
    assert mark_language(pdf, figure, "en") and str(figure.Lang) == "en"   # screen readers speak it in English
    assert not mark_language(pdf, figure, "en")                        # already marked: nothing more
    other = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.Figure))
    assert not mark_language(pdf, other, "de") and "/Lang" not in other     # the document's language: no mark


def test_the_element_language_still_comes_first_and_unclear_text_around_it_does_not_count(tmp_path):
    pdf = _pdf(tmp_path, ENGLISH, paragraphs=2, lang="de-DE")
    section = Dictionary(Type=Name.StructElem, S=Name.Sect, Lang=pikepdf.String("fr"))
    figure = Dictionary(Type=Name.StructElem, S=Name.Figure, P=section)
    assert text_language(pdf, figure, nearby=ENGLISH) == "fr"
    plain = Dictionary(Type=Name.StructElem, S=Name.Figure)
    assert text_language(pdf, plain, nearby="Figure 3: 2023 2024 2025") == "de"      # too little text to tell


def test_a_short_english_file_marked_german_gets_english_picture_descriptions_marked_english(tmp_path, monkeypatch):
    """The whole pipeline without AI: the file says de-DE, its text is English and too short to change that."""
    from pdfaccessguru.LLM.client import settings
    from pdfaccessguru.pipeline.pipeline import run_pipeline

    monkeypatch.setenv("PDFACCESSGURU_AI", "none")
    settings(refresh=True)
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    page.insert_textbox(fitz.Rect(60, 60, 535, 300), "\n\n".join([ENGLISH] * 2), fontsize=10, fontname="helv")
    pixmap = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 40, 40), False)
    pixmap.clear_with(120)
    page.insert_image(fitz.Rect(60, 320, 200, 460), pixmap=pixmap)
    document.save(tmp_path / "in.pdf")
    with pikepdf.open(tmp_path / "in.pdf", allow_overwriting_input=True) as pdf:
        pdf.Root["/Lang"] = pikepdf.String("de-DE")
        pdf.save(tmp_path / "in.pdf")
    run_pipeline(str(tmp_path / "in.pdf"), str(tmp_path / "out.pdf"))
    with pikepdf.open(tmp_path / "out.pdf") as pdf:
        assert str(pdf.Root.Lang) == "de-DE"
        figures, stack = [], [pdf.Root.StructTreeRoot.get("/K")]
        while stack:
            node = stack.pop()
            if isinstance(node, pikepdf.Array):
                stack.extend(node)
            elif isinstance(node, Dictionary) and node.get("/S") is not None:
                if node.get("/Alt") is not None:
                    figures.append((str(node.Alt), str(node.get("/Lang", ""))))
                stack.append(node.get("/K"))
    assert figures and all(alt.startswith("Picture") and lang == "en" for alt, lang in figures), figures


def test_a_rewritten_description_takes_its_language_mark_along(tmp_path):
    from pdfaccessguru.webapp import review

    pdf = _pdf(tmp_path, ENGLISH, paragraphs=2, lang="de-DE")
    figure = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.Figure, Lang=pikepdf.String("en")))
    review._follow_language(pdf, figure, "Ein Balkendiagramm der Umsätze pro Jahr; sie steigen von 10 auf 40 Millionen Euro.")
    assert "/Lang" not in figure                                       # now in the document's language
    figure["/Lang"] = pikepdf.String("en")
    review._follow_language(pdf, figure, "Un graphique en barres des ventes par année ; elles passent de 10 à 40 millions d'euros entre 2020 et 2024.")
    assert str(figure.Lang) == "fr"
    review._follow_language(pdf, figure, "Logo")                       # too short to tell: unchanged
    assert str(figure.Lang) == "fr"
