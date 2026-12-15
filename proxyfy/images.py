"""Image download and print preparation."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from io import BytesIO

import requests
from PIL import Image, ImageDraw, ImageOps, UnidentifiedImageError

from .config import (
    ART_BOXES,
    CARD_CORNER_RATIO,
    CARD_H_MM,
    CARD_W_MM,
    CUSTOM_FULL_ART_PX,
    CUSTOM_MAX_SOURCE_PX,
    CornerStyle,
)
from .models import CustomArt
from .scryfall import TIMEOUT, http_session

MAX_WORKERS = 8
PAPER_WHITE = (255, 255, 255)

FetchFn = Callable[[str], bytes]


def download(url: str) -> bytes:
    """Download raw image bytes. Image CDN requests are not rate limited."""
    response = http_session().get(url, timeout=TIMEOUT)
    response.raise_for_status()
    return response.content


def download_many(
    urls: Iterable[str],
    fetch: FetchFn = download,
    on_progress: Callable[[int, int], None] | None = None,
) -> tuple[dict[str, bytes], list[str]]:
    """Download unique URLs in parallel. Returns ``(bytes_by_url, failed_urls)``."""
    unique = list(dict.fromkeys(urls))
    results: dict[str, bytes] = {}
    failed: list[str] = []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(fetch, url): url for url in unique}
        for done, future in enumerate(as_completed(futures), 1):
            url = futures[future]
            try:
                results[url] = future.result()
            except (requests.RequestException, OSError):
                failed.append(url)
            if on_progress:
                on_progress(done, len(unique))
    return results, failed


def _rounded_mask(size: tuple[int, int]) -> Image.Image:
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, size[0] - 1, size[1] - 1), radius=round(size[0] * CARD_CORNER_RATIO), fill=255
    )
    return mask


def _border_colour(img: Image.Image) -> tuple[int, int, int]:
    """Sample the card frame colour (top edge, centre) to fill sharp corners,
    so white-bordered and borderless cards don't get black corners."""
    w, _ = img.size
    r, g, b, *_ = img.convert("RGBA").getpixel((w // 2, max(2, round(w * 0.012))))
    return r, g, b


def decode(data: bytes) -> Image.Image:
    img = Image.open(BytesIO(data))
    img.load()
    return img.convert("RGBA")


def prepare_card(source: bytes | Image.Image, corners: CornerStyle) -> Image.Image:
    """Decode a card image and flatten its corners for printing.

    * Rounded: corners become paper white (cut along the curve or not at all).
    * Sharp: corners are filled with the card's frame colour, for a clean square cut.
    """
    rgba = decode(source) if isinstance(source, bytes) else source.convert("RGBA")
    # Scryfall PNGs already have transparent rounded corners; JPG fallbacks and
    # full-art uploads don't.
    alpha = rgba.getchannel("A")
    if alpha.getextrema()[0] == 255:
        alpha = _rounded_mask(rgba.size) if corners is CornerStyle.ROUNDED else alpha

    fill = PAPER_WHITE if corners is CornerStyle.ROUNDED else _border_colour(rgba)
    canvas = Image.new("RGB", rgba.size, fill)
    canvas.paste(rgba, mask=alpha)
    return canvas


# --------------------------------------------------------------------------- #
# Custom art (self-proxies)
# --------------------------------------------------------------------------- #
def normalise_upload(data: bytes) -> bytes:
    """Turn any uploaded picture into a compact, upright RGB JPEG.

    Phone photos carry their rotation in EXIF, so it is applied here once.
    Raises ``ValueError`` when the file is not a readable image."""
    try:
        img = Image.open(BytesIO(data))
        img = ImageOps.exif_transpose(img)
        img.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError("not a readable image") from exc
    if img.mode in ("RGBA", "LA", "P"):
        rgba = img.convert("RGBA")
        img = Image.new("RGB", rgba.size, PAPER_WHITE)
        img.paste(rgba, mask=rgba.getchannel("A"))
    img = img.convert("RGB")
    img.thumbnail((CUSTOM_MAX_SOURCE_PX, CUSTOM_MAX_SOURCE_PX), Image.Resampling.LANCZOS)
    buf = BytesIO()
    img.save(buf, "JPEG", quality=95, subsampling=0)
    return buf.getvalue()


def crop_to_ratio(img: Image.Image, ratio: float, zoom: float, pan_x: float, pan_y: float) -> Image.Image:
    """Largest ``ratio`` (w/h) window of ``img``, shrunk by ``zoom`` and moved by
    ``pan`` (-1 = far left/top, 1 = far right/bottom)."""
    w, h = img.size
    cw, ch = (h * ratio, float(h)) if w / h > ratio else (float(w), w / ratio)
    zoom = max(1.0, zoom)
    cw, ch = cw / zoom, ch / zoom
    cx = w / 2 + max(-1.0, min(1.0, pan_x)) * (w - cw) / 2
    cy = h / 2 + max(-1.0, min(1.0, pan_y)) * (h - ch) / 2
    box = (cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2)
    return img.crop(tuple(round(v) for v in box))


def apply_custom_art(
    custom: CustomArt, base: Image.Image | None = None, size: tuple[int, int] | None = None
) -> Image.Image:
    """Render a card with the user's image (RGBA).

    * Full art: the picture, cropped to card ratio, is the whole card.
    * Art box modes: the picture replaces the illustration of ``base`` (the card
      image), keeping frame, text and the transparent rounded corners."""
    src = decode(custom.image)
    if not custom.needs_frame:
        size = size or CUSTOM_FULL_ART_PX
        art = crop_to_ratio(src, CARD_W_MM / CARD_H_MM, custom.zoom, custom.pan_x, custom.pan_y)
        return art.resize(size, Image.Resampling.LANCZOS)

    if base is None:
        raise ValueError("art box modes need the card image")
    card = base.convert("RGBA")
    if size and card.size != size:
        card = card.resize(size, Image.Resampling.LANCZOS)
    w, h = card.size
    left, top, right, bottom = custom.box or ART_BOXES[custom.mode]
    box = (round(left * w), round(top * h), round(right * w), round(bottom * h))
    box_w, box_h = box[2] - box[0], box[3] - box[1]
    art = crop_to_ratio(src, box_w / box_h, custom.zoom, custom.pan_x, custom.pan_y)
    card.paste(art.resize((box_w, box_h), Image.Resampling.LANCZOS), box[:2])
    return card
