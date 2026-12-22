"""Where the content of a structure element sits on the page, and what text it shows."""

from __future__ import annotations

import hashlib
import io
import re
import unicodedata
from dataclasses import dataclass

import pdfplumber
from pikepdf import Array, Dictionary, Name, Pdf

from pdfaccessguru.pipeline.PDFAccessGuruCorrect.correctors.structure_repair.tree import is_element, kids, page_of


@dataclass(frozen=True)
class Box:
    page: int
    x0: float
    top: float
    x1: float
    bottom: float

    @property
    def height(self) -> float:
        return self.bottom - self.top

    @property
    def center(self) -> tuple[float, float]:
        return (self.x0 + self.x1) / 2, (self.top + self.bottom) / 2

    def union(self, other: "Box") -> "Box":
        return Box(self.page, min(self.x0, other.x0), min(self.top, other.top),
                   max(self.x1, other.x1), max(self.bottom, other.bottom))

    def vertical_overlap(self, other: "Box") -> float:
        """Shared height as a share of the smaller of the two heights (0 to 1)."""
        if self.page != other.page:
            return 0.0
        shared = min(self.bottom, other.bottom) - max(self.top, other.top)
        smaller = min(self.height, other.height)
        return max(0.0, shared) / smaller if smaller > 0 else 0.0

    def contains_point(self, x: float, y: float) -> bool:
        return self.x0 <= x <= self.x1 and self.top <= y <= self.bottom


_UNREADABLE = re.compile(r"\(cid:\d+\)")           # how pdfplumber shows a letter it cannot read


@dataclass
class _Page:
    signature: str
    boxes: dict[int, Box]
    texts: dict[int, str]
    spaced: dict[int, str] | None = None     # the same text with spaces where letters have a gap


def _signature(page: Dictionary) -> str:
    contents = page.get("/Contents")
    streams = list(contents) if isinstance(contents, Array) else [contents]
    digest = hashlib.sha1()
    for stream in streams:
        try:
            digest.update(stream.read_raw_bytes())
        except Exception:
            digest.update(b"?")
    return digest.hexdigest()


