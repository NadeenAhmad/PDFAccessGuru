"""
1.2: tables without a full grid of lines. Academic tables (LaTeX booktabs, most journal styles)
have no vertical lines and only two or three horizontal rules (above the table, under the header
row, below the table), so the table finder of PyMuPDF, which needs a grid, does not see them.
Some PDFs (e.g. printed through Ghostscript) also draw every rule as a thin filled rectangle or
as a tiny picture stretched into a line.

Such a table is found from its rules and from text set out in aligned columns:

- A rule is a straight line, a thin rectangle or a picture at most RULE points thick. Rules of
  the same length stacked above each other, with no caption between them, frame one table;
  shorter rules between them (under a group heading) and vertical rules touching them belong
  to it too.
- The columns are the gaps that run through every row with more than one cell (or the vertical
  rules, where there are some); the rows are the bands between the rules, or the lines of text
  where a band holds several rows.
- The header row is the text above the first rule that runs under the whole table (at most
  three lines); a table with rules only above and below has none, and a table without rules
  takes its first row as the header. A label set beside several rows in the first column (a
  group) spans them.
- A table found next to a "Table N" caption may have no rules at all (text in aligned columns
  right below or above the caption). A table without a caption needs strong evidence: rules
  above, under the header row and below, at least three columns and three rows.

Running text, two-column pages, lists, references, tables of contents and charts are never
tables: prose lines, list markers, dot leaders, curves, pictures or bars inside the area,
columns that run together or cells that do not line up leave the text as it is (a wrong table
is worse for a screen reader than paragraphs).

layout.py calls find_open_tables() for every page after PyMuPDF's own table finder, with the
table captions of the page; rule_lines() gives that finder the rules drawn as pictures.
"""

from __future__ import annotations

import re
import statistics

import pymupdf as fitz

from pdfaccessguru.tagging import figures

RULE = 1.5               # rules are at most this thick (points)
MIN_RULE = 20.0          # ... and horizontal ones at least this long
SAME_END = 4.0           # rules framing one table start and end within this distance
MAX_GAP = 0.6            # rules of one table are at most this share of the page height apart
CAPTION_REACH = 36.0     # a caption at most this far above or below the table belongs to it
_LEADER = re.compile(r"(\.\s?){4,}|…{2,}|_{4,}")                                 # "Introduction ....... 3"
_MARKER = re.compile(r"^(?:[•‣▪▫●○◦⁃∙➢►▸▹■□◆◇❖✓✔➤➔◾◽⦁\-–—*·]|\(?\d{1,3}[.)]|\[\d{1,4}\]|\(?[a-zA-Z][.)]|"
                     r"\(?[ivxlc]{1,5}[.)])$")
_LETTERS = re.compile(r"[^\W\d_]")


class _Word:
    __slots__ = ("rect", "text")

    def __init__(self, rect: fitz.Rect, text: str):
        self.rect, self.text = rect, text

    @property
    def middle(self) -> float:
        return (self.rect.y0 + self.rect.y1) / 2

    @property
    def center(self) -> float:
        return (self.rect.x0 + self.rect.x1) / 2


class _Line:
    """Words at one height, cut into segments where the gap between two words is a column gap."""

    def __init__(self, words: list[_Word]):
        self.words = sorted(words, key=lambda word: word.rect.x0)
        self.y0 = min(word.rect.y0 for word in words)
        self.y1 = max(word.rect.y1 for word in words)
        self.segments: list[list[_Word]] = []

    def cut(self, gap: float) -> None:
        self.segments = [[self.words[0]]]
        for word in self.words[1:]:
            if word.rect.x0 - self.segments[-1][-1].rect.x1 > gap:
                self.segments.append([word])
            else:
                self.segments[-1].append(word)

    @staticmethod
    def span(segment: list[_Word]) -> tuple[float, float]:
        return min(word.rect.x0 for word in segment), max(word.rect.x1 for word in segment)


def _segment(rect: fitz.Rect) -> tuple[bool, fitz.Rect] | None:
    """(horizontal?, rect) when a rectangle is thin enough to be a rule, else None."""
    if rect.height <= RULE and rect.width >= MIN_RULE:
        return True, rect
    if rect.width <= RULE and rect.height >= 5:
        return False, rect
    return None


