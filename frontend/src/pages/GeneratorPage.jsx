// Describe a language, see its DFA.
import { useState } from "react";
import { API_URL, generateDfa } from "../api/client";
import Canvas from "../components/Canvas";
import ErrorBoundary from "../components/ErrorBoundary";
import PromptPanel from "../components/PromptPanel";

export default function GeneratorPage() {
  const [prompt, setPrompt] = useState("");
  const [dfaData, setDfaData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const handleGenerate = async () => {
    if (!prompt.trim()) return;

    setLoading(true);
    setError(null);

    try {
      const data = await generateDfa(prompt);
      setDfaData(data);
    } catch (err) {
      console.error(err);
      // Check if it's a network error (fetch failed entirely)
      if (err.name === "TypeError" && err.message.includes("fetch")) {
        setError(`Cannot connect to API at ${API_URL}. Ensure the backend is running.`);
      } else {
        setError(err.message || "Error: Ensure the Python API is running.");
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="app-container">
      <div className="main-workspace">
        <PromptPanel prompt={prompt} loading={loading} onPromptChange={setPrompt} onGenerate={handleGenerate} />

        {/* Main Canvas - wrapped in ErrorBoundary */}
        <ErrorBoundary>
          <Canvas data={dfaData} loading={loading} error={error} />
        </ErrorBoundary>
      </div>
    </div>
  );
}
