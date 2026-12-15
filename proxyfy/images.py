"""Image download and print preparation."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from io import BytesIO

import requests
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps, UnidentifiedImageError

from .config import ART_BOX, CARD_CORNER_RATIO, CUSTOM_MAX_SOURCE_PX, BlendMode, CornerStyle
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


def fit_art(custom: CustomArt, size: tuple[int, int]) -> Image.Image:
    """The upload cropped (zoom and position applied) and scaled to ``size``."""
    art = crop_to_ratio(decode(custom.image), size[0] / size[1], custom.zoom, custom.pan_x, custom.pan_y)
    return art.resize(size, Image.Resampling.LANCZOS)


def suggest_crop(image: bytes, ratio: float) -> tuple[float, float]:
    """A starting position ``(pan_x, pan_y)`` at zoom 1 that keeps the busiest
    part of the picture (most edges: faces, figures, objects) in the window,
    instead of blindly centring it."""
    img = decode(image).convert("L")
    img.thumbnail((256, 256))
    w, h = img.size
    edges = img.filter(ImageFilter.FIND_EDGES).filter(ImageFilter.BoxBlur(2))
    if w / h > ratio:  # window slides horizontally
        cw = round(h * ratio)
        profile = list(edges.resize((w, 1), Image.Resampling.BOX).tobytes())  # mean edge strength per column
        free = w - cw
    else:  # vertically
        ch = round(w / ratio)
        profile = list(edges.resize((1, h), Image.Resampling.BOX).tobytes())  # per row
        cw, free = ch, h - ch
    if free <= 1:
        return 0.0, 0.0
    best = max(range(free + 1), key=lambda start: sum(profile[start : start + cw]))
    pan = 2 * best / free - 1
    # pull a little towards the centre: a centred crop is rarely wrong
    pan = round(pan * 0.8, 3)
    return (pan, 0.0) if w / h > ratio else (0.0, pan)


def blend_mask(size: tuple[int, int], mode: BlendMode, width: float) -> Image.Image | None:
    """Alpha mask that fades the picture out towards the chosen edges.

    Linear ramps of ``width`` x box width on each blended side, multiplied
    together, so corners are soft as well. The browser editor uses the same
    ramps (CSS gradients), so the preview matches the print."""
    if mode is BlendMode.OFF or width <= 0:
        return None
    w, h = size
    feather = max(1.0, width * w)

    def ramp(length: int, active: bool) -> Image.Image:
        values = bytes(
            255 if not active else round(255 * min(1.0, (i + 0.5) / feather, (length - i - 0.5) / feather))
            for i in range(length)
        )
        return Image.frombytes("L", (length, 1), values)

    horizontal = ramp(w, mode in (BlendMode.ALL, BlendMode.SIDES)).resize((w, h), Image.Resampling.NEAREST)
    vertical = ramp(h, mode in (BlendMode.ALL, BlendMode.TOP_BOTTOM))
    vertical = vertical.transpose(Image.Transpose.ROTATE_270).resize((w, h), Image.Resampling.NEAREST)
    return ImageChops.multiply(horizontal, vertical)


def paste_into_art_box(custom: CustomArt, card: Image.Image) -> Image.Image:
    """Classic frame: the upload replaces the illustration of ``card`` (RGBA),
    keeping frame, text and the transparent rounded corners. With ``blend``
    the chosen edges (and corners) fade softly into the printed frame."""
    out = card.convert("RGBA")
    w, h = out.size
    left, top, right, bottom = custom.box or ART_BOX
    box = (round(left * w), round(top * h), round(right * w), round(bottom * h))
    size = (max(1, box[2] - box[0]), max(1, box[3] - box[1]))
    art = fit_art(custom, size)
    out.paste(art, box[:2], blend_mask(size, custom.blend, custom.blend_width))
    return out
