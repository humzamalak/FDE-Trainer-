// Settings you change in the app (server/settings.py), and the "Get started" guide on the dashboard.
// A change is saved to the .env file by the server and works at once: no file to edit, no restart.

import { el, safeStorage } from "./dom.js";
import { api } from "./api.js";
import { state } from "./state.js";

// The AI features you can move between backends: key -> label. The .env name is AI_BACKEND_<KEY>.
const FEATURES = {
  tutor: "Tutor, hints and explanations",
  grading: "Grading written answers",
  mock: "Mock interviews",
  generate: "New exercises",
};
// localStorage key: "1" when you hid the Get started guide.
const HIDE_KEY = "fde-setup-hidden";

// Save changes; returns the new settings. `status` is the line that says "Saved." or what was wrong.
async function save(body, status) {
  status.classList.remove("bad");
  status.textContent = "Saving…";
  try {
    const s = await api("/api/settings", { method: "POST", body: JSON.stringify(body) });
    const wrong = Object.entries(s.problems || {});
    status.textContent = wrong.length ? wrong.map(([name, why]) => `${name} ${why}.`).join(" ") : "Saved. It is in use now.";
    status.classList.toggle("bad", wrong.length > 0);
    state.tutorReady = !s.features.tutor.problem; // the rest of the app shows or hides the AI tools from this
    state.tutorHelp = s.features.tutor.problem || "";
    return s;
  } catch (e) {
    status.textContent = `Not saved: ${e.message}`;
    status.classList.add("bad");
    return null;
  }
}

// The line under a card for "Saved." or the problem.
const statusLine = () => el("p", { class: "muted small save-status", role: "status" });

// ---------- Settings page: which AI answers ----------

// A coloured dot for a ready state: green "ready", orange "warn" (set up, but not working now), red "off".
const STATE_LABELS = { ready: "Ready", warn: "Needs attention", off: "Not set up" };
export const stateDot = (st) => el("span", { class: `state-dot ${st || "off"}`, "aria-hidden": "true", title: STATE_LABELS[st] || STATE_LABELS.off });
// A table cell with the dot and the state in words.
const stateCell = (st, problem) => el("td", { class: problem ? (st === "warn" ? "warn-text" : "bad-text") : "" }, stateDot(problem ? st : "ready"), problem || "Ready");

// The card where you choose a backend for each feature, the local model and the API key.
export async function aiCard() {
  const card = el("div", { class: "card" }, el("h2", {}, "Which AI answers"));
  const body = el("div", {});
  const status = statusLine();
  card.append(body, status);

  // Draw the card from the settings `s`. After each successful save it is drawn again from the reply.
  const draw = (s) => {
    const option = (name) => el("option", { value: name }, s.backends[name].name + (!s.backends[name].problem ? "" : s.backends[name].state === "warn" ? " (not working now)" : " (not set up)"));
    // One row per feature: the backend picker, and whether that backend is ready.
    const rows = Object.entries(FEATURES).map(([key, label]) => {
      const f = s.features[key];
      const pick = el("select", { class: "select", "aria-label": `${label} runs on` }, Object.keys(s.backends).map(option));
      pick.value = f.backend;
      pick.onchange = async () => { const next = await save({ changes: { [`AI_BACKEND_${key.toUpperCase()}`]: pick.value } }, status); if (next) draw(next); };
      return el("tr", {}, el("td", {}, label), el("td", {}, pick), stateCell(f.state, f.problem));
    });

    // The local model: the ones Ollama has on this computer.
    let local;
    if (s.local_models === null) {
      local = el("span", { class: "muted" }, "Ollama is not running. Start it (or install it from ollama.com), then reload this page.");
    } else if (!s.local_models.length) {
      local = el("span", { class: "muted" }, "Ollama has no model yet. In a terminal: ollama pull gemma4:12b (or see Setup, Local model).");
    } else {
      local = el("select", { class: "select", "aria-label": "Local model" },
        s.local_models.some((m) => m.name === s.local_model) ? "" : el("option", { value: "" }, s.local_model ? `${s.local_model} (not downloaded)` : "Choose a model…"),
        s.local_models.map((m) => el("option", { value: m.name }, `${m.name} (${m.gb} GB)`)));
      local.value = s.local_models.some((m) => m.name === s.local_model) ? s.local_model : "";
      local.onchange = async () => { if (!local.value) return; const next = await save({ changes: { LOCAL_MODEL: local.value } }, status); if (next) draw(next); };
    }

    // The API key: it can be saved here, and it is never shown again.
    const key = el("input", { type: "password", class: "select", autocomplete: "off", placeholder: s.api_key_set ? "A key is saved. Paste a new one to replace it." : "Paste your Anthropic API key", "aria-label": "Anthropic API key", style: "width:280px;max-width:100%" });
    const keyBtn = el("button", { class: "btn" }, "Save key");
    keyBtn.onclick = async () => {
      if (!key.value.trim()) { status.textContent = "Paste a key first."; return; }
      const next = await save({ changes: { ANTHROPIC_API_KEY: key.value.trim() } }, status);
      if (next) draw(next);
    };

    const label = (name, text) => el("td", {}, stateDot(s.backends[name].state), text);
    body.replaceChildren(
      el("p", { class: "muted small" }, "Choose where each AI feature runs. A local model and a Claude subscription cost nothing per call. The Claude API costs money per call and gives the best grading."),
      el("table", { class: "result-table" },
        el("thead", {}, el("tr", {}, ["Feature", "Runs on", "Status"].map((h) => el("th", {}, h)))),
        el("tbody", {}, rows)),
      el("table", { class: "result-table" }, el("tbody", {},
        el("tr", {}, label("local", "Local model"), el("td", {}, local, s.backends.local.problem && s.local_models?.length ? el("div", { class: "muted small" }, s.backends.local.problem) : "")),
        el("tr", {}, label("api", "Claude API"), el("td", {}, el("div", { class: "toolbar", style: "margin:0" }, key, keyBtn),
          el("div", { class: "muted small" }, s.api_key_set ? `A key is saved. Model: ${s.api_model}.` : "No key saved. Get one at console.anthropic.com → API keys. It is stored in the .env file on this computer only."))),
        el("tr", {}, label("claude-code", "Claude subscription"), el("td", {}, s.backends["claude-code"].problem || "Claude Code is installed and signed in.")))),
      el("p", { class: "muted small state-key" }, stateDot("ready"), "Ready ", stateDot("warn"), "Set up, but not working now ", stateDot("off"), "Not set up"));
  };

  try { draw(await api("/api/settings")); } catch (e) { body.append(el("p", { class: "muted" }, e.message)); }
  return card;
}