def rules(page: fitz.Page, data: dict) -> tuple[list[fitz.Rect], list[fitz.Rect], list[fitz.Rect]]:
    """
    The horizontal and vertical rules of a page (straight lines, thin rectangles, thin pictures),
    and the thin pictures alone (PyMuPDF's table finder does not see those).
    """
    horizontal: list[fitz.Rect] = []
    vertical: list[fitz.Rect] = []
    pictures: list[fitz.Rect] = []
    for drawing in figures._drawings(page):
        if not figures._visible(drawing) or (drawing.get("width") or 0) > 3:
            continue
        stroke = drawing.get("color")
        if drawing.get("fill") is None and stroke is not None and all(value > 0.99 for value in stroke):
            continue                                          # a white line: not seen
        seen = figures._expanded(fitz.Rect(drawing["rect"]), 2)
        for entry in drawing.get("items", []):
            if entry[0] == "l":
                start, end = entry[1], entry[2]
                rect = fitz.Rect(min(start.x, end.x), min(start.y, end.y), max(start.x, end.x), max(start.y, end.y))
            elif entry[0] == "re":
                rect = fitz.Rect(entry[1]).normalize()
            elif entry[0] == "qu" and entry[1].is_rectangular:
                rect = fitz.Rect(entry[1].rect)
            else:
                continue
            if not figures._touching(rect, seen, 0):
                continue                                      # clipped away
            found = _segment(rect)
            if found:
                (horizontal if found[0] else vertical).append(found[1])
    for block in data.get("blocks", []):
        if block.get("type") == 1:
            found = _segment(fitz.Rect(block["bbox"]))
            if found:
                (horizontal if found[0] else vertical).append(found[1])
                pictures.append(found[1])
    return horizontal, vertical, pictures


def rule_lines(pictures: list[fitz.Rect]) -> list[tuple[fitz.Point, fitz.Point]]:
    """Thin pictures as lines, for PyMuPDF's table finder (add_lines)."""
    lines = []
    for rect in pictures:
        if rect.height <= RULE:
            middle = (rect.y0 + rect.y1) / 2
            lines.append((fitz.Point(rect.x0, middle), fitz.Point(rect.x1, middle)))
        else:
            middle = (rect.x0 + rect.x1) / 2
            lines.append((fitz.Point(middle, rect.y0), fitz.Point(middle, rect.y1)))
    return lines


def _merged_rules(horizontal: list[fitz.Rect]) -> list[fitz.Rect]:
    """Pieces of one rule (side by side, or a thick rule drawn as two thin ones) are one rule."""
    merged: list[fitz.Rect] = []
    for rect in sorted(horizontal, key=lambda r: (round(r.y0), r.x0)):
        for other in merged:
            if abs((other.y0 + other.y1) / 2 - (rect.y0 + rect.y1) / 2) <= 2.0 and \
                    rect.x0 <= other.x1 + 2 and other.x0 <= rect.x1 + 2:
                other.x0, other.x1 = min(other.x0, rect.x0), max(other.x1, rect.x1)
                other.y0, other.y1 = min(other.y0, rect.y0), max(other.y1, rect.y1)
                break
        else:
            merged.append(fitz.Rect(rect))
    return sorted(merged, key=lambda r: r.y0)


def _words(page: fitz.Page, data: dict, blocked: list[fitz.Rect]) -> list[_Word]:
    """The words of the page written across it, outside tables found already."""
    turned = [fitz.Rect(line["bbox"]) for block in data.get("blocks", []) for line in block.get("lines", [])
              if (round(line["dir"][0]), round(line["dir"][1])) != (1, 0)]     # (a stamp along the margin)
    words = []
    for x0, y0, x1, y1, text, *_ in page.get_text("words"):
        rect = fitz.Rect(x0, y0, x1, y1)
        if not text.strip():
            continue
        middle = fitz.Point((x0 + x1) / 2, (y0 + y1) / 2)
        if any(area.contains(middle) for area in blocked) or any(area.contains(middle) for area in turned):
            continue
        words.append(_Word(rect, text))
    return words


