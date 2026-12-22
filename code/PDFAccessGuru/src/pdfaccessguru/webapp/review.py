"""
Checking and editing the texts the tool wrote (Phase 7b): document title and language, picture
and formula descriptions, link descriptions and form field descriptions. Everything is read from
the fixed PDF itself, and edits are written back into it, so the page always shows what a screen
reader will read.

A text counts as written by the tool if the original file did not contain it. Title and
language are always shown, because every reader meets them first.
"""

from __future__ import annotations

import hashlib
import os
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf as fitz
import pikepdf
from pikepdf import Array, Dictionary, Name

GROUPS = ("document", "pictures", "formulas", "links", "fields")
_LANGUAGE_TAG = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{1,8})*$")
_MAX_CONTEXT = 200


@dataclass
class Entry:
    key: str                  # what to change: "title", "lang", or "<object>-<generation>-<field>"
    group: str                # one of GROUPS
    text: str
    page: int | None = None   # 1-based
    context: str = ""         # caption, nearby text, link target or field name, to compare with
    has_picture: bool = False
    # 1.1.9: the same as (kind, text) pairs, shown apart from the description on the review page so text from the
    # document is never mistaken for the description or for the tool's own words; kinds: caption, nearby,
    # link_text, goes_to, field_name
    sources: list = field(default_factory=list)


def version(path: Path) -> str:
    """Changes whenever the file changes: edits are only applied to the version they were made on."""
    return hashlib.sha1(path.read_bytes()).hexdigest()[:12]


def _strings_in(pdf: pikepdf.Pdf) -> set[str]:
    """Every Alt, Contents and TU text in a file (to tell texts the tool wrote from existing ones)."""
    found = set()
    for obj in pdf.objects:
        if isinstance(obj, Dictionary):
            for field in ("/Alt", "/Contents", "/TU"):
                value = obj.get(field)
                if isinstance(value, pikepdf.String):
                    found.add(str(value).strip())
    return found


def _key(obj, field: str) -> str:
    number, generation = obj.objgen
    return f"{number}-{generation}-{field}"


def _kids(element) -> list:
    kids = element.get("/K")
    return list(kids) if isinstance(kids, Array) else [kids] if kids is not None else []


def _elements(pdf: pikepdf.Pdf):
    """(element, parent, index in parent) for every structure element, in reading order."""
    root = pdf.Root.get("/StructTreeRoot")
    if not isinstance(root, Dictionary):
        return
    stack = [(kid, root, index) for index, kid in reversed(list(enumerate(_kids(root))))]
    seen = set()
    while stack:
        element, parent, index = stack.pop()
        if not isinstance(element, Dictionary) or "/S" not in element or element.objgen in seen:
            continue
        seen.add(element.objgen)
        yield element, parent, index
        stack += [(kid, element, i) for i, kid in reversed(list(enumerate(_kids(element))))]


def _role(pdf: pikepdf.Pdf, element) -> str:
    role = str(element.get("/S"))
    role_map = pdf.Root.StructTreeRoot.get("/RoleMap")
    for _ in range(5):                                   # custom names map to standard ones
        if isinstance(role_map, Dictionary) and role in role_map:
            role = str(role_map[role])
        else:
            break
    return role.lstrip("/")


class Texts:
    """
    Text and position of structure elements. pdfplumber gives single letters; many PDFs have no
    space characters but only gaps, so a space is put where the gap between two letters is wide
    or a new line starts.
    """

    def __init__(self, pdf: pikepdf.Pdf):
        from pdfaccessguru.pipeline.PDFAccessGuruCorrect.correctors.structure_repair.layout import Layout

        self.pdf = pdf
        self.layout = Layout(pdf)

    @property
    def _data(self) -> bytes | None:
        return self.layout.snapshot() if len(self.pdf.pages) else None

    def _page(self, index: int):
        return self.layout._page(index)

    def text(self, element) -> str:
        return self.layout.text(element, spaced=True)

    def box(self, element):
        return self.layout.box(element)


def document_title(pdf: pikepdf.Pdf) -> str:
    try:            # read only: as a "with" block, pikepdf would write the metadata back and sync it
        title = str(pdf.open_metadata().get("dc:title") or "")
    except Exception:
        title = ""
    return title or str(pdf.docinfo.get("/Title") or "")


