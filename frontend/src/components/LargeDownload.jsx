import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { flushSync } from "react-dom";
import { Drawing, Markers } from "./Diagram";
import { picturable, tableCsv } from "../diagramLayout";

function save(name, type, text) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([text], { type }));
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

// The same drawing as on screen, as the text of a .svg file.
function svgText(dfa, layout) {
  const { minX, minY, maxX, maxY } = layout.bounds;
  const [width, height] = [maxX - minX, maxY - minY];
  const holder = document.createElement("div");
  const root = createRoot(holder);
  flushSync(() => root.render(
    <svg xmlns="http://www.w3.org/2000/svg" width={Math.ceil(width)} height={Math.ceil(height)} viewBox={`${minX} ${minY} ${width} ${height}`}>
      <rect x={minX} y={minY} width={width} height={height} fill="white" />
      <Markers />
      <Drawing dfa={dfa} layout={layout} highlight={null} tracing={() => ({})} />
    </svg>,
  ));
  const text = new XMLSerializer().serializeToString(holder.firstChild);
  root.unmount();
  return text;
}

// Offered when a DFA is too large to show on screen.
export default function LargeDownload({ dfa }) {
  const workerRef = useRef(null);
  const [status, setStatus] = useState(""); // "", "working" or "failed"
  const name = `dfa-${dfa.states.length}-states`;

  useEffect(() => () => workerRef.current?.terminate(), []);

  const downloadPicture = () => {
    setStatus("working");
    const worker = new Worker(new URL("../layoutWorker.js", import.meta.url), { type: "module" });
    workerRef.current = worker;
    const finish = (next) => {
      worker.terminate();
      setStatus(next);
    };
    worker.onerror = () => finish("failed");
    worker.onmessage = ({ data }) => {
      try {
        save(`${name}.svg`, "image/svg+xml", svgText(dfa, data));
        finish("");
      } catch {
        finish("failed");
      }
    };
    worker.postMessage(dfa);
  };

  return (
    <div className="large-download">
      {picturable(dfa) ? (
        <button type="button" onClick={downloadPicture} disabled={status === "working"}>Download the diagram</button>
      ) : (
        <span>It is also too large for a picture file.</span>
      )}
      <button type="button" onClick={() => save(`${name}.csv`, "text/csv", tableCsv(dfa))}>Download the table</button>
      {status === "working" && <p>Preparing the diagram. A large one can take a minute or more.</p>}
      {status === "failed" && <p>The diagram could not be made. The table can still be downloaded.</p>}
    </div>
  );
}
