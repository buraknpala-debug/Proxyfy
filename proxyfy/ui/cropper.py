"""Browser-side card editor (a Streamlit v2 component).

Everything the user adjusts while editing a custom image runs in the browser:
dragging and zooming the picture, the art box edges, soft edges, and text and
frame colours. The browser draws the same layers the server prints (frosted
panels, recolourable text, soft-edge ramps), so the preview is live and
matches the print. Python is only asked once, when the user presses Apply.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import Any

import streamlit as st
from PIL import Image

from ..cardframe import (
    DESIGN_W,
    GLASS_BLUR,
    GLASS_TINT,
    RIM_ALPHA,
    RIM_WIDTH,
    Box,
    FrameColours,
    FrameLayers,
    Naming,
    borderless_layers,
    hex_to_rgb,
    name_plate_layers,
    rgb_to_hex,
)
from ..compose import PROXY_FOOTER
from ..config import BLEND_WIDTH_DEFAULT, BLEND_WIDTH_MAX, CUSTOM_ZOOM_RANGE, ArtMode, BlendMode
from ..models import CardFace, CustomArt

STATIC = Path(__file__).parent / "static"
MIN_BOX = 0.05  # smallest art box side, as a fraction of the card


@dataclass(frozen=True, slots=True)
class Crop:
    zoom: float = 1.0
    pan_x: float = 0.0
    pan_y: float = 0.0

    @classmethod
    def from_state(cls, value: Any, fallback: Crop) -> Crop:
        """A crop from editor values, clamped to the valid range."""
        if not isinstance(value, dict):
            return fallback
        try:
            return cls(
                _clamp(float(value["zoom"]), *CUSTOM_ZOOM_RANGE),
                _clamp(float(value["pan_x"]), -1.0, 1.0),
                _clamp(float(value["pan_y"]), -1.0, 1.0),
            )
        except (KeyError, TypeError, ValueError):
            return fallback


@dataclass(frozen=True, slots=True)
class Edit:
    """Everything the editor adjusts. Becomes a :class:`CustomArt` on Apply."""

    crop: Crop
    box: Box
    blend: BlendMode = BlendMode.ALL
    blend_width: float = BLEND_WIDTH_DEFAULT
    text_colour: str = ""
    frame_colour: str = ""

    @classmethod
    def start(cls, previous: CustomArt | None, auto: Crop, box: Box) -> Edit:
        """Where the editor opens: the card's current custom art, else the
        suggested crop with default settings."""
        if previous is None:
            return cls(auto, box)
        return cls(
            Crop(previous.zoom, previous.pan_x, previous.pan_y),
            previous.box or box,
            previous.blend,
            previous.blend_width,
            previous.text_colour,
            previous.frame_colour,
        )

    @classmethod
    def from_payload(cls, value: Any, fallback: Edit) -> Edit:
        """Parse and validate what the browser sends; bad parts fall back."""
        if not isinstance(value, dict):
            return fallback
        try:
            blend = BlendMode[str(value.get("blend"))]
        except KeyError:
            blend = fallback.blend
        return cls(
            Crop.from_state(value, fallback.crop),
            _box(value.get("box"), fallback.box),
            blend,
            _number(value.get("blend_width"), fallback.blend_width, 0.0, BLEND_WIDTH_MAX),
            _colour(value.get("text_colour"), fallback.text_colour),
            _colour(value.get("frame_colour"), fallback.frame_colour),
        )

    def custom(self, image: bytes, mode: ArtMode) -> CustomArt:
        """The custom art these settings describe. Art box and soft edges only
        matter in the classic frame, so other styles keep the defaults."""
        classic = mode is ArtMode.ART_BOX
        return CustomArt(
            image,
            mode,
            self.crop.zoom,
            self.crop.pan_x,
            self.crop.pan_y,
            self.box if classic else None,
            self.blend if classic else BlendMode.ALL,
            self.blend_width if classic else BLEND_WIDTH_DEFAULT,
            self.text_colour,
            self.frame_colour,
        )


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def _number(value: Any, fallback: float, lo: float, hi: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return fallback
    return _clamp(number, lo, hi) if number == number else fallback  # NaN never equals itself


def _box(value: Any, fallback: Box) -> Box:
    try:
        left, top, right, bottom = (_clamp(float(v), 0.0, 1.0) for v in value)
    except (TypeError, ValueError):
        return fallback
    if right - left < MIN_BOX or bottom - top < MIN_BOX:
        return fallback
    return round(left, 4), round(top, 4), round(right, 4), round(bottom, 4)


def _colour(value: Any, fallback: str) -> str:
    """Normalised ``#rrggbb``; an empty string means automatic."""
    if value is None:
        return fallback
    text = str(value).strip()
    if not text:
        return ""
    rgb = hex_to_rgb(text)
    return rgb_to_hex(rgb) if rgb else fallback


