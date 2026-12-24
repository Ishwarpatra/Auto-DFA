// The calls to the /teaching endpoints. The screens that use them are not built yet.
import { errorMessage } from "./errors";

// In production the web server forwards /api/ to the backend and removes the
// prefix; in development the backend is called directly. VITE_API_URL overrides both.
const BASE = import.meta.env.VITE_API_URL || (import.meta.env.PROD ? "/api" : "http://localhost:8000");

async function call(path, body) {
  const response = await fetch(`${BASE}/teaching/${path}`, body === undefined ? undefined : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

  if (!response.ok) {
    const errorData = await response.json().catch(() => ({}));
    throw new Error(errorMessage(errorData, response.status, response.headers.get("Retry-After")));
  }

  return response.json();
}

export const getSyllabi = () => call("syllabi");
export const getSyllabus = (id) => call(`syllabi/${encodeURIComponent(id)}`);
export const getTopics = () => call("topics");
export const getLessons = () => call("lessons");
export const getLesson = (id, level = "beginner") =>
  call(`lessons/${encodeURIComponent(id)}?level=${encodeURIComponent(level)}`);
export const getExercises = (topic) =>
  call(topic ? `exercises?topic=${encodeURIComponent(topic)}` : "exercises");

// machine: {states, start_state, accept_states, transitions}. For an exercise of
// kind "draw_nfa" each transition is a list of states and "" is an epsilon move.
// In the answer, counterexample "" means the empty string and null means there is none.
export const markAnswer = (exerciseId, machine) => call("mark", { exercise_id: exerciseId, machine });
export const explainPrompt = (prompt, level = "beginner") => call("explain", { prompt, level });
// machine here also has its alphabet.
export const minimiseMachine = (machine) => call("minimise", { machine });
