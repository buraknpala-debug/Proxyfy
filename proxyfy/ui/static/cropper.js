// Proxyfy card editor.
//
// Everything is adjusted in the browser and drawn live: drag / wheel / pinch
// the picture, drag the art box edges (classic frame), soft edges, text and
// frame colours. Nothing is sent to Python until Apply, so editing never waits
// for the server. The drawing mirrors the Python renderer:
//   crop      -> proxyfy.images.crop_to_ratio
//   soft edge -> proxyfy.images.blend_mask (linear ramps, multiplied)
//   panels    -> proxyfy.cardframe.glass (blur, dark tint, coloured rim)

const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const r3 = (v) => Math.round(v * 1000) / 1000;
const r4 = (v) => Math.round(v * 10000) / 10000;
const HEX = /^#?([0-9a-f]{6}|[0-9a-f]{3})$/i;
const normHex = (v) => {
  const m = HEX.exec((v || "").trim());
  if (!m) return null;
  const d = m[1].length === 3 ? [...m[1]].map((c) => c + c).join("") : m[1];
  return `#${d.toLowerCase()}`;
};
const BLENDS = [
  ["OFF", "Off"],
  ["ALL", "All edges"],
  ["SIDES", "Left & right"],
  ["TOP_BOTTOM", "Top & bottom"],
];
const EDGES = ["n", "e", "s", "w"];

function colourRow(name, label) {
  return `
    <div class="colour" data-colour="${name}">
      <span class="label">${label}</span>
      <input type="color" aria-label="${label} picker">
      <input type="text" class="hex" maxlength="7" spellcheck="false" aria-label="${label} hex code">
      <button type="button" class="chip" data-reset>Auto</button>
    </div>`;
}

function build(root) {
  root.innerHTML = `
    <div class="card">
      <img class="base" alt="" draggable="false">
      <div class="win"><img class="src" alt="" draggable="false"></div>
      <div class="panels"></div>
      <img class="under" alt="" draggable="false">
      <div class="text"></div>
      <div class="frame">${EDGES.map((e) => `<div class="handle ${e}" data-edge="${e}"><i></i></div>`).join("")}</div>
    </div>
    <div class="controls">
      <div class="row zoom">
        <button type="button" data-act="out" aria-label="Zoom out">−</button>
        <input type="range" class="zoom-range" step="0.01" aria-label="Zoom">
        <button type="button" data-act="in" aria-label="Zoom in">+</button>
        <button type="button" data-act="auto" class="chip">Auto</button>
      </div>
      <div class="group blend">
        <div class="title">Soft edges <button type="button" class="chip" data-act="box">Reset art box</button></div>
        <div class="seg" role="radiogroup">${BLENDS.map(([v, l]) => `<button type="button" data-blend="${v}">${l}</button>`).join("")}</div>
        <label class="row strength"><span>Strength</span><input type="range" class="width-range" step="0.005"><output></output></label>
      </div>
      <div class="group colours">
        ${colourRow("text_colour", "Text")}
        ${colourRow("frame_colour", "Frame")}
      </div>
      <button type="button" class="apply"></button>
      <div class="hint"></div>
    </div>`;
}

