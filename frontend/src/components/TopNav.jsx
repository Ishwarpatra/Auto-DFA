// The way between the screens. A screen can put its own controls beside the links.
import Wordmark from "./Wordmark";

const LINKS = [["app", "#/app", "Type it"], ["draw", "#/draw", "Draw it"], ["map", "#/map", "Language map"]];

export default function TopNav({ current, children }) {
  return (
    <header className="top-nav">
      <a className="home-link" href="#/" aria-current={current === "home" ? "page" : undefined}><Wordmark /></a>
      <div className="top-nav-end">
        <nav aria-label="Screens">
          {LINKS.map(([id, href, label]) => (
            <a key={id} className="sk btn" href={href} aria-current={current === id ? "page" : undefined}>{label}</a>
          ))}
        </nav>
        {children}
      </div>
    </header>
  );
}
