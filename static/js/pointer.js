// The pointing buddy. The tutor can point at parts of the page: a line of your code, a failed
// check, a section of the lesson, a button.
//
// How it works:
//   1. pageTargets() lists the parts of the page as { id, what }. It goes to the server with the question.
//   2. The tutor writes [POINT:id:label] in its reply (see POINT_RULES in server/tutor.py).
//   3. renderWithPoints() turns each tag into a small button in the reply.
//   4. pointAt() scrolls to the part, flies the cursor to it and puts a ring around it.
// Ids are worked out again from the page each time, so a button in an old reply still works
// while the same page is open, and is marked "not on this page" otherwise.

import { $, el } from "./dom.js";
import { renderMarkdown } from "./markdown.js";

// A complete tag: [POINT:id] or [POINT:id:label].
const TAG = /\[POINT:([A-Za-z0-9-]{1,40})(?::([^\]\n]{0,80}))?\]/g;
const HALF_TAG = /\[(?:P(?:O(?:I(?:N(?:T(?::[^\]\n]{0,125})?)?)?)?)?)?$/; // a tag that is still arriving
const MAX_POINTS = 2; // the tutor is told "at most twice"
// Limits that keep the list for the server short.
const MAX_HEADINGS = 16, MAX_CARDS = 12, MAX_LINES = 30;
// How long the cursor and the ring stay.
const SHOW_MS = 7000;

