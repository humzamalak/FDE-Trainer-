// Runs SQL exercises with sql.js (SQLite compiled to WebAssembly), bundled locally.
importScripts("/static/vendor/sqljs/sql-wasm.js");
// Load SQLite once; `ready` is awaited before every run.
const ready = initSqlJs({ locateFile: (f) => `/static/vendor/sqljs/${f}` }).then((SQL) => {
  self.SQL = SQL;
  postMessage({ type: "ready" });
}).catch((err) => postMessage({ type: "load-error", message: String(err && err.message || err) }));

// Run every statement and return the last result as { columns, rows }.
function runAll(db, sql) {
  const results = db.exec(sql);           // every statement; we show the last result set
  const last = results[results.length - 1];
  return last ? { columns: last.columns, rows: last.values } : { columns: [], rows: [] };
}

// One run: { id, schema, query, solution } comes in, { type: "result", id, result } goes out.
// With a solution, the result of the query is compared with the result of the solution.
onmessage = async (event) => {
  await ready;
  const { id, schema, query, solution } = event.data;
  const res = { ok: false, error: null, tests: [], stdout: "", table: null };
  // A new in-memory database each time, so the query and the solution cannot change each other's data.
  const fresh = () => { const db = new SQL.Database(); if (schema) db.exec(schema); return db; };
  try {
    const mine = runAll(fresh(), query);
    res.table = mine;
    if (solution) {
      const want = runAll(fresh(), solution);
      // The row order counts only when the solution has ORDER BY. Columns are compared by count,
      // not by name, so any column alias is accepted.
      const ordered = /order\s+by/i.test(solution);
      const norm = (rows) => rows.map((r) => JSON.stringify(r));
      const a = norm(mine.rows), b = norm(want.rows);
      if (!ordered) { a.sort(); b.sort(); }
      const sameCols = mine.columns.length === want.columns.length;
      const sameRows = a.length === b.length && a.every((x, i) => x === b[i]);
      res.tests.push({ src: `columns: ${want.columns.length}`, ok: sameCols, msg: sameCols ? "" : `expected ${want.columns.length} columns (${want.columns.join(", ")}), got ${mine.columns.length}` });
      res.tests.push({ src: `rows${ordered ? " (in order)" : ""}: ${want.rows.length}`, ok: sameRows,
        msg: sameRows ? "" : `expected ${want.rows.length} rows like ${b.slice(0, 3).join(" ")}, got ${a.length} rows like ${a.slice(0, 3).join(" ")}` });
      res.ok = sameCols && sameRows;
    }
  } catch (e) {
    res.error = `SQL error: ${e.message}`;
  }
  postMessage({ type: "result", id, result: res });
};
