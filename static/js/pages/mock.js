// Mock interviews. Every mock is saved (data/mocks.json) with its verdict, so you can see progress.

import { $, el, perFrame, safeStorage, routeGuard } from "../dom.js";
import { setLeaveGuard } from "../nav.js";
import { api, replyFailed, streamTutor, trySave } from "../api.js";
import { makeEditor } from "../editor.js";
import { renderMarkdown } from "../markdown.js";
import { runner, showResult } from "../runner.js";
import { state } from "../state.js";
import { renderSidebar } from "../sidebar.js";
import { canSpeak, micButton, speak, stopSpeaking } from "../voice.js";

// The interview types. mode: the tutor mode on the server. start: the candidate's first line, which
// the page sends for you when you press Start. editor: the round has a code editor.
export const MOCKS = [
  { mode: "coding-interviewer", title: "Live coding", minutes: 35, editor: true,
    desc: "A 35-minute Python round. Talk through your approach in the chat, write code on the right, share it, then ask for feedback.",
    start: "Hello. I am ready for the coding round. Please give me the problem." },
  { mode: "design-interviewer", title: "System design", minutes: 45, editor: false,
    desc: "A 45-minute customer-focused design round, for example deploying an LLM system into a regulated organisation.",
    start: "Hello. I am ready for the system design round. Please give me the scenario." },
  { mode: "customer-case", title: "Customer case", minutes: 40, editor: false,
    desc: "The tutor plays a customer with a vague problem. Run discovery, scope it, propose a solution. Type FEEDBACK to finish.",
    start: "Hello, thank you for meeting me. Can you tell me about the problem you want to solve?" },
  { mode: "behavioural", title: "Behavioural", minutes: 30, editor: false,
    desc: "A hiring manager asks ownership, conflict, failure and ambiguity questions, with follow-ups. Use STAR.",
    start: "Hello. I am ready for the behavioural interview." },
  { mode: "decomposition", title: "Decomposition", minutes: 45, editor: false,
    desc: "A big, vague real-world problem. Clarify the goal, break it down, choose what to do first, name the data, propose a first version. Track 5b teaches the method.",
    start: "Hello. I am ready for the decomposition round. Please give me the problem." },
  { mode: "client-roleplay", title: "Hard client conversation", minutes: 25, editor: false,
    desc: "The tutor plays a difficult stakeholder: an angry sponsor, scope creep, an impossible deadline, a blocked rollout. Stay calm, be honest, offer options. Type FEEDBACK to finish.",
    start: "Hello, you wanted to talk to me?" },
  { mode: "deep-dive", title: "Project deep dive", minutes: 45, editor: false,
    desc: "Present one project you built. The interviewer asks why, what broke, what you did yourself, and what you would change. Prepare with track 7's deep-dive lesson.",
    start: "Hello. I am ready for the project deep dive." },
  { mode: "debugging", title: "Debugging round", minutes: 40, editor: true,
    desc: "The interviewer gives you a short broken program and a bug report. Paste it into the editor, find the bug with tests, fix it, and explain. Track 3d teaches the method.",
    start: "Hello. I am ready for the debugging round. Please give me the code and the bug report." },
];

// A typical FDE onsite loop. A loop day runs these back to back, like the real thing.
export const LOOP = ["coding-interviewer", "decomposition", "customer-case", "deep-dive", "behavioural"];
// Verdict -> points. 3 or more is a pass.
const VERDICT_SCORE = { "strong hire": 4, hire: 4, "lean hire": 3, "lean no": 2, "lean no hire": 2, "no hire": 1 };
const passed = (verdict) => (VERDICT_SCORE[verdict] || 0) >= 3;
// localStorage key: when the current loop day started.
const LOOP_KEY = "fde-loop-day";
const titleOf = (mode) => MOCKS.find((m) => m.mode === mode)?.title || mode;