def _lines(words: list[_Word]) -> list[_Line]:
    """Words whose middles lie within one line's height are one line."""
    lines: list[list[_Word]] = []
    for word in sorted(words, key=lambda w: (w.middle, w.rect.x0)):
        line = lines[-1] if lines else None
        if line is not None and min(w.rect.y0 for w in line) <= word.middle <= max(w.rect.y1 for w in line) and \
                abs(word.middle - statistics.median(w.middle for w in line)) <= 0.45 * max(word.rect.height, 4):
            line.append(word)
        else:
            lines.append([word])
    return [_Line(line) for line in lines]


def _two_columns(lines: list[_Line], middle: float) -> bool:
    """Whether the page is set in two columns: hardly any text runs across its middle."""
    total = sum(len(word.text) for line in lines for word in line.words)
    across = sum(len(word.text) for line in lines for segment in line.segments
                 for word in segment if _Line.span(segment)[0] < middle - 5 < middle + 5 < _Line.span(segment)[1])
    return total > 0 and across < 0.2 * total


class _Region:
    """Where a table may be: its area, rules and caption."""

    def __init__(self, rect: fitz.Rect, rules_inside: list[fitz.Rect], vertical: list[fitz.Rect],
                 caption: fitz.Rect | None, frames: int):
        self.rect = rect
        self.rules = rules_inside        # horizontal rules inside the area (not at its edges)
        self.vertical = vertical
        self.caption = caption
        self.frames = frames             # how many full-length rules frame it


def _caption_next_to(rect: fitz.Rect, captions: list[fitz.Rect]) -> fitz.Rect | None:
    for caption in captions:
        overlap = min(caption.x1, rect.x1) - max(caption.x0, rect.x0)
        if overlap < 0.3 * min(caption.width, rect.width):
            continue
        if -3 <= rect.y0 - caption.y1 <= CAPTION_REACH or -3 <= caption.y0 - rect.y1 <= CAPTION_REACH:
            return caption
    return None


def _ruled_regions(page: fitz.Page, horizontal: list[fitz.Rect], vertical: list[fitz.Rect],
                   captions: list[fitz.Rect], blocked: list[fitz.Rect]) -> list[_Region]:
    """Areas framed by at least two rules of the same length, with no caption between them."""
    if len(horizontal) > 600 or len(vertical) > 1200:
        return []                                         # a drawing of many lines (a map, a plan), no table
    rules_ = [rule for rule in _merged_rules(horizontal)
              if not any(area.intersects(figures._expanded(rule, 1)) for area in blocked)]
    used: set[int] = set()
    regions: list[_Region] = []
    for first_index, first in enumerate(rules_):
        if first_index in used:
            continue
        frames = [first]
        for index in range(first_index + 1, len(rules_)):
            rule = rules_[index]
            if index in used or abs(rule.x0 - first.x0) > SAME_END or abs(rule.x1 - first.x1) > SAME_END:
                continue
            if rule.y0 - frames[-1].y1 > page.rect.height * MAX_GAP or any(
                    frames[-1].y1 < (caption.y0 + caption.y1) / 2 < rule.y0 and
                    caption.x0 < rule.x1 and caption.x1 > rule.x0 for caption in captions):
                break                                     # (the next table, below its own caption)
            frames.append(rule)
            used.add(index)
        if len(frames) < 2:
            continue
        top, bottom = frames[0].y0, frames[-1].y1
        x0, x1 = min(rule.x0 for rule in frames), max(rule.x1 for rule in frames)
        # vertical rules touching the frame (a header row above the first rule, a last row
        # below the last one, as in tables with vertical lines but no outer frame)
        sides: list[fitz.Rect] = []
        within = sorted((rule for rule in vertical if x0 - 2 <= rule.x0 and rule.x1 <= x1 + 2), key=lambda r: r.x0)
        stacks: list[list[fitz.Rect]] = []                # pieces of one vertical rule, at one place
        for rule in within:
            if stacks and abs(stacks[-1][0].x0 - rule.x0) <= 1.5:
                stacks[-1].append(rule)
            else:
                stacks.append([rule])
        for stack in stacks:
            stack.sort(key=lambda r: r.y0)
            chain: list[fitz.Rect] = []
            for rule in stack:                            # pieces that touch, end to end
                if chain and rule.y0 > chain[-1].y1 + 2:
                    if any(piece.y1 >= top - 2 and piece.y0 <= bottom + 2 for piece in chain):
                        sides += chain
                    chain = []
                chain.append(rule)
            if any(piece.y1 >= top - 2 and piece.y0 <= bottom + 2 for piece in chain):
                sides += chain
        if sides:
            top, bottom = min(top, min(rule.y0 for rule in sides)), max(bottom, max(rule.y1 for rule in sides))
        rect = fitz.Rect(x0, top, x1, bottom)
        inside = [rule for rule in rules_ if rect.y0 + 2 < (rule.y0 + rule.y1) / 2 < rect.y1 - 2
                  and rule.x0 >= x0 - 2 and rule.x1 <= x1 + 2]
        regions.append(_Region(rect, inside, sides, _caption_next_to(rect, captions), len(frames)))
    # shorter rules inside a wider table (under a column group) belong to it, not to a table of their own
    kept: list[_Region] = []
    for region in sorted(regions, key=lambda r: -r.rect.width):
        if not any(other.rect.x0 - 2 <= region.rect.x0 and region.rect.x1 <= other.rect.x1 + 2 and
                   other.rect.y0 - 2 <= region.rect.y0 and region.rect.y1 <= other.rect.y1 + 2 for other in kept):
            kept.append(region)
    return sorted(kept, key=lambda r: r.rect.y0)


