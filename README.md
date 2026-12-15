# Proxyfy 2.1

Print-ready Magic: The Gathering proxies from a decklist. Streamlit app.

## Run

```bash
pip install -r requirements.txt
streamlit run app.py
```

On Streamlit Community Cloud set the main file to `app.py`. The `.streamlit/config.toml`
folder carries the theme (colours, fonts), so deploy it together with the code.

## Layout

```
app.py                  entry point
.streamlit/config.toml  theme: colours, fonts, square corners
proxyfy/
  config.py             card size, paper formats, print presets, search options
  models.py             DeckEntry, DeckCard, Printing, CardFace, card groups
  decklist.py           decklist parser (Arena, MTGO, Moxfield, Archidekt)
  scryfall.py           API client: session, retries, rate limit, pagination, cascade search
  images.py             parallel downloads, corner handling, custom art (uploads, crop, art box)
  layout.py             sheet geometry: printer-safe border, centring, cut lines, edge markers
  tokens.py             which tokens a deck creates, setting token counts
  render.py             PDF and 300 DPI JPG output, fully in memory
  ui/
    app.py              the page: 01 Decklist, 02 Preview, 03 Print, Change Art dialog
    components.py       escaped HTML building blocks (tiles, sheet preview)
    services.py         cached network calls
    state.py            typed session state and deck mutations
    theme.py            cyberpunk CSS
tests/                  offline tests (pytest): test_core.py, test_v21.py
```

## Print layout

Every format has a printer-safe border (default 5 mm, adjustable 0–15 mm). The grid
always stays inside it, is centred on the sheet, and the app picks portrait or
landscape, whichever fits more cards.

Cut guides: *Full lines* run every cut from paper edge to paper edge, *Crop marks*
are short marks in the border, or *Off*. Lines are drawn under the cards, so they
show in the border and between cards but never on the art. Colour and line width
are adjustable; optional edge markers (small arrows at the border) point at every cut.
Kaufland 13x18 defaults to 0 mm because photo labs print borderless and 2x2 cards
only fit with less than 0.4 mm to spare.

## Custom art (self-proxies)

In the Change Art dialog, the *Custom image* tab takes a PNG, JPG or WebP (up to
25 MB, phone photos are turned upright). Proxy styles:

* **Art box**: keeps the card's frame and text, the picture replaces the illustration.
* **Extended art box**: same, but the picture runs to the side borders.
* **Full art**: the picture is the whole card.

Zoom and position sliders pick the crop; "Fine-tune art box" moves the art area for
showcase, retro or token frames. Works for tokens too. Custom images live in the
browser session (they are gone after a reload). On double-faced cards the front face
gets the image.

## Tokens

"Add tokens" in the preview lists every token the deck's cards create (from
Scryfall's `all_parts`), with the cards that make it. Set a number per token, or the
same number for all, then "Add all needed tokens". Tokens appear in their own group
and can get another print or custom art like any card.
