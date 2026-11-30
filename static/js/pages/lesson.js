// A lesson page: the text, runnable examples, the exercise blocks, the practice panel, and the
// buttons at the end.
import { $, el, routeGuard } from "../dom.js";
import { api, saveProgress } from "../api.js";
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
  article.querySelectorAll("[data-block]").forEach((slot) => slot.replaceWith(blockWidget(lesson.blocks[+slot.dataset.block])));
  article.append(practicePanel(lesson));

  // The end of the page: "Mark lesson complete" (a second click undoes it), and links to the
  // lessons before and after.
  const lessons = allLessons();
  const i = lessons.findIndex((l) => l.id === id);
  const label = () => (lessonDone(id) ? "✓ Completed (click to undo)" : "Mark lesson complete");
  const doneBtn = el("button", { class: "btn primary", "data-point": "mark-done", "data-point-what": "the 'Mark lesson complete' button" }, label());
  doneBtn.onclick = async () => {
    await saveProgress("lessons", id, lessonDone(id) ? null : new Date().toISOString());
    doneBtn.textContent = label();
  };
  article.append(el("div", { class: "lesson-nav" },
    i > 0 ? el("a", { class: "btn", href: `#/lesson/${lessons[i - 1].id}` }, "← " + lessons[i - 1].title) : el("span"),
    doneBtn,
    i < lessons.length - 1 ? el("a", { class: "btn", href: `#/lesson/${lessons[i + 1].id}`, "data-point": "next-lesson", "data-point-what": "link to the next lesson" }, lessons[i + 1].title + " →") : el("span")));
  main.append(article);
  // The editors were made before the article was on the page: measure them again.
  refreshEditors(article);
}
