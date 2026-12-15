"""Small HTML building blocks. Every user- or API-provided string is escaped."""

from __future__ import annotations

from html import escape

from ..config import APP_AUTHOR, APP_NAME, APP_VERSION, CARD_H_MM, CARD_W_MM, GuideStyle
from ..layout import SheetLayout
from ..models import CardFace
from ..render import CutGuides

_PIPS = ("#F8F6D8", "#0E68AB", "#A69F9D", "#D3202A", "#00733E")  # W U B R G


def hero() -> str:
    pips = "".join(f'<i class="pfx-pip" style="color:{c}"></i>' for c in _PIPS)
    return f"""
<div class="pfx-hero" id="pfx-top">
  <div class="pfx-kicker">// Proxy Forge · by {escape(APP_AUTHOR)}</div>
  <div class="pfx-brand">
    <div class="pfx-logo" data-text="{APP_NAME.upper()}">{APP_NAME.upper()}</div>
    <span class="pfx-version" title="Installed version">v{escape(APP_VERSION)}</span>
  </div>
  <div class="pfx-tagline">Paste a decklist, pick your art, get <b>print-ready proxies</b> in lossless quality.</div>
  <div class="pfx-pips" aria-hidden="true">{pips}</div>
</div>"""


def step(number: int, title: str, subtitle: str = "") -> str:
    sub = f'<span class="pfx-step-sub">{escape(subtitle)}</span>' if subtitle else ""
    return (
        f'<div class="pfx-step"><span class="pfx-step-no">{number:02d}</span>'
        f'<span class="pfx-step-title">{escape(title)}</span>{sub}</div>'
    )


def group_heading(name: str, count: int) -> str:
    return f'<div class="pfx-group">{escape(name)} <small>[{count}]</small></div>'


def card_tile(
    face: CardFace,
    name: str,
    *,
    count: int | None = None,
    faces: int = 1,
    caption: str = "",
    eager: bool = False,
    src: str | None = None,
    badge: str = "",
) -> str:
    """Card image with skeleton placeholder. Off-screen images use native lazy
    loading, so the browser fetches them top to bottom as the user scrolls.
    ``src`` overrides the Scryfall image (custom art preview as a data URI)."""
    loading = 'loading="eager" fetchpriority="high"' if eager else 'loading="lazy"'
    qty = f'<span class="pfx-qty">{count}×</span>' if count is not None else ""
    dfc = f'<span class="pfx-faces">⇆ {faces}</span>' if faces > 1 else ""
    tag = f'<span class="pfx-badge">{escape(badge)}</span>' if badge else ""
    cap = f'<div class="pfx-print">{escape(caption)}</div>' if caption else ""
    label = escape(name)
    return (
        f'<div class="pfx-card">{qty}{dfc}'
        f'<div class="pfx-art">{tag}<img src="{escape(src or face.preview_url, quote=True)}" alt="{label}" '
        f'width="488" height="680" decoding="async" {loading}></div>'
        f'<div class="pfx-name" title="{label}">{label}</div>{cap}</div>'
    )


def chips(items: list[str]) -> str:
    return '<div class="pfx-chips">' + "".join(f'<span class="pfx-chip">{escape(i)}</span>' for i in items) + "</div>"


def _guides_svg(layout: SheetLayout, guides: CutGuides) -> tuple[str, str]:
    """SVG for the cut guides: (under the cards, over the cards). The stroke is
    thickened a little so hairlines stay visible in a 150 px preview."""
    if not guides.active:
        return "", ""
    colour = escape(guides.colour, quote=True)
    width = max(guides.width_mm, 0.6)
    under = over = ""
    lines = layout.guide_lines() if guides.style is GuideStyle.FULL else layout.cut_marks()
    segs = "".join(f'<line x1="{a:.2f}" y1="{b:.2f}" x2="{c:.2f}" y2="{d:.2f}"/>' for a, b, c, d in lines)
    group = f'<g stroke="{colour}" stroke-width="{width:.2f}">{segs}</g>'
    if guides.style is GuideStyle.FULL:
        under = group
    else:
        over = group
    if guides.edge_markers:
        polys = "".join(
            '<polygon points="' + " ".join(f"{x:.2f},{y:.2f}" for x, y in poly) + '"/>'
            for poly in layout.edge_markers()
        )
        over += f'<g fill="{colour}">{polys}</g>'
    return under, over


def sheet_preview(layout: SheetLayout, total_cards: int, paper_label: str, guides: CutGuides | None = None) -> str:
    """Mini SVG of one sheet (paper, printable area, cut guides, cards) plus key numbers."""
    w, h, m = layout.paper_w, layout.paper_h, layout.margin
    under, over = _guides_svg(layout, guides or CutGuides(style=GuideStyle.OFF))
    cards = "".join(
        f'<rect x="{s.x:.2f}" y="{s.y:.2f}" width="{CARD_W_MM}" height="{CARD_H_MM}" rx="3" '
        f'fill="#3A3820" stroke="#FCEE0A" stroke-width="0.8"/>'
        for s in (layout.slot(i) for i in range(layout.per_page))
    )
    safe = (
        f'<rect x="{m}" y="{m}" width="{w - 2 * m}" height="{h - 2 * m}" fill="none" '
        f'stroke="#00E5FF" stroke-width="0.8" stroke-dasharray="3 2"/>'
        if m > 0
        else ""
    )
    svg = (
        f'<svg viewBox="-4 -4 {w + 8} {h + 8}" xmlns="http://www.w3.org/2000/svg" role="img" '
        f'aria-label="Sheet layout preview">'
        f'<rect width="{w}" height="{h}" fill="#EDEDE6"/>{under}{safe}{cards}{over}</svg>'
    )
    pages = layout.pages_for(total_cards)
    orientation = "Landscape" if layout.landscape else "Portrait"
    stats = [
        (f"{layout.cols} × {layout.rows}", "cards per sheet"),
        (str(pages), "sheets" if pages != 1 else "sheet"),
        (f"{m:g} mm", "printer-safe border"),
        (orientation, escape(paper_label)),
    ]
    stat_html = "".join(f'<div class="pfx-stat"><b>{v}</b><span>{k}</span></div>' for v, k in stats)
    return f'<div class="pfx-sheet">{svg}<div class="pfx-stats">{stat_html}</div></div>'


def to_top_button() -> str:
    return '<a class="pfx-top" href="#pfx-top" target="_self">▲ <span>Top</span></a>'
