// Describe a language, see its DFA.
import { useCallback, useEffect, useRef, useState } from "react";
import { API_URL, generateDfa } from "../api/client";
import { explainPrompt } from "../api/teaching";
import Canvas from "../components/Canvas";
import ErrorBoundary from "../components/ErrorBoundary";
import PromptPanel from "../components/PromptPanel";
import { sameDfa } from "../run";

export default function GeneratorPage({ initialPrompt = "" }) {
  const [prompt, setPrompt] = useState(initialPrompt);
  const [dfaData, setDfaData] = useState(null);
  const [explanation, setExplanation] = useState(undefined); // undefined: not yet, null: none
  const [loading, setLoading] = useState(Boolean(initialPrompt));
  const [error, setError] = useState(null);
  const latest = useRef(0);

  // Asks for the machine, then for its explanation. An answer to an older request is dropped.
  const request = useCallback(async (asked) => {
    const id = ++latest.current;
    try {
      const data = await generateDfa(asked);
      if (id !== latest.current) return;
      setDfaData(data);
      setError(null);
      if (data.valid !== true) return;
      explainPrompt(asked)
        .then((answer) => sameDfa(answer.dfa, data.dfa) ? answer.explanation : null)
        .catch(() => null)
        .then((found) => { if (id === latest.current) setExplanation(found); });
    } catch (err) {
      console.error(err);
      // Check if it's a network error (fetch failed entirely)
      if (err.name === "TypeError" && err.message.includes("fetch")) {
        setError(`Cannot connect to the API${API_URL && ` at ${API_URL}`}. Ensure the backend is running.`);
      } else {
        setError(err.message || "Error: Ensure the Python API is running.");
      }
    } finally {
      if (id === latest.current) setLoading(false);
    }
  }, []);

  // A sentence given in the address is built straight away, once.
  const asked = useRef(false);
  useEffect(() => {
    if (initialPrompt && !asked.current) {
      asked.current = true;
      request(initialPrompt);
    }
  }, [initialPrompt, request]);

  const handleGenerate = () => {
    if (!prompt.trim()) return;
    setLoading(true);
    setError(null);
    setExplanation(undefined);
    request(prompt);
  };

  return (
    <div className="app-container">
      <div className="main-workspace">
        <PromptPanel prompt={prompt} loading={loading} onPromptChange={setPrompt} onGenerate={handleGenerate} />

        {/* Main Canvas - wrapped in ErrorBoundary */}
        <ErrorBoundary>
          <Canvas data={dfaData} loading={loading} error={error} explanation={explanation} />
        </ErrorBoundary>
      </div>
    </div>
  );
}
