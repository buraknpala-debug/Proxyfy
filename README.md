# Proxyfy 2.0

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
  images.py             parallel downloads, corner handling
  layout.py             sheet geometry: printer-safe border, centring, cut marks
  render.py             PDF and 300 DPI JPG output, fully in memory
  ui/
    app.py              the page: 01 Decklist, 02 Preview, 03 Print, Change Art dialog
    components.py       escaped HTML building blocks (tiles, sheet preview)
    services.py         cached network calls
    state.py            typed session state and deck mutations
    theme.py            cyberpunk CSS
tests/test_core.py      offline tests (pytest)
```

## Print layout

Every format has a printer-safe border (default 5 mm, adjustable 0–15 mm). The grid
always stays inside it, is centred on the sheet, and the app picks portrait or
landscape, whichever fits more cards. Optional crop marks are drawn in the border.
Kaufland 13x18 defaults to 0 mm because photo labs print borderless and 2x2 cards
only fit with less than 0.4 mm to spare.
