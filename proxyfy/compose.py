"""Final pixels of one card face: Scryfall image, custom art and proxy name combined."""

from __future__ import annotations

from PIL import Image

from .cardframe import FrameColours, Naming, draw_name_plate, render_borderless
from .config import CUSTOM_FULL_ART_PX, ArtMode
from .images import fit_art, paste_into_art_box
from .models import CardFace, CustomArt

PROXY_FOOTER = "Proxy · not for sale"


def compose_face(
    face: CardFace,
    base: Image.Image | None,
    custom: CustomArt | None = None,
    naming: Naming | None = None,
    size: tuple[int, int] | None = None,
) -> Image.Image:
    """Render one face (RGBA).

    ``base`` is the Scryfall image; it may be ``None`` only for the borderless
    and full-art styles, which don't use it. ``naming`` with a proxy name puts
    that name on the card and the real name below it. ``size`` defaults to the
    base image's size, or ~600 DPI for drawn cards."""
    proxy = naming is not None and bool(naming.proxy_name)
    if base is not None and size and base.size != size:
        base = base.resize(size, Image.Resampling.LANCZOS)

    if custom is None or custom.mode is ArtMode.ART_BOX:
        if base is None:
            raise ValueError("this style needs the card image")
        card = paste_into_art_box(custom, base) if custom else base.convert("RGBA")
        return draw_name_plate(card, face, naming, colours_for(face, custom)) if proxy and naming else card

    target = size or (base.size if base is not None else CUSTOM_FULL_ART_PX)
    art = fit_art(custom, target)
    naming = naming or Naming(face.title)
    colours = colours_for(face, custom)
    if custom.mode is ArtMode.FULL_ART:
        return render_borderless(art, face, naming, with_text=False, colours=colours) if proxy else art.convert("RGBA")
    return render_borderless(art, face, naming, footer=PROXY_FOOTER, colours=colours)


def colours_for(face: CardFace, custom: CustomArt | None) -> FrameColours:
    """The user's text and frame colours, falling back to automatic ones."""
    if custom is None:
        return FrameColours.resolve(face)
    return FrameColours.resolve(face, custom.text_colour, custom.frame_colour)