def collect(fixed: Path, original: Path, progress=None, boxes: dict | None = None) -> list[Entry]:
    """
    The texts to review. progress(done, total) is told after each picture and formula (1.1.7: the
    review page shows how far it is); boxes, if given, gets where each picture is, so the page can
    show the pictures without reading the file again.
    """
    with pikepdf.open(original) as source:
        existing = _strings_in(source)
    entries: list[Entry] = []
    with pikepdf.open(fixed) as pdf:
        entries.append(Entry("title", "document", document_title(pdf)))
        entries.append(Entry("lang", "document", str(pdf.Root.get("/Lang") or "")))
        page_numbers = {page.obj.objgen: number for number, page in enumerate(pdf.pages, start=1)}
        layout = Texts(pdf)
        items = [(element, parent, index, role) for element, parent, index in _elements(pdf)
                 for role in (_role(pdf, element),) if role in ("Figure", "Formula")]
        if progress:
            progress(0, len(items))
        for done, (element, parent, index, role) in enumerate(items, start=1):
            alt = element.get("/Alt")
            text = str(alt).strip() if isinstance(alt, pikepdf.String) else ""
            if not (text in existing and text):
                page = element.get("/Pg")
                box = layout.box(element)
                key = _key(element, "Alt")
                if box is not None and boxes is not None:
                    boxes[key] = box
                sources = _nearby_sources(pdf, layout, parent, index)
                entries.append(Entry(key, "pictures" if role == "Figure" else "formulas", text,
                                     page=box.page + 1 if box else page_numbers.get(page.objgen) if isinstance(page, Dictionary) else None,
                                     context=_as_context(sources), has_picture=box is not None, sources=sources))
            if progress:
                progress(done, len(items))
        with fitz.open(fixed) as document:
            for number, page in enumerate(pdf.pages, start=1):
                for annotation in page.obj.get("/Annots") or []:
                    if not isinstance(annotation, Dictionary):
                        continue
                    subtype = annotation.get("/Subtype")
                    field = "/Contents" if subtype == Name.Link else "/TU" if subtype == Name.Widget else None
                    if field is None:
                        continue
                    target = annotation if field == "/Contents" or "/T" in annotation else annotation.get("/Parent", annotation)
                    value = target.get(field)
                    text = str(value).strip() if isinstance(value, pikepdf.String) else ""
                    if text in existing and text:
                        continue
                    sources = _annotation_sources(document, number, annotation, target)
                    entries.append(Entry(_key(target, field.lstrip("/")), "links" if field == "/Contents" else "fields",
                                         text, page=number, context=_as_context(sources), sources=sources))
    return entries


_CONTEXT_LABELS = {"caption": "Caption", "nearby": "Nearby text", "link_text": "Text on the page",
                   "goes_to": "Goes to", "field_name": "Field name"}


def _as_context(sources: list) -> str:
    return ". ".join(f"{_CONTEXT_LABELS[kind]}: {text}" for kind, text in sources)


def _nearby_sources(pdf, layout, parent, index) -> list:
    """The caption of a picture, or else the text just before or after it, as [(kind, text)]; 1.1.9: whole
    sentences, never cut inside one."""
    from pdfaccessguru.whole_sentences import whole_sentences

    siblings = _kids(parent)
    for offset in (1, -1, 2, -2):
        position = index + offset
        if 0 <= position < len(siblings) and isinstance(siblings[position], Dictionary) and "/S" in siblings[position]:
            text = layout.text(siblings[position])
            if text:
                kind = "caption" if _role(pdf, siblings[position]) == "Caption" else "nearby"
                return [(kind, whole_sentences(" ".join(text.split()), _MAX_CONTEXT))]
    return []


def _nearby_text(pdf, layout, parent, index) -> str:
    return _as_context(_nearby_sources(pdf, layout, parent, index))


