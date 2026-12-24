// The sidebar: the description of the DFA, the generate button and the examples.
import { EXAMPLE_GROUPS } from "../examples";
import { isSubmitShortcut } from "../shortcuts";
import TopNav from "./TopNav";

export default function PromptPanel({ prompt, loading, onPromptChange, onGenerate }) {
  const handleKeyPress = (e) => {
    if (isSubmitShortcut(e, loading)) {
      onGenerate();
    }
  };

  return (
    <aside className="sidebar">
      <TopNav current="app" />

      <div className="sidebar-content">
        {/* Prompt Input */}
        <div className="prompt-section">
          <label className="section-label" htmlFor="dfa-prompt">Describe a language</label>
          <textarea
            id="dfa-prompt"
            className="prompt-textarea"
            placeholder="For example: even number of 1s"
            value={prompt}
            onChange={(e) => onPromptChange(e.target.value)}
            onKeyDown={handleKeyPress}
          />
          <p className="prompt-hint">
            Press <kbd>Ctrl</kbd> or <kbd>⌘</kbd>+<kbd>Enter</kbd> to generate
          </p>

          <button
            className="generate-btn"
            onClick={onGenerate}
            disabled={loading || !prompt.trim()}
          >
            {loading ? "Generating..." : "Generate DFA"}
          </button>
        </div>

        {/* Quick Examples */}
        <div className="examples-section">
          {EXAMPLE_GROUPS.map(({ kind, prompts }) => (
            <div key={kind}>
              <div className="section-label">{kind}</div>
              <div className="examples-list">
                {prompts.map((example) => (
                  <button key={example} type="button" className="example-chip" onClick={() => onPromptChange(example)}>
                    {example}
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>
    </aside>
  );
}
