"""
Descriptions of links (rule 7.18.5-2: a link annotation needs /Contents).

The description is the link's visible text plus where it goes, e.g.
"Annual report 2023 (link to example.com/report)" or "Link to page 5". It is written for all
links of the document at once; an AI is asked only for links without visible text whose target
cannot be read (if an AI is set up).

1.1.8: the visible text is made of whole words whose letters lie inside the link area. Before, every letter
that touched the area counted, so the bottom of the line above came in, cut off where the area ended
("Seats are limited to 30 peo www.example.org/..."). A link whose text is only an address or a word like
"here" gets the sentence it stands in, so the description says what the link is for ("Please sign up by
20 May on the course page: www.example.org/..."). The words added by the tool follow the document's
language (text_language.py).
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from urllib.parse import unquote, urlparse

import pymupdf as fitz
import pikepdf
from pikepdf import Array, Dictionary, Name, Pdf

_WORDS = {
    "en": {"link": "Link", "to": "link to", "page": "page", "email": "email to", "file": "file"},
    "de": {"link": "Link", "to": "Link zu", "page": "Seite", "email": "E-Mail an", "file": "Datei"},
}


@dataclass
class LinkResult:
    described: int = 0
    by_ai: int = 0
    generic: int = 0


def _language(pdf: Pdf, document=None) -> str:
    """English or German words for the tool's own parts of a description, as the document's language (1.1.8)."""
    from pdfaccessguru.pipeline.text_language import rule_language

    return rule_language(pdf, document=document)


def _short_url(uri: str) -> str:
    uri = unquote(uri.strip())
    parsed = urlparse(uri)
    host = parsed.netloc.lower().removeprefix("www.")
    path = parsed.path.rstrip("/")
    if len(path) > 60:                                   # 1.1.9: whole path parts only, never a cut word
        parts = [part for part in path.split("/") if part]
        path = "/…/" + parts[-1] if parts else ""
    return host + path or uri


def _page_number(pdf: Pdf, destination) -> int | None:
    if isinstance(destination, (pikepdf.String, Name)):
        names = pdf.Root.get("/Names")
        tree = names.get("/Dests") if isinstance(names, Dictionary) else None
        target = None
        if tree is not None:
            try:
                target = pikepdf.NameTree(tree).get(str(destination).lstrip("/"))
            except Exception:
                target = None
        if target is None and isinstance(pdf.Root.get("/Dests"), Dictionary):
            target = pdf.Root.Dests.get("/" + str(destination).lstrip("/"))
        destination = target.get("/D") if isinstance(target, Dictionary) else target
    if isinstance(destination, Array) and len(destination) and isinstance(destination[0], Dictionary):
        for index, page in enumerate(pdf.pages):
            if page.obj.objgen == destination[0].objgen:
                return index + 1
    return None


def describe_target(pdf: Pdf, annotation: Dictionary, words: dict) -> str | None:
    """Where a link goes, in a few words ("example.com/report", "page 5"), or None."""
    action = annotation.get("/A")
    if isinstance(action, Dictionary):
        kind = action.get("/S")
        if kind == Name.URI and action.get("/URI") is not None:
            uri = str(action.URI)
            if uri.lower().startswith("mailto:"):
                return f"{words['email']} {uri[7:].split('?')[0]}"
            return _short_url(uri)
        if kind == Name.GoTo:
            page = _page_number(pdf, action.get("/D"))
            return f"{words['page']} {page}" if page else None
        if kind in (Name.GoToR, Name.Launch):
            target = action.get("/F")
            name = target.get("/F") if isinstance(target, Dictionary) else target
            return f"{words['file']} {str(name).split('/')[-1]}" if name is not None else None
    if annotation.get("/Dest") is not None:
        page = _page_number(pdf, annotation.Dest)
        return f"{words['page']} {page}" if page else None
    return None


_MAX_VISIBLE = 300              # characters of visible text kept (whole words)
_WORDS_BEFORE, _WORDS_AFTER = 30, 20     # words of the sentence around a link kept before and after it
# ligatures become their letters ("ﬁ" -> "fi"); no joining of hyphenated lines (it would change addresses)
_WORD_FLAGS = fitz.TEXT_PRESERVE_WHITESPACE | fitz.TEXT_MEDIABOX_CLIP
_ADDRESS = re.compile(r"^(?:(?:https?|ftp)://|www\.|mailto:|doi:)\S+$|^\S+@\S+\.\w{2,}$|^[\w-]+(?:\.[\w-]+)+/\S*$"
                      r"|^(?:[\w-]+\.)+[a-z]{2,}$|^10\.\d{4,}/\S+$", re.IGNORECASE)
_GENERIC = {
    "here", "click here", "click", "link", "this link", "more", "read more", "learn more", "more information",
    "details", "website", "this website", "web page", "webpage", "this page", "page", "online", "info", "source",
    "hier", "hier klicken", "klicken sie hier", "mehr", "weiter", "weiterlesen", "mehr erfahren",
    "mehr informationen", "webseite", "website", "internetseite", "diese seite", "quelle",
}
_ABBREVIATIONS = {
    "e.g.", "i.e.", "etc.", "vs.", "cf.", "approx.", "ca.", "no.", "nr.", "fig.", "figs.", "eq.", "ref.", "vol.",
    "p.", "pp.", "dr.", "prof.", "mr.", "mrs.", "ms.", "st.", "jan.", "feb.", "mar.", "apr.", "jun.", "jul.",
    "aug.", "sep.", "sept.", "oct.", "nov.", "dec.", "z.b.", "z.", "b.", "d.h.", "u.a.", "bzw.", "usw.",
    "vgl.", "s.", "abb.", "tab.", "inkl.", "evtl.", "ggf.", "bspw.", "sog.", "et al.", "al.",
}
_SENTENCE_END = re.compile(r"[.!?…][\"'’”»)\]]*$")
_BULLET = re.compile(r"^(?:[•◦▪▫‣⁃∙·*–—-]+|\(?\d{1,3}[.)]|\(?[a-zA-Z][.)])$")


def _areas(page: fitz.Page, annotation: Dictionary, quads: bool = True) -> list:
    """The areas a link covers on the page: one per line from /QuadPoints if it has them, else its /Rect."""
    areas = []
    points = annotation.get("/QuadPoints") if quads else None
    if isinstance(points, Array) and len(points) >= 8 and len(points) % 8 == 0:
        try:
            values = [float(v) for v in points]
        except (TypeError, ValueError):
            values = []
        for i in range(0, len(values), 8):
            xs, ys = values[i:i + 8:2], values[i + 1:i + 8:2]
            areas.append(fitz.Rect(min(xs), min(ys), max(xs), max(ys)))
    if not areas:
        rect = _rect(annotation)
        if rect is None:
            return []
        areas = [fitz.Rect(*rect)]
    return [(area * page.transformation_matrix).normalize() for area in areas]


def _page_words(page: fitz.Page) -> list:
    """The words of a page in reading order of their blocks and lines: (x0, y0, x1, y1, word, block, line, n)."""
    return sorted(page.get_text("words", flags=_WORD_FLAGS), key=lambda w: (w[5], w[6], w[7]))


def _inside(word, areas: list) -> bool:
    """A word counts as the link's text if most of its height and width lie inside the link area (or the area
    lies mostly inside the word, when it is smaller): a link area that touches the line above or below does not
    take its words, and a word cut at the edge of the area is taken whole."""
    box = fitz.Rect(word[:4])
    if box.width <= 0 or box.height <= 0:
        return False
    for area in areas:
        common = box & area
        if common.is_empty:
            continue
        if common.height >= 0.5 * min(box.height, area.height) and common.width >= 0.5 * min(box.width, area.width):
            return True
    return False


def _link_words(words: list, areas: list) -> list[int]:
    return [index for index, word in enumerate(words) if _inside(word, areas)]


def _areas_used(page: fitz.Page, words: list, annotation: Dictionary) -> list:
    """The link's areas: its /QuadPoints, or its /Rect if the quads cover no word."""
    areas = _areas(page, annotation)
    return areas if _link_words(words, areas) else _areas(page, annotation, quads=False)