def _annotation_sources(document, number: int, annotation, target) -> list:
    """What a link or form field shows in the document, as [(kind, text)]."""
    from pdfaccessguru.whole_sentences import whole_sentences

    if annotation.get("/Subtype") == Name.Widget:
        name = target.get("/T")
        return [("field_name", str(name))] if name is not None else []
    from pdfaccessguru.pipeline.PDFAccessGuruCorrect.correctors.descriptions.links import link_text_and_sentence

    parts = []
    rect = annotation.get("/Rect")
    if isinstance(rect, Array) and len(rect) == 4:
        # 1.1.8: whole words inside the link area, and the sentence the link stands in (see links.py)
        visible, sentence = link_text_and_sentence(document[number - 1], annotation)
        shown = sentence or visible
        if shown:
            parts.append(("link_text", whole_sentences(shown, _MAX_CONTEXT).rstrip(" .")))   # 1.1.9: never cut
    action = annotation.get("/A")
    if isinstance(action, Dictionary) and action.get("/URI") is not None:
        parts.append(("goes_to", str(action.URI)))                                      # 1.1.9: the whole address
    elif annotation.get("/Dest") is not None or (isinstance(action, Dictionary) and action.get("/S") == Name.GoTo):
        parts.append(("goes_to", "a place in this document"))
    return parts


def _annotation_context(document, number: int, annotation, target) -> str:
    return _as_context(_annotation_sources(document, number, annotation, target))


def picture(fixed: Path, key: str) -> bytes | None:
    """A picture of the area a figure or formula covers (for sighted readers), as PNG."""
    from pdfaccessguru.pipeline.PDFAccessGuruCorrect.correctors.structure_repair.layout import Layout

    number, generation, _ = key.split("-", 2)
    with pikepdf.open(fixed) as pdf:
        try:
            element = pdf.get_object((int(number), int(generation)))
        except Exception:
            return None
        box = Layout(pdf).box(element) if isinstance(element, Dictionary) else None
    if box is None:
        return None
    with fitz.open(fixed) as document:
        return _render_box(document, box)


def _render_box(document, box) -> bytes | None:
    page = document[box.page]
    clip = fitz.Rect(box.x0, box.top, box.x1, box.bottom) & page.rect
    if clip.is_empty:
        return None
    zoom = min(2.0, 500 / max(clip.width, clip.height, 1))
    return page.get_pixmap(clip=clip, matrix=fitz.Matrix(zoom, zoom)).tobytes("png")


class EditError(ValueError):
    """Why nothing was saved ("empty", "language", ...); key (1.2): the field it is about, if any."""

    def __init__(self, reason: str, key: str = "") -> None:
        super().__init__(reason)
        self.key = key


def apply(fixed: Path, changes: dict[str, str], show: dict[str, str] | None = None) -> int:
    """
    Write changed texts into the PDF, and show pictures that were hidden as decoration (key ->
    description). Returns how many things changed. Empty texts and invalid language tags are
    refused (EditError), because they would make the file worse. Everything is saved at once:
    saving renumbers the objects the keys refer to. 1.2: a text that is the same as in the file is
    skipped, also an empty one (an empty picture description the user did not touch must never stop
    the saving of other changes).
    """
    changed = 0
    with pikepdf.open(fixed) as pdf:
        for key, description in (show or {}).items():
            changed += _unhide(pdf, key, description)
        for key, text in changes.items():
            text = " ".join(text.split())
            current = _current_text(pdf, key)
            if current is not None and text == " ".join(current.split()):
                continue
            if not text:
                raise EditError("empty", key)
            if key == "title":
                if document_title(pdf) != text:
                    pdf.docinfo["/Title"] = text
                    with pdf.open_metadata(set_pikepdf_as_editor=False) as metadata:
                        metadata["dc:title"] = text
                    changed += 1
                continue
            if key == "lang":
                if not _LANGUAGE_TAG.match(text):
                    raise EditError("language", key)
                if str(pdf.Root.get("/Lang") or "") != text:
                    pdf.Root["/Lang"] = pikepdf.String(text)
                    changed += 1
                continue
            number, generation, field = key.split("-", 2)
            if field not in ("Alt", "Contents", "TU"):
                continue
            obj = pdf.get_object((int(number), int(generation)))
            if not isinstance(obj, Dictionary):
                continue
            if str(obj.get("/" + field) or "") != text:
                obj["/" + field] = pikepdf.String(text)
                if field == "Alt":
                    _follow_language(pdf, obj, text)
                changed += 1
        if changed:
            temporary = fixed.with_name(fixed.name + ".saving")
            pdf.save(temporary)
    if changed:
        os.replace(temporary, fixed)
    return changed


