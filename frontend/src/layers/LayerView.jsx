// The layer view (R9): language classes, grammars and machines, conversions and
// compiler stages. Its text is in layers.json and its machines in examples.json;
// no server is called.
//
// The host gives it a box of any size and it scrolls inside it. It relies on the
// host loading index.css (colours) and App.css (the diagram's styles).
import { useEffect, useRef, useState } from "react";
import Diagram from "../components/Diagram";
import content from "./layers.json";
import examples from "./examples.json";
import "./LayerView.css";

const sentences = (claims) => claims.map((claim) => <p key={claim}>{claim}</p>);

// Mounted anew for each item, so each diagram starts at the default view.
export function ItemPanel({ item, onOpenPrompt, onOpenTopic }) {
  const noOverlay = useRef(null); // Diagram keeps clear of a properties panel; there is none here
  const example = item.example && examples[item.example];
  return (
    <>
      <h3>{item.title}</h3>
      {sentences(item.claims)}
      {item.topic && onOpenTopic && (
        <button type="button" className="layer-action" onClick={() => onOpenTopic(item.topic)}>Open the lesson</button>
      )}
      {example ? (
        <>
          <h4>Live example: {example.prompt}</h4>
          {sentences(content.exampleNotes[item.example])}
          <div className="layer-diagram">
            <Diagram dfa={example.dfa} panelRef={noOverlay} />
          </div>
          <pre className="layer-grammar">{example.grammar}</pre>
          {onOpenPrompt && (
            <button type="button" className="layer-action" onClick={() => onOpenPrompt(example.prompt)}>Open in generator</button>
          )}
        </>
      ) : (
        <p className="layer-later">Live example: coming later.</p>
      )}
    </>
  );
}

/**
 * initialItem: id of the item to open first (see layers.json).
 * onOpenPrompt(text): fills the host's prompt box; without it the button is hidden.
 * onOpenTopic(id): opens the lesson of an item that has a topic.
 */
export default function LayerView({ initialItem, onOpenPrompt, onOpenTopic }) {
  const first = content.items.find((item) => item.id === initialItem);
  const [layerId, setLayerId] = useState(first?.layer ?? content.layers[0].id);
  const [openId, setOpenId] = useState(first?.id ?? null);
  const listRef = useRef(null);
  const panelRef = useRef(null);

  // In a narrow box the details are below the list: bring them into view.
  useEffect(() => {
    const panel = panelRef.current;
    if (openId && panel.offsetTop > listRef.current.offsetTop) panel.scrollIntoView({ block: "start" });
  }, [openId]);

  const layer = content.layers.find((one) => one.id === layerId);
  const items = content.items.filter((item) => item.layer === layerId);
  const open = items.find((item) => item.id === openId);

  const button = (item) => (
    <button type="button" className="layer-item" data-item={item.id} aria-pressed={item === open} onClick={() => setOpenId(item.id)}>
      {item.title}
    </button>
  );

  return (
    <div className="layer-view">
      <p className="layer-review" role="note">
        {content.review.date ? `Checked by a teacher on ${content.review.date}.` : "Not yet checked by a teacher."}
      </p>
      <nav className="layer-tabs" aria-label="Layers">
        {content.layers.map((one) => (
          <button
            key={one.id}
            type="button"
            data-layer={one.id}
            aria-pressed={one.id === layerId}
            onClick={() => { setLayerId(one.id); setOpenId(null); }}
          >
            {one.title}
          </button>
        ))}
      </nav>
      <div className="layer-body">
        <div ref={listRef}>
          <h2>{layer.title}</h2>
          {sentences(layer.claims)}
          {layerId === "classes" ? (
            // Listed smallest first, so each box goes around the ones before it.
            items.reduce((inner, item) => <div className="layer-box">{button(item)}{inner}</div>, null)
          ) : (
            <ul className="layer-list">
              {items.map((item) => <li key={item.id}>{button(item)}</li>)}
            </ul>
          )}
        </div>
        <section ref={panelRef} className="layer-panel" aria-label="Details">
          {open
            ? <ItemPanel key={open.id} item={open} onOpenPrompt={onOpenPrompt} onOpenTopic={onOpenTopic} />
            : <p className="layer-later">Choose an item to see its details and example.</p>}
        </section>
      </div>
    </div>
  );
}
