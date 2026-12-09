// Settings: AI usage and budget, export / import all data, reset progress.
// The cards for the AI backends, options and profile (setup.js), voice (voice.js) and Clicky
// (clicky.js) are drawn here too.

import { $, el, safeStorage, SLOT } from "../dom.js";
import { api, readLocalProgress, setProgress } from "../api.js";
import { state } from "../state.js";
import { renderSidebar } from "../sidebar.js";
import { voiceCard } from "../voice.js";
import { clickyCard } from "../clicky.js";
import { aiCard, optionsCard, profileCard, showGuideAgain } from "../setup.js";

// "tutor:review (local)" -> "Grading (local model)": the usage file keeps short internal names.
const USAGE_NAMES = { "tutor:tutor": "Tutor", "tutor:review": "Grading", generate: "New exercises", bench: "Benchmark" };
function usageName(key) {
  const [, name, where] = key.match(/^(.*?)(?: \((local|subscription)\))?$/) || [null, key, ""];
  const label = USAGE_NAMES[name] || (name.startsWith("tutor:") ? `Mock interview (${name.slice(6).replace(/-/g, " ")})` : name);
  return where ? `${label} (${where === "local" ? "local model" : "subscription"})` : label;
}

// Draw the page card by card, top to bottom.
export async function renderSettings() {
  state.lesson = null; renderSidebar();
  const main = $("#main");
  main.innerHTML = "";
  const inner = el("div", { class: "inner" }, el("h1", {}, "Settings and data"));
  main.append(inner);
  inner.append(displayCard());

  // AI usage
  const usageCard = el("div", { class: "card" }, el("h2", {}, "AI usage this month"));
  inner.append(usageCard);
  try {
    const u = await api("/api/usage");
    const rows = Object.entries(u.by_feature || {}).sort((a, b) => b[1] - a[1]);
    usageCard.append(
      el("p", { class: "stat" }, `$${u.cost.toFixed(2)}`, el("span", { class: "muted small" }, u.budget > 0 ? ` of $${u.budget.toFixed(2)} budget` : " (no budget set)")),
      u.budget > 0 ? el("div", { class: "bar" }, el("i", { style: `width:${Math.min(100, (u.cost / u.budget) * 100)}%` })) : "",
      el("p", { class: "muted small" }, `${u.calls} API calls in ${u.month}. These are estimates from token counts. Change the limit under Options on this page.`),
      rows.length ? el("table", { class: "result-table" }, el("tbody", {}, rows.map(([k, v]) => el("tr", {}, el("td", {}, usageName(k)), el("td", {}, `$${v.toFixed(4)}`))))) : "");
  } catch (e) { usageCard.append(el("p", { class: "muted" }, e.message)); }

  inner.append(await slotsCard());
  inner.append(await aiCard(), await optionsCard(), await profileCard());
  inner.append(await voiceCard());
  inner.append(await clickyCard());

  // Export / import
  const status = el("p", { class: "muted small", role: "status" });
  const file = el("input", { type: "file", accept: "application/json,.json", "aria-label": "Choose an export file" });
  const exportBtn = el("button", { class: "btn primary" }, "Export all my data");
  // Make the file in the browser and click a temporary link to download it.
  exportBtn.onclick = async () => {
    let data;
    try { data = await api("/api/export"); }
    catch (e) { status.textContent = `Export failed, no file was made: ${e.message}`; return; }
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const a = el("a", { href: URL.createObjectURL(blob), download: `fde-trainer-export-${data.slot && data.slot !== 1 ? `profile${data.slot}-` : ""}${data.exported}.json` });
    document.body.append(a); a.click(); a.remove();
    status.textContent = "Export saved to your Downloads folder.";
    try { safeStorage()?.setItem("lastExport", new Date().toISOString()); } catch (e) { /* the Today reminder may show again */ }
  };
  const importBtn = el("button", { class: "btn" }, "Import");
  importBtn.onclick = async () => {
    const f = file.files[0];
    if (!f) { status.textContent = "Choose an export file first."; return; }
    try {
      const data = JSON.parse(await f.text());
      const res = await api("/api/import", { method: "POST", body: JSON.stringify({ data }) });
      setProgress(res.progress);
      status.textContent = `Imported. Added ${res.added.chats} chats, ${res.added.generated} exercises and ${res.added.mocks} mocks. Progress was merged: nothing was overwritten.`;
    } catch (e) { status.textContent = `Import failed: ${e.message}`; }
  };
  inner.append(el("div", { class: "card" }, el("h2", {}, "Back up or move your data"),
    el("p", { class: "muted small" }, "One JSON file with the progress, tutor chats, generated exercises and mock interviews of the profile in use. Import merges it into the profile in use."),
    el("div", { class: "toolbar" }, exportBtn), el("div", { class: "toolbar" }, file, importBtn), status));

  // Reset (two-step confirmation inside the page)
  const confirmBox = el("div", { style: "display:none" },
    el("p", {}, el("strong", {}, "Are you sure? "), "This removes all progress (lessons, exercises, quizzes, streak, reviews). A backup is kept as progress.backup.json in the data folder of this profile. Chats, generated exercises and mocks are kept."),
    el("div", { class: "toolbar" },
      el("button", { class: "btn danger", onclick: async () => {
        let fresh;
        try { fresh = await api("/api/reset", { method: "POST" }); }
        catch (e) { resetStatus.textContent = `Reset failed, nothing was changed: ${e.message}`; return; }
        setProgress(fresh);
        confirmBox.style.display = "none";
        resetStatus.textContent = "Progress reset. Your browser copy was cleared too.";
      } }, "Yes, reset my progress"),
      el("button", { class: "btn", onclick: () => (confirmBox.style.display = "none") }, "Cancel")));
  const resetStatus = el("p", { class: "muted small", role: "status" });
  inner.append(el("div", { class: "card" }, el("h2", {}, "Start again"),
    el("p", { class: "muted small" }, `Progress is saved in the data folder (${SLOT === 1 ? "data/progress.json" : `data/slots/${SLOT}/progress.json`}) and in this browser${readLocalProgress() ? "" : " (browser copy: none)"}.`),
    el("div", { class: "toolbar" }, el("button", { class: "btn", onclick: () => (confirmBox.style.display = "") }, "Reset progress…"),
      el("button", { class: "btn", onclick: (e) => { showGuideAgain(); e.target.textContent = "The guide is on the dashboard again"; } }, "Show the Get started guide again")),
    confirmBox, resetStatus));
}