def _words_of(page: fitz.Page, words: list, annotation: Dictionary) -> list[int]:
    """The numbers of the words a link covers."""
    return _link_words(words, _areas_used(page, words, annotation))


def _kind(char: str) -> str:
    return "letter" if char.isalpha() else "digit" if char.isdigit() else ""


def _word_part(page: fitz.Page, word, areas: list) -> str:
    """
    The part of a word a link covers. A word is cut only where letters meet digits or signs: a citation number
    set right after a word ("planet1-4", a link on "1-4") gives "1-4"; a link area that ends in the middle of
    letters or digits ("writin|g") takes the whole word, and a number keeps a short letter after it ("2b"). A pair of
    brackets right around the part is kept ("[7]").
    """
    box = fitz.Rect(word[:4])
    if all(area.x0 <= box.x0 + 0.5 and area.x1 >= box.x1 - 0.5 for area in areas if (area & box).height > 0):
        return word[4]                                   # the whole word is inside
    chars = []
    try:
        for block in page.get_text("rawdict", clip=box, flags=_WORD_FLAGS)["blocks"]:
            for line in block.get("lines", []):
                for span in line["spans"]:
                    for char in span["chars"]:
                        rect = fitz.Rect(char["bbox"])
                        if box.y0 <= (rect.y0 + rect.y1) / 2 <= box.y1 and box.x0 - 0.5 <= (rect.x0 + rect.x1) / 2 <= box.x1 + 0.5:
                            chars.append((char["c"], rect))
    except Exception:
        return word[4]
    if "".join(c for c, _ in chars) != word[4]:
        return word[4]                                   # could not match the letters to the word: keep it whole
    inside = [any(area.x0 <= (rect.x0 + rect.x1) / 2 <= area.x1
                  and (rect & area).height >= 0.5 * min(rect.height, area.height) > 0 for area in areas)
              for _, rect in chars]
    if all(inside) or not any(inside):
        return word[4]
    first, last = inside.index(True), len(inside) - 1 - inside[::-1].index(True)
    while first > 0 and _kind(chars[first - 1][0]) and _kind(chars[first - 1][0]) == _kind(chars[first][0]):
        first -= 1
    while last + 1 < len(chars) and _kind(chars[last + 1][0]) and _kind(chars[last + 1][0]) == _kind(chars[last][0]):
        last += 1
    suffix = last + 1                                    # "2b", "3a": a figure number with its part letter
    while suffix < len(chars) and chars[suffix][0].isalpha():
        suffix += 1
    if _kind(chars[last][0]) == "digit" and 0 < suffix - last - 1 <= 2 and \
            (suffix == len(chars) or not chars[suffix][0].isalnum()):
        last = suffix - 1
    if 0 < first and last + 1 < len(chars) and chars[first - 1][0] + chars[last + 1][0] in ("[]", "()"):
        first, last = first - 1, last + 1                # a bracket pair right around the part
    return "".join(c for c, _ in chars[first:last + 1])


