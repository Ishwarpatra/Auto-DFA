// The front page: what the app does, shown by the app itself.
import { useState } from "react";
import DemoMachine from "../components/DemoMachine";
import { EXAMPLE_GROUPS, REFUSED } from "../examples";
import { generatorLink } from "../route";

// Three states by hand: the last one accepts.
function Doodle() {
  return (
    <svg className="doodle" viewBox="0 0 440 120" role="img" aria-label="Three states joined by arrows, the last one an accept state">
      <path className="blue" d="M14 66 Q36 63 56 65 M45 56 L58 65 L44 73" />
      <path d="M95 34 C123 33 129 53 127 67 C125 87 108 97 93 95 C73 94 63 80 64 63 C66 45 79 35 101 35" />
      <path className="marked" d="M237 34 C259 35 268 49 267 66 C266 84 251 96 233 95 C216 94 204 79 205 63 C207 46 220 33 243 35" />
      <path d="M376 33 C398 34 409 49 408 65 C407 85 390 97 373 95 C354 93 344 79 345 63 C347 45 361 32 383 35" />
      <path d="M376 41 C391 41 400 52 400 65 C399 79 388 88 374 87 C361 86 353 77 353 64 C354 51 363 41 381 42" />
      <path d="M131 65 Q165 61 199 65 M188 57 L201 65 L187 72 M271 65 Q305 68 339 64 M328 57 L341 64 L328 72" />
      <text x="165" y="50">0</text>
      <text x="305" y="50">1</text>
    </svg>
  );
}

export default function LandingPage() {
  const [prompt, setPrompt] = useState("");
  const build = (event) => {
    event.preventDefault();
    window.location.assign(generatorLink(prompt.trim()));
  };

  return (
    <div className="page landing">
      <main>
        <section className="hero">
          <h1>Auto-DFA</h1>
          <p>Draw a machine. Run a word through it.</p>
          <Doodle />
          <div className="hero-ways">
            <form onSubmit={build} className="sk">
              <label htmlFor="landing-prompt">Type a sentence</label>
              <div>
                <input id="landing-prompt" value={prompt} onChange={(e) => setPrompt(e.target.value)} placeholder="even number of 1s" autoComplete="off" />
                <button type="submit" className="sk btn is-main">Build the machine</button>
              </div>
            </form>
            <a className="sk btn hero-draw" href="#/draw">Draw your own</a>
          </div>
        </section>

        <DemoMachine />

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
              A wrong machine that looks right teaches the wrong thing, so an unclear or impossible
              sentence gets a reason instead of a drawing. Every machine drawn is first checked against
              a second, separately written definition. Whether it understood you is yours to check, on
              the "Read as" line, which also says what was assumed, such as the number base.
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
        <a href="#/app">Type a sentence</a>
        <a href="#/draw">Draw your own</a>
        <a href="#/map">Where regular languages sit in the language map</a>
      </footer>
    </div>
  );
}
