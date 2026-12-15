"""Domain models shared by the parser, the Scryfall client, the renderers and the UI."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field, fields, replace
from typing import Any

from .config import BLEND_WIDTH_DEFAULT, ArtMode, BlendMode

# Display order of card groups in the preview (lands last, like a real decklist).
GROUP_ORDER: tuple[str, ...] = (
    "Creatures",
    "Planeswalkers",
    "Battles",
    "Artifacts",
    "Enchantments",
    "Instants",
    "Sorceries",
    "Others",
    "Lands",
    "Basic Lands",
    "Tokens",
)


SIDEWAYS_LAYOUTS = frozenset({"split", "battle", "planar"})
CLASSIC_FRAME_LAYOUTS = frozenset(
    {"normal", "token", "adventure", "modal_dfc", "transform", "double_faced_token", "mutate"}
)


def same_print(a: Sequence[CardFace], b: Sequence[CardFace]) -> bool:
    """Whether two face tuples show the same print. Compares image URLs only, so
    it stays correct for objects created by an older version of the app."""
    return [f.print_url for f in a] == [f.print_url for f in b]


def card_group(type_line: str) -> str:
    """Map a Scryfall type line to its preview group. Single source of truth for
    both sorting and grouping."""
    main = type_line.split("—")[0].split("//")[0].lower()
    if "token" in main or "emblem" in main:
        return "Tokens"
    if "basic" in main and "land" in main:
        return "Basic Lands"
    if "land" in main:
        return "Lands"
    for keyword, group in (
        ("creature", "Creatures"),
        ("planeswalker", "Planeswalkers"),
        ("battle", "Battles"),
        ("artifact", "Artifacts"),
        ("enchantment", "Enchantments"),
        ("instant", "Instants"),
        ("sorcery", "Sorceries"),
    ):
        if keyword in main:
            return group
    return "Others"


@dataclass(frozen=True, slots=True)
class DeckEntry:
    """One parsed decklist line (after merging duplicates)."""

    name: str
    count: int
    set_code: str = ""
    collector_number: str = ""

    @property
    def key(self) -> str:
        return f"{self.name.lower()}|{self.set_code}|{self.collector_number}"


@dataclass(frozen=True, slots=True)
class FaceText:
    """The printed text of one card face, used to draw proxy frames."""

    name: str
    mana_cost: str = ""
    type_line: str = ""
    oracle_text: str = ""
    power: str = ""
    toughness: str = ""
    loyalty: str = ""
    defense: str = ""

    @property
    def stats(self) -> str:
        """Bottom-right value: power/toughness, loyalty or defense."""
        if self.power or self.toughness:
            return f"{self.power}/{self.toughness}"
        return self.loyalty or self.defense

    @classmethod
    def from_scryfall(cls, data: dict[str, Any]) -> FaceText:
        return cls(**{f.name: str(data.get(f.name) or "") for f in fields(cls)})


@dataclass(frozen=True, slots=True)
class CardFace:
    """One printable face. ``preview_url`` is a small JPG for the browser,
    ``print_url`` the full-resolution PNG used for output.

    ``texts`` holds every text block printed on this image: one for normal
    cards, two for split, adventure and flip cards (which share one image).
    ``layout`` and ``frame`` are Scryfall's values (e.g. "split", "2015")."""

    preview_url: str
    print_url: str
    texts: tuple[FaceText, ...] = ()
    layout: str = "normal"
    frame: str = "2015"

    @property
    def supports_classic_frame(self) -> bool:
        """Whether the illustration sits in the standard art box, so an upload
        can replace it inside the printed frame. Planeswalkers, sagas, split
        cards, battles and similar frames place their art elsewhere."""
        type_line = self.texts[0].type_line.lower() if self.texts else ""
        return self.layout in CLASSIC_FRAME_LAYOUTS and "planeswalker" not in type_line

    @property
    def title(self) -> str:
        """The card's name as printed: both halves for split cards."""
        if not self.texts:
            return ""
        if self.layout == "split":
            return " // ".join(t.name for t in self.texts)
        return self.texts[0].name

    @property
    def is_sideways(self) -> bool:
        """Printed rotated on the portrait image, so its title isn't at the top."""
        return self.layout in SIDEWAYS_LAYOUTS


@dataclass(frozen=True, slots=True)
class CustomArt:
    """A user-uploaded image placed on a card (front face only).

    ``image`` is the normalised upload (EXIF-rotated, RGB, downscaled JPEG).
    ``zoom`` >= 1 crops tighter; ``pan_x``/``pan_y`` in -1..1 move the crop
    window left/right and up/down inside the picture."""

    image: bytes = field(repr=False, compare=False)
    mode: ArtMode = ArtMode.BORDERLESS
    zoom: float = 1.0
    pan_x: float = 0.0
    pan_y: float = 0.0
    box: tuple[float, float, float, float] | None = None  # art area (l, t, r, b) as card fractions
    blend: BlendMode = BlendMode.ALL  # classic frame: which edges fade into the printed frame
    blend_width: float = BLEND_WIDTH_DEFAULT  # fade length, fraction of the art box width
    text_colour: str = ""  # "#rrggbb"; empty = automatic (borderless and full art)
    frame_colour: str = ""
    digest: str = field(init=False, default="")

    def __post_init__(self) -> None:
        object.__setattr__(self, "digest", hashlib.sha1(self.image).hexdigest()[:16])

    @property
    def key(self) -> str:
        """Identifies the rendered result: same key, same pixels."""
        box = ",".join(f"{v:.3f}" for v in self.box) if self.box else "-"
        crop = f"{self.zoom:.3f}|{self.pan_x:.3f}|{self.pan_y:.3f}"
        look = f"{self.blend.name}:{self.blend_width:.3f}|{self.text_colour}|{self.frame_colour}"
        return f"{self.digest}|{self.mode.name}|{crop}|{box}|{look}"

    @property
    def needs_frame(self) -> bool:
        """Whether the original card image is needed (classic frame only)."""
        return self.mode is ArtMode.ART_BOX


