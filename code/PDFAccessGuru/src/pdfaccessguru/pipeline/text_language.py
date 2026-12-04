"""
The language of the texts PDFAccessGuru writes into a PDF (1.1.8): picture, formula, link and form-field
descriptions, and the title. They follow the document, never the language of the app or of the computer:

1. the language of the element the text belongs to (its /Lang, or that of an element around it);
2. for pictures: else the language of the text around the picture on its page, if it is recognised reliably,
   also when the document's /Lang says something else (the user's decision for 1.1.8: a short English handout
   marked German by its word processor gets English picture descriptions). The picture element then gets its
   own /Lang, so screen readers speak the description in that language (mark_language());
3. else the language of the document: its /Lang, unless most of its text is clearly in another language
   (the language check at the end of a run then corrects /Lang to that language, see meaning.py);
4. else the language recognised from the document's text (as the language step does later);
5. else English.

An AI model gets this language as an explicit instruction (instruction()). Texts made by simple rules
use their built-in words for English and German (rule_language()); other languages use the English words.
Descriptions run before the language step (stages.py), so the document often has no /Lang yet then.
"""

from __future__ import annotations

import io

from pikepdf import Dictionary, Pdf

from pdfaccessguru.reporting.report_language import LANGUAGE_NAMES

BUILT_IN = ("en", "de")             # languages the simple rules have their own words for
_CACHE = "_pdfaccessguru_text_language"
_PASSAGE_LETTERS = 60               # as meaning.py: a passage needs this many letters
_PASSAGES = 5                       # as meaning.py: at least this many passages ...
_SHARE = 0.6                        # ... and this share of their letters to overrule the document's /Lang
_MAX_PAGES = 60                     # enough text to know the main language, fast on long files


def primary(tag: object) -> str | None:
    """The main part of a language tag ("en-GB" -> "en"), or None if it is not a valid tag."""
    from pdfaccessguru.pipeline.PDFAccessGuruCorrect.correctors.syntax.syntax_correctors_4_riard_qupevaj.utils import (
        normalize_lang_tag,
    )

    normalized = normalize_lang_tag(tag)
    if normalized is None:
        return None
    base = normalized.split("-")[0].lower()
    return base if base not in ("x", "und", "mul", "zxx", "mis") else None


def element_language(element: object) -> str | None:
    """The /Lang of a structure element or of the nearest element around it (not the document's)."""
    current, steps = element, 0
    while isinstance(current, Dictionary) and steps < 200:
        if current.get("/Type") == "/StructTreeRoot":
            return None
        language = primary(current.get("/Lang"))
        if language:
            return language
        current, steps = current.get("/P"), steps + 1
    return None


_NEARBY_LETTERS = 60                # the text around a picture needs this many letters ...
_NEARBY_CONFIDENCE = 0.97           # ... and this certainty to decide the language of its description


def nearby_language(text: str | None) -> str | None:
    """The language of the text around a picture, or None if it is too short or not clear enough."""
    from pdfaccessguru.LLM.fallback import detect_language

    if not text or sum(char.isalpha() for char in text) < _NEARBY_LETTERS:
        return None
    return primary(detect_language(" ".join(text.split()), min_confidence=_NEARBY_CONFIDENCE))


def text_language(pdf: Pdf, element: object | None = None, document=None, nearby: str | None = None) -> str:
    """The language a text for this element (or for the whole document) must be written in. nearby: the text
    around a picture (only pictures use it, see rule 2 above)."""
    return element_language(element) or nearby_language(nearby) or document_language(pdf, document) or "en"


def rule_language(pdf: Pdf, element: object | None = None, document=None, nearby: str | None = None) -> str:
    """The language of the words that simple rules add ("Picture", "link to"): English or German."""
    language = text_language(pdf, element, document, nearby)
    return language if language in BUILT_IN else "en"


