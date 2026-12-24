// Describe a language, see its DFA.
import { useCallback, useEffect, useRef, useState } from "react";
import { API_URL, generateDfa } from "../api/client";
import { requestError } from "../api/errors";
import { explainPrompt } from "../api/teaching";
import Canvas from "../components/Canvas";
import ErrorBoundary from "../components/ErrorBoundary";
import KindPicker from "../components/KindPicker";
import PromptPanel from "../components/PromptPanel";
import TopNav from "../components/TopNav";
import { openInDraw } from "../machines/draft";
import { sameDfa } from "../run";
import { generatorLink } from "../route";

export default function GeneratorPage({ initialPrompt = "" }) {
  const [prompt, setPrompt] = useState(initialPrompt);
  const [dfaData, setDfaData] = useState(null);
  // undefined: not here yet; { unavailable: why } when there is none to show
  const [explanation, setExplanation] = useState(undefined);
  const [loading, setLoading] = useState(Boolean(initialPrompt));
  const [error, setError] = useState(null);
  const latest = useRef(0);
  const built = useRef(""); // the sentence behind the machine on screen

  const explain = useCallback((asked, dfa, id) => {
    setExplanation(undefined);
    explainPrompt(asked)
      .then((answer) => (sameDfa(answer.dfa, dfa)
        ? answer.explanation
        : { unavailable: "The explanation that came back was for a different machine." }))
      .catch((err) => ({ unavailable: requestError(err, API_URL) }))
      .then((found) => { if (id === latest.current) setExplanation(found); });
  }, []);

  // Asks for the machine, then for its explanation. An answer to an older request is dropped.
  const request = useCallback(async (asked) => {
    const id = ++latest.current;
    try {
      const data = await generateDfa(asked);
      if (id !== latest.current) return;
      setDfaData(data);
      setError(null);
      built.current = asked;
      if (data.valid === true) explain(asked, data.dfa, id);
    } catch (err) {
      if (id !== latest.current) return;
      console.error(err);
      setError(requestError(err, API_URL));
    } finally {
      if (id === latest.current) setLoading(false);
    }
  }, [explain]);

  // A sentence given in the address is built straight away, once.
  const asked = useRef(false);
  useEffect(() => {
    if (initialPrompt && !asked.current) {
      asked.current = true;
      request(initialPrompt);
    }
  }, [initialPrompt, request]);

  const retryExplanation = () => explain(built.current, dfaData.dfa, latest.current);

  const handleGenerate = () => {
    if (!prompt.trim()) return;
    // The address no longer describes what is on screen: drop the sentence from it, so
    // that reloading does not bring back an older machine.
    if (window.location.hash !== generatorLink()) window.history.replaceState(null, "", generatorLink());
    setLoading(true);
    setError(null);
    setExplanation(undefined);
    request(prompt);
  };

  return (
    <div className="app-container">
      <TopNav current="app">
        {/* the sentence makes a DFA; the other kinds are drawn, starting from it */}
        <KindPicker kind="dfa" onPick={(kind) => { if (kind !== "dfa") openInDraw(dfaData?.valid === true ? dfaData.dfa : null, kind); }} />
      </TopNav>
      <h1 className="visually-hidden">Type a sentence, see its machine</h1>
      <PromptPanel prompt={prompt} loading={loading} onPromptChange={setPrompt} onGenerate={handleGenerate} />
      <div className="main-workspace">
        {/* Main Canvas - wrapped in ErrorBoundary */}
        <ErrorBoundary>
          <Canvas data={dfaData} loading={loading} error={error} explanation={explanation} onRetryExplanation={retryExplanation} />
        </ErrorBoundary>
      </div>
    </div>
  );
}
