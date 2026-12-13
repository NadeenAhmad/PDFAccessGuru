"""
1.2: which letters a simple font shows, for programs that read the text (ToUnicode).

LaTeX (XeTeX, pdfTeX) embeds its Type 1 fonts (CMR10, CMBX12, CMSY10 ...) as compact font programs (CFF) with
their own built-in encoding and mostly without a ToUnicode table. The automatic check accepts them, because the
glyph names say which letter each code is, and MuPDF reads them that way. Other programs do not: pdfminer and
pdfplumber, and possibly assistive technologies, get "(cid:12)" for the "fi" ligature, "(cid:13)" for "fl" and
"(cid:15)" for a bullet (user feedback).

So every embedded Type 1 font gets a ToUnicode table built from the names of its glyphs: the encoding of the font
dictionary (with its Differences) over the encoding of the font program. Ligatures become their letters ("fi" is
"f" + "i", as screen readers and search expect). An existing ToUnicode table is kept as it is; only the codes it
lacks are added. Codes whose glyph name says nothing (".notdef", names outside the Adobe Glyph List) get no entry,
as before.
"""

from __future__ import annotations

import io
import re
import unicodedata

from pikepdf import Array, Dictionary, Name, Pdf, Stream

from pdfaccessguru.pipeline.PDFAccessGuruCorrect.correctors.font_repair.fonts import (
    STANDARD_ENCODING,
    _BASE_ENCODINGS,
    all_fonts,
    descriptor,
    unicode_of,
)

_SIMPLE_TYPE1 = ("/Type1", "/MMType1")
_DUP = re.compile(rb"dup\s+(\d+)\s*/([^\s/\[\]{}()<>]+)\s+put")


def _builtin_encoding(font: Dictionary) -> dict[int, str] | None:
    """Code -> glyph name of the embedded font program's own encoding (None if there is no program to read)."""
    desc = descriptor(font)
    if desc is None:
        return None
    program = desc.get("/FontFile3")
    if isinstance(program, Stream) and program.get("/Subtype") == Name("/Type1C"):
        try:
            from fontTools.cffLib import CFFFontSet

            fonts = CFFFontSet()
            fonts.decompile(io.BytesIO(program.read_bytes()), None)
            encoding = fonts.topDictIndex[0].Encoding
        except Exception:
            return None
        if isinstance(encoding, str):
            return dict(STANDARD_ENCODING) if encoding == "StandardEncoding" else None
        return {code: name for code, name in enumerate(encoding or []) if name and name != ".notdef"}
    program = desc.get("/FontFile")
    if isinstance(program, Stream):
        try:
            clear = program.read_bytes()[: int(program.get("/Length1", 0)) or None]
        except Exception:
            return None
        if b"/Encoding StandardEncoding" in clear:
            return dict(STANDARD_ENCODING)
        found = {int(code): name.decode("latin-1") for code, name in _DUP.findall(clear) if int(code) < 256}
        return {code: name for code, name in found.items() if name != ".notdef"} or None
    return None


def code_names(font: Dictionary) -> dict[int, str] | None:
    """
    Code -> glyph name of an embedded Type 1 font: its /Encoding (a named encoding, or the font program's own one
    when no base encoding is given) changed by its /Differences. None if it cannot be read.
    """
    encoding = font.get("/Encoding")
    differences = None
    if isinstance(encoding, Dictionary):
        differences = encoding.get("/Differences")
        encoding = encoding.get("/BaseEncoding")
    if encoding is not None and str(encoding) in _BASE_ENCODINGS:
        names = dict(_BASE_ENCODINGS[str(encoding)])
    elif encoding is None:
        names = _builtin_encoding(font)
        if names is None:
            return None
    else:
        return None
    if isinstance(differences, Array):
        code = None
        for item in differences:
            if isinstance(item, int):
                code = int(item)
            elif isinstance(item, Name) and code is not None:
                names[code] = str(item).lstrip("/")
                code += 1
    return names


def text_of(glyph_name: str) -> str:
    """
    The text a glyph shows ("" if its name does not say): Adobe Glyph List names, uniXXXX and uXXXX names, and
    ligatures written as their letters ("fi" -> "fi", "f_f_i" -> "ffi").
    """
    text = unicode_of(glyph_name)
    if not text:
        return ""
    if any(0xFB00 <= ord(char) <= 0xFB06 for char in text):
        text = unicodedata.normalize("NFKC", text)
    for char in text:
        code = ord(char)
        if code < 0x20 or code in (0x7F, 0xFEFF, 0xFFFE, 0xFFFD) or 0xE000 <= code <= 0xF8FF:
            return ""                     # control characters, invalid values and private use say nothing
    return text


def _existing_map(font: Dictionary) -> dict[int, str] | None:
    """The codes of a font's ToUnicode table ({} if it has none, None if it cannot be read or is not 1-byte)."""
    stream = font.get("/ToUnicode")
    if stream is None:
        return {}
    if not isinstance(stream, Stream):
        return None
    try:
        from pdfminer.cmapdb import CMapParser, FileUnicodeMap

        cmap = FileUnicodeMap()
        CMapParser(cmap, io.BytesIO(stream.read_bytes())).run()
        mapped = dict(cmap.cid2unichr)
    except Exception:
        return None
    if any(not isinstance(code, int) or code > 255 for code in mapped):
        return None
    return mapped


def _hex(text: str) -> str:
    return text.encode("utf-16-be").hex().upper()


def tounicode_cmap(mapping: dict[int, str]) -> bytes:
    """A ToUnicode CMap for 1-byte codes."""
    lines = ["/CIDInit /ProcSet findresource begin", "12 dict begin", "begincmap",
             "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def",
             "/CMapName /Adobe-Identity-UCS def", "/CMapType 2 def",
             "1 begincodespacerange", "<00> <FF>", "endcodespacerange"]
    items = sorted(mapping.items())
    for start in range(0, len(items), 100):
        chunk = items[start:start + 100]
        lines.append(f"{len(chunk)} beginbfchar")
        lines.extend(f"<{code:02X}> <{_hex(text)}>" for code, text in chunk)
        lines.append("endbfchar")
    lines += ["endcmap", "CMapName currentdict /CMap defineresource pop", "end", "end"]
    return ("\n".join(lines) + "\n").encode("ascii")


def add_text_mappings(pdf: Pdf) -> int:
    """
    Give every embedded Type 1 font a ToUnicode table for the codes it can show (keeping existing entries).
    Returns how many fonts changed.
    """
    changed = 0
    for font in all_fonts(pdf):
        if font.get("/Subtype") not in [Name(name) for name in _SIMPLE_TYPE1]:
            continue
        names = code_names(font)
        existing = _existing_map(font)
        if not names or existing is None:
            continue
        first, last = font.get("/FirstChar"), font.get("/LastChar")
        try:
            low, high = (int(first), int(last)) if first is not None and last is not None else (0, 255)
        except (TypeError, ValueError):
            low, high = 0, 255
        added = {}
        for code, name in names.items():
            if low <= code <= high and 0 <= code <= 255 and code not in existing:
                text = text_of(name)
                if text:
                    added[code] = text
        if not added:
            continue
        mapping = {**existing, **added}
        font["/ToUnicode"] = pdf.make_stream(tounicode_cmap(mapping))
        changed += 1
    return changed


__all__ = ["add_text_mappings", "code_names", "text_of", "tounicode_cmap"]
