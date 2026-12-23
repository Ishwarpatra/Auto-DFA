// The sidebar: the description of the DFA, the generate button and the examples.
import { isSubmitShortcut } from "../shortcuts";

// Example prompts for quick selection
const EXAMPLE_PROMPTS = [
  "ends with 'a'",
  "contains '01'",
  "starts with 'ab'",
  "even number of 1s",
  "divisible by 3",
];

export default function PromptPanel({ prompt, loading, onPromptChange, onGenerate }) {
  const handleKeyPress = (e) => {
    if (isSubmitShortcut(e, loading)) {
      onGenerate();
    }
  };

  return (
    <aside className="sidebar">
      <div className="sidebar-header">
        <div className="sidebar-logo">
          <span className="sidebar-logo-icon">◊</span>
          Auto-DFA
        </div>
        <div className="sidebar-subtitle">AI-Powered State Machine Generator</div>
      </div>

      <div className="sidebar-content">
        {/* Prompt Input */}
        <div className="prompt-section">
          <label className="section-label" htmlFor="dfa-prompt">Describe Your DFA</label>
          <textarea
            id="dfa-prompt"
            className="prompt-textarea"
            placeholder="Enter a natural language description...

Examples:
• Strings ending with 'a'
• Contains substring '01'
• Even number of 1s
• Divisible by 3"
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
            {loading ? (
              <>
                <span className="generate-btn-icon">⟳</span>
                Generating...
              </>
            ) : (
              <>
                <span className="generate-btn-icon">⚡</span>
                Generate DFA
              </>
            )}
          </button>
        </div>

        {/* Quick Examples */}
        <div className="examples-section">
          <div className="section-label">Quick Examples</div>
          <div className="examples-list">
            {EXAMPLE_PROMPTS.map((example, index) => (
              <button
                key={index}
                className="example-chip"
                onClick={() => onPromptChange(example)}
              >
                {example}
              </button>
            ))}
          </div>
        </div>
      </div>
    </aside>
  );
}
