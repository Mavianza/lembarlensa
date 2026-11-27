"""Geometri A4 dan eksportir PDF. Koordinat rencana memakai titik dari sisi atas."""

from io import BytesIO
from itertools import batched

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

from imaging import InputError

PAGE_WIDTH, PAGE_HEIGHT = A4
MARGIN = 36.0
GAP = 12.0
TOP = 91.0
BOTTOM = 49.0
CAPTION_SIZE = 9.0
CAPTION_STEP = 11.0
FONT = "Helvetica"


def title_size(title):
    width = stringWidth(title, "Helvetica-Bold", 22)
    return min(22.0, 22.0 * (PAGE_WIDTH - 2 * MARGIN) / width)


def wrap_caption(text, width):
    lines = []
    line = ""
    for word in text.split():
        candidate = f"{line} {word}" if line else word
        if stringWidth(candidate, FONT, CAPTION_SIZE) <= width:
            line = candidate
            continue
        if line:
            lines.append(line)
            line = ""
        for char in word:
            if stringWidth(line + char, FONT, CAPTION_SIZE) > width:
                lines.append(line)
                line = ""
            line += char
    if line:
        lines.append(line)
    return lines


def page_plan(state):
    layout = state["layout"]
    cell_w = (PAGE_WIDTH - 2 * MARGIN - (layout - 1) * GAP) / layout
    cell_h = (PAGE_HEIGHT - TOP - BOTTOM - (layout - 1) * GAP) / layout
    pages = []
    for batch in batched(state["photos"], layout * layout):
        cells = []
        for index, photo in enumerate(batch):
            col, row = index % layout, index // layout
            x = MARGIN + col * (cell_w + GAP)
            y = TOP + row * (cell_h + GAP)
            lines = wrap_caption(photo["caption"], cell_w - 16)
            text_block = max(1, len(lines)) * CAPTION_STEP
            frame_w = cell_w - 16
            frame_h = cell_h - 42 - text_block
            scale = min(frame_w / photo["width"], frame_h / photo["height"])
            width, height = photo["width"] * scale, photo["height"] * scale
            cells.append({
                "id": photo["id"],
                "cell": [x, y, cell_w, cell_h],
                "image": [x + (cell_w - width) / 2, y + 28 + (frame_h - height) / 2, width, height],
                "caption": lines,
            })
        pages.append(cells)
    return pages


def render_pdf(state):
    pages = page_plan(state)
    if not pages:
        raise InputError("Tambahkan foto sebelum mengekspor PDF.")
    assets = {photo["id"]: photo["jpeg"] for photo in state["photos"]}
    target = BytesIO()
    pdf = Canvas(target, pagesize=A4, pageCompression=1, invariant=1)
    pdf.setTitle(state["title"])
    pdf.setCreator("LembarLensa")
    pdf.setAuthor("LembarLensa")
    count = 0
    for index, cells in enumerate(pages, 1):
        pdf.setFillColor(HexColor("#203029"))
        pdf.setFont("Helvetica-Bold", title_size(state["title"]))
        pdf.drawString(MARGIN, PAGE_HEIGHT - 58, state["title"])
        pdf.setStrokeColor(HexColor("#809387"))
        pdf.line(MARGIN, PAGE_HEIGHT - 71, PAGE_WIDTH - MARGIN, PAGE_HEIGHT - 71)
        for item in cells:
            count += 1
            x, y, w, h = item["cell"]
            pdf.setStrokeColor(HexColor("#BAC7BD"))
            pdf.setLineWidth(0.55)
            pdf.rect(x, PAGE_HEIGHT - y - h, w, h)
            pdf.setFont("Helvetica-Bold", 8)
            pdf.setFillColor(HexColor("#33543C"))
            pdf.drawString(x + 8, PAGE_HEIGHT - y - 16, f"{count:02}")
            ix, iy, iw, ih = item["image"]
            pdf.drawImage(ImageReader(BytesIO(assets[item["id"]])), ix, PAGE_HEIGHT - iy - ih, iw, ih)
            pdf.setFillColor(HexColor("#203029"))
            pdf.setFont(FONT, CAPTION_SIZE)
            start = PAGE_HEIGHT - y - h + 11 + CAPTION_STEP * max(0, len(item["caption"]) - 1)
            for line_no, line in enumerate(item["caption"]):
                pdf.drawString(x + 8, start - line_no * CAPTION_STEP, line)
        pdf.setFillColor(HexColor("#486252"))
        pdf.setFont(FONT, 9)
        pdf.drawString(MARGIN, 30, f"{len(state['photos'])} foto")
        pdf.drawRightString(PAGE_WIDTH - MARGIN, 30, f"Halaman {index} / {len(pages)}")
        pdf.showPage()
    pdf.save()
    return target.getvalue()
