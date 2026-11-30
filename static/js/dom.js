// Small DOM helpers used everywhere.

// The first element that matches a CSS selector.
export const $ = (sel, root = document) => root.querySelector(sel);

// Call at the start of an async page render; after each await, `if (stale()) return;`.
// If you moved to another page while the data loaded, the late render does not replace it.
export function routeGuard() {
  const hash = location.hash;
  return () => location.hash !== hash;
}

// el("div", { class: "card", onclick: fn }, child1, "text", [child2, child3])
// "class" sets the class, on<event> adds a listener, the rest are attributes. An attribute with
// false, null or undefined is left out (disabled: false). Children that are "", null or false are
// skipped, so `condition ? node : ""` works.
export function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (v !== false && v != null) node.setAttribute(k, v);
  }
  for (const c of children.flat()) {
    if (c === "" || c == null || c === false) continue;
    node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return node;
}

// Call fn(value) at most once per animation frame, always with the latest value.
// Used for streaming tutor replies: re-rendering Markdown on every chunk gets slow.
// call.flush() draws the latest value now and cancels the queued frame: otherwise that frame
// still fires afterwards with no value and wipes what was drawn (an empty tutor reply).
export function perFrame(fn) {
  let pending = null;
  let frame = 0;
  const flush = () => { frame = 0; const v = pending; pending = null; fn(v); };
  const call = (value) => {
    pending = value;
    if (!frame) frame = requestAnimationFrame(flush);
  };
  call.flush = () => { if (frame) { cancelAnimationFrame(frame); flush(); } };
  return call;
}

// plural(2, "day") -> "2 days"
export const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

// Seconds as "45 min" or "1 h 5 min".
export function formatDuration(seconds) {
  const m = Math.round((seconds || 0) / 60);
  if (m < 60) return `${m} min`;
  return `${Math.floor(m / 60)} h ${m % 60} min`;
}

// localStorage, or null when the browser blocks it (reading the property itself can throw).
// Its methods can still throw (storage full), so callers use try/catch.
export function safeStorage() {
  try { return window.localStorage; } catch (e) { return null; }
}
