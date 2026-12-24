// Turns a failed API response into the message shown to the user. The server's own
// reason comes first; the status code only decides the wording when there is none.
const BY_STATUS = {
  400: "Invalid request. Check your prompt format.",
  413: "The request is too large.",
  422: "The server could not accept this request. Check your prompt.",
  429: "Too many requests. Wait a moment, then try again.",
  500: "Internal server error. Please try again later.",
  503: "The server is busy or unavailable. Try again shortly.",
  504: "The server took too long to answer. Try a simpler description.",
};

const sentence = (text) => (/[.!?]$/.test(text) ? text : `${text}.`);

function serverReason(body) {
  const detail = body?.detail;
  if (typeof detail === "string") return detail;
  // FastAPI's own validation errors (422) are a list
  if (Array.isArray(detail)) {
    const reasons = detail.map((d) => d?.msg?.replace(/^Value error, /, "")).filter(Boolean);
    return reasons.length ? `Invalid request: ${reasons.join("; ")}` : "";
  }
  if (detail && typeof detail === "object") {
    const { error, error_type, hint } = detail;
    if (!error) return hint || "";
    const prefix = { ServiceUnavailable: "Service unavailable: ", ValidationError: "Invalid request: ", ConnectionError: "Connection failed: " }[error_type] ?? "";
    return hint ? `${prefix}${sentence(error)} Hint: ${hint}` : `${prefix}${error}`;
  }
  // The rate limiter (429) answers { error } with no detail
  return typeof body?.error === "string" ? body.error : "";
}

// fetch() rejects with a TypeError when no answer came at all. In production the API
// shares the page's address, so there is no address worth naming.
export function requestError(error, apiUrl) {
  if (error.name === "TypeError" && error.message.includes("fetch")) {
    return `Cannot connect to the API${apiUrl && ` at ${apiUrl}`}. Ensure the backend is running.`;
  }
  return error.message || "Error: Ensure the Python API is running.";
}

export function errorMessage(body, status, retryAfter) {
  const reason = serverReason(body);
  const message = reason || BY_STATUS[status] || `The request failed (HTTP ${status}).`;
  if (/^\d+$/.test(retryAfter ?? "")) return `${sentence(message)} Try again in ${retryAfter} seconds.`;
  if (status === 429 && reason) return `${sentence(message)} Wait a moment, then try again.`;
  return message;
}
