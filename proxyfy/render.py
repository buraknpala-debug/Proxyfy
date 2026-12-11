"""Print output: PDF (vector page, embedded images) and 300 DPI JPG sheets.

Both renderers work fully in memory and embed every distinct image only once,
no matter how many copies are placed.
"""

from __future__ import annotations

import zipfile
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from io import BytesIO

from PIL import Image, ImageDraw
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from .config import CARD_H_MM, CARD_W_MM, JPG_DPI, JPG_QUALITY, CornerStyle, PdfQuality
from .images import FetchFn, download, download_many, prepare_card
from .layout import SheetLayout
from .models import DeckCard

ProgressFn = Callable[[float, str], None]
CUT_MARK_RGB = (0, 0, 0)


@dataclass(frozen=True, slots=True)
class PrintJob:
    cards: Sequence[DeckCard]
    layout: SheetLayout
    corners: CornerStyle
    cut_marks: bool
    pdf_quality: PdfQuality = PdfQuality.LOSSLESS


@dataclass(frozen=True, slots=True)
class RenderResult:
    data: bytes
    filename: str
    mime: str
    pages: int
    placed: int
    failed: list[str]

    @property
    def size_mb(self) -> float:
        return len(self.data) / (1024 * 1024)


def placement_order(cards: Iterable[DeckCard]) -> list[str]:
    """Print URLs in sheet order: every copy of a card, all faces side by side."""
    return [face.print_url for card in cards for _ in range(card.count) for face in card.faces]


def _load_images(
    job: PrintJob, fetch: FetchFn, report: ProgressFn
) -> tuple[list[str], dict[str, Image.Image], list[str]]:
    order = placement_order(job.cards)
    raw, failed = download_many(
        order, fetch, lambda done, total: report(0.8 * done / total, f"Downloading artwork {done}/{total}")
    )
    images = {url: prepare_card(data, job.corners) for url, data in raw.items()}
    return [u for u in order if u in images], images, failed


def _stamp() -> str:
    return date.today().isoformat()


# --------------------------------------------------------------------------- #
# PDF
# --------------------------------------------------------------------------- #
def render_pdf(job: PrintJob, fetch: FetchFn = download, on_progress: ProgressFn | None = None) -> RenderResult:
    report = on_progress or (lambda *_: None)
    layout = job.layout
    order, images, failed = _load_images(job, fetch, report)

    readers: dict[str, ImageReader] = {}
    for url, img in images.items():
        if job.pdf_quality is PdfQuality.COMPACT:
            buf = BytesIO()
            img.save(buf, "JPEG", quality=92, subsampling=0, optimize=True)
            buf.seek(0)
            readers[url] = ImageReader(buf)
        else:
            readers[url] = ImageReader(img)

    out = BytesIO()
    pdf = canvas.Canvas(out, pagesize=(layout.paper_w * mm, layout.paper_h * mm), pageCompression=1)
    pdf.setTitle("Proxyfy proxies")
    pdf.setCreator("Proxyfy")

    pages = layout.pages_for(len(order))
    for page in range(pages):
        report(0.8 + 0.2 * page / max(1, pages), f"Composing page {page + 1}/{pages}")
        batch = order[page * layout.per_page : (page + 1) * layout.per_page]
        for i, url in enumerate(batch):
            slot = layout.slot(i)
            pdf.drawImage(
                readers[url],
                slot.x * mm,
                (layout.paper_h - slot.y - CARD_H_MM) * mm,
                width=CARD_W_MM * mm,
                height=CARD_H_MM * mm,
            )
        if job.cut_marks:
            pdf.setStrokeColorRGB(*(c / 255 for c in CUT_MARK_RGB))
            pdf.setLineWidth(0.3)
            for x1, y1, x2, y2 in layout.cut_marks():
                pdf.line(x1 * mm, (layout.paper_h - y1) * mm, x2 * mm, (layout.paper_h - y2) * mm)
        pdf.showPage()

    if pages:
        pdf.save()
    report(1.0, "Done")
    return RenderResult(
        data=out.getvalue() if pages else b"",
        filename=f"Proxyfy_{_stamp()}.pdf",
        mime="application/pdf",
        pages=pages,
        placed=len(order),
        failed=failed,
    )


# --------------------------------------------------------------------------- #
# JPG (photo prints)
# --------------------------------------------------------------------------- #
def _px(value_mm: float) -> int:
    return round(value_mm / 25.4 * JPG_DPI)


def render_jpg(job: PrintJob, fetch: FetchFn = download, on_progress: ProgressFn | None = None) -> RenderResult:
    report = on_progress or (lambda *_: None)
    layout = job.layout
    order, images, failed = _load_images(job, fetch, report)

    card_px = (_px(CARD_W_MM), _px(CARD_H_MM))
    scaled = {url: img.resize(card_px, Image.Resampling.LANCZOS) for url, img in images.items()}
    page_px = (_px(layout.paper_w), _px(layout.paper_h))
    mark_width = max(1, _px(0.15))

    sheets: list[bytes] = []
    pages = layout.pages_for(len(order))
    for page in range(pages):
        report(0.8 + 0.2 * page / max(1, pages), f"Composing sheet {page + 1}/{pages}")
        sheet = Image.new("RGB", page_px, (255, 255, 255))
        batch = order[page * layout.per_page : (page + 1) * layout.per_page]
        for i, url in enumerate(batch):
            slot = layout.slot(i)
            sheet.paste(scaled[url], (_px(slot.x), _px(slot.y)))
        if job.cut_marks:
            draw = ImageDraw.Draw(sheet)
            for x1, y1, x2, y2 in layout.cut_marks():
                draw.line((_px(x1), _px(y1), _px(x2), _px(y2)), fill=CUT_MARK_RGB, width=mark_width)
        buf = BytesIO()
        sheet.save(buf, "JPEG", quality=JPG_QUALITY, subsampling=0, dpi=(JPG_DPI, JPG_DPI))
        sheets.append(buf.getvalue())

    report(1.0, "Done")
    stamp = _stamp()
    if len(sheets) == 1:
        return RenderResult(sheets[0], f"Proxyfy_{stamp}.jpg", "image/jpeg", 1, len(order), failed)

    zipped = BytesIO()
    with zipfile.ZipFile(zipped, "w", zipfile.ZIP_STORED) as archive:  # JPGs don't compress further
        for n, sheet_bytes in enumerate(sheets, 1):
            archive.writestr(f"Proxyfy_{stamp}_sheet_{n:02d}.jpg", sheet_bytes)
    return RenderResult(zipped.getvalue(), f"Proxyfy_{stamp}.zip", "application/zip", len(sheets), len(order), failed)
