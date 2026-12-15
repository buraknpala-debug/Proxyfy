# Changelog

## 2.3 (December 2026)

### New
* **Live card editor.** The whole custom image editor now runs in the browser: crop,
  zoom, art box, soft edges and colours update instantly while you drag, with no
  server round trip and no page lag. The server is only asked once, on Apply (which
  now sits right under the card).
* **Art box handles.** In the Classic frame style, drag the four yellow handles to fit
  the picture to the frame. Replaces the fine-tune sliders. "Reset art box" goes back.
* **Soft edge modes.** Off, All edges, Left & right, or Top & bottom, with a strength
  slider (1 to 25 % of the art box width). Same ramps in preview and print.
* **Text and frame colours.** Colour well plus hex code (`#fcee0a` or `#fe0`) for the
  text and for the panel rims of Borderless cards and of proxy-name titles (Full art,
  Classic frame). "Auto" keeps white text and the card's colour.

### Changed
* The editor preview is drawn from the same layers as the print renderer (glass
  panels, recolourable text, mana symbols), so it matches the PDF.
* Hex colour parsing is strict; invalid input is ignored and marked red.


## 2.2.1 (December 2026)

### Fixed
* Change Art crashed with `AttributeError` after an update while the browser tab
  stayed open: the session still held cards created by the previous version. State
  from another version is now discarded and the deck is reloaded automatically
  (custom images and proxy names of that session have to be set again).
* Print comparison no longer depends on the exact data class, so old objects can't
  crash it.

### New
* Version badge next to the logo (and in the tab title and footer), so you can see at
  a glance which version is live after a deploy.

## 2.2 (December 2026)

### New
* **Borderless self-proxies.** New default style for custom images: your picture fills
  the card edge to edge and the card's text is drawn on top from Scryfall data, on
  frosted glass panels with a rim in the card's colour. Real mana symbols (Mana font),
  bold loyalty/chapter prefixes, italic reminder text, auto-shrinking rules text.
  Works for every card type, including planeswalkers, sagas, battles, split,
  adventure and double-faced cards and tokens.
* **Proxy names.** Give any card (tokens too) its own title; the real name appears
  below it in brackets. Works with Scryfall images, custom art and every style.
* **Live crop editor.** Drag to move, scroll/pinch/buttons to zoom, all in the
  browser without waiting for the server. Starts from an automatic crop that keeps the
  subject in view; "Auto" goes back to it. Shows the exact finished card when idle.
* **Blend edges** for the classic frame: soft edges and rounded corners into the frame.
* Sharper previews in the dialog (750 px instead of 488 px).

### Changed
* "Extended art box" removed: the borderless style replaces it. "Art box" is now
  "Classic frame" and only offered where the frame has the standard art box.
* Zoom/move sliders replaced by the crop editor.
* Zip contains `app.py` and `proxyfy/` at the top level (no extra folder).

### Code
* New modules `cardframe.py` (drawn frames), `compose.py` (face composition),
  `ui/cropper.py` + `ui/static/` (component). `FaceText` model, card text kept per
  face from Scryfall (`layout`, `frame`, costs, rules text, stats).
* Bundled OFL fonts: Cinzel, Crimson Pro, Mana (see `proxyfy/assets/fonts/NOTICE.md`).
* 20 new tests (`tests/test_v22.py`), 85 in total; ruff clean.

## 2.1 (December 2026)

### New
* **Custom art / self-proxies.** Upload your own image in the Change Art dialog
  (new *Custom image* tab) and pick a proxy style: Art box (keep frame and text),
  Extended art box, or Full art. Zoom, move and fine-tune the art box with a live
  preview; apply to all or only some copies. Custom cards get a "Custom" badge.
* **Tokens.** "Add tokens" finds every token the deck creates, shows which cards make
  it, and adds them in the numbers you choose ("Set all" for one number for all).
  Tokens have their own group and support Change Art and custom images.
* **Cut guides.** New *Full lines* style: every cut line runs to the paper edge and
  through the gaps between cards, never over the art. Edge markers (arrows at the
  border) point at each cut. Adjustable colour and line width. Classic crop marks and
  Off are still available. The sheet preview shows the guides.

### Changed
* Max upload size 25 MB (was 5 MB) for phone photos.
* Placement and rendering pipeline works on prepared images per key, so a custom
  image used on many copies is embedded once.

### Code
* New module `tokens.py`, `CustomArt` model, `CutGuides` settings, `ArtMode` and
  `GuideStyle` enums. `PrintJob.cut_marks` (bool) is replaced by `PrintJob.guides`.
* 36 new offline tests (`tests/test_v21.py`), 64 in total; ruff clean.
