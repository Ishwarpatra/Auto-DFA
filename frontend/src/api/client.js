// The calls to the backend.
import { errorMessage } from "./errors";

// API URL from environment variable with fallback to localhost for development
// Empty string means use relative paths (for nginx proxy in production)
export const API_URL = import.meta.env.VITE_API_URL || (import.meta.env.PROD ? "" : "http://localhost:8000");

// POST /generate. Returns the answer, or throws an Error with the message to show.
export async function generateDfa(prompt) {
  const response = await fetch(`${API_URL}/generate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ prompt: prompt }),
  });

  if (!response.ok) {
    const errorData = await response.json().catch(() => ({}));
    throw new Error(errorMessage(errorData, response.status, response.headers.get("Retry-After")));
  }

  return response.json();
}