// The list of mock types, the readiness card, and your past mocks.
export async function renderMockMenu() {
  state.lesson = null; renderSidebar();
  const main = $("#main");
  main.innerHTML = "";
  const inner = el("div", { class: "inner" }, el("h1", {}, "Mock interviews"),
    el("p", { class: "muted" }, "Start the customer case and the behavioural mock early (from track 6); do the others when you reach their track. Each mock uses a scenario from a fixed bank, with a fixed rubric, so two mocks of one type compare. Do each type at least 3 times. Fix the top gap before the next mock. When each type passes, run a full loop day."),
    el("div", { class: "toolbar" }, el("a", { class: "btn primary", href: "#/loop" }, "Full loop day (about 3.5 hours)")));
  if (!state.tutorReady) inner.append(el("div", { class: "notice info" }, `Mock interviews need the AI tutor. ${state.tutorHelp}`));
  const grid = el("div", { class: "grid" });
  MOCKS.forEach((m) => grid.append(el("a", { class: "card mode-card", href: `#/mock/${m.mode}` },
    el("strong", {}, m.title), el("div", { class: "muted small" }, `${m.minutes} minutes`), el("p", { class: "small" }, m.desc))));
  inner.append(grid, el("h2", {}, "Your past mocks"));
  main.append(inner);
  const { items } = await api("/api/mocks");
  inner.insertBefore(readinessCard(items), grid);
  if (!items.length) { inner.append(el("p", { class: "muted" }, "No mocks yet.")); return; }
  inner.append(el("table", { class: "result-table history" },
    el("thead", {}, el("tr", {}, ["Date", "Type", "Turns", "Verdict", ""].map((h) => el("th", {}, h)))),
    el("tbody", {}, items.map((m) => el("tr", {},
      el("td", {}, m.started.replace("T", " ").slice(0, 16)), el("td", {}, titleOf(m.mode)), el("td", {}, String(m.turns)),
      el("td", { class: `verdict ${String(m.verdict || "").replace(/\s+/g, "-")}` }, m.verdict || "no verdict yet"),
      el("td", {}, el("a", { href: `#/mock-view/${m.id}` }, "Open")))))));
}

// The saved transcript of one mock (read only).
export async function renderMockView(id) {
  state.lesson = null; renderSidebar();
  const stale = routeGuard();
  const mock = await api(`/api/mocks/${encodeURIComponent(id)}`);
  if (stale()) return;
  const main = $("#main");
  main.innerHTML = "";
  const log = el("div", { class: "chat-log transcript" });
  mock.messages.forEach((m, i) => {
    if (i === 0) return;
    const box = el("div", { class: `msg ${m.role}` });
    renderMarkdown(m.content, box);
    log.append(box);
  });
  main.append(el("div", { class: "inner" },
    el("a", { href: "#/mock", class: "btn small" }, "← All mocks"),
    el("h1", {}, `${titleOf(mock.mode)} — ${mock.started.replace("T", " ").slice(0, 16)}`),
    el("p", {}, "Verdict: ", el("strong", {}, mock.verdict || "none")), log));
}