class Layout:
    """
    Reads positions and text of marked content with pdfplumber. Pages are read only when a
    repair needs them. The parsed pages are kept between repairs and re-read when the page
    content changed in between (repairs of the structure tree never change it).
    """

    _cache: dict[int, dict[int, _Page]] = {}

    def __init__(self, pdf: Pdf):
        self.pdf = pdf
        self._page_index = {page.obj.objgen: index for index, page in enumerate(pdf.pages)}
        self._pages = Layout._cache.setdefault(id(pdf), {})
        if len(Layout._cache) > 4:                      # keep only recent documents
            for key in list(Layout._cache)[:-4]:
                del Layout._cache[key]
        self._snapshot: bytes | None = None
        self._plumber = None                 # one open document per snapshot (opening is slow)
        self._mupdf = None                   # 1.1.9: only opened for pages with letters pdfplumber cannot read

    def snapshot(self) -> bytes:
        """The file as it is now, saved once (1.2.4: also when all pages come from the cache, which another
        Layout of the same document filled: the meaning check then read an empty file, "page 0 not in document")."""
        if self._snapshot is None:
            buffer = io.BytesIO()
            self.pdf.save(buffer)
            self._snapshot = buffer.getvalue()
        return self._snapshot

    def _page(self, index: int) -> _Page | None:
        page_obj = self.pdf.pages[index].obj
        signature = _signature(page_obj)
        cached = self._pages.get(index)
        if cached is not None and cached.signature == signature:
            return cached
        self.snapshot()
        boxes: dict[int, Box] = {}
        texts: dict[int, list[str]] = {}
        spaced: dict[int, list[str]] = {}
        last: dict[int, dict] = {}
        readable = None                      # 1.1.9: letters pdfplumber shows as "(cid:12)", read with MuPDF
        try:
            if self._plumber is None:
                self._plumber = pdfplumber.open(io.BytesIO(self._snapshot))
            page = self._plumber.pages[index]
            for objects in page.objects.values():
                for obj in objects:
                    mcid = obj.get("mcid")
                    if not isinstance(mcid, int):
                        continue
                    box = Box(index, float(obj["x0"]), float(obj["top"]), float(obj["x1"]), float(obj["bottom"]))
                    boxes[mcid] = boxes[mcid].union(box) if mcid in boxes else box
                    if obj.get("object_type") == "char":
                        char = obj.get("text") or ""
                        texts.setdefault(mcid, []).append(char)
                        if _UNREADABLE.fullmatch(char):          # people never see "(cid:12)" (1.1.9)
                            readable = readable or self._readable_letters(index, page.chars)
                            char = readable(obj)
                        # many PDFs have no space characters, only gaps: a space where the gap is wide
                        parts, previous = spaced.setdefault(mcid, []), last.get(mcid)
                        if previous is not None and parts and not parts[-1].isspace() and not char.isspace():
                            size = max(float(obj.get("size") or 0), 1.0)
                            if abs(obj["top"] - previous["top"]) > size * 0.5 or obj["x0"] - previous["x1"] > size * 0.15:
                                parts.append(" ")
                        parts.append(char)
                        last[mcid] = obj
            page.close()                                   # free the parsed objects of this page
        except Exception:
            return None
        parsed = _Page(signature, boxes, {mcid: "".join(parts) for mcid, parts in texts.items()},
                       {mcid: "".join(parts) for mcid, parts in spaced.items()})
        self._pages[index] = parsed
        return parsed

    def _readable_letters(self, index: int, plumber_chars: list):
        """For letters pdfplumber cannot read (ligatures and symbols of some LaTeX fonts): the letter MuPDF reads at
        the same place, ligatures written out ("ﬁ" -> "fi"); nothing if none is found (1.1.9, texts people read)."""
        found: list[tuple[float, float, float, float, str]] = []
        try:
            import pymupdf

            if self._mupdf is None:
                self._mupdf = pymupdf.open(stream=self._snapshot, filetype="pdf")
            page = self._mupdf[index]
            for block in page.get_text("rawdict").get("blocks", []):
                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        for glyph in span.get("chars", []):
                            x0, y0, x1, y1 = glyph["bbox"]
                            found.append((x0, y0, x1, y1, glyph.get("c", "")))
        except Exception:
            found = []

        known = [(float(c["x0"]), float(c["x1"]), float(c["top"])) for c in plumber_chars
                 if not _UNREADABLE.fullmatch(c.get("text") or "")]

        def same(a0: float, a1: float, b0: float, b1: float) -> bool:
            return abs(a0 - b0) <= 0.6 and abs(a1 - b1) <= 0.8

        def letter(obj: dict) -> str:
            # the same glyph: same left edge and width; an accent drawn over a letter pdfplumber reads is left out
            left, right = float(obj["x0"]), float(obj["x1"])
            if any(same(left, right, x0, x1) and abs(top - float(obj["top"])) <= 3 for x0, x1, top in known):
                return ""
            y = (float(obj["top"]) + float(obj["bottom"])) / 2
            for x0, y0, x1, y1, char in found:
                if same(left, right, x0, x1) and y0 - 1 <= y <= y1 + 1 \
                        and char.isprintable() and char.strip():
                    return unicodedata.normalize("NFKC", char) if "\ufb00" <= char <= "\ufb06" else char
            return ""

        return letter

    def _refs(self, item, owner) -> list[tuple[int, int]]:
        """(page index, MCID) of all marked content shown by an item."""
        if is_element(item):
            return [ref for kid in kids(item) for ref in self._refs(kid, item)]
        if isinstance(item, int):
            page = page_of(owner)
        elif isinstance(item, Dictionary) and item.get("/Type") == Name("/MCR") and "/Stm" not in item:
            page = item.get("/Pg") or page_of(owner)
            item = item.get("/MCID")
        else:
            return []
        index = self._page_index.get(page.objgen) if isinstance(page, Dictionary) else None
        return [] if index is None or item is None else [(index, int(item))]

    def box(self, item, owner=None) -> Box | None:
        """Bounding box of everything the item shows, or None if unknown or on several pages."""
        refs = self._refs(item, owner)
        if not refs or len({page for page, _ in refs}) > 1:
            return None
        result = None
        for page_index, mcid in refs:
            page = self._page(page_index)
            box = page.boxes.get(mcid) if page else None
            if box is None:
                return None
            result = box if result is None else result.union(box)
        return result

    def text(self, item, owner=None, spaced: bool = False) -> str:
        """The text an item shows. spaced=True puts spaces where letters have a wide gap (for texts
        people read: descriptions, previews); the default keeps the letters as the repairs expect."""
        parts = []
        for page_index, mcid in self._refs(item, owner):
            page = self._page(page_index)
            if page is not None:
                parts.append((page.spaced or {}).get(mcid, "") if spaced else page.texts.get(mcid, ""))
        if spaced:
            return " ".join(" ".join(part.split()) for part in parts if part.strip())
        return " ".join(part for part in parts if part).strip()
