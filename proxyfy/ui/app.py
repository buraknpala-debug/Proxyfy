"""Streamlit page: 01 Decklist → 02 Preview → 03 Print."""

from __future__ import annotations

from html import escape

import streamlit as st

from ..config import (
    APP_AUTHOR,
    APP_NAME,
    ART_STYLES,
    CUT_PRESETS,
    DEFAULT_CUT,
    DEFAULT_PAPER,
    EAGER_IMAGES,
    LANGUAGES,
    MAX_MARGIN_MM,
    PAPER_FORMATS,
    PREVIEW_COLUMNS_RANGE,
    PRINTS_PAGE_SIZE,
    CornerStyle,
    OutputKind,
    PdfQuality,
)
from ..decklist import parse_decklist
from ..layout import compute_layout
from ..models import GROUP_ORDER, DeckCard
from ..render import PrintJob, render_jpg, render_pdf
from ..scryfall import ScryfallError, SearchPrefs
from . import components as ui
from .services import cached_download, fetch_deck, fetch_prints
from .state import AppState, app_state, apply_print, deck_signature, find_card
from .theme import BASE_CSS, grid_css

DECK_PLACEHOLDER = """4 Lightning Bolt
1 Sol Ring (CMM) 410
2 Delver of Secrets
1 Fire // Ice
...

Arena, MTGO, Moxfield and Archidekt exports work as they are."""


def html(markup: str) -> None:
    st.markdown(markup, unsafe_allow_html=True)


# =========================================================================== #
# 01 · Decklist
# =========================================================================== #
def search_prefs() -> SearchPrefs:
    return SearchPrefs(
        lang=LANGUAGES[st.session_state.get("opt_lang", "English")],
        art_style=st.session_state.get("opt_style", "Standard"),
        set_code=st.session_state.get("opt_set", "").strip().lower(),
        fancy=st.session_state.get("opt_fancy", False),
    )


def decklist_section(state: AppState) -> None:
    html(ui.step(1, "Decklist", "Paste your list, tune the search, load"))
    left, right = st.columns([3, 2], gap="medium")

    with left, st.container(key="panel_deck"):
        st.text_area(
            "Decklist",
            key="decklist",
            height=268,
            placeholder=DECK_PLACEHOLDER,
            label_visibility="collapsed",
        )

    with right, st.container(key="panel_search"):
        st.selectbox("Language", list(LANGUAGES), key="opt_lang")
        st.selectbox("Frame / art style", list(ART_STYLES), key="opt_style")
        st.text_input("Set code (optional)", key="opt_set", placeholder="e.g. mh2", max_chars=6)
        a, b = st.columns(2)
        a.toggle("Fancy prints", key="opt_fancy", help="Prefer showcase, borderless and extended-art prints.")
        b.toggle("Cut basic lands", key="opt_cut_basics")

    if state.deck is not None and state.loaded_prefs and state.loaded_prefs != search_prefs():
        st.caption("⚠ Search settings changed. Load again to apply them.")

    if st.button("Load cards", type="primary", icon=":material/bolt:", width="stretch"):
        load_deck(state)


def load_deck(state: AppState) -> None:
    text = st.session_state.get("decklist", "")
    entries = parse_decklist(text, cut_basic_lands=st.session_state.get("opt_cut_basics", False))
    if not entries:
        st.error("Paste a decklist first.")
        return

    prefs = search_prefs()
    bar = st.progress(0.0, text="Connecting to Scryfall…")
    try:
        cards, not_found = fetch_deck(tuple(entries), prefs, lambda p, msg: bar.progress(p, text=msg))
    except ScryfallError as exc:
        bar.empty()
        st.error(f"Scryfall could not be reached. Please try again in a moment. ({exc})")
        return
    bar.empty()

    state.deck = list(cards)
    state.not_found = not_found
    state.loaded_prefs = prefs
    state.edit_uid = None
    state.result = None


# =========================================================================== #
# 02 · Preview
# =========================================================================== #
def open_editor(uid: str) -> None:
    state = app_state()
    state.edit_uid = uid
    state.prints_shown = PRINTS_PAGE_SIZE


def close_editor() -> None:
    app_state().edit_uid = None