def _open_region(caption: fitz.Rect, lines: list[_Line], area: tuple[float, float],
                 below: bool) -> _Region | None:
    """Text in aligned columns right below (or above) a table caption, without any rules."""
    candidates = [line for line in lines if area[0] - 2 <= line.words[0].rect.x0 and line.words[-1].rect.x1 <= area[1] + 2]
    candidates = sorted((line for line in candidates if (line.y0 >= caption.y1 - 1 if below else line.y1 <= caption.y0 + 1)),
                        key=lambda line: line.y0 if below else -line.y1)
    width = area[1] - area[0]
    taken: list[_Line] = []
    previous_edge = caption.y1 if below else caption.y0
    for line in candidates:
        height = max(line.y1 - line.y0, 4)
        distance = line.y0 - previous_edge if below else previous_edge - line.y1
        if distance > (3.0 if not taken else 2.2) * height:
            break
        text = " ".join(word.text for word in line.words)
        span = line.words[-1].rect.x1 - line.words[0].rect.x0
        if len(line.segments) == 1 and (span > 0.6 * width or len(line.words) >= 10):
            break                                     # a line of running text: the table has ended
        if _CAPTIONS.match(text):
            break
        taken.append(line)
        previous_edge = line.y1 if below else line.y0
    while taken and len(taken[-1].segments) == 1:
        taken.pop()                                   # (a note below the table, a wrapped last cell)
    while taken and len(taken[0].segments) == 1:
        taken.pop(0)                                  # (a title under the caption)
    if sum(1 for line in taken if len(line.segments) >= 2) < 3:
        return None
    rect = fitz.Rect(min(line.words[0].rect.x0 for line in taken), min(line.y0 for line in taken),
                     max(line.words[-1].rect.x1 for line in taken), max(line.y1 for line in taken))
    return _Region(rect, [], [], caption, 0)


_CAPTIONS = re.compile(r"^\s*(table|tab\.|tabelle|fig(ure)?s?\.?|abb(ildung)?\.?)\s*\d", re.IGNORECASE)


def _columns(region: _Region, lines: list[_Line], gap: float) -> list[float] | None:
    """The edges between columns: vertical rules inside the table, else gaps that run through
    every line with more than one cell."""
    rect = region.rect
    inner = sorted({round((rule.x0 + rule.x1) / 2, 1) for rule in region.vertical
                    if rect.x0 + 4 < (rule.x0 + rule.x1) / 2 < rect.x1 - 4})
    if inner:
        merged: list[float] = []
        for x in inner:
            if not merged or x - merged[-1] > 3:
                merged.append(x)
        covered = [sum(rule.height for rule in region.vertical if abs((rule.x0 + rule.x1) / 2 - x) <= 3) for x in merged]
        edges = [x for x, height in zip(merged, covered) if height >= 0.5 * rect.height]
        if edges:
            return edges
    multi = [line for line in lines if len(line.segments) >= 2]
    if len(multi) < 2:
        return None
    spans = sorted(_Line.span(segment) for line in multi for segment in line.segments)
    edges: list[float] = []
    end = spans[0][1]
    for start, stop in spans[1:]:
        if start - end >= gap:
            edges.append((start + end) / 2)
        end = max(end, stop)
    return edges or None


