// FDE Trainer frontend entry point: router and start-up. Plain ES modules, no build step.

import { $, el, routeGuard } from "./dom.js";
import { api, readLocalProgress, setProgress } from "./api.js";
import { state } from "./state.js";
import { wireMenu } from "./sidebar.js";
import { startStudyTimer } from "./timer.js";
import { wirePointer } from "./pointer.js";
import { wireClicky } from "./clicky.js";
import { wireTutor } from "./tutor.js";
import { afterRoute, allowLeave, wireShortcuts, wireTheme } from "./nav.js";
import { renderDashboard } from "./pages/dashboard.js";
import { renderDrill } from "./pages/drill.js";
import { renderLesson } from "./pages/lesson.js";
import { renderJobs } from "./pages/jobs.js";
import { renderLoopDay, renderMock, renderMockMenu, renderMockView } from "./pages/mock.js";
import { renderPlacement } from "./pages/placement.js";
import { renderPlayground } from "./pages/playground.js";
import { renderReview } from "./pages/review.js";
import { renderSettings } from "./pages/settings.js";
import { renderToday } from "./pages/today.js";

// The lesson ID from the address. An address with a stray "%" (not a valid %XX code) is used as it
// is: the server then answers "not found", which reads better than the browser's "URI malformed".
function lessonId(text) {
  try { return decodeURIComponent(text); } catch (e) { return text; }
}

let routed = false;
// Show the page for the current #/ address. Runs at start and on every hash change.
// An error in a page becomes a notice with a "Try again" button.
async function route() {
  if (!allowLeave()) return; // you chose to stay on a running mock
  const hash = location.hash.replace(/^#\/?/, "");
  $("#main").scrollTop = 0;
  const stale = routeGuard();
  try {
    if (hash.startsWith("lesson/")) await renderLesson(lessonId(hash.slice(7)));
    else if (hash === "playground") renderPlayground();
    else if (hash === "today") await renderToday();
    else if (hash === "review") await renderReview();
    else if (hash === "drill") await renderDrill();
    else if (hash === "drill/due") await renderDrill("due");
    else if (hash.startsWith("mock-view/")) await renderMockView(hash.slice(10));
    else if (hash.startsWith("mock/")) renderMock(hash.slice(5));
    else if (hash === "mock") await renderMockMenu();
    else if (hash === "loop") await renderLoopDay();
    else if (hash === "placement") await renderPlacement();
    else if (hash === "jobs") renderJobs();
    else if (hash === "settings") await renderSettings();
    else await renderDashboard();
  } catch (err) {
    // A slow page that fails after you opened another page: the error must not replace the new page.
    if (stale()) return;
    $("#main").innerHTML = "";
    $("#main").append(el("div", { class: "inner" }, el("div", { class: "notice" }, err.message),
      el("button", { class: "btn", onclick: route }, "Try again")));
  }
  afterRoute(!routed);
  routed = true;
}

// The server did not answer at start-up: say what to check. Returns the seconds to wait before
// the next try (2, 4, 6 ... at most 10).
function showStartupError(err, attempt) {
  const wait = Math.min(10, 2 + attempt * 2);
  $("#main").innerHTML = "";
  $("#main").append(el("div", { class: "inner" },
    el("h1", {}, "The app server is not answering"),
    el("div", { class: "notice" }, err.message),
    el("ol", {},
      el("li", {}, "Check that the black terminal window from start.cmd is still open."),
      el("li", {}, "If you closed it, double-click start.cmd in the fde-trainer folder."),
      el("li", {}, "If it shows an error, read the last lines: they say what went wrong.")),
    el("p", { class: "muted" }, `Trying again in ${wait} seconds…`),
    el("button", { class: "btn primary", onclick: () => init(0) }, "Try now")));
  return wait;
}

// Start-up: load the curriculum and the progress, merge the browser's copy of the progress, wire
// the page once, then show the first page. It tries again by itself until the server answers.
async function init(attempt = 0) {
  if (init.ok) return;  // a retry timer can fire after a manual "Try now" succeeded
  try {
    const [cur, progress] = await Promise.all([api("/api/curriculum"), api("/api/progress")]);
    state.curriculum = cur.tracks;
    state.tutorReady = cur.tutor_ready;
    state.tutorHelp = cur.tutor_help || "";
    state.ai = cur.ai || null;
    state.progress = progress;
    // The server merges the browser copy into its file, so progress survives a lost data file.
    const local = readLocalProgress();
    if (local) {
      try { state.progress = await api("/api/progress/merge", { method: "POST", body: JSON.stringify({ progress: local }) }); }
      catch (e) { /* keep the server copy */ }
    }
    setProgress(state.progress);
    init.ok = true;
    showSlotName();
  } catch (err) {
    const wait = showStartupError(err, attempt);
    setTimeout(() => init(attempt + 1), wait * 1000);
    return;
  }
  // Wire the page only once, even when start-up needed several tries.
  if (!init.started) {
    init.started = true;
    wireTutor();
    wirePointer();
    wireClicky();
    wireMenu();
    wireShortcuts();
    startStudyTimer();
    window.addEventListener("hashchange", route);
  }
  route();
}

// The name of the profile in use, in the top bar (Settings -> Profiles). Not shown for an
// install that never named or used another profile.
async function showSlotName() {
  try {
    const d = await api("/api/slots");
    const slot = d.slots.find((s) => s.id === d.active);
    const used = d.active !== 1 || d.slots.some((s) => s.id !== 1 && !s.empty) || slot.name !== "Profile 1";
    const chip = $("#slotChip");
    if (chip && slot && used) { chip.textContent = slot.name; chip.hidden = false; }
  } catch (e) { /* the chip is only a hint */ }
}

// "Skip to content" moves the focus to the page content. As a plain link to #main it changed the
// address, and the router then opened the dashboard in place of the page you were on.
$(".skip").addEventListener("click", (e) => { e.preventDefault(); $("#main").focus(); });
wireTheme(); // before the first await: no flash of the wrong theme while the server answers
init();
