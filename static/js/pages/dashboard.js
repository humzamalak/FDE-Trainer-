// Dashboard (the start page): the numbers for today, the Get started guide, the study plan,
// the skill map, and every track with its lessons.
import { $, el, formatDuration, plural, routeGuard, safeStorage } from "../dom.js";
import { api, saveProgress, trySave } from "../api.js";
import { renderMarkdown } from "../markdown.js";
import { allLessons, lessonDone, state } from "../state.js";
import { renderSidebar } from "../sidebar.js";
import { setChatKey } from "../tutor.js";
import { startCard } from "../setup.js";
import { sendStudyTime } from "../timer.js";

// Used until you set a study plan.
const DEFAULT_WEEKLY_HOURS = 10;

export async function renderDashboard() {
  state.lesson = null; renderSidebar();
  setChatKey("general");
  const stale = routeGuard();
  let stats = null;
  await sendStudyTime(); // the time of the lesson you just left is in the totals below
  try { stats = await api("/api/stats"); } catch (e) { /* show the page without stats */ }
  if (stale()) return;
  // The numbers for the tiles. "Continue" goes to the lesson you opened last if it is not done,
  // else to the first lesson that is not done.
  // The weekly customer practice runs next to the main tracks (see the Today page), so it never is "the next lesson".
  const weeklyIds = new Set(state.curriculum.filter((t) => t.weekly).flatMap((t) => t.lessons.map((l) => l.id)));
  const lessons = allLessons();
  const done = lessons.filter((l) => lessonDone(l.id)).length;
  const next = lessons.find((l) => !lessonDone(l.id) && !weeklyIds.has(l.id)) || lessons.find((l) => !lessonDone(l.id));
  const last = state.progress.last_lesson && lessons.find((l) => l.id === state.progress.last_lesson);
  const target = last && !lessonDone(last.id) ? last : next;
  const pct = lessons.length ? Math.round((done / lessons.length) * 100) : 0;
  const t = stats?.totals;
  const quizPct = t && t.quiz_answered ? Math.round((t.quiz_correct / t.quiz_answered) * 100) : null;
  const wrong = t ? t.quiz_answered - t.quiz_correct : 0;
  const due = stats?.due_today || 0;
  const dueConcepts = stats?.due_concepts || 0;
  const WEEKLY_TARGET_HOURS = Number(state.progress.plan?.hours_per_week) || DEFAULT_WEEKLY_HOURS;
  const weekPct = stats ? Math.min(100, Math.round((stats.seconds_week / (WEEKLY_TARGET_HOURS * 3600)) * 100)) : 0;

  // One tile. With href the whole tile is a link.
  const tile = (label, value, extra, href) => el(href ? "a" : "div", { class: href ? "tile link-tile" : "tile", href: href || false },
    el("div", { class: "tile-label" }, label), el("div", { class: "stat" }, value), extra || "");
  // The one thing to do now: due reviews first, then the lesson to continue.
  const dueAll = due + dueConcepts;
  const hero = el("section", { class: "hero", "aria-label": "Next step" },
    el("div", {},
      el("div", { class: "eyebrow" }, "Next step"),
      el("h2", {}, dueAll ? `Review ${plural(dueAll, "item")} due today` : target ? `Continue: ${target.title}` : "All lessons done"),
      el("p", { class: "muted" }, dueAll ? "Review first: it is the part that makes the learning stay. Then the next lesson."
        : target ? `About ${target.minutes || 15} min. Today gives you the reviews that are due, then this lesson.` : "Do mock interviews to get ready for the real loop.")),
    el("div", { class: "toolbar" },
      el("a", { class: "btn primary", href: "#/today" }, "Start today's session"),
      target ? el("a", { class: "btn", href: `#/lesson/${target.id}` }, "Open the lesson") : el("a", { class: "btn", href: "#/mock" }, "Mock interviews")));
  const main = $("#main");
  main.innerHTML = "";
  const inner = el("div", { class: "inner" });
  const guide = await startCard();
  inner.append(
    el("h1", {}, "Dashboard"),
    el("p", { class: "muted" }, "Zero to interview-ready. Each day, open Today: it gives you the reviews that are due, then the next lesson. Do one customer practice each week from week 1, and the mock interviews from track 6 onwards."),
    setAsideNotice(stats?.set_aside),
    hero,
    guide,
    // The guide's first step already says the tutor is off; the notice is for when the guide is hidden.
    !state.tutorReady && !guide ? el("div", { class: "notice info" }, `The AI tutor is off. ${state.tutorHelp} `, el("a", { href: "#/settings" }, "Open Settings")) : "",
    el("div", { class: "stat-grid" },
      tile("LESSONS DONE", `${done} / ${lessons.length}`, el("div", { class: "bar" }, el("i", { style: `width:${pct}%` })), target ? `#/lesson/${target.id}` : null),
      tile("DUE FOR REVIEW TODAY", String(dueAll),
        el("div", { class: "muted small" }, dueAll ? `${plural(due, "exercise")} · ${plural(dueConcepts, "concept")} · open Today →` : "Nothing due. Pass exercises and answer quizzes to add items."),
        "#/today"),
      tile("EXERCISES PASSED", t ? `${t.exercises_passed} / ${t.exercises}` : "–", el("div", { class: "muted small" }, due ? `Drill ${due} due →` : "Practise in Drill →"), due ? "#/drill/due" : "#/drill"),
      tile("STUDY STREAK", stats ? plural(stats.streak, "day") : "–",
        el("div", { class: "muted small" }, stats ? `${stats.active_days} study days in total` : "")),
      tile("STUDY TIME THIS WEEK", stats ? formatDuration(stats.seconds_week) : "–",
        el("div", {}, el("div", { class: "bar" }, el("i", { style: `width:${weekPct}%` })),
          el("div", { class: "muted small" }, `Plan: ${WEEKLY_TARGET_HOURS} h per week · today ${formatDuration(stats?.seconds_today || 0)}`))),
      tile("QUIZ ACCURACY", quizPct === null ? "–" : `${quizPct}%`,
        el("div", { class: "muted small" }, wrong > 0 ? `Review ${plural(wrong, "wrong answer")} →` : "Review queue →"), "#/review")),
  );

  if (stats) inner.append(planCard(stats.plan), skillCard(stats.skills, stats.placement));

  // Which tracks are open is remembered in this browser.
  const storage = safeStorage();
  let openTracks = [];
  try { openTracks = JSON.parse(storage?.getItem("fde-open-tracks") || "[]"); } catch (e) { /* ignore */ }
  const toggleTrack = (id) => {
    openTracks = openTracks.includes(id) ? openTracks.filter((x) => x !== id) : [...openTracks, id];
    try { storage?.setItem("fde-open-tracks", JSON.stringify(openTracks)); } catch (e) { /* ignore */ }
  };
  // One card per track: progress bar, description, and a lesson list that folds.
  for (const track of state.curriculum) {
    const d = track.lessons.filter((l) => lessonDone(l.id)).length;
    const ts = stats?.tracks.find((x) => x.id === track.id);
    const mins = track.lessons.reduce((a, l) => a + l.minutes, 0);
    const meta = `${d}/${track.lessons.length} lessons` + (ts && ts.exercises ? ` · ${ts.exercises_passed}/${ts.exercises} exercises` : "") + ` · about ${Math.max(1, Math.round(mins / 60))} h`;
    const nextInTrack = track.lessons.find((l) => !lessonDone(l.id)) || track.lessons[0];
    const exercisesPassedIn = (lessonId) => Object.entries(state.progress.exercises)
      .filter(([k, v]) => k.startsWith(lessonId + "#") && v?.passed).length;
    const lessonTime = (lessonId) => state.progress.time?.lessons?.[lessonId] || 0;
    const list = el("ol", { class: "lesson-list" }, track.lessons.map((l) =>
      el("li", {}, el("a", { href: `#/lesson/${l.id}`, class: lessonDone(l.id) ? "done" : "" },
        el("span", { class: "tick" }, lessonDone(l.id) ? "✓" : ""),
        el("span", { class: "title" }, l.title),
        el("span", { class: "muted small" },
          [exercisesPassedIn(l.id) ? `${exercisesPassedIn(l.id)} passed` : "", lessonTime(l.id) ? `${formatDuration(lessonTime(l.id))} studied` : "", `${l.minutes} min`]
            .filter(Boolean).join(" · "))))));
    const open = openTracks.includes(track.id);
    list.style.display = open ? "" : "none";
    const arrow = el("span", { class: "arrow" }, open ? "▾" : "▸");
    const showBtn = el("button", { class: "btn", "aria-expanded": String(open) }, open ? "Hide lessons" : "Show lessons");
    const head = el("div", { class: "track-head", role: "button", tabindex: "0", "aria-expanded": String(open) },
      arrow, el("strong", { style: "flex:1" }, track.title), el("span", { class: "muted small" }, meta));
    // Open or close the lesson list. The head of the card and the button both do it.
    const flip = () => {
      toggleTrack(track.id);
      const nowOpen = list.style.display === "none";
      list.style.display = nowOpen ? "" : "none";
      arrow.textContent = nowOpen ? "▾" : "▸";
      showBtn.textContent = nowOpen ? "Hide lessons" : "Show lessons";
      head.setAttribute("aria-expanded", String(nowOpen));
      showBtn.setAttribute("aria-expanded", String(nowOpen));
    };
    showBtn.onclick = flip;
    head.onclick = flip;
    head.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); flip(); } };
    const desc = el("div", { class: "muted small" });
    renderMarkdown(track.description, desc);
    inner.append(el("div", { class: "card track-card" }, head,
      el("div", { class: "bar", style: "margin:8px 0" }, el("i", { style: `width:${Math.round((d / track.lessons.length) * 100)}%` })),
      desc,
      el("div", { class: "toolbar" },
        el("a", { class: "btn primary", href: `#/lesson/${nextInTrack.id}` }, d === 0 ? "Start track" : d === track.lessons.length ? "Review track" : `Continue: ${nextInTrack.title}`),
        showBtn),
      list));
  }
  main.append(inner);
}

