// Check one AI-written exercise in the bundled Pyodide sandbox (the same Python the browser uses).
// The code runs in WebAssembly with an in-memory file system, and the bridge to Node is blocked,
// so it cannot touch your files. It never runs on this computer's own Python.
//
// stdin:  {"solution": "...", "starter": "...", "tests": "..."}
// stdout: {"solution_passes": bool, "starter_fails": bool, "error": "..."}
// Used by scripts/bench_local.py, which stops this process if the code loops forever.

const path = require("path");

const vendor = path.resolve(__dirname, "..", "static", "vendor", "pyodide");
const { loadPyodide } = require(path.join(vendor, "pyodide.js"));

const RUNNER = `
import sys
for _name in ("js", "pyodide_js", "pyodide", "pyodide.code", "pyodide.ffi", "pyodide.http", "_pyodide"):
    sys.modules[_name] = None  # no way out of the sandbox for the exercise code

def _passes(code, tests):
    try:
        exec(compile(code + "\\n" + tests, "exercise.py", "exec"), {"__name__": "__main__"})
        return True, ""
    except BaseException as exc:
        return False, f"{type(exc).__name__}: {exc}"[:300]
`;

async function main() {
  let input = "";
  for await (const chunk of process.stdin) input += chunk;
  const { solution, starter, tests } = JSON.parse(input);
  const py = await loadPyodide({ indexURL: vendor + path.sep, stdout: () => {}, stderr: () => {} });
  py.runPython(RUNNER);
  const passes = py.globals.get("_passes");
  const run = (code) => { const r = passes(code, tests).toJs(); return { ok: r[0], error: r[1] }; };
  const good = run(solution);
  const start = run(starter);
  process.stdout.write(JSON.stringify({ solution_passes: good.ok, starter_fails: !start.ok, error: good.error }));
}

main().catch((err) => {
  process.stdout.write(JSON.stringify({ solution_passes: false, starter_fails: false, error: String(err).slice(0, 300) }));
});
