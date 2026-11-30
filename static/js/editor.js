// Code editor (CodeMirror 5, bundled). Tab inserts spaces; press Esc to leave the editor,
// so keyboard users are never trapped (the next button gets focus).

import { el } from "./dom.js";

// Exercise kind or language -> CodeMirror mode.
const MODES = { python: "python", exercise: "python", js: "javascript", sql: "text/x-sql" };

const NAMES = { python: "Python", exercise: "Python", js: "JavaScript", sql: "SQL" };

// Make an editor inside `parent` and return the CodeMirror object.
// onRun is called on Ctrl+Enter (Cmd+Enter on a Mac).
export function makeEditor(parent, value, { kind = "python", onRun = null, label = null } = {}) {
  // viewportMargin: Infinity draws every line, so the editor is as tall as the code and
  // the tutor can point at any line (pointer.js).
  const editor = CodeMirror(parent, {
    value, mode: MODES[kind] || "python", lineNumbers: true, indentUnit: 4, tabSize: 4,
    viewportMargin: Infinity,
  });
  // Screen readers name the editor; without this it is an unlabelled text box.
  editor.getInputField().setAttribute("aria-label", label || `${NAMES[kind] || "Code"} editor`);
  // Esc: move focus to the first toolbar button of the same card.
  const leave = () => {
    const card = parent.closest(".block-card, .try-card, .inner, main") || document.body;
    const next = card.querySelector(".toolbar button, .toolbar a");
    editor.getInputField().blur();
    if (next) next.focus();
  };
  const run = () => { if (onRun) onRun(); };
  editor.setOption("extraKeys", {
    Tab: (cm) => (cm.somethingSelected() ? cm.indentSelection("add") : cm.replaceSelection("    ")),
    "Shift-Tab": (cm) => cm.indentSelection("subtract"),
    Esc: leave,
    "Ctrl-Enter": run,
    "Cmd-Enter": run,
  });
  parent.append(el("div", { class: "editor-hint" }, onRun ? "Ctrl+Enter runs · Esc leaves the editor" : "Esc leaves the editor"));
  return editor;
}

// CodeMirror measures itself when it is made. An editor made before it was on the page has the
// wrong size, so call this after you add editors to the page.
export const refreshEditors = (root) => root.querySelectorAll(".CodeMirror").forEach((cm) => cm.CodeMirror.refresh());
