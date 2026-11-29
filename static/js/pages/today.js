// Today: the daily session on one page, in the order that works.
// 1. Review what is due (flashcards and quiz questions), up to the daily limit.
// 2. Drill the due coding exercises, up to the daily limit.
// 3. Study the next lesson.
// 4. Once a week: one short customer practice. Then the open gaps from your mock interviews.
// The limits (server/progress.py) keep a missed week from becoming one very long day.

import { $, el, formatDuration, plural, routeGuard } from "../dom.js";
import { api } from "../api.js";
import { allLessons, lessonDone, state } from "../state.js";
import { renderSidebar } from "../sidebar.js";
import { setChatKey } from "../tutor.js";
import { flashcard } from "../widgets.js";
import { gapsCard, quizReviewCard } from "./review.js";

const step = (n, title, done, ...children) => el("div", { class: `card step-card${done ? " done-step" : ""}` },
  el("h2", {}, el("span", { class: "step-num" }, done ? "✓" : String(n)), title), ...children);

export async function renderToday() {
  state.lesson = null; renderSidebar(); setChatKey("general");
  const stale = routeGuard();
  const data = await api("/api/today");
  if (stale()) return;
  const { queue, concepts, weekly, gaps } = data;
  const main = $("#main");
  main.innerHTML = "";
  const inner = el("div", { class: "inner" }, el("h1", {}, "Today"),
    el("p", { class: "muted" }, `Do the steps in order. Review comes first: it is the part that makes the learning stay. Studied today: ${formatDuration(data.seconds_today)}.`));
  main.append(inner);

  // 1. Concepts: cards and quiz questions, most overdue first, mixed.
  let left = concepts.length;
  const count = el("span", { class: "muted small" }, left ? ` (${left} left)` : "");
  const answered = () => { left -= 1; count.textContent = left > 0 ? ` (${left} left)` : " (done)"; };
  const list = el("div", {}, concepts.map((item) => (item.type === "card"
    ? el("div", { class: "card" }, el("div", { class: "muted small" }, "From: ", el("a", { href: `#/lesson/${item.lesson_id}` }, item.lesson_title)), flashcard(item, item.key, answered))
    : quizReviewCard(item, answered))));
  const waiting = queue.waiting_concepts ? el("p", { class: "muted small" }, `${plural(queue.waiting_concepts, "more item")} wait for tomorrow (daily limit: ${queue.cap_concepts}). To do more today, open `, el("a", { href: "#/review" }, "Review"), ".") : "";
  inner.append(step(1, el("span", {}, "Review flashcards and quiz questions", count), !concepts.length,
    concepts.length ? el("p", { class: "muted small" }, "Say each answer aloud before you look.")
      : el("p", {}, queue.done_concepts ? `Done: ${plural(queue.done_concepts, "item")} reviewed today.` : "Nothing is due. Items arrive when you complete lessons and answer quizzes."),
    list, waiting));

  // 2. Drills: one page per exercise (the Drill page), so here is only the count and the button.
  const drills = queue.drills.length;
  inner.append(step(2, "Drill due exercises from memory", !drills,
    drills ? el("p", {}, `${plural(drills, "exercise")} due today, about 20 minutes each at most.`)
      : el("p", {}, queue.done_drills ? `Done: ${plural(queue.done_drills, "drill")} today.` : "No exercise is due."),
    queue.waiting_drills ? el("p", { class: "muted small" }, `${plural(queue.waiting_drills, "more exercise")} wait for tomorrow (daily limit: ${queue.cap_drills}).`) : "",
    el("div", { class: "toolbar" }, drills ? el("a", { class: "btn primary", href: "#/drill/due" }, "Start the drill")
      : el("a", { class: "btn", href: "#/drill" }, "Extra drill (optional)"))));

  // 3. The next lesson of the main tracks (the weekly track has its own step).
  const weeklyIds = new Set(state.curriculum.filter((t) => t.weekly).flatMap((t) => t.lessons.map((l) => l.id)));
  const lessons = allLessons().filter((l) => !weeklyIds.has(l.id));
  const last = state.progress.last_lesson && lessons.find((l) => l.id === state.progress.last_lesson);
  const target = last && !lessonDone(last.id) ? last : lessons.find((l) => !lessonDone(l.id));
  const today = new Date().toISOString().slice(0, 10);
  const doneToday = Object.values(state.progress.lessons || {}).some((d) => String(d).slice(0, 10) === today);
  inner.append(step(3, "Study the next lesson", doneToday,
    target ? el("p", {}, el("strong", {}, target.title), ` · about ${target.minutes} min. Type the examples, do the exercises, then use "Practise this lesson" at the end.`)
      : el("p", {}, "All lessons are done. Do a mock interview."),
    el("div", { class: "toolbar" }, target ? el("a", { class: "btn primary", href: `#/lesson/${target.id}` }, doneToday ? "Next lesson (optional)" : "Open the lesson")
      : el("a", { class: "btn primary", href: "#/mock" }, "Mock interviews"))));

  // 4. Once a week: a short customer practice, from week 1. Customer skill grows slowly, so it starts early.
  if (weekly) {
    inner.append(step(4, "This week: one customer practice (10 minutes)", weekly.done_this_week,
      weekly.done_this_week ? el("p", {}, "Done for this week. The next one: ", el("a", { href: `#/lesson/${weekly.id}` }, weekly.title), ".")
        : el("p", {}, el("strong", {}, weekly.title), ". Write a short answer, then compare it with the model answer. Say it aloud first: a real customer hears you, not reads you."),
      weekly.done_this_week ? "" : el("div", { class: "toolbar" }, el("a", { class: "btn primary", href: `#/lesson/${weekly.id}` }, "Open the practice"))));
  }

  if (gaps.length) inner.append(el("h2", {}, "Gaps from your mock interviews"), gapsCard(gaps));
}
