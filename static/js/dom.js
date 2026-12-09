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

// The save slot (profile 1, 2 or 3) this page shows. The server writes it into index.html.
export const SLOT = Number(document.querySelector('meta[name="fde-slot"]')?.content) || 1;

// Keys that belong to the whole app, not to one profile: the theme, read aloud, the hidden guide.
const APP_KEYS = new Set(["theme", "fde-trainer-read-aloud", "fde-setup-hidden"]);

// Profiles 2 and 3 keep their browser data under their own key names ("fde-slot2:draft:..."),
// so the browser copy of the progress, code drafts and reminders never mix two profiles.
// Profile 1 keeps the old names, so the data of an existing install stays where it is.
function slotStorage(ls) {
  const k = (key) => (APP_KEYS.has(key) ? key : `fde-slot${SLOT}:${key}`);
  return {
    getItem: (key) => ls.getItem(k(key)),
    setItem: (key, value) => ls.setItem(k(key), value),
    removeItem: (key) => ls.removeItem(k(key)),
  };
}

// localStorage (for this profile), or null when the browser blocks it (reading the property
// itself can throw). Its methods can still throw (storage full), so callers use try/catch.
export function safeStorage() {
  let ls;
  try { ls = window.localStorage; } catch (e) { return null; }
  if (!ls) return null;
  return SLOT === 1 ? ls : slotStorage(ls);
}

// Date and time in the learner's own time zone. toISOString() gives UTC: in the evening in America,
// or just after midnight in Europe in summer, its date is a day off from the learner's calendar.
const pad = (n) => String(n).padStart(2, "0");
// "YYYY-MM-DD" of `d` (default: now) on the learner's calendar.
export function localDate(d = new Date()) {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}
// "YYYY-MM-DDTHH:MM:SS" of now, on the learner's clock.
export function localStamp(d = new Date()) {
  return `${localDate(d)}T${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
}
// The local date of a saved time ("2026-12-09T23:30:00.000Z" or "2026-12-09"), or "" if it is not a date.
export function localDateOf(value) {
  const text = String(value || "");
  if (/^\d{4}-\d{2}-\d{2}$/.test(text)) return text;
  const d = new Date(text);
  return Number.isNaN(d.getTime()) ? text.slice(0, 10) : localDate(d);
}
