// Lays out a large diagram away from the page, which stays usable meanwhile.
import { layoutDiagram } from "./diagramLayout.js";

self.onmessage = ({ data }) => self.postMessage(layoutDiagram(data));