def _whole_words(text: str, limit: int = _MAX_VISIBLE) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0]


def _visible_from(words: list, indexes: list[int], page: fitz.Page | None = None, areas: list | None = None) -> str:
    """The visible text of a link: its words, cut where a word is only partly in the link (see _word_part)."""
    parts = [_word_part(page, words[i], areas) if page is not None and areas else words[i][4] for i in indexes]
    return _whole_words(" ".join(parts)).rstrip(".,;:")


def _visible_text(page: fitz.Page, annotation: Dictionary, words: list | None = None) -> str:
    """The text shown in the link's area, in whole words."""
    words = _page_words(page) if words is None else words
    areas = _areas_used(page, words, annotation)
    return _visible_from(words, _link_words(words, areas), page, areas)


_MONTHS = {"januar", "jan", "februar", "feb", "märz", "mär", "april", "apr", "mai", "juni", "jun", "juli", "jul",
           "august", "aug", "september", "sep", "sept", "oktober", "okt", "november", "nov", "dezember", "dez"}


def _ends_sentence(word: str, following: str | None = None) -> bool:
    lowered = word.lower().strip("\"'’”»)]")
    if not _SENTENCE_END.search(word) or lowered in _ABBREVIATIONS:
        return False
    core = lowered.rstrip(".")
    if len(core) == 1 and core.isalpha():                  # "J." (an initial)
        return False
    if core.isdigit():                                      # "15. März" (a German date) goes on; "page 5." ends
        after = (following or "").strip("\"'„“(").rstrip(".,")
        if _ADDRESS.match(after):                           # "..., 1-10. https://doi.org/..." (a reference)
            return True
        return bool(after) and not after[:1].islower() and after.lower() not in _MONTHS
    return True