def _current_text(pdf: pikepdf.Pdf, key: str) -> str | None:
    """1.2: the text a review field shows now in the file ("" if it has none), or None if the key does not name
    a picture or formula element, a link or a form field of this file."""
    if key == "title":
        return document_title(pdf)
    if key == "lang":
        return str(pdf.Root.get("/Lang") or "")
    try:
        number, generation, field = key.split("-", 2)
        obj = pdf.get_object((int(number), int(generation)))
    except Exception:
        return None
    if not isinstance(obj, Dictionary):
        return None
    kind_fits = {"Alt": "/S" in obj, "Contents": obj.get("/Subtype") == Name.Link,
                 "TU": "/FT" in obj or "/Kids" in obj or "/T" in obj}.get(field, False)
    if not kind_fits:
        return None
    value = obj.get("/" + field)
    return str(value) if isinstance(value, pikepdf.String) else ""


def _follow_language(pdf: pikepdf.Pdf, element: Dictionary, text: str) -> None:
    """
    1.1.8: a picture whose description is in another language than the document has its own /Lang. When a person
    rewrites the description, that language follows the new text if it is recognised reliably: back to the
    document's language (the element's own /Lang is removed), or another language (set). Otherwise nothing changes.
    """
    from pdfaccessguru.pipeline.text_language import nearby_language, primary

    own = primary(element.get("/Lang"))
    written = nearby_language(text) if own else None          # only elements with their own language
    if not written or written == own:
        return
    if written == primary(pdf.Root.get("/Lang")):
        del element["/Lang"]
    else:
        element["/Lang"] = pikepdf.String(written)


# ---------------------------------------------------------------- what was hidden as decoration

MIN_PICTURE = 16          # points; smaller drawings (bullets, rules) are not listed


@dataclass
class HiddenPicture:
    key: str                  # "img-<object>-<generation>" of the picture
    pages: list[int]          # 1-based pages where it is hidden
    first: tuple[int, tuple[float, float, float, float]]   # page index and box (PDF coordinates)


def _matrix(a, b) -> list[float]:
    return [a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3], a[2] * b[0] + a[3] * b[2],
            a[2] * b[1] + a[3] * b[3], a[4] * b[0] + a[5] * b[2] + b[4], a[4] * b[1] + a[5] * b[3] + b[5]]


def _hidden_draws(pdf: pikepdf.Pdf, page: pikepdf.Page):
    """(operator index, picture object, box) for every picture drawn inside decoration on a page."""
    xobjects = (page.obj.get("/Resources") or Dictionary()).get("/XObject") or Dictionary()
    ctm, stack, marks = [1.0, 0, 0, 1.0, 0, 0], [], []
    for index, (operands, operator) in enumerate(pikepdf.parse_content_stream(page)):
        name = str(operator)
        if name == "q":
            stack.append(list(ctm))
        elif name == "Q" and stack:
            ctm = stack.pop()
        elif name == "cm" and len(operands) == 6:
            ctm = _matrix([float(v) for v in operands], ctm)
        elif name in ("BMC", "BDC"):
            marks.append(str(operands[0]) if operands else "")
        elif name == "EMC" and marks:
            marks.pop()
        elif name == "Do" and "/Artifact" in marks:
            xobject = xobjects.get(str(operands[0]))
            if isinstance(xobject, pikepdf.Stream) and xobject.get("/Subtype") == Name.Image:
                corners = [(x * ctm[0] + y * ctm[2] + ctm[4], x * ctm[1] + y * ctm[3] + ctm[5])
                           for x, y in ((0, 0), (1, 0), (0, 1), (1, 1))]
                xs, ys = [c[0] for c in corners], [c[1] for c in corners]
                yield index, xobject, (min(xs), min(ys), max(xs), max(ys))


def hidden_pictures(fixed: Path, progress=None) -> list[HiddenPicture]:
    """Pictures the file shows only as decoration (one entry per picture, with the pages it is on).
    progress(done, total) is told after each page."""
    found: dict[str, HiddenPicture] = {}
    with pikepdf.open(fixed) as pdf:
        count = len(pdf.pages)
        for page_index, page in enumerate(pdf.pages):
            if progress:
                progress(page_index, count)
            try:
                draws = list(_hidden_draws(pdf, page))
            except Exception:
                continue
            for _, xobject, box in draws:
                if box[2] - box[0] < MIN_PICTURE or box[3] - box[1] < MIN_PICTURE:
                    continue
                key = "img-{}-{}".format(*xobject.objgen)
                entry = found.setdefault(key, HiddenPicture(key, [], (page_index, box)))
                if page_index + 1 not in entry.pages:
                    entry.pages.append(page_index + 1)
    return list(found.values())


