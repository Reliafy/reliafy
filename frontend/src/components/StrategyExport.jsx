import { useState } from "react";
import { downloadStrategyPython } from "../api.js";
import { csvFileName, downloadCsv } from "../csv.js";
import { pythonBody } from "../strategyExport.js";
import Button from "./ui/Button.jsx";
import Callout from "./ui/Callout.jsx";

const TIP = "A script that works this answer out with SurPyval and RePyability from the inputs above, and prints the numbers on this page";

// "Download as Python" for an optimal replacement or failure-finding answer (kind: "optimal-replacement" or
// "failure-finding"): a script for the inputs it was worked out from (strategy_export.py). Free, like the
// calculators. Signed-in pages only (the share page shows no inputs to run).
export function StrategyPythonButton({ kind, inputs }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const onClick = async () => {
    setBusy(true);
    setError(null);
    try {
      await downloadStrategyPython(kind, pythonBody(kind, inputs));
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <Button variant="secondary" onClick={onClick} disabled={busy || !inputs} title={TIP}>
        {busy ? "Preparing…" : "Download as Python"}
      </Button>
      {error && <Callout tone="danger">{error}</Callout>}
    </>
  );
}

// "Download CSV" for a result with no chart to carry the CSV button (the failure-finding answer).
export function CsvButton({ rows, name, what }) {
  return (
    <Button variant="secondary" onClick={() => downloadCsv(rows(), csvFileName(name, what))}
            title="Download CSV: the figures on this page">
      Download CSV
    </Button>
  );
}
