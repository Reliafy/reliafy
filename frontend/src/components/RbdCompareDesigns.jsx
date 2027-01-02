import { useEffect, useState } from "react";
import Select from "./Select.jsx";
import { analyzeRbd, getRbd, listRbds } from "../api.js";
import { timeInWords } from "../rbdCalcText.js";
import { covariatesFor, singlePoints, unitClash } from "../rbdCompareDesigns.js";
import { designOf, typedTarget } from "../reportDesigns.js";
import DesignsSideBySide from "./DesignsSideBySide.jsx";
import Callout from "./ui/Callout.jsx";
import Reason from "./ui/Reason.jsx";
import ColumnTip from "./ui/ColumnTip.jsx";

// "Compare with other designs" on a non-repairable diagram's Calculator
// results: this diagram (as it is in the builder) beside up to four saved
// non-repairable diagrams — the reliability at the time asked about, MTTF and
// B-lives, against the target typed on its Targets tab (``kept``, the diagram's
// tab_settings), the blocks that differ and the curves on one chart, each worked
// out exactly as the Calculator works it out. Free, like the Calculator: nothing
// is simulated. ``covariates`` ({nodeId: {name: value}}) are the
// Calculator's values for this diagram's covariate blocks, and ``covariatesText`` says them
// ("Pump A: flow 300 · …"); saved designs are worked out at their covariates' defaults.

const MAX_OTHERS = 4;

export default function RbdCompareDesigns({ graph, rbdId = null, t = null, anyTime = false, kept = null, covariates = null, covariatesText = null }) {
  const [rbds, setRbds] = useState(null);
  const [chosen, setChosen] = useState([]); // [{id, name}]
  const [rows, setRows] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    let live = true;
    listRbds()
      .then((r) => live && setRbds((r.rbds || []).filter((d) => !d.repairable && d.id !== rbdId)))
      .catch(() => live && setRbds([]));
    return () => { live = false; };
  }, [rbdId]);

  // A new time or diagram makes the shown comparison out of date.
  const graphKey = JSON.stringify(graph);
  const covKey = JSON.stringify(covariates || {});
  useEffect(() => { setRows(null); }, [t, graphKey, covKey]);

  // One-shot blocks alone: the same at any time, so the time the page works at isn't said.
  const time = anyTime ? 1 : Number(t);
  const hasT = Number.isFinite(time) && time > 0;
  const options = (rbds || [])
    .filter((d) => !chosen.some((c) => c.id === d.id))
    .map((d) => ({ value: d.id, label: d.name, hint: d.is_sample ? "sample" : undefined }));

  // Choosing one adds it: it took an Add as well, and a design chosen but not added was left out of the
  // comparison with nothing said.
  const add = (id) => {
    const d = (rbds || []).find((x) => x.id === id);
    if (!d || chosen.length >= MAX_OTHERS) return;
    const next = [...chosen, { id: d.id, name: d.name }];
    setChosen(next);
    run(next);
  };
  const remove = (id) => {
    const next = chosen.filter((x) => x.id !== id);
    setChosen(next);
    if (rows) run(next);
  };

  const run = async (others = chosen) => {
    setRows(null);
    if (!hasT || !others.length) return;
    setBusy(true);
    setError(null);
    try {
      const analyse = (g, current = false) =>
        analyzeRbd(g, null, covariatesFor(current, covariates), null, { evaluateAt: time });
      // Asked with no running time (every block here is one-shot), a design with lives has no reliability
      // to show: it says it needs a time.
      const design = (name, g, result, i) => {
        const d = designOf({ graph: g, analysis: result, evaluated_at: anyTime ? null : time }, name, i);
        if (d && anyTime && !result.any_time) d.figures = [{ key: "answer", label: "Reliability", value: "needs a running time" }, ...d.figures];
        return d && { ...d, singlePoints: singlePoints(result.structure) };
      };
      const found = await Promise.all([
        analyse(graph, true).then((r) => design("This diagram", graph, r, 0)),
        ...others.map(async (c, i) => {
          const doc = await getRbd(c.id);
          return design(doc.name || c.name, doc.graph, await analyse(doc.graph || {}), i + 1);
        }),
      ]);
      setRows(found.filter(Boolean));
    } catch (err) {
      setRows(null);
      setError(err.message);
    }
    setBusy(false);
  };

  const unit = graph.unit || "";

  return (
    <div className="rbd-compare">
      <div className="ds-section-h">Compare with other designs</div>
      <p className="text-muted m-0">
        Put this diagram beside other saved non-repairable designs: each one&rsquo;s reliability
        {anyTime ? "" : hasT ? ` over ${timeInWords(time, unit)}` : " at the Running time"}, MTTF and B-lives, worked out exactly,
        and the blocks that differ.
      </p>
      <div className="rbd-compare-bar cluster">
        <Select
          value=""
          onChange={add}
          options={options}
          placeholder={rbds == null ? "Loading diagrams…" : options.length ? "Choose a saved design…" : "No other saved non-repairable diagrams"}
          disabled={!options.length || chosen.length >= MAX_OTHERS || busy || !hasT}
          title="Another saved non-repairable diagram to compare with this one"
        />
        {chosen.length > 0 && !rows && (
          <button type="button" onClick={() => run()} disabled={!hasT || busy}>
            {busy ? "Comparing…" : "Compare"}
          </button>
        )}
        {!hasT && <Reason>Type a Running time first</Reason>}
      </div>
      {chosen.length > 0 && (
        <ul className="rbd-compare-chosen">
          {chosen.map((c) => (
            <li key={c.id}>
              <span>{c.name}</span>
              <button type="button" className="ghost sm" onClick={() => remove(c.id)} title="Remove" aria-label={`Remove ${c.name}`}>×</button>
            </li>
          ))}
        </ul>
      )}
      {!hasT && <p className="text-muted m-0">Type a Running time to compare at it.</p>}
      {error && <Callout tone="danger">{error}</Callout>}
      {rows && (
        <div className="stack">
          {unitClash(rows) && (
            <p className="text-muted warn m-0">
              These diagrams use different time units, so their figures aren&rsquo;t on the same scale.
            </p>
          )}
          <DesignsSideBySide
            designs={rows}
            target={anyTime ? null : typedTarget(kept, time)}
            extra={[{ key: "single", label: <>Single points of failure <ColumnTip about="Single points of failure">Blocks whose one failure takes the system down. A block with copies (×n, standby) isn’t one</ColumnTip></>,
              cells: rows.map((r) => ({ value: r.singlePoints })) }]}
            download="This diagram beside other designs"
          />
          <p className="text-muted m-0">
            Point values from each diagram&rsquo;s exact analysis (no confidence band). This diagram is as it is
            in the builder, saved or not.
          </p>
          {covariatesText && (
            <p className="text-muted m-0">
              Covariates for this diagram: {covariatesText}. Saved designs: each covariate at its default.
            </p>
          )}
        </div>
      )}
    </div>
  );
}
