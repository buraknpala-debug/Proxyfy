# Proxyfy 2.3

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
  images.py             parallel downloads, corner handling, uploads (crop, auto crop, art box blend)
  cardframe.py          drawn card frames: borderless layout, mana symbols, rules text, proxy name plate
  compose.py            final pixels of a face: scan + custom art + proxy name
  assets/               bundled fonts (OFL, see assets/fonts/NOTICE.md) and the mana glyph map
  layout.py             sheet geometry: printer-safe border, centring, cut lines, edge markers
  tokens.py             which tokens a deck creates, setting token counts
  render.py             PDF and 300 DPI JPG output, fully in memory
  ui/
    app.py              the page: 01 Decklist, 02 Preview, 03 Print, Change Art dialog
    cropper.py          live card editor (Streamlit v2 component, static/cropper.js + .css)
    components.py       escaped HTML building blocks (tiles, sheet preview)
    services.py         cached network calls
    state.py            typed session state and deck mutations
    theme.py            cyberpunk CSS
tests/                  offline tests (pytest): test_core.py, test_v21.py, test_v22.py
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

* **Borderless** (default): your picture runs edge to edge; name, mana cost, type
  line, rules text and power/toughness (or loyalty/defense) are drawn from the
  Scryfall data on frosted glass panels on top. Works for every card type: creatures,
  spells, lands, planeswalkers, sagas, battles, split, adventure and double-faced
  cards, tokens.
* **Full art**: only your picture (plus the title if the card has a proxy name).
* **Classic frame**: keeps the printed frame and replaces the illustration. Only
  offered for frames with the standard art box (not planeswalkers, sagas, split cards
  or battles).

Everything is adjusted live in the browser and only sent to the server on Apply:

* Drag to move, scroll, pinch or use −/+ to zoom. "Auto" (or double-click) returns
  to the suggested crop, which keeps the busiest part of the picture in view.
* Classic frame: drag the yellow handles to fit the art box; *Soft edges* fades the
  picture into the frame on all edges, only left & right, only top & bottom, or off,
  with a strength slider.
* Borderless, and Full art or Classic frame with a proxy name: pick the text colour
  and the frame (panel rim) colour with a colour well or a hex code; *Auto* uses
  white text and the card's colour.

The editor draws the same layers as the print renderer (glass panels, recoloured
text, soft-edge ramps), so the preview matches the PDF.

## Proxy names

"Proxy name" in the Change Art dialog prints your own title on the card, with the
real name in brackets on a small panel below it. On Scryfall images the title bar is
covered by a glass plate; on sideways cards (split, battle) the name sits in a
banner on the top border. Names are cut to 40 characters and shrink to fit.

## Tokens

"Add tokens" in the preview lists every token the deck's cards create (from
Scryfall's `all_parts`), with the cards that make it. Set a number per token, or the
same number for all, then "Add all needed tokens". Tokens appear in their own group
and can get another print or custom art like any card.
