// Study-time tracking. Counts time only while this tab is visible and you used the
// mouse or keyboard in the last 2 minutes. Reports to the server once a minute.

import { authFetch } from "./api.js";
import { state } from "./state.js";

// No input for IDLE_MS means you are not studying. Time is counted every TICK_MS.
const IDLE_MS = 2 * 60 * 1000;
const TICK_MS = 15 * 1000;
// pending: seconds counted but not sent yet. pendingLesson: the lesson they belong to.
let lastInput = Date.now();
let pending = 0;
let pendingLesson = null;

// Send the counted seconds. keepalive lets the request finish while the page closes.
// The reply has the new totals, so the dashboard's "studied" times are right without a reload.
// When the report fails (the app is stopped), the seconds are kept and sent with the next report;
// one report can hold 5 minutes, so at most that much waits.
const MAX_WAITING = 300;
async function flush() {
  if (pending < 1) return;
  const lesson = pendingLesson;
  const seconds = Math.round(pending);
  pending = 0;
  try {
    const res = await authFetch("/api/time", { method: "POST", body: JSON.stringify({ lesson_id: lesson, seconds }), keepalive: true });
    if (!res.ok) throw new Error(String(res.status));
    const time = (await res.json()).time;
    if (time && state.progress) state.progress.time = time;
  } catch (e) {
    if (pendingLesson === lesson) pending = Math.min(pending + seconds, MAX_WAITING);
  }
}
// For a page that shows study time: send what is counted so far, then draw.
export const sendStudyTime = () => flush().catch(() => {});

// Called once at start.
export function startStudyTimer() {
  for (const evt of ["keydown", "mousedown", "mousemove", "scroll", "touchstart"]) {
    window.addEventListener(evt, () => { lastInput = Date.now(); }, { passive: true });
  }
  setInterval(() => {
    const active = document.visibilityState === "visible" && Date.now() - lastInput < IDLE_MS;
    const lesson = state.lesson?.id || null;
    // A new lesson: send the time of the old one first, so it is counted for the right lesson.
    if (lesson !== pendingLesson) { flush(); pendingLesson = lesson; }
    if (active) pending += TICK_MS / 1000;
    if (pending >= 60) flush();
  }, TICK_MS);
  // Do not lose the last seconds when the tab is hidden or closed.
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") flush(); });
  window.addEventListener("pagehide", flush);
}
