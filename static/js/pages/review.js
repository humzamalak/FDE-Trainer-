// Review queue: wrong quiz answers, exercises you tried but did not pass, low-scored written tasks.
// Above them: the quiz questions and flashcards that are due for spaced repetition.

import { $, el, plural, routeGuard } from "../dom.js";
import { api, reviewItem, saveProgress, trySave } from "../api.js";
import { refreshEditors } from "../editor.js";
import { inlineMd } from "../markdown.js";
import { allLessons, state } from "../state.js";
import { renderSidebar } from "../sidebar.js";
import { setChatKey } from "../tutor.js";
import { exerciseWidget, flashcard } from "../widgets.js";

const from = (item) => el("div", { class: "muted small" }, "From: ", el("a", { href: `#/lesson/${item.lesson_id}` }, item.lesson_title));

// A quiz question in review. Two things make it a test of memory, not of recognition:
// you answer in your head before the options show, and the options are in a new order each time.
export function quizReviewCard(item, onAnswer) {
  const explain = el("div", { class: "explain", role: "status" });
  const card = el("div", { class: "card quiz-q" }, from(item), el("div", { style: "margin:6px 0" }, el("strong", {}, inlineMd(item.question))));
  const order = item.options.map((_, i) => i);
  for (let i = order.length - 1; i > 0; i -= 1) { const j = Math.floor(Math.random() * (i + 1)); [order[i], order[j]] = [order[j], order[i]]; }
  const buttons = order.map((oi) => el("button", { class: "btn opt", style: "display:none" }, inlineMd(item.options[oi])));
  buttons.forEach((b, pos) => (b.onclick = async () => {
    const right = order[pos] === item.answer;
    buttons.forEach((x, xi) => {
      x.classList.toggle("right", order[xi] === item.answer);
      x.classList.toggle("wrong", xi === pos && !right);
      x.disabled = true;
    });
    explain.textContent = (right ? "✓ Correct. " : "✗ Not correct. It comes back tomorrow. ") + (item.explanation || "");
    const ok = await trySave(explain, async () => {
      await saveProgress("quizzes", item.key, right);
      await reviewItem(item.key, right ? 4 : 1);
    });
    if (!ok) { buttons.forEach((x) => (x.disabled = false)); return; } // answer again when the app is running
    onAnswer?.(right);
  }));
  const show = el("button", { class: "btn", onclick: () => { buttons.forEach((b) => (b.style.display = "")); show.remove(); } }, "I have my answer: show the options");
  card.append(el("div", { class: "muted small" }, "Say your answer first. Then open the options."), show, ...buttons, explain);
  return card;
}

const MODE_TITLES = { "coding-interviewer": "Live coding", "design-interviewer": "System design", "customer-case": "Customer case", behavioural: "Behavioural", decomposition: "Decomposition", "client-roleplay": "Hard client conversation", "deep-dive": "Project deep dive", debugging: "Debugging round" };

// Gaps the interviewer named in your latest mocks. Tick one when you have practised it.
export function gapsCard(gaps) {
  return el("div", { class: "card" },
    el("p", { class: "muted small" }, "Each line is something an interviewer told you to practise. Tick it when you have practised it; then do another mock of that type to check."),
    gaps.map((g) => el("div", {},
      el("div", { class: "small" }, el("a", { href: `#/mock-view/${g.mock_id}` }, `${MODE_TITLES[g.mode] || g.mode} · ${String(g.started || "").slice(0, 10)}`), g.verdict ? ` · ${g.verdict}` : ""),
      el("ul", { class: "gap-list" }, g.gaps.map((gap) => {
        const box = el("input", { type: "checkbox", id: `gap-${gap.key}`.replace(/[^\w-]/g, "_") });
        box.onchange = async () => {
          const ok = await trySave(box.closest("ul"), () => saveProgress("checklists", gap.key, box.checked ? true : null));
          if (!ok) box.checked = !box.checked; // the box shows what is saved
        };
        return el("li", {}, box, el("label", { for: box.id }, gap.text));
      })))));
}

