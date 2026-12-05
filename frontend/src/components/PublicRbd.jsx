import { chipValue } from "../ccfModels.js";
import { useMemo, useRef, useState } from "react";
import {
  RbdCcfContext,
  RbdRepairableContext,
  RbdUnitContext,
} from "./RbdNodes.jsx";
import { AvailabilityView, Results, savedOn } from "./RbdCalculator.jsx";
import { RbdDiagramCanvas } from "./RbdDiagramView.jsx";
import { PYTHON_EXPORT_TIP, downloadPublicRbdPython } from "../api.js";
import useFullScreen from "./useFullScreen.js";
import FullScreenButton from "./FullScreenButton.jsx";
import { publicEvalTime } from "../rbdCalcText.js";

import Card from "./ui/Card.jsx";
// Read-only rendering of a publicly linked RBD: the diagram on a non-editable
// React Flow canvas (pan/zoom only, no drag/connect/select) using the builder's
// own node components (RbdDiagramView.jsx), followed by the analysis the server computed — the same
// results panels the builder's Calculator tab shows.

// "Download as Python" for a public RBD — free, no sign-in needed.
function DownloadPython({ token, unlock }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const onClick = async () => {
    setBusy(true);
    setError(null);
    try {
      await downloadPublicRbdPython(token, unlock);
    } catch (e) {
      setError(e.message || "Download failed.");
    } finally {
      setBusy(false);
    }
  };
  return (
    <span className="public-rbd-download">
      <button className="secondary sm" onClick={onClick} disabled={busy} title={PYTHON_EXPORT_TIP}>
        {busy ? "Preparing…" : "Download as Python"}
      </button>
      {error && <span className="public-rbd-download-err" role="alert">{error}</span>}
    </span>
  );
}

export default function PublicRbd({ a, token, unlock }) {
  const graph = a.graph || {};
  // The diagram alone, full screen, for a big one (read only, as here).
  const fullRef = useRef(null);
  const fullBtnRef = useRef(null);
  const { full, toggle } = useFullScreen(fullRef, { returnFocus: fullBtnRef });
  const unit = graph.unit || "";
  const repairable = !!graph.repairable;
  const analysis = a.analysis;

  // Component id -> common-cause beta, so grouped blocks show their CC badge.
  const ccfById = useMemo(() => {
    const out = {};
    for (const g of graph.ccf_groups || []) {
      for (const m of g.members || []) out[m] = chipValue(g);
    }
    return out;
  }, [graph.ccf_groups]);

  const nComponents = (graph.nodes || []).filter(
    (n) => n.type !== "input" && n.type !== "output"
  ).length;

  // Read R(t) off at the time the owner calculated the diagram at (``evaluated_at``), else at
  // the middle of the computed grid, as the builder prefills. Either way the figure says its time.
  const evalT = useMemo(() => publicEvalTime(a.evaluated_at, analysis?.time), [a.evaluated_at, analysis]);

  return (
    <RbdUnitContext.Provider value={unit}>
      <RbdRepairableContext.Provider value={repairable}>
        <RbdCcfContext.Provider value={ccfById}>
          <Card className="p-3">
            <div ref={fullRef} className={"public-rbd-canvas-wrap" + (full ? " is-full" : "")}>
              <div className="rbd-canvas public-rbd-canvas">
                <RbdDiagramCanvas graph={graph} full={full} />
              </div>
              <FullScreenButton ref={fullBtnRef} full={full} onClick={toggle} shortcut="" compact />
            </div>
            <div className="public-rbd-meta text-muted">
              <span>Time unit: <b>{unit || "unspecified"}</b></span>
              <span><b>{repairable ? "Repairable" : "Non-repairable"}</b> — {repairable ? "analysed for availability" : "analysed for reliability"}</span>
              <span><b>{nComponents}</b> block{nComponents === 1 ? "" : "s"}</span>
              {(graph.ccf_groups || []).length > 0 && (
                <span><b>{graph.ccf_groups.length}</b> common-cause group{graph.ccf_groups.length === 1 ? "" : "s"}</span>
              )}
              {token && <DownloadPython token={token} unlock={unlock} />}
            </div>
          </Card>

          {a.analysis_error && (
            <Card className="note mt-4">
              This diagram couldn't be analysed: {a.analysis_error}
            </Card>
          )}

          {!analysis && a.analysis_note && (
            <Card className="note mt-4">
              {a.analysis_note}
            </Card>
          )}

          {analysis && analysis.kind === "repairable" && (
            <Card className="mt-4">
              <h2>System availability</h2>
              {analysis.cached && (
                <p className="rbd-saved-note text-muted sm">{savedOn(analysis.computed_at)}</p>
              )}
              <AvailabilityView result={analysis} unit={unit} />
            </Card>
          )}

          {analysis && analysis.kind !== "repairable" && (
            <Card className="rbd-calc mt-4">
              <h2>System reliability</h2>
              <Results result={analysis} t={evalT} tMax={null} conditionalAge={analysis.conditional_age || 0}
                       bandAsked={!!analysis.band} bandReason="shared" graphNodes={graph.nodes} />
            </Card>
          )}
        </RbdCcfContext.Provider>
      </RbdRepairableContext.Provider>
    </RbdUnitContext.Provider>
  );
}
