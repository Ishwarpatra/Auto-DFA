// The language map: classes, grammars and machines, conversions and compiler stages.
import TopNav from "../components/TopNav";
import LayerView from "../layers/LayerView";
import { generatorLink } from "../route";

export default function MapPage() {
  return (
    <div className="page map-page">
      <TopNav current="map" />
      <main>
        <h1 className="visually-hidden">Language map</h1>
        <LayerView onOpenPrompt={(prompt) => window.location.assign(generatorLink(prompt))} />
      </main>
    </div>
  );
}