// ---------- Settings page: budget and switches ----------

// The card with the monthly budget and the on/off switches.
export async function optionsCard() {
  const card = el("div", { class: "card" }, el("h2", {}, "Options"));
  const status = statusLine();
  let s;
  try { s = await api("/api/settings"); } catch (e) { card.append(el("p", { class: "muted" }, e.message)); return card; }

  const budget = el("input", { type: "number", class: "select", min: "0", max: "10000", step: "1", value: String(s.budget), "aria-label": "Monthly budget in US dollars", style: "width:110px" });
  let lastBudget = String(s.budget);
  budget.onchange = async () => {
    // An empty or half-typed number ("1e") reads as "": that must not become 0, which means "no limit".
    if (budget.value.trim() === "" || !budget.checkValidity()) {
      budget.value = lastBudget;
      status.textContent = "The limit must be a number from 0 to 10000 (0 = no limit). It was not changed.";
      status.classList.add("bad");
      return;
    }
    const next = await save({ changes: { MONTHLY_BUDGET_USD: budget.value } }, status);
    if (next && !Object.keys(next.problems || {}).length) lastBudget = budget.value;
    else budget.value = lastBudget;
  };
  // A checkbox that saves name=on or name=off. `after` runs after a successful save.
  const toggle = (name, on, label, hint, after) => {
    const box = el("input", { type: "checkbox", id: `opt-${name}` });
    box.checked = on;
    box.onchange = async () => { const next = await save({ changes: { [name]: box.checked ? "on" : "off" } }, status); if (next && after) after(); };
    return el("div", { class: "option-row" }, box, el("label", { for: `opt-${name}` }, label, el("span", { class: "muted small" }, ` ${hint}`)));
  };
  card.append(
    el("div", { class: "option-row" }, el("label", { for: "" }, "Monthly limit for the Claude API, in US dollars "), budget,
      el("span", { class: "muted small" }, ` Spent this month: $${s.spent.toFixed(2)}. 0 = no limit. At the limit, the API features stop until next month.`)),
    toggle("TUTOR_POINTING", s.pointing, "The tutor can point at parts of the page.", "It flies a cursor to the line or button it talks about."),
    toggle("VOICE_INPUT", s.voice_input, "Show the microphone button in the tutor.", "Needs the speech package (Setup, Voice).", () => location.reload()),
    toggle("CLICKY_AUTOSTART", s.clicky_autostart, "Start Clicky when the app starts.", "The desktop buddy (Windows). Used at the next start of the app."),
    status);
  return card;
}

// ---------- Settings page: about you ----------