// Save slots: three separate profiles, each with its own progress, chats, mocks and learner profile.
// Switching reloads the page, so every page reads the data of the new profile.
async function slotsCard() {
  const card = el("div", { class: "card slots-card" }, el("h2", {}, "Profiles (save slots)"),
    el("p", { class: "muted small" }, "Each profile has its own progress, tutor chats, generated exercises, mock interviews and learner profile. AI settings and AI spend are shared by all profiles."));
  const status = el("p", { class: "muted small", role: "status" });
  let data;
  try { data = await api("/api/slots"); }
  catch (e) { card.append(el("p", { class: "muted" }, e.message)); return card; }
  const list = el("div", { class: "slot-list" });
  const draw = (d) => {
    list.innerHTML = "";
    for (const slot of d.slots) list.append(slotRow(slot, slot.id === d.active, status, draw));
  };
  draw(data);
  card.append(list, status);
  return card;
}

function slotRow(slot, active, status, redraw) {
  const facts = slot.empty ? "Empty" : `${slot.lessons_done} ${slot.lessons_done === 1 ? "lesson" : "lessons"} done${slot.last_active ? ` · last studied ${slot.last_active}` : ""}`;
  const nameInput = el("input", { type: "text", value: slot.name, maxlength: "40", "aria-label": `New name for profile ${slot.id}` });
  const renameBox = el("div", { class: "toolbar", style: "display:none" }, nameInput,
    el("button", { class: "btn small", onclick: async () => {
      try { redraw(await api("/api/slots/rename", { method: "POST", body: JSON.stringify({ slot: slot.id, name: nameInput.value }) })); status.textContent = "Name saved."; }
      catch (e) { status.textContent = `Not saved: ${e.message}`; }
    } }, "Save name"));
  const confirmBox = el("div", { style: "display:none" },
    el("p", { class: "small" }, el("strong", {}, "Clear this profile? "), "Its progress, chats, mocks and generated exercises move to the data/cleared folder. Nothing is deleted."),
    el("div", { class: "toolbar" },
      el("button", { class: "btn danger small", onclick: async () => {
        try {
          const res = await api("/api/slots/clear", { method: "POST", body: JSON.stringify({ slot: slot.id }) });
          redraw(res);
          status.textContent = res.moved_to ? `Profile ${slot.id} cleared. Its old files are in data/${res.moved_to}.` : `Profile ${slot.id} was already empty.`;
        } catch (e) { status.textContent = `Not cleared: ${e.message}`; }
      } }, "Yes, clear it"),
      el("button", { class: "btn small", onclick: () => (confirmBox.style.display = "none") }, "Cancel")));
  const buttons = el("div", { class: "toolbar" },
    active ? el("span", { class: "pill" }, "In use")
      : el("button", { class: "btn small primary", onclick: async () => {
        try { await api("/api/slots/switch", { method: "POST", body: JSON.stringify({ slot: slot.id }) }); }
        catch (e) { status.textContent = `Not switched: ${e.message}`; return; }
        location.hash = "#/";
        location.reload();
      } }, "Use this profile"),
    el("button", { class: "btn small", onclick: () => { renameBox.style.display = ""; nameInput.focus(); } }, "Rename"),
    active || slot.empty ? "" : el("button", { class: "btn small", onclick: () => (confirmBox.style.display = "") }, "Clear…"));
  return el("div", { class: `slot-row${active ? " active" : ""}`, "data-slot": String(slot.id) },
    el("div", {}, el("strong", {}, slot.name), el("span", { class: "muted small" }, ` ${facts}`)),
    buttons, renameBox, confirmBox);
}

// Text size for the whole app. It is kept in this browser for all profiles, and index.html applies
// it before the first paint. Compact is the default; the browser zoom (Ctrl + / Ctrl -) still works.
const TEXT_SIZES = [["compact", "Compact (default)"], ["medium", "Medium"], ["large", "Large"], ["xlarge", "Extra large"]];
function displayCard() {
  const now = document.documentElement.dataset.size || "compact";
  const select = el("select", { class: "select", id: "textSize" },
    TEXT_SIZES.map(([value, label]) => el("option", { value, selected: value === now }, label)));
  select.onchange = () => {
    const value = select.value;
    if (value === "compact") delete document.documentElement.dataset.size;
    else document.documentElement.dataset.size = value;
    try { safeStorage()?.setItem("text-size", value); } catch (e) { /* not kept after a reload */ }
  };
  return el("div", { class: "card" }, el("h2", {}, "Display"),
    el("p", { class: "toolbar" }, el("label", { for: "textSize" }, "Text size "), select),
    el("p", { class: "muted small" }, "The change shows at once. If the app still looks too large or too small, check the zoom of your browser: press Ctrl+0 (Cmd+0 on a Mac) to set it back to 100%."));
}
