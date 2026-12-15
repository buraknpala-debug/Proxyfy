"""Browser-side crop editor (a Streamlit v2 component).

Dragging and zooming run entirely in the browser, so the picture follows the
pointer in real time; Python only receives the final crop when a gesture ends
and answers with the exact rendered card, which the editor shows while idle.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import streamlit as st

from ..config import CUSTOM_ZOOM_RANGE

STATIC = Path(__file__).parent / "static"


@dataclass(frozen=True, slots=True)
class Crop:
    zoom: float = 1.0
    pan_x: float = 0.0
    pan_y: float = 0.0

    @property
    def key(self) -> str:
        """Same format as the editor's own key, to tell whether a render is current."""
        return f"{self.zoom:.3f}|{self.pan_x:.3f}|{self.pan_y:.3f}"

    @classmethod
    def from_state(cls, value: Any, fallback: Crop) -> Crop:
        if not isinstance(value, dict):
            return fallback
        try:
            return cls(
                max(CUSTOM_ZOOM_RANGE[0], min(CUSTOM_ZOOM_RANGE[1], float(value["zoom"]))),
                max(-1.0, min(1.0, float(value["pan_x"]))),
                max(-1.0, min(1.0, float(value["pan_y"]))),
            )
        except (KeyError, TypeError, ValueError):
            return fallback


@lru_cache(maxsize=1)
def _component() -> Any:
    return st.components.v2.component(
        "proxyfy_cropper",
        js=(STATIC / "cropper.js").read_text(encoding="utf-8"),
        css=(STATIC / "cropper.css").read_text(encoding="utf-8"),
    )


def crop_editor(
    *,
    key: str,
    image: str,
    layer: str,
    box: tuple[float, float, float, float],
    start: Crop,
    auto: Crop,
    result: str = "",
    result_for: str = "",
) -> Crop:
    """Show the editor and return the current crop.

    ``image`` is the upload and ``layer`` what is drawn over it (data URIs);
    ``box`` is where the picture sits on the card, as fractions. ``result`` is
    the finished card for ``result_for`` (a :attr:`Crop.key`)."""
    state = _component()(
        key=key,
        data={
            "image": image,
            "layer": layer,
            "box": list(box),
            "zoom": start.zoom,
            "pan_x": start.pan_x,
            "pan_y": start.pan_y,
            "auto": [auto.pan_x, auto.pan_y],
            "zoom_range": list(CUSTOM_ZOOM_RANGE),
            "result": result,
            "result_for": result_for,
        },
        default={"crop": {"zoom": start.zoom, "pan_x": start.pan_x, "pan_y": start.pan_y}},
        on_crop_change=lambda: None,
    )
    return Crop.from_state(state.get("crop"), start)
