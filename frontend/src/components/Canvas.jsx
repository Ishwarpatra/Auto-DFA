import { useEffect, useRef } from "react";
import Diagram from "./Diagram";
import LargeDownload from "./LargeDownload";
import Simulator from "./Simulator";
import TransitionList from "./TransitionList";
import useRun from "./useRun";
import { drawingBlocker, listNames } from "../diagramLayout";
import { demoWord, runnable } from "../run";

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
  return (
    <div ref={rootRef} className={blocker ? "canvas-container is-blocked" : "canvas-container"}>
      <div className="canvas-stage">
        <div className="canvas-frame">
          {!blocker && <Diagram dfa={data.dfa} panelRef={panelRef} run={canRun ? run : undefined} />}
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
        <div ref={panelRef} className="dfa-info">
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
