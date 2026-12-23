// Ctrl+Enter (Cmd+Enter on a Mac) generates, unless a request is already running.
export const isSubmitShortcut = (event, loading) =>
  !loading && event.key === "Enter" && (event.ctrlKey || event.metaKey);
