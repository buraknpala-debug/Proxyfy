# Changelog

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
