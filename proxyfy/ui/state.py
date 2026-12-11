"""Typed access to ``st.session_state`` and the deck mutations the UI performs."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

import streamlit as st

from ..config import PREVIEW_COLUMNS_DEFAULT, PRINTS_PAGE_SIZE
from ..models import DeckCard, Printing
from ..render import RenderResult
from ..scryfall import SearchPrefs


@dataclass
class AppState:
    deck: list[DeckCard] | None = None
    not_found: list[str] = field(default_factory=list)
    loaded_prefs: SearchPrefs | None = None
    edit_uid: str | None = None
    prints_shown: int = PRINTS_PAGE_SIZE
    columns: int = PREVIEW_COLUMNS_DEFAULT
    result: RenderResult | None = None
    result_signature: str = ""


def app_state() -> AppState:
    if "app" not in st.session_state:
        st.session_state.app = AppState()
    return st.session_state.app


def find_card(deck: list[DeckCard], uid: str) -> DeckCard | None:
    return next((c for c in deck if c.uid == uid), None)


def _same_print(card: DeckCard, printing: Printing) -> bool:
    return card.faces == printing.faces


def apply_print(deck: list[DeckCard], uid: str, printing: Printing, copies: int) -> bool:
    """Give ``copies`` of a card another print. Returns True when every copy
    was restyled (the editor can close), False when copies are left over."""
    card = find_card(deck, uid)
    if card is None:
        return True
    copies = max(1, min(copies, card.count))
    twin = next((c for c in deck if c.uid != uid and c.name == card.name and _same_print(c, printing)), None)

    if copies >= card.count:
        if twin:  # identical print already in the deck: merge instead of duplicating
            twin.count += card.count
            deck.remove(card)
        else:
            card.faces = printing.faces
            card.set_code = printing.set_code
            card.collector_number = printing.collector_number
        return True

    card.count -= copies
    if twin:
        twin.count += copies
    else:
        deck.insert(deck.index(card) + 1, card.with_print(printing, copies))
    return False


def deck_signature(deck: list[DeckCard], *extra: object) -> str:
    """Fingerprint of everything that affects the print output, used to drop a
    stale download when the deck or the print settings change."""
    h = hashlib.sha1()
    for card in deck:
        h.update(f"{card.uid}:{card.count}:{[f.print_url for f in card.faces]};".encode())
    h.update(repr(extra).encode())
    return h.hexdigest()