// Run one mock: a chat with the interviewer, a countdown, and for coding rounds an editor.
// The transcript is saved after every reply.
export function renderMock(mode) {
  const m = MOCKS.find((x) => x.mode === mode);
  if (!m) return renderMockMenu();
  state.lesson = null; state.chatKey = `mock:${mode}`; renderSidebar();
  $("#tutor").classList.add("hidden");
  let scenario = null; // from the scenario bank (content/scenarios.json): chosen by the server when you press Start
  let finished = false; // feedback was asked for, or the time is up: no more answers
  let begun = false;
  // The id is the start time plus the mode, so every attempt is saved as a new mock.
  const started = new Date().toISOString().slice(0, 19);
  const mockId = `${started.replace(/[^0-9]/g, "")}-${mode}`;
  const messages = [];
  const main = $("#main");
  main.innerHTML = "";
  const log = el("div", { class: "chat-log", "aria-live": "polite" });
  const input = el("textarea", { rows: 3, "aria-label": "Your answer", placeholder: "Type your answer. Enter to send, Shift+Enter for a new line." });
  const timer = el("span", { class: "timer", role: "timer" }, `${m.minutes}:00`);
  let editor = null;
  let interval = null;

  // Save the whole round. A failure is shown under the conversation; the next message saves again.
  const save = () => trySave(log, () => api(`/api/mocks/${mockId}`, { method: "PUT", body: JSON.stringify({ mode, started, messages, scenario_id: scenario?.id || null }) }));
  // Voice: a real round is spoken. Answer by microphone; hear the interviewer if you tick "Read aloud".
  const voiceStatus = el("div", { class: "voice-status small", role: "status" });
  const aloud = el("input", { type: "checkbox", id: "mockAloud" });
  aloud.onchange = () => { if (!aloud.checked) stopSpeaking(); };
  const draw = () => {
    log.innerHTML = "";
    messages.forEach((msg, i) => {
      if (i === 0) return; // hide the opening line we send for the candidate
      const box = el("div", { class: `msg ${msg.role}` });
      renderMarkdown(msg.content || "…", box);
      log.append(box);
    });
    log.scrollTop = log.scrollHeight;
  };
  // Send one message and stream the reply. withCode adds the code in the editor as context.
  const send = async (text, withCode = false) => {
    messages.push({ role: "user", content: text });
    const reply = { role: "assistant", content: "" };
    messages.push(reply);
    draw();
    const box = log.lastElementChild;
    const paint = perFrame((t) => { renderMarkdown(t, box); log.scrollTop = log.scrollHeight; });
    await streamTutor({ mode, scenarioId: scenario?.id || null, messages: messages.slice(0, -1), context: withCode && editor ? `Candidate's current code:\n${editor.getValue()}` : null }, (t) => {
      reply.content = t; paint(t);
    });
    paint.flush();
    if (aloud.checked && document.body.contains(log)) speak(reply.content);
    save();
  };
  // The countdown only informs: nothing is stopped at zero. It ends when you leave the page.
  const startTimer = () => {
    let left = m.minutes * 60;
    clearInterval(interval);
    interval = setInterval(() => {
      left -= 1;
      timer.textContent = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;
      if (!document.body.contains(timer)) { clearInterval(interval); return; }
      // A real round stops at the time limit. So does this one: the interviewer gives feedback on what you did in time.
      if (left <= 0) { clearInterval(interval); timer.textContent = "Time up"; finish("The time is up."); }
    }, 1000);
  };
  const sendBtn = el("button", { class: "btn primary" }, "Send");
  const mic = micButton(voiceStatus, (words) => { if (begun && !finished) send(words, true); });
  const form = el("form", { class: "chat-form", onsubmit: (e) => { e.preventDefault(); const t = input.value.trim(); if (t && begun && !finished) { input.value = ""; send(t, true); } } },
    input, el("div", { class: "chat-buttons" }, sendBtn, mic));
  const feedbackBtn = el("button", { class: "btn", disabled: true, onclick: () => finish("") }, "Get feedback");
  // True when the last thing in the chat is a feedback request whose reply is an error or empty.
  const feedbackFailed = () => {
    const [asked, last] = messages.slice(-2);
    return asked?.role === "user" && asked.content.startsWith("FEEDBACK:") && last?.role === "assistant" && (replyFailed(last.content) || !last.content.trim());
  };
  const finish = async (why) => {
    if (finished || !begun) return;
    finished = true;
    clearInterval(interval);
    stopSpeaking();
    // A second try: the request that failed and its error are not part of the interview.
    if (feedbackFailed()) messages.splice(-2);
    input.disabled = true; sendBtn.disabled = true; mic.disabled = true; feedbackBtn.disabled = true;
    input.placeholder = "This mock is finished. Read the feedback, then start a new one.";
    await send(`FEEDBACK: ${why} Please stop the interview now and give me full, honest feedback, ending with a verdict: hire, lean hire, lean no or no hire.`.replace("  ", " "), true);
    // The feedback did not arrive (no connection, budget, model error): the round must not end without a verdict.
    if (feedbackFailed()) {
      finished = false;
      feedbackBtn.disabled = false;
      note.textContent = "The feedback did not arrive (see the last message). Click \"Get feedback\" to ask again.";
    }
  };
  const note = el("div", { class: "muted small", role: "status" });
  const begin = async (e) => {
    e.target.disabled = true;
    try { scenario = (await api(`/api/mocks/scenario?mode=${encodeURIComponent(mode)}`)).scenario; } catch (err) { scenario = null; }
    note.textContent = scenario ? `Scenario from the bank${scenario.level ? `, level ${scenario.level} of 3` : ""}. The round stops when the time is up.` : "The round stops when the time is up.";
    begun = true;
    // Leaving now ends the round without a verdict: ask first (in-app links and closing the tab).
    setLeaveGuard(() => (begun && !finished ? "The mock is still running. If you leave, it ends without feedback or a verdict. Leave anyway?" : ""));
    feedbackBtn.disabled = false;
    startTimer();
    send(m.start);
  };
  input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); form.requestSubmit(); } });

  const header = el("div", { style: "display:flex;gap:12px;align-items:center;margin-bottom:12px;flex-wrap:wrap" },
    el("a", { href: "#/mock", class: "btn small" }, "← All mocks"), el("h2", { style: "margin:0;flex:1" }, m.title), timer,
    canSpeak() ? el("label", { class: "small", for: "mockAloud", title: "The interviewer's replies are read aloud by a voice on this computer" }, aloud, " Read aloud") : "",
    el("button", { class: "btn primary", disabled: !state.tutorReady, title: state.tutorReady ? "" : "Set up the AI first (Settings)", onclick: begin }, "Start"),
    feedbackBtn);
  if (!state.tutorReady) {
    note.classList.add("notice", "room-note");
    note.append("Start is off: mock interviews need the AI. ", el("a", { href: "#/settings" }, "Set it up in Settings"), ".");
  }

  const chatCol = el("div", { class: "col" }, note, log, voiceStatus, form);
  // A coding round: the chat on the left, the editor on the right. Other rounds: the chat only.
  if (m.editor) {
    const host = el("div", { class: "mock-editor" });
    const out = el("div", { class: "output" });
    const runCode = async () => { out.textContent = "Running…"; showResult(out, await runner.python(editor.getValue(), ""), false); };
    const codeCol = el("div", { class: "col" }, host,
      el("div", { class: "toolbar" },
        el("button", { class: "btn", onclick: runCode }, "Run"),
        el("button", { class: "btn", onclick: () => { if (begun && !finished) send("Here is my current code. Please look at it.", true); } }, "Share code with interviewer")),
      out);
    main.append(header, el("div", { class: "split" }, chatCol, codeCol));
    editor = makeEditor(host, "# Write your solution here\n", { kind: "python", onRun: runCode });
  } else {
    main.append(header, el("div", { class: "split", style: "grid-template-columns:1fr" }, chatCol));
  }
  log.append(el("div", { class: "muted small" }, m.desc + " Press Start when ready. This mock is saved under Mock interviews → Your past mocks."));
}