// A data file could not be read, so the app started without it and kept the file under a new name.
// Say so once: "OK" hides the notice for these files in this browser (the names have the date and time in them).
const SET_ASIDE_KEY = "fde-set-aside-seen";
function setAsideNotice(names) {
  const storage = safeStorage();
  let seen = [];
  try { seen = JSON.parse(storage?.getItem(SET_ASIDE_KEY) || "[]"); } catch (e) { /* show it */ }
  const fresh = (names || []).filter((name) => !seen.includes(name));
  if (!fresh.length) return "";
  const box = el("div", { class: "notice", role: "alert" },
    el("strong", {}, "A damaged data file was set aside. "),
    `The app could not read ${fresh.length === 1 ? "a data file" : `${fresh.length} data files`}, so it started without ${fresh.length === 1 ? "it" : "them"}. Nothing was deleted: `,
    `the old ${fresh.length === 1 ? "file is" : "files are"} in the data folder as ${fresh.join(", ")}. If you have a backup (Settings → Export), import it now. `,
    el("button", { class: "btn small", onclick: () => {
      try { storage?.setItem(SET_ASIDE_KEY, JSON.stringify([...seen, ...fresh])); } catch (e) { /* it shows again */ }
      box.remove();
    } }, "OK"));
  return box;
}

