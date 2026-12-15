"""Which tokens a deck needs ("Add all needed tokens")."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass

from .models import DeckCard, Printing

TokenLookup = Callable[[Sequence[str]], list[Printing]]


@dataclass(frozen=True, slots=True)
class TokenNeed:
    """One distinct token, the deck cards that create it and how many are in the deck."""

    token: Printing
    made_by: tuple[str, ...]
    in_deck: int = 0

    @property
    def key(self) -> str:
        return token_key(self.token.oracle_id, self.token.name, self.token.type_line)


def token_key(oracle_id: str, name: str, type_line: str) -> str:
    """Identity of a token across prints: Scryfall's oracle id, else name + type."""
    return oracle_id or f"{name.lower()}|{type_line.lower()}"


def needed_tokens(deck: Iterable[DeckCard], lookup: TokenLookup) -> list[TokenNeed]:
    """Distinct tokens created by the (non-token) cards of ``deck``, sorted by name.

    ``lookup`` turns Scryfall ids into prints; the same token printed in several
    sets is offered once, with the first print found."""
    cards = list(deck)
    makers_by_id: dict[str, list[str]] = {}
    for card in cards:
        if card.is_token:
            continue
        for token_id in card.token_ids:
            makers_by_id.setdefault(token_id, []).append(card.display_name)
    if not makers_by_id:
        return []

    in_deck: dict[str, int] = {}
    for card in cards:
        if card.is_token:
            key = token_key(card.oracle_id, card.name, card.type_line)
            in_deck[key] = in_deck.get(key, 0) + card.count

    tokens: dict[str, Printing] = {}
    makers: dict[str, list[str]] = {}
    by_id = {p.scryfall_id: p for p in lookup(tuple(makers_by_id))}
    for token_id, names in makers_by_id.items():
        printing = by_id.get(token_id)
        if printing is None:
            continue
        key = token_key(printing.oracle_id, printing.name, printing.type_line)
        tokens.setdefault(key, printing)
        makers.setdefault(key, []).extend(names)

    needs = [
        TokenNeed(printing, tuple(dict.fromkeys(makers[key])), in_deck.get(key, 0)) for key, printing in tokens.items()
    ]
    return sorted(needs, key=lambda n: (n.token.name.lower(), n.token.type_line))


def set_token_counts(deck: list[DeckCard], wanted: Iterable[tuple[TokenNeed, int]]) -> None:
    """Make the deck hold exactly ``count`` copies of each token (0 removes it).

    Tokens already in the deck keep their print and custom art: extra copies go
    to the first entry, surplus copies are taken from the last entries."""
    for need, count in wanted:
        existing = [c for c in deck if c.is_token and token_key(c.oracle_id, c.name, c.type_line) == need.key]
        if not existing:
            if count > 0:
                deck.append(DeckCard.from_printing(need.token, count))
            continue
        surplus = sum(c.count for c in existing) - max(0, count)
        if surplus < 0:
            existing[0].count -= surplus
        for card in reversed(existing):
            if surplus <= 0:
                break
            taken = min(card.count, surplus)
            card.count -= taken
            surplus -= taken
            if card.count == 0:
                deck.remove(card)
