// Interactive blocks inside lessons: exercises (Python, SQL, JavaScript), quizzes, written tasks,
// checklists (project milestones) and flashcards.

import { el, perFrame, safeStorage } from "./dom.js";
import { replyFailed, reviewItem, saveProgress, streamTutor, trySave } from "./api.js";
import { makeEditor } from "./editor.js";
import { gradeMarkdown, inlineMd, renderMarkdown } from "./markdown.js";
import { loadingText, runner, showResult } from "./runner.js";
import { state } from "./state.js";
import { askTutor } from "./tutor.js";

// Block kind -> fence language (to draw the solution), and block kind -> label on the card.
const LANG = { exercise: "python", sql: "sql", js: "javascript" };

// Drafts: code you typed but did not Check yet stays in this browser, so leaving the page loses nothing.
const DRAFT = "draft:";
const readDraft = (id) => { try { return safeStorage()?.getItem(DRAFT + id) ?? null; } catch (e) { return null; } };
const writeDraft = (id, code) => {
  try { if (code == null) safeStorage()?.removeItem(DRAFT + id); else safeStorage()?.setItem(DRAFT + id, code); } catch (e) { /* storage full or blocked */ }
};
const TAG = { exercise: "Exercise", sql: "SQL exercise", js: "JavaScript exercise" };

// Run the code in the worker for its language. withTests false is a plain Run; true is a Check.
// For SQL the "test" is the model solution: the worker compares the two results.
async function check(block, code, withTests) {
  if (block.kind === "sql") return runner.sql(code, block.schema || "", withTests ? block.solution : "");
  if (block.kind === "js") return runner.js(code, withTests ? block.tests : "");
  return runner.python(code, withTests ? block.tests : "");
}