def _sentence(words: list, indexes: list[int], mode: str = "around") -> str:
    """
    The sentence a link stands in (whole words, at most a few dozen), or "" if there is none. Only words of the
    same block (paragraph) count. mode "address": only the words before the link, and only if they introduce it
    (they end with ":") or the sentence really ends after the link: a web address in a page header or a margin
    line has no sentence. mode "word" (a link like "here"): the whole sentence, if it really ends. mode "around"
    (for the AI): the words around the link.
    """
    if not indexes:
        return ""
    first, last = indexes[0], indexes[-1]
    start = first
    following = lambda number: words[number + 1][4] if number + 1 < len(words) else None
    while start > 0 and words[start - 1][5] == words[first][5] \
            and not _ends_sentence(words[start - 1][4], following(start - 1)) and first - start < _WORDS_BEFORE:
        start -= 1
    end = last
    while not _ends_sentence(words[end][4], following(end)) and end + 1 < len(words) \
            and words[end + 1][5] == words[last][5] and end - last < _WORDS_AFTER:
        end += 1
    ends = _ends_sentence(words[end][4], following(end))
    introduced = first > start and words[first - 1][4].endswith(":")
    if mode == "address":
        if not (ends or introduced):
            return ""
        end = last
    elif mode == "word" and not ends:
        return ""
    chosen = [i for i in range(start, end + 1)]
    while chosen and chosen[0] < first and _BULLET.match(words[chosen[0]][4]):
        chosen.pop(0)                                    # a list bullet or number is not part of the sentence
    others = [i for i in chosen if i not in indexes and any(char.isalpha() for char in words[i][4])]
    if len(others) < 2:
        return ""
    return _whole_words(" ".join(words[i][4] for i in chosen), 2 * _MAX_VISIBLE).rstrip(".,;:")


def _needs_sentence(visible: str) -> str:
    """Whether the visible text alone does not say what a link is for: "address" (a web address; an e-mail
    address says it itself), "word" (a word like "here"), or "" (it says it)."""
    plain = visible.strip(" .,;:!?()[]<>\"'„“”‘’«»→›>").lower()
    if plain in _GENERIC:
        return "word"
    return "address" if _ADDRESS.match(plain) and "@" not in plain and not plain.startswith("mailto:") else ""


def _target_shown(visible: str, target: str | None, words: dict) -> bool:
    """Whether the visible text already says where the link goes (then "(link to ...)" is not added). A page
    number counts only as a whole number ("13" does not show "page 3")."""
    if not target:
        return True
    core = target.split()[-1]
    if target.startswith(words["page"] + " "):
        return re.search(rf"(?<!\d){re.escape(core)}(?!\d)", visible) is not None and \
            target.lower() in visible.lower()
    return core.lower() in visible.lower() or _short_url(visible) == target


def _readable(visible: str) -> bool:
    """Visible text worth keeping: two letters or digits, or a number ("[1]", a citation or a footnote)."""
    letters = re.sub(r"\W", "", visible)
    return len(letters) >= 2 or (len(letters) == 1 and letters.isdigit())


def _target_key(annotation: Dictionary) -> str | None:
    action = annotation.get("/A")
    if isinstance(action, Dictionary) and action.get("/S") == Name.URI and action.get("/URI") is not None:
        return "uri:" + str(action.URI)
    if isinstance(action, Dictionary) and action.get("/S") == Name.GoTo and action.get("/D") is not None:
        return "goto:" + repr(action.D)
    if annotation.get("/Dest") is not None:
        return "goto:" + repr(annotation.Dest)
    return None


def _rect(annotation: Dictionary) -> tuple | None:
    rect = annotation.get("/Rect")
    if not isinstance(rect, Array) or len(rect) != 4:
        return None
    x0, y0, x1, y1 = (float(v) for v in rect)
    return min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)


