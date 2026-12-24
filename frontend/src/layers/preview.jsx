// The page behind layers.html. ?item=<id> opens one item; "Open in generator"
// has no prompt box to fill here, so it shows the prompt as the page's title.
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "../index.css";
import "../App.css";
import LayerView from "./LayerView";

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <LayerView
      initialItem={new URLSearchParams(window.location.search).get("item")}
      onOpenPrompt={(prompt) => { document.title = `Open in generator: ${prompt}`; }}
    />
  </StrictMode>,
);