def hidden_text(fixed: Path, limit: int = 12, progress=None) -> list[tuple[str, int]]:
    """Lines of text shown only as decoration (page headers, footers, page numbers), with how many
    pages each is on (numbers are ignored when counting, so "Page 1" and "Page 2" count together).
    progress(done, total) is told after each page."""
    import pdfplumber

    lines: dict[str, tuple[str, set]] = {}
    try:
        with pdfplumber.open(fixed) as document:
            for page_index, page in enumerate(document.pages):
                if progress:
                    progress(page_index, len(document.pages))
                rows: dict[int, list] = {}
                for char in page.chars:
                    if char.get("tag") == "Artifact":
                        rows.setdefault(round(char["top"] / 3), []).append(char)
                for chars in rows.values():
                    chars.sort(key=lambda c: c["x0"])
                    text, previous = "", None
                    for char in chars:
                        if previous is not None and char["x0"] - previous["x1"] > max(char["size"], 1) * 0.15:
                            text += " "
                        text += char["text"]
                        previous = char
                    text = " ".join(text.split())
                    if sum(c.isalnum() for c in text) < 1:
                        continue
                    key = re.sub(r"\d+", "#", text)
                    shown, pages = lines.setdefault(key, (text, set()))
                    pages.add(page.page_number)
    except Exception:
        return []
    return [(text, len(pages)) for text, pages in list(lines.values())[:limit]]


def hidden_picture_png(fixed: Path, key: str) -> bytes | None:
    for entry in hidden_pictures(fixed):
        if entry.key == key:
            with fitz.open(fixed) as document:
                return _render_hidden(document, entry)
    return None


def _render_hidden(document, entry: HiddenPicture) -> bytes | None:
    page_index, (x0, y0, x1, y1) = entry.first
    page = document[page_index]
    clip = (fitz.Rect(x0, y0, x1, y1) * page.transformation_matrix) & page.rect
    if clip.is_empty:
        return None
    zoom = min(2.0, 500 / max(clip.width, clip.height, 1))
    return page.get_pixmap(clip=clip, matrix=fitz.Matrix(zoom, zoom)).tobytes("png")


# ---------------------------------------------------------------- the whole review page at once (1.1.7)

@dataclass
class ReviewData:
    """
    Everything the review page shows for one version of the fixed file, read once. The pictures are
    cut from an in-memory copy of that version, so showing a picture does not read the file again
    (before 1.1.7 every picture read the whole file, which took seconds for long files).
    """
    version: str
    entries: list[Entry]
    hidden: list[HiddenPicture]
    lines: list[tuple[str, int]]
    boxes: dict
    data: bytes = field(repr=False, default=b"")
    pages_signature: str = ""            # what the pages show (see _pages_signature)
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _document: object = field(default=None, repr=False)

    def _open(self):
        if self._document is None:
            self._document = fitz.open(stream=self.data, filetype="pdf")
        return self._document

    def picture(self, key: str) -> bytes | None:
        """The picture of a picture or formula on the page, or None if this version has no such picture."""
        box = self.boxes.get(key)
        if box is None:
            return None
        with self.lock:                       # one document is never used by two requests at once
            return _render_box(self._open(), box)

    def hidden_picture(self, key: str) -> bytes | None:
        entry = next((entry for entry in self.hidden if entry.key == key), None)
        if entry is None:
            return None
        with self.lock:
            return _render_hidden(self._open(), entry)

    def close(self) -> None:
        with self.lock:
            if self._document is not None:
                self._document.close()
                self._document = None


