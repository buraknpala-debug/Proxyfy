"""Typed access to ``st.session_state`` and the deck mutations the UI performs."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field, replace

import streamlit as st

from ..config import APP_VERSION, PREVIEW_COLUMNS_DEFAULT, PRINTS_PAGE_SIZE, ArtMode
from ..models import CardFace, CustomArt, DeckCard, Printing, same_print
from ..render import RenderResult
from ..scryfall import SearchPrefs


@dataclass
class AppState:
    version: str = APP_VERSION  # state from another version is discarded, see app_state()
    deck: list[DeckCard] | None = None
    not_found: list[str] = field(default_factory=list)
    loaded_prefs: SearchPrefs | None = None
    edit_uid: str | None = None
    prints_shown: int = PRINTS_PAGE_SIZE
    columns: int = PREVIEW_COLUMNS_DEFAULT
    result: RenderResult | None = None
    result_signature: str = ""
    tokens_open: bool = False
    custom_mode: ArtMode = ArtMode.BORDERLESS  # last style used, preselected for the next upload
    uploads: dict[str, tuple[str, bytes]] = field(default_factory=dict)  # uid -> (file id, normalised image)


LAST_DECKLIST = "last_loaded_decklist"  # plain session key: survives app updates


def app_state() -> AppState:
    """The session's state. After an update the browser session survives, but its
    objects were made by the old code and may lack new fields; such state is
    replaced (the decklist text is a widget value and is kept)."""
    state = st.session_state.get("app")
    if not isinstance(state, AppState) or getattr(state, "version", None) != APP_VERSION:
        if state is not None:
            st.session_state.upgraded_from = getattr(state, "version", "older")
            if not st.session_state.get("decklist") and st.session_state.get(LAST_DECKLIST):
                st.session_state.decklist = st.session_state[LAST_DECKLIST]
        state = st.session_state.app = AppState()
    return state


def find_card(deck: list[DeckCard], uid: str) -> DeckCard | None:
    return next((c for c in deck if c.uid == uid), None)


def _twin(deck: list[DeckCard], card: DeckCard, faces: Sequence[CardFace], custom: CustomArt | None) -> DeckCard | None:
    """Another entry of the same card that would print identically."""
    return next(
        (
            c
            for c in deck
            if c.uid != card.uid
            and c.name == card.name
            and same_print(c.faces, faces)
            and c.custom == custom
            and c.proxy_name == card.proxy_name
        ),
        None,
    )


def apply_print(deck: list[DeckCard], uid: str, printing: Printing, copies: int) -> bool:
    """Give ``copies`` of a card another print. Returns True when every copy
    was restyled (the editor can close), False when copies are left over."""
    card = find_card(deck, uid)
    if card is None:
        return True
    copies = max(1, min(copies, card.count))
    twin = _twin(deck, card, printing.faces, card.custom)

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


def apply_custom(deck: list[DeckCard], uid: str, custom: CustomArt | None, copies: int) -> bool:
    """Give ``copies`` of a card a custom image (or remove it with ``None``).
    Same return contract as :func:`apply_print`."""
    card = find_card(deck, uid)
    if card is None:
        return True
    copies = max(1, min(copies, card.count))
    twin = _twin(deck, card, card.faces, custom)

    if copies >= card.count:
        if twin:
            twin.count += card.count
            deck.remove(card)
        else:
            card.custom = custom
        return True

    card.count -= copies
    if twin:
        twin.count += copies
    else:
        deck.insert(deck.index(card) + 1, replace(card, custom=custom, count=copies, uid=uuid.uuid4().hex[:10]))
    return False


PROXY_NAME_MAX = 40


def set_proxy_name(deck: list[DeckCard], uid: str, name: str) -> None:
    """Rename a card for printing; an empty name restores the real title."""
    if card := find_card(deck, uid):
        cleaned = " ".join(name.split())[:PROXY_NAME_MAX]
        card.proxy_name = "" if cleaned.lower() == card.name.lower() else cleaned


def deck_signature(deck: list[DeckCard], *extra: object) -> str:
    """Fingerprint of everything that affects the print output, used to drop a
    stale download when the deck or the print settings change."""
    h = hashlib.sha1()
    for card in deck:
        custom = card.custom.key if card.custom else ""
        faces = [f.print_url for f in card.faces]
        h.update(f"{card.uid}:{card.count}:{faces}:{custom}:{card.proxy_name};".encode())
    h.update(repr(extra).encode())
    return h.hexdigest()
