// The front page: what the app does, shown by the app itself.
import { useState } from "react";
import DemoMachine from "../components/DemoMachine";
import TopNav from "../components/TopNav";
import { EXAMPLE_GROUPS, REFUSED } from "../examples";
import { generatorLink } from "../route";

export default function LandingPage() {
  const [prompt, setPrompt] = useState("");
  const build = (event) => {
    event.preventDefault();
    window.location.assign(generatorLink(prompt.trim()));
  };

  return (
    <div className="page landing">
      <TopNav current="home" />
      <main>
        <section className="hero">
          <div className="hero-words">
            <h1>Write a sentence. Watch its machine run.</h1>
            <p>
              Describe a language in English. Auto-DFA draws the deterministic finite automaton for it,
              then reads any string through it one symbol at a time.
            </p>
            <form onSubmit={build}>
              <label htmlFor="landing-prompt">Describe a language</label>
              <div>
                <input id="landing-prompt" value={prompt} onChange={(e) => setPrompt(e.target.value)} placeholder="even number of 1s" autoComplete="off" />
                <button type="submit">Build the machine</button>
              </div>
            </form>
          </div>
          <DemoMachine />
        </section>

        <section className="sentences" aria-labelledby="sentences-title">
          <h2 id="sentences-title">Sentences it reads</h2>
          <dl>
            {EXAMPLE_GROUPS.map(({ kind, prompts }) => (
              <div key={kind}>
                <dt>{kind}</dt>
                <dd>{prompts.map((text) => <a key={text} href={generatorLink(text)}>{text}</a>)}</dd>
              </div>
            ))}
          </dl>
        </section>

        <section className="refusals" aria-labelledby="refusals-title">
          <div>
            <h2 id="refusals-title">It says no rather than guess</h2>
            <p>
              A wrong machine that looks right teaches the wrong thing. A sentence that could mean two
              different machines, or a language no finite machine can accept, gets a reason instead of a
              drawing. Where the sentence leaves something unsaid, such as the number base, the "Read as"
              line says what was assumed. Every machine that
              is drawn has first been checked against a second, separately written definition of what the
              app understood. Whether it understood you is for you to check, on the "Read as" line.
            </p>
          </div>
          <ul>
            {REFUSED.map(({ sentence, reason }) => (
              <li key={sentence}>
                <q>{sentence}</q>
                <p>{reason}</p>
              </li>
            ))}
          </ul>
        </section>
      </main>
      <footer className="page-foot">
        <a href="#/app">Open the generator</a>
        <a href="#/map">See where regular languages sit in the language map</a>
      </footer>
    </div>
  );
}
