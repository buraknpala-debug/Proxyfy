"""Tests for v2.1: custom card art, cut guides and tokens (offline)."""

from io import BytesIO

import pytest
from PIL import Image

from proxyfy import scryfall
from proxyfy.compose import compose_face
from proxyfy.config import ART_BOX, CARD_H_MM, CARD_W_MM, PAPER_FORMATS, ArtMode, BlendMode, CornerStyle, GuideStyle
from proxyfy.images import crop_to_ratio, normalise_upload, paste_into_art_box
from proxyfy.layout import compute_layout
from proxyfy.models import CardFace, CustomArt, DeckCard, Printing, card_group, token_ids_from_scryfall
from proxyfy.render import CutGuides, PrintJob, placements, render_jpg, render_pdf
from proxyfy.tokens import needed_tokens, set_token_counts
from proxyfy.ui.state import apply_custom

RED = (255, 0, 0)
BLUE = (0, 0, 255)


def _png(colour=(40, 120, 40), size=(745, 1040), transparent_corners=True) -> bytes:
    img = Image.new("RGBA", size, (*colour, 255))
    if transparent_corners:
        img.putpixel((0, 0), (0, 0, 0, 0))
    buf = BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def _jpeg(colour, size=(800, 600), exif_orientation: int | None = None) -> bytes:
    img = Image.new("RGB", size, colour)
    buf = BytesIO()
    if exif_orientation:
        exif = Image.Exif()
        exif[0x0112] = exif_orientation
        img.save(buf, "JPEG", exif=exif)
    else:
        img.save(buf, "JPEG")
    return buf.getvalue()


def _card(name="Bear", count=1, custom=None, **kw) -> DeckCard:
    return DeckCard(name, count, kw.pop("type_line", "Creature"), (CardFace("p", f"u-{name}"),), custom=custom, **kw)


# --------------------------------------------------------------------------- #
# Custom art
# --------------------------------------------------------------------------- #
def test_normalise_upload_rotates_and_rejects_junk():
    upright = Image.open(BytesIO(normalise_upload(_jpeg(BLUE, (800, 600), exif_orientation=6))))
    assert upright.size == (600, 800)  # phone photo turned upright
    huge = Image.open(BytesIO(normalise_upload(_jpeg(BLUE, (5000, 3000)))))
    assert max(huge.size) == 2400
    with pytest.raises(ValueError):
        normalise_upload(b"definitely not an image")


