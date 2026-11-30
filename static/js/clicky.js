// Clicky, the desktop buddy next to your cursor (server/clicky.py, docs/clicky.md).
//
// Clicky sees the screen, but a screenshot does not show the whole lesson or your whole code.
// So the page tells the app's server what you are studying: the lesson, and the exercise you
// last clicked or typed in with your code and its last result. The server adds that to the
// questions you ask Clicky while this page is in front.

import { $, el } from "./dom.js";
import { api } from "./api.js";
import { state } from "./state.js";

// How often the page looks at what you are studying.
const EVERY_MS = 4000;
const AGAIN_MS = 5 * 60 * 1000; // say it again when nothing changed: the server forgets study older than 15 minutes
// The exercise or example you last clicked or typed in.
let focusCard = null;
// The last report and when it went, so the same report is not sent every 4 seconds.
let lastSent = "";
let sentAt = 0;

// What you are studying now: { lesson_id, context }. The context is the card's title, its task,
// your code and its last result. The task and the result are cut to 1500 characters.
function studyNow() {
  const main = $("#main");
  const onLesson = location.hash.startsWith("#/lesson/");
  const editors = main ? main.querySelectorAll(".CodeMirror") : [];
  // With no card in use, a page with one editor (the playground) uses that one.
  const card = focusCard && main?.contains(focusCard) ? focusCard : editors.length === 1 ? editors[0].closest(".block-card, .try-card, .inner") : null;
  let context = "";
  if (card) {
    const head = card.querySelector(".block-head")?.textContent.replace(/\s+/g, " ").trim() || "Code example";
    const task = card.querySelector(".block-body > :first-child")?.textContent.trim().slice(0, 1500) || "";
    const code = card.querySelector(".CodeMirror")?.CodeMirror?.getValue() || "";
    const result = card.querySelector(".output.show")?.textContent.trim().slice(0, 1500) || "";
    context = [head, task, code && `My code:\n${code}`, result && `Last result:\n${result}`].filter(Boolean).join("\n\n");
  }
  return { lesson_id: onLesson ? state.lesson?.id || null : null, context };
}

// Send it to the server, but only when this tab is visible and something changed (or AGAIN_MS passed).
async function report() {
  if (document.hidden) return;
  const now = studyNow();
  const text = JSON.stringify(now);
  if (text === lastSent && Date.now() - sentAt < AGAIN_MS) return;
  lastSent = text;
  sentAt = Date.now();
  try {
    await api("/api/clicky/study", { method: "POST", body: JSON.stringify(now) });
  } catch (e) { lastSent = ""; /* try again next time */ }
}

// Called once at start. Does nothing when Clicky is not installed.
export async function wireClicky() {
  let status;
  try { status = await api("/api/clicky"); } catch (e) { return; }
  if (!status.folder) return;
  // Remember the card on every click and focus change (capture phase, so the page sees the event first).
  const track = (e) => {
    const card = e.target.closest?.("#main .block-card, #main .try-card");
    if (card) focusCard = card;
  };
  document.addEventListener("pointerdown", track, true);
  document.addEventListener("focusin", track, true);
  // A new page needs a moment to draw before it can be described.
  window.addEventListener("hashchange", () => setTimeout(report, 800));
  setInterval(report, EVERY_MS);
  report();
}

// A card for the Settings page.
export async function clickyCard() {
  const card = el("div", { class: "card" }, el("h2", {}, "Clicky (desktop buddy)"));
  const body = el("div", {});
  card.append(body);
  // Draw the card from the server's current status. Also runs after Start or Stop.
  const draw = async () => {
    let s;
    try { s = await api("/api/clicky"); } catch (e) { body.replaceChildren(el("p", { class: "muted" }, e.message)); return; }
    // Start or stop Clicky, then draw again when it has had time to start or stop.
    const act = async (path) => {
      const res = await api(path, { method: "POST" });
      if (res.problem) alert(res.problem);
      setTimeout(draw, 1500);
    };
    const state = s.problem ? s.problem
      : s.running ? "Running. Hold Ctrl + Win and ask a question out loud. Esc stops a reply."
      : s.connected ? "Running (started outside the app)."
      : "Not running.";
    body.replaceChildren(
      el("p", {}, "Clicky sits next to your cursor on the whole screen. It sees what you see, answers aloud and points. When this app is the window in front, it also knows the open lesson and your code, and it follows the tutor's rules (a hint first, no full solution)."),
      el("table", { class: "result-table" }, el("tbody", {},
        el("tr", {}, el("td", {}, "State"), el("td", {}, state)),
        el("tr", {}, el("td", {}, "Knows your lesson"), el("td", {}, s.tutored ? "Yes: a question in the last 15 minutes got the tutor's rules and what you are studying." : s.connected ? "Connected. Ask it something with this app in front." : "Not yet: Clicky has not asked through this app.")),
        el("tr", {}, el("td", {}, "Starts with the app"), el("td", {}, s.autostart ? "Yes (CLICKY_AUTOSTART=on in .env)" : "No (set CLICKY_AUTOSTART=on in .env)")))),
      s.problem ? "" : el("div", { class: "toolbar" },
        s.running ? el("button", { class: "btn", onclick: () => act("/api/clicky/stop") }, "Stop Clicky")
          : el("button", { class: "btn primary", onclick: () => act("/api/clicky/start") }, s.connected ? "Restart it from the app" : "Start Clicky")),
      el("p", { class: "muted small" }, "Clicky is a separate open-source program. It takes a screenshot only when you press its hotkey. With a local model, nothing leaves this computer."));
  };
  await draw();
  return card;
}