export default function (component) {
  const { data, setTriggerValue, parentElement } = component;
  let root = parentElement.querySelector(".pfx-editor");
  if (!root) {
    root = document.createElement("div");
    root.className = "pfx-editor";
    parentElement.appendChild(root);
    build(root);
  }
  const $ = (sel) => root.querySelector(sel);
  const card = $(".card"), win = $(".win"), src = $(".src"), base = $(".base");
  const panelsEl = $(".panels"), under = $(".under"), textEl = $(".text"), frame = $(".frame");
  const zoomRange = $(".zoom-range"), widthRange = $(".width-range"), widthOut = $(".strength output");
  const scene = data.scene;
  const classic = data.mode === "ART_BOX";

  // ----- state: lives on the element, survives reruns of the dialog -----
  const sig = `${data.image.length}|${data.image.slice(-64)}|${data.mode}`;
  if (!root.state || root.state.sig !== sig) {
    root.state = {
      sig,
      zoom: data.zoom, panX: data.pan_x, panY: data.pan_y,
      box: [...data.box],
      blend: data.blend, blendWidth: data.blend_width,
      text_colour: data.text_colour, frame_colour: data.frame_colour,
    };
  }
  const s = root.state;

  // ----- static parts of this render -----
  if (src.getAttribute("src") !== data.image) src.setAttribute("src", data.image);
  base.hidden = !scene.base;
  if (scene.base && base.getAttribute("src") !== scene.base) base.setAttribute("src", scene.base);
  under.hidden = !scene.under;
  if (scene.under && under.getAttribute("src") !== scene.under) under.setAttribute("src", scene.under);
  textEl.hidden = !scene.text;
  textEl.style.maskImage = textEl.style.webkitMaskImage = scene.text ? `url("${scene.text}")` : "none";
  panelsEl.replaceChildren(...scene.panels.map(([l, t, r, b, radius]) => {
    const p = document.createElement("div");
    p.className = "panel";
    p.dataset.radius = radius;
    Object.assign(p.style, { left: `${l * 100}%`, top: `${t * 100}%`, width: `${(r - l) * 100}%`, height: `${(b - t) * 100}%` });
    return p;
  }));
  const hasText = scene.panels.length > 0 || !!scene.text;
  $(".blend").hidden = !classic;
  frame.hidden = !classic;
  $(".colours").hidden = !hasText;
  zoomRange.min = data.zoom_range[0];
  zoomRange.max = data.zoom_range[1];
  widthRange.min = 0.01;
  widthRange.max = data.blend_max;
  $(".apply").textContent = data.apply_label;
  $(".hint").textContent = classic
    ? "Drag the picture to move it · drag the yellow handles to fit the art box · scroll or pinch to zoom"
    : "Drag to move · scroll or pinch to zoom · double-click for auto";

  // ----- drawing -----
  function placeWindow() {
    const [l, t, r, b] = classic ? s.box : [0, 0, 1, 1];
    const pos = { left: `${l * 100}%`, top: `${t * 100}%`, width: `${(r - l) * 100}%`, height: `${(b - t) * 100}%` };
    Object.assign(win.style, pos);
    Object.assign(frame.style, pos);
  }

  function placePicture() {
    const W = src.naturalWidth, H = src.naturalHeight;
    const ww = win.clientWidth, wh = win.clientHeight;
    if (!W || !H || !ww || !wh) return;
    const ratio = ww / wh;
    let cw = W / H > ratio ? H * ratio : W;
    let ch = W / H > ratio ? H : W / ratio;
    cw /= s.zoom; ch /= s.zoom;
    const cx = W / 2 + s.panX * (W - cw) / 2;
    const cy = H / 2 + s.panY * (H - ch) / 2;
    const k = ww / cw;
    src.style.width = `${W * k}px`;
    src.style.height = `${H * k}px`;
    src.style.transform = `translate3d(${-(cx - cw / 2) * k}px, ${-(cy - ch / 2) * k}px, 0)`;
    s.geo = { W, H, cw, ch, k };
    zoomRange.value = s.zoom;
  }

  function softEdges() {
    const on = classic && s.blend !== "OFF" && s.blendWidth > 0;
    if (!on) {
      win.style.maskImage = win.style.webkitMaskImage = "none";
      return;
    }
    // Same as blend_mask: feather = width x box width on every blended side.
    const ww = win.clientWidth, wh = win.clientHeight;
    const f = s.blendWidth * ww;
    const ramp = (dir, len) => {
      const px = Math.min(f, len / 2);
      return `linear-gradient(${dir}, transparent 0, #000 ${px}px, #000 calc(100% - ${px}px), transparent 100%)`;
    };
    const layers = [];
    if (s.blend === "ALL" || s.blend === "SIDES") layers.push(ramp("to right", ww));
    if (s.blend === "ALL" || s.blend === "TOP_BOTTOM") layers.push(ramp("to bottom", wh));
    win.style.maskImage = win.style.webkitMaskImage = layers.join(", ");
    win.style.maskComposite = "intersect";
    win.style.webkitMaskComposite = "source-in";
  }

  function colours() {
    const g = scene.glass;
    const text = s.text_colour || scene.auto_text;
    const frameColour = s.frame_colour || scene.auto_frame;
    const unit = card.clientWidth;
    const [r, gg, b] = [1, 3, 5].map((i) => parseInt(frameColour.slice(i, i + 2), 16));
    textEl.style.backgroundColor = text;
    for (const p of panelsEl.children) {
      Object.assign(p.style, {
        borderRadius: `${parseFloat(p.dataset.radius) * unit}px`,
        borderWidth: `${Math.max(1, g.rim * unit)}px`,
        borderColor: `rgba(${r}, ${gg}, ${b}, ${g.rim_alpha})`,
        backgroundColor: `rgba(${g.tint[0]}, ${g.tint[1]}, ${g.tint[2]}, ${g.tint[3]})`,
        backdropFilter: `blur(${Math.max(2 * unit / 1500, g.blur * unit)}px)`,
        webkitBackdropFilter: `blur(${Math.max(2 * unit / 1500, g.blur * unit)}px)`,
      });
    }
    for (const row of root.querySelectorAll(".colour")) {
      const name = row.dataset.colour;
      const value = s[name];
      const shown = value || (name === "text_colour" ? scene.auto_text : scene.auto_frame);
      const picker = row.querySelector("input[type=color]");
      const hex = row.querySelector(".hex");
      picker.value = shown;
      if (root.shadowRoot?.activeElement !== hex && document.activeElement !== hex && hex.getRootNode().activeElement !== hex) {
        hex.value = value;
        hex.placeholder = `Auto ${shown}`;
        hex.classList.remove("bad");
      }
      row.querySelector("[data-reset]").classList.toggle("on", !value);
    }
  }

  function controls() {
    for (const btn of root.querySelectorAll("[data-blend]")) {
      const on = btn.dataset.blend === s.blend;
      btn.classList.toggle("on", on);
      btn.setAttribute("aria-checked", on);
    }
    widthRange.value = s.blendWidth;
    widthOut.textContent = `${Math.round(s.blendWidth * 100)} %`;
    $(".strength").classList.toggle("off", s.blend === "OFF");
  }

  function draw() {
    placeWindow();
    placePicture();
    softEdges();
    colours();
    controls();
  }

  // ----- interaction -----
  function zoomTo(z) {
    s.zoom = clamp(z, data.zoom_range[0], data.zoom_range[1]);
    placePicture();
  }
  function moveBy(dx, dy) {
    const g = s.geo;
    if (!g) return;
    const freeX = (g.W - g.cw) / 2, freeY = (g.H - g.ch) / 2;
    if (freeX > 0) s.panX = clamp(s.panX - dx / g.k / freeX, -1, 1);
    if (freeY > 0) s.panY = clamp(s.panY - dy / g.k / freeY, -1, 1);
    placePicture();
  }
  function moveEdge(edge, dx, dy) {
    const w = card.clientWidth, h = card.clientHeight, m = data.min_box;
    const b = s.box;
    if (edge === "w") b[0] = clamp(b[0] + dx / w, 0, b[2] - m);
    if (edge === "e") b[2] = clamp(b[2] + dx / w, b[0] + m, 1);
    if (edge === "n") b[1] = clamp(b[1] + dy / h, 0, b[3] - m);
    if (edge === "s") b[3] = clamp(b[3] + dy / h, b[1] + m, 1);
    placeWindow();
    placePicture();
    softEdges();
  }
  function setColour(name, value) {
    s[name] = value;
    colours();
  }
  function apply() {
    setTriggerValue("apply", {
      zoom: r3(s.zoom), pan_x: r3(s.panX), pan_y: r3(s.panY),
      box: s.box.map(r4),
      blend: s.blend, blend_width: r3(s.blendWidth),
      text_colour: s.text_colour, frame_colour: s.frame_colour,
    });
  }

  if (!root.wired) {
    root.wired = true;
    const pointers = new Map();
    let pinch = 0, edge = null, frameReq = 0, pending = null;
    // Coalesce pointer moves into one update per animation frame.
    const schedule = (fn) => {
      pending = fn;
      if (!frameReq) frameReq = requestAnimationFrame(() => { frameReq = 0; const f = pending; pending = null; f && f(); });
    };
    let acc = [0, 0];
    card.addEventListener("pointerdown", (e) => {
      if (e.button > 0) return;
      card.setPointerCapture(e.pointerId);
      pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      const handle = e.target.closest?.("[data-edge]");
      edge = pointers.size === 1 && handle ? handle.dataset.edge : null;
      card.classList.add("active");
      if (pointers.size === 2) {
        edge = null;
        const [a, c] = [...pointers.values()];
        pinch = Math.hypot(a.x - c.x, a.y - c.y);
      }
    });
    card.addEventListener("pointermove", (e) => {
      const prev = pointers.get(e.pointerId);
      if (!prev) return;
      pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (pointers.size === 1) {
        acc[0] += e.clientX - prev.x;
        acc[1] += e.clientY - prev.y;
        schedule(() => {
          const [dx, dy] = acc; acc = [0, 0];
          if (edge) root.api.moveEdge(edge, dx, dy); else root.api.moveBy(dx, dy);
        });
      } else if (pointers.size === 2) {
        const [a, c] = [...pointers.values()];
        const dist = Math.hypot(a.x - c.x, a.y - c.y);
        if (pinch) { const f = dist / pinch; schedule(() => root.api.zoomTo(root.state.zoom * f)); }
        pinch = dist;
      }
    });
    const end = (e) => {
      pointers.delete(e.pointerId);
      pinch = 0;
      if (!pointers.size) { edge = null; card.classList.remove("active"); }
    };
    card.addEventListener("pointerup", end);
    card.addEventListener("pointercancel", end);
    card.addEventListener("wheel", (e) => {
      e.preventDefault();
      const f = Math.exp(-e.deltaY * 0.0015);
      schedule(() => root.api.zoomTo(root.state.zoom * f));
    }, { passive: false });
    card.addEventListener("dblclick", () => root.api.reset());
    zoomRange.addEventListener("input", () => root.api.zoomTo(parseFloat(zoomRange.value)));
    $("[data-act=in]").addEventListener("click", () => root.api.zoomTo(root.state.zoom * 1.15));
    $("[data-act=out]").addEventListener("click", () => root.api.zoomTo(root.state.zoom / 1.15));
    $("[data-act=auto]").addEventListener("click", () => root.api.reset());
    $("[data-act=box]").addEventListener("click", () => root.api.resetBox());
    for (const btn of root.querySelectorAll("[data-blend]")) {
      btn.addEventListener("click", () => root.api.setBlend(btn.dataset.blend));
    }
    widthRange.addEventListener("input", () => root.api.setBlendWidth(parseFloat(widthRange.value)));
    for (const row of root.querySelectorAll(".colour")) {
      const name = row.dataset.colour;
      const hex = row.querySelector(".hex");
      row.querySelector("input[type=color]").addEventListener("input", (e) => {
        hex.value = e.target.value;
        hex.classList.remove("bad");
        root.api.setColour(name, e.target.value);
      });
      hex.addEventListener("input", () => {
        const v = hex.value.trim();
        if (!v) { hex.classList.remove("bad"); root.api.setColour(name, ""); return; }
        const n = normHex(v);
        hex.classList.toggle("bad", !n);
        if (n) root.api.setColour(name, n);
      });
      hex.addEventListener("blur", () => { hex.value = root.state[name]; hex.classList.remove("bad"); });
      row.querySelector("[data-reset]").addEventListener("click", () => { hex.value = ""; root.api.setColour(name, ""); });
    }
    $(".apply").addEventListener("click", () => root.api.apply());
    src.addEventListener("load", () => root.api.draw());
    new ResizeObserver(() => root.api.draw()).observe(card);
  }

  // Handlers call through root.api so they always use this render's data.
  root.api = {
    draw, zoomTo, moveBy, moveEdge, setColour, apply,
    reset() { Object.assign(s, { zoom: data.zoom_range[0], panX: data.auto[0], panY: data.auto[1] }); placePicture(); },
    resetBox() { s.box = [...data.default_box]; draw(); },
    setBlend(v) { s.blend = v; softEdges(); controls(); },
    setBlendWidth(v) { s.blendWidth = v; softEdges(); controls(); },
  };
  draw();
}