def _row_bands(region: _Region, lines: list[_Line], edges: list[float]) -> tuple[list[tuple[list[_Line], set[int]]], bool]:
    """
    The rows as groups of lines, each with the columns the boundary above it runs across (a short
    rule under one column group leaves the others open), and whether the first one is a header row.
    """
    columns = len(edges) + 1
    bounds = [region.rect.x0] + edges + [region.rect.x1]
    lines = _joined(lines, bounds)

    def covered(rule: fitz.Rect) -> set[int]:
        return {col for col in range(columns) if rule.x0 - 2 <= (bounds[col] + bounds[col + 1]) / 2 <= rule.x1 + 2}

    boundaries: list[tuple[float, set[int]]] = []
    for rule in region.rules:
        y = (rule.y0 + rule.y1) / 2
        cols = covered(rule)
        if not cols:
            continue
        if boundaries and abs(boundaries[-1][0] - y) <= 3:
            boundaries[-1] = (boundaries[-1][0], boundaries[-1][1] | cols)
        else:
            boundaries.append((y, cols))
    bands: list[tuple[list[_Line], set[int]]] = []
    for line in lines:
        middle = (line.y0 + line.y1) / 2
        crossing = [cols for y, cols in boundaries if (bands[-1][0][-1].y0 + bands[-1][0][-1].y1) / 2 < y < middle] \
            if bands else []
        if not bands or crossing:
            cols: set[int] = set().union(*crossing) if crossing else set(range(columns))
            bands.append(([line], cols))
        else:
            bands[-1][0].append(line)
    def cells_filled(line: _Line) -> set[int]:
        return {_column_of(word, bounds) for word in line.words}

    # the header: the text above the first rule under the whole table (at most three lines, not
    # rows of data); a table with rules above and below only has none; one without rules (found
    # under its caption) starts with it
    full = [index for index in range(1, len(bands)) if len(bands[index][1]) == columns]
    header = [line for band in bands[:full[0]] for line in band[0]] if full and region.rules else []
    if header and (len(header) > 3 or sum(1 for line in header if len(cells_filled(line)) == columns) > 1):
        header = []                                # (the header row sits above the table's first rule)
    body_bands = bands[full[0]:] if header else bands
    has_header = bool(header) or not region.frames

    lines_in_body = sum(len(band[0]) for band in body_bands)
    full_lines = any(sum(1 for line in band[0] if len(cells_filled(line)) == columns) >= 2 for band in body_bands)
    per_band = len(body_bands) >= 2 and lines_in_body <= 3 * len(body_bands) and not full_lines
    extent = [(min((word.rect.x0 for line in lines for word in line.words if _column_of(word, bounds) == col), default=0),
               max((word.rect.x1 for line in lines for word in line.words if _column_of(word, bounds) == col), default=0))
              for col in range(columns)]
    rows: list[tuple[list[_Line], set[int]]] = []
    if header:
        rows.append((header, set(range(columns))))
    for band_lines, cols in body_bands:
        if per_band:
            rows.append((band_lines, cols))
            continue
        labelled = [position for position, line in enumerate(band_lines) if 0 in cells_filled(line)]
        # one label in the first column for several rows (set in the middle of them): every line is
        # a row, and the label's cell spans them all
        group = len(band_lines) >= 2 and 0 < len(labelled) <= max(2, len(band_lines) / 2) and \
            len(labelled) < len(band_lines) and \
            labelled == list(range(labelled[0], labelled[-1] + 1)) and \
            all(cells_filled(line) - {0} for line in band_lines)
        # the column whose text starts a row: the first one with text in most lines (group labels
        # set at the top of their rows, as in "Input" / "Output", leave the first column mostly empty)
        key = next((col for col in range(1 if group else 0, columns)
                    if sum(1 for line in band_lines if col in cells_filled(line)) >= 0.2 * len(band_lines)), 0)
        for position, line in enumerate(band_lines):
            filled = {col for col in cells_filled(line) if col >= key}
            if group and columns == 2:
                starts = True
            elif key in filled:                       # (a line with all its cells is a row of its own)
                alone = filled == {key} and line.words[0].text[:1].islower()   # ("temperature" under "coolant outlet")
                starts = position == 0 or len(filled) >= columns - key or \
                    not (alone or _continues(rows[-1][0], line, bounds, key, extent))
            else:                                     # a wrapped cell goes on, a row without its first cell starts
                starts = position == 0 or len(filled) >= columns - 1 - key
            if starts:
                rows.append(([line], cols if position == 0 else set(range(1 if group else 0, columns))))
            else:
                rows[-1][0].append(line)
    if not region.frames and len(rows) >= 3 and len(rows[0][0]) == 1 and len(rows[1][0]) == 1 and \
            len(cells_filled(rows[0][0][0])) < columns / 2 and rows[1][1] == set(range(columns)):
        rows[0:2] = [(rows[0][0] + rows[1][0], rows[0][1])]   # a header written over two lines, the first one sparse
    return rows, has_header