def _joined_texts(page: fitz.Page, annotations: list, words: list | None = None) -> dict:
    """One link split into pieces (one per word or per line, as some programs write them) gets the
    text of all its pieces: neighbouring links to the same place, on the same or the next line.
    Returns the areas of each piece's whole link."""
    joined: dict = {}
    group: list = []
    words = _page_words(page) if words is None else words

    def close() -> None:
        if len(group) > 1:
            areas = [area for a in group for area in _areas_used(page, words, a)]
            for annotation in group:
                joined[annotation.objgen] = areas

    for annotation in annotations:
        key, rect = _target_key(annotation), _rect(annotation)
        if group and key is not None and rect is not None and _target_key(group[-1]) == key:
            previous = _rect(group[-1])
            height = max(previous[3] - previous[1], 1)
            same_line = min(rect[3], previous[3]) - max(rect[1], previous[1]) > 0.5 * height \
                and rect[0] - previous[2] < 20
            next_line = 0 <= previous[1] - rect[3] < 1.5 * height and rect[0] < previous[2]
            if same_line or next_line:
                group.append(annotation)
                continue
        close()
        group = [annotation] if key is not None and rect is not None else []
    close()
    return joined


def link_text_and_sentence(page: fitz.Page, annotation: Dictionary, words: list | None = None) -> tuple[str, str]:
    """The link's visible text (whole words) and the sentence it stands in ("" if none). Also used by the review page."""
    words = _page_words(page) if words is None else words
    areas = _areas_used(page, words, annotation)
    indexes = _link_words(words, areas)
    visible = _visible_from(words, indexes, page, areas)
    mode = _needs_sentence(visible)
    return visible, _sentence(words, indexes, mode) if mode else ""


def describe_links(pdf: Pdf, ask_ai=None, document: fitz.Document | None = None) -> LinkResult:
    """
    Give every link without a description one. ask_ai(annotation, page_number, nearby_text) -> str | None
    may write a text for links that have neither visible text nor a readable target.
    """
    if document is None:
        buffer = io.BytesIO()
        pdf.save(buffer)
        with fitz.open(stream=buffer.getvalue(), filetype="pdf") as opened:
            return describe_links(pdf, ask_ai, opened)
    result = LinkResult()
    words = None
    for index, page in enumerate(pdf.pages):
        annotations = page.obj.get("/Annots")
        if not isinstance(annotations, Array):
            continue
        links = [a for a in annotations if isinstance(a, Dictionary) and a.get("/Subtype") == Name.Link]
        if not any(not str(a.get("/Contents", "")).strip() for a in links):
            continue
        if words is None:
            words = _WORDS[_language(pdf, document)]
        page_words = _page_words(document[index])
        joined = _joined_texts(document[index], links, page_words)
        for annotation in links:
            if str(annotation.get("/Contents", "")).strip():
                continue
            areas = joined.get(annotation.objgen) or _areas_used(document[index], page_words, annotation)
            indexes = _link_words(page_words, areas)
            visible = _visible_from(page_words, indexes, document[index], areas)
            target = describe_target(pdf, annotation, words)
            is_email = bool(target) and target.startswith(words["email"])
            if _readable(visible):
                shown = _target_shown(visible, target, words)
                mode = _needs_sentence(visible)
                sentence = _sentence(page_words, indexes, mode) if mode else ""
                text = sentence or visible
                if not shown:
                    text = f"{text} ({target if is_email else words['to'] + ' ' + target})"
            elif target:
                phrase = target if is_email else f"{words['to']} {target}"
                text = phrase[0].upper() + phrase[1:]
            else:
                nearby = _sentence(page_words, _near(page_words, _areas(document[index], annotation)))
                text = _ask(ask_ai, annotation, index + 1, nearby) if ask_ai else None
                if text:
                    result.by_ai += 1
                else:
                    text = words["link"]
                    result.generic += 1
            annotation["/Contents"] = pikepdf.String(text)
            result.described += 1
    return result


def _near(words: list, areas: list) -> list[int]:
    """The word nearest to a link that has no text of its own (a picture or an empty area), on its line."""
    best, distance = None, None
    for number, word in enumerate(words):
        box = fitz.Rect(word[:4])
        for area in areas:
            if min(box.y1, area.y1) - max(box.y0, area.y0) <= 0:
                continue                                  # not on the same line
            gap = max(area.x0 - box.x1, box.x0 - area.x1, 0.0)
            if gap < 40 and (distance is None or gap < distance):
                best, distance = number, gap
    return [best] if best is not None else []


def _ask(ask_ai, annotation: Dictionary, page_number: int, nearby: str) -> str | None:
    """ask_ai with the text around the link (1.1.8); older callers take only the annotation and the page."""
    try:
        return ask_ai(annotation, page_number, nearby)
    except TypeError:
        return ask_ai(annotation, page_number)