// 24-week plan: where you should be today at your hours per week, and whether you are ahead or behind.
function planCard(plan) {
  if (!plan) {
    const start = el("input", { type: "date", "aria-label": "Plan start date", value: new Date().toISOString().slice(0, 10) });
    const hours = el("input", { type: "number", min: "3", max: "40", step: "1", "aria-label": "Hours per week", value: String(DEFAULT_WEEKLY_HOURS), style: "width:5em" });
    return el("div", { class: "card", id: "planCard" }, el("h2", {}, "Your study plan"),
      el("p", { class: "small" }, "The tracks are planned for 24 weeks at about 10 hours per week. Set your start date and your real hours per week. The dashboard then shows where you should be and whether you are ahead or behind."),
      el("div", { class: "toolbar" }, el("label", {}, "Start ", start), el("label", {}, "Hours per week ", hours),
        el("button", { class: "btn primary", onclick: async (e) => {
          const stale = routeGuard();
          const ok = await trySave(e.target.parentNode, () => saveProgress("plan", null, { start: start.value, hours_per_week: Math.max(1, Number(hours.value) || DEFAULT_WEEKLY_HOURS) }));
          if (ok && !stale()) renderDashboard();
        } }, "Save plan")));
  }
  const d = plan.difference;
  const verdict = d >= 0 ? (d === 0 ? "On plan." : `${plural(d, "lesson")} ahead of plan.`) : `${plural(-d, "lesson")} behind plan. Add an hour per week, or move the end date.`;
  const pct = Math.min(100, Math.round((100 * plan.week) / Math.max(1, plan.total_weeks)));
  return el("div", { class: "card" },
    el("div", { class: "muted small" }, `STUDY PLAN · started ${plan.start} · ${plan.hours_per_week} h per week`),
    el("div", { class: "stat" }, `Week ${plan.week} of ${plan.total_weeks}`),
    el("div", { class: "bar" }, el("i", { style: `width:${pct}%` })),
    el("p", {}, `${plan.done_lessons} lessons done; the plan expects ${plan.expected_lessons} by today. `, el("strong", {}, verdict)),
    plan.should_be_in ? el("p", { class: "small muted" }, `This week the plan has you in: ${plan.should_be_in}.`) : "",
    el("button", { class: "btn small", onclick: async (e) => { const stale = routeGuard(); const ok = await trySave(e.target, () => saveProgress("plan", null, null)); if (ok && !stale()) renderDashboard(); } }, "Change plan"));
}

