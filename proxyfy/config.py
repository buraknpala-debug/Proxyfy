"""Static configuration: card geometry, paper formats, print presets and search options.

All physical sizes in this module are millimetres. Conversion to points or pixels
happens only at the rendering edge (see ``render.py``).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Final

APP_NAME: Final = "Proxyfy"
APP_VERSION: Final = "2.3"
APP_AUTHOR: Final = "Nefpo"

# --------------------------------------------------------------------------- #
# Card geometry (official MTG card size)
# --------------------------------------------------------------------------- #
CARD_W_MM: Final = 63.0
CARD_H_MM: Final = 88.0
CARD_CORNER_RATIO: Final = 0.047  # corner radius relative to card width (~3 mm)

JPG_DPI: Final = 300
JPG_QUALITY: Final = 95  # visually lossless, roughly a third of the size of q=100


class OutputKind(str, Enum):
    PDF = "pdf"
    JPG = "jpg"


@dataclass(frozen=True, slots=True)
class PaperFormat:
    """A printable medium.

    ``default_margin_mm`` is the non-printable border most devices for this medium
    leave blank. Office printers cannot print the outer ~4-5 mm of a sheet;
    photo labs print borderless, so their default is smaller.
    """

    label: str
    width_mm: float
    height_mm: float
    output: OutputKind
    default_margin_mm: float
    note: str = ""


PAPER_FORMATS: Final[dict[str, PaperFormat]] = {
    p.label: p
    for p in (
        PaperFormat("A4", 210, 297, OutputKind.PDF, 5.0),
        PaperFormat("A3", 297, 420, OutputKind.PDF, 5.0),
        PaperFormat("US Letter", 215.9, 279.4, OutputKind.PDF, 5.0),
        PaperFormat("US Legal", 215.9, 355.6, OutputKind.PDF, 5.0),
        PaperFormat("DM Poster (20x30 cm)", 200, 300, OutputKind.PDF, 5.0),
        PaperFormat("DM Foto (15x20 cm)", 150, 200, OutputKind.JPG, 5.0),
        PaperFormat(
            "Kaufland Foto (13x18 cm)",
            127,
            178,
            OutputKind.JPG,
            0.0,
            note="Photo labs print borderless. 2x2 cards only fit with a margin under 0.4 mm.",
        ),
    )
}
DEFAULT_PAPER: Final = "A4"
MAX_MARGIN_MM: Final = 15.0


@dataclass(frozen=True, slots=True)
class CutPreset:
    label: str
    gap_mm: float
    hint: str


CUT_PRESETS: Final[dict[str, CutPreset]] = {
    p.label: p
    for p in (
        CutPreset("Guided Cut", 0.25, "0.25 mm hairline between cards as a cutting guide"),
        CutPreset("Normal", 2.0, "2 mm spacing between cards"),
        CutPreset("Single Cut", 0.0, "Cards touch, one cut per line"),
    )
}
DEFAULT_CUT: Final = "Guided Cut"


class CornerStyle(str, Enum):
    SHARP = "Sharp"
    ROUNDED = "Rounded"


class GuideStyle(str, Enum):
    """How cut guides are printed. Guides are always drawn *under* the cards, so
    they show in the border and in the gaps between cards but never on the art."""

    OFF = "Off"
    MARKS = "Crop marks"
    FULL = "Full lines"


GUIDE_CAPTIONS: Final[dict[GuideStyle, str]] = {
    GuideStyle.OFF: "Clean sheet",
    GuideStyle.MARKS: "Short marks in the border",
    GuideStyle.FULL: "Every cut line runs to the paper edge",
}
GUIDE_WIDTH_RANGE: Final = (0.1, 1.0)  # mm
GUIDE_WIDTH_DEFAULT: Final = 0.25
GUIDE_COLOUR_DEFAULT: Final = "#000000"


class ArtMode(str, Enum):
    """Self-proxy styles for an uploaded image."""

    BORDERLESS = "Borderless"
    FULL_ART = "Full art"
    ART_BOX = "Classic frame"


ART_MODE_CAPTIONS: Final[dict[ArtMode, str]] = {
    ArtMode.BORDERLESS: "Your image edge to edge, card text on glass panels on top",
    ArtMode.FULL_ART: "Only your image, no text",
    ArtMode.ART_BOX: "Keeps the original frame, your image replaces the illustration",
}


class BlendMode(str, Enum):
    """Which edges of the picture fade into the printed frame (classic frame)."""

    OFF = "Off"
    ALL = "All edges"
    SIDES = "Left & right"
    TOP_BOTTOM = "Top & bottom"


BLEND_WIDTH_DEFAULT: Final = 0.06  # fade length as a fraction of the art box width
BLEND_WIDTH_MAX: Final = 0.25

# Illustration area of the modern (M15) card frame as fractions of the card
# image: (left, top, right, bottom). Measured on Scryfall's 745x1040 PNGs.
ART_BOX: Final = (0.078, 0.113, 0.922, 0.557)
# Tokens have a smaller text box, so their illustration reaches further down.
TOKEN_ART_BOTTOM: Final = 0.78
CUSTOM_ZOOM_RANGE: Final = (1.0, 4.0)
CUSTOM_MAX_SOURCE_PX: Final = 2400  # uploads are downscaled to this (plenty for 600 DPI)
CUSTOM_FULL_ART_PX: Final = (1500, 2095)  # ~600 DPI at 63x88 mm
UPLOAD_TYPES: Final = ("png", "jpg", "jpeg", "webp")


class PdfQuality(str, Enum):
    LOSSLESS = "Lossless"
    COMPACT = "Compact"


# --------------------------------------------------------------------------- #
# Scryfall search options
# --------------------------------------------------------------------------- #
LANGUAGES: Final[dict[str, str]] = {
    "English": "en",
    "German": "de",
    "Japanese": "ja",
    "French": "fr",
    "Spanish": "es",
    "Italian": "it",
    "Portuguese": "pt",
}

ART_STYLES: Final[dict[str, str | None]] = {
    "Standard": None,
    "Extended Art": "is:extendedart",
    "Borderless": "is:borderless",
    "Showcase": "is:showcase",
    "Retro": "is:retro",
}
FANCY_QUERY: Final = "(is:showcase OR is:borderless OR is:extendedart OR frame:extendedart)"

BASIC_LANDS: Final = frozenset(
    {"forest", "mountain", "plains", "island", "swamp", "wastes"}
    | {f"snow-covered {b}" for b in ("forest", "mountain", "plains", "island", "swamp")}
)

# Preview grid
PREVIEW_COLUMNS_DEFAULT: Final = 5
PREVIEW_COLUMNS_RANGE: Final = (2, 10)
EAGER_IMAGES: Final = 6  # first N previews load immediately, the rest lazily
PRINTS_PAGE_SIZE: Final = 48  # prints shown per "show more" step in Change Art
