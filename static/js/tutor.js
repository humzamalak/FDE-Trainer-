// The tutor drawer. Each lesson (and page) has its own chat, saved in data/chats.json.

import { $, el, perFrame } from "./dom.js";
import { api, authFetch, replyFailed, streamTutor } from "./api.js";
import { pageTargets, pointAtFirst, renderWithPoints } from "./pointer.js";
import { state } from "./state.js";
import { readAloud, speak, stopSpeaking, wireVoice } from "./voice.js";

const chat = (key) => (state.chats[key] ||= []);

// The reply being written, if any: the Send button becomes Stop while it runs.
let running = null;
function showStop(on) {
  const button = $("#tutorSend");
  if (!button) return;
  button.textContent = on ? "Stop" : "Send";
  button.classList.toggle("stop", on);
  button.setAttribute("aria-label", on ? "Stop the reply" : "Send");
}
export const stopTutor = () => running?.abort();

export async function setChatKey(key) {
  state.chatKey = key;
  if (!(key in state.chats)) {
    try {
      const saved = await api(`/api/chats/${encodeURIComponent(key)}`);
      if (!(key in state.chats)) state.chats[key] = saved.messages;
    } catch (e) { state.chats[key] = []; }
  }
  if (!$("#tutor").classList.contains("hidden")) renderTutor();
}

function persistChat(key) {
  authFetch(`/api/chats/${encodeURIComponent(key)}`, { method: "PUT", body: JSON.stringify({ messages: chat(key) }) }).catch(() => {});
}

export function openTutor(prefill) {
  $("#tutor").classList.remove("hidden");
  renderTutor();
  refreshUsage();
  if (prefill) { $("#tutorInput").value = prefill; $("#tutorInput").focus(); }
}

export function renderTutor() {
  const log = $("#tutorLog");
  log.innerHTML = "";
  $("#tutorLesson").textContent = state.lesson ? state.lesson.title : "General questions";
  if (!state.tutorReady) {
    log.append(el("div", { class: "notice" }, `Tutor not set up. ${state.tutorHelp}`));
  }
  const messages = chat(state.chatKey);
  if (!messages.length) {
    log.append(el("div", { class: "muted small" },
      "Ask anything about this lesson. Examples: \"Explain this again with a different example.\" \"Give me 3 more practice problems.\" \"Quiz me.\""));
  }
  for (const m of messages) {
    const box = el("div", { class: `msg ${m.role}` });
    renderWithPoints(m.content || "…", box);
    log.append(box);
  }
  log.scrollTop = log.scrollHeight;
}

// spoken: the question came by microphone, so the answer is short and is read aloud.
export async function askTutor(text, { context = null, mode = "tutor", spoken = false } = {}) {
  openTutor();
  stopSpeaking();
  const key = state.chatKey;
  const messages = chat(key);
  messages.push({ role: "user", content: text });
  const reply = { role: "assistant", content: "" };
  messages.push(reply);
  renderTutor();
  const box = $("#tutorLog").lastElementChild;
  const draw = perFrame((t) => {
    if (state.chatKey !== key) return;
    renderWithPoints(t, box);
    $("#tutorLog").scrollTop = $("#tutorLog").scrollHeight;
  });
  // In tutor mode the page lists what the tutor may point at (see pointer.js).
  const targets = mode === "tutor" ? pageTargets() : null;
  running?.abort(); // a new question stops the old reply
  const controller = new AbortController();
  running = controller;
  showStop(true);
  try {
    await streamTutor({ mode, messages: messages.slice(0, -1), lessonId: state.lesson?.id, context, targets, spoken, signal: controller.signal }, (t) => {
      reply.content = t;
      draw(t);
    });
  } finally {
    if (running === controller) { running = null; showStop(false); }
  }
  draw.flush();
  if (state.chatKey === key && box.isConnected) pointAtFirst(box);
  if ((spoken || readAloud()) && state.chatKey === key && !controller.signal.aborted && !replyFailed(reply.content)) speak(reply.content);
  persistChat(key);
}

export async function refreshUsage() {
  const target = $("#tutorUsage");
  if (!target || !state.tutorReady) return;
  try {
    const u = await api("/api/usage");
    const budget = u.budget > 0 ? ` of $${u.budget.toFixed(2)}` : "";
    const tutor = u.ai?.features?.tutor;
    const who = !tutor || tutor.backend === "api" ? "" : `Tutor: ${tutor.name}${tutor.backend === "local" ? ` (${u.ai.local_model})` : ""} · `;
    target.textContent = `${who}This month: $${u.cost.toFixed(2)}${budget} · last reply $${(u.last_call_cost || 0).toFixed(4)}`;
    target.classList.toggle("over", !!u.over_budget);
  } catch (e) { target.textContent = ""; }
}

export function wireTutor() {
  $("#tutorToggle").onclick = () => ($("#tutor").classList.contains("hidden") ? openTutor() : $("#tutor").classList.add("hidden"));
  $("#tutorClose").onclick = () => { stopSpeaking(); $("#tutor").classList.add("hidden"); };
  $("#tutorLog").closest(".tutor").addEventListener("keydown", (e) => { if (e.key === "Escape" && running) { e.preventDefault(); stopTutor(); } });
  $("#tutorClear").onclick = () => { stopSpeaking(); stopTutor(); state.chats[state.chatKey] = []; persistChat(state.chatKey); renderTutor(); };
  wireVoice((words) => askTutor(words, { spoken: true }));
  $("#tutorForm").onsubmit = (e) => {
    e.preventDefault();
    if (running && e.submitter?.id === "tutorSend") { stopTutor(); return; }
    const text = $("#tutorInput").value.trim();
    if (!text) return;
    $("#tutorInput").value = "";
    askTutor(text);
  };
  $("#tutorInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("#tutorForm").requestSubmit(); }
  });
  document.addEventListener("usage-changed", refreshUsage);
}
