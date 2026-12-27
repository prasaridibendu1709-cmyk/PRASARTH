"""Shared PDF helpers (fonts, tables, header band, signature lines) used by the quick report and the DPR."""
from __future__ import annotations

import io
from pathlib import Path

from fpdf import FPDF
from fpdf.enums import XPos, YPos
from fpdf.fonts import FontFace

BASE = Path(__file__).parent
FONT_DIR = BASE / "fonts"
LOGO = BASE / "assets" / "logo.png"
FONT_PREFIX = {"en": "NotoSans", "hi": "NotoSansDevanagari", "bn": "NotoSansBengali"}

GREEN = (27, 127, 75)
DARK = (15, 81, 50)
LIGHT_GREEN = (232, 245, 238)
RATING_FILL = {"low": (254, 226, 226), "medium": (254, 243, 199), "high": (220, 252, 231)}
ORDER = ["fym", "urea", "dap", "mop", "oilcake", "rockp", "bonem", "ash", "lime", "gjm", "jeev",
         "wsf192", "mkp", "kno3", "cano3", "borax", "znso4", "micro", "dap2", "urea2", "jeevs", "panch", "vwash"]


class MissingFontError(Exception):
    """Raised when the Noto font files are not in the fonts/ folder."""


def find_font(prefix: str) -> Path | None:
    """Look in the fonts folder first, then next to app.py (some repositories keep the font files there)."""
    for folder in (FONT_DIR, BASE):
        for pattern in (f"{prefix}-Regular.ttf", f"{prefix}-*Regular*.ttf", f"{prefix}[[]*.ttf", f"{prefix}-VariableFont*.ttf"):
            hits = sorted(folder.glob(pattern))
            if hits:
                return hits[0]
    return None


class PDF(FPDF):
    footer_text = ""

    def footer(self):
        self.set_y(-12)
        self.set_font("main", size=8)
        self.set_text_color(120, 120, 120)
        self.cell(0, 6, f"{self.footer_text}   |   {self.page_no()}", align="C")


def setup_fonts(pdf: PDF, lang: str) -> None:
    main = find_font(FONT_PREFIX[lang])
    latin = find_font(FONT_PREFIX["en"])
    missing = []
    if main is None:
        missing.append(f"{FONT_PREFIX[lang]}-Regular.ttf")
    if latin is None and lang != "en":
        missing.append(f"{FONT_PREFIX['en']}-Regular.ttf")
    if missing:
        raise MissingFontError("Missing font file(s) in the 'fonts' folder: " + ", ".join(missing))
    pdf.add_font("main", "", str(main))
    if lang != "en":
        pdf.add_font("latin", "", str(latin))  # Latin letters, digits and the rupee sign
        pdf.set_fallback_fonts(["latin"])
    pdf.set_text_shaping(True)  # needed for Hindi / Bengali conjuncts


