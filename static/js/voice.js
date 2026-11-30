// Voice for the tutor: ask by microphone, and hear replies read aloud. Both run on this computer.
//
// Asking:  the microphone button records you, the page turns the recording into a 16 kHz WAV,
//          and the server writes down the words with whisper.cpp (server/voice.py). The button is
//          shown only when that is installed.
// Hearing: the browser reads the reply with a voice that is installed on the computer. Voices that
//          send text to the internet are never used.

import { $, el, safeStorage } from "./dom.js";
import { api, authFetch } from "./api.js";

// RATE: samples per second of the WAV file. A recording stops by itself at MAX_RECORD_MS.
// READ_ALOUD_KEY: localStorage key, "1" when replies are read aloud.
const RATE = 16000;
const MAX_RECORD_MS = 60000;
const READ_ALOUD_KEY = "fde-trainer-read-aloud";

// ---------- hearing ----------

// The browser's speech engine, or null.
const synth = () => window.speechSynthesis || null;

// Only voices on this computer. Best match: English, then a "Natural" voice, then your own region.
function pickVoice() {
  const local = (synth()?.getVoices() || []).filter((v) => v.localService);
  const score = (v) => (v.lang.toLowerCase().startsWith("en") ? 4 : 0) + (/natural/i.test(v.name) ? 2 : 0) + (v.lang === navigator.language ? 1 : 0);
  return local.sort((a, b) => score(b) - score(a))[0] || null;
}

export const voiceName = () => pickVoice()?.name || "";
export const canSpeak = () => !!pickVoice();

