"""Visual identity: "Neon Grimoire" — cyberpunk HUD meets Magic card frames.

Colours and fonts that Streamlit can set natively live in ``.streamlit/config.toml``;
this module only adds what the theme system cannot express (notched corners,
glow, scanlines, the responsive card grid, the custom loader).
"""

from __future__ import annotations

NEON = "#FCEE0A"
CYAN = "#00E5FF"
MAGENTA = "#FF2A6D"
INK = "#07070A"
PANEL = "#0F0F14"
LINE = "#2A2A33"
TEXT = "#ECE9DC"
MUTED = "#8C8A80"

_NOTCH = "polygon(0 0, calc(100% - 12px) 0, 100% 12px, 100% 100%, 12px 100%, 0 calc(100% - 12px))"
_NOTCH_SM = "polygon(0 0, calc(100% - 8px) 0, 100% 8px, 100% 100%, 8px 100%, 0 calc(100% - 8px))"

_LOADER_SHAPES = [
    '<polygon points="50,10 85,70 15,70"/>',
    '<rect x="22" y="22" width="56" height="56"/>',
    '<polygon points="50,10 88,38 74,82 26,82 12,38"/>',
    '<polygon points="50,10 85,30 85,70 50,90 15,70 15,30"/>',
    '<circle cx="50" cy="50" r="36"/>',
]


def _loader_frames() -> str:
    """Morphing mana-shape spinner (kept from v1, generated instead of hand-written)."""
    step = 100 / len(_LOADER_SHAPES)
    frames = []
    for i, shape in enumerate(_LOADER_SHAPES + _LOADER_SHAPES[:1]):
        svg = (
            "data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100' "
            "fill='none' stroke='%23FCEE0A' stroke-width='8' stroke-linejoin='round'>" + shape + "</svg>"
        )
        frames.append(f'{min(100, i * step):.1f}% {{ background-image: url("{svg}"); }}')
    return "@keyframes pfx-shape { " + " ".join(frames) + " }"