@pytest.mark.parametrize(("pan", "expected_left"), [(-1, 0), (0, 200), (1, 400)])
def test_crop_to_ratio(pan, expected_left):
    # every column's grey value is its x position / 4, so the crop reveals where it started
    img = Image.frombytes("L", (1000, 1), bytes(x // 4 for x in range(1000))).resize((1000, 500), Image.NEAREST)
    crop = crop_to_ratio(img, 1.2, 1.0, pan, 0)
    assert crop.size == (600, 500)
    assert crop.getpixel((0, 0)) == expected_left // 4
    assert crop_to_ratio(img, 1.2, 2.0, 0, 0).size == (300, 250)


@pytest.mark.parametrize("blend", [BlendMode.OFF, BlendMode.ALL])
def test_classic_frame_keeps_frame_and_corners(blend):
    base = Image.open(BytesIO(_png((40, 120, 40)))).convert("RGBA")
    custom = CustomArt(normalise_upload(_jpeg(BLUE)), ArtMode.ART_BOX, blend=blend)
    out = paste_into_art_box(custom, base)
    left, top, right, bottom = ART_BOX
    w, h = out.size
    assert out.getpixel((w // 2, round((top + bottom) / 2 * h)))[:3] == pytest.approx(BLUE, abs=6)
    assert out.getpixel((w // 2, round(0.9 * h)))[:3] == (40, 120, 40)  # text box untouched
    assert out.getpixel((0, 0))[3] == 0  # rounded corner stays transparent
    corner = out.getpixel((round(left * w) + 1, round(top * h) + 1))[:3]
    if blend is not BlendMode.OFF:  # soft corner: the old art still shows through
        assert corner == pytest.approx((40, 120, 40), abs=20)
    else:
        assert corner == pytest.approx(BLUE, abs=6)


def test_full_art_fills_card_and_needs_no_download():
    custom = CustomArt(normalise_upload(_jpeg(BLUE)), ArtMode.FULL_ART)
    out = compose_face(CardFace("p", "u"), None, custom)
    assert abs(out.size[0] / out.size[1] - CARD_W_MM / CARD_H_MM) < 0.002
    deck = [_card("A", 2, custom), _card("B")]
    plan = placements(deck)
    assert [p.url for p in plan] == [None, None, "u-B"]
    fetched: list[str] = []

    def fetch(url: str) -> bytes:
        fetched.append(url)
        return _png()

    layout = compute_layout(210, 297, 5, 0.25)
    result = render_pdf(PrintJob(deck, layout, CornerStyle.ROUNDED), fetch=fetch)
    assert result.placed == 3 and fetched == ["u-B"]
    assert result.data.count(b"/Subtype /Image") == 2  # custom art embedded once for both copies


def test_custom_art_only_on_front_face():
    card = DeckCard("Delver", 1, "Creature", (CardFace("p1", "f1"), CardFace("p2", "f2")))
    card.custom = CustomArt(b"img", ArtMode.ART_BOX)
    plan = placements([card])
    assert plan[0].custom is not None and plan[1].custom is None and plan[1].url == "f2"


def test_apply_custom_split_and_merge():
    custom = CustomArt(b"img", ArtMode.FULL_ART)
    deck = [_card("Bolt", 4)]
    assert apply_custom(deck, deck[0].uid, custom, 1) is False
    assert [(c.count, c.custom) for c in deck] == [(3, None), (1, custom)]
    assert apply_custom(deck, deck[0].uid, custom, 3) is True  # merges into the custom twin
    assert [(c.count, c.custom) for c in deck] == [(4, custom)]
    assert apply_custom(deck, deck[0].uid, None, 4) is True and deck[0].custom is None


# --------------------------------------------------------------------------- #
# Cut guides
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("paper", list(PAPER_FORMATS.values()), ids=lambda p: p.label)
@pytest.mark.parametrize("gap", [0.0, 0.25, 2.0])
def test_edge_markers_stay_in_border(paper, gap):
    layout = compute_layout(paper.width_mm, paper.height_mm, paper.default_margin_mm, gap)
    gx0, gy0 = layout.origin_x, layout.origin_y
    gx1, gy1 = gx0 + layout.grid_w, gy0 + layout.grid_h
    m = layout.margin
    for poly in layout.edge_markers():
        for x, y in poly:
            assert m - 1e-6 <= x <= layout.paper_w - m + 1e-6
            assert m - 1e-6 <= y <= layout.paper_h - m + 1e-6
            assert not (gx0 < x < gx1 and gy0 < y < gy1)  # never on a card


def test_guide_lines_reach_paper_edge():
    layout = compute_layout(210, 297, 5, 0.25)
    lines = list(layout.guide_lines())
    xs, ys = layout.cut_lines()
    assert len(lines) == len(xs) + len(ys)
    assert all((y1, y2) == (0, layout.paper_h) for x1, y1, x2, y2 in lines if x1 == x2)


def test_full_lines_show_in_border_but_not_on_cards():
    paper = PAPER_FORMATS["DM Foto (15x20 cm)"]
    layout = compute_layout(paper.width_mm, paper.height_mm, paper.default_margin_mm, 0.0)
    deck = [_card(f"C{i}") for i in range(layout.per_page)]
    guides = CutGuides(GuideStyle.FULL, edge_markers=False, colour="#ff0000", width_mm=0.5)
    result = render_jpg(PrintJob(deck, layout, CornerStyle.SHARP, guides), fetch=lambda url: _png())
    sheet = Image.open(BytesIO(result.data)).convert("RGB")
    px = lambda mm_: round(mm_ / 25.4 * 300)  # noqa: E731
    xs, ys = layout.cut_lines()
    inner_y = ys[1]  # boundary between the first two rows: covered by cards
    border_x = px(layout.origin_x / 2)  # in the left border
    assert sheet.getpixel((border_x, px(inner_y)))[0] > 200 and sheet.getpixel((border_x, px(inner_y)))[1] < 60
    on_card = sheet.getpixel((px(layout.origin_x + CARD_W_MM / 2), px(inner_y)))
    assert on_card[0] < 100  # card art, not a red line


def test_guides_off_draws_nothing():
    layout = compute_layout(210, 297, 5, 2.0)
    result = render_jpg(
        PrintJob([_card()], layout, CornerStyle.SHARP, CutGuides(GuideStyle.OFF, colour="#ff0000")),
        fetch=lambda url: _png(),
    )
    sheet = Image.open(BytesIO(result.data)).convert("RGB")
    assert sheet.getpixel((5, 5)) == (255, 255, 255)
    assert all(sheet.getpixel((x, 1200))[1] > 200 for x in range(0, 40))


# --------------------------------------------------------------------------- #
# Tokens
# --------------------------------------------------------------------------- #
def _token(tid: str, name: str, oracle: str) -> Printing:
    return Printing(
        tid, name, "t", "Tokens", "1", "en", f"Token Creature — {name}", (CardFace("tp", f"tu-{tid}"),), oracle
    )


def test_token_ids_from_scryfall():
    data = {
        "id": "self",
        "all_parts": [
            {"id": "self", "component": "combo_piece"},
            {"id": "t1", "component": "token"},
            {"id": "m1", "component": "meld_part"},
        ],
    }
    assert token_ids_from_scryfall(data) == ("t1",)
    assert card_group("Token Creature — Goblin") == "Tokens" and card_group("Emblem — Jace") == "Tokens"


def test_needed_tokens_dedupes_prints_and_counts_deck():
    tokens = {
        "g1": _token("g1", "Goblin", "o-goblin"),
        "g2": _token("g2", "Goblin", "o-goblin"),
        "t1": _token("t1", "Treasure", "o-treasure"),
    }
    deck = [
        _card("Krenko", token_ids=("g1",)),
        _card("Goblin Rally", token_ids=("g2", "t1")),
        DeckCard("Treasure", 3, "Token Artifact — Treasure", (CardFace("x", "y"),), oracle_id="o-treasure"),
    ]
    needs = needed_tokens(deck, lambda ids: [tokens[i] for i in ids])
    assert [(n.token.name, n.made_by, n.in_deck) for n in needs] == [
        ("Goblin", ("Krenko", "Goblin Rally"), 0),
        ("Treasure", ("Goblin Rally",), 3),
    ]


def test_set_token_counts():
    goblin = _token("g1", "Goblin", "o-goblin")
    needs = needed_tokens([_card("Krenko", token_ids=("g1",))], lambda ids: [goblin])
    deck = [_card("Krenko", token_ids=("g1",))]
    set_token_counts(deck, [(needs[0], 5)])
    assert [(c.name, c.count, c.group) for c in deck][-1] == ("Goblin", 5, "Tokens")
    deck.append(DeckCard.from_printing(goblin, 2))  # e.g. a second art
    set_token_counts(deck, [(needs[0], 4)])
    assert [c.count for c in deck if c.is_token] == [4]
    set_token_counts(deck, [(needs[0], 0)])
    assert not any(c.is_token for c in deck)


def test_fetch_by_ids_batches(monkeypatch):
    calls: list[int] = []

    def fake_post(url, payload):
        calls.append(len(payload["identifiers"]))
        return {"data": [{"id": i["id"]} for i in payload["identifiers"]]}

    monkeypatch.setattr(scryfall, "_post_json", fake_post)
    cards = scryfall.fetch_by_ids([f"id{i}" for i in range(160)] + ["id0"])
    assert calls == [75, 75, 10] and len(cards) == 160
