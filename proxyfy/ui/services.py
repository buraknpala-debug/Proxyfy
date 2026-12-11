"""Cached wrappers around the network layer (shared across all user sessions)."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

import streamlit as st

from .. import scryfall
from ..images import download
from ..models import DeckCard, DeckEntry, Printing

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
def fetch_prints(name: str, lang: str) -> list[Printing]:
    return scryfall.fetch_prints(name, lang)


@lru_cache(maxsize=160)  # ~1 MB per PNG: bounded so a small server can't run out of memory
def cached_download(url: str) -> bytes:
    """Thread-safe enough for our use: worst case two threads fetch the same URL once."""
    return download(url)
