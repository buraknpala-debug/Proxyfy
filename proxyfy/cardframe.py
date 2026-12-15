"""Card frames drawn from card data instead of taken from a scan.

* :func:`render_borderless` turns any picture into a borderless card: the picture
  runs edge to edge, name, cost, type line, rules text and stats sit on frosted
  glass panels on top. It works for every card type because nothing depends on
  where a printed frame puts its boxes.
* :func:`draw_name_plate` puts a proxy name (and the real name in brackets below
  it) over the title bar of an existing card image.

Every size is given in pixels for a card 1500 px wide and scaled to the actual
image, so the same layout serves the 488 px preview and the ~600 DPI print.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .models import CardFace, FaceText

ASSETS = Path(__file__).parent / "assets"
DESIGN_W = 1500
SUPERSAMPLE = 4  # shapes are drawn 4x and scaled down for clean anti-aliased edges

Colour = tuple[int, int, int]
Box = tuple[float, float, float, float]

TEXT = (244, 241, 232)
TEXT_SHADOW = (0, 0, 0, 150)
GLASS_TINT = (10, 10, 14, 172)
GLYPH_INK = (21, 21, 21)

# Mana pip colours as printed on cards.
PIP_COLOURS: dict[str, Colour] = {
    "W": (248, 231, 185),
    "U": (170, 224, 250),
    "B": (203, 194, 191),
    "R": (249, 170, 143),
    "G": (155, 211, 174),
}
PIP_GENERIC: Colour = (204, 194, 192)

# Rim colour of the glass panels, by the card's colours.
ACCENTS: dict[str, Colour] = {
    "W": (236, 224, 182),
    "U": (92, 160, 226),
    "B": (150, 138, 150),
    "R": (226, 96, 62),
    "G": (78, 168, 104),
    "multi": (222, 184, 86),
    "colourless": (176, 176, 184),
    "land": (186, 156, 112),
}

SYMBOL_RE = re.compile(r"\{([^}]+)\}")
TOKEN_RE = re.compile(r"\{[^}]+\}|\s+|[^\s{]+")
# "+1:", "−2:", "0:" (planeswalkers) and "I, II —" (sagas) are printed in bold.
BOLD_PREFIX_RE = re.compile(r"^(?:[+−-]?[0-9X]+:|(?:[IVX]+, )*[IVX]+ —)")


class Font(str, Enum):
    TITLE = "Cinzel-Bold.ttf"
    BODY = "CrimsonPro-Regular.ttf"
    ITALIC = "CrimsonPro-Italic.ttf"
    BOLD = "CrimsonPro-SemiBold.ttf"
    MANA = "Mana.ttf"


@lru_cache(maxsize=128)
def font(face: Font, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(ASSETS / "fonts" / face.value), max(1, size))


@lru_cache(maxsize=1)
def _glyphs() -> dict[str, str]:
    return json.loads((ASSETS / "mana_glyphs.json").read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# Mana symbols
# --------------------------------------------------------------------------- #
def parse_symbols(cost: str) -> list[str]:
    """``"{2}{W/U}{R}"`` -> ``["2", "W/U", "R"]``."""
    return SYMBOL_RE.findall(cost)


def _pip_parts(symbol: str) -> tuple[list[Colour], list[str]]:
    """Background colours and glyph keys of one symbol (hybrid = two of each)."""
    sym = symbol.upper()
    parts = sym.split("/")
    if len(parts) == 2 and parts[1] == "P":  # Phyrexian
        return [PIP_COLOURS.get(parts[0], PIP_GENERIC)], ["p"]
    if len(parts) == 2:  # hybrid, incl. {2/W} and {C/W}
        return [PIP_COLOURS.get(p, PIP_GENERIC) for p in parts], [p.lower() for p in parts]
    return [PIP_COLOURS.get(sym, PIP_GENERIC)], [sym.lower()]


def _glyph(key: str) -> tuple[str, Font]:
    glyphs = _glyphs()
    return (glyphs[key], Font.MANA) if key in glyphs else (key.upper(), Font.TITLE)


def pip(symbol: str, diameter: int, shadow: bool = True) -> Image.Image:
    """One mana symbol as an RGBA image (``diameter`` px square)."""
    k = SUPERSAMPLE
    size = diameter * k
    tile = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(tile)
    inset = round(size * 0.05)
    circle = (inset, inset, size - inset - 1, size - inset - 1)
    if shadow:
        off = round(size * 0.05)
        draw.ellipse((circle[0], circle[1] + off, circle[2], circle[3] + off), fill=(0, 0, 0, 140))
    colours, keys = _pip_parts(symbol)
    draw.ellipse(circle, fill=colours[0])
    if len(colours) == 2:  # diagonal split: first colour top-left, second bottom-right
        draw.pieslice(circle, -45, 135, fill=colours[1])

    # one glyph centred, or two small ones in the halves of a hybrid symbol
    spots = [(0.5, 0.5, 0.64)] if len(keys) == 1 else [(0.34, 0.34, 0.42), (0.66, 0.66, 0.42)]
    for key, (cx, cy, scale) in zip(keys, spots, strict=False):
        char, face = _glyph(key)
        f = font(face, round(size * scale * (1 if face is Font.MANA else 0.8)))
        draw.text((size * cx, size * cy), char, font=f, fill=GLYPH_INK, anchor="mm")
    return tile.resize((diameter, diameter), Image.Resampling.LANCZOS)


def _paste_pips(card: Image.Image, symbols: Sequence[str], right: float, cy: float, d: int, gap: float) -> float:
    """Right-aligned row of pips. Returns the x where the row starts."""
    x = right
    for symbol in reversed(symbols):
        x -= d
        card.alpha_composite(pip(symbol, d), (round(x), round(cy - d / 2)))
        x -= gap
    return x + gap


# --------------------------------------------------------------------------- #
# Glass panels and single-line labels
# --------------------------------------------------------------------------- #
def accent_for(text: FaceText) -> Colour:
    colours = {c for c in "WUBRG" if any(c in s.upper().split("/") for s in parse_symbols(text.mana_cost))}
    if len(colours) > 1:
        return ACCENTS["multi"]
    if colours:
        return ACCENTS[colours.pop()]
    return ACCENTS["land" if "land" in text.type_line.lower() else "colourless"]


def _rounded_mask(size: tuple[int, int], radius: float) -> Image.Image:
    k = SUPERSAMPLE
    big = Image.new("L", (size[0] * k, size[1] * k), 0)
    ImageDraw.Draw(big).rounded_rectangle((0, 0, big.width - 1, big.height - 1), radius=radius * k, fill=255)
    return big.resize(size, Image.Resampling.LANCZOS)


def glass(card: Image.Image, box: Box, radius: float, accent: Colour, scale: float) -> None:
    """Frosted dark panel with a thin coloured rim, drawn in place."""
    x0, y0, x1, y1 = (round(v) for v in box)
    if x1 - x0 < 2 or y1 - y0 < 2:
        return
    region = card.crop((x0, y0, x1, y1)).filter(ImageFilter.GaussianBlur(max(2, 16 * scale)))
    region = Image.alpha_composite(region, Image.new("RGBA", region.size, GLASS_TINT))
    card.paste(region, (x0, y0), _rounded_mask(region.size, radius))

    k = SUPERSAMPLE
    rim = Image.new("RGBA", (region.width * k, region.height * k), (0, 0, 0, 0))
    ImageDraw.Draw(rim).rounded_rectangle(
        (0, 0, rim.width - 1, rim.height - 1),
        radius=radius * k,
        outline=(*accent, 215),
        width=max(k, round(3 * scale * k)),
    )
    card.alpha_composite(rim.resize(region.size, Image.Resampling.LANCZOS), (x0, y0))


def fit_font(
    text: str, face: Font, max_width: float, largest: int, smallest: int
) -> tuple[str, ImageFont.FreeTypeFont]:
    """Largest font size at which ``text`` fits, or the smallest size with an
    ellipsis when even that is too wide. Text never overflows its panel."""
    for size in range(largest, smallest - 1, -1):
        f = font(face, size)
        if f.getlength(text) <= max_width:
            return text, f
    f = font(face, smallest)
    while text and f.getlength(text + "…") > max_width:
        text = text[:-1]
    return text.rstrip() + "…", f


def _label(card: Image.Image, xy: tuple[float, float], text: str, f: ImageFont.FreeTypeFont, scale: float) -> None:
    """Text with a soft drop shadow, anchored left-middle."""
    draw = ImageDraw.Draw(card)
    off = max(1, round(2 * scale))
    draw.text((xy[0] + off, xy[1] + off), text, font=f, fill=TEXT_SHADOW, anchor="lm")
    draw.text(xy, text, font=f, fill=TEXT, anchor="lm")


# --------------------------------------------------------------------------- #
# Title and proxy name
# --------------------------------------------------------------------------- #
@dataclass(frozen=True, slots=True)
class Naming:
    """What the title shows. With a proxy name, the real name goes below it."""

    real_name: str
    proxy_name: str = ""

    @property
    def title(self) -> str:
        return self.proxy_name or self.real_name


def title_plate(card: Image.Image, box: Box, naming: Naming, cost: str, accent: Colour) -> float:
    """Glass title bar with name and mana cost; with a proxy name, a second small
    panel below it holds the real name in brackets. Returns the lowest y used."""
    scale = card.width / DESIGN_W
    x0, y0, x1, y1 = box
    h = y1 - y0
    glass(card, box, h * 0.3, accent, scale)
    pad = 30 * scale
    d = round(h * 0.56)
    symbols = parse_symbols(cost)
    cost_x = _paste_pips(card, symbols, x1 - pad, (y0 + y1) / 2, d, 6 * scale) if symbols else x1 - pad
    room = cost_x - (x0 + pad) - (18 * scale if symbols else 0)
    text, f = fit_font(naming.title, Font.TITLE, room, round(h * 0.52), round(h * 0.3))
    _label(card, (x0 + pad, (y0 + y1) / 2 + h * 0.03), text, f, scale)
    if not naming.proxy_name:
        return y1

    sub_h = h * 0.54
    sub_y0 = y1 + 10 * scale
    sub_pad = 24 * scale
    max_w = (x1 - x0) - 48 * scale
    text, f = fit_font(
        f"({naming.real_name})", Font.ITALIC, max_w - 2 * sub_pad, round(sub_h * 0.7), round(sub_h * 0.45)
    )
    sub_x0 = x0 + 24 * scale
    sub_box = (sub_x0, sub_y0, sub_x0 + f.getlength(text) + 2 * sub_pad, sub_y0 + sub_h)
    glass(card, sub_box, sub_h * 0.3, accent, scale)
    _label(card, (sub_x0 + sub_pad, sub_y0 + sub_h / 2), text, f, scale)
    return sub_box[3]


# Where the printed title bar sits on Scryfall images, by frame, as fractions.
_TITLE_BARS: dict[str, Box] = {
    "1993": (0.072, 0.046, 0.928, 0.104),
    "1997": (0.072, 0.046, 0.928, 0.104),
    "2003": (0.058, 0.040, 0.942, 0.101),
    "2015": (0.058, 0.040, 0.942, 0.101),
    "future": (0.058, 0.040, 0.942, 0.101),
}
_SIDEWAYS_BANNER: Box = (0.06, 0.012, 0.94, 0.056)  # in the border of sideways cards


def title_bar_box(face: CardFace, size: tuple[int, int]) -> Box:
    w, h = size
    left, top, right, bottom = (
        _SIDEWAYS_BANNER if face.is_sideways else _TITLE_BARS.get(face.frame, _TITLE_BARS["2015"])
    )
    return left * w, top * h, right * w, bottom * h


def draw_name_plate(card: Image.Image, face: CardFace, naming: Naming) -> Image.Image:
    """Cover the printed title bar of a card image with the proxy name (RGBA)."""
    out = card.convert("RGBA")
    text = face.texts[0] if face.texts else FaceText(naming.real_name)
    title_plate(
        out, title_bar_box(face, out.size), naming, "" if face.is_sideways else text.mana_cost, accent_for(text)
    )
    return out


# --------------------------------------------------------------------------- #
# Rules text
# --------------------------------------------------------------------------- #
class Style(Enum):
    REGULAR = Font.BODY
    ITALIC = Font.ITALIC
    BOLD = Font.BOLD


@dataclass(frozen=True, slots=True)
class Piece:
    text: str
    style: Style = Style.REGULAR
    symbol: bool = False
    space: bool = False


Paragraph = list[Piece]  # an empty paragraph is drawn as a thin rule between card halves


def paragraphs(text: str, heading: FaceText | None = None) -> list[Paragraph]:
    """Rules text as styled pieces: reminder text in italics, loyalty and chapter
    prefixes in bold, ``{X}`` as mana symbols. ``heading`` adds the name, cost
    and type line of a second card half (split, adventure, flip)."""
    out: list[Paragraph] = []
    if heading is not None:
        line = _words(heading.name, Style.BOLD)
        if symbols := parse_symbols(heading.mana_cost):
            line += [Piece(" ", space=True), *(Piece(s, symbol=True) for s in symbols)]
        if heading.type_line:
            line += [Piece(" ", space=True), *_words(f"— {heading.type_line}", Style.ITALIC)]
        out.append(line)
    depth = 0
    for raw in text.split("\n"):
        if not raw.strip():
            continue
        line: Paragraph = []
        bold = BOLD_PREFIX_RE.match(raw)
        bold_end = bold.end() if bold else 0
        pos = 0
        for match in TOKEN_RE.finditer(raw):
            token = match.group()
            pos = match.end()
            if token.isspace():
                line.append(Piece(" ", space=True))
            elif token.startswith("{"):
                line.append(Piece(token[1:-1], symbol=True))
            else:
                italic = depth > 0 or "(" in token
                depth = max(0, depth + token.count("(") - token.count(")"))
                style = Style.BOLD if pos <= bold_end else Style.ITALIC if italic else Style.REGULAR
                line.append(Piece(token, style))
        out.append(line)
    return out


def _words(text: str, style: Style) -> Paragraph:
    """Plain words in one style, with breakable spaces between them."""
    out: Paragraph = []
    for word in text.split():
        if out:
            out.append(Piece(" ", space=True))
        out.append(Piece(word, style))
    return out


def _units(paragraph: Paragraph) -> list[list[Piece]]:
    """Unbreakable runs between spaces, so "{T}:" never splits across lines."""
    units: list[list[Piece]] = [[]]
    for piece in paragraph:
        if piece.space:
            units.append([])
        else:
            units[-1].append(piece)
    return [u for u in units if u]


def _width(piece: Piece, size: int) -> float:
    return size * 0.86 if piece.symbol else font(piece.style.value, size).getlength(piece.text)


Line = list[list[Piece]]  # units of one printed line


@dataclass(frozen=True, slots=True)
class TextBlock:
    """Wrapped rules text. Each line carries the space above it; a ``None``
    line is the divider between two card halves."""

    size: int
    lines: list[tuple[float, Line | None]]
    height: float

    @property
    def line_height(self) -> float:
        return self.size * 1.14


def layout_text(paras: list[Paragraph], width: float, size: int) -> TextBlock:
    space = font(Font.BODY, size).getlength(" ")
    line_h, para_gap = size * 1.14, size * 0.42
    lines: list[tuple[float, Line | None]] = []
    height = 0.0
    for n, para in enumerate(paras):
        gap = para_gap if n else 0.0
        if not para:  # divider
            lines.append((gap, None))
            height += gap
            continue
        current: Line = []
        used = 0.0
        for unit in _units(para):
            w = sum(_width(p, size) for p in unit)
            if current and used + space + w > width:
                lines.append((gap, current))
                height += gap + line_h
                gap, current, used = 0.0, [], 0.0
            used += (space if current else 0) + w
            current.append(unit)
        lines.append((gap, current))
        height += gap + line_h
    return TextBlock(size, lines, height)


def fit_text(paras: list[Paragraph], width: float, max_height: float, largest: int, smallest: int) -> TextBlock:
    """Largest text size that fits the box (rules text shrinks like on long cards)."""
    block = layout_text(paras, width, smallest)
    for size in range(largest, smallest - 1, -1):
        block = layout_text(paras, width, size)
        if block.height <= max_height:
            return block
    return block


def draw_text(card: Image.Image, block: TextBlock, x: float, y: float, width: float, accent: Colour) -> None:
    draw = ImageDraw.Draw(card)
    size = block.size
    d = round(size * 0.78)
    space = font(Font.BODY, size).getlength(" ")
    for gap, line in block.lines:
        y += gap
        if line is None:
            draw.line((x, y, x + width, y), fill=(*accent, 160), width=max(1, round(size * 0.05)))
            continue
        cx = x
        mid = y + block.line_height / 2
        for i, unit in enumerate(line):
            if i:
                cx += space
            for piece in unit:
                if piece.symbol:
                    card.alpha_composite(
                        pip(piece.text, d, shadow=False), (round(cx + size * 0.04), round(mid - d / 2))
                    )
                else:
                    f = font(piece.style.value, size)
                    draw.text((cx, mid + size * 0.05), piece.text, font=f, fill=TEXT, anchor="lm")
                cx += _width(piece, size)
        y += block.line_height


# --------------------------------------------------------------------------- #
# Borderless card
# --------------------------------------------------------------------------- #
def _sections(texts: Sequence[FaceText], all_headed: bool) -> list[Paragraph]:
    """Rules text of every half; extra halves (and with ``all_headed`` the first
    one too) get a heading with their name, cost and type."""
    paras: list[Paragraph] = []
    for n, text in enumerate(texts):
        if n:
            paras.append([])  # divider
        paras += paragraphs(text.oracle_text, heading=text if (n or all_headed) else None)
    return paras


def render_borderless(
    art: Image.Image,
    face: CardFace,
    naming: Naming,
    *,
    with_text: bool = True,
    footer: str = "",
) -> Image.Image:
    """Lay the card's text over ``art`` (already cropped to card ratio).

    Split cards show both names in the title and every half with its own
    heading; adventure and flip cards show the second half below a divider.
    ``with_text=False`` keeps only the title (used by the full-art style when a
    proxy name is set)."""
    card = art.convert("RGBA")
    w, h = card.size
    s = w / DESIGN_W
    texts = face.texts or (FaceText(naming.real_name),)
    main = texts[0]
    split = face.layout == "split" and len(texts) > 1
    accent = accent_for(FaceText("", " ".join(t.mana_cost for t in texts), main.type_line))
    side = 58 * s

    cost = "" if split else main.mana_cost
    title_plate(card, (side, 58 * s, w - side, 58 * s + 118 * s), naming, cost, accent)
    if not with_text:
        return card

    bottom = h - 72 * s
    stats = main.stats
    stats_h = 108 * s
    paras = _sections(texts, all_headed=split)
    pad = 36 * s
    text_w = w - 2 * side - 2 * pad
    lift = stats_h * 0.5 if stats else 0.0  # room so the stats box doesn't cover the last line

    if paras:
        block = fit_text(paras, text_w, 0.36 * h - 2 * pad - lift, round(64 * s), round(30 * s))
        box_h = max(block.height + 2 * pad + lift, 150 * s)
        text_box = (side, bottom - box_h, w - side, bottom)
        glass(card, text_box, 26 * s, accent, s)
        draw_text(card, block, side + pad, text_box[1] + pad, text_w, accent)
        type_bottom = text_box[1] - 14 * s
    else:
        type_bottom = bottom - (stats_h * 0.75 if stats else 0)

    type_h = 92 * s
    type_box = (side, type_bottom - type_h, w - side, type_bottom)
    glass(card, type_box, type_h * 0.3, accent, s)
    type_line = " // ".join(dict.fromkeys(t.type_line for t in texts)) if split else main.type_line
    text, f = fit_font(type_line, Font.TITLE, type_box[2] - type_box[0] - 60 * s, round(44 * s), round(26 * s))
    _label(card, (side + 30 * s, type_bottom - type_h / 2 + 2 * s), text, f, s)

    if stats:
        stats_font = font(Font.TITLE, round(60 * s))
        stats_w = max(190 * s, stats_font.getlength(stats) + 70 * s)
        x1, y1 = w - 40 * s, h - 40 * s
        box = (x1 - stats_w, y1 - stats_h, x1, y1)
        glass(card, box, 26 * s, accent, s)
        draw = ImageDraw.Draw(card)
        draw.text(
            ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2 + 3 * s), stats, font=stats_font, fill=TEXT, anchor="mm"
        )

    if footer:
        f = font(Font.BODY, round(26 * s))
        ImageDraw.Draw(card).text((side + 8 * s, h - 46 * s), footer, font=f, fill=(*TEXT, 200), anchor="lm")
    return card
