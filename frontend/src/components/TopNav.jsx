// The way between the screens.
import Wordmark from "./Wordmark";

const LINKS = [["app", "#/app", "Generator"], ["map", "#/map", "Language map"]];

export default function TopNav({ current }) {
  return (
    <header className="top-nav">
      <a className="home-link" href="#/" aria-current={current === "home" ? "page" : undefined}><Wordmark /></a>
      <nav aria-label="Screens">
        {LINKS.map(([id, href, label]) => (
          <a key={id} href={href} aria-current={current === id ? "page" : undefined}>{label}</a>
        ))}
      </nav>
    </header>
  );
}
