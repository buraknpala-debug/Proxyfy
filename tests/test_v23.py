"""Tests for v2.3: soft edge modes, text and frame colours, the browser editor's data (offline)."""

from io import BytesIO

import pytest
from PIL import Image

from proxyfy.cardframe import TEXT, FrameColours, Naming, accent_for, hex_to_rgb, render_borderless, rgb_to_hex
from proxyfy.compose import compose_face
from proxyfy.config import ART_BOX, BLEND_WIDTH_DEFAULT, BLEND_WIDTH_MAX, ArtMode, BlendMode
from proxyfy.images import blend_mask, normalise_upload
from proxyfy.models import CardFace, CustomArt, FaceText
from proxyfy.ui.cropper import MIN_BOX, Crop, Edit, editor_scene, frame_layers

BOLT = FaceText("Lightning Bolt", "{R}", "Instant", "Lightning Bolt deals 3 damage to any target.")
FACE = CardFace("p", "u", (BOLT,))
SIZE = (375, 523)


def _upload(colour=(30, 60, 200)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (900, 600), colour).save(buf, "JPEG")
    return normalise_upload(buf.getvalue())


def _pixels(image: Image.Image) -> set[tuple[int, ...]]:
    data = image.convert("RGB").tobytes()
    return {tuple(data[i : i + 3]) for i in range(0, len(data), 3)}


