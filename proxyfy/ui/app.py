"""Streamlit page: 01 Decklist → 02 Preview → 03 Print."""

from __future__ import annotations

from html import escape

import streamlit as st
from streamlit.runtime.uploaded_file_manager import UploadedFile

from ..cardframe import Naming
from ..config import (
    APP_AUTHOR,
    APP_NAME,
    APP_VERSION,
    ART_BOX,
    ART_MODE_CAPTIONS,
    ART_STYLES,
    CARD_H_MM,
    CARD_W_MM,
    CUT_PRESETS,
    DEFAULT_CUT,
    DEFAULT_PAPER,
    EAGER_IMAGES,
    GUIDE_CAPTIONS,
    GUIDE_COLOUR_DEFAULT,
    GUIDE_WIDTH_DEFAULT,
    GUIDE_WIDTH_RANGE,
    LANGUAGES,
    MAX_MARGIN_MM,
    PAPER_FORMATS,
    PREVIEW_COLUMNS_RANGE,
    PRINTS_PAGE_SIZE,
    TOKEN_ART_BOTTOM,
    UPLOAD_TYPES,
    ArtMode,
    CornerStyle,
    GuideStyle,
    OutputKind,
    PdfQuality,
)
from ..decklist import parse_decklist
from ..images import normalise_upload
from ..layout import compute_layout
from ..models import GROUP_ORDER, CustomArt, DeckCard, same_print
from ..render import CutGuides, PrintJob, render_jpg, render_pdf
from ..scryfall import ScryfallError, SearchPrefs
from ..tokens import needed_tokens, set_token_counts
from . import components as ui
from .cropper import Crop, crop_editor
from .services import (
    DIALOG_SIZE,
    auto_crop,
    cached_download,
    card_preview,
    data_uri,
    fetch_deck,
    fetch_prints,
    fetch_tokens,
    live_layers,
    preview_key,
    source_preview,
    tile_preview,
)
from .state import (
    LAST_DECKLIST,
    PROXY_NAME_MAX,
    AppState,
    app_state,
    apply_custom,
    apply_print,
    deck_signature,
    find_card,
    set_proxy_name,
)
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
    st.session_state[LAST_DECKLIST] = text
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
    state.tokens_open = False
    state.prints_shown = PRINTS_PAGE_SIZE


def close_editor() -> None:
    state = app_state()
    state.edit_uid = None
    state.uploads.clear()


def open_tokens() -> None:
    state = app_state()
    state.tokens_open = True
    state.edit_uid = None


def close_tokens() -> None:
    app_state().tokens_open = False


