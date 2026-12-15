"""Fast offline tests for parsing, layout and rendering (no network)."""

from io import BytesIO

import pytest
from PIL import Image, ImageDraw

from proxyfy.config import CARD_H_MM, CARD_W_MM, PAPER_FORMATS, CornerStyle, PdfQuality
from proxyfy.decklist import parse_decklist
from proxyfy.layout import compute_layout
from proxyfy.models import CardFace, DeckCard, card_group
from proxyfy.render import CutGuides, PrintJob, render_jpg, render_pdf
from proxyfy.scryfall import SearchPrefs, build_cascade


def test_parse_formats_and_merge():
    text = """Deck
4 Lightning Bolt
1x Sol Ring (CMM) 410 *F*
SB: 2 Pyroblast
Creatures (12)
1 Arcane Signet (cmm) 900 [Ramp]
2 Lightning Bolt
1 Fire / Ice
// comment
Sideboard
3 Forest
"""
    entries = {e.name: e for e in parse_decklist(text)}
    assert entries["Lightning Bolt"].count == 6
    assert (entries["Sol Ring"].set_code, entries["Sol Ring"].collector_number) == ("cmm", "410")
    assert entries["Arcane Signet"].collector_number == "900"
    assert "Fire // Ice" in entries and "Pyroblast" in entries
    assert "Forest" not in {e.name for e in parse_decklist(text, cut_basic_lands=True)}


@pytest.mark.parametrize("paper", list(PAPER_FORMATS.values()), ids=lambda p: p.label)
@pytest.mark.parametrize("gap", [0.0, 0.25, 2.0])
def test_grid_stays_inside_printable_area(paper, gap):
    layout = compute_layout(paper.width_mm, paper.height_mm, paper.default_margin_mm, gap)
    assert layout.per_page >= 1
    m = layout.margin
    for i in range(layout.per_page):
        s = layout.slot(i)
        assert s.x >= m - 1e-6 and s.y >= m - 1e-6
        assert s.x + CARD_W_MM <= layout.paper_w - m + 1e-6
        assert s.y + CARD_H_MM <= layout.paper_h - m + 1e-6
    # centred
    assert abs(layout.origin_x - (layout.paper_w - layout.origin_x - layout.grid_w)) < 1e-6
    for x1, y1, x2, y2 in layout.cut_marks():
        for x, y in ((x1, y1), (x2, y2)):
            assert m - 1e-6 <= x <= layout.paper_w - m + 1e-6
            assert m - 1e-6 <= y <= layout.paper_h - m + 1e-6


def test_a4_and_a3():
    a4 = compute_layout(210, 297, 5, 0.25)
    assert (a4.cols, a4.rows, a4.landscape) == (3, 3, False)
    a3 = compute_layout(297, 420, 5, 0.25)
    assert a3.per_page == 18  # landscape beats the old 4x4 portrait grid


def test_cascade_order():
    steps = build_cascade(SearchPrefs(lang="de", art_style="Borderless", set_code="mh2", fancy=True))
    assert steps[0].startswith("is:borderless") and steps[-1] == ""
    assert len(steps) == len(set(steps))


def test_card_group():
    assert card_group("Basic Land — Island") == "Basic Lands"
    assert card_group("Artifact Creature — Golem") == "Creatures"
    assert card_group("Legendary Planeswalker — Jace") == "Planeswalkers"


def _fake_png(url: str) -> bytes:
    img = Image.new("RGBA", (745, 1040), (0, 0, 0, 0))
    shade = (int(url[1:]) * 27) % 255  # clearly distinct content per URL
    ImageDraw.Draw(img).rounded_rectangle((0, 0, 744, 1039), radius=35, fill=(shade, 10, 10, 255))
    buf = BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def _deck(n: int) -> list[DeckCard]:
    return [DeckCard(f"C{i}", 2, "Instant", (CardFace(f"p{i}", f"u{i}"),)) for i in range(n)]


@pytest.mark.parametrize("quality", list(PdfQuality))
def test_pdf_pages_and_dedupe(quality):
    layout = compute_layout(210, 297, 5, 0.25)
    result = render_pdf(PrintJob(_deck(9), layout, CornerStyle.ROUNDED, CutGuides(), quality), fetch=_fake_png)
    assert result.pages == 2 and result.placed == 18  # no trailing blank page
    assert result.data.count(b"/Subtype /Image") == 9  # each image embedded once


def test_jpg_sheet_size():
    paper = PAPER_FORMATS["DM Foto (15x20 cm)"]
    layout = compute_layout(paper.width_mm, paper.height_mm, paper.default_margin_mm, 0.25)
    result = render_jpg(PrintJob(_deck(2), layout, CornerStyle.SHARP, CutGuides()), fetch=_fake_png)
    assert result.pages == 1 and result.mime == "image/jpeg"
    assert Image.open(BytesIO(result.data)).size == (1772, 2362)  # 150x200 mm at 300 DPI