// A Markdown reply as plain words: no code blocks, pointing tags, tables or symbols.
// \$ (money) is put aside first and put back last, so it is not taken for maths.
export function speakable(md) {
  return (md || "")
    .replace(/\\\$/g, "\u0001")
    .replace(/```[\s\S]*?(```|$)/g, " The code is in the chat. ")
    .replace(/\[POINT:[^\]\n]*\]?/g, "")
    .replace(/\$\$?([^$\n]+)\$\$?/g, "$1")
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/^\s*\|?[\s:|-]+\|\s*$/gm, " ")
    .replace(/^\s*(?:[-*+]|\d+\.)\s+/gm, "")
    .replace(/[`*_#>|]/g, " ")
    .replace(/\u0001/g, "$")
    .replace(/\s+/g, " ").replace(/ ([.,!?;:])/g, "$1").trim();
}

// True when the 🔊 button is on.
export function readAloud() {
  try { return safeStorage()?.getItem(READ_ALOUD_KEY) === "1"; } catch (e) { return false; }
}

// Stop reading now and drop the sentences that wait.
export function stopSpeaking() {
  synth()?.cancel();
}

// Read a reply aloud, one sentence at a time (some voices stop in the middle of a long text).
export function speak(md) {
  const voice = pickVoice();
  const text = speakable(md);
  if (!voice || !text) return false;
  stopSpeaking();
  for (const sentence of text.match(/[^.!?]+[.!?]*\s*/g) || [text]) {
    if (!sentence.trim()) continue;
    const say = new SpeechSynthesisUtterance(sentence.trim());
    say.voice = voice;
    say.lang = voice.lang;
    say.rate = 1.05;
    synth().speak(say);
  }
  return true;
}

// ---------- asking ----------

// Samples (-1 to 1) as a WAV file: a 44-byte header, then 16-bit little-endian numbers, one channel.
function wavFile(samples) {
  const view = new DataView(new ArrayBuffer(44 + samples.length * 2));
  const text = (at, s) => [...s].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
  text(0, "RIFF"); view.setUint32(4, 36 + samples.length * 2, true); text(8, "WAVEfmt ");
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
  view.setUint32(24, RATE, true); view.setUint32(28, RATE * 2, true); view.setUint16(32, 2, true); view.setUint16(34, 16, true);
  text(36, "data"); view.setUint32(40, samples.length * 2, true);
  samples.forEach((s, i) => view.setInt16(44 + i * 2, Math.max(-1, Math.min(1, s)) * 32767, true));
  return new Blob([view], { type: "audio/wav" });
}

// What the browser recorded (WebM or similar) -> 16 kHz, one channel, 16-bit WAV.
async function toWav(blob) {
  const ctx = new AudioContext();
  let decoded;
  try { decoded = await ctx.decodeAudioData(await blob.arrayBuffer()); } finally { ctx.close(); }
  // The decoded sound can have any rate and two channels. An offline context "plays" it into
  // one channel at 16 kHz, which does the conversion.
  const offline = new OfflineAudioContext(1, Math.max(1, Math.ceil(decoded.duration * RATE)), RATE);
  const source = offline.createBufferSource();
  source.buffer = decoded;
  source.connect(offline.destination);
  source.start();
  return wavFile((await offline.startRendering()).getChannelData(0));
}

let recorder = null;      // set while recording
let starting = false;     // true while the browser asks for the microphone
let modelReady = true;    // false until the speech model has been downloaded once

// The status line of voice input. `bad` shows it as an error.
const statusSetter = (box) => (text, bad = false) => {
  box.textContent = text;
  box.classList.toggle("bad", bad);
};

// Ask for the microphone and record until the button is clicked again, Esc is pressed, or the
// time limit. Then send the WAV to the server and call onQuestion with the words.
// mic: the button that shows "recording"; setStatus(text, bad): where the progress line goes.
async function startRecording(onQuestion, mic = $("#tutorMic"), setStatus = statusSetter($("#voiceStatus"))) {
  if (starting) return; // a second click before the microphone opened
  starting = true;
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
  } catch (e) {
    setStatus("The browser did not give access to a microphone. Allow the microphone for this page, then try again.", true);
    return;
  } finally { starting = false; }
  // Stop reading aloud, so the recording does not hold the tutor's own voice.
  stopSpeaking();
  const chunks = [];
  const rec = new MediaRecorder(stream);
  const limit = setTimeout(() => rec.state === "recording" && rec.stop(), MAX_RECORD_MS);
  rec.ondataavailable = (e) => chunks.push(e.data);
  // When the recording stops: free the microphone and reset the button. Then, unless it was
  // cancelled, convert the sound, send it, and pass on the words.
  rec.onstop = async () => {
    clearTimeout(limit);
    stream.getTracks().forEach((t) => t.stop());
    recorder = null;
    mic.classList.remove("on");
    mic.setAttribute("aria-pressed", "false");
    if (rec.cancelled) { setStatus(""); return; }
    setStatus(modelReady ? "Writing down what you said…" : "Getting the speech model (about 150 MB, the first time only)…");
    try {
      const wav = await toWav(new Blob(chunks, { type: rec.mimeType }));
      const res = await authFetch("/api/voice/transcribe", { method: "POST", body: wav, headers: { "Content-Type": "audio/wav" } });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : `Error ${res.status}`);
      modelReady = true;
      if (!body.text) { setStatus("I did not hear any words. Try again, closer to the microphone.", true); return; }
      setStatus("");
      onQuestion(body.text);
    } catch (e) {
      setStatus(`Voice input failed: ${e.message}`, true);
    }
  };
  recorder = rec;
  rec.start();
  mic.classList.add("on");
  mic.setAttribute("aria-pressed", "true");
  setStatus("Listening… Click the microphone again to send. Esc cancels.");
}

// A microphone button for another page (mock interviews): returns the button, hidden until the
// server says speech to text is ready. onText(words) gets what you said.
export function micButton(statusBox, onText) {
  const mic = el("button", { class: "btn mic", type: "button", "aria-pressed": "false", "aria-label": "Answer by voice", title: "Answer by voice", hidden: "" }, "🎤");
  mic.onclick = () => (recorder ? recorder.stop() : startRecording(onText, mic, statusSetter(statusBox)));
  if (navigator.mediaDevices?.getUserMedia && window.MediaRecorder) {
    api("/api/voice").then((s) => { mic.hidden = !s.ready; modelReady = !!s.downloaded; }).catch(() => {});
  }
  return mic;
}

// onQuestion(text): called with the words of a spoken question.
export async function wireVoice(onQuestion) {
  // The 🔊 button: shown only when the computer has a voice.
  const speakBtn = $("#tutorSpeak");
  const showSpeak = () => {
    speakBtn.hidden = !canSpeak();
    speakBtn.classList.toggle("on", readAloud());
    speakBtn.setAttribute("aria-pressed", String(readAloud()));
    speakBtn.title = readAloud() ? `Replies are read aloud (${voiceName()}). Click to stop.` : "Read replies aloud";
  };
  speakBtn.onclick = () => {
    try { safeStorage()?.setItem(READ_ALOUD_KEY, readAloud() ? "0" : "1"); } catch (e) { /* no storage */ }
    if (!readAloud()) stopSpeaking();
    showSpeak();
  };
  synth()?.addEventListener?.("voiceschanged", showSpeak); // the list of voices arrives late in some browsers
  showSpeak();

  // The 🎤 button: shown only when the browser can record and the server says voice input is ready.
  const mic = $("#tutorMic");
  mic.onclick = () => (recorder ? recorder.stop() : startRecording(onQuestion));
  document.addEventListener("keydown", (e) => {
    // preventDefault marks the key as used: this Esc cancels the recording and does not also close the tutor.
    if (e.key === "Escape" && recorder) { e.preventDefault(); recorder.cancelled = true; recorder.stop(); }
  });
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) return;
  try {
    const status = await api("/api/voice");
    mic.hidden = !status.ready;
    modelReady = !!status.downloaded;
  } catch (e) { /* no voice input */ }
}

// A card for the Settings page: what voice does on this computer.
export async function voiceCard() {
  let input = "Not available.";
  try {
    const s = await api("/api/voice");
    input = s.ready ? `Ready. Speech model: ${s.model}${s.downloaded ? "" : " (downloads once, about 150 MB, the first time you use the microphone)"}.` : s.problem;
  } catch (e) { input = e.message; }
  return el("div", { class: "card" }, el("h2", {}, "Voice"),
    el("table", { class: "result-table" }, el("tbody", {},
      el("tr", {}, el("td", {}, "Ask by microphone (🎤 in the tutor)"), el("td", {}, input)),
      el("tr", {}, el("td", {}, "Hear replies (🔊 in the tutor)"), el("td", {}, canSpeak() ? `Ready. Voice: ${voiceName()}.` : "This browser has no voice installed on the computer.")))),
    el("p", { class: "muted small" }, "Both run on this computer: your voice and the replies are not sent anywhere. A spoken question gets a short spoken answer."));
}
