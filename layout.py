"""Sheet geometry: how many cards fit on a page and where they go.

Pure functions in millimetres with a top-left origin. The grid always stays
inside the printable area (paper minus ``margin_mm`` on every side) and is
centred on the sheet, so the leftover space is split evenly and no card ever
reaches into the zone a printer cannot print.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import dataclass

from .config import CARD_H_MM, CARD_W_MM

CUT_MARK_LEN_MM = 4.0
CUT_MARK_OFFSET_MM = 1.0
EDGE_MARKER_LEN_MM = 3.0  # how far an edge marker points in from the printable edge
EDGE_MARKER_HALF_MM = 1.4  # half the width of its base

Segment = tuple[float, float, float, float]
Polygon = tuple[tuple[float, float], ...]


@dataclass(frozen=True, slots=True)
class Slot:
    x: float  # left edge, mm from the sheet's left
    y: float  # top edge, mm from the sheet's top


@dataclass(frozen=True, slots=True)
class SheetLayout:
    paper_w: float
    paper_h: float
    margin: float
    gap: float
    cols: int
    rows: int
    landscape: bool

    @property
    def per_page(self) -> int:
        return self.cols * self.rows

    @property
    def grid_w(self) -> float:
        return self.cols * CARD_W_MM + max(0, self.cols - 1) * self.gap

    @property
    def grid_h(self) -> float:
        return self.rows * CARD_H_MM + max(0, self.rows - 1) * self.gap

    @property
    def origin_x(self) -> float:
        return (self.paper_w - self.grid_w) / 2

    @property
    def origin_y(self) -> float:
        return (self.paper_h - self.grid_h) / 2

    def pages_for(self, card_count: int) -> int:
        return math.ceil(card_count / self.per_page) if self.per_page else 0

    def slot(self, index_on_page: int) -> Slot:
        row, col = divmod(index_on_page, self.cols)
        return Slot(
            x=self.origin_x + col * (CARD_W_MM + self.gap),
            y=self.origin_y + row * (CARD_H_MM + self.gap),
        )

    def cut_lines(self) -> tuple[list[float], list[float]]:
        """x positions of vertical and y positions of horizontal cut lines.
        With a gap, both edges of every gap are cut."""
        xs: list[float] = []
        ys: list[float] = []
        for c in range(self.cols):
            left = self.origin_x + c * (CARD_W_MM + self.gap)
            xs += [left, left + CARD_W_MM]
        for r in range(self.rows):
            top = self.origin_y + r * (CARD_H_MM + self.gap)
            ys += [top, top + CARD_H_MM]
        return sorted(set(round(v, 4) for v in xs)), sorted(set(round(v, 4) for v in ys))

    def cut_marks(self) -> Iterator[tuple[float, float, float, float]]:
        """Short crop-mark segments ``(x1, y1, x2, y2)`` in the border around the grid.

        Marks are kept inside the printable area when there is room; if the grid
        nearly touches the safe border they shrink rather than vanish."""
        xs, ys = self.cut_lines()
        gx0, gy0 = self.origin_x, self.origin_y
        gx1, gy1 = gx0 + self.grid_w, gy0 + self.grid_h
        room_y = gy0 - self.margin  # free printable space above/below the grid
        room_x = gx0 - self.margin
        len_y = _mark_length(room_y)
        len_x = _mark_length(room_x)
        if len_y:
            for x in xs:
                yield x, gy0 - CUT_MARK_OFFSET_MM, x, gy0 - CUT_MARK_OFFSET_MM - len_y
                yield x, gy1 + CUT_MARK_OFFSET_MM, x, gy1 + CUT_MARK_OFFSET_MM + len_y
        if len_x:
            for y in ys:
                yield gx0 - CUT_MARK_OFFSET_MM, y, gx0 - CUT_MARK_OFFSET_MM - len_x, y
                yield gx1 + CUT_MARK_OFFSET_MM, y, gx1 + CUT_MARK_OFFSET_MM + len_x, y

    def guide_lines(self) -> Iterator[Segment]:
        """Every cut line across the whole sheet, edge to edge.

        Renderers draw these *before* the cards, so the cards cover them: what
        stays visible are the lines in the border (reaching the paper edge) and
        in the gaps between cards, never a line across the art."""
        xs, ys = self.cut_lines()
        for x in xs:
            yield x, 0.0, x, self.paper_h
        for y in ys:
            yield 0.0, y, self.paper_w, y

    def edge_markers(self) -> Iterator[Polygon]:
        """Small triangles at the printable edge, pointing at each cut, so a line
        is easy to find and line a ruler up with. Lines closer together than a
        marker (both edges of a narrow gap) share one marker in their middle."""
        xs, ys = self.cut_lines()
        m = self.margin
        depth_y = _marker_depth(self.origin_y - m)
        depth_x = _marker_depth(self.origin_x - m)
        half = EDGE_MARKER_HALF_MM
        # The base is clipped to the printable area, so a marker next to a
        # corner becomes a right triangle instead of leaving it.
        lo_x, hi_x = m, self.paper_w - m
        lo_y, hi_y = m, self.paper_h - m
        if depth_y:
            for x in _cluster(xs, 2 * half):
                a, b = max(lo_x, x - half), min(hi_x, x + half)
                yield (a, lo_y), (b, lo_y), (x, lo_y + depth_y)
                yield (a, hi_y), (b, hi_y), (x, hi_y - depth_y)
        if depth_x:
            for y in _cluster(ys, 2 * half):
                a, b = max(lo_y, y - half), min(hi_y, y + half)
                yield (lo_x, a), (lo_x, b), (lo_x + depth_x, y)
                yield (hi_x, a), (hi_x, b), (hi_x - depth_x, y)


def _marker_depth(room: float) -> float:
    """Marker length that leaves at least 0.5 mm to the grid, or 0 if it can't."""
    usable = room - 0.5
    return min(EDGE_MARKER_LEN_MM, usable) if usable >= 1.2 else 0.0


def _cluster(values: list[float], distance: float) -> list[float]:
    """Merge sorted positions closer than ``distance`` into their midpoint."""
    groups: list[list[float]] = []
    for v in values:
        if groups and v - groups[-1][-1] < distance:
            groups[-1].append(v)
        else:
            groups.append([v])
    return [(g[0] + g[-1]) / 2 for g in groups]


def _mark_length(room: float) -> float:
    usable = room - CUT_MARK_OFFSET_MM
    return min(CUT_MARK_LEN_MM, usable) if usable >= 1.5 else 0.0


def _fit(available: float, card: float, gap: float) -> int:
    return max(0, int((available + gap + 1e-9) // (card + gap)))


def compute_layout(paper_w: float, paper_h: float, margin: float, gap: float) -> SheetLayout:
    """Best grid for a sheet. Tries portrait and landscape, keeps the one with
    more cards per page (portrait wins ties)."""
    best: SheetLayout | None = None
    for landscape in (False, True):
        w, h = (paper_h, paper_w) if landscape else (paper_w, paper_h)
        layout = SheetLayout(
            paper_w=w,
            paper_h=h,
            margin=margin,
            gap=gap,
            cols=_fit(w - 2 * margin, CARD_W_MM, gap),
            rows=_fit(h - 2 * margin, CARD_H_MM, gap),
            landscape=landscape,
        )
        if best is None or layout.per_page > best.per_page:
            best = layout
    assert best is not None
    return best