def _joined(lines: list[_Line], bounds: list[float]) -> list[_Line]:
    """
    A line that shares its height with the line above or below and fills only columns that line
    leaves empty (a label set between two rows, a lowered or raised index) joins it; so do accents
    and dots on their own.
    """
    lines = list(lines)
    for _ in range(len(lines)):
        best = None
        for index, line in enumerate(lines):
            own = {_column_of(word, bounds) for word in line.words}
            marks = not any(char.isalnum() for word in line.words for char in word.text)
            for other_index in (index - 1, index + 1):
                if not 0 <= other_index < len(lines):
                    continue
                other = lines[other_index]
                overlap = min(line.y1, other.y1) - max(line.y0, other.y0)
                if overlap < 0.3 * min(line.y1 - line.y0, other.y1 - other.y0) and not (marks and overlap > -2):
                    continue
                if not marks and own & {_column_of(word, bounds) for word in other.words}:
                    continue
                if best is None or overlap > best[0]:
                    best = (overlap, index, other_index)
        if best is None:
            break
        _, index, other_index = best
        joined = _Line(lines[index].words + lines[other_index].words)
        joined.segments = sorted(lines[index].segments + lines[other_index].segments, key=lambda seg: seg[0].rect.x0)
        lines[min(index, other_index)] = joined
        del lines[max(index, other_index)]
    return lines


def _continues(row: list[_Line], line: _Line, bounds: list[float], key: int,
               extent: list[tuple[float, float]]) -> bool:
    """A line whose first cell goes on from the line above: the line above fills its column (it
    wrapped) and this one starts in lower case, or the one above ends with a hyphen or comma."""
    first = [word for word in line.words if _column_of(word, bounds) == key]
    before = [word for word in row[-1].words if _column_of(word, bounds) == key]
    if not first:
        return True
    if not before:
        return False
    left, right = extent[key]
    wrapped = before[-1].rect.x1 - before[0].rect.x0 >= 0.8 * (right - left)
    return wrapped and (first[0].text[:1].islower() or before[-1].text.endswith(("-", ",")) or
                        before[-1].text.lower() in ("and", "or", "of", "the", "for", "und", "der", "die", "das"))


def _column_of(word: _Word, bounds: list[float]) -> int:
    for col in range(len(bounds) - 1):
        if word.center < bounds[col + 1]:
            return col
    return len(bounds) - 2