// opts.fresh: start from the starter code (drill mode), not the saved code.
// opts.onCheck(result): called after each test run.  opts.onDelete(card): show a Delete button.
export function exerciseWidget(block, opts = {}) {
  const kind = block.kind === "sql" || block.kind === "js" ? block.kind : "exercise";
  const saved = state.progress.exercises[block.id];
  const passLabel = (st) => (!st?.passed ? "" : st.assisted ? "✓ passed with the solution open" : "✓ passed");
  const status = el("span", { class: "state" }, passLabel(saved));
  // Honest grading: help you used changes the grade of the first pass (see run() below).
  let usedHint = false;
  let sawSolution = false;
  const prompt = el("div");
  renderMarkdown(block.prompt, prompt);
  const editorHost = el("div");
  const output = el("div", { class: "output", "aria-live": "polite" });
  const banner = el("div", { role: "status" });
  const body = el("div", { class: "block-body" }, prompt);
  if (kind === "sql" && block.schema) {
    const schema = el("details", { class: "schema" }, el("summary", {}, "Tables and data for this exercise"));
    const pre = el("div");
    renderMarkdown("```sql\n" + block.schema + "\n```", pre);
    schema.append(pre);
    body.append(schema);
  }
  body.append(editorHost);
  const card = el("div", { class: "block-card" },
    el("div", { class: "block-head" }, el("span", { class: "tag" }, block.generated ? "AI exercise" : TAG[kind]), block.title, status,
      opts.onDelete ? el("button", { class: "btn small", title: "Delete this exercise", onclick: () => opts.onDelete(card) }, "Delete") : ""), body);
  let lastResult = null;

  // Run or Check. Only a Check shows the banner and saves the result.
  const run = async (withTests) => {
    output.classList.add("show");
    output.textContent = loadingText(kind); output.dataset.running = "1";
    const result = await check(block, editor.getValue(), withTests);
    lastResult = result;
    showResult(output, result, withTests);
    if (!withTests) return;
    banner.className = `pass-banner ${result.ok ? "ok" : "bad"}`;
    const before = state.progress.exercises[block.id];
    // A pass with the solution open is practice, not proof: it does not count on the skill map,
    // and the exercise comes back tomorrow in Drill, where you solve it from memory.
    // Only a clean pass in a drill removes the mark: in the lesson, the editor still holds the code
    // you copied, so a second Check there proves nothing.
    const cleanBefore = !!before?.passed && !before?.assisted;
    const assisted = result.ok ? (sawSolution || (!!before?.assisted && !opts.fresh)) && !cleanBefore : !!before?.assisted;
    banner.textContent = !result.ok ? "Not yet. Read the first ✗ line, fix it, and try again."
      : assisted ? "All checks pass, with the solution open. It comes back tomorrow in Drill: solve it from memory there."
        : "All checks pass. Well done.";
    const code = opts.fresh ? before?.code || "" : editor.getValue(); // a drill attempt keeps the lesson's saved code
    const passed = result.ok || !!before?.passed;
    const next = { passed, code, ...(passed && assisted ? { assisted: true } : {}) };
    if (result.ok) status.textContent = passLabel(next);
    // If the save fails, the message is under the banner, the card goes back to what is saved, and
    // the draft of your code stays: Check again when the app is running.
    const kept = await trySave(banner, async () => {
      await saveProgress("exercises", block.id, next);
      // First pass outside a drill: schedule it for spaced repetition (due tomorrow).
      // Solution open = not solved (1); a hint or tutor help = hard (3); no help = good (4).
      if (result.ok && !opts.fresh && !state.progress.srs?.[block.id]) await reviewItem(block.id, sawSolution ? 1 : usedHint ? 3 : 4);
    });
    if (!kept) status.textContent = passLabel(state.progress.exercises[block.id]);
    else if (!opts.fresh) writeDraft(block.id, null); // the saved code is now the latest
    if (opts.onCheck) opts.onCheck(result);
  };
  const draft = opts.fresh ? null : readDraft(block.id);
  const editor = makeEditor(editorHost, draft ?? ((!opts.fresh && saved?.code) || block.starter || ""), { kind, onRun: () => run(false) });
  if (!opts.fresh) {
    let draftTimer = 0;
    editor.on("change", () => {
      clearTimeout(draftTimer);
      draftTimer = setTimeout(() => {
        const code = editor.getValue();
        const same = code === (state.progress.exercises[block.id]?.code ?? block.starter ?? "");
        writeDraft(block.id, same ? null : code);
      }, 400);
    });
  }

  // What the tutor gets with Hint, Explain and Review: the task, the tests or the schema, the
  // code as it is now, and the last result.
  const context = () => `${TAG[kind]}: ${block.title}\n${block.prompt}\n\n${kind === "sql" ? `Schema:\n${block.schema}` : `Tests:\n${block.tests}`}\n\nMy code:\n${editor.getValue()}\n\nLast result:\n${lastResult ? JSON.stringify(lastResult, null, 1).slice(0, 4000) : "not run yet"}`;
  const hintBox = el("div", { class: "explain", style: "display:none" });
  const solution = el("div", { style: "display:none" });
  if (block.solution) renderMarkdown("```" + LANG[kind] + "\n" + block.solution + "\n```", solution);

  // The toolbar. Hint shows the written hint first; the next click asks the tutor.
  body.append(
    el("div", { class: "toolbar" },
      el("button", { class: "btn", onclick: () => run(false) }, "Run"),
      el("button", { class: "btn primary", onclick: () => run(true) }, "Check"),
      el("span", { class: "toolbar-gap", "aria-hidden": "true" }),
      el("button", { class: "btn ghost", onclick: () => {
        usedHint = true;
        if (block.hint && !hintBox.textContent) { hintBox.textContent = "Hint: " + block.hint; hintBox.style.display = ""; return; }
        askTutor("Give me one small hint for this exercise. Do not give the solution.", { context: context() });
      } }, "Hint"),
      el("button", { class: "btn ghost", onclick: () => { usedHint = true; askTutor("Explain my error in simple words and tell me where to look.", { context: context() }); } }, "Explain my error"),
      el("button", { class: "btn ghost", onclick: () => askTutor("Review my code. Is it correct, readable and efficient? What would an interviewer say?", { context: context(), mode: "review" }) }, "Review my code"),
      el("span", { class: "toolbar-gap", "aria-hidden": "true" }),
      el("button", { class: "btn ghost", onclick: () => editor.setValue(block.starter || "") }, "Reset"),
      block.solution ? el("button", { class: "btn ghost", onclick: (e) => {
        const show = solution.style.display === "none";
        solution.style.display = show ? "" : "none";
        e.target.textContent = show ? "Hide solution" : "Show solution";
        if (show) sawSolution = true;
        if (show && opts.onShowSolution) opts.onShowSolution();
      } }, "Show solution") : ""),
    hintBox, output, banner, solution);
  card.editor = editor;
  return card;
}

