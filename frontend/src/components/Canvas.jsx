import { useEffect, useMemo, useRef, useState } from "react";
import Diagram from "./Diagram";
import LargeDownload from "./LargeDownload";
import Simulator from "./Simulator";
import TransitionList from "./TransitionList";
import useRun from "./useRun";
import WordTree from "./WordTree";
import { drawingBlocker, listNames } from "../diagramLayout";
import { demoWord, runnable } from "../run";
import { openInDraw } from "../machines/draft";
import { asMachine, fromDfa, shrink, wordTree } from "../machines/engine";

export default function Canvas({ data, loading, error, explanation, onRetryExplanation }) {
  const rootRef = useRef(null);

  // On a narrow screen the canvas is below the form: bring each result into view.
  useEffect(() => {
    if ((data || loading || error) && window.matchMedia("(max-width: 768px)").matches) {
      rootRef.current?.scrollIntoView({ block: "start" });
    }
  }, [data, loading, error]);

  // Render empty state
  if (!data && !loading && !error) {
    return (
      <div ref={rootRef} className="canvas-container">
        <div className="canvas-frame">
          <div className="canvas-empty">
            <span className="canvas-empty-icon">◇</span>
            <span className="canvas-empty-text">No DFA Generated</span>
            <span className="canvas-empty-hint">Enter a description and click Generate</span>
          </div>
        </div>
      </div>
    );
  }

  // Render loading state
  if (loading) {
    return (
      <div ref={rootRef} className="canvas-container">
        <div className="canvas-frame">
          <div className="loading-overlay">
            <div className="loading-spinner"></div>
            <span className="loading-text">Architecting DFA...</span>
          </div>
        </div>
      </div>
    );
  }

  // Render error state
  if (error) {
    return (
      <div ref={rootRef} className="canvas-container">
        <div className="canvas-frame">
          <div className="error-message">
            <span className="error-icon" role="img" aria-label="Error">⚠</span>
            <span><strong>Error:</strong> {error}</span>
          </div>
        </div>
      </div>
    );
  }

  return <Result key={JSON.stringify(data.dfa)} rootRef={rootRef} data={data} explanation={explanation} onRetryExplanation={onRetryExplanation} />;
}

function Result({ rootRef, data, explanation, onRetryExplanation }) {
  const panelRef = useRef(null);
  const blocker = drawingBlocker(data);
  const acceptStates = listNames(data.dfa.accept_states);
  // A machine that failed validation is never run.
  const canRun = data.valid === true && runnable(data.dfa);
  const run = useRun(data.dfa, canRun ? demoWord(data.dfa) : "");
  const [view, setView] = useState("machine");
  const inTree = view === "tree" && canRun && !blocker;
  // a copy that can be drawn on: null when there are too many states for that
  const drawing = useMemo(() => (canRun ? fromDfa(data.dfa) : null), [canRun, data.dfa]);
  const small = drawing && shrink(drawing);
  const tree = useMemo(() => (inTree ? wordTree("dfa", asMachine(data.dfa), run.word) : null), [inTree, data.dfa, run.word]);
  const accepted = data.dfa.accept_states.includes(run.current);
  return (
    <div ref={rootRef} className={blocker ? "canvas-container is-blocked" : "canvas-container"}>
      {canRun && !blocker && (
        <div className="view-bar">
          <div className="kind-picker" role="group" aria-label="View">
            <button type="button" className="sk btn" aria-pressed={view === "machine"} onClick={() => setView("machine")}>Machine</button>
            <button type="button" className="sk btn" aria-pressed={view === "tree"} onClick={() => setView("tree")}>Word tree</button>
          </div>
          {small && <p className={small.minimal ? "status push" : "status push is-warning"}>{small.minimal ? "Smallest DFA ✓" : small.why}</p>}
          {drawing && <button type="button" className={small ? "sk btn" : "sk btn push"} onClick={() => openInDraw(data.dfa, "dfa", run.word)}>Draw on it</button>}
        </div>
      )}
      <div className="canvas-stage">
        <div className="canvas-frame">
          {!blocker && !inTree && <Diagram dfa={data.dfa} panelRef={panelRef} run={canRun ? run : undefined} />}
          {inTree && <WordTree kind="dfa" tree={tree} word={run.word} level={run.pos || null} verdict={run.done ? (accepted ? "Accepted" : "Rejected") : ""} />}
          {blocker?.reason === "invalid" && (
            <div className="error-message canvas-notice" role="alert">
              <span className="error-icon" aria-hidden="true">⚠</span>
              <div>
                <strong>This DFA failed validation, so it is not shown.</strong>
                <p>It may not match your description. Reason from the server:</p>
                <p className="canvas-notice-detail">{blocker.detail}</p>
              </div>
            </div>
          )}
          {blocker?.reason === "too-large" && (
            <div className="error-message canvas-notice" role="status">
              <div>
                {blocker.detail}
                <LargeDownload key={data.dfa.states.join()} dfa={data.dfa} />
              </div>
            </div>
          )}
        </div>

        {/* DFA Info Panel */}
        <div ref={panelRef} className="dfa-info" hidden={inTree}>
          <div role="status" aria-live="polite" aria-label="DFA properties">
            <div className="dfa-info-title">DFA Properties</div>
            <div className="dfa-info-item">
              <span className="dfa-info-label">States</span>
              <span className="dfa-info-value">{data.dfa.states.length}</span>
            </div>
            <div className="dfa-info-item">
              <span className="dfa-info-label">Alphabet</span>
              <span className="dfa-info-value">{listNames(data.dfa.alphabet)}</span>
            </div>
            <div className="dfa-info-item">
              <span className="dfa-info-label">Accept States</span>
              <span className="dfa-info-value" title={acceptStates}>
                {acceptStates
                  ? acceptStates
                  : <em style={{color: 'var(--text-muted)', fontWeight: 400}}>none</em>}
              </span>
            </div>
            <div className="dfa-info-item">
              <span className="dfa-info-label">Valid</span>
              <span className={`dfa-info-value ${data.valid === true ? 'dfa-info-valid' : 'dfa-info-invalid'}`}>
                {data.valid === true ? "✓ Yes" : "✗ No"}
              </span>
            </div>
          </div>
          {blocker?.reason !== "invalid" && <TransitionList dfa={data.dfa} />}
        </div>
      </div>
      {canRun && <Simulator dfa={data.dfa} run={run} explanation={explanation} onRetryExplanation={onRetryExplanation} />}
    </div>
  );
}
