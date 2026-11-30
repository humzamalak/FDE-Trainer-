// The tutor drawer. Each lesson (and page) has its own chat, saved in data/chats.json.

import { $, el, perFrame } from "./dom.js";
import { api, authFetch, replyFailed, streamTutor } from "./api.js";
import { pageTargets, pointAtFirst, renderWithPoints } from "./pointer.js";
import { state } from "./state.js";
import { readAloud, speak, stopSpeaking, wireVoice } from "./voice.js";

// The messages of one chat. Makes an empty list the first time.
const chat = (key) => (state.chats[key] ||= []);

// Switch to the chat of a lesson or page; the first time, load it from the server.
// The second `in` check: if a chat was started while the saved one loaded, the new one stays.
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

// Save the whole chat. A failed save is ignored: the chat is still in memory.
function persistChat(key) {
  authFetch(`/api/chats/${encodeURIComponent(key)}`, { method: "PUT", body: JSON.stringify({ messages: chat(key) }) }).catch(() => {});
}

// Show the drawer. `prefill` puts text in the input box.
export function openTutor(prefill) {
  $("#tutor").classList.remove("hidden");
  renderTutor();
  refreshUsage();
  if (prefill) { $("#tutorInput").value = prefill; $("#tutorInput").focus(); }
}

// Draw the whole current chat again from the state.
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
  // Add the question and an empty reply to the chat, then draw both. `key` stays the chat of this
  // question, also when you open another page before the reply ends.
  const key = state.chatKey;
  const messages = chat(key);
  messages.push({ role: "user", content: text });
  const reply = { role: "assistant", content: "" };
  messages.push(reply);
  renderTutor();
  const box = $("#tutorLog").lastElementChild;
  // The reply is drawn as it streams, but only while its chat is still the open one.
  const draw = perFrame((t) => {
    if (state.chatKey !== key) return;
    renderWithPoints(t, box);
    $("#tutorLog").scrollTop = $("#tutorLog").scrollHeight;
  });
  // In tutor mode the page lists what the tutor may point at (see pointer.js).
  const targets = mode === "tutor" ? pageTargets() : null;
  // The server gets every message but the empty reply.
  await streamTutor({ mode, messages: messages.slice(0, -1), lessonId: state.lesson?.id, context, targets, spoken }, (t) => {
    reply.content = t;
    draw(t);
  });
  // The reply is complete: point at the first part it names, read it aloud if wanted, save the chat.
  draw.flush();
  if (state.chatKey === key && box.isConnected) pointAtFirst(box);
  if ((spoken || readAloud()) && state.chatKey === key && !replyFailed(reply.content)) speak(reply.content);
  persistChat(key);
}

// The small line in the drawer: which AI answers (when it is not the API) and the cost this month.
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

// Called once at start: the buttons, voice, and the form (Enter sends, Shift+Enter is a new line).
export function wireTutor() {
  $("#tutorToggle").onclick = () => ($("#tutor").classList.contains("hidden") ? openTutor() : $("#tutor").classList.add("hidden"));
  $("#tutorClose").onclick = () => { stopSpeaking(); $("#tutor").classList.add("hidden"); };
  $("#tutorClear").onclick = () => { stopSpeaking(); state.chats[state.chatKey] = []; persistChat(state.chatKey); renderTutor(); };
  wireVoice((words) => askTutor(words, { spoken: true }));
  $("#tutorForm").onsubmit = (e) => {
    e.preventDefault();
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