def section(pdf: PDF, text: str, dark: bool = False) -> None:
    if pdf.get_y() > 255:
        pdf.add_page()
    pdf.ln(3)
    pdf.set_font("main", size=12)
    if dark:
        pdf.set_fill_color(*DARK)
        pdf.set_text_color(255, 255, 255)
    else:
        pdf.set_fill_color(*LIGHT_GREEN)
        pdf.set_text_color(*GREEN)
    pdf.cell(0, 8, "  " + text, fill=True, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_text_color(30, 30, 30)
    pdf.ln(1.5)


def table(pdf: PDF, widths, rows, header=None, fills=None, size=10, line_height=6.2, align=None) -> None:
    pdf.set_font("main", size=size)
    fills = fills or {}
    with pdf.table(
        col_widths=widths, line_height=line_height, text_align=align or "LEFT",
        headings_style=FontFace(color=(255, 255, 255), fill_color=GREEN),
        borders_layout="ALL", first_row_as_headings=header is not None,
    ) as table:
        if header is not None:
            row = table.row()
            for h in header:
                row.cell(h)
        for i, r in enumerate(rows):
            row = table.row()
            for j, value in enumerate(r):
                style = fills.get((i, j))
                row.cell(str(value), style=style) if style else row.cell(str(value))


def bullets(pdf: PDF, lines: list[str]) -> None:
    pdf.set_font("main", size=10)
    for line in lines:
        if pdf.get_y() > 265:
            pdf.add_page()
            pdf.set_font("main", size=10)
        pdf.set_x(14)
        pdf.multi_cell(0, 5.8, "•  " + line, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(1)


def g(x: float) -> str:
    return f"{x:g}"


def range_text(lo: float, hi: float) -> str:
    return g(lo) if lo == hi else f"{g(lo)} - {g(hi)}"


def rupees(x: float) -> str:
    return "-" if x < 0.5 else f"{round(x):,}"


def compress_photo(raw: bytes) -> io.BytesIO:
    from PIL import Image, ImageOps
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
    img.thumbnail((1100, 1100))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=70)
    buf.seek(0)
    return buf


def header_band(pdf: PDF, title: str, subtitle: str, height: int = 28) -> None:
    """Dark green band: title on the left, the logo (any shape) on the right."""
    pdf.set_fill_color(*DARK)
    pdf.rect(0, 0, 210, height, style="F")
    text_w = 186
    if LOGO.exists():
        try:
            from PIL import Image
            with Image.open(LOGO) as im:
                ratio = im.width / im.height
            lh = height - 10
            lw = min(lh * ratio, 52)
            lh = lw / ratio
            x = 210 - 10 - lw - 3
            y = (height - lh) / 2
            pdf.set_fill_color(255, 255, 255)
            pdf.rect(x - 2, y - 2, lw + 4, lh + 4, style="F")
            pdf.image(str(LOGO), x=x, y=y, w=lw, h=lh)
            text_w = x - 2 - 12 - 4
        except Exception:
            text_w = 186
    pdf.set_text_color(255, 255, 255)
    size = 18
    pdf.set_font("main", size=size)  # a font must be set before measuring text
    while size > 11 and pdf.get_string_width(title) > text_w:
        size -= 1
        pdf.set_font("main", size=size)
    pdf.set_xy(12, 6)
    pdf.cell(text_w, 9, title, new_x=XPos.LEFT, new_y=YPos.NEXT)
    pdf.set_x(12)
    sub = 10
    pdf.set_font("main", size=sub)
    while sub > 7 and pdf.get_string_width(subtitle) > text_w:
        sub -= 1
        pdf.set_font("main", size=sub)
    pdf.cell(text_w, 6, subtitle, new_x=XPos.LEFT, new_y=YPos.NEXT)
    pdf.set_text_color(30, 30, 30)
    pdf.set_y(height + 3)


def signature_lines(pdf: PDF, left: str, right: str, sub: str = "") -> None:
    if pdf.get_y() > 250:
        pdf.add_page()
    pdf.ln(4)
    pdf.set_font("main", size=10)
    y = pdf.get_y()
    pdf.line(14, y + 10, 90, y + 10)
    pdf.line(120, y + 10, 196, y + 10)
    pdf.set_xy(14, y + 11)
    pdf.cell(76, 5, left)
    pdf.set_xy(120, y + 11)
    pdf.cell(76, 5, right)
    if sub:
        pdf.set_xy(14, y + 16)
        pdf.cell(76, 5, sub)
    pdf.set_y(y + 24)


def note(pdf: PDF, text: str, size: float = 8.5) -> None:
    pdf.set_font("main", size=size)
    pdf.set_text_color(110, 110, 110)
    pdf.multi_cell(0, 4.6, text, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_text_color(30, 30, 30)


def new_pdf(lang: str, footer: str) -> PDF:
    pdf = PDF(format="A4")
    pdf.set_margins(12, 12, 12)
    pdf.set_auto_page_break(True, margin=16)
    setup_fonts(pdf, lang)
    pdf.footer_text = footer
    return pdf