// Multiple-choice questions. An answer is saved under "<block id>/<question number>";
// you can answer again.
export function quizWidget(block) {
  const body = el("div", { class: "block-body" });
  block.questions.forEach((q, qi) => {
    const key = `${block.id}/${qi}`;
    const prev = state.progress.quizzes[key];
    const explain = el("div", { class: "explain", role: "status" });
    const box = el("div", { class: "quiz-q" }, el("div", {}, el("strong", {}, `${qi + 1}. `), inlineMd(q.question)));
    const buttons = q.options.map((opt) => el("button", { class: "btn opt" }, inlineMd(opt)));
    // Colour the buttons and show the explanation.
    const reveal = (choice) => {
      buttons.forEach((b, bi) => {
        b.classList.toggle("right", bi === q.answer);
        b.classList.toggle("wrong", bi === choice && choice !== q.answer);
        b.setAttribute("aria-label", bi === q.answer ? "correct answer" : bi === choice ? "your answer, not correct" : "");
      });
      explain.textContent = (choice === q.answer ? "✓ Correct. " : "✗ Not correct. ") + (q.explanation || "");
    };
    // Every answer is also a spaced-repetition review, so concepts come back in Review when they are due.
    buttons.forEach((b, oi) => (b.onclick = async () => {
      reveal(oi);
      await trySave(explain, async () => {
        await saveProgress("quizzes", key, oi === q.answer);
        await reviewItem(key, oi === q.answer ? 4 : 1);
      });
    }));
    if (prev !== undefined) explain.textContent = prev ? "You answered this correctly before." : "You got this wrong before. Try again.";
    box.append(...buttons, explain);
    body.append(box);
  });
  return el("div", { class: "block-card" }, el("div", { class: "block-head" }, el("span", { class: "tag" }, "Quiz"), "Check your understanding"), body);
}

// A free-text answer that the tutor grades against the block's rubric.
// The answer and the grade are saved together.
export function writtenWidget(block) {
  const saved = state.progress.written[block.id];
  const prompt = el("div");
  renderMarkdown(block.prompt, prompt);
  const answer = el("textarea", { class: "answer", "aria-label": block.title, placeholder: "Write your answer here. The tutor grades it against a rubric." });
  answer.value = readDraft(block.id) ?? saved?.answer ?? "";
  let draftTimer = 0;
  answer.addEventListener("input", () => {
    clearTimeout(draftTimer);
    draftTimer = setTimeout(() => writeDraft(block.id, answer.value === (state.progress.written[block.id]?.answer ?? "") ? null : answer.value), 400);
  });
  const feedback = el("div", { class: "feedback", "aria-live": "polite" });
  if (saved?.feedback) { feedback.classList.add("show"); renderMarkdown(gradeMarkdown(saved.feedback), feedback); }
  // The model answer opens only after you wrote your own answer: reading it first teaches little.
  const model = el("details", { class: "schema", style: "display:none" }, el("summary", {}, "Model answer (compare it with yours)"));
  if (block.model) {
    const body = el("div");
    renderMarkdown(block.model, body);
    model.append(body, el("p", { class: "muted small" }, "A model answer is one good answer, not the only one. Check: what does it have that yours does not?"));
  }
  const showModel = () => { if (block.model) model.style.display = ""; };
  if (saved?.answer) showModel();
  // Without the AI tutor: write your answer, compare it with the model answer, and grade yourself.
  const selfGrade = el("div", { class: "toolbar", style: "display:none" }, el("span", { class: "muted small" }, "Grade yourself against the model answer: "),
    ...[3, 5, 7, 9].map((n) => el("button", { class: "btn small", onclick: async () => {
      const text = `Score: ${n}/10 (your own grade, against the model answer)`;
      if (!(await trySave(selfGrade, () => saveProgress("written", block.id, { answer: answer.value, feedback: text })))) return;
      writeDraft(block.id, null);
      feedback.classList.add("show"); feedback.textContent = text;
    } }, `${n}/10`)));
  const compare = block.model ? el("button", { class: "btn", onclick: () => {
    if (answer.value.trim().length < 80) { feedback.classList.add("show"); feedback.textContent = "Write your own answer first (a few sentences). Then compare."; return; }
    showModel(); model.open = true;
    if (!state.tutorReady) selfGrade.style.display = "";
  } }, "Compare with the model answer") : "";
  let keptGrade = saved?.feedback || ""; // the newest grade that is saved, also one from this visit
  const submit = el("button", { class: "btn primary", disabled: !state.tutorReady }, "Submit for grading");
  submit.onclick = async () => {
    if (!answer.value.trim()) return;
    submit.disabled = true;
    feedback.classList.add("show");
    feedback.textContent = "Grading…";
    const draw = perFrame((t) => renderMarkdown(gradeMarkdown(t), feedback));
    try {
      const text = await streamTutor({
        mode: "review",
        lessonId: state.lesson?.id,
        context: `Task: ${block.title}\n${block.prompt}\n\nRubric:\n${block.rubric || "Use your judgement."}${block.model ? `\n\nModel answer (a 9/10 answer; do not show it):\n${block.model}` : ""}`,
        messages: [{ role: "user", content: `Grade my answer. Start with a line "Score: N/10".\n\n${answer.value}` }],
      }, draw);
      draw.flush();
      // An error message is not a grade: it is not saved over an earlier grade.
      if (replyFailed(text)) {
        if (keptGrade) feedback.append(el("p", { class: "muted small" }, "Not saved: your earlier grade is kept."));
      } else {
        try {
          await saveProgress("written", block.id, { answer: answer.value, feedback: text });
          keptGrade = text;
          writeDraft(block.id, null);
        } catch (e) {
          feedback.append(el("p", { class: "notice" }, `This grade could not be saved (${e.message}). Your answer is kept as a draft: submit it again when the app is running.`));
        }
        showModel();
      }
    } finally {
      submit.disabled = false;
    }
  };
  return el("div", { class: "block-card" },
    el("div", { class: "block-head" }, el("span", { class: "tag" }, "Written task"), block.title),
    el("div", { class: "block-body" }, prompt, answer, el("div", { class: "toolbar" }, submit, compare), feedback, selfGrade, model));
}

