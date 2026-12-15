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

from .cardframe import Naming
from .compose import compose_face
from .config import (
    CARD_H_MM,
    CARD_W_MM,
    GUIDE_COLOUR_DEFAULT,
    GUIDE_WIDTH_DEFAULT,
    JPG_DPI,
    JPG_QUALITY,
    CornerStyle,
    GuideStyle,
    PdfQuality,
)
from .images import FetchFn, decode, download, download_many, prepare_card
from .layout import SheetLayout
from .models import CardFace, CustomArt, DeckCard

ProgressFn = Callable[[float, str], None]


@dataclass(frozen=True, slots=True)
class CutGuides:
    """Cut guide settings. Lines are drawn under the cards, so they are visible in
    the border and the gaps between cards but never print over the art."""

    style: GuideStyle = GuideStyle.FULL
    edge_markers: bool = True
    colour: str = GUIDE_COLOUR_DEFAULT  # "#rrggbb"
    width_mm: float = GUIDE_WIDTH_DEFAULT

    @property
    def rgb(self) -> tuple[int, int, int]:
        value = self.colour.lstrip("#")
        try:
            return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)
        except ValueError:
            return 0, 0, 0

    @property
    def active(self) -> bool:
        return self.style is not GuideStyle.OFF


@dataclass(frozen=True, slots=True)
class PrintJob:
    cards: Sequence[DeckCard]
    layout: SheetLayout
    corners: CornerStyle
    guides: CutGuides = CutGuides()
    pdf_quality: PdfQuality = PdfQuality.LOSSLESS


@dataclass(frozen=True, slots=True)
class Placement:
    """One card face on the sheet. ``key`` identifies the final pixels (so every
    distinct image is prepared and embedded once), ``url`` is the Scryfall image
    it needs (None when the card is drawn entirely from an upload)."""

    key: str
    url: str | None
    face: CardFace
    custom: CustomArt | None = None
    naming: Naming | None = None

    @property
    def is_plain(self) -> bool:
        return self.custom is None and self.naming is None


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


def placements(cards: Iterable[DeckCard]) -> list[Placement]:
    """Placements in sheet order: every copy of a card, all faces side by side.
    Custom art and the proxy name go on the front face only."""
    out: list[Placement] = []
    for card in cards:
        faces: list[Placement] = []
        for i, face in enumerate(card.faces):
            custom = card.custom if i == 0 else None
            naming = Naming(card.name, card.proxy_name) if i == 0 and card.proxy_name else None
            url = face.print_url if custom is None or custom.needs_frame else None
            key = "|".join((face.print_url, custom.key if custom else "", naming.proxy_name if naming else ""))
            faces.append(Placement(key, url, face, custom, naming))
        out += faces * card.count
    return out


def _load_images(
    job: PrintJob, fetch: FetchFn, report: ProgressFn
) -> tuple[list[str], dict[str, Image.Image], list[str]]:
    """Returns ``(keys in sheet order, prepared image per key, failed urls)``."""
    order = placements(job.cards)
    raw, failed = download_many(
        (p.url for p in order if p.url),
        fetch,
        lambda done, total: report(0.8 * done / total, f"Downloading artwork {done}/{total}"),
    )
    images: dict[str, Image.Image] = {}
    for p in order:
        if p.key in images or (p.url and p.url not in raw):
            continue  # already prepared, or its download failed
        base = decode(raw[p.url]) if p.url else None
        card = base if p.is_plain else compose_face(p.face, base, p.custom, p.naming)
        assert card is not None  # a placement without url is always drawn from its upload
        images[p.key] = prepare_card(card, job.corners)
    return [p.key for p in order if p.key in images], images, failed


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
        _pdf_guides(pdf, job, before_cards=True)
        for i, url in enumerate(batch):
            slot = layout.slot(i)
            pdf.drawImage(
                readers[url],
                slot.x * mm,
                (layout.paper_h - slot.y - CARD_H_MM) * mm,
                width=CARD_W_MM * mm,
                height=CARD_H_MM * mm,
            )
        _pdf_guides(pdf, job, before_cards=False)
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


def _pdf_guides(pdf: canvas.Canvas, job: PrintJob, *, before_cards: bool) -> None:
    """Full lines go under the cards; crop marks and edge markers sit in the
    border and are drawn on top."""
    guides, layout = job.guides, job.layout
    if not guides.active:
        return
    h = layout.paper_h
    rgb = tuple(c / 255 for c in guides.rgb)
    pdf.setStrokeColorRGB(*rgb)
    pdf.setFillColorRGB(*rgb)
    pdf.setLineWidth(guides.width_mm * mm)
    if before_cards:
        if guides.style is GuideStyle.FULL:
            for x1, y1, x2, y2 in layout.guide_lines():
                pdf.line(x1 * mm, (h - y1) * mm, x2 * mm, (h - y2) * mm)
        return
    if guides.style is GuideStyle.MARKS:
        for x1, y1, x2, y2 in layout.cut_marks():
            pdf.line(x1 * mm, (h - y1) * mm, x2 * mm, (h - y2) * mm)
    if guides.edge_markers:
        for poly in layout.edge_markers():
            path = pdf.beginPath()
            path.moveTo(poly[0][0] * mm, (h - poly[0][1]) * mm)
            for x, y in poly[1:]:
                path.lineTo(x * mm, (h - y) * mm)
            path.close()
            pdf.drawPath(path, stroke=0, fill=1)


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
    guides = job.guides
    line_px = max(1, _px(guides.width_mm))

    sheets: list[bytes] = []
    pages = layout.pages_for(len(order))
    for page in range(pages):
        report(0.8 + 0.2 * page / max(1, pages), f"Composing sheet {page + 1}/{pages}")
        sheet = Image.new("RGB", page_px, (255, 255, 255))
        draw = ImageDraw.Draw(sheet)
        if guides.style is GuideStyle.FULL:  # under the cards
            for x1, y1, x2, y2 in layout.guide_lines():
                draw.line((_px(x1), _px(y1), _px(x2), _px(y2)), fill=guides.rgb, width=line_px)
        batch = order[page * layout.per_page : (page + 1) * layout.per_page]
        for i, url in enumerate(batch):
            slot = layout.slot(i)
            sheet.paste(scaled[url], (_px(slot.x), _px(slot.y)))
        if guides.style is GuideStyle.MARKS:
            for x1, y1, x2, y2 in layout.cut_marks():
                draw.line((_px(x1), _px(y1), _px(x2), _px(y2)), fill=guides.rgb, width=line_px)
        if guides.active and guides.edge_markers:
            for poly in layout.edge_markers():
                draw.polygon([(_px(x), _px(y)) for x, y in poly], fill=guides.rgb)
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