BASE_CSS = f"""
<style>
:root {{
  --neon: {NEON}; --cyan: {CYAN}; --magenta: {MAGENTA};
  --ink: {INK}; --panel: {PANEL}; --line: {LINE}; --text: {TEXT}; --muted: {MUTED};
  --notch: {_NOTCH}; --notch-sm: {_NOTCH_SM};
}}

/* ---------- canvas ---------- */
.stApp {{
  background:
    radial-gradient(1200px 600px at 85% -10%, rgba(0,229,255,.08), transparent 60%),
    radial-gradient(900px 500px at -10% 10%, rgba(252,238,10,.07), transparent 60%),
    linear-gradient(rgba(255,255,255,.025) 1px, transparent 1px) 0 0 / 100% 32px,
    linear-gradient(90deg, rgba(255,255,255,.025) 1px, transparent 1px) 0 0 / 32px 100%,
    repeating-linear-gradient(0deg, rgba(255,255,255,.012) 0 1px, transparent 1px 3px),
    var(--ink);
  background-attachment: fixed;
}}
header[data-testid="stHeader"] {{ background: transparent; }}
[data-testid="stDecoration"] {{ display: none; }}
.block-container {{ padding-top: 2.2rem; padding-bottom: 6rem; max-width: 1280px; }}
@media (max-width: 640px) {{ .block-container {{ padding: 1.2rem .8rem 6rem; }} }}

/* ---------- hero ---------- */
.pfx-hero {{ position: relative; padding: 8px 0 18px; margin-bottom: 8px; border-bottom: 1px solid var(--line); }}
.pfx-kicker {{ font-size: .72rem; letter-spacing: .35em; color: var(--cyan); text-transform: uppercase; }}
.pfx-logo {{
  position: relative; display: inline-block; margin: 4px 0 2px;
  font-family: "Cinzel", serif; font-weight: 900; letter-spacing: .08em;
  font-size: clamp(2.4rem, 8vw, 4.6rem); line-height: 1; color: var(--neon);
  text-shadow: 0 0 18px rgba(252,238,10,.35);
}}
.pfx-logo::before, .pfx-logo::after {{
  content: attr(data-text); position: absolute; inset: 0; pointer-events: none;
}}
.pfx-logo::before {{ color: var(--cyan); transform: translate(-2px, 0); clip-path: inset(0 0 62% 0); opacity: .75; animation: pfx-glitch 4.5s infinite steps(1); }}
.pfx-logo::after  {{ color: var(--magenta); transform: translate(2px, 0); clip-path: inset(58% 0 0 0); opacity: .75; animation: pfx-glitch 3.7s infinite reverse steps(1); }}
@keyframes pfx-glitch {{ 0%, 92%, 100% {{ transform: translate(0); opacity: 0; }} 93% {{ transform: translate(-3px, 1px); opacity: .8; }} 96% {{ transform: translate(3px, -1px); opacity: .8; }} }}
.pfx-brand {{ display: flex; align-items: flex-end; gap: 14px; flex-wrap: wrap; }}
.pfx-version {{
  margin-bottom: .55em; padding: 3px 10px; font-size: clamp(.9rem, 2.4vw, 1.15rem); font-weight: 700; letter-spacing: .12em;
  color: var(--ink); background: var(--cyan); box-shadow: 0 0 14px rgba(0,229,255,.45); clip-path: var(--notch-sm);
}}
.pfx-tagline {{ color: var(--muted); font-size: 1rem; margin-top: 6px; }}
.pfx-tagline b {{ color: var(--text); font-weight: 600; }}
.pfx-pips {{ position: absolute; right: 0; top: 14px; display: flex; gap: 8px; }}
.pfx-pip {{ width: 14px; height: 14px; transform: rotate(45deg); box-shadow: 0 0 10px currentColor; background: currentColor; }}
@media (max-width: 640px) {{ .pfx-pips {{ position: static; margin-top: 14px; }} }}

/* ---------- section headings ---------- */
.pfx-step {{ display: flex; align-items: baseline; gap: 12px; margin: 30px 0 10px; }}
.pfx-step-no {{ font-size: .8rem; color: var(--ink); background: var(--neon); padding: 2px 8px; letter-spacing: .1em; clip-path: var(--notch-sm); font-weight: 700; }}
.pfx-step-title {{ font-size: 1.25rem; font-weight: 700; letter-spacing: .16em; text-transform: uppercase; color: var(--text); }}
.pfx-step-sub {{ color: var(--muted); font-size: .85rem; margin-left: auto; text-align: right; }}
@media (max-width: 640px) {{ .pfx-step {{ flex-wrap: wrap; }} .pfx-step-sub {{ margin-left: 0; text-align: left; width: 100%; }} }}

.pfx-group {{
  display: flex; align-items: center; gap: 12px; margin: 26px 0 10px;
  font-family: "Cinzel", serif; font-weight: 700; font-size: 1.15rem; letter-spacing: .12em;
  color: var(--neon); text-transform: uppercase; text-shadow: 0 0 10px rgba(252,238,10,.3);
}}
.pfx-group::after {{ content: ""; flex: 1; height: 1px; background: linear-gradient(90deg, rgba(252,238,10,.5), transparent); }}
.pfx-group small {{ font-family: "Chakra Petch", sans-serif; color: var(--muted); font-size: .8rem; letter-spacing: .1em; text-shadow: none; }}

/* ---------- panels (bordered containers) ---------- */
[data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"]) ,
.stVerticalBlock[class*="st-key-panel"] {{
  background: linear-gradient(180deg, rgba(255,255,255,.025), rgba(255,255,255,0)) , var(--panel);
}}
.stVerticalBlock[class*="st-key-panel"] {{ border: 1px solid var(--line); padding: 18px; clip-path: var(--notch); position: relative; }}
.stVerticalBlock[class*="st-key-panel"]::before {{
  content: ""; position: absolute; top: 0; left: 0; width: 64px; height: 2px; background: var(--neon); box-shadow: 0 0 10px var(--neon);
}}
@media (max-width: 640px) {{ .stVerticalBlock[class*="st-key-panel"] {{ padding: 12px; }} }}

/* ---------- inputs ---------- */
textarea {{ font-family: "Chakra Petch", ui-monospace, monospace !important; font-size: .95rem !important; line-height: 1.5 !important; }}
[data-baseweb="input"]:focus-within, [data-baseweb="textarea"]:focus-within, [data-baseweb="select"] > div:focus-within {{
  box-shadow: 0 0 0 1px var(--neon), 0 0 12px rgba(252,238,10,.25) !important;
}}
[data-baseweb="popover"] ul[role="listbox"] {{ border: 1px solid var(--neon); }}
label p {{ letter-spacing: .04em; }}

/* ---------- buttons (touch friendly, notched) ---------- */
.stButton > button, .stDownloadButton > button, [data-testid="stPopover"] button {{
  min-height: 44px; letter-spacing: .12em; text-transform: uppercase; font-weight: 600;
  clip-path: var(--notch-sm); transition: background .15s, color .15s, box-shadow .15s, border-color .15s;
}}
.stButton > button[kind="primary"], .stDownloadButton > button[kind="primary"] {{
  background: var(--neon); color: var(--ink); border: 1px solid var(--neon);
  box-shadow: 0 0 18px rgba(252,238,10,.35);
}}
.stButton > button[kind="primary"]:hover, .stDownloadButton > button[kind="primary"]:hover {{
  background: #fff35a; color: var(--ink); box-shadow: 0 0 28px rgba(252,238,10,.6);
}}
.stButton > button[kind="secondary"] {{ background: transparent; border: 1px solid var(--line); color: var(--text); }}
.stButton > button[kind="secondary"]:hover {{ border-color: var(--neon); color: var(--neon); box-shadow: 0 0 10px rgba(252,238,10,.25); }}
.stButton > button:focus-visible {{ outline: 2px solid var(--cyan); outline-offset: 2px; }}

/* ---------- progress / alerts ---------- */
[data-testid="stProgress"] [role="progressbar"] > div > div {{ background: linear-gradient(90deg, var(--neon), #fff79a); box-shadow: 0 0 10px var(--neon); }}
[data-testid="stAlert"] {{ clip-path: var(--notch-sm); }}

/* ---------- card tiles ---------- */
.pfx-card {{ position: relative; }}
.pfx-art {{
  position: relative; aspect-ratio: 63 / 88; overflow: hidden; border-radius: 4.7% / 3.4%;
  background:
    linear-gradient(110deg, transparent 30%, rgba(252,238,10,.09) 50%, transparent 70%) 0 0 / 250% 100%,
    repeating-linear-gradient(45deg, #121218 0 6px, #16161d 6px 12px);
  animation: pfx-shimmer 1.6s linear infinite;
  outline: 1px solid var(--line); transition: transform .18s ease, box-shadow .18s ease, outline-color .18s;
}}
.pfx-art img {{ position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; display: block; }}
@keyframes pfx-shimmer {{ to {{ background-position: -250% 0, 0 0; }} }}
@media (hover: hover) {{
  [class*="st-key-tile_"]:hover .pfx-art {{ transform: translateY(-3px); outline-color: var(--neon); box-shadow: 0 8px 24px rgba(0,0,0,.6), 0 0 16px rgba(252,238,10,.28); }}
}}
.pfx-qty {{
  position: absolute; top: 7%; left: -4px; z-index: 2; padding: 2px 8px 2px 10px;
  background: var(--neon); color: var(--ink); font-weight: 700; font-size: .85rem; letter-spacing: .04em;
  clip-path: polygon(0 0, 100% 0, calc(100% - 6px) 100%, 0 100%); box-shadow: 0 0 10px rgba(252,238,10,.5);
}}
.pfx-faces {{ position: absolute; top: 7%; right: 6px; z-index: 2; padding: 1px 6px; font-size: .72rem; background: rgba(7,7,10,.85); color: var(--cyan); border: 1px solid var(--cyan); }}
.pfx-badge {{ position: absolute; top: 17%; right: 6px; z-index: 2; padding: 1px 6px; font-size: .68rem; letter-spacing: .08em; text-transform: uppercase; background: rgba(7,7,10,.85); color: var(--magenta); border: 1px solid var(--magenta); }}
.pfx-made-by {{ font-size: .72rem; color: var(--muted); text-align: center; margin: 2px 0 4px; line-height: 1.3; }}
.pfx-name {{
  margin-top: 8px; font-size: .9rem; line-height: 1.3; color: var(--text); text-align: center;
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; min-height: 2.6em;
}}
.pfx-print {{ text-align: center; font-size: .72rem; color: var(--muted); letter-spacing: .08em; margin-top: 2px; }}

/* responsive grid: keyed containers become a CSS grid (columns are set per render) */
[class*="st-key-grid_"] {{ display: grid !important; gap: 18px 14px !important; align-items: start; }}
[class*="st-key-grid_"] > div {{ width: auto !important; min-width: 0; }}
[class*="st-key-tile_"], [class*="st-key-ptile_"] {{ gap: 8px !important; }}
[class*="st-key-tile_"] [data-testid="stMarkdownContainer"],
[class*="st-key-ptile_"] [data-testid="stMarkdownContainer"] {{ margin-bottom: 0 !important; }}
[class*="st-key-tile_"] .stButton > button {{ min-height: 40px; font-size: .78rem; letter-spacing: .1em; padding: 0 6px; }}

[class*="st-key-pgrid_"] {{ display: grid !important; grid-template-columns: repeat(auto-fill, minmax(140px, 1fr)); gap: 16px 12px !important; }}
[class*="st-key-pgrid_"] > div {{ width: auto !important; min-width: 0; }}
[class*="st-key-ptile_"] {{ gap: 6px !important; }}
@media (max-width: 480px) {{ [class*="st-key-pgrid_"] {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}

/* sheet preview */
.pfx-sheet {{ display: flex; gap: 18px; align-items: center; flex-wrap: wrap; }}
.pfx-sheet svg {{ width: 150px; height: auto; flex: none; filter: drop-shadow(0 0 14px rgba(0,229,255,.15)); }}
.pfx-stats {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px 22px; flex: 1; min-width: 200px; }}
.pfx-stat b {{ display: block; font-size: 1.4rem; color: var(--neon); line-height: 1.1; }}
.pfx-stat span {{ font-size: .72rem; letter-spacing: .14em; text-transform: uppercase; color: var(--muted); }}
.pfx-note {{ color: var(--muted); font-size: .82rem; margin-top: 6px; }}
.pfx-note.warn {{ color: var(--magenta); }}

/* chips for not-found list */
.pfx-chips {{ display: flex; flex-wrap: wrap; gap: 6px; }}
.pfx-chip {{ padding: 3px 9px; border: 1px solid var(--magenta); color: #ffb3c8; font-size: .82rem; clip-path: var(--notch-sm); }}

/* ---------- floating "to top" ---------- */
a.pfx-top {{
  position: fixed; right: 22px; bottom: 26px; z-index: 999; display: flex; align-items: center; gap: 8px;
  padding: 10px 16px; background: var(--ink); color: var(--neon) !important; border: 1px solid var(--neon);
  text-decoration: none !important; font-weight: 700; letter-spacing: .16em; font-size: .78rem;
  clip-path: var(--notch-sm); box-shadow: 0 0 16px rgba(252,238,10,.25);
}}
a.pfx-top:hover {{ background: var(--neon); color: var(--ink) !important; }}
@media (max-width: 640px) {{ a.pfx-top {{ right: 14px; bottom: 16px; padding: 12px 14px; }} a.pfx-top span {{ display: none; }} }}

/* ---------- loader (morphing mana shapes) ---------- */
{_loader_frames()}
@keyframes pfx-spin {{ 0%, 25% {{ transform: rotate(0); animation-timing-function: cubic-bezier(.75,0,.25,1); }} 100% {{ transform: rotate(360deg); }} }}
[data-testid="stSpinner"] i, [data-testid="stSpinner"] svg {{ display: none !important; }}
[data-testid="stSpinner"] > div {{ display: flex; align-items: center; gap: 14px; color: var(--neon); letter-spacing: .14em; text-transform: uppercase; }}
[data-testid="stSpinner"] > div::before {{
  content: ""; width: 28px; height: 28px; flex: none; background-size: contain; background-repeat: no-repeat;
  animation: pfx-shape 7.5s infinite, pfx-spin 1.5s infinite;
}}

/* ---------- dialog ---------- */
[data-testid="stDialog"] [role="dialog"] {{ border: 1px solid var(--neon); box-shadow: 0 0 40px rgba(252,238,10,.18); }}

@media (prefers-reduced-motion: reduce) {{
  *, *::before, *::after {{ animation: none !important; transition: none !important; }}
}}
</style>
"""


def grid_css(columns: int) -> str:
    """Grid template for the card grids. Desktop uses the chosen column count,
    tablets and phones clamp it so cards stay readable and tappable."""
    tablet = min(columns, 4)
    phone = min(columns, 3)
    small = min(columns, 2)
    return f"""
<style>
[class*="st-key-grid_"] {{ grid-template-columns: repeat({columns}, minmax(0, 1fr)); }}
@media (max-width: 1024px) {{ [class*="st-key-grid_"] {{ grid-template-columns: repeat({tablet}, minmax(0, 1fr)); }} }}
@media (max-width: 640px)  {{ [class*="st-key-grid_"] {{ grid-template-columns: repeat({phone}, minmax(0, 1fr)); }} }}
@media (max-width: 480px)  {{ [class*="st-key-grid_"] {{ grid-template-columns: repeat({small}, minmax(0, 1fr)); }} }}
</style>
"""
