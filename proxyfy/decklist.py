"""Decklist parsing.

Understands the common export formats (Arena, MTGO, Moxfield, Archidekt,
plain "4 Lightning Bolt") including set codes, collector numbers, foil markers,
section headers and comments.
"""

from __future__ import annotations

import re

from .config import BASIC_LANDS
from .models import DeckEntry

_SECTION_RE = re.compile(
    r"^(deck|main(board)?|side(board)?|commander|companion|maybe(board)?|considering|tokens?|about|name\s.*)\s*:?\s*(\(\d+\))?$",
    re.IGNORECASE,
)
_CATEGORY_HEADER_RE = re.compile(r"^[^\d].*:\s*(\(\d+\))?$|^[^\d].*\(\d+\)$")  # "Creatures (20)", "Ramp:"
_COUNT_RE = re.compile(r"^(\d+)\s*[xX]?\s+(.+)$")
_FLAGS_RE = re.compile(r"\s+(\*[A-Za-z]+\*|#\S+)")  # *F*, *E*, #!Commander, #tag
_ARCHIDEKT_CATEGORY_RE = re.compile(r"(\([^)]+\)[^\[]*)\s\[[^\]]*\]$")  # "(cmm) 410 [Ramp]"
_SET_RE = re.compile(r"[(\[]([A-Za-z0-9]{2,6})[)\]]\s*([A-Za-z0-9★†\-]+)?$")


def parse_decklist(text: str, *, cut_basic_lands: bool = False) -> list[DeckEntry]:
    """Parse ``text`` into merged deck entries, preserving first-seen order."""
    merged: dict[str, DeckEntry] = {}

    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(("//", "#")) or _SECTION_RE.match(line):
            continue
        if line.upper().startswith("SB:"):
            line = line[3:].strip()
        if _CATEGORY_HEADER_RE.match(line):
            continue

        entry = _parse_line(line)
        if entry is None:
            continue
        if cut_basic_lands and entry.name.lower() in BASIC_LANDS:
            continue

        existing = merged.get(entry.key)
        merged[entry.key] = (
            DeckEntry(entry.name, existing.count + entry.count, entry.set_code, entry.collector_number)
            if existing
            else entry
        )

    return list(merged.values())


def _parse_line(line: str) -> DeckEntry | None:
    count_match = _COUNT_RE.match(line)
    count = int(count_match.group(1)) if count_match else 1
    rest = (count_match.group(2) if count_match else line).strip()
    if count <= 0:
        return None

    rest = _FLAGS_RE.sub("", rest).strip()
    rest = _ARCHIDEKT_CATEGORY_RE.sub(r"\1", rest).strip()

    set_code = collector_number = ""
    set_match = _SET_RE.search(rest)
    if set_match:
        set_code = set_match.group(1).lower()
        collector_number = (set_match.group(2) or "").lower()
        rest = rest[: set_match.start()].strip()

    # Keep both halves of split/DFC names ("Fire // Ice"): Scryfall's exact-name
    # search always matches the full name, the UI shows the front face.
    name = " // ".join(p.strip() for p in re.split(r"\s+//?\s+", rest.split("(")[0]) if p.strip())
    name = name.replace("*", "").strip()
    if not name:
        return None
    return DeckEntry(name=name, count=count, set_code=set_code, collector_number=collector_number)