def preview_section(state: AppState, deck: list[DeckCard]) -> None:
    total = sum(c.count for c in deck)
    html(ui.step(2, "Preview", f"{total} cards · {len(deck)} unique"))

    if state.not_found:
        with st.container(key="panel_missing"):
            st.markdown(f"**{len(state.not_found)} card(s) not found** · check spelling or set code")
            html(ui.chips(state.not_found))

    with st.popover("Grid", icon=":material/grid_view:"):
        state.columns = st.slider(
            "Columns on desktop",
            *PREVIEW_COLUMNS_RANGE,
            value=state.columns,
            help="Phones and tablets automatically use fewer columns.",
        )
    html(grid_css(state.columns))

    groups: dict[str, list[DeckCard]] = {}
    for card in deck:
        groups.setdefault(card.group, []).append(card)

    shown = 0
    for group in GROUP_ORDER:
        cards = groups.get(group)
        if not cards:
            continue
        html(ui.group_heading(group, sum(c.count for c in cards)))
        with st.container(key=f"grid_{group.replace(' ', '_').lower()}"):
            for card in cards:
                with st.container(key=f"tile_{card.uid}"):
                    html(
                        ui.card_tile(
                            card.faces[0],
                            card.display_name,
                            count=card.count,
                            faces=len(card.faces),
                            caption=card.print_label,
                            eager=shown < EAGER_IMAGES,
                        )
                    )
                    st.button(
                        "Change art",
                        key=f"art_{card.uid}",
                        icon=":material/swap_horiz:",
                        width="stretch",
                        on_click=open_editor,
                        args=(card.uid,),
                    )
                shown += 1


# --------------------------------------------------------------------------- #
# Change Art dialog: opens on top of the grid, so the page never scrolls away
# --------------------------------------------------------------------------- #
def set_count(uid: str, key: str) -> None:
    deck = app_state().deck or []
    if card := find_card(deck, uid):
        card.count = int(st.session_state[key])


@st.dialog("Change art", width="large", on_dismiss=close_editor)
def art_dialog(uid: str) -> None:
    state = app_state()
    deck = state.deck or []
    card = find_card(deck, uid)
    if card is None:
        close_editor()
        st.rerun()

    st.markdown(f"### {card.display_name}")
    st.caption(f"Current print: {card.print_label or 'default'} · {card.count} in deck")

    c1, c2, c3 = st.columns([1, 1, 1], vertical_alignment="bottom")
    qty_key = f"qty_{uid}"
    c1.number_input("Copies in deck", 1, 99, value=card.count, key=qty_key, on_change=set_count, args=(uid, qty_key))
    restyle = card.count
    if card.count > 1:
        restyle = c2.number_input(
            "Copies to restyle",
            1,
            card.count,
            value=card.count,
            key=f"restyle_{uid}_{card.count}",
            help="Pick fewer to mix arts, e.g. 2 of 4 in a different print.",
        )
    if c3.button("Remove card", icon=":material/delete:", width="stretch"):
        deck.remove(card)
        close_editor()
        st.rerun()

    try:
        with st.spinner("Loading prints"):
            prints = fetch_prints(card.name, (state.loaded_prefs or SearchPrefs()).lang)
    except ScryfallError:
        st.error("Scryfall could not be reached. Close and try again.")
        return
    if not prints:
        st.info("No other prints found for this card.")
        return

    st.caption(f"{len(prints)} prints · newest first")
    current = card.faces
    with st.container(key=f"pgrid_{uid}"):
        for i, printing in enumerate(prints[: state.prints_shown]):
            with st.container(key=f"ptile_{uid}_{i}"):
                is_current = printing.faces == current
                caption = f"{printing.set_code.upper()} #{printing.collector_number} · {printing.lang.upper()}"
                html(ui.card_tile(printing.faces[0], printing.set_name, caption=caption, eager=i < 8))
                if st.button(
                    "Current" if is_current else "Use",
                    key=f"use_{uid}_{printing.scryfall_id}",
                    type="primary" if is_current else "secondary",
                    disabled=is_current and restyle == card.count,
                    width="stretch",
                ):
                    if apply_print(deck, uid, printing, int(restyle)):
                        close_editor()
                    st.rerun()

    remaining = len(prints) - state.prints_shown
    if remaining > 0 and st.button(f"Show more ({remaining} left)", width="stretch"):
        state.prints_shown += PRINTS_PAGE_SIZE
        st.rerun(scope="fragment")

    if st.button("Done", type="primary", width="stretch"):
        close_editor()
        st.rerun()