// Readiness: for each of the 8 mock types, how many of your last 3 mocks of that type passed (hire or lean hire).
// All types count: system design and debugging rounds are common in FDE loops, and a hard client is the daily job.
export function readiness(items) {
  const rows = MOCKS.map(({ mode }) => {
    const last = items.filter((m) => m.mode === mode).sort((a, b) => b.started.localeCompare(a.started)).slice(0, 3);
    return { mode, title: titleOf(mode), done: last.length, passes: last.filter((m) => passed(m.verdict)).length };
  });
  const score = Math.round((100 * rows.reduce((a, r) => a + r.passes, 0)) / (rows.length * 3));
  return { rows, score };
}

// The readiness score as a card for the menu page.
function readinessCard(items) {
  const { rows, score } = readiness(items);
  const label = score >= 80 ? "Ready: start applying, and keep one mock per week." : score >= 50 ? "Close: fix the weakest round first." : "Not ready yet: do more mocks of each type.";
  return el("div", { class: "card readiness" },
    el("div", { class: "tile-label" }, "INTERVIEW READINESS"),
    el("div", { class: "readiness-head" }, el("div", { class: "stat" }, `${score}%`),
      el("div", { class: "muted small" }, "Passes in your last 3 mocks of each of the 8 types. ", el("strong", {}, label))),
    el("div", { class: "bar" }, el("i", { style: `width:${score}%` })),
    el("ul", { class: "readiness-list small" }, rows.map((r) => el("li", {},
      el("span", {}, `${r.title}: ${r.passes} / 3 passed`, r.done < 3 ? el("span", { class: "muted" }, ` (${r.done} done)`) : ""),
      el("span", { class: "dots", "aria-hidden": "true" }, [0, 1, 2].map((i) => el("i", { class: i < r.passes ? "on" : "" })))))));
}

