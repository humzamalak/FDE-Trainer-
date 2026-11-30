// A lesson page: the text, runnable examples, the exercise blocks, the practice panel, and the
// buttons at the end.
import { $, el, plural, routeGuard } from "../dom.js";
import { api, saveProgress, trySave } from "../api.js";
import { refreshEditors } from "../editor.js";
import { renderMarkdown } from "../markdown.js";
import { makeExamplesRunnable, practicePanel } from "../practice.js";
import { allLessons, lessonDone, state } from "../state.js";
import { renderSidebar } from "../sidebar.js";
import { setChatKey } from "../tutor.js";
import { blockWidget } from "../widgets.js";

export async function renderLesson(id) {
  const stale = routeGuard();
  const lesson = await api(`/api/lesson/${id}`);
  if (stale()) return;
  state.lesson = lesson;
  // Remember the lesson for "Continue" on the dashboard. If this save fails, the lesson still opens.
  saveProgress("last_lesson", null, id).catch(() => {});
  renderSidebar();
  setChatKey(id);

  const main = $("#main");
  main.innerHTML = "";
  main.scrollTop = 0;
  // Draw the text, make the examples runnable, then put a widget in each block slot.
  // A slot is an element with data-block=<index in lesson.blocks>.
  const article = el("article", { class: "inner lesson" });
  renderMarkdown(lesson.markdown, article);
  makeExamplesRunnable(article);
  article.querySelectorAll("[data-block]").forEach((slot) => {
    const block = lesson.blocks[+slot.dataset.block];
    const widget = blockWidget(block);
    if (widget instanceof Element) widget.dataset.blockId = block.id;
    slot.replaceWith(widget);
  });
  article.append(practicePanel(lesson));

  // The end of the page: "Mark lesson complete" (a second click undoes it), and links to the
  // lessons before and after.
  const lessons = allLessons();
  const i = lessons.findIndex((l) => l.id === id);
  const label = () => (lessonDone(id) ? "✓ Completed (click to undo)" : "Mark lesson complete");
  const doneBtn = el("button", { class: "btn primary", "data-point": "mark-done", "data-point-what": "the 'Mark lesson complete' button" }, label());
  const check = el("div", { class: "open-items", role: "status" });
  const mark = async () => {
    check.innerHTML = "";
    // The button shows what is saved; a save that failed leaves its message under the button.
    await trySave(check, () => saveProgress("lessons", id, lessonDone(id) ? null : new Date().toISOString()));
    doneBtn.textContent = label();
  };
  doneBtn.onclick = async () => {
    const open = lessonDone(id) ? [] : openItems(lesson);
    if (!open.length) return mark();
    // Complete means you can do it: show what is still open first.
    const counts = {};
    open.forEach((o) => { counts[o.what] = (counts[o.what] || 0) + 1; });
    const words = Object.entries(counts).map(([what, n]) => plural(n, what)).join(", ");
    check.innerHTML = "";
    check.append(el("p", {}, el("strong", {}, "Still open: "), `${words}.`, " Do them first, so the lesson stays."),
      el("div", { class: "toolbar" },
        el("button", { class: "btn primary", onclick: () => {
          const target = article.querySelector(`[data-block-id="${CSS.escape(open[0].id)}"]`);
          target?.scrollIntoView({ behavior: "smooth", block: "start" });
          target?.querySelector("button, textarea")?.focus({ preventScroll: true });
        } }, "Go to the first one"),
        el("button", { class: "btn", onclick: mark }, "Mark complete anyway")));
  };
  article.append(el("div", { class: "lesson-nav" },
    i > 0 ? el("a", { class: "btn", href: `#/lesson/${lessons[i - 1].id}` }, "← " + lessons[i - 1].title) : el("span"),
    doneBtn,
    i < lessons.length - 1 ? el("a", { class: "btn", href: `#/lesson/${lessons[i + 1].id}`, "data-point": "next-lesson", "data-point-what": "link to the next lesson" }, lessons[i + 1].title + " →") : el("span")));
  article.append(check);
  main.append(article);
  // The editors were made before the article was on the page: measure them again.
  refreshEditors(article);
}

// Exercises not passed, quiz questions not answered and written tasks with no answer, in page order.
function openItems(lesson) {
  const p = state.progress;
  const open = [];
  for (const block of lesson.blocks) {
    if (["exercise", "sql", "js"].includes(block.kind) && !p.exercises[block.id]?.passed) open.push({ id: block.id, what: "exercise" });
    else if (block.kind === "quiz") {
      const missing = block.questions.filter((_, qi) => p.quizzes[`${block.id}/${qi}`] === undefined).length;
      for (let i = 0; i < missing; i += 1) open.push({ id: block.id, what: "quiz question" });
    } else if (block.kind === "written" && !p.written[block.id]?.answer) open.push({ id: block.id, what: "written task" });
  }
  return open;
}
