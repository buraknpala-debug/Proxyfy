// Proxyfy crop editor: drag to move, wheel / pinch / slider to zoom.
// Everything happens in the browser, so the picture follows the finger without
// a server round trip. The crop is sent to Python when a gesture ends.
// Crop maths mirror proxyfy.images.crop_to_ratio exactly.

const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const r3 = (v) => Math.round(v * 1000) / 1000;
const keyOf = (s) => `${s.zoom.toFixed(3)}|${s.panX.toFixed(3)}|${s.panY.toFixed(3)}`;

function build(root, [minZoom, maxZoom]) {
  root.innerHTML = `
    <div class="card" part="card">
      <div class="win"><img class="src" alt="" draggable="false"></div>
      <img class="layer" alt="" draggable="false">
      <img class="result" alt="" draggable="false">
    </div>
    <div class="bar">
      <button type="button" data-act="out" aria-label="Zoom out">−</button>
      <input type="range" min="${minZoom}" max="${maxZoom}" step="0.01" aria-label="Zoom">
      <button type="button" data-act="in" aria-label="Zoom in">+</button>
      <button type="button" data-act="auto" class="auto">Auto</button>
    </div>
    <div class="hint">Drag to move · scroll or pinch to zoom</div>`;
}

export default function (component) {
  const { data, setStateValue, parentElement } = component;
  let root = parentElement.querySelector(".pfx-cropper");
  if (!root) {
    root = document.createElement("div");
    root.className = "pfx-cropper";
    parentElement.appendChild(root);
    build(root, data.zoom_range);
  }
  const card = root.querySelector(".card");
  const win = root.querySelector(".win");
  const src = root.querySelector(".src");
  const layer = root.querySelector(".layer");
  const result = root.querySelector(".result");
  const slider = root.querySelector("input");

  // ----- state (kept on the element across re-renders) -----
  const fresh = !root.state || root.state.image !== data.image || root.state.box.join() !== data.box.join();
  if (fresh) {
    root.state = { image: data.image, box: data.box, zoom: data.zoom, panX: data.pan_x, panY: data.pan_y, auto: data.auto };
  }
  const s = root.state;
  s.resultFor = data.result_for;

  const [l, t, r, b] = data.box;
  Object.assign(win.style, { left: `${l * 100}%`, top: `${t * 100}%`, width: `${(r - l) * 100}%`, height: `${(b - t) * 100}%` });
  if (src.getAttribute("src") !== data.image) src.setAttribute("src", data.image);
  if (layer.getAttribute("src") !== data.layer) layer.setAttribute("src", data.layer || "");
  if (result.getAttribute("src") !== data.result) result.setAttribute("src", data.result || "");
  layer.hidden = !data.layer;

  function place() {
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
    Object.assign(src.style, {
      width: `${W * k}px`, height: `${H * k}px`,
      transform: `translate(${-(cx - cw / 2) * k}px, ${-(cy - ch / 2) * k}px)`,
    });
    s.geo = { W, H, cw, ch, k };
    slider.value = s.zoom;
    result.classList.toggle("show", !s.active && s.resultFor === keyOf(s));
  }

  let timer = null;
  function commit(delay) {
    clearTimeout(timer);
    timer = setTimeout(() => {
      s.active = false;
      setStateValue("crop", { zoom: r3(s.zoom), pan_x: r3(s.panX), pan_y: r3(s.panY) });
      place();
    }, delay);
  }
  function setZoom(z) {
    s.zoom = clamp(z, data.zoom_range[0], data.zoom_range[1]);
    s.active = true;
    place();
  }
  function moveBy(dx, dy) {
    const g = s.geo;
    if (!g) return;
    const freeX = (g.W - g.cw) / 2, freeY = (g.H - g.ch) / 2;
    if (freeX > 0) s.panX = clamp(s.panX - dx / g.k / freeX, -1, 1);
    if (freeY > 0) s.panY = clamp(s.panY - dy / g.k / freeY, -1, 1);
    place();
  }

  if (!root.wired) {
    root.wired = true;
    const pointers = new Map();
    let pinch = 0;
    card.addEventListener("pointerdown", (e) => {
      card.setPointerCapture(e.pointerId);
      pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      root.state.active = true;
      result.classList.remove("show");
      if (pointers.size === 2) {
        const [a, c] = [...pointers.values()];
        pinch = Math.hypot(a.x - c.x, a.y - c.y);
      }
    });
    card.addEventListener("pointermove", (e) => {
      const prev = pointers.get(e.pointerId);
      if (!prev) return;
      pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (pointers.size === 1) {
        root.move(e.clientX - prev.x, e.clientY - prev.y);
      } else if (pointers.size === 2) {
        const [a, c] = [...pointers.values()];
        const dist = Math.hypot(a.x - c.x, a.y - c.y);
        if (pinch) root.zoomTo(root.state.zoom * dist / pinch);
        pinch = dist;
      }
    });
    const end = (e) => {
      pointers.delete(e.pointerId);
      pinch = 0;
      if (!pointers.size) root.commit(0);
    };
    card.addEventListener("pointerup", end);
    card.addEventListener("pointercancel", end);
    card.addEventListener("wheel", (e) => {
      e.preventDefault();
      root.zoomTo(root.state.zoom * Math.exp(-e.deltaY * 0.0015));
      root.commit(350);
    }, { passive: false });
    card.addEventListener("dblclick", () => root.reset());
    slider.addEventListener("input", () => root.zoomTo(parseFloat(slider.value)));
    slider.addEventListener("change", () => root.commit(0));
    root.querySelector("[data-act=in]").addEventListener("click", () => { root.zoomTo(root.state.zoom * 1.15); root.commit(250); });
    root.querySelector("[data-act=out]").addEventListener("click", () => { root.zoomTo(root.state.zoom / 1.15); root.commit(250); });
    root.querySelector("[data-act=auto]").addEventListener("click", () => root.reset());
    src.addEventListener("load", () => root.place());
    result.addEventListener("load", () => root.place());
    new ResizeObserver(() => root.place()).observe(card);
  }
  // handlers call through root so they always see the latest closures
  root.place = place;
  root.move = moveBy;
  root.zoomTo = setZoom;
  root.commit = commit;
  root.reset = () => {
    Object.assign(root.state, { zoom: data.zoom_range[0], panX: root.state.auto[0], panY: root.state.auto[1] });
    commit(0);
  };
  place();
}
