// Download the saved RBD as a Python script or a RePyability JSON file.
import { useCallback, useEffect, useRef, useState } from "react";
import { downloadRbdJson, downloadRbdPython } from "../../../api.js";
import { RBD_EVALUATE_AT_EVENT } from "../../../rbdBuilderOps.js";

export default function useExport({ savedRbdId, setConnectHint }) {
  // "Download as Python": the saved diagram as a standalone SurPyval +
  // RePyability script. Free for every viewer (samples and shared diagrams
  // too). Also triggered by a `reliafy:rbd-export` window event, e.g. from the
  // availability upgrade card.
  // "Download as RePyability JSON" (#174) sits beside it: the same diagram as
  // RePyability's to_json document, which Reliafy's Import also reads back.
  const [exporting, setExporting] = useState(null); // "python" | "json" while downloading
  const exportingRef = useRef(false);
  const evaluateAtRef = useRef(null); // the Calculator's "Evaluate at t"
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

  return { exporting, exportAs };
}