# --------------------------------------------------------------------------- #
# What the browser draws
# --------------------------------------------------------------------------- #
def _png(image: Image.Image) -> str:
    buf = BytesIO()
    image.save(buf, "PNG", compress_level=6)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def frame_layers(face: CardFace, mode: ArtMode, naming: Naming | None, size: tuple[int, int]) -> FrameLayers | None:
    """What a style draws over the picture, or None when it draws nothing:
    full text for borderless; the title for full art and the name plate for
    the classic frame, those two only with a proxy name."""
    if mode is ArtMode.BORDERLESS:
        return borderless_layers(face, naming or Naming(face.title), size, footer=PROXY_FOOTER)
    if naming is None:
        return None
    if mode is ArtMode.FULL_ART:
        return borderless_layers(face, naming, size, with_text=False)
    return name_plate_layers(face, naming, size)


def editor_scene(
    face: CardFace, mode: ArtMode, naming: Naming | None, size: tuple[int, int], scan: bytes | None
) -> dict[str, Any]:
    """Data for the editor: the scan (classic frame), glass panels as
    fractions of the card, the text layer (white, recoloured in the browser),
    shadows with mana symbols, and the automatic colours."""
    w, h = size
    auto = FrameColours.resolve(face)
    scene: dict[str, Any] = {
        "base": "data:image/jpeg;base64," + base64.b64encode(scan).decode() if scan else "",
        "panels": [],
        "text": "",
        "under": "",
        "auto_text": rgb_to_hex(auto.text),
        "auto_frame": rgb_to_hex(auto.frame),
        "glass": {
            "blur": GLASS_BLUR / DESIGN_W,
            "rim": RIM_WIDTH / DESIGN_W,
            "tint": [*GLASS_TINT[:3], round(GLASS_TINT[3] / 255, 3)],
            "rim_alpha": round(RIM_ALPHA / 255, 3),
        },
    }
    layers = frame_layers(face, mode, naming, size)
    if layers is None:
        return scene
    scene["panels"] = [[p.box[0] / w, p.box[1] / h, p.box[2] / w, p.box[3] / h, p.radius / w] for p in layers.panels]
    scene["text"] = _png(layers.text)
    under = layers.shadow.copy()
    under.alpha_composite(layers.symbols)  # symbols never overlap text, so one layer below it is enough
    scene["under"] = _png(under)
    return scene


@lru_cache(maxsize=1)
def _component() -> Any:
    return st.components.v2.component(
        "proxyfy_editor",
        js=(STATIC / "cropper.js").read_text(encoding="utf-8"),
        css=(STATIC / "cropper.css").read_text(encoding="utf-8"),
    )


def card_editor(
    *,
    key: str,
    image: str,
    scene: dict[str, Any],
    mode: ArtMode,
    start: Edit,
    auto: Crop,
    default_box: Box,
    apply_label: str,
) -> Edit | None:
    """Show the editor. Returns the finished :class:`Edit` in the run right
    after the user pressed Apply, otherwise None: nothing is sent while editing."""
    result = _component()(
        key=key,
        data={
            "image": image,
            "scene": scene,
            "mode": mode.name,
            "zoom": start.crop.zoom,
            "pan_x": start.crop.pan_x,
            "pan_y": start.crop.pan_y,
            "box": list(start.box),
            "default_box": list(default_box),
            "min_box": MIN_BOX,
            "blend": start.blend.name,
            "blend_width": start.blend_width,
            "blend_max": BLEND_WIDTH_MAX,
            "text_colour": start.text_colour,
            "frame_colour": start.frame_colour,
            "auto": [auto.pan_x, auto.pan_y],
            "zoom_range": list(CUSTOM_ZOOM_RANGE),
            "apply_label": apply_label,
        },
        on_apply_change=lambda: None,
    )
    payload = result.get("apply") if result is not None else None
    return Edit.from_payload(payload, start) if payload else None