// A loop day: the LOOP rounds in order. The browser keeps only the start time. The result of a
// round is the newest saved mock of that type since the start.
export async function renderLoopDay() {
  state.lesson = null; renderSidebar();
  const storage = safeStorage();
  let loop = null;
  try { loop = JSON.parse(storage?.getItem(LOOP_KEY) || "null"); } catch (e) { /* ignore */ }
  const stale = routeGuard();
  const { items } = await api("/api/mocks");
  if (stale()) return;
  const main = $("#main");
  main.innerHTML = "";
  const inner = el("div", { class: "inner" }, el("a", { href: "#/mock", class: "btn small" }, "← All mocks"),
    el("h1", {}, "Full loop day"),
    el("p", {}, "Real FDE onsites are 4–6 interviews in one day. Tiredness changes how you perform, so practise the whole day at least twice before a real loop. Do the rounds in order with a 10-minute break between them. Ask for feedback at the end of each round so it gets a verdict."));
  main.append(inner);
  const start = () => { try { storage?.setItem(LOOP_KEY, JSON.stringify({ started: new Date().toISOString().slice(0, 19) })); } catch (e) { /* ignore */ } renderLoopDay(); };
  // Not started: show the rounds and a Start button.
  if (!loop) {
    inner.append(el("ol", {}, LOOP.map((mode) => el("li", {}, `${titleOf(mode)} (${MOCKS.find((m) => m.mode === mode).minutes} min)`))),
      el("button", { class: "btn primary", disabled: !state.tutorReady, onclick: start }, "Start a loop day"));
    return;
  }
  const rounds = LOOP.map((mode) => {
    const mock = items.filter((m) => m.mode === mode && m.started >= loop.started).sort((a, b) => b.started.localeCompare(a.started))[0];
    return { mode, mock };
  });
  // Each verdict gives up to 4 points. The result shows when every round has a verdict.
  const scored = rounds.filter((r) => r.mock?.verdict);
  const total = rounds.reduce((a, r) => a + (VERDICT_SCORE[r.mock?.verdict] || 0), 0);
  const pct = Math.round((100 * total) / (4 * rounds.length));
  inner.append(el("p", { class: "muted small" }, `Started ${loop.started.replace("T", " ")}.`),
    el("table", { class: "result-table history" },
      el("thead", {}, el("tr", {}, ["Round", "Status", "Verdict", ""].map((h) => el("th", {}, h)))),
      el("tbody", {}, rounds.map((r) => el("tr", {},
        el("td", {}, titleOf(r.mode)),
        el("td", {}, r.mock ? `${r.mock.turns} turns` : "not started"),
        el("td", { class: "verdict" }, r.mock?.verdict || "–"),
        el("td", {}, r.mock?.verdict ? el("a", { href: `#/mock-view/${r.mock.id}` }, "Open") : el("a", { class: "btn small primary", href: `#/mock/${r.mode}` }, r.mock ? "Continue (new attempt)" : "Start")))))));
  if (scored.length === rounds.length) {
    const fails = rounds.filter((r) => !passed(r.mock.verdict)).map((r) => titleOf(r.mode));
    const hires = rounds.filter((r) => (VERDICT_SCORE[r.mock.verdict] || 0) === 4).length;
    // Real hiring committees usually need no clear "no" and at least one strong signal.
    const outcome = !fails.length && hires >= 1 ? "Likely offer."
      : !fails.length ? "Borderline: no weak round, but no clear \"hire\" either. A committee wants at least one strong round."
      : fails.length === 1 ? `Borderline: one weak round (${fails[0]}).` : `Likely no offer. Weak rounds: ${fails.join(", ")}.`;
    inner.append(el("div", { class: "card" }, el("div", { class: "muted small" }, "LOOP RESULT"), el("div", { class: "stat" }, `${pct}%`),
      el("p", {}, outcome), el("p", { class: "small muted" }, "Next: write down the top gap from each round, fix the weakest round first, and run another loop day in 2–3 weeks.")));
  } else {
    inner.append(el("p", { class: "muted small" }, `${scored.length} of ${rounds.length} rounds have a verdict.`));
  }
  inner.append(el("div", { class: "toolbar" }, el("button", { class: "btn", onclick: () => { try { storage?.removeItem(LOOP_KEY); } catch (e) { /* ignore */ } renderLoopDay(); } }, "End this loop day")));
}
