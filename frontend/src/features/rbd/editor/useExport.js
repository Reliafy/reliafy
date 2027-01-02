// Download the saved RBD as a Python script or a RePyability JSON file, or the canvas as a picture.
import { useCallback, useEffect, useRef, useState } from "react";
import { downloadRbdJson, downloadRbdPython } from "../../../api.js";
import { diagramSvg, readCanvas } from "../../../diagramPicture.js";
import { savePicture } from "../../../faultTreePicture.js";
import { RBD_EVALUATE_AT_EVENT, RBD_PICTURE_EVENT } from "../../../rbdBuilderOps.js";

const painted = () => new Promise((resolve) => { requestAnimationFrame(() => requestAnimationFrame(resolve)); });

// ``wrapper``: the canvas's ref; ``toCanvas``: shows the Builder tab, which a picture is read from.
export default function useExport({ savedRbdId, setConnectHint, wrapper, name = "", about = "", toCanvas }) {
  // "Download as Python": the saved diagram as a standalone SurPyval +
  // RePyability script. Free for every viewer (samples and shared diagrams
  // too). Also triggered by a `reliafy:rbd-export` window event, e.g. from the
  // availability upgrade card.
  // "Download as RePyability JSON" (#174) sits beside it: the same diagram as
  // RePyability's to_json document, which Reliafy's Import also reads back.
  const [exporting, setExporting] = useState(null); // "python" | "json" while downloading
  const exportingRef = useRef(false);
  const evaluateAtRef = useRef(null); // the Calculator's "Running time"
  useEffect(() => {
    const onAt = (e) => { evaluateAtRef.current = e.detail ?? null; };
    window.addEventListener(RBD_EVALUATE_AT_EVENT, onAt);
    return () => window.removeEventListener(RBD_EVALUATE_AT_EVENT, onAt);
  }, []);
  const exportAs = useCallback(async (kind) => {
    const python = kind === "python";
    if (!savedRbdId) {
      setConnectHint(`Save the diagram first to download it as ${python ? "Python" : "RePyability JSON"}.`);
      return;
    }
    if (exportingRef.current) return;
    exportingRef.current = true;
    setExporting(kind);
    try {
      const file = await (python ? downloadRbdPython(savedRbdId, evaluateAtRef.current) : downloadRbdJson(savedRbdId));
      setConnectHint(`Downloaded ${file} (the last saved version).`);
    } catch (e) {
      setConnectHint(e.message || `Couldn't download the ${python ? "script" : "file"}.`);
    } finally {
      exportingRef.current = false;
      setExporting(null);
    }
  }, [savedRbdId, setConnectHint]);
  const exportPython = useCallback(() => exportAs("python"), [exportAs]);

  useEffect(() => {
    const onExport = () => exportPython();
    window.addEventListener("reliafy:rbd-export", onExport);
    return () => window.removeEventListener("reliafy:rbd-export", onExport);
  }, [exportPython]);

  // The canvas as it's drawn, unsaved changes too: nothing needs saving first.
  const exportPicture = useCallback(async (format) => {
    toCanvas();
    try {
      await painted();
      const { shapes, box } = readCanvas(wrapper.current?.querySelector(".react-flow"));
      const title = name || "Block diagram";
      const picture = diagramSvg(shapes, box, { title, sub: about });
      if (!picture) { setConnectHint("Nothing is drawn yet: add a block first."); return; }
      await savePicture(picture, title, format);
    } catch (e) {
      setConnectHint(e.message || "Couldn't make the picture.");
    }
  }, [wrapper, name, about, toCanvas, setConnectHint]);
  useEffect(() => {
    const onPicture = (e) => exportPicture(e.detail === "svg" ? "svg" : "png");
    window.addEventListener(RBD_PICTURE_EVENT, onPicture);
    return () => window.removeEventListener(RBD_PICTURE_EVENT, onPicture);
  }, [exportPicture]);

  return { exporting, exportAs, exportPicture };
}