def _problem(region: _Region, lines: list[_Line], rows, has_header: bool, bounds: list[float], page: fitz.Page,
             pictures: list[fitz.Rect], spans: list[tuple[fitz.Rect, float, int]]) -> str:
    """Why the region is running text, a list, references, a table of contents or a chart rather
    than a table ("" when it is a table)."""
    columns = len(bounds) - 1
    text = " ".join(word.text for line in lines for word in line.words)
    if _LEADER.search(text) or len(rows) < 2:
        return "leaders or one row"
    if not region.caption and (len(rows) < 3 or columns < 3 or region.frames < 2 or not has_header):
        return "no caption: weak evidence"            # (rules above, under the header and below, three columns)
    header_cells = [" ".join(word.text for line in rows[0][0] for word in line.words if _column_of(word, bounds) == col)
                    for col in range(columns)] if has_header else []
    if any(_MARKER.match(cell.split()[0]) for cell in header_cells if cell.strip()):
        return "list markers"                         # (a list inside a frame, no header row)
    # every column holds text in at least two rows; most rows hold text in two or more cells
    filled = [{_column_of(word, bounds) for line in row_lines for word in line.words} for row_lines, _ in rows]
    per_column = [sum(1 for cols in filled if col in cols) for col in range(columns)]
    if min(per_column) < 2 or sum(1 for cols in filled if len(cols) >= 2) < 0.5 * len(rows):
        return "empty columns"
    # list markers or reference numbers in the first column: a list
    first_cells = [" ".join(word.text for line in row_lines for word in line.words if _column_of(word, bounds) == 0)
                   for row_lines, _ in rows[1:]]
    first_cells = [cell.strip() for cell in first_cells if cell.strip()]
    if first_cells and sum(1 for cell in first_cells if _MARKER.match(cell)) >= max(2, 0.6 * len(first_cells)):
        return "list markers"
    # running text: columns of long lines (two of them, or one without a caption)
    prose = 0
    for col in range(columns):
        counts = [n for n in (sum(1 for word in line.words if _column_of(word, bounds) == col) for line in lines) if n]
        if counts and statistics.median(counts) >= 6 and bounds[col + 1] - bounds[col] >= 120:
            prose += 1
    if prose >= 2 or (prose and not region.caption):
        return "running text"
    # two cells side by side in one column (in the header, or in more than a tenth of the lines):
    # a line running across them hid a column edge, so the columns are not known
    split = [line for line in lines if any(sum(1 for segment in line.segments
                                               if _column_of(segment[0], bounds) == col == _column_of(segment[-1], bounds)) >= 2
                                           for col in range(columns))]
    if any(line in split for line in rows[0][0]) or len(split) > 0.1 * len(lines):
        return "columns run together"
    # text of one cell running into a neighbour that has text of its own (outside the header)
    for row_lines, _ in rows[1:]:
        for line in row_lines:
            used = {_column_of(word, bounds) for word in line.words}
            for word in line.words:
                own = _column_of(word, bounds)
                if any(col != own and col in used and word.rect.x0 + 1 < bounds[col + 1] and bounds[col] < word.rect.x1 - 1
                       for col in range(columns)):
                    return "text across columns"
    # big type (a heading) inside
    area = figures._expanded(region.rect, 1)
    sizes = [(size, letters) for rect, size, letters in spans if area.contains(figures._center(rect))]
    if sizes:
        usual = statistics.median(size for size, _ in sizes)
        if any(size > 1.3 * usual and letters >= 3 for size, letters in sizes):
            return "big type"
    # a chart: curves, pictures, or filled shapes other than light row shading
    area = figures._expanded(region.rect, -1)
    if any(abs(picture & area) > 0.02 * abs(area) and abs(picture & page.rect) < 0.6 * abs(page.rect)
           for picture in pictures):                  # (a scanned page under its text is no chart)
        return "picture"
    for drawing in figures._drawings(page):
        rect = fitz.Rect(drawing["rect"])
        if not figures._visible(drawing) or not area.contains(figures._center(rect)):
            continue
        if not figures._is_straight(drawing):
            return "curve"
        fill = drawing.get("fill")
        if fill is not None and rect.height > RULE and rect.width > RULE and not all(value >= 0.85 for value in fill) \
                and (rect.width < 0.8 * region.rect.width or rect.height > 0.4 * region.rect.height):
            return "bar"                               # a bar, not a shaded row or a light background
    return ""


