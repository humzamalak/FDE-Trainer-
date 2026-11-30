// Code runs in Web Workers: Python (Pyodide), JavaScript, and SQL (sql.js / SQLite).
// A worker can be stopped if the code loops forever, so the page never freezes.

import { el } from "./dom.js";

const LOAD_LIMIT_MS = 120000; // Python (Pyodide) can take a while to start on a slow machine
// A result in the shape the workers send, for when the code did not run to the end.
const failed = (error) => ({ ok: false, error, tests: [], stdout: "" });

// One worker for one language. It starts on first use, runs one message at a time, and is stopped
// and replaced when a run goes over its time limit.
class WorkerRunner {
  constructor(script, name) {
    this.script = script; this.name = name; this.worker = null; this.ready = null;
    // pending: run id -> function that takes the result.
    // extenders: run id -> function that changes the time limit of that run.
    this.pending = new Map(); this.extenders = new Map(); this.nextId = 1; this.onStatus = null;
    this.queue = Promise.resolve(); // one run at a time: each run's time limit starts when it starts
  }

  // Start the worker. this.ready resolves when the worker says "ready"; it rejects when loading
  // fails or takes too long. After that the same handler passes each result to its run.
  start() {
    const worker = new Worker(this.script);
    this.worker = worker;
    this.ready = new Promise((resolve, reject) => {
      const loadTimer = setTimeout(() => reject(new Error("timed out")), LOAD_LIMIT_MS);
      worker.onerror = (e) => { clearTimeout(loadTimer); reject(new Error(e.message || "the worker crashed")); };
      worker.onmessage = (e) => {
        if (e.data.type === "ready") { clearTimeout(loadTimer); return resolve(); }
        if (e.data.type === "load-error") { clearTimeout(loadTimer); return reject(new Error(e.data.message)); }
        if (e.data.type === "loading-packages" || e.data.type === "packages-loaded") {
          const extend = this.extenders.get(e.data.id);
          if (extend) extend(e.data.type === "loading-packages" ? 90000 : null);
          if (e.data.type === "loading-packages") this.onStatus?.("Loading pandas (first time only, about 10 seconds)…");
          return;
        }
        const done = this.pending.get(e.data.id);
        if (done) { this.pending.delete(e.data.id); done(e.data.result); }
      };
    });
  }

  stop(worker) {
    if (this.worker !== worker) return; // already replaced: never kill a newer worker
    worker.terminate(); this.worker = null; this.ready = null;
  }

  // True as soon as a worker exists. It can still be loading.
  get loaded() { return !!this.worker; }

  // Put a run in the queue and return its result. A failed run does not block the queue.
  send(message, timeoutMs = 8000) {
    const run = this.queue.then(() => this.runOne(message, timeoutMs));
    this.queue = run.catch(() => {});
    return run;
  }

  // Wait for the worker, post the message, and resolve with the result or with a time-limit failure.
  async runOne(message, timeoutMs) {
    if (!this.worker) this.start();
    const worker = this.worker;
    try {
      await this.ready;
    } catch (err) {
      this.stop(worker); // the next run tries again with a fresh worker
      return failed(`${this.name} could not start (${err.message}). Reload the page; if it keeps happening, see docs/troubleshooting.md.`);
    }
    const id = this.nextId++;
    return new Promise((resolve) => {
      const expire = () => {
        this.pending.delete(id); this.extenders.delete(id);
        this.stop(worker); // kill the stuck code, start fresh next time
        resolve(failed(`Time limit (${timeoutMs / 1000}s) reached. Do you have an infinite loop?`));
      };
      let timer = setTimeout(expire, timeoutMs);
      // Package loading gets a longer limit; the normal limit starts again after it.
      this.extenders.set(id, (ms) => { clearTimeout(timer); timer = setTimeout(expire, ms || timeoutMs); });
      this.pending.set(id, (r) => { clearTimeout(timer); this.extenders.delete(id); resolve(r); });
      worker.postMessage({ id, ...message });
    });
  }
}

// Creating a runner loads nothing: the worker starts with the first run of that language.
const python = new WorkerRunner("/static/pyworker.js", "Python");
const javascript = new WorkerRunner("/static/jsworker.js", "JavaScript");
const sql = new WorkerRunner("/static/sqlworker.js", "SQL");

// Replace the handler for Python's "loading packages" message (the default is set below).
export function onPythonStatus(callback) { python.onStatus = callback; }

// What the rest of the app calls. Every run resolves to { ok, error, tests, stdout }; SQL adds table.
export const runner = {
  // opts.setup: code run quietly first (earlier examples in a lesson); opts.timeoutMs.
  python: (code, tests = "", opts = {}) => python.send({ code, tests, setup: opts.setup || "" }, opts.timeoutMs),
  js: (code, tests = "", opts = {}) => javascript.send({ code, tests, setup: opts.setup || "" }, opts.timeoutMs),
  sql: (query, schema = "", solution = "", opts = {}) => sql.send({ query, schema, solution }, opts.timeoutMs),
  // kind is an exercise kind or a language name.
  loaded: (kind) => ({ exercise: python, python, js: javascript, sql }[kind] || python).loaded,
  // Older name for python(). Nothing in the app calls it now.
  run: (code, tests = "", opts = {}) => python.send({ code, tests, setup: opts.setup || "" }, opts.timeoutMs),
};

// The text to show while a run waits: the first Python or SQL run must load the engine first.
export function loadingText(kind) {
  if (runner.loaded(kind)) return "Running…";
  return kind === "sql" ? "Loading SQLite…" : kind === "js" ? "Running…" : "Loading Python (first run takes a few seconds)…";
}

// A SQL result as a table, at most 50 rows.
function resultTable(table) {
  if (!table || !table.columns.length) return el("div", { class: "muted" }, "(no rows)");
  const shown = table.rows.slice(0, 50);
  return el("table", { class: "result-table" },
    el("thead", {}, el("tr", {}, table.columns.map((c) => el("th", {}, c)))),
    el("tbody", {}, shown.map((r) => el("tr", {}, r.map((v) => el("td", {}, v === null ? "NULL" : String(v)))))),
    table.rows.length > shown.length ? el("caption", {}, `${table.rows.length - shown.length} more rows not shown`) : "");
}

// While pandas loads, show it in every output that is waiting for a result.
python.onStatus = (message) => document.querySelectorAll("[data-running]").forEach((o) => { o.textContent = message; });

// Draw a result in an output box: the table, the printed text, the error, then one line per check.
// hasTests adds the "n / m checks passed" line.
export function showResult(outputEl, result, hasTests) {
  delete outputEl.dataset.running;
  outputEl.innerHTML = "";
  outputEl.classList.add("show");
  if (result.table) outputEl.append(resultTable(result.table));
  if (result.stdout) outputEl.append(el("div", {}, result.stdout));
  if (result.error) outputEl.append(el("div", { class: "test bad" }, result.error));
  for (const t of result.tests) {
    outputEl.append(el("div", { class: `test ${t.ok ? "ok" : "bad"}` },
      `${t.ok ? "✓" : "✗"} ${t.src}${t.msg ? "\n    → " + t.msg : ""}`));
  }
  if (!result.table && !result.stdout && !result.error && !result.tests.length) outputEl.append(el("div", { class: "muted" }, "(no output)"));
  if (hasTests && !result.error && result.tests.length) {
    const passed = result.tests.filter((t) => t.ok).length;
    outputEl.append(el("div", {}, `\n${passed} / ${result.tests.length} checks passed`));
  }
}
