"""Image download and print preparation."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from io import BytesIO

import requests
from PIL import Image, ImageDraw

from .config import CARD_CORNER_RATIO, CornerStyle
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


def prepare_card(data: bytes, corners: CornerStyle) -> Image.Image:
    """Decode a card image and flatten its corners for printing.

    * Rounded: corners become paper white (cut along the curve or not at all).
    * Sharp: corners are filled with the card's frame colour, for a clean square cut.
    """
    img = Image.open(BytesIO(data))
    img.load()
    rgba = img.convert("RGBA")
    # Scryfall PNGs already have transparent rounded corners; JPG fallbacks don't.
    alpha = rgba.getchannel("A")
    if alpha.getextrema()[0] == 255:
        alpha = _rounded_mask(rgba.size) if corners is CornerStyle.ROUNDED else alpha

    fill = PAPER_WHITE if corners is CornerStyle.ROUNDED else _border_colour(rgba)
    canvas = Image.new("RGB", rgba.size, fill)
    canvas.paste(rgba, mask=alpha)
    return canvas