// The card with the free text that the tutor reads about you.
export async function profileCard() {
  const card = el("div", { class: "card", id: "profile" }, el("h2", {}, "About you"));
  const status = statusLine();
  let s;
  try { s = await api("/api/settings"); } catch (e) { card.append(el("p", { class: "muted" }, e.message)); return card; }
  const box = el("textarea", { class: "answer", style: "min-height:150px", maxlength: String(s.profile_limit), "aria-label": "About you",
    placeholder: "- Current role: ...\n- Strong at: ...\n- Weak at: ...\n- Goal: ...\n- Projects I can use as examples: ...\n- How I like explanations: short and direct" });
  box.value = s.profile;
  // Two tabs: a tab with old text would overwrite what the other tab saved. Back in this tab, the
  // saved text is loaded again, unless you changed the text here (then yours stays, and Save keeps it).
  let loaded = s.profile;
  const refresh = async () => {
    if (!card.isConnected) { window.removeEventListener("focus", refresh); return; }
    if (box.value !== loaded) return;
    try {
      const now = (await api("/api/settings")).profile;
      if (box.value === loaded) { box.value = now; loaded = now; }
    } catch (e) { /* the old text stays */ }
  };
  window.addEventListener("focus", refresh);
  card.append(
    el("p", { class: "muted small" }, "The tutor reads this to choose examples and the right level. A few lines are enough. It is saved in learner_profile.md on this computer, and it is sent to the AI with your questions."),
    box,
    el("div", { class: "toolbar" }, el("button", { class: "btn primary", onclick: async () => { const text = box.value; if (await save({ profile: text }, status)) loaded = text; } }, "Save")),
    status);
  return card;
}

// ---------- Dashboard: the first steps ----------

// A step's button: a page link, or "scroll:<id>" to move to a card on this page.
function stepLink([target, label]) {
  if (!target.startsWith("scroll:")) return el("a", { class: "btn", href: target, style: "margin-top:6px" }, label);
  const go = () => {
    const card = document.getElementById(target.slice(7));
    if (!card) return;
    card.scrollIntoView({ behavior: "smooth", block: "start" });
    card.querySelector("input, button")?.focus({ preventScroll: true });
  };
  return el("button", { class: "btn", type: "button", style: "margin-top:6px;display:block", onclick: go }, label);
}

// The guide shows until every step is done or you hide it.
// Returns "" (nothing to show) when it is hidden, when all steps are done, or when the server
// does not answer. A step is done when the settings or the saved progress say so.
export async function startCard() {
  const storage = safeStorage();
  try { if (storage?.getItem(HIDE_KEY) === "1") return ""; } catch (e) { /* show it */ }
  let s;
  try { s = await api("/api/settings"); } catch (e) { return ""; }
  const p = state.progress || {};
  const tutor = s.features.tutor;
  const steps = [
    { done: !tutor.problem, title: "Set up the AI tutor",
      text: tutor.problem ? `Not ready: ${tutor.problem}` : `Ready. The tutor runs on: ${tutor.name}${tutor.backend === "local" ? ` (${s.local_model})` : ""}.`,
      link: ["#/settings", tutor.problem ? "Open Settings" : "Change"] },
    { done: s.profile.trim().length > 20, title: "Tell the tutor about you",
      text: "Your role, what you are good at and your goal. The tutor uses it to choose examples.", link: ["#/settings", "Write it in Settings"] },
    { done: !!p.placement?.date, title: "Take the placement test",
      text: "About 10 minutes. It shows where to start, so you do not repeat what you know.", link: ["#/placement", "Start the test"] },
    { done: !!p.plan?.start, title: "Set your study plan",
      text: "Your start date and hours per week, in \"Your study plan\" on this page. The dashboard then shows if you are on plan.", link: ["scroll:planCard", "Set your plan"] },
    { done: Object.keys(p.lessons || {}).length > 0 || Object.keys(p.exercises || {}).length > 0, title: "Do your first lesson",
      text: "Read, run the examples, then do every exercise. Click Check to test your code.", link: [`#/lesson/${state.curriculum?.[0]?.lessons?.[0]?.id || ""}`, "Open the first lesson"] },
  ];
  if (steps.every((step) => step.done)) return "";
  const left = steps.filter((step) => !step.done).length;
  const card = el("div", { class: "card start-card" },
    el("h2", {}, "Get started"),
    el("p", { class: "muted small" }, `${left} of ${steps.length} steps left. The lessons and exercises work without the AI; the tutor, grading and mock interviews need step 1.`),
    el("ol", { class: "start-steps" }, steps.map((step) => el("li", { class: step.done ? "done" : "" },
      el("span", { class: "check", "aria-hidden": "true" }, step.done ? "✓" : ""),
      el("div", {}, el("strong", {}, step.title), step.done ? el("span", { class: "muted small" }, " (done)") : "",
        el("div", { class: "muted small" }, step.text),
        step.link && !step.done ? stepLink(step.link) : "")))),
    el("button", { class: "btn", onclick: () => { try { storage?.setItem(HIDE_KEY, "1"); } catch (e) { /* no storage */ } card.remove(); } }, "Hide this guide"));
  return card;
}

// Undo "Hide this guide" (a button on the Settings page).
export function showGuideAgain() {
  try { safeStorage()?.removeItem(HIDE_KEY); } catch (e) { /* no storage */ }
}