def _feed(obj, digest, seen: dict) -> None:
    """Add an object to a signature by what it contains, not by its object number (saving renumbers objects)."""
    if isinstance(obj, (Dictionary, Array, pikepdf.Stream)) and obj.is_indirect:
        if obj.objgen in seen:                                # shared (a font on many pages) or a loop
            digest.update(b"@%d" % seen[obj.objgen])
            return
        seen[obj.objgen] = len(seen)
    if isinstance(obj, pikepdf.Stream):
        raw = obj.read_raw_bytes()
        digest.update(b"S%d:" % len(raw))
        digest.update(raw)
        obj = obj.stream_dict
    if isinstance(obj, Dictionary):
        digest.update(b"{")
        for key in sorted(obj.keys()):
            if key in ("/Parent", "/P"):                      # links up the page or tag tree, not what is shown
                continue
            digest.update(key.encode("utf-8", "surrogateescape") + b"=")   # names can hold any bytes
            _feed(obj[key], digest, seen)
        digest.update(b"}")
    elif isinstance(obj, Array):
        digest.update(b"[")
        for item in obj:
            _feed(item, digest, seen)
        digest.update(b"]")
    elif isinstance(obj, pikepdf.Object):                     # names and strings, also with binary content
        digest.update(obj.unparse() + b";")
    else:                                                     # numbers, true/false, null
        digest.update(repr(obj).encode() + b";")


def _pages_signature(pdf: pikepdf.Pdf) -> str:
    """
    Changes whenever what a page shows can change: the content of every page and its resources (fonts,
    pictures). Saving texts on the review page (descriptions, title, language) leaves it as it is; showing
    a hidden picture changes it. Returns "" if a page cannot be read (then nothing is reused).
    """
    digest, seen = hashlib.sha1(), {}
    try:
        for page in pdf.pages:
            _feed(page.obj.get("/Contents"), digest, seen)
            _feed(page.obj.get("/Resources"), digest, seen)
            digest.update(b"|")
    except Exception:
        return ""
    return digest.hexdigest()


TEXT_STEPS = 4            # reading a page's text takes about four times as long as one picture description


def prepare(fixed: Path, original: Path, progress=None, previous: ReviewData | None = None) -> ReviewData:
    """
    Read everything the review page shows. progress(done, total) counts steps: one per picture or
    formula, one per page for pictures hidden as decoration, and TEXT_STEPS per page for text hidden
    as decoration, so the percentage moves about evenly. The total is known after the first call.
    previous: the data of the version before a save; when the pages show the same as then (only
    texts were changed), the hidden text is taken from it instead of reading every page again.
    """
    data = fixed.read_bytes()
    with pikepdf.open(fixed) as pdf:
        pages = len(pdf.pages)
        signature = _pages_signature(pdf)
    reuse = bool(signature) and previous is not None and previous.pages_signature == signature
    text_steps = 0 if reuse else TEXT_STEPS * pages
    report = progress or (lambda done, total: None)
    items = [0]

    def on_items(done: int, total: int) -> None:
        items[0] = total
        report(done, total + pages + text_steps)

    boxes: dict = {}
    entries = collect(fixed, original, progress=on_items, boxes=boxes)
    first = items[0]
    total = first + pages + text_steps
    hidden = hidden_pictures(fixed, progress=lambda done, count: report(first + done, total))
    if reuse:
        lines = previous.lines
    else:
        lines = hidden_text(fixed, progress=lambda done, count: report(first + pages + TEXT_STEPS * done, total))
    report(total, total)
    return ReviewData(hashlib.sha1(data).hexdigest()[:12], entries, hidden, lines, boxes, data, signature)


def _parent_tree_array(root, key: int):
    """The parent tree entry (array of owners by MCID) of a page, in a flat or one-level tree."""
    tree = root.get("/ParentTree")
    for node in [tree] + list((tree.get("/Kids") or []) if isinstance(tree, Dictionary) else []):
        nums = node.get("/Nums") if isinstance(node, Dictionary) else None
        if isinstance(nums, Array):
            for i in range(0, len(nums) - 1, 2):
                if int(nums[i]) == key:
                    return nums, i + 1
    return None, None


_CONTAINERS = ("L", "LI", "LBody", "Lbl", "Table", "TR", "TH", "TD", "THead", "TBody", "TFoot", "TOC", "TOCI", "Span", "Link")