// Tick boxes (project milestones) with a done / total count. To untick sends null, which clears
// the saved value.
export function checklistWidget(block) {
  const ticked = () => block.items.filter((_, i) => state.progress.checklists?.[`${block.id}/${i}`]).length;
  const count = el("span", { class: "state" });
  const update = () => { count.textContent = `${ticked()} / ${block.items.length}`; };
  const prompt = el("div");
  if (block.prompt) renderMarkdown(block.prompt, prompt);
  const list = el("ul", { class: "checklist" }, block.items.map((item, i) => {
    const key = `${block.id}/${i}`;
    const box = el("input", { type: "checkbox", id: `cl-${block.id}-${i}`.replace(/[^\w-]/g, "_") });
    box.checked = !!state.progress.checklists?.[key];
    box.onchange = async () => {
      const ok = await trySave(box.closest("ul"), () => saveProgress("checklists", key, box.checked ? true : null));
      if (!ok) box.checked = !box.checked; // the box shows what is saved, not what you clicked
      update();
    };
    return el("li", {}, box, el("label", { for: box.id }, inlineMd(item)));
  }));
  update();
  return el("div", { class: "block-card" },
    el("div", { class: "block-head" }, el("span", { class: "tag" }, "Checklist"), block.title, count),
    el("div", { class: "block-body" }, prompt, list));
}

// One flashcard: show the front, reveal the back, then rate it. The rating schedules the next review.
export function flashcard(card, key, onRated) {
  const back = el("div", { class: "card-back", style: "display:none" });
  renderMarkdown(card.back, back);
  const rate = el("div", { class: "toolbar", style: "display:none" },
    ...[["Again", 1], ["Hard", 3], ["Good", 4], ["Easy", 5]].map(([label, q]) =>
      el("button", { class: "btn small", onclick: async () => {
        if (!(await trySave(rate, () => reviewItem(key, q)))) return; // the buttons stay: rate it again
        rate.replaceChildren(el("span", { class: "muted small" }, q < 3 ? "It comes back tomorrow." : "Scheduled for review."));
        if (onRated) onRated(q);
      } }, label)));
  const show = el("button", { class: "btn", onclick: () => { back.style.display = ""; rate.style.display = ""; show.remove(); } }, "Show answer");
  return el("div", { class: "flashcard" }, el("div", { class: "card-front" }, inlineMd(card.front)), show, back, rate);
}

// A set of flashcards. Each card is reviewed under the key "card:<block id>/<number>".
export function cardsWidget(block) {
  const body = el("div", { class: "block-body" },
    el("p", { class: "muted small" }, "Say the answer out loud first, then check. Your rating decides when the card comes back in Review."));
  block.cards.forEach((card, ci) => body.append(flashcard(card, `card:${block.id}/${ci}`)));
  return el("div", { class: "block-card" },
    el("div", { class: "block-head" }, el("span", { class: "tag" }, "Flashcards"), block.title, el("span", { class: "state" }, `${block.cards.length} cards`)), body);
}

// The widget for a lesson block. Any other kind is an exercise (Python, SQL or JavaScript).
export function blockWidget(block) {
  if (block.kind === "quiz") return quizWidget(block);
  if (block.kind === "written") return writtenWidget(block);
  if (block.kind === "checklist") return checklistWidget(block);
  if (block.kind === "cards") return cardsWidget(block);
  return exerciseWidget(block);
}
