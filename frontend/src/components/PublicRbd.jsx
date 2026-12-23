import { chipValue } from "../ccfModels.js";
import { useMemo, useRef } from "react";
import {
  RbdCcfContext,
  RbdRepairableContext,
  RbdSafetyContext,
  RbdUnitContext,
} from "./RbdNodes.jsx";
import { AvailabilityView, Results, savedOn } from "./RbdCalculator.jsx";
import { RbdDiagramCanvas } from "./RbdDiagramView.jsx";
import NetworkAnswer from "./NetworkAnswer.jsx";
import { ProductionFigures } from "./RbdProduction.jsx";
import { isNetwork, terminalOptions } from "../rbdMission.js";
import useFullScreen from "./useFullScreen.js";
import FullScreenButton from "./FullScreenButton.jsx";
import { bandDefault, publicEvalTime, timeWasChosen } from "../rbdCalcText.js";
import { NOT_BLOCKS } from "../rbdGraph.js";
import { blockList } from "../rbdBlocks.js";
import ScrollCue from "./ui/ScrollCue.jsx";

import Card from "./ui/Card.jsx";
// Read-only rendering of a publicly linked RBD: the diagram on a non-editable
// React Flow canvas (pan/zoom only, no drag/connect/select) using the builder's
// own node components (RbdDiagramView.jsx), followed by the analysis the server computed — the same
// results panels the builder's Calculator tab shows.

// Where each block's figures came from, as typed on it: it was only on the block's tip, which a phone and
// paper don't show.
function BlockSources({ graph }) {
  const blocks = blockList(graph);
  if (!blocks.some((b) => b.source)) return null;
  return (
    <Card className="mt-4">
      <h2>Where the figures came from</h2>
      <ScrollCue className="table-scroll">
        <table className="table">
          <thead><tr><th>Block</th><th>{graph.repairable ? "Life and repair" : "Life"}</th><th>Source</th></tr></thead>
          <tbody>
            {blocks.map((b) => (
              <tr key={b.id}><th scope="row">{b.name}</th><td>{b.life}</td><td>{b.source || "—"}</td></tr>
            ))}
          </tbody>
        </table>
      </ScrollCue>
    </Card>
  );
}

export default function PublicRbd({ a }) {
  const graph = a.graph || {};
  // The diagram alone, full screen, for a big one (read only, as here).
  const fullRef = useRef(null);
  const fullBtnRef = useRef(null);
  const { full, toggle } = useFullScreen(fullRef, { returnFocus: fullBtnRef });
  const unit = graph.unit || "";
  const repairable = !!graph.repairable;
  const analysis = a.analysis;
  const network = isNetwork(graph);

  // Component id -> common-cause beta, so grouped blocks show their CC badge.
  const ccfById = useMemo(() => {
    const out = {};
    for (const g of graph.ccf_groups || []) {
      for (const m of g.members || []) out[m] = chipValue(g);
    }
    return out;
  }, [graph.ccf_groups]);

  const nComponents = (graph.nodes || []).filter((n) => !NOT_BLOCKS.has(n.type)).length;

  // Read R(t) off at the time the owner calculated the diagram at (``evaluated_at``), else at
  // the middle of the computed grid, as the builder prefills. Either way the figure says its time, and
  // one nobody chose comes after the lives.
  const evalT = useMemo(() => publicEvalTime(a.evaluated_at, analysis?.time), [a.evaluated_at, analysis]);

  return (
    <RbdUnitContext.Provider value={unit}>
      <RbdRepairableContext.Provider value={repairable}>
      <RbdSafetyContext.Provider value={repairable && !!graph.safety_function}>
        <RbdCcfContext.Provider value={ccfById}>
          <Card className="p-3">
            <div ref={fullRef} className={"public-rbd-canvas-wrap" + (full ? " is-full" : "")}>
              <div className="rbd-canvas public-rbd-canvas">
                <RbdDiagramCanvas graph={graph} full={full} fitted />
              </div>
              <FullScreenButton ref={fullBtnRef} full={full} onClick={toggle} shortcut="" compact />
            </div>
            <div className="public-rbd-meta text-muted">
              <span>Time unit: <b>{unit || "unspecified"}</b></span>
              {network ? <span><b>Network</b>: its connections work both ways</span>
                : <span><b>{repairable ? "Repairable" : "Non-repairable"}</b> — {repairable ? "analysed for availability" : "analysed for reliability"}</span>}
              <span><b>{nComponents}</b> block{nComponents === 1 ? "" : "s"}</span>
              {(graph.ccf_groups || []).length > 0 && (
                <span><b>{graph.ccf_groups.length}</b> common-cause group{graph.ccf_groups.length === 1 ? "" : "s"}</span>
              )}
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
              <AvailabilityView result={analysis} unit={unit} drawn={graph} output={analysis.production || null}
                                production={analysis.production && (
                                  <section className="rbd-production" aria-label="Production">
                                    <h3 className="m-0">Production</h3>
                                    <ProductionFigures p={analysis.production} unit={unit} />
                                  </section>
                                )} />
            </Card>
          )}

          {analysis && analysis.kind === "network" && (
            <Card className="rbd-calc rbd-network mt-4">
              <h2>Do its points stay connected?</h2>
              <NetworkAnswer result={analysis} unit={unit} name={a.name}
                             labels={new Map(terminalOptions(graph.nodes, graph.edges).map((o) => [o.value, o.label]))} />
            </Card>
          )}

          {analysis && analysis.kind !== "repairable" && analysis.kind !== "network" && (
            <Card className="rbd-calc mt-4">
              <h2>System reliability</h2>
              <Results result={analysis} t={evalT} tMax={null} conditionalAge={analysis.conditional_age || 0}
                       bandAsked={!!analysis.band} timeChosen={timeWasChosen(a.evaluated_at)} graphNodes={graph.nodes}
                       bandReason={bandDefault(graph.nodes).reason === "hand" ? "shared-hand" : "shared"} />
            </Card>
          )}
          <BlockSources graph={graph} />
        </RbdCcfContext.Provider>
      </RbdSafetyContext.Provider>
      </RbdRepairableContext.Provider>
    </RbdUnitContext.Provider>
  );
}
