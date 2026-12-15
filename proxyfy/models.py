"""Domain models shared by the parser, the Scryfall client, the renderers and the UI."""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass, field, replace
from typing import Any

from .config import ArtMode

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
class CardFace:
    """One printable face. ``preview_url`` is a small JPG for the browser,
    ``print_url`` the full-resolution PNG used for output."""

    preview_url: str
    print_url: str


@dataclass(frozen=True, slots=True)
class CustomArt:
    """A user-uploaded image placed on a card (front face only).

    ``image`` is the normalised upload (EXIF-rotated, RGB, downscaled JPEG).
    ``zoom`` >= 1 crops tighter; ``pan_x``/``pan_y`` in -1..1 move the crop
    window left/right and up/down inside the picture."""

    image: bytes = field(repr=False, compare=False)
    mode: ArtMode = ArtMode.ART_BOX
    zoom: float = 1.0
    pan_x: float = 0.0
    pan_y: float = 0.0
    box: tuple[float, float, float, float] | None = None  # art area (l, t, r, b) as card fractions
    digest: str = field(init=False, default="")

    def __post_init__(self) -> None:
        object.__setattr__(self, "digest", hashlib.sha1(self.image).hexdigest()[:16])

    @property
    def key(self) -> str:
        """Identifies the rendered result: same key, same pixels."""
        box = ",".join(f"{v:.3f}" for v in self.box) if self.box else "-"
        return f"{self.digest}|{self.mode.name}|{self.zoom:.3f}|{self.pan_x:.3f}|{self.pan_y:.3f}|{box}"

    @property
    def needs_frame(self) -> bool:
        return self.mode is not ArtMode.FULL_ART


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

    def face(uris: dict[str, str] | None) -> CardFace | None:
        if not uris:
            return None
        print_url = uris.get("png") or uris.get("large") or uris.get("normal")
        preview_url = uris.get("normal") or uris.get("large") or print_url
        return CardFace(preview_url, print_url) if print_url and preview_url else None

    if data.get("image_uris"):
        single = face(data["image_uris"])
        return (single,) if single else ()
    faces = (face(f.get("image_uris")) for f in data.get("card_faces", []))
    return tuple(f for f in faces if f)
