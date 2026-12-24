// frontend/src/App.jsx - the four screens
import { useEffect } from "react";
import DrawPage from "./pages/DrawPage";
import GeneratorPage from "./pages/GeneratorPage";
import LandingPage from "./pages/LandingPage";
import MapPage from "./pages/MapPage";
import { useRoute } from "./route";
import "./App.css";
import "./pages/pages.css";
import "./pages/draw.css";

export default function App() {
  const { page, prompt, hash, visit } = useRoute();
  // Braces matter: newer browsers return a promise from scrollTo, which React would call on leaving.
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [hash]);
  if (page === "app") return <GeneratorPage key={prompt ? visit : ""} initialPrompt={prompt} />;
  if (page === "draw") return <DrawPage key={visit} />;
  if (page === "map") return <MapPage />;
  return <LandingPage />;
}