def _cells(region: _Region, rows, bounds: list[float], page_index: int, number: int, has_header: bool) -> list:
    """Cells of the grid, with row spans where a short rule leaves a column open and column spans
    where a cell's text runs into empty neighbours."""
    from pdfaccessguru.tagging.layout import Item, _is_regular

    columns = len(bounds) - 1
    tops = [region.rect.y0]
    for (row_lines, _), (next_lines, _) in zip(rows, rows[1:]):
        bottom = max(line.y1 for line in row_lines)
        top = min(line.y0 for line in next_lines)
        rule = [r for r in region.rules if bottom - 1 <= (r.y0 + r.y1) / 2 <= top + 1]
        tops.append((rule[0].y0 + rule[0].y1) / 2 if rule else (bottom + top) / 2)
    tops.append(region.rect.y1)
    # which column each row's text fills, and words that run across a column edge
    cells = []
    taken = [[False] * columns for _ in rows]
    for row_index, (row_lines, _) in enumerate(rows):
        for col in range(columns):
            if taken[row_index][col]:
                continue
            row_span = 1
            while row_index + row_span < len(rows) and col not in rows[row_index + row_span][1]:
                row_span += 1                          # no rule under this column: the cell goes on
            col_span = 1
            words = [word for line in row_lines for word in line.words if _column_of(word, bounds) == col]
            while col + col_span < columns and words and \
                    max(word.rect.x1 for word in words) > bounds[col + col_span] + 1 and \
                    not any(_column_of(word, bounds) == col + col_span for line in row_lines for word in line.words):
                col_span += 1
            for r in range(row_index, row_index + row_span):
                for c in range(col, col + col_span):
                    if r < len(rows) and c < columns:
                        taken[r][c] = True
            rect = fitz.Rect(bounds[col], tops[row_index], bounds[col + col_span], tops[row_index + row_span])
            cells.append(Item("Cell", page_index, rect, table=number, row=row_index, col=col,
                              header=has_header and row_index == 0, col_span=col_span, row_span=row_span))
    if not _is_regular(cells, len(rows), columns):
        return []
    return [Item("Table", page_index, fitz.Rect(region.rect), table=number)] + cells


def find_open_tables(page: fitz.Page, page_index: int, data: dict, captions: list[fitz.Rect],
                     blocked: list[fitz.Rect], first_number: int) -> list:
    """Tables with only horizontal rules, or none (next to a caption): a Table item, then its cells."""
    horizontal, vertical, _ = rules(page, data)
    pictures = [fitz.Rect(block["bbox"]) for block in data.get("blocks", []) if block.get("type") == 1
                and _segment(fitz.Rect(block["bbox"])) is None]
    spans = [(fitz.Rect(span["bbox"]), span["size"], len(_LETTERS.findall(span["text"])))
             for block in data.get("blocks", []) for line in block.get("lines", []) for span in line["spans"]
             if span["text"].strip()]
    words = _words(page, data, blocked)
    if not words:
        return []
    all_lines = _lines(words)
    heights = [word.rect.height for word in words]
    gap = max(0.6 * statistics.median(heights), 4.0)
    for line in all_lines:
        line.cut(gap)
    regions = _ruled_regions(page, horizontal, vertical, captions, blocked)
    middle = (page.rect.x0 + page.rect.x1) / 2
    two_columns = _two_columns(all_lines, middle)
    for caption in captions:
        if any(region.caption is caption for region in regions) or \
                any(_caption_next_to(area, [caption]) for area in blocked):
            continue
        areas = [(page.rect.x0, page.rect.x1)]          # the table under the caption: in its column first
        if two_columns and caption.x1 <= middle + 5:
            areas.insert(0, (page.rect.x0, middle))
        elif two_columns and caption.x0 >= middle - 5:
            areas.insert(0, (middle, page.rect.x1))
        found = None
        for area in areas:
            for below in (True, False):
                found = _open_region(caption, all_lines, area, below)
                if found is not None and any(figures._expanded(found.rect, 2).intersects(rule) and
                                             rule.width > 0.5 * found.rect.width for rule in horizontal):
                    found = None                      # rules inside that frame no table: leave the text
                if found is not None:
                    break
            if found is not None:
                regions.append(found)
                break
    result: list = []
    number = first_number
    for region in regions:
        if any(region.rect.intersects(area) for area in blocked) or \
                any(region.rect.intersects(other.rect) for other in result if other.kind == "Table"):
            continue
        inside = figures._expanded(region.rect, 1)
        lines = [_Line(kept) for kept in ([word for word in line.words if inside.contains(fitz.Point(word.center, word.middle))]
                                          for line in all_lines) if kept]
        for line in lines:
            line.cut(gap)
        if len(lines) < 2:
            continue
        edges = _columns(region, lines, gap)
        if not edges:
            continue
        bounds = [region.rect.x0] + edges + [region.rect.x1]
        rows, has_header = _row_bands(region, lines, edges)
        if not rows or _problem(region, lines, rows, has_header, bounds, page, pictures, spans):
            continue
        table = _cells(region, rows, bounds, page_index, number, has_header)
        if table:
            result += table
            number += 1
    return result