# --------------------------------------------------------------------------- #
# Soft edges
# --------------------------------------------------------------------------- #
def _edges(mask: Image.Image) -> dict[str, int]:
    w, h = mask.size
    return {
        "left": mask.getpixel((0, h // 2)),
        "right": mask.getpixel((w - 1, h // 2)),
        "top": mask.getpixel((w // 2, 0)),
        "bottom": mask.getpixel((w // 2, h - 1)),
        "centre": mask.getpixel((w // 2, h // 2)),
    }


@pytest.mark.parametrize(
    ("mode", "soft"),
    [
        (BlendMode.ALL, {"left", "right", "top", "bottom"}),
        (BlendMode.SIDES, {"left", "right"}),
        (BlendMode.TOP_BOTTOM, {"top", "bottom"}),
    ],
)
def test_blend_modes_soften_only_their_edges(mode, soft):
    edges = _edges(blend_mask((400, 300), mode, 0.1))
    assert edges.pop("centre") == 255
    for side, value in edges.items():
        assert (value < 10) if side in soft else (value == 255), side


def test_blend_off_and_width():
    assert blend_mask((400, 300), BlendMode.OFF, 0.1) is None
    assert blend_mask((400, 300), BlendMode.ALL, 0.0) is None
    narrow = blend_mask((400, 300), BlendMode.SIDES, 0.05)
    wide = blend_mask((400, 300), BlendMode.SIDES, 0.2)
    assert narrow.getpixel((30, 150)) == 255  # 20 px feather: already opaque
    assert wide.getpixel((30, 150)) < 128  # 80 px feather: still fading


def test_soft_edge_mode_reaches_the_print():
    base = Image.new("RGBA", (750, 1047), (40, 120, 40, 255))
    left, top, right, bottom = ART_BOX
    probe = (round((left + right) / 2 * 750), round(top * 1047) + 1)  # top edge, middle
    sides = CustomArt(_upload(), ArtMode.ART_BOX, blend=BlendMode.SIDES)
    vertical = CustomArt(_upload(), ArtMode.ART_BOX, blend=BlendMode.TOP_BOTTOM)
    assert compose_face(FACE, base, sides).getpixel(probe)[:3] == pytest.approx((30, 60, 200), abs=8)
    assert compose_face(FACE, base, vertical).getpixel(probe)[:3] == pytest.approx((40, 120, 40), abs=20)


# --------------------------------------------------------------------------- #
# Colours
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("#ff8800", (255, 136, 0)),
        ("FF8800", (255, 136, 0)),
        (" #f80 ", (255, 136, 0)),
        ("#ff880", None),
        ("-1ffff", None),
        ("#gg0000", None),
        ("", None),
    ],
)
def test_hex_parsing(value, expected):
    assert hex_to_rgb(value) == expected


def test_colours_resolve_with_automatic_fallback():
    auto = FrameColours.resolve(FACE)
    assert auto == FrameColours(TEXT, accent_for(BOLT))
    chosen = FrameColours.resolve(FACE, "#00ff00", "nonsense")
    assert chosen.text == (0, 255, 0) and chosen.frame == auto.frame
    assert rgb_to_hex((0, 255, 0)) == "#00ff00"


def test_text_colour_changes_the_rendered_text():
    art = Image.new("RGB", SIZE, (0, 0, 0))
    naming = Naming(BOLT.name)
    plain = render_borderless(art, FACE, naming)
    red = render_borderless(art, FACE, naming, colours=FrameColours((255, 0, 0), (0, 0, 255)))
    assert plain.tobytes() != red.tobytes()
    assert (255, 0, 0) in _pixels(red) and (255, 0, 0) not in _pixels(plain)


def test_colours_and_blend_are_part_of_the_key():
    image = _upload()
    base = CustomArt(image, ArtMode.BORDERLESS)
    keys = {
        base.key,
        CustomArt(image, ArtMode.BORDERLESS, text_colour="#ff0000").key,
        CustomArt(image, ArtMode.BORDERLESS, frame_colour="#ff0000").key,
        CustomArt(image, ArtMode.BORDERLESS, blend=BlendMode.SIDES).key,
        CustomArt(image, ArtMode.BORDERLESS, blend_width=0.1).key,
    }
    assert len(keys) == 5


def test_compose_uses_custom_colours():
    custom = CustomArt(_upload((0, 0, 0)), ArtMode.BORDERLESS, text_colour="#ff0000")
    out = compose_face(FACE, None, custom, size=SIZE)
    assert (255, 0, 0) in _pixels(out)


# --------------------------------------------------------------------------- #
# Browser editor
# --------------------------------------------------------------------------- #
START = Edit(Crop(1.2, 0.1, -0.1), ART_BOX)


def test_editor_payload_is_validated():
    edit = Edit.from_payload(
        {
            "zoom": 99,
            "pan_x": -4,
            "pan_y": 0.25,
            "box": [0.1, 0.2, 0.9, 0.6],
            "blend": "TOP_BOTTOM",
            "blend_width": 3,
            "text_colour": "#ABC",
            "frame_colour": "",
        },
        START,
    )
    assert edit.crop == Crop(4.0, -1.0, 0.25)
    assert edit.box == (0.1, 0.2, 0.9, 0.6)
    assert edit.blend is BlendMode.TOP_BOTTOM and edit.blend_width == BLEND_WIDTH_MAX
    assert edit.text_colour == "#aabbcc" and edit.frame_colour == ""


def test_editor_payload_bad_parts_fall_back():
    edit = Edit.from_payload(
        {
            "zoom": "x",
            "box": [0.5, 0.5, 0.5 + MIN_BOX / 2, 0.9],
            "blend": "SPIRAL",
            "blend_width": "nan",
            "text_colour": "#zzzzzz",
        },
        START,
    )
    assert edit == START
    assert Edit.from_payload("nope", START) is START


def test_edit_becomes_custom_art():
    image = _upload()
    edit = Edit(Crop(1.5, 0.2, 0.0), (0.1, 0.1, 0.9, 0.5), BlendMode.SIDES, 0.1, "#ffffff", "#123456")
    classic = edit.custom(image, ArtMode.ART_BOX)
    assert classic.box == (0.1, 0.1, 0.9, 0.5) and classic.blend is BlendMode.SIDES and classic.zoom == 1.5
    borderless = edit.custom(image, ArtMode.BORDERLESS)
    assert borderless.box is None and borderless.blend_width == BLEND_WIDTH_DEFAULT
    assert borderless.frame_colour == "#123456"
    assert Edit.start(classic, Crop(), ART_BOX) == edit


def test_editor_scene_per_style():
    naming = Naming(BOLT.name, "Zap")
    borderless = editor_scene(FACE, ArtMode.BORDERLESS, None, SIZE, None)
    assert len(borderless["panels"]) >= 2 and borderless["text"].startswith("data:image/png")
    assert borderless["base"] == "" and borderless["auto_frame"] == rgb_to_hex(accent_for(BOLT))
    assert all(0 <= v <= 1 for p in borderless["panels"] for v in p[:4])

    assert frame_layers(FACE, ArtMode.FULL_ART, None, SIZE) is None
    pure = editor_scene(FACE, ArtMode.FULL_ART, None, SIZE, None)
    assert pure["panels"] == [] and pure["text"] == ""
    titled = editor_scene(FACE, ArtMode.FULL_ART, naming, SIZE, None)
    assert titled["panels"] and all(p[3] < 0.25 for p in titled["panels"])  # title plate only

    classic = editor_scene(FACE, ArtMode.ART_BOX, naming, SIZE, b"\xff\xd8jpeg")
    assert classic["base"].startswith("data:image/jpeg") and classic["panels"]