@dataclass(slots=True)
class DeckCard:
    """A card in the working deck, with the print the user chose."""

    name: str
    count: int
    type_line: str
    faces: tuple[CardFace, ...]
    set_code: str = ""
    collector_number: str = ""
    uid: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    custom: CustomArt | None = None
    proxy_name: str = ""  # own title; the real name is printed below it in brackets
    oracle_id: str = ""
    token_ids: tuple[str, ...] = ()  # Scryfall ids of the tokens this card can create

    @classmethod
    def from_printing(cls, printing: Printing, count: int) -> DeckCard:
        return cls(
            name=printing.name,
            count=count,
            type_line=printing.type_line,
            faces=printing.faces,
            set_code=printing.set_code,
            collector_number=printing.collector_number,
            oracle_id=printing.oracle_id,
        )

    @property
    def group(self) -> str:
        return card_group(self.type_line)

    @property
    def is_token(self) -> bool:
        return self.group == "Tokens"

    @property
    def display_name(self) -> str:
        return self.name.split(" // ")[0]

    @property
    def print_label(self) -> str:
        return f"{self.set_code.upper()} #{self.collector_number}" if self.set_code else ""

    def with_print(self, printing: Printing, count: int | None = None) -> DeckCard:
        """Copy of this card showing another print (new uid, custom image kept)."""
        return replace(
            self,
            faces=printing.faces,
            set_code=printing.set_code,
            collector_number=printing.collector_number,
            count=self.count if count is None else count,
            uid=uuid.uuid4().hex[:10],
        )


@dataclass(frozen=True, slots=True)
class Printing:
    """One Scryfall print of a card (used by the Change Art dialog)."""

    scryfall_id: str
    name: str
    set_code: str
    set_name: str
    collector_number: str
    lang: str
    type_line: str
    faces: tuple[CardFace, ...]
    oracle_id: str = ""

    @classmethod
    def from_scryfall(cls, data: dict[str, Any]) -> Printing | None:
        faces = faces_from_scryfall(data)
        if not faces:
            return None
        return cls(
            scryfall_id=str(data.get("id", "")),
            name=str(data.get("name", "")),
            set_code=str(data.get("set", "")).lower(),
            set_name=str(data.get("set_name", "")),
            collector_number=str(data.get("collector_number", "")),
            lang=str(data.get("lang", "en")),
            type_line=str(data.get("type_line", "")),
            faces=faces,
            oracle_id=oracle_id_of(data),
        )


def oracle_id_of(data: dict[str, Any]) -> str:
    """Reversible cards keep their oracle id on the faces, not the card."""
    if oid := data.get("oracle_id"):
        return str(oid)
    faces = data.get("card_faces") or [{}]
    return str(faces[0].get("oracle_id", ""))


def token_ids_from_scryfall(data: dict[str, Any]) -> tuple[str, ...]:
    """Ids of the tokens (and emblems) a card can create, from ``all_parts``."""
    own = data.get("id")
    return tuple(
        str(part["id"])
        for part in data.get("all_parts", [])
        if part.get("component") == "token" and part.get("id") and part.get("id") != own
    )


def faces_from_scryfall(data: dict[str, Any]) -> tuple[CardFace, ...]:
    """Extract printable faces. Single-image cards (incl. split/adventure) have
    top-level ``image_uris``; transform/MDFC cards have one per face."""

    layout = str(data.get("layout") or "normal")
    frame = str(data.get("frame") or "2015")

    def face(uris: dict[str, str] | None, texts: tuple[FaceText, ...]) -> CardFace | None:
        if not uris:
            return None
        print_url = uris.get("png") or uris.get("large") or uris.get("normal")
        preview_url = uris.get("normal") or uris.get("large") or print_url
        if not (print_url and preview_url):
            return None
        return CardFace(preview_url, print_url, texts, layout, frame)

    card_faces = data.get("card_faces") or []
    if data.get("image_uris"):
        texts = tuple(FaceText.from_scryfall(f) for f in card_faces) or (FaceText.from_scryfall(data),)
        single = face(data["image_uris"], texts)
        return (single,) if single else ()
    faces = (face(f.get("image_uris"), (FaceText.from_scryfall(f),)) for f in card_faces)
    return tuple(f for f in faces if f)
