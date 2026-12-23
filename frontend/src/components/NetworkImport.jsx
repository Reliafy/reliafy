import { useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { downloadRbdTemplate, importRbdFile } from "../api.js";
import { RBDS_PATH } from "../navigation.js";
import Button from "./ui/Button.jsx";
import { InlineError } from "./ui/Callout.jsx";

// The other way to start a network, on its empty canvas: a list of its lines from a spreadsheet. Most
// planners have one, and drawing seven lines by hand is seven blocks and fourteen connections. The file
// opens in the Builder unsaved, as one imported on the RBDs page does.
export default function NetworkImport() {
  const navigate = useNavigate();
  const input = useRef(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null); // {text, page: true when the RBDs page can take it further}

  const onFile = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const { diagrams } = await importRbdFile(file);
      const ok = diagrams.filter((d) => d.graph);
      if (ok.length === 1) navigate("/systems/b", { state: { imported: ok[0] } });
      else setError(ok.length
        ? { text: `The file holds ${ok.length} diagrams.`, page: true }
        : { text: diagrams[0]?.error || "No diagram in this file could be imported." });
    } catch (err) {
      // Columns that don't match the template are matched by hand on the RBDs page.
      setError({ text: err.message, page: err.code === "excel_mapping" });
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <input ref={input} type="file" accept=".xlsx,.xlsm" hidden onChange={onFile} aria-label="A list of lines in Excel" />
      <Button variant="link" size="sm" disabled={busy} onClick={() => input.current?.click()}>
        {busy ? "Importing…" : "Import a list of lines from Excel"}
      </Button>
      {" (one row per line: Name, From, To and its life or failure rate) · "}
      <Button variant="link" size="sm" onClick={() => downloadRbdTemplate().catch((err) => setError({ text: err.message }))}>
        Download the template
      </Button>
      {error && (
        <InlineError>{error.text}{error.page && <> Import it from <Link to={RBDS_PATH}>the RBDs page</Link> to choose what to use.</>}</InlineError>
      )}
    </>
  );
}
