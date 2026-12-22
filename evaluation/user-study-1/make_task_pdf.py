"""
Makes the Task A file for user study 1: a 2-page workshop handout as an ordinary office export would look
(no tags, no title, no language). Our own content, so it can be shared with participants.

    evaluation/work/venv/bin/python evaluation/user-study-1/make_task_pdf.py

Writes evaluation/user-study-1/task-A-workshop-handout.pdf.
"""

from __future__ import annotations

import io
from pathlib import Path

import pymupdf as fitz
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
OUT = HERE / "task-A-workshop-handout.pdf"


def font(size: int, bold: bool = False):
    for name in (("Arial Bold.ttf", "Arial.ttf")[not bold], "DejaVuSans.ttf"):
        for folder in ("/System/Library/Fonts/Supplemental", "/Library/Fonts"):
            path = Path(folder) / name
            if path.exists():
                return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()


def png(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def chart() -> bytes:
    """Bar chart: participants per year."""
    data = [("2023", 18), ("2024", 31), ("2025", 46), ("2026", 64)]
    w, h = 1200, 620
    image = Image.new("RGB", (w, h), "white")
    draw = ImageDraw.Draw(image)
    draw.text((60, 24), "Participants per year", fill="black", font=font(40, True))
    left, bottom, top = 140, h - 90, 120
    draw.line((left, top, left, bottom), fill="black", width=3)
    draw.line((left, bottom, w - 60, bottom), fill="black", width=3)
    for tick in range(0, 71, 10):
        y = bottom - (bottom - top) * tick / 70
        draw.line((left - 10, y, left, y), fill="black", width=2)
        draw.text((left - 70, y - 16), str(tick), fill="black", font=font(28))
    step = (w - 60 - left) / len(data)
    for i, (year, value) in enumerate(data):
        x0 = left + i * step + step * 0.2
        x1 = x0 + step * 0.6
        y = bottom - (bottom - top) * value / 70
        draw.rectangle((x0, y, x1, bottom), fill=(31, 92, 153))
        draw.text((x0 + step * 0.18, y - 42), str(value), fill="black", font=font(30, True))
        draw.text((x0 + step * 0.15, bottom + 16), year, fill="black", font=font(30))
    return png(image)


def flow() -> bytes:
    """Three steps: register, attend, certificate."""
    w, h = 1260, 260
    image = Image.new("RGB", (w, h), "white")
    draw = ImageDraw.Draw(image)
    steps = ["1  Register online", "2  Attend both days", "3  Get your certificate"]
    box_w, gap = 360, 60
    for i, label in enumerate(steps):
        x0 = 30 + i * (box_w + gap)
        draw.rounded_rectangle((x0, 60, x0 + box_w, 200), radius=24, fill=(232, 240, 250), outline=(31, 92, 153), width=4)
        draw.text((x0 + 20, 114), label, fill="black", font=font(28, True))
        if i < len(steps) - 1:
            ax = x0 + box_w + 8
            draw.line((ax, 130, ax + gap - 16, 130), fill="black", width=5)
            draw.polygon([(ax + gap - 16, 116), (ax + gap - 2, 130), (ax + gap - 16, 144)], fill="black")
    return png(image)


HTML = """
<h1>Writing Accessible Documents: Two-Day Workshop</h1>
<p class="meta">Spring 2027 &middot; Training programme for staff and students</p>

<h2>About the workshop</h2>
<p>Many reports, slides and handouts are shared as PDF files. People who use a screen reader, a magnifier or other
assistive technologies can only read these files well when the files are prepared for it. In this workshop you
learn how to write documents that are accessible to everyone, including people with disabilities.</p>

<h2>What you will learn</h2>
<ul>
<li>How to structure a document with real headings and lists</li>
<li>How to write short, useful descriptions for pictures and charts</li>
<li>How to build tables that can be read cell by cell</li>
<li>How to check a PDF before you share it</li>
</ul>

<h2>Interest in the workshop</h2>
<p>The workshop has grown every year since it started in 2023.</p>
<img src="chart.png" width="430"/>

<h2>Schedule</h2>
<table>
<tr><th>Day</th><th>Time</th><th>Topic</th><th>Room</th></tr>
<tr><td>Monday</td><td>09:00 &ndash; 12:00</td><td>Headings, lists and reading order</td><td>2.104</td></tr>
<tr><td>Monday</td><td>13:00 &ndash; 16:00</td><td>Pictures, charts and descriptions</td><td>2.104</td></tr>
<tr><td>Tuesday</td><td>09:00 &ndash; 12:00</td><td>Tables and forms</td><td>1.015</td></tr>
<tr><td>Tuesday</td><td>13:00 &ndash; 15:00</td><td>Checking and fixing PDF files</td><td>1.015</td></tr>
</table>

<h2>How to take part</h2>
<img src="flow.png" width="430"/>
<p>Places are limited to 20 people. Please register by 15 March 2027 on the workshop page:
<a href="https://www.w3.org/WAI/tips/writing/">www.w3.org/WAI/tips/writing</a>. You will receive a certificate after
attending both days.</p>

<h2>Contact</h2>
<p>Training Office, Building B, Room 0.12. Questions are welcome at any time.</p>
"""

CSS = """
body { font-family: sans-serif; font-size: 11pt; line-height: 1.35; }
h1 { font-size: 20pt; margin-bottom: 2pt; }
h2 { font-size: 14pt; margin-top: 12pt; margin-bottom: 4pt; }
.meta { color: #555555; font-size: 10pt; }
table { border-collapse: collapse; }
th, td { border: 1px solid #777777; padding: 3pt 6pt; text-align: left; }
th { font-weight: bold; }
"""


def main() -> None:
    archive = fitz.Archive()
    archive.add(chart(), "chart.png")
    archive.add(flow(), "flow.png")
    story = fitz.Story(html=HTML, user_css=CSS, archive=archive)
    writer = fitz.DocumentWriter(str(OUT))
    page = fitz.paper_rect("a4")
    body = page + (56, 56, -56, -56)
    more = True
    while more:
        device = writer.begin_page(page)
        more, _ = story.place(body)
        story.draw(device)
        writer.end_page()
    writer.close()
    doc = fitz.open(OUT)
    for page_ in doc:  # the Story writer drops links: add the one link as a real link
        for rect in page_.search_for("www.w3.org/WAI/tips/writing"):
            page_.insert_link({"kind": fitz.LINK_URI, "from": rect, "uri": "https://www.w3.org/WAI/tips/writing/"})
    doc.set_metadata({})  # no title, author or language: as many office exports leave them
    doc.save(str(OUT) + ".tmp", garbage=3, deflate=True)
    doc.close()
    Path(str(OUT) + ".tmp").replace(OUT)
    doc = fitz.open(OUT)
    print(OUT, doc.page_count, "pages")


if __name__ == "__main__":
    main()
