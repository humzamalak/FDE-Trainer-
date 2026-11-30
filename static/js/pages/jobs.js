// Job search tracker: every application, its stage and the next step. Saved with your progress
// (section "applications"), so it is in Export and survives a lost browser.

import { $, el, routeGuard } from "../dom.js";
import { notSavedText, saveProgress } from "../api.js";
import { state } from "../state.js";
import { renderSidebar } from "../sidebar.js";

export const STAGES = ["To apply", "Applied", "Recruiter call", "Technical rounds", "Onsite / loop", "Offer", "Rejected", "Withdrawn"];
// The table columns: [key in a saved row, label].
const FIELDS = [
  ["company", "Company"], ["role", "Role"], ["source", "Source (referral, LinkedIn…)"], ["stage", "Stage"],
  ["applied", "Date applied"], ["next", "Next step and date"], ["notes", "Notes (salary range, contacts, feedback)"],
];

// A new row gets its own id: the server finds the row to change by it.
const newId = () => (crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(16).slice(2)}`);

// Draw the table from a copy of the saved rows. Every change saves ONE row, by its id: a save of
// the whole list from this tab removed the rows that another tab had added since this tab loaded.
// Add and Delete draw the page again, with the rows the server has now.
export function renderJobs() {
  state.lesson = null; renderSidebar();
  const rows = (state.progress.applications || []).map((r) => ({ ...r }));
  const main = $("#main");
  main.innerHTML = "";
  const status = el("span", { class: "muted small", role: "status" });
  const stale = routeGuard();
  const again = (ok) => { if (ok && !stale()) renderJobs(); };  // not if the save failed (the message stays), or you left the page
  // row null deletes the row. Returns true when the save worked; a failure is shown next to the button.
  const save = async (id, row) => {
    status.classList.remove("bad-text");
    status.textContent = "Saving…";
    try {
      await saveProgress("applications", id, row);
      status.textContent = "Saved.";
      return true;
    } catch (err) {
      status.textContent = notSavedText(err);
      status.classList.add("bad-text");
      return false;
    }
  };
  const counts = STAGES.map((s) => [s, rows.filter((r) => r.stage === s).length]).filter(([, n]) => n);
  const table = el("table", { class: "result-table jobs card-table" },
    el("thead", {}, el("tr", {}, [...FIELDS.map(([, label]) => el("th", {}, label)), el("th", {}, el("span", { class: "sr-only" }, "Actions"))])),
    el("tbody", {}, rows.length ? "" : el("tr", { class: "empty-row" }, el("td", { colspan: FIELDS.length + 1 }, "No applications yet. Click \"Add application\" to add the first one.")),
      rows.map((row) => el("tr", {},
      ...FIELDS.map(([key, label]) => el("td", {}, key === "stage"
        ? el("select", { "aria-label": label, onchange: (e) => { row.stage = e.target.value; save(row.id, row); } },
          STAGES.map((s) => el("option", { value: s, selected: (row.stage || STAGES[0]) === s }, s)))
        : el("input", { "aria-label": label, type: key === "applied" ? "date" : "text", value: row[key] || "", onchange: (e) => { row[key] = e.target.value; save(row.id, row); } }))),
      el("td", {}, el("button", { class: "btn small", onclick: () => save(row.id, null).then(again) }, "Delete"))))));
  main.append(el("div", { class: "inner" },
    el("h1", {}, "Job search tracker"),
    el("p", { class: "muted" }, "Track every application. Aim for most applications through a referral or a direct message to the hiring manager: cold applications have a low reply rate. The lessons in track 7 explain the method."),
    counts.length ? el("p", {}, counts.map(([s, n]) => `${s}: ${n}`).join(" · ")) : "",
    el("div", { class: "toolbar" }, el("button", { class: "btn primary", onclick: () => { const row = { id: newId(), stage: STAGES[0] }; save(row.id, row).then(again); } }, "Add application"), status),
    el("div", { class: "table-scroll" }, table)));
}
