"""Cached wrappers around the network layer (shared across all user sessions)."""

from __future__ import annotations

import base64
from collections.abc import Sequence
from functools import lru_cache
from io import BytesIO
from typing import Any

import requests
import streamlit as st
from PIL import Image, ImageChops, ImageDraw

from .. import scryfall
from ..cardframe import Naming, draw_name_plate, render_borderless
from ..compose import PROXY_FOOTER, compose_face
from ..config import ART_BOX, ArtMode
from ..images import decode, download, suggest_crop
from ..models import CardFace, CustomArt, DeckCard, DeckEntry, Printing
from .cropper import Crop

SIX_HOURS = 6 * 60 * 60


@st.cache_data(ttl=SIX_HOURS, max_entries=2048, show_spinner=False)
def cached_search(query: str) -> list[dict[str, Any]]:
    """Scryfall search results, cached per query (one query = one 15-card chunk)."""
    return scryfall.search_all(query)


def fetch_deck(
    entries: tuple[DeckEntry, ...],
    prefs: scryfall.SearchPrefs,
    on_progress: scryfall.ProgressFn | None = None,
) -> tuple[list[DeckCard], list[str]]:
    return scryfall.fetch_deck(entries, prefs, on_progress, search_fn=cached_search)


@st.cache_data(ttl=SIX_HOURS, max_entries=512, show_spinner=False)
def fetch_prints(name: str, lang: str, oracle_id: str = "") -> list[Printing]:
    return scryfall.fetch_prints(name, lang, oracle_id)


@st.cache_data(ttl=SIX_HOURS, max_entries=256, show_spinner=False)
def fetch_tokens(ids: Sequence[str]) -> list[Printing]:
    """Token prints for Scryfall ids (the ``TokenLookup`` used by the token dialog)."""
    prints = (Printing.from_scryfall(c) for c in scryfall.fetch_by_ids(list(ids)))
    return [p for p in prints if p]


@lru_cache(maxsize=160)  # ~1 MB per PNG: bounded so a small server can't run out of memory
def cached_download(url: str) -> bytes:
    """Thread-safe enough for our use: worst case two threads fetch the same URL once."""
    return download(url)


# --------------------------------------------------------------------------- #
# Card previews (custom art, proxy names)
# --------------------------------------------------------------------------- #
TILE_SIZE = (488, 680)  # grid tiles: Scryfall's "normal" size
DIALOG_SIZE = (750, 1047)  # Change Art preview: sharp on high-DPI screens


def _stand_in_card(size: tuple[int, int]) -> Image.Image:
    """Neutral frame used when the real card image can't be downloaded, so the
    crop can still be previewed."""
    w, h = size
    card = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(card)
    draw.rounded_rectangle((0, 0, w - 1, h - 1), radius=round(w * 0.047), fill=(24, 24, 30, 255))
    draw.rectangle((round(w * 0.08), round(h * 0.6), round(w * 0.92), round(h * 0.93)), fill=(60, 60, 70, 255))
    return card


def _base_image(face: CardFace, size: tuple[int, int]) -> Image.Image:
    url = face.preview_url if size[0] <= TILE_SIZE[0] else face.print_url
    try:
        return decode(cached_download(url)).resize(size, Image.Resampling.LANCZOS)
    except (requests.RequestException, OSError):
        return _stand_in_card(size)


def _jpeg(card: Image.Image, quality: int = 86) -> bytes:
    flat = Image.new("RGB", card.size, (7, 7, 10))
    flat.paste(card, mask=card.getchannel("A"))
    buf = BytesIO()
    flat.save(buf, "JPEG", quality=quality)
    return buf.getvalue()


@st.cache_data(max_entries=512, show_spinner=False)
def card_preview(
    key: str, _face: CardFace, _custom: CustomArt | None, _naming: Naming | None, size: tuple[int, int]
) -> bytes:
    """JPEG of a face as it will print. Cached by ``key`` (print url, custom art
    identity, proxy name); the underscored arguments are not hashed."""
    needs_scan = _custom is None or _custom.needs_frame
    base = _base_image(_face, size) if needs_scan else None
    return _jpeg(compose_face(_face, base, _custom, _naming, size))


def preview_key(face: CardFace, custom: CustomArt | None, naming: Naming | None) -> str:
    return "|".join((face.print_url, custom.key if custom else "", naming.proxy_name if naming else ""))


def tile_preview(card: DeckCard) -> str | None:
    """Data URI for a grid tile, or None when the plain Scryfall image is right."""
    if card.custom is None and not card.proxy_name:
        return None
    face = card.faces[0]
    naming = Naming(card.name, card.proxy_name) if card.proxy_name else None
    return data_uri(card_preview(preview_key(face, card.custom, naming), face, card.custom, naming, TILE_SIZE))


@st.cache_data(max_entries=64, show_spinner=False)
def live_layers(
    key: str, _face: CardFace, mode: ArtMode, _naming: Naming | None, _box: tuple[float, ...] | None
) -> str:
    """PNG data URI of everything drawn *over* the user's picture, for the live
    crop editor: glass panels and text (borderless), the title (full art with a
    proxy name) or the card with its art box cut out (classic frame)."""
    size = DIALOG_SIZE
    naming = _naming or Naming(_face.title)
    clear = Image.new("RGBA", size, (0, 0, 0, 0))
    if mode is ArtMode.BORDERLESS:
        layer = render_borderless(clear, _face, naming, footer=PROXY_FOOTER)
    elif mode is ArtMode.FULL_ART:
        layer = render_borderless(clear, _face, naming, with_text=False) if _naming else clear
    else:
        layer = _base_image(_face, size)
        if _naming:
            layer = draw_name_plate(layer, _face, _naming)
        w, h = size
        left, top, right, bottom = _box or ART_BOX
        hole = Image.new("L", size, 255)
        ImageDraw.Draw(hole).rectangle((left * w, top * h, right * w - 1, bottom * h - 1), fill=0)
        layer.putalpha(ImageChops.multiply(layer.getchannel("A"), hole))
    buf = BytesIO()
    layer.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


@st.cache_data(max_entries=16, show_spinner=False)
def source_preview(digest: str, _image: bytes) -> str:
    """The upload, downscaled for the browser-side crop editor."""
    img = decode(_image).convert("RGB")
    img.thumbnail((1400, 1400))
    buf = BytesIO()
    img.save(buf, "JPEG", quality=86)
    return data_uri(buf.getvalue())


@st.cache_data(max_entries=64, show_spinner=False)
def auto_crop(digest: str, _image: bytes, ratio: float) -> Crop:
    """Suggested starting crop for an upload and window ratio."""
    pan_x, pan_y = suggest_crop(_image, ratio)
    return Crop(1.0, pan_x, pan_y)


def data_uri(jpeg: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()
