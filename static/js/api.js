// Talking to the local server. Every /api call sends the per-start token from index.html.

import { el, safeStorage, SLOT } from "./dom.js";
import { state } from "./state.js";

// The token the server put in the page. It changes each time the app starts, so a page from
// before a restart gets 403.
const TOKEN = document.querySelector('meta[name="fde-token"]')?.content || "";

// An error with the HTTP status. Status 0 means the server did not answer at all.
export class ApiError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}

// What to tell the learner for each HTTP status, in plain words.
const STATUS_HELP = {
  400: "The app sent a request the server did not accept",
  403: "The page is out of date or the app restarted. Reload the page (F5)",
  404: "Not found",
  409: "This page shows another profile",
  422: "The request had missing or wrong fields",
  500: "The server had an error. Look at the black terminal window for details",
  502: "The server could not be reached",
  503: "The server is busy or stopping",
};

// fetch() with the token. A body is sent as JSON unless options.headers says otherwise (voice sends
// a WAV file). Returns the raw response: the caller checks res.ok.
export function authFetch(path, options = {}) {
  const headers = { "X-FDE-Token": TOKEN, "X-FDE-Slot": String(SLOT), ...(options.body ? { "Content-Type": "application/json" } : {}), ...(options.headers || {}) };
  return fetch(path, { ...options, headers });
}

// Call the server and return the parsed JSON. Throws an ApiError with a message the page can show
// as it is.
export async function api(path, options = {}) {
  let res;
  try {
    res = await authFetch(path, options);
  } catch (e) {
    throw new ApiError(0, "Cannot reach the app server. Is the black terminal window still open? If not, double-click start.cmd.");
  }
  // Add the server's reason to the message: the "detail" field, or the start of the body if it
  // is not JSON.
  if (!res.ok) {
    let detail = "";
    try { const body = await res.json(); detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail || body); }
    catch (e) { detail = (await res.text().catch(() => "")).slice(0, 200); }
    throw new ApiError(res.status, `${STATUS_HELP[res.status] || `Error ${res.status}`}${detail ? `: ${detail}` : ""}`);
  }
  try { return await res.json(); }
  catch (e) { throw new ApiError(res.status, "The server sent a reply that is not JSON."); }
}

// ---------- progress: data/progress.json AND this browser's localStorage ----------
// On start-up the two are merged, so progress survives a lost file or a fresh clone.
const LOCAL_PROGRESS_KEY = "fde-trainer-progress";

// The browser copy. Storage can be full or blocked; then the server file is the only copy.
export function saveLocalProgress(progress) {
  try { safeStorage()?.setItem(LOCAL_PROGRESS_KEY, JSON.stringify(progress)); } catch (e) { /* storage full */ }
}
// Returns null when there is no browser copy or it cannot be read.
export function readLocalProgress() {
  try { return JSON.parse(safeStorage()?.getItem(LOCAL_PROGRESS_KEY) || "null"); } catch (e) { return null; }
}

// The one place that replaces state.progress. It also updates the browser copy and tells the page
// (the sidebar listens for "progress-changed").
export function setProgress(progress) {
  state.progress = progress;
  saveLocalProgress(progress);
  document.dispatchEvent(new CustomEvent("progress-changed"));
}

// Save one value. The server replies with the whole progress, which replaces the local state.
// Callers send null to clear a value.
export async function saveProgress(section, key, value) {
  setProgress(await api("/api/progress", { method: "POST", body: JSON.stringify({ section, key, value }) }));
}

// Spaced repetition: quality 5 easy, 4 good, 3 hard, 0-2 failed.
export async function reviewItem(itemId, quality) {
  setProgress(await api("/api/srs", { method: "POST", body: JSON.stringify({ item_id: itemId, quality }) }));
}

// What to show when a save failed. Status 0: the server did not answer.
export const notSavedText = (err) =>
  `Not saved: ${err?.status === 0 ? "the app server is not answering. Start it and try again." : err?.message || "unknown error"}`;

// Run a save and make a failure visible: the message goes right after the element `near`.
// Without this, a save that failed was silent: the page showed the new value, the file did not have it.
// Returns true when the save worked. A later try that works removes the message.
const saveNotes = new WeakMap();
export async function trySave(near, action) {
  saveNotes.get(near)?.remove();
  try {
    await action();
    return true;
  } catch (err) {
    const note = el("p", { class: "notice save-failed", role: "alert" }, notSavedText(err));
    saveNotes.set(near, note);
    near.after(note);
    return false;
  }
}

// ---------- tutor (streamed text) ----------
// Ask the tutor and read the reply as it arrives. onText(text) gets the whole reply so far each time.
// It does not throw when the server fails: the failure becomes the reply text, in bold, so
// replyFailed() can find it. Returns the full reply.
const STOPPED = "_(Stopped.)_";
// signal: an AbortSignal; abort it to stop the reply (the Stop button). The text so far is kept.
export async function streamTutor({ mode = "tutor", messages, lessonId = null, context = null, targets = null, spoken = false, scenarioId = null, signal = null }, onText) {
  let res;
  try {
    res = await authFetch("/api/tutor", { method: "POST", signal, body: JSON.stringify({ mode, messages, lesson_id: lessonId, context, targets, spoken, scenario_id: scenarioId }) });
  } catch (e) {
    if (signal?.aborted) { onText(STOPPED); return STOPPED; }
    const text = "**Cannot reach the app server.** Is the terminal window still open?";
    onText(text);
    return text;
  }
  if (!res.ok) {
    const text = `**Error ${res.status}.** ${STATUS_HELP[res.status] || ""}`;
    onText(text);
    return text;
  }
  // Read the stream chunk by chunk. { stream: true } keeps a character whole when it is split
  // across two chunks.
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let full = "";
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      full += decoder.decode(value, { stream: true });
      onText(full);
    }
  } catch (e) {
    full += signal?.aborted ? `\n\n${STOPPED}` : "\n\n**Connection lost.** The reply stopped. Check that the app is still running, then try again.";
    onText(full);
  }
  // The reply may have cost money: the usage line in the tutor updates.
  document.dispatchEvent(new CustomEvent("usage-changed"));
  return full;
}

// Error messages from the app or server (see server/tutor.py), not a real answer: a failed
// grading must not replace a saved grade.
const FAILED_REPLY = /^\*\*(No API key found|The [a-zA-Z ]+ is not set up|Monthly budget reached|Cannot reach the app server|Error \d+)|\*\*(API error|Local model error|Claude Code error|The API key was rejected|Connection lost)[.:]?\*\*/;
// True when a reply is one of these error messages.
export const replyFailed = (text) => FAILED_REPLY.test(text || "");