# =========================================================================== #
# 03 · Print
# =========================================================================== #
def print_section(state: AppState, deck: list[DeckCard]) -> None:
    html(ui.step(3, "Print", "Printer-safe layout, centred on the sheet"))

    with st.container(key="panel_print"):
        settings, preview = st.columns([3, 2], gap="large")
        with settings:
            paper_label = st.selectbox(
                "Paper", list(PAPER_FORMATS), index=list(PAPER_FORMATS).index(DEFAULT_PAPER), key="opt_paper"
            )
            paper = PAPER_FORMATS[paper_label]
            cut_label = st.radio(
                "Layout",
                list(CUT_PRESETS),
                index=list(CUT_PRESETS).index(DEFAULT_CUT),
                horizontal=True,
                captions=[p.hint for p in CUT_PRESETS.values()],
                key="opt_cut",
            )
            margin = st.slider(
                "Printer-safe border (mm)",
                0.0,
                MAX_MARGIN_MM,
                value=paper.default_margin_mm,
                step=0.5,
                key=f"opt_margin_{paper.label}",
                help="Most printers can't print the outer 3–5 mm of a sheet. Cards stay inside this border.",
            )
            a, b = st.columns(2)
            corners = CornerStyle(
                a.radio("Corners", [c.value for c in CornerStyle], horizontal=True, key="opt_corners")
            )
            cut_marks = b.toggle("Cut marks", value=True, key="opt_marks", help="Crop marks around the grid.")
            quality = PdfQuality.LOSSLESS
            if paper.output is OutputKind.PDF:
                quality = PdfQuality(
                    st.radio(
                        "PDF quality",
                        [q.value for q in PdfQuality],
                        horizontal=True,
                        key="opt_quality",
                        captions=["Original PNGs, large file", "JPEG 92, about 3x smaller"],
                    )
                )

        layout = compute_layout(paper.width_mm, paper.height_mm, margin, CUT_PRESETS[cut_label].gap_mm)
        placements = sum(c.count * len(c.faces) for c in deck)
        with preview:
            html(ui.sheet_preview(layout, placements, paper_label))
            if paper.note:
                html(f'<div class="pfx-note">{escape(paper.note)}</div>')
            if layout.per_page == 0:
                html(
                    '<div class="pfx-note warn">No card fits with this border. '
                    "Lower the border or pick larger paper.</div>"
                )

    signature = deck_signature(deck, layout, corners, cut_marks, quality, paper.output)
    if state.result_signature != signature:
        state.result = None

    kind = "PDF" if paper.output is OutputKind.PDF else "JPG sheets"
    if st.button(
        f"Generate {kind}",
        type="primary",
        icon=":material/print:",
        width="stretch",
        disabled=layout.per_page == 0 or not deck,
    ):
        job = PrintJob(deck, layout, corners, cut_marks, quality)
        renderer = render_pdf if paper.output is OutputKind.PDF else render_jpg
        bar = st.progress(0.0, text="Preparing…")
        state.result = renderer(job, fetch=cached_download, on_progress=lambda p, msg: bar.progress(p, text=msg))
        state.result_signature = signature
        bar.empty()

    result = state.result
    if result and result.data:
        st.success(
            f"{result.placed} cards on {result.pages} {'sheet' if result.pages == 1 else 'sheets'} "
            f"· {result.size_mb:.1f} MB"
        )
        if result.failed:
            st.warning(f"{len(result.failed)} image(s) could not be downloaded and were skipped.")
        st.download_button(
            f"Download {result.filename.rsplit('.', 1)[-1].upper()}",
            data=result.data,
            file_name=result.filename,
            mime=result.mime,
            type="primary",
            icon=":material/download:",
            width="stretch",
        )


# =========================================================================== #
# Page
# =========================================================================== #
def main() -> None:
    st.set_page_config(page_title=f"{APP_NAME} · MTG Proxy Forge", page_icon="⚡", layout="wide")
    html(BASE_CSS)
    state = app_state()

    html(ui.hero())
    decklist_section(state)

    deck = state.deck
    if deck is not None:
        if not deck and not state.not_found:
            st.info("No cards in the deck.")
        preview_section(state, deck)
        if deck:
            print_section(state, deck)
        if state.edit_uid and find_card(deck, state.edit_uid):
            art_dialog(state.edit_uid)

    st.caption(f"{APP_NAME} by {APP_AUTHOR} · Card data and images © Scryfall / Wizards of the Coast. Not affiliated.")
    html(ui.to_top_button())
