"""1.2: one picture region per figure: chart labels drawn as shapes join their chart, a row of pictures above one
caption is one figure, and separate figures, sub-figures with their own subcaptions and real text stay apart."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pikepdf
import pymupdf as fitz

from pdfaccessguru.pipeline.PDFAccessGuruDetect.verapdf.verapdf_runner import run_verapdf
from pdfaccessguru.tagging.builder import tag_document

_TEXT = "The survey shows clearly that the method works well for most of the documents we tested."
_HEIGHT = 842


def _kids(element) -> list:
    kids = element.get("/K")
    return list(kids) if isinstance(kids, pikepdf.Array) else [kids] if kids is not None else []


def _elements(pdf: pikepdf.Pdf, tag: str) -> list:
    found = []

    def walk(element):
        for kid in _kids(element):
            if isinstance(kid, pikepdf.Dictionary) and "/S" in kid:
                if kid.get("/S") == pikepdf.Name("/" + tag):
                    found.append(kid)
                walk(kid)
    walk(pdf.Root.StructTreeRoot)
    return found


def _boxes(path: Path) -> list[fitz.Rect]:
    """The Figure regions of a tagged file, in page coordinates (y grows downwards), left to right."""
    with pikepdf.open(path) as pdf:
        boxes = []
        for figure in _elements(pdf, "Figure"):
            x0, y0, x1, y1 = (float(value) for value in figure.A.BBox)
            boxes.append(fitz.Rect(x0, _HEIGHT - y1, x1, _HEIGHT - y0))
    return sorted(boxes, key=lambda box: (round(box.y0 / 50), box.x0))


def _marks(path: Path) -> Counter:
    """(operator kind, tag of the marked content around it) for every painted path, picture and text."""
    found: Counter = Counter()
    stack: list[str] = []
    with pikepdf.open(path) as pdf:
        for operands, operator in pikepdf.parse_content_stream(pdf.pages[0]):
            name = str(operator)
            if name in ("BMC", "BDC"):
                stack.append(str(operands[0]))
            elif name == "EMC" and stack:
                stack.pop()
            elif name in ("f", "F", "f*", "S", "s", "B", "b"):
                found[("path", stack[-1] if stack else None)] += 1
            elif name in ("Do", "INLINE IMAGE"):
                found[("picture", stack[-1] if stack else None)] += 1
            elif name in ("Tj", "TJ"):
                found[("text", stack[-1] if stack else None)] += 1
    return found


def _tag(document: fitz.Document, folder: Path) -> Path:
    document.save(folder / "in.pdf")
    with pikepdf.open(folder / "in.pdf") as pdf:
        tag_document(pdf)
        pdf.save(folder / "out.pdf")
    return folder / "out.pdf"


def _outlined(draw) -> fitz.Document:
    """A page whose drawing has its words turned into shapes (outlines), as many plotting programs write them."""
    source = fitz.open()
    draw(source.new_page(width=595, height=_HEIGHT))
    svg = fitz.open(stream=source[0].get_svg_image(text_as_path=True).encode(), filetype="svg")
    document = fitz.open("pdf", svg.convert_to_pdf())
    assert not document[0].get_text().strip()                       # no real text left: only shapes
    return document


def _bar_chart(page: fitz.Page, left: float, top: float, names: tuple, title: str) -> fitz.Rect:
    """A bar chart like the ones a plotting program makes: names left of the bars, ticks, axis titles.
    Returns the area of the bars."""
    bars = left + 115
    for row, name in enumerate(names):
        y = top + row * 22
        page.draw_rect(fitz.Rect(bars, y, bars + 25 + 20 * (len(names) - row), y + 16), color=None,
                       fill=(0.03, 0.23, 0.49))
        page.insert_text((bars - 16 - fitz.get_text_length(name, fontsize=9), y + 12), name, fontsize=9)
    bottom = top + len(names) * 22
    for step in range(3):
        x = bars + step * 50
        page.draw_line((x, top), (x, bottom), color=(0.9, 0.92, 0.95), width=0.6)
        page.insert_text((x - 3, bottom + 10), str(step * 5), fontsize=8)          # tick numbers
    page.insert_text((bars + 35, bottom + 33), "Count", fontsize=10)              # axis title
    page.insert_text((left + 8, bottom - 10), title, fontsize=10, rotate=90)       # axis title, upright
    return fitz.Rect(bars, top, bars + 25 + 20 * len(names), bottom)


_NAMES = ("Understanding CVI", "Diagnosis", "Assistance", "Simulation", "Rehabilitation")


def test_a_chart_with_labels_drawn_as_shapes_is_one_region_with_its_labels(tmp_path):
    document = _outlined(lambda page: _bar_chart(page, 72, 200, _NAMES, "Type of Study"))
    page = document[0]
    page.insert_text((72, 80), "1 Results", fontsize=16, fontname="hebo")
    page.insert_text((72, 120), _TEXT, fontsize=10)
    page.insert_text((72, 134), "It was tested on many files from different sources and programs.", fontsize=10)
    page.insert_text((72, 380), "Figure 1: Number of studies per type", fontsize=9)
    page.insert_text((72, 410), _TEXT, fontsize=10)
    out = _tag(document, tmp_path)
    boxes = _boxes(out)
    assert len(boxes) == 1
    box = boxes[0]
    # the names left of the bars, the upright axis title, the tick numbers and "Count" below are inside
    assert box.x0 < 85 and box.y1 > 200 + 5 * 22 + 30 and box.y0 < 202
    assert box.y1 < 370                                                          # the caption is not
    marks = _marks(out)
    assert marks[("path", "/Artifact")] == 0                                    # no label left as decoration
    assert marks[("text", "/P")] >= 3 and marks[("text", "/Figure")] == 0       # the text stays text
    rules = Counter(v.rule_id for v in run_verapdf(str(out)))
    assert rules["7.1-3"] == 0 and rules["7.3-1"] == 1                          # (the description comes later)


def test_two_charts_with_their_own_subcaptions_stay_two_and_keep_their_labels(tmp_path):
    def draw(page):
        _bar_chart(page, 40, 200, _NAMES, "Type of Study")
        _bar_chart(page, 310, 200, ("Virtual Reality", "Computer Vision", "Machine Learning", "Mixed Reality"),
                   "Type of Technology")
    document = _outlined(draw)
    page = document[0]
    page.insert_text((120, 380), "(a) Type of Study", fontsize=8)
    page.insert_text((390, 380), "(b) Type of Technology", fontsize=8)
    page.insert_text((200, 410), "Figure 3: Summary of findings from the review", fontsize=9)
    out = _tag(document, tmp_path)
    left, right = _boxes(out)
    assert left.x0 < 55 and right.x0 < 325                                     # each with its upright title
    assert left.x1 < 310 < right.x0 + 15                                       # ... and not the other's labels
    assert left.y1 > 200 + 5 * 22 + 30 and right.y1 > 200 + 4 * 22 + 30       # "Count" below each


def _icon(page: fitz.Page, rect: fitz.Rect, shade: int) -> None:
    piece = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 20, 20), False)
    piece.clear_with(shade)
    page.insert_image(rect, pixmap=piece)


_ICONS = (("Unawareness", 50), ("Locating", 50), ("Identifying", 40), ("Reading", 50), ("Mobility", 30))


def _icon_row(page: fitz.Page, top: float, labels: bool = True) -> list[fitz.Rect]:
    """Small pictures of different widths in a row, with gaps of 18-32 pt and a word below each."""
    x, rects = 70.0, []
    for number, (word, width) in enumerate(_ICONS):
        rect = fitz.Rect(x, top, x + width, top + 52)
        rects.append(rect)
        if labels:
            page.insert_text((x + width / 2 - fitz.get_text_length(word, fontsize=8) / 2, top + 75), word, fontsize=8)
        x += width + 18 + 3 * number
    return rects


def test_a_row_of_icons_above_one_caption_is_one_figure_with_its_labels(tmp_path):
    document = _outlined(lambda page: _icon_row(page, 300))                   # the words drawn as shapes
    page = document[0]
    for number, rect in enumerate(_icon_row(page, 300, labels=False)):
        _icon(page, rect, 40 + 40 * number)
    page.insert_text((72, 120), _TEXT, fontsize=10)
    page.insert_text((72, 400), "Figure 1: Overview of challenges identified in the focus groups.", fontsize=9)
    page.insert_text((72, 430), _TEXT, fontsize=10)
    out = _tag(document, tmp_path)
    boxes = _boxes(out)
    assert len(boxes) == 1
    assert boxes[0].x0 < 71 and boxes[0].x1 > 340 and boxes[0].y1 > 370 and boxes[0].y1 < 392   # words, no caption
    marks = _marks(out)
    assert marks[("picture", "/Figure")] == 5 and marks[("path", "/Artifact")] == 0


def test_a_row_of_icons_with_written_labels_is_one_figure(tmp_path):
    document = fitz.open()
    page = document.new_page(width=595, height=_HEIGHT)
    for number, rect in enumerate(_icon_row(page, 300)):                       # the words are real text
        _icon(page, rect, 40 + 40 * number)
    page.insert_text((72, 120), _TEXT, fontsize=10)
    page.insert_text((72, 400), "Figure 1: Overview of challenges identified in the focus groups.", fontsize=9)
    out = _tag(document, tmp_path)
    boxes = _boxes(out)
    assert len(boxes) == 1 and boxes[0].y1 > 370
    marks = _marks(out)
    assert marks[("picture", "/Figure")] == 5 and marks[("text", "/Figure")] == 5


def test_pictures_with_their_own_captions_or_subcaptions_stay_apart(tmp_path):
    document = fitz.open()
    page = document.new_page(width=595, height=_HEIGHT)
    for column in range(2):                                                    # two figures, two captions
        _icon(page, fitz.Rect(72 + column * 230, 100, 282 + column * 230, 240), 60 + 90 * column)
        page.insert_text((72 + column * 230, 258), f"Figure {1 + column}: A sample", fontsize=9)
    for column in range(2):                                                    # sub-figures with subcaptions
        _icon(page, fitz.Rect(72 + column * 230, 320, 282 + column * 230, 460), 60 + 90 * column)
        page.insert_text((150 + column * 230, 476), f"({'ab'[column]}) {('Before', 'After')[column]}", fontsize=8)
    page.insert_text((200, 500), "Figure 3: The room before and after", fontsize=9)
    _icon(page, fitz.Rect(72, 560, 132, 600), 30)                             # a logo and a photo far apart
    _icon(page, fitz.Rect(400, 560, 520, 640), 200)
    page.insert_text((300, 660), "Figure 4: The new building", fontsize=9)
    _icon(page, fitz.Rect(72, 690, 282, 780), 90)                            # a figure in the left column and
    page.insert_text((72, 796), "Figure 5: The old building", fontsize=9)     # a picture without a caption
    _icon(page, fitz.Rect(306, 690, 516, 780), 150)                           # in the right column
    out = _tag(document, tmp_path)
    assert len(_boxes(out)) == 8


def test_text_next_to_a_chart_or_between_pictures_and_caption_is_not_swallowed(tmp_path):
    lines = ("Our results show that most of the studies looked at", "understanding the condition, and only a",
             "few of them looked at rehabilitation or assistance.")
    document = _outlined(lambda page: _bar_chart(page, 40, 200, _NAMES, "Type of Study"))
    page = document[0]
    for number, line in enumerate(lines):                                      # a paragraph right of the chart
        page.insert_text((298, 215 + number * 12), line, fontsize=10)
    page.insert_text((40, 380), "Figure 1: Number of studies per type", fontsize=9)
    for number, rect in enumerate(_icon_row(page, 450, labels=False)):        # icons, then a paragraph, then
        _icon(page, rect, 40 + 40 * number)                                    # the caption
    page.insert_text((72, 530), _TEXT, fontsize=10)
    page.insert_text((72, 544), "It was tested on many files from different sources and programs.", fontsize=10)
    page.insert_text((72, 570), "Figure 2: Overview of challenges identified in the focus groups.", fontsize=9)
    out = _tag(document, tmp_path)
    boxes = _boxes(out)
    chart = boxes[0]
    assert chart.x1 < 296 and chart.x0 < 55                                    # the paragraph stays outside
    assert len(boxes) == 1 + 5                                                 # the icons stay apart
    marks = _marks(out)
    assert marks[("text", "/Figure")] == 0
    with pikepdf.open(out) as pdf:
        assert len(_elements(pdf, "P")) >= 2


def test_a_word_drawn_as_shapes_next_to_a_photo_does_not_join_it(tmp_path):
    """Next to a photo or a logo, words drawn as shapes may be another logo's name: only charts take them."""
    document = _outlined(lambda page: page.insert_text((80, 274), "Energie-Agentur", fontsize=12))
    page = document[0]
    _icon(page, fitz.Rect(72, 150, 172, 250), 120)
    page.insert_text((72, 120), _TEXT, fontsize=10)
    out = _tag(document, tmp_path)
    boxes = _boxes(out)
    assert len(boxes) == 1 and boxes[0].y1 < 252