def preview_section(state: AppState, deck: list[DeckCard]) -> None:
    total = sum(c.count for c in deck)
    html(ui.step(2, "Preview", f"{total} cards · {len(deck)} unique"))

    if state.not_found:
        with st.container(key="panel_missing"):
            st.markdown(f"**{len(state.not_found)} card(s) not found** · check spelling or set code")
            html(ui.chips(state.not_found))

    grid_col, tokens_col, _ = st.columns([1, 1, 3], gap="small")
    with grid_col, st.popover("Grid", icon=":material/grid_view:", width="stretch"):
        state.columns = st.slider(
            "Columns on desktop",
            *PREVIEW_COLUMNS_RANGE,
            value=state.columns,
            help="Phones and tablets automatically use fewer columns.",
        )
    if any(c.token_ids for c in deck):
        tokens_col.button(
            "Add tokens",
            icon=":material/add_circle:",
            width="stretch",
            on_click=open_tokens,
            help="Add the tokens your cards create, in the numbers you want.",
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
                            src=tile_preview(card),
                            badge="Custom" if card.custom else "Renamed" if card.proxy_name else "",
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
def rename_card(uid: str, key: str) -> None:
    set_proxy_name(app_state().deck or [], uid, st.session_state[key])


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

    name_key = f"pname_{uid}"
    st.text_input(
        "Proxy name",
        value=card.proxy_name,
        key=name_key,
        max_chars=PROXY_NAME_MAX,
        placeholder=card.name,
        help="Printed as the card title, with the real name in brackets below it. Leave empty to keep the real name.",
        on_change=rename_card,
        args=(uid, name_key),
    )

    prints_tab, custom_tab = st.tabs(["Scryfall prints", "Custom image"])
    with prints_tab:
        prints_panel(state, deck, card, int(restyle))
    with custom_tab:
        custom_panel(state, deck, card, int(restyle))

    if st.button("Done", type="primary", width="stretch"):
        close_editor()
        st.rerun()


def prints_panel(state: AppState, deck: list[DeckCard], card: DeckCard, restyle: int) -> None:
    """Pick another Scryfall print."""
    try:
        with st.spinner("Loading prints"):
            lang = (state.loaded_prefs or SearchPrefs()).lang
            prints = fetch_prints(card.name, lang, card.oracle_id if card.is_token else "")
    except ScryfallError:
        st.error("Scryfall could not be reached. Close and try again.")
        return
    if not prints:
        st.info("No other prints found for this card.")
        return

    st.caption(f"{len(prints)} prints · newest first")
    current = card.faces
    with st.container(key=f"pgrid_{card.uid}"):
        for i, printing in enumerate(prints[: state.prints_shown]):
            with st.container(key=f"ptile_{card.uid}_{i}"):
                is_current = same_print(printing.faces, current)
                caption = f"{printing.set_code.upper()} #{printing.collector_number} · {printing.lang.upper()}"
                html(ui.card_tile(printing.faces[0], printing.set_name, caption=caption, eager=i < 8))
                if st.button(
                    "Current" if is_current else "Use",
                    key=f"use_{card.uid}_{printing.scryfall_id}",
                    type="primary" if is_current else "secondary",
                    disabled=is_current and restyle == card.count,
                    width="stretch",
                ):
                    if apply_print(deck, card.uid, printing, restyle):
                        close_editor()
                    st.rerun()

    remaining = len(prints) - state.prints_shown
    if remaining > 0 and st.button(f"Show more ({remaining} left)", width="stretch"):
        state.prints_shown += PRINTS_PAGE_SIZE
        st.rerun(scope="fragment")


def uploaded_image(state: AppState, uid: str, upload: UploadedFile | None) -> bytes | None:
    """Normalised bytes of the uploaded file, converted once per file."""
    if upload is None:
        return None
    cached = state.uploads.get(uid)
    if cached and cached[0] == upload.file_id:
        return cached[1]
    try:
        image = normalise_upload(upload.getvalue())
    except ValueError:
        st.error("This file isn't a readable image. Try a PNG or JPG.")
        return None
    state.uploads[uid] = (upload.file_id, image)
    return image


def default_art_box(is_token: bool) -> tuple[float, float, float, float]:
    left, top, right, bottom = ART_BOX
    return left, top, right, TOKEN_ART_BOTTOM if is_token else bottom


FULL_CARD = (0.0, 0.0, 1.0, 1.0)


def committed_crop(key: str, fallback: Crop) -> Crop:
    """The crop the editor reported last (before it is drawn in this run)."""
    value = st.session_state.get(key)
    try:
        return Crop.from_state(value["crop"], fallback) if value is not None else fallback
    except (KeyError, TypeError):
        return fallback


def custom_panel(state: AppState, deck: list[DeckCard], card: DeckCard, restyle: int) -> None:
    """Self-proxy: upload an image, pick a style, drag and zoom it into place."""
    uid = card.uid
    upload = st.file_uploader(
        "Upload your image",
        type=list(UPLOAD_TYPES),
        key=f"upload_{uid}",
        help="PNG, JPG or WebP. Phone photos are turned upright automatically.",
    )
    image = uploaded_image(state, uid, upload) or (card.custom.image if card.custom else None)
    if image is None:
        st.caption(
            "Make your own proxy: your picture as a borderless card with the card text on top, "
            "as a pure full-art card, or inside the original frame."
        )
        return

    face = card.faces[0]
    modes = [m for m in ArtMode if m is not ArtMode.ART_BOX or face.supports_classic_frame]
    preferred = card.custom.mode if card.custom else state.custom_mode
    mode = ArtMode(
        st.radio(
            "Proxy style",
            [m.value for m in modes],
            index=modes.index(preferred) if preferred in modes else 0,
            captions=[ART_MODE_CAPTIONS[m] for m in modes],
            horizontal=True,
            key=f"cmode_{uid}",
        )
    )
    if not face.supports_classic_frame:
        st.caption("This frame places its art differently, so Classic frame is off. Borderless works for every card.")
    blend = True
    box = FULL_CARD
    if mode is ArtMode.ART_BOX:
        box = art_box_controls(uid, card)
        blend = st.toggle(
            "Blend edges",
            value=card.custom.blend if card.custom else True,
            key=f"cblend_{uid}",
            help="Softens the picture's edges and corners so it melts into the frame.",
        )

    probe = CustomArt(image, mode)
    previous = card.custom if card.custom and card.custom.digest == probe.digest and card.custom.mode is mode else None
    ratio = (box[2] - box[0]) * CARD_W_MM / ((box[3] - box[1]) * CARD_H_MM)
    auto = auto_crop(probe.digest, image, round(ratio, 3))
    start = Crop(previous.zoom, previous.pan_x, previous.pan_y) if previous else auto

    naming = Naming(card.name, card.proxy_name) if card.proxy_name else None
    art_box = box if mode is ArtMode.ART_BOX else None
    editor_key = f"crop_{uid}_{probe.digest}_{mode.name}_{'_'.join(f'{v:.3f}' for v in box)}"
    crop = committed_crop(editor_key, start)
    draft = CustomArt(image, mode, crop.zoom, crop.pan_x, crop.pan_y, art_box, blend)
    result = card_preview(preview_key(face, draft, naming), face, draft, naming, DIALOG_SIZE)
    layer_key = f"{face.print_url}|{mode.name}|{card.proxy_name}|{art_box}"
    crop = crop_editor(
        key=editor_key,
        image=source_preview(probe.digest, image),
        layer=live_layers(layer_key, face, mode, naming, art_box),
        box=box,
        start=start,
        auto=auto,
        result=data_uri(result),
        result_for=crop.key,
    )
    draft = CustomArt(image, mode, crop.zoom, crop.pan_x, crop.pan_y, art_box, blend)

    apply_col, remove_col = st.columns(2)
    copies = "copy" if restyle == 1 else "copies"
    if apply_col.button(f"Apply to {restyle} {copies}", type="primary", icon=":material/check:", width="stretch"):
        state.custom_mode = mode
        if apply_custom(deck, uid, draft, restyle):
            close_editor()
        st.rerun()
    if card.custom and remove_col.button("Remove custom image", icon=":material/undo:", width="stretch"):
        apply_custom(deck, uid, None, restyle)
        close_editor()
        st.rerun()


def art_box_controls(uid: str, card: DeckCard) -> tuple[float, float, float, float]:
    """Optional fine-tuning of where the illustration sits on the frame."""
    current = card.custom.box if card.custom and card.custom.box else None
    box = current or default_art_box(card.is_token)
    with st.expander("Fine-tune art box"):
        st.caption("For showcase, retro or token frames whose illustration sits a little elsewhere.")
        top, bottom = st.slider(
            "Top and bottom edge (% of card height)",
            0.0,
            100.0,
            value=(round(box[1] * 100, 1), round(box[3] * 100, 1)),
            step=0.5,
            key=f"cbox_{uid}",
        )
        side = st.slider(
            "Side inset (% of card width)", 0.0, 20.0, value=round(box[0] * 100, 1), step=0.5, key=f"cside_{uid}"
        )
    bottom = min(100.0, max(bottom, top + 5))  # keep a usable area even if both handles meet
    return side / 100, top / 100, 1 - side / 100, bottom / 100


# --------------------------------------------------------------------------- #
# Tokens dialog
# --------------------------------------------------------------------------- #
def set_all_tokens(keys: list[str], source: str) -> None:
    for key in keys:
        st.session_state[key] = st.session_state[source]


@st.dialog("Add tokens", width="large", on_dismiss=close_tokens)
def token_dialog() -> None:
    state = app_state()
    deck = state.deck or []
    try:
        with st.spinner("Looking up tokens"):
            needs = needed_tokens(deck, fetch_tokens)
    except ScryfallError:
        st.error("Scryfall could not be reached. Close and try again.")
        return
    if not needs:
        st.info("No card in this deck creates tokens.")
        return

    st.caption(f"{len(needs)} different tokens · set how many you want, 0 leaves one out")
    keys = [f"tok_{n.key}" for n in needs]
    quick, apply_all = st.columns([2, 3], vertical_alignment="bottom")
    quick.number_input("Copies of each", 0, 30, value=1, key="tok_all")
    apply_all.button("Set all", width="stretch", on_click=set_all_tokens, args=(keys, "tok_all"))

    with st.container(key="pgrid_tokens"):
        for i, (need, key) in enumerate(zip(needs, keys, strict=True)):
            with st.container(key=f"ptile_tok_{i}"):
                caption = f"In deck: {need.in_deck}" if need.in_deck else need.token.set_code.upper()
                html(ui.card_tile(need.token.faces[0], need.token.name, caption=caption, eager=i < 8))
                html(f'<div class="pfx-made-by">from {escape(", ".join(need.made_by))}</div>')
                st.number_input("Copies", 0, 99, value=need.in_deck or 1, key=key, label_visibility="collapsed")

    if st.button("Add all needed tokens", type="primary", icon=":material/add_circle:", width="stretch"):
        set_token_counts(deck, [(n, int(st.session_state[k])) for n, k in zip(needs, keys, strict=True)])
        close_tokens()
        st.rerun()


# =========================================================================== #
# 03 · Print
# =========================================================================== #
def cut_guide_controls() -> CutGuides:
    """Cut guide options. Lines never print over the art: they are drawn under
    the cards and show in the border and between cards."""
    styles = list(GuideStyle)
    style = GuideStyle(
        st.radio(
            "Cut guides",
            [g.value for g in styles],
            index=styles.index(GuideStyle.FULL),
            horizontal=True,
            captions=[GUIDE_CAPTIONS[g] for g in styles],
            key="opt_guides",
        )
    )
    if style is GuideStyle.OFF:
        return CutGuides(style=style)
    colour_col, width_col, marker_col = st.columns([1, 2, 2], vertical_alignment="bottom")
    colour = colour_col.color_picker("Colour", GUIDE_COLOUR_DEFAULT, key="opt_guide_colour")
    width = width_col.slider(
        "Line width (mm)", *GUIDE_WIDTH_RANGE, value=GUIDE_WIDTH_DEFAULT, step=0.05, key="opt_guide_width"
    )
    markers = marker_col.toggle(
        "Edge markers",
        value=True,
        key="opt_guide_markers",
        help="Small arrows at the sheet border that point at every cut, so you find each line at a glance.",
    )
    return CutGuides(style=style, edge_markers=markers, colour=colour, width_mm=width)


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
            corners = CornerStyle(
                st.radio("Corners", [c.value for c in CornerStyle], horizontal=True, key="opt_corners")
            )
            guides = cut_guide_controls()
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
            html(ui.sheet_preview(layout, placements, paper_label, guides))
            if paper.note:
                html(f'<div class="pfx-note">{escape(paper.note)}</div>')
            if layout.per_page == 0:
                html(
                    '<div class="pfx-note warn">No card fits with this border. '
                    "Lower the border or pick larger paper.</div>"
                )

    signature = deck_signature(deck, layout, corners, guides, quality, paper.output)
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
        job = PrintJob(deck, layout, corners, guides, quality)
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
    st.set_page_config(page_title=f"{APP_NAME} {APP_VERSION} · MTG Proxy Forge", page_icon="⚡", layout="wide")
    html(BASE_CSS)
    state = app_state()

    html(ui.hero())
    decklist_section(state)
    if previous := st.session_state.pop("upgraded_from", None):
        # the running session outlived an update: its cards came from the old code
        st.toast(f"Proxyfy updated from {previous} to {APP_VERSION}.", icon="⚡")
        if st.session_state.get("decklist", "").strip():
            load_deck(state)

    deck = state.deck
    if deck is not None:
        if not deck and not state.not_found:
            st.info("No cards in the deck.")
        preview_section(state, deck)
        if deck:
            print_section(state, deck)
        if state.edit_uid and find_card(deck, state.edit_uid):
            art_dialog(state.edit_uid)
        elif state.tokens_open:
            token_dialog()

    st.caption(
        f"{APP_NAME} {APP_VERSION} by {APP_AUTHOR} · "
        "Card data and images © Scryfall / Wizards of the Coast. Not affiliated."
    )
    html(ui.to_top_button())
