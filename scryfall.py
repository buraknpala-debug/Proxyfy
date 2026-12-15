"""Scryfall API client.

* One shared ``requests.Session`` (connection pooling) with timeouts.
* Automatic retries with exponential backoff for 429/5xx, honouring ``Retry-After``.
* Client-side rate limit (Scryfall asks for <= 10 requests/second).
* Follows ``has_more`` pagination, treats 404 as "no results".
* Framework agnostic: caching is applied in the UI layer.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .config import APP_NAME, APP_VERSION, ART_STYLES, FANCY_QUERY
from .models import DeckCard, DeckEntry, Printing, faces_from_scryfall, oracle_id_of, token_ids_from_scryfall

API_ROOT = "https://api.scryfall.com"
TIMEOUT = (5, 30)  # (connect, read) seconds
MIN_REQUEST_INTERVAL = 0.1
MAX_PAGES = 20  # hard stop: 20 x 175 cards
COLLECTION_BATCH = 75  # Scryfall's limit per /cards/collection request
CHUNK_SIZE = 15  # names per OR-query; keeps the query string well below URL limits
HEADERS = {"User-Agent": f"{APP_NAME}/{APP_VERSION}", "Accept": "application/json"}

ProgressFn = Callable[[float, str], None]
SearchFn = Callable[[str], list[dict[str, Any]]]


class ScryfallError(RuntimeError):
    """Raised when Scryfall is unreachable after all retries."""


# --------------------------------------------------------------------------- #
# HTTP session
# --------------------------------------------------------------------------- #
_session_lock = threading.Lock()
_rate_lock = threading.Lock()
_session: requests.Session | None = None
_last_request = 0.0


def http_session() -> requests.Session:
    """Process-wide session with retry policy (thread-safe lazy init)."""
    global _session
    with _session_lock:
        if _session is None:
            retry = Retry(
                total=4,
                backoff_factor=0.6,
                status_forcelist=(429, 500, 502, 503, 504),
                allowed_methods=frozenset({"GET", "POST"}),  # our only POST is a read
                respect_retry_after_header=True,
                raise_on_status=False,
            )
            adapter = HTTPAdapter(max_retries=retry, pool_connections=4, pool_maxsize=16)
            session = requests.Session()
            session.headers.update(HEADERS)
            session.mount("https://", adapter)
            _session = session
        return _session


def _throttle() -> None:
    global _last_request
    with _rate_lock:
        wait = MIN_REQUEST_INTERVAL - (time.monotonic() - _last_request)
        if wait > 0:
            time.sleep(wait)
        _last_request = time.monotonic()


def _get_json(url: str, params: dict[str, str] | None = None) -> dict[str, Any] | None:
    """GET an API endpoint. Returns ``None`` for 404 (Scryfall's "no results")."""
    _throttle()
    try:
        response = http_session().get(url, params=params, timeout=TIMEOUT)
    except requests.RequestException as exc:
        raise ScryfallError(f"Scryfall unreachable: {exc}") from exc
    if response.status_code == 404:
        return None
    if not response.ok:
        raise ScryfallError(f"Scryfall answered HTTP {response.status_code}")
    return response.json()


def _post_json(url: str, payload: dict[str, Any]) -> dict[str, Any]:
    _throttle()
    try:
        response = http_session().post(url, json=payload, timeout=TIMEOUT)
    except requests.RequestException as exc:
        raise ScryfallError(f"Scryfall unreachable: {exc}") from exc
    if not response.ok:
        raise ScryfallError(f"Scryfall answered HTTP {response.status_code}")
    return response.json()


def fetch_by_ids(ids: Sequence[str]) -> list[dict[str, Any]]:
    """Cards for Scryfall ids, in batches of 75. Unknown ids are skipped."""
    unique = list(dict.fromkeys(ids))
    cards: list[dict[str, Any]] = []
    for start in range(0, len(unique), COLLECTION_BATCH):
        batch = unique[start : start + COLLECTION_BATCH]
        page = _post_json(f"{API_ROOT}/cards/collection", {"identifiers": [{"id": i} for i in batch]})
        cards += page.get("data", [])
    return cards


def search_all(query: str) -> list[dict[str, Any]]:
    """Every card for a query as a list (the default ``SearchFn``)."""
    return list(search(query))


def search(query: str, **extra: str) -> Iterator[dict[str, Any]]:
    """Yield every card for a search query, following pagination."""
    url: str | None = f"{API_ROOT}/cards/search"
    params: dict[str, str] | None = {"q": query, **extra}
    for _ in range(MAX_PAGES):
        if not url:
            return
        page = _get_json(url, params)
        if page is None:
            return
        yield from page.get("data", [])
        url = page.get("next_page") if page.get("has_more") else None
        params = None  # next_page already carries the query


# --------------------------------------------------------------------------- #
# Deck lookup ("smart cascade")
# --------------------------------------------------------------------------- #
@dataclass(frozen=True, slots=True)
class SearchPrefs:
    lang: str = "en"
    art_style: str = "Standard"
    set_code: str = ""
    fancy: bool = False


def build_cascade(prefs: SearchPrefs) -> list[str]:
    """Global filters per step, from most to least specific. The final empty
    step matches any print so every existing card is found."""
    lang = f"lang:{prefs.lang}" if prefs.lang != "en" else ""
    set_filter = f"e:{prefs.set_code}" if prefs.set_code else ""
    style = ART_STYLES.get(prefs.art_style)

    steps: list[str] = []
    if style:
        steps.append(" ".join(filter(None, (style, set_filter, lang))))
    if prefs.fancy:
        steps.append(" ".join(filter(None, (FANCY_QUERY, set_filter, lang))))
    if set_filter:
        steps.append(" ".join(filter(None, (set_filter, lang))))
    if lang:
        steps.append(lang)
    steps.append("")
    return list(dict.fromkeys(steps))  # dedupe, keep order


def _name_term(entry: DeckEntry) -> str:
    term = f'!"{entry.name.replace(chr(34), "")}"'
    if entry.set_code:
        term += f" e:{entry.set_code}"
    if entry.collector_number:
        term += f" cn:{entry.collector_number}"
    return f"({term})"


def _names_of(card: dict[str, Any]) -> set[str]:
    names: set[str] = set()
    for source in (card, *card.get("card_faces", [])):
        for field in ("name", "flavor_name", "printed_name"):
            if value := source.get(field):
                names.add(str(value).lower())
    for name in list(names):
        names.update(part.strip() for part in name.split("//"))
    return names


def _pick_match(entry: DeckEntry, candidates: list[dict[str, Any]]) -> int | None:
    """Index of the best candidate: exact set+number match wins, else the first name match."""
    wanted = entry.name.lower()
    first: int | None = None
    for idx, card in enumerate(candidates):
        if wanted not in _names_of(card):
            continue
        if (
            entry.set_code
            and entry.set_code == str(card.get("set", "")).lower()
            and entry.collector_number == str(card.get("collector_number", "")).lower()
        ):
            return idx
        if first is None:
            first = idx
    return first


def fetch_deck(
    entries: Sequence[DeckEntry],
    prefs: SearchPrefs,
    on_progress: ProgressFn | None = None,
    search_fn: SearchFn = search_all,
) -> tuple[list[DeckCard], list[str]]:
    """Resolve deck entries to printable cards. Returns ``(cards, not_found_names)``.

    ``search_fn`` is injectable so the UI can cache results per query."""
    report = on_progress or (lambda *_: None)
    steps = build_cascade(prefs)
    found: dict[str, dict[str, Any]] = {}
    remaining = list(entries)
    total_queries = max(1, sum(1 for _ in range(0, len(remaining), CHUNK_SIZE)) * len(steps))
    done = 0

    for step_no, step_filter in enumerate(steps, 1):
        if not remaining:
            break
        missing: list[DeckEntry] = []
        for start in range(0, len(remaining), CHUNK_SIZE):
            chunk = remaining[start : start + CHUNK_SIZE]
            report(
                min(done / total_queries, 0.99),
                f"Scanning Scryfall · pass {step_no}/{len(steps)} · {len(remaining)} cards left",
            )
            query = f"({' OR '.join(_name_term(e) for e in chunk)}) {step_filter} include:extras"
            # A ScryfallError propagates on purpose: after retries the API is down,
            # and reporting every card as "not found" (and caching that) would be wrong.
            candidates = list(search_fn(" ".join(query.split())))  # copy: we pop from it
            for entry in chunk:
                idx = _pick_match(entry, candidates)
                if idx is None:
                    missing.append(entry)
                else:
                    found[entry.key] = candidates.pop(idx)
            done += 1
        remaining = missing

    cards: list[DeckCard] = []
    for entry in entries:
        data = found.get(entry.key)
        faces = faces_from_scryfall(data) if data else ()
        if not data or not faces:
            continue
        cards.append(
            DeckCard(
                name=entry.name,
                count=entry.count,
                type_line=str(data.get("type_line", "")),
                faces=faces,
                set_code=str(data.get("set", "")).lower(),
                collector_number=str(data.get("collector_number", "")),
                oracle_id=oracle_id_of(data),
                token_ids=token_ids_from_scryfall(data),
            )
        )
    found_keys = {e.key for e in entries if e.key in found}
    not_found = [e.name for e in entries if e.key not in found_keys]
    report(1.0, "Done")
    return cards, not_found


def fetch_prints(name: str, lang: str = "en", oracle_id: str = "") -> list[Printing]:
    """All prints of a card (newest first) in English plus the preferred language.

    With ``oracle_id`` the search is exact; tokens need that, because many
    different tokens share a name (a 1/1 and a 2/2 "Soldier")."""
    lang_filter = "lang:en" if lang == "en" else f"(lang:en OR lang:{lang})"
    match = f"oracleid:{oracle_id}" if oracle_id else f'!"{name.replace(chr(34), "")}"'
    query = f"{match} include:extras {lang_filter}"
    prints = (Printing.from_scryfall(c) for c in search(query, unique="prints", order="released", dir="desc"))
    return [p for p in prints if p]