def mark_language(pdf: Pdf, element: object, language: str, document=None) -> bool:
    """
    Give a structure element its own /Lang when its description is in another language than the document will
    say (rule 2 above), so screen readers speak it in that language. Not if the element or one around it already
    has a language. Returns True if /Lang was set.
    """
    from pikepdf import String

    if not isinstance(element, Dictionary) or element_language(element) or not primary(language):
        return False
    if language == (document_language(pdf, document) or "en"):
        return False
    element["/Lang"] = String(language)
    return True


def document_language(pdf: Pdf, document=None) -> str | None:
    """
    The main language of the document as the finished file will say it: its /Lang, unless most of its text is
    clearly in another language; without /Lang, the language recognised from its text. None if unknown.
    """
    declared = primary(pdf.Root.get("/Lang"))
    cached = getattr(pdf, _CACHE, None)
    if isinstance(cached, tuple) and cached[0] == declared:
        return cached[1]
    majority = _main_language(pdf, document)
    if declared:
        language = majority or declared
    elif majority:
        language = majority
    else:                                            # as the language step: the start of the text
        from pdfaccessguru.LLM.fallback import detect_language
        from pdfaccessguru.pipeline.PDFAccessGuruCorrect.correctors.syntax.syntax_correctors_4_riard_qupevaj.language_utils import (
            extract_text_from_document,
        )
        try:
            language = primary(detect_language(extract_text_from_document(pdf), min_confidence=0.8))
        except Exception:
            language = None
    try:
        setattr(pdf, _CACHE, (declared, language))
    except Exception:
        pass
    return language


def _main_language(pdf: Pdf, document=None) -> str | None:
    """The language of most of the text, if it is clear (the same rule as the check in meaning.py), else None."""
    from pdfaccessguru.LLM.fallback import detect_language

    letters: dict[str, int] = {}
    passages = 0
    try:
        opened = None
        if document is None:
            import pymupdf as fitz

            buffer = io.BytesIO()
            pdf.save(buffer)
            opened = document = fitz.open(stream=buffer.getvalue(), filetype="pdf")
        try:
            for index in range(min(document.page_count, _MAX_PAGES)):
                for block in document[index].get_text("blocks"):
                    text = " ".join(str(block[4]).split())
                    count = sum(char.isalpha() for char in text)
                    if block[6] != 0 or count < _PASSAGE_LETTERS:
                        continue
                    language = primary(detect_language(text, min_confidence=0.97))
                    if language:
                        letters[language] = letters.get(language, 0) + count
                        passages += 1
        finally:
            if opened is not None:
                opened.close()
    except Exception:
        return None
    total = sum(letters.values())
    if not total or passages < _PASSAGES:
        return None
    main, count = max(letters.items(), key=lambda item: item[1])
    return main if count >= _SHARE * total else None


def language_name(language: str) -> str:
    """The English name of a language ("de" -> "German"), for instructions to an AI."""
    return LANGUAGE_NAMES.get(language, language)


def instruction(language: str, what: str = "the text") -> str:
    """The sentence that tells an AI which language to write in."""
    name = language_name(language)
    return (f"Write {what} in {name} (language code {language}), even if the picture, its labels or some of "
            f"the text around it are in another language.")


def answer_in_language(text: str, language: str) -> bool:
    """False only if a longer answer is clearly in another language than asked for (word statistics)."""
    from pdfaccessguru.LLM.fallback import detect_language

    if sum(char.isalpha() for char in text or "") < 40:
        return True
    found = primary(detect_language(text, min_confidence=0.97))
    return found is None or found == language


def forget(pdf: Pdf) -> None:
    """Forget the cached document language (tests)."""
    try:
        delattr(pdf, _CACHE)
    except AttributeError:
        pass


__all__ = ["BUILT_IN", "answer_in_language", "document_language", "element_language", "instruction",
           "language_name", "mark_language", "nearby_language", "primary", "rule_language", "text_language",
           "forget"]
