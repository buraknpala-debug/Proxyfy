"""Tests for v2.2: drawn borderless frames, proxy names, crop helpers (offline)."""

from io import BytesIO

import pytest
from PIL import Image

from proxyfy.cardframe import (
    Font,
    Naming,
    Piece,
    Style,
    accent_for,
    draw_name_plate,
    fit_font,
    fit_text,
    paragraphs,
    parse_symbols,
    pip,
    render_borderless,
    title_bar_box,
)
from proxyfy.compose import compose_face
from proxyfy.config import ArtMode, CornerStyle
from proxyfy.images import normalise_upload, suggest_crop
from proxyfy.layout import compute_layout
from proxyfy.models import CardFace, CustomArt, DeckCard, FaceText, Printing, faces_from_scryfall, same_print
from proxyfy.render import PrintJob, placements, render_pdf
from proxyfy.ui.cropper import Crop
from proxyfy.ui.state import apply_print, set_proxy_name

BOLT = FaceText("Lightning Bolt", "{R}", "Instant", "Lightning Bolt deals 3 damage to any target.")


def _upload(size=(900, 600), colour=(30, 60, 200)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", size, colour).save(buf, "JPEG")
    return normalise_upload(buf.getvalue())


def _face(*texts: FaceText, layout: str = "normal") -> CardFace:
    return CardFace("p", "u", texts or (BOLT,), layout)


# --------------------------------------------------------------------------- #
# Scryfall data
# --------------------------------------------------------------------------- #
def test_faces_keep_text_for_every_layout():
    split = {
        "layout": "split",
        "image_uris": {"png": "x.png", "normal": "x.jpg"},
        "card_faces": [{"name": "Fire", "mana_cost": "{1}{R}"}, {"name": "Ice", "mana_cost": "{1}{U}"}],
    }
    (face,) = faces_from_scryfall(split)
    assert [t.name for t in face.texts] == ["Fire", "Ice"] and face.title == "Fire // Ice"
    assert face.is_sideways and not face.supports_classic_frame

    mdfc = {
        "layout": "modal_dfc",
        "card_faces": [
            {"name": "Valki", "power": "2", "toughness": "1", "image_uris": {"png": "a"}},
            {"name": "Tibalt", "loyalty": "5", "image_uris": {"png": "b"}},
        ],
    }
    front, back = faces_from_scryfall(mdfc)
    assert (front.texts[0].stats, back.texts[0].stats) == ("2/1", "5")
    assert front.supports_classic_frame


def test_classic_frame_only_where_the_art_box_is_standard():
    assert _face().supports_classic_frame
    assert not _face(FaceText("Jace", type_line="Legendary Planeswalker — Jace")).supports_classic_frame
    assert not _face(layout="saga").supports_classic_frame
    assert not _face(layout="battle").supports_classic_frame


# --------------------------------------------------------------------------- #
# Drawing
# --------------------------------------------------------------------------- #
def test_symbols_and_accents():
    assert parse_symbols("{2}{W/U}{R/P}") == ["2", "W/U", "R/P"]
    assert accent_for(FaceText("x", "{R}{W}")) != accent_for(FaceText("x", "{R}"))
    for symbol in ("W", "2", "W/U", "R/P", "T", "X", "C", "16"):
        img = pip(symbol, 40)
        assert img.size == (40, 40) and img.getchannel("A").getextrema()[1] == 255


def test_rules_text_styles():
    paras = paragraphs("+1: Draw a card. (Reminder.)\n{T}: Add {C}.")
    first, second = paras
    assert first[0] == Piece("+1:", Style.BOLD)
    assert first[-1].style is Style.ITALIC and first[-1].text == "(Reminder.)"
    assert [p.text for p in second if p.symbol] == ["T", "C"]
    saga = paragraphs("I, II — Draw a card.")[0]
    assert [p.text for p in saga if p.style is Style.BOLD] == ["I,", "II", "—"]


def test_long_text_shrinks_and_names_never_overflow():
    long = paragraphs(" ".join(["word"] * 400))
    block = fit_text(long, 1000, 600, 64, 30)
    assert block.size == 30  # gave up at the smallest size instead of overflowing silently
    short = fit_text(paragraphs("Short."), 1000, 600, 64, 30)
    assert short.size == 64
    text, f = fit_font("An extremely long proxy name that never fits " * 3, Font.TITLE, 400, 60, 30)
    assert text.endswith("…") and f.getlength(text) <= 400


@pytest.mark.parametrize("layout", ["normal", "split", "adventure", "saga", "battle", "token"])
def test_borderless_renders_every_layout(layout):
    texts = (
        (BOLT, FaceText("Ice", "{1}{U}", "Instant", "Draw a card.")) if layout in ("split", "adventure") else (BOLT,)
    )
    art = Image.new("RGB", (750, 1047), (200, 40, 40))
    out = render_borderless(art, _face(*texts, layout=layout), Naming("Lightning Bolt"))
    assert out.size == art.size and out.mode == "RGBA"
    # the art still fills the card edge to edge; panels sit on top of it
    assert out.getpixel((375, 500))[:3] == (200, 40, 40)
    assert out.getpixel((375, 1000))[:3] != (200, 40, 40)


def test_proxy_name_plate_covers_title_bar():
    scan = Image.new("RGBA", (745, 1040), (230, 225, 210, 255))
    face = _face()
    out = draw_name_plate(scan, face, Naming("Lightning Bolt", "Blitz"))
    x0, y0, x1, y1 = title_bar_box(face, scan.size)
    mid = out.getpixel((round((x0 + x1) / 2), round((y0 + y1) / 2)))
    assert sum(mid[:3]) < 300  # dark glass over the light bar
    below = out.getpixel((100, round(y1 + 20)))
    assert below[:3] != (230, 225, 210)  # the "(real name)" panel
    sideways = title_bar_box(_face(layout="battle"), scan.size)
    assert sideways[3] < y1  # on sideways cards the banner stays in the border


# --------------------------------------------------------------------------- #
# Composition and printing
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("mode", list(ArtMode))
def test_compose_every_style(mode):
    custom = CustomArt(_upload(), mode)
    scan = Image.new("RGBA", (745, 1040), (40, 120, 40, 255))
    base = scan if mode is ArtMode.ART_BOX else None
    out = compose_face(_face(), base, custom, Naming("Lightning Bolt", "Blitz"), (745, 1040))
    assert out.size == (745, 1040)


def test_classic_frame_without_scan_is_an_error():
    with pytest.raises(ValueError):
        compose_face(_face(), None, CustomArt(_upload(), ArtMode.ART_BOX))


def test_proxy_name_only_on_front_face_and_part_of_the_key():
    card = DeckCard("Delver", 2, "Creature", (_face(), CardFace("p2", "u2")), proxy_name="Blue Bird")
    plan = placements([card])
    assert [p.naming is not None for p in plan] == [True, False, True, False]
    assert plan[0].key != CardFace("p", "u").print_url and plan[0].url == "u"

    def fetch(url: str) -> bytes:
        buf = BytesIO()
        Image.new("RGBA", (745, 1040), (40, 120, 40, 255)).save(buf, "PNG")
        return buf.getvalue()

    result = render_pdf(PrintJob([card], compute_layout(210, 297, 5, 0.25), CornerStyle.SHARP), fetch=fetch)
    assert result.placed == 4 and result.data.count(b"/Subtype /Image") == 2


def test_set_proxy_name_and_merge_rules():
    deck = [DeckCard("Bolt", 2, "Instant", (_face(),))]
    set_proxy_name(deck, deck[0].uid, "  Blitz   der  Rache ")
    assert deck[0].proxy_name == "Blitz der Rache"
    set_proxy_name(deck, deck[0].uid, "bolt")  # same as the real name: no proxy name
    assert deck[0].proxy_name == ""
    set_proxy_name(deck, deck[0].uid, "x" * 80)
    assert len(deck[0].proxy_name) == 40
    # a renamed card never merges with an unnamed one of the same print
    deck.append(DeckCard("Bolt", 1, "Instant", (CardFace("q", "v"),)))
    apply_print(deck, deck[1].uid, Printing("id", "Bolt", "s", "S", "1", "en", "Instant", deck[0].faces), 1)
    assert len(deck) == 2


# --------------------------------------------------------------------------- #
# Crop helpers
# --------------------------------------------------------------------------- #
def test_suggest_crop_finds_the_subject():
    img = Image.new("RGB", (1200, 600), (20, 20, 20))
    for x in range(900, 1150, 12):  # busy detail on the right
        img.paste((240, 240, 240), (x, 100, x + 5, 500))
    buf = BytesIO()
    img.save(buf, "JPEG")
    pan_x, pan_y = suggest_crop(normalise_upload(buf.getvalue()), 63 / 88)
    assert pan_x > 0.5 and pan_y == 0.0


def test_crop_state_is_validated():
    fallback = Crop(1.5, 0.1, 0.2)
    assert Crop.from_state({"zoom": 9, "pan_x": -3, "pan_y": "0.5"}, fallback) == Crop(4.0, -1.0, 0.5)
    assert Crop.from_state({"zoom": "x"}, fallback) is fallback
    assert Crop.from_state(None, fallback) is fallback
    assert Crop(1, 0, 0).key == "1.000|0.000|0.000"


def test_same_print_works_with_objects_from_an_older_version():
    class OldFace:  # v2.1 CardFace: no texts, layout or frame
        def __init__(self, url: str) -> None:
            self.print_url = url

    assert same_print([OldFace("u")], [CardFace("p", "u", (BOLT,))])
    assert not same_print([OldFace("u")], [CardFace("p", "v")])
