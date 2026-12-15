"""Cached wrappers around the network layer (shared across all user sessions)."""

from __future__ import annotations

import base64
from collections.abc import Sequence
from functools import lru_cache
from io import BytesIO
from typing import Any

import requests
import streamlit as st
from PIL import Image, ImageDraw

from .. import scryfall
from ..images import apply_custom_art, decode, download
from ..models import CustomArt, DeckCard, DeckEntry, Printing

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
# Custom art previews
# --------------------------------------------------------------------------- #
PREVIEW_SIZE = (488, 680)  # Scryfall "normal" size, what the grid shows anyway


def _stand_in_card() -> Image.Image:
    """Neutral frame used when the real card image can't be downloaded, so the
    crop can still be previewed."""
    card = Image.new("RGBA", PREVIEW_SIZE, (0, 0, 0, 0))
    draw = ImageDraw.Draw(card)
    draw.rounded_rectangle((0, 0, PREVIEW_SIZE[0] - 1, PREVIEW_SIZE[1] - 1), radius=23, fill=(24, 24, 30, 255))
    draw.rectangle((38, 600, 450, 640), fill=(60, 60, 70, 255))
    return card


@st.cache_data(max_entries=256, show_spinner=False)
def custom_preview(base_url: str, key: str, _custom: CustomArt) -> bytes:
    """Small JPEG of a card with its custom image. Cached by ``key`` (the custom
    art's identity); ``_custom`` itself is not hashed."""
    base = None
    if _custom.needs_frame:
        try:
            base = decode(cached_download(base_url)).resize(PREVIEW_SIZE, Image.Resampling.LANCZOS)
        except (requests.RequestException, OSError):
            base = _stand_in_card()
    card = apply_custom_art(_custom, base, PREVIEW_SIZE)
    flat = Image.new("RGB", card.size, (7, 7, 10))
    flat.paste(card, mask=card.getchannel("A"))
    buf = BytesIO()
    flat.save(buf, "JPEG", quality=82)
    return buf.getvalue()


def data_uri(jpeg: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()
