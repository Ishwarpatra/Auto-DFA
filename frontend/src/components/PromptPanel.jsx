// The sentence line: the description of the DFA, the generate button and the examples.
import { useEffect, useRef } from "react";
import { EXAMPLE_GROUPS } from "../examples";
import { isSubmitShortcut } from "../shortcuts";

const SHOWN = ["contains '01'", "even number of 1s", "divisible by 3", "binary strings where 0 and 1 alternate"];

export default function PromptPanel({ prompt, loading, onPromptChange, onGenerate }) {
  const box = useRef(null);

  // One line until the sentence needs more, so that none of it is hidden. The
  // lines also move when the box gets narrower or the hand-written font arrives.
  useEffect(() => {
    const fit = () => {
      box.current.style.height = "auto";
      box.current.style.height = `${box.current.scrollHeight}px`;
    };
    fit();
    document.fonts.ready.then(() => box.current && fit());
    window.addEventListener("resize", fit);
    return () => window.removeEventListener("resize", fit);
  }, [prompt]);

  const handleKeyPress = (e) => {
    if (isSubmitShortcut(e, loading)) {
      onGenerate();
    }
  };
  const chip = (example) => (
    <button key={example} type="button" className="example-chip sk" onClick={() => onPromptChange(example)}>
      {example}
    </button>
  );

  return (
    <div className="prompt-bar">
      <div className="prompt-row">
        <div className="prompt-field sk">
          <label className="section-label" htmlFor="dfa-prompt">Describe a language</label>
          <textarea
            ref={box}
            id="dfa-prompt"
            className="prompt-textarea"
            rows={1}
            placeholder="even number of 1s"
            value={prompt}
            onChange={(e) => onPromptChange(e.target.value)}
            onKeyDown={handleKeyPress}
          />
        </div>
        <button
          className="generate-btn"
          onClick={onGenerate}
          disabled={loading || !prompt.trim()}
        >
          {loading ? "Generating..." : "Generate DFA"}
        </button>
      </div>

      <div className="examples-section">
        <span className="section-label">Try</span>
        {SHOWN.map(chip)}
        <details className="more-examples">
          <summary>More sentences</summary>
          <div>
            {EXAMPLE_GROUPS.map(({ kind, prompts }) => (
              <div key={kind} className="examples-list">
                <span>{kind}</span>
                {prompts.map(chip)}
              </div>
            ))}
          </div>
        </details>
        <span className="prompt-hint"><kbd>Ctrl</kbd> or <kbd>⌘</kbd>+<kbd>Enter</kbd> generates</span>
      </div>
    </div>
  );
}
