// The four screens, chosen by the address after "#": no server setting is needed
// and the back button works.
import { useSyncExternalStore } from "react";

// Counts the moves made by links, the back button and the address bar. The generator
// tidies the address without moving, so the address alone cannot tell them apart.
let visits = 0;

const listen = (changed) => {
  const moved = () => {
    visits += 1;
    changed();
  };
  window.addEventListener("hashchange", moved);
  return () => window.removeEventListener("hashchange", moved);
};

export function parseRoute(hash) {
  const [path, query = ""] = hash.replace(/^#/, "").split("?");
  const page = { "/app": "app", "/draw": "draw", "/map": "map" }[path] ?? "home";
  return { page, prompt: new URLSearchParams(query).get("q") ?? "" };
}

export const generatorLink = (prompt = "") => (prompt ? `#/app?q=${encodeURIComponent(prompt)}` : "#/app");

export function useRoute() {
  const at = useSyncExternalStore(listen, () => `${visits} ${window.location.hash}`, () => "0 ");
  const hash = at.slice(at.indexOf(" ") + 1);
  return { ...parseRoute(hash), hash, visit: at };
}
