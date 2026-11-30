// Shared app state. Modules read and change it; nothing else is global.

export const state = {
  curriculum: [],
  tutorReady: false,
  tutorHelp: "",     // what to do when the tutor's AI backend is not set up
  ai: null,          // which backend each AI feature uses (see server/llm.py)
  progress: { lessons: {}, exercises: {}, quizzes: {}, written: {}, last_lesson: null, activity: {}, srs: {}, time: { days: {}, lessons: {} } },
  lesson: null,      // the open lesson
  chats: {},         // tutor chat history per context key
  chatKey: "general",
};

// True when the lesson is marked complete.
export const lessonDone = (id) => !!state.progress.lessons[id];
// Every lesson of every track, in study order.
export const allLessons = () => state.curriculum.flatMap((t) => t.lessons);

// Lessons that are complete or have at least one passed exercise.
// An exercise id starts with "<lesson id>#".
export function studiedLessons() {
  return allLessons().filter((l) =>
    lessonDone(l.id) || Object.entries(state.progress.exercises).some(([k, v]) => k.startsWith(l.id + "#") && v?.passed));
}
