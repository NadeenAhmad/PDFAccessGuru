"""1.1.9: picture, formula and link descriptions written without an AI are never cut inside a sentence."""

from pdfaccessguru.pipeline.PDFAccessGuruCorrect.correctors.descriptions import links, pictures
from pdfaccessguru.tagging import formulas


def test_text_in_a_picture_is_kept_in_whole_sentences():
    text = "Places are limited to 20 people. Please register by 15 March 2027 on the workshop page. " * 5
    kept = pictures._clean(text)
    assert kept.endswith("page.") and "..." not in kept and "…" not in kept


def test_a_long_label_without_punctuation_is_not_cut():
    labels = " ".join(f"Step {n} do something important" for n in range(1, 40))
    assert pictures._clean(labels) == labels


def test_a_long_address_keeps_whole_path_parts():
    text = links._short_url("https://www.example.org/very/long/path/with/many/parts/that/goes/on/and/on/report-2026.pdf")
    assert text == "example.org/…/report-2026.pdf"
    assert links._short_url("https://www.w3.org/WAI/tips/writing/") == "w3.org/WAI/tips/writing"


def test_spoken_formulas_are_never_cut():
    formula = " + ".join(f"x{i}" for i in range(120))
    spoken = formulas.formula_spoken_text(formula, "en")
    assert not spoken.endswith("...") and "x119" in spoken.replace(" ", "")
