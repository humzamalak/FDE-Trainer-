// Runs JavaScript exercises in a Web Worker (no access to the page), with simple test helpers.
// A value as text, for messages and console.log: JSON where possible.
const fmt = (v) => { try { return typeof v === "string" ? JSON.stringify(v) : JSON.stringify(v) ?? String(v); } catch (e) { return String(v); } };
// Two values are equal when their text is the same. So the key order of objects matters.
const deepEqual = (a, b) => fmt(a) === fmt(b);

// One run: { id, code, tests, setup } comes in, { type: "result", id, result } goes out.
// Each line of the tests is one check. Empty lines and comment lines are left out.
// setup is code that runs first, in the same function, with its output hidden: the earlier examples
// of a lesson. The code can use their names; the learner sees only the output of the code.
onmessage = async (event) => {
  const { id, code, tests, setup } = event.data;
  const logs = [];
  let quiet = false;
  const log = (...args) => { if (!quiet) logs.push(args.map((a) => (typeof a === "string" ? a : fmt(a))).join(" ")); };
  const res = { ok: false, error: null, tests: [], stdout: "" };
  const lines = (tests || "").split("\n").map((l) => l.trim()).filter((l) => l && !l.startsWith("//"));
  // assert(condition, message) and assertEqual(actual, expected) are available in tests.
  // The checks are made inside the same function as the code, so they can use its names.
  const body = `
    ${setup ? `__quiet(true);\n${setup}\n;__quiet(false);` : ""}
    ${code}
    ;return [${lines.map((l) => `async () => { ${l} }`).join(",\n")}];`;
  try {
    // A local console collects the output for the page.
    const console = { log, info: log, warn: log, error: log };
    const assert = (cond, msg) => { if (!cond) throw new Error(msg || "assertion failed"); };
    const assertEqual = (actual, expected) => {
      if (!deepEqual(actual, expected)) throw new Error(`expected ${fmt(expected)}, got ${fmt(actual)}`);
    };
    // An async function body, so examples and exercises can use top-level await.
    const AsyncFunction = (async () => {}).constructor;
    const factory = new AsyncFunction("console", "assert", "assertEqual", "__quiet", body);
    let checks;
    try {
      checks = await factory(console, assert, assertEqual, (on) => { quiet = on; });
    } catch (e) {
      quiet = false;
      res.error = `${e.name}: ${e.message}`;
    }
    if (!res.error) {
      for (let i = 0; i < lines.length; i++) {
        try { await checks[i](); res.tests.push({ src: lines[i], ok: true }); }
        catch (e) { res.tests.push({ src: lines[i], ok: false, msg: e.message }); }
      }
      res.ok = lines.length > 0 && res.tests.every((t) => t.ok);
    }
  } catch (e) {
    res.error = `${e.name}: ${e.message}`;
  }
  const text = logs.join("\n");
  res.stdout = text.length <= 20000 ? text : `${text.slice(0, 20000)}\n... (output cut: only the first 20,000 characters are shown)`;
  postMessage({ type: "result", id, result: res });
};
// Nothing to load, so the worker is ready at once.
postMessage({ type: "ready" });
