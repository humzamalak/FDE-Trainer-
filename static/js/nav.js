// Navigation help: the current page in the top bar, the browser tab title, focus after a page change,
// a guard that asks before you leave a running mock, keyboard shortcuts and the light/dark switch.

import { $, el, safeStorage } from "./dom.js";
import { api } from "./api.js";
import { allLessons, state } from "./state.js";
import { openTutor } from "./tutor.js";

// ---------- leave guard ----------
// A page sets a guard while leaving would lose work (a running mock). The guard returns the
// question to ask, or "" when leaving is safe. Any page change clears it.
let guard = null;
export const setLeaveGuard = (fn) => { guard = fn; };

// Called before each route. Returns false if you chose to stay: the address goes back to the page you are on.
let currentHash = location.hash;
export function allowLeave() {
  const question = guard?.() || "";
  if (question && location.hash !== currentHash && !window.confirm(question)) {
    history.pushState(null, "", currentHash || "#/");
    return false;
  }
  guard = null;
  currentHash = location.hash;
  return true;
}
window.addEventListener("beforeunload", (e) => {
  if (guard?.()) { e.preventDefault(); e.returnValue = ""; }
});

// ---------- after each route ----------
// Marks the link of the page you are on in the left rail.
export function markCurrent() {
  const page = location.hash.replace(/^#\/?/, "").split("/")[0] || "";
  const section = { "mock-view": "mock", loop: "mock" }[page] ?? page;
  document.querySelectorAll(".app-nav a").forEach((a) => {
    const target = a.getAttribute("href").replace(/^#\/?/, "");
    if (target === section && page !== "lesson") a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
}

export function afterRoute(firstLoad) {
  markCurrent();
  // Top bar: where you are. A lesson shows its track; other pages show nothing (the rail marks them).
  const crumb = $("#crumb");
  if (crumb) crumb.textContent = state.lesson ? (state.curriculum.find((t) => t.id === state.lesson.track_id)?.title || "") : "";
  const heading = $("#main h1, #main h2")?.textContent?.trim();
  document.title = heading ? `${heading} · FDE Trainer` : "FDE Trainer";
  // Screen readers and keyboard users start at the new page, not at the link they pressed.
  if (!firstLoad && !$("#tutor").contains(document.activeElement)) $("#main").focus({ preventScroll: true });
}

// ---------- light / dark ----------
const THEME_KEY = "theme";
const THEME_LABEL = { auto: "Theme: same as the computer", light: "Theme: light", dark: "Theme: dark" };
// Small inline icons: text symbols like ◐ are missing from some system fonts.
const SVG = (body) => `<svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.5">${body}</svg>`;
const THEME_ICON = {
  auto: SVG('<circle cx="8" cy="8" r="6"/><path d="M8 2a6 6 0 0 1 0 12z" fill="currentColor"/>'),
  light: SVG('<circle cx="8" cy="8" r="3"/><path d="M8 1v2M8 13v2M1 8h2M13 8h2M3 3l1.4 1.4M11.6 11.6 13 13M3 13l1.4-1.4M11.6 4.4 13 3"/>'),
  dark: SVG('<path d="M13.5 10A6 6 0 0 1 6 2.5a6 6 0 1 0 7.5 7.5z"/>'),
};
const systemDark = () => window.matchMedia?.("(prefers-color-scheme: dark)").matches;
const readTheme = () => { try { return safeStorage()?.getItem(THEME_KEY) || "auto"; } catch (e) { return "auto"; } };

function applyTheme(theme) {
  if (theme === "auto") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = theme;
  const button = $("#themeToggle");
  if (button) {
    button.innerHTML = THEME_ICON[theme];
    button.title = `${THEME_LABEL[theme]} (click to change)`;
    button.setAttribute("aria-label", THEME_LABEL[theme]);
  }
}

export function wireTheme() {
  applyTheme(readTheme());
  $("#themeToggle").onclick = () => {
    // auto -> the other look (a visible change) -> the computer's look, kept -> auto again
    const other = systemDark() ? "light" : "dark";
    const same = systemDark() ? "dark" : "light";
    const now = readTheme();
    const next = now === "auto" ? other : now === other ? same : "auto";
    try { safeStorage()?.setItem(THEME_KEY, next); } catch (e) { /* not kept */ }
    applyTheme(next);
  };
}

// ---------- keyboard shortcuts ----------
const GO = { h: ["#/", "Dashboard"], t: ["#/today", "Today"], d: ["#/drill", "Drill"], r: ["#/review", "Review"],
  p: ["#/playground", "Playground"], m: ["#/mock", "Mock interviews"], j: ["#/jobs", "Job search"], s: ["#/settings", "Settings"] };

function typing(target) {
  return target.closest?.("input, textarea, select, [contenteditable=''], [contenteditable='true'], .CodeMirror");
}

function lessonStep(delta) {
  if (!state.lesson) return;
  const lessons = allLessons();
  const i = lessons.findIndex((l) => l.id === state.lesson.id);
  const next = lessons[i + delta];
  if (next) location.hash = `#/lesson/${next.id}`;
}

let helpDialog = null;
function showHelp() {
  if (!helpDialog) {
    const row = (keys, what) => el("tr", {}, el("td", {}, ...keys.map((k) => el("kbd", {}, k))), el("td", {}, what));
    helpDialog = el("dialog", { class: "shortcuts", "aria-label": "Keyboard shortcuts" },
      el("h2", {}, "Keyboard shortcuts"),
      el("table", {}, el("tbody", {},
        Object.entries(GO).map(([key, [, name]]) => row(["g", key], `Go to ${name}`)),
        row(["["], "Previous lesson"), row(["]"], "Next lesson"),
        row(["Ctrl", "K"], "Search all lessons (Cmd+K on a Mac)"),
        row(["/"], "Ask the tutor"), row(["?"], "Show this list"),
        row(["Ctrl", "Enter"], "Run the code (in an editor)"), row(["Esc"], "Leave the editor, or close this list"))),
      el("form", { method: "dialog" }, el("button", { class: "btn primary" }, "Close")));
    document.body.append(helpDialog);
  }
  if (!helpDialog.open) helpDialog.showModal();
}

// ---------- lesson search (Ctrl+K) ----------
let searchDialog = null;
export function openSearch() {
  if (!searchDialog) searchDialog = buildSearch();
  if (!searchDialog.open) searchDialog.showModal();
  const input = searchDialog.querySelector("input");
  input.select();
  input.dispatchEvent(new Event("input"));
}

function buildSearch() {
  const input = el("input", { type: "search", class: "search-input", placeholder: "Search all lessons: a topic, a word, a function…",
    "aria-label": "Search lessons", role: "combobox", "aria-controls": "searchResults", "aria-expanded": "true", autocomplete: "off" });
  const list = el("ul", { id: "searchResults", class: "search-results", role: "listbox", "aria-label": "Lessons" });
  const hint = el("p", { class: "muted small search-hint" }, "↑ ↓ to choose · Enter to open · Esc to close");
  const dialog = el("dialog", { class: "search-dialog", "aria-label": "Search lessons" }, input, list, hint);
  let results = [];
  let active = 0;
  let seq = 0;
  let timer = 0;
  const go = (r) => { dialog.close(); location.hash = `#/lesson/${r.id}`; };
  const draw = () => {
    list.innerHTML = "";
    results.forEach((r, i) => {
      const item = el("li", { role: "option", id: `sr-${i}`, "aria-selected": String(i === active), class: i === active ? "active" : "",
        onclick: () => go(r), onmousemove: () => { if (active !== i) { active = i; draw(); } } },
      el("div", {}, el("strong", {}, r.title), el("span", { class: "muted small" }, ` · ${r.track}`)),
      r.snippet ? el("div", { class: "muted small snippet" }, r.snippet) : "");
      list.append(item);
    });
    if (results.length) input.setAttribute("aria-activedescendant", `sr-${active}`);
    else input.removeAttribute("aria-activedescendant");
    list.querySelector(".active")?.scrollIntoView({ block: "nearest" });
  };
  const recent = () => {
    // With no words typed: the lesson you are on and your last lesson.
    const ids = [state.lesson?.id, state.progress.last_lesson].filter(Boolean);
    const tracks = Object.fromEntries(state.curriculum.map((t) => [t.id, t.title]));
    return [...new Set(ids)].map((id) => allLessons().find((l) => l.id === id)).filter(Boolean)
      .map((l) => ({ id: l.id, title: l.title, track: tracks[l.id.split("/")[0]] || "", snippet: "" }));
  };
  input.addEventListener("input", () => {
    clearTimeout(timer);
    const q = input.value.trim();
    if (!q) { results = recent(); active = 0; draw(); return; }
    timer = setTimeout(async () => {
      const mine = ++seq;
      try {
        const data = await api(`/api/search?q=${encodeURIComponent(q)}`);
        if (mine !== seq) return; // a newer search already answered
        results = data.results; active = 0;
        draw();
        if (!results.length) list.append(el("li", { class: "muted small empty" }, "No lesson matches. Try fewer or other words."));
      } catch (err) { list.innerHTML = ""; list.append(el("li", { class: "bad-text small" }, err.message)); }
    }, 120);
  });
  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" && results.length) { e.preventDefault(); active = (active + 1) % results.length; draw(); }
    else if (e.key === "ArrowUp" && results.length) { e.preventDefault(); active = (active - 1 + results.length) % results.length; draw(); }
    else if (e.key === "Enter" && results[active]) { e.preventDefault(); go(results[active]); }
    // In a search field with text, the browser uses the first Esc to clear the text. The hint says "Esc to close".
    else if (e.key === "Escape") { e.preventDefault(); dialog.close(); }
  });
  dialog.addEventListener("click", (e) => { if (e.target === dialog) dialog.close(); }); // a click outside the box closes it
  document.body.append(dialog);
  return dialog;
}

export function wireShortcuts() {
  let pendingG = 0;
  // Ctrl+K (Cmd+K on a Mac) searches from anywhere, also from inside an editor.
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === "k") { e.preventDefault(); openSearch(); }
  }, true);
  document.addEventListener("keydown", (e) => {
    if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey || typing(e.target)) return;
    if (document.querySelector("dialog[open]") && e.key !== "?") return;
    if (pendingG && Date.now() - pendingG < 1200 && GO[e.key]) {
      pendingG = 0; e.preventDefault(); location.hash = GO[e.key][0]; return;
    }
    pendingG = 0;
    if (e.key === "g") pendingG = Date.now();
    else if (e.key === "?") { e.preventDefault(); showHelp(); }
    else if (e.key === "/") { e.preventDefault(); openTutor(); $("#tutorInput").focus(); }
    else if (e.key === "[") lessonStep(-1);
    else if (e.key === "]") lessonStep(1);
  });
  $("#shortcutsBtn").onclick = showHelp;
  $("#searchBtn").onclick = openSearch;
}