// Skill map: one bar per skill, from exercises passed, quiz accuracy and written grades.
function skillCard(skills, placement) {
  const rows = (skills || []).map((s) => {
    const parts = [`${s.lessons_done}/${s.lessons} lessons`];
    if (s.exercises) parts.push(`${s.exercises_passed}/${s.exercises} exercises`);
    if (s.quiz_accuracy !== null) parts.push(`quiz ${s.quiz_accuracy}%`);
    if (s.written_average !== null) parts.push(`written ${s.written_average}/10`);
    if (s.mock_pass_rate != null) parts.push(`mocks ${s.mock_pass_rate}% passed`);
    const placed = placement?.skills?.[s.skill];
    return el("div", { class: "skill-row" },
      el("div", { class: "skill-name" }, s.name), el("div", { class: "bar" }, el("i", { style: `width:${s.score}%` })),
      el("div", { class: "muted small" }, `${s.score}% · ${parts.join(" · ")}${placed !== undefined ? ` · placement ${placed}%` : ""}`));
  });
  return el("div", { class: "card" }, el("h2", {}, "Skill map"),
    el("p", { class: "muted small" }, "Each bar is how well you did (exercises passed without the solution open, quizzes, written grades, your last 3 mock interviews) times how much of the skill you have covered. The weakest bar is usually the best place to spend the next hour."),
    ...rows,
    el("div", { class: "toolbar" }, el("a", { class: "btn", href: "#/placement" }, placement ? `Retake placement test (last: ${placement.date})` : "Take the placement test (about 10 min)")));
}
