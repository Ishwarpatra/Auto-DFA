// The three screens, chosen by the address after "#": no server setting is needed
// and the back button works.
import { useSyncExternalStore } from "react";

const listen = (changed) => {
  window.addEventListener("hashchange", changed);
  return () => window.removeEventListener("hashchange", changed);
};

export function parseRoute(hash) {
  const [path, query = ""] = hash.replace(/^#/, "").split("?");
  const page = path === "/app" ? "app" : path === "/map" ? "map" : "home";
  return { page, prompt: new URLSearchParams(query).get("q") ?? "" };
}

export const generatorLink = (prompt = "") => (prompt ? `#/app?q=${encodeURIComponent(prompt)}` : "#/app");

export function useRoute() {
  const hash = useSyncExternalStore(listen, () => window.location.hash, () => "");
  return { ...parseRoute(hash), hash };
}