// Wrong quiz answers that are not due yet. Review asks them again on their date, not at once.
// They are listed here without the options, so the dashboard's "Review N wrong answers" leads to
// them and the page does not say "Nothing to review" minutes after a wrong answer.
// `shown` has the keys of the questions the page already asks.
async function waitingWrongAnswers(shown) {
  const { quizzes = {}, srs = {} } = state.progress;
  const keys = Object.keys(quizzes).filter((k) => quizzes[k] === false && srs[k]?.due && !shown.has(k));
  const lessons = new Map(); // lesson id -> the lesson, or null when it could not be loaded
  const items = [];
  for (const key of keys) {
    const lessonId = key.split("#")[0];
    if (!allLessons().some((l) => l.id === lessonId)) continue; // the lesson no longer exists
    if (!lessons.has(lessonId)) lessons.set(lessonId, await api(`/api/lesson/${lessonId}`).catch(() => null));
    const lesson = lessons.get(lessonId);
    // A quiz key is "<block id>/<question number>".
    const cut = key.lastIndexOf("/");
    const question = lesson?.blocks.find((b) => b.id === key.slice(0, cut))?.questions?.[+key.slice(cut + 1)];
    if (question) items.push({ lesson_id: lessonId, lesson_title: lesson.title, question: question.question, due: srs[key].due });
  }
  return items.sort((a, b) => a.due.localeCompare(b.due));
}

// Draw the page, one section per kind of item. A section with no items is left out.
export async function renderReview() {
  state.lesson = null; renderSidebar(); setChatKey("review");
  const stale = routeGuard();
  const { quizzes, exercises, written, due_quizzes: dueQuizzes = [], due_cards: dueCards = [], gaps = [] } = await api("/api/review");
  if (stale()) return;
  const waiting = await waitingWrongAnswers(new Set([...dueQuizzes, ...quizzes].map((q) => q.key)));
  if (stale()) return;
  const main = $("#main");
  main.innerHTML = "";
  const inner = el("div", { class: "inner" }, el("h1", {}, "Review queue"),
    el("p", { class: "muted" }, "Everything that needs another look: quiz questions and flashcards that are due (spaced repetition), exercises you tried but did not pass, written tasks that scored below 7/10, and gaps from your mock interviews. A wrong quiz answer comes back the next day, not at once. This page has no daily limit; the Today page has one."));
  main.append(inner);
  const waitingSection = () => {
    if (!waiting.length) return;
    inner.append(el("h2", {}, "Wrong answers that come back later", el("span", { class: "muted small" }, ` (${waiting.length})`)),
      el("div", { class: "card" },
        el("p", { class: "muted small", style: "margin-top:0" }, "You answered these wrongly. Each one is asked again here on its date: to answer again at once proves nothing. Until then, read the lesson again."),
        el("ul", {}, waiting.map((w) => el("li", {}, inlineMd(w.question),
          el("span", { class: "muted small" }, ` · back on ${w.due} · from `, el("a", { href: `#/lesson/${w.lesson_id}` }, w.lesson_title)))))));
  };
  if (!quizzes.length && !exercises.length && !written.length && !dueQuizzes.length && !dueCards.length && !gaps.length) {
    inner.append(el("div", { class: "card" }, waiting.length ? "Nothing to review now. Well done. Do a Drill, or answer more quizzes in the lessons."
      : "Nothing to review. Well done. Do a Drill, or answer more quizzes in the lessons."));
    waitingSection();
    return;
  }
  if (dueCards.length || dueQuizzes.length) {
    inner.append(el("h2", {}, "Due for spaced repetition", el("span", { class: "muted small" }, ` (${dueCards.length + dueQuizzes.length})`)));
    for (const item of dueCards) inner.append(el("div", { class: "card" }, from(item), flashcard(item, item.key)));
    for (const item of dueQuizzes) inner.append(quizReviewCard(item));
  }
  // Questions you got wrong. A right answer takes one out of the queue; nothing is scheduled here.
  if (quizzes.length) {
    // Wrong answers from before review dates existed. One answer here gives each a review date.
    inner.append(el("h2", {}, "Quiz questions you got wrong", el("span", { class: "muted small" }, ` (${quizzes.length})`)));
    for (const item of quizzes) inner.append(quizReviewCard(item));
  }
  if (gaps.length) inner.append(el("h2", {}, "Gaps from your mock interviews"), gapsCard(gaps));
  if (exercises.length) {
    inner.append(el("h2", {}, "Exercises to finish", el("span", { class: "muted small" }, ` (${exercises.length})`)));
    for (const item of exercises) {
      inner.append(from(item), exerciseWidget(item.block));
    }
  }
  if (written.length) {
    inner.append(el("h2", {}, "Written tasks below 7/10", el("span", { class: "muted small" }, ` (${written.length})`)));
    inner.append(el("div", { class: "card" }, el("ul", {}, written.map((w) =>
      el("li", {}, el("a", { href: `#/lesson/${w.lesson_id}` }, `${w.title}`), ` — ${w.score}/10 in "${w.lesson_title}". Improve it and submit again.`)))));
  }
  waitingSection();
  inner.append(el("p", { class: "muted small" }, `${plural(quizzes.length + exercises.length + written.length, "item")} in total.`));
  refreshEditors(inner);
}