// Text on one line, cut to n characters.
const short = (text, n = 90) => { const t = (text || "").replace(/\s+/g, " ").trim(); return t.length > n ? t.slice(0, n - 1) + "…" : t; };
// "Show solution" -> "show-solution": text as part of an id.
const slug = (text) => (text || "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 24);

// The exercise or example you last clicked or typed in: its code lines and checks can be pointed at.
let focusCard = null;
const trackFocus = (e) => {
  const card = e.target.closest?.("#main .block-card, #main .try-card");
  if (card) focusCard = card;
};

// The CodeMirror object of a card, or null.
const editorOf = (card) => card.querySelector(".CodeMirror")?.CodeMirror || null;

// Every part of the current page the tutor may point at: [{ id, what, find() }].
function collect() {
  const main = $("#main");
  const out = [];
  // add() ignores a second part with the same id, so the order below matters.
  const add = (id, what, find) => { if (id && what && !out.some((t) => t.id === id)) out.push({ id, what: short(what), find }); };
  if (!main) return out;

  // With no exercise in use, a page with one editor (the playground) uses that one.
  const editors = main.querySelectorAll(".CodeMirror");
  const card = focusCard && main.contains(focusCard) ? focusCard : editors.length === 1 ? editors[0].closest(".block-card, .try-card, .inner") : null;
  // The card in use: its code lines, then its checks, then its toolbar buttons.
  if (card) {
    const editor = editorOf(card);
    if (editor) {
      editor.getValue().split("\n").slice(0, MAX_LINES).forEach((line, i) => {
        if (line.trim()) add(`code-line-${i + 1}`, "`" + short(line, 80) + "`", () => card.querySelectorAll(".CodeMirror-code > div")[i] || null);
      });
    }
    card.querySelectorAll(".output.show .test").forEach((t, i) => {
      const text = t.textContent.replace(/^[✓✗]\s*/, "");
      add(`test-${i + 1}`, `${t.classList.contains("ok") ? "passed" : "FAILED"}, ${text}`, () => t);
    });
    card.querySelectorAll(".toolbar button").forEach((b) => {
      const name = b.textContent.trim();
      add(`${slug(name)}-button`, `the '${name}' button`, () => b);
    });
  }

  // Parts that name themselves, for example the "Mark lesson complete" button (see pages/lesson.js).
  main.querySelectorAll("[data-point]").forEach((node) => add(node.dataset.point, node.dataset.pointWhat || node.textContent, () => node));

  // Then the page itself: headings, code examples, exercise blocks and the top menu.
  [...main.querySelectorAll("h1, h2, h3")].filter((h) => !h.closest(".block-card, .try-card")).slice(0, MAX_HEADINGS)
    .forEach((h, i) => add(`heading-${i + 1}`, `section '${short(h.textContent, 70)}'`, () => h));
  [...main.querySelectorAll(".try-card")].slice(0, MAX_CARDS).forEach((c, i) => {
    const first = (editorOf(c)?.getValue() || "").split("\n").find((l) => l.trim()) || "";
    add(`example-${i + 1}`, "code example that starts `" + short(first, 60) + "`", () => c);
  });
  [...main.querySelectorAll(".block-card")].slice(0, MAX_CARDS).forEach((c, i) => {
    const head = c.querySelector(".block-head");
    const tag = head?.querySelector(".tag")?.textContent || "Block";
    const title = [...(head?.childNodes || [])].filter((n) => n.nodeType === 3).map((n) => n.textContent).join(" ");
    add(`block-${i + 1}`, `${tag}: '${short(title, 60)}'`, () => head || c);
  });
  document.querySelectorAll(".topbar nav a").forEach((a) => add(`menu-${slug(a.textContent)}`, `top menu link '${a.textContent.trim()}'`, () => a));
  return out;
}

// What goes to the server: only id and what.
export const pageTargets = () => collect().map(({ id, what }) => ({ id, what }));

// ---------- tags in a reply ----------

// Draw a tutor reply; each complete [POINT:...] tag becomes a button. Code is left alone.
export function renderWithPoints(text, box) {
  const points = [];
  // Swap each tag outside code for a @@POINTn@@ marker. A tag that is still arriving is removed,
  // so half a tag never shows while the reply streams.
  const parts = (text || "").split(/(```[\s\S]*?(?:```|$)|`[^`\n]*`)/g);
  const md = parts.map((part, i) => {
    if (i % 2 === 1) return part;
    // At most MAX_POINTS buttons in one reply: a small model sometimes points at everything.
    return part.replace(TAG, (_, id, label) => (points.length >= MAX_POINTS ? "" : `@@POINT${points.push({ id, label: (label || "").trim() || "here" }) - 1}@@`));
  }).join("").replace(HALF_TAG, "");
  renderMarkdown(md, box);
  if (!points.length) return;
  // After the Markdown is drawn, replace each marker in the text with a button.
  const walker = document.createTreeWalker(box, NodeFilter.SHOW_TEXT);
  const nodes = [];
  while (walker.nextNode()) if (walker.currentNode.nodeValue.includes("@@POINT")) nodes.push(walker.currentNode);
  for (const node of nodes) {
    const pieces = node.nodeValue.split(/@@POINT(\d+)@@/);
    node.replaceWith(...pieces.map((piece, i) => {
      if (i % 2 === 0) return document.createTextNode(piece);
      const p = points[+piece];
      return el("button", { type: "button", class: "point-chip", "data-point-id": p.id, title: "Show me where this is" }, "➜ " + p.label);
    }));
  }
}

// ---------- the cursor ----------

// buddy: the cursor element (made on first use). ringed: the part with the ring.
// follow and hideTimer: the animation frame and the timer of the current show.
let buddy = null, ringed = null, follow = 0, hideTimer = 0;

// End the current show now: no cursor, no ring.
function stop() {
  cancelAnimationFrame(follow);
  clearTimeout(hideTimer);
  if (ringed) ringed.classList.remove("point-ring");
  ringed = null;
  if (buddy) buddy.classList.remove("show");
}

// Fly the cursor to a part of the page. Returns false if that part is not on the page now.
export function pointAt(id, label = "") {
  const node = collect().find((t) => t.id === id)?.find();
  if (!node || !node.isConnected) return false;
  stop();
  if (window.matchMedia("(max-width: 1000px)").matches) $("#tutor").classList.add("hidden"); // on a narrow screen the tutor covers the page
  const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  node.scrollIntoView({ block: "center", behavior: calm ? "auto" : "smooth" });
  // Make the cursor the first time it is needed.
  if (!buddy) {
    buddy = el("div", { class: "buddy", "aria-hidden": "true" });
    buddy.innerHTML = '<svg width="22" height="22" viewBox="0 0 22 22"><path d="M2 2 L19 9 L11 11.5 L8.5 19 Z"/></svg><span></span>';
    document.body.append(buddy);
    buddy.style.transform = `translate(${window.innerWidth - 80}px, 60px)`; // it starts near the "Ask tutor" button
    buddy.getBoundingClientRect(); // apply the start position before the first move
  }
  buddy.lastElementChild.textContent = label;
  buddy.lastElementChild.style.display = label ? "" : "none";
  buddy.classList.add("show");
  node.classList.add("point-ring");
  ringed = node;
  // Put the cursor on the part again on every frame, until stop().
  const place = () => {
    if (!node.isConnected) { stop(); return; }
    const r = node.getBoundingClientRect();
    const x = Math.max(4, Math.min(window.innerWidth - 30, r.left + Math.min(r.width / 2, 18)));
    const y = Math.max(56, Math.min(window.innerHeight - 30, r.top + Math.min(r.height - 2, 28))); // just under a line of text, so it stays readable
    buddy.style.transform = `translate(${Math.round(x)}px, ${Math.round(y)}px)`;
    follow = requestAnimationFrame(place); // keep up while the page scrolls
  };
  place();
  hideTimer = setTimeout(stop, SHOW_MS);
  return true;
}

// A button in a reply was used. If its part is no longer on the page, the button is marked so.
function usePoint(chip) {
  const ok = pointAt(chip.dataset.pointId, chip.textContent.replace(/^➜\s*/, ""));
  chip.classList.toggle("gone", !ok);
  chip.title = ok ? "Show me where this is" : "This part is not on the page now";
  return ok;
}

// Point at the first part named in a reply (called when a new reply has finished).
export function pointAtFirst(box) {
  for (const chip of box.querySelectorAll(".point-chip")) if (usePoint(chip)) return;
}

// Called once at start. The capture phase sees clicks and focus before the page's own handlers.
export function wirePointer() {
  document.addEventListener("pointerdown", trackFocus, true);
  document.addEventListener("focusin", trackFocus, true);
  document.addEventListener("click", (e) => {
    const chip = e.target.closest?.(".point-chip");
    if (chip) usePoint(chip);
  });
  window.addEventListener("hashchange", stop);
}