def _unhide(pdf: pikepdf.Pdf, key: str, description: str) -> int:
    """
    Show a picture that was hidden as decoration to assistive technologies: every place it is drawn
    as decoration becomes a Figure with the given description, placed in the reading order after
    the text above it. Returns how many places changed. Raises EditError if the file's tag tree
    cannot take it.
    """
    description = " ".join(description.split())
    if not description:
        raise EditError("empty_picture", "describe-" + key)       # 1.2: the field the message is about
    changed = 0
    root = pdf.Root.get("/StructTreeRoot")
    if not isinstance(root, Dictionary):
        raise EditError("structure")
    texts = Texts(pdf)
    elements = [(element, parent) for element, parent, _ in _elements(pdf)]
    for page_index, page in enumerate(pdf.pages):
        draws = [(index, box) for index, xobject, box in _hidden_draws(pdf, page)
                 if "img-{}-{}".format(*xobject.objgen) == key]
        if not draws:
            continue
        operations = list(pikepdf.parse_content_stream(page))
        used = [int(o[1]["/MCID"]) for o, op in operations
                if str(op) == "BDC" and len(o) > 1 and isinstance(o[1], Dictionary) and "/MCID" in o[1]]
        mcid = max(used, default=-1) + 1
        if "/StructParents" not in page.obj:
            next_key = int(root.get("/ParentTreeNextKey", len(pdf.pages)))
            page.obj["/StructParents"] = next_key
            root["/ParentTreeNextKey"] = next_key + 1
            tree = root.get("/ParentTree")
            if not isinstance(tree, Dictionary):
                tree = pdf.make_indirect(Dictionary(Nums=Array()))
                root["/ParentTree"] = tree
            if isinstance(tree.get("/Nums"), Array):
                tree.Nums.extend([next_key, Array()])
        nums, slot = _parent_tree_array(root, int(page.obj.StructParents))
        if nums is None:
            raise EditError("structure")
        owners = nums[slot]
        if not isinstance(owners, Array):
            owners = Array([owners]) if owners is not None else Array()
            nums[slot] = owners
        page_height = float(page.obj.MediaBox[3])
        replacements: dict[int, list] = {}
        for index, box in draws:
            figure = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.Figure, Pg=page.obj, K=mcid,
                                                  Alt=pikepdf.String(description)))
            # in reading order: after the last element on this page that starts above the picture
            top = page_height - box[3]
            anchor = None
            for element, parent in elements:
                found = texts.box(element)
                if found is not None and found.page == page_index and found.top <= top:
                    anchor = (element, parent)
            while anchor is not None and str(anchor[0].get("/S")).lstrip("/") in _CONTAINERS:
                anchor = _climb(anchor, elements)
            if anchor is None:
                parent = root.K[0] if isinstance(root.get("/K"), Array) and len(root.K) and "/S" in root.K[0] else root
                kids = parent.get("/K")
                parent["/K"] = Array([figure] + (list(kids) if isinstance(kids, Array) else [kids] if kids is not None else []))
            else:
                element, parent = anchor
                kids = list(parent.K) if isinstance(parent.get("/K"), Array) else [parent.get("/K")]
                position = next(i for i, kid in enumerate(kids) if isinstance(kid, Dictionary) and kid.objgen == element.objgen)
                parent["/K"] = Array(kids[:position + 1] + [figure] + kids[position + 1:])
            figure["/P"] = parent
            while len(owners) <= mcid:
                owners.append(None)
            owners[mcid] = figure
            replacements[index] = [([Name.Figure, Dictionary(MCID=mcid)], pikepdf.Operator("BDC"))]
            mcid += 1
            changed += 1
        # the picture leaves its decoration block: close it before, open a Figure, reopen after
        out = []
        for index, (operands, operator) in enumerate(operations):
            if index in replacements:
                out.append(([], pikepdf.Operator("EMC")))
                out += replacements[index]
                out.append((operands, operator))
                out.append(([], pikepdf.Operator("EMC")))
                out.append(([Name.Artifact], pikepdf.Operator("BMC")))
            else:
                out.append((operands, operator))
        page.obj["/Contents"] = pdf.make_stream(pikepdf.unparse_content_stream(out))
    return changed


def _climb(anchor, elements):
    """From an element inside a list, table or link, up to the block that holds it."""
    element, parent = anchor
    for e, p in elements:
        if e.objgen == parent.objgen:
            return (e, p)
    return None
