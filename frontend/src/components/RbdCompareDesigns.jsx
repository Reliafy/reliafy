import { useEffect, useState } from "react";
import Select from "./Select.jsx";
import ScrollCue from "./ui/ScrollCue.jsx";
import { analyzeRbd, getRbd, listRbds } from "../api.js";
import { formatReliability, timeInWords } from "../rbdCalcText.js";
import { bestOf, covariatesFor, designRow, unitClash } from "../rbdCompareDesigns.js";
import { unitInText } from "./unitText.js";
import { formatNumber } from "../format.js";
import Callout from "./ui/Callout.jsx";
import Reason from "./ui/Reason.jsx";
import ColumnTip from "./ui/ColumnTip.jsx";

// "Compare with other designs" on a non-repairable diagram's Calculator
// results: this diagram (as it is in the builder) beside up to four saved
// non-repairable diagrams — the reliability at the time asked about, MTTF and
// B-lives, each worked out exactly as the Calculator works it out. Free, like
// the Calculator: nothing is simulated. ``covariates`` ({nodeId: {name: value}}) are the
// Calculator's values for this diagram's covariate blocks, and ``covariatesText`` says them
// ("Pump A: flow 300 · …"); saved designs are worked out at their covariates' defaults.

const MAX_OTHERS = 4;

export default function RbdCompareDesigns({ graph, rbdId = null, t = null, anyTime = false, covariates = null, covariatesText = null }) {
  const [rbds, setRbds] = useState(null);
  const [pick, setPick] = useState("");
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

  const add = () => {
    const d = (rbds || []).find((x) => x.id === pick);
    if (!d || chosen.length >= MAX_OTHERS) return;
    setChosen((c) => [...c, { id: d.id, name: d.name }]);
    setPick("");
    setRows(null);
  };
  const remove = (id) => {
    setChosen((c) => c.filter((x) => x.id !== id));
    setRows(null);
  };

  const run = async () => {
    if (!hasT || !chosen.length) return;
    setBusy(true);
    setError(null);
    try {
      const analyse = (g, current = false) =>
        analyzeRbd(g, null, covariatesFor(current, covariates), null, { evaluateAt: time });
      const others = await Promise.all(chosen.map(async (c) => {
        const doc = await getRbd(c.id);
        return designRow(doc.name || c.name, await analyse(doc.graph || {}), { id: c.id, anyTime });
      }));
      const mine = designRow("This diagram", await analyse(graph, true), { id: "this", current: true, anyTime });
      setRows([mine, ...others]);
    } catch (err) {
      setRows(null);
      setError(err.message);
    }
    setBusy(false);
  };

  const unit = graph.unit || "";
  const u = unit ? ` (${unitInText(unit)})` : "";
  const best = rows ? bestOf(rows, "reliability") : null;

  return (
    <div className="rbd-compare">
      <div className="ds-section-h">Compare with other designs</div>
      <p className="text-muted m-0">
        Put this diagram beside other saved non-repairable designs: each one&rsquo;s reliability
        {anyTime ? "" : hasT ? ` over ${timeInWords(time, unit)}` : " at the Running time"}, MTTF and B-lives, worked out exactly.
      </p>
      <div className="rbd-compare-bar cluster">
        <Select
          value={pick}
          onChange={setPick}
          options={options}
          placeholder={rbds == null ? "Loading diagrams…" : options.length ? "Choose a saved design…" : "No other saved non-repairable diagrams"}
          disabled={!options.length || chosen.length >= MAX_OTHERS}
          title="Another saved non-repairable diagram to compare with this one"
        />
        <button type="button" className="secondary" onClick={add} disabled={!pick || chosen.length >= MAX_OTHERS}>
          Add
        </button>
        <button type="button" onClick={run} disabled={!chosen.length || !hasT || busy}>
          {busy ? "Comparing…" : "Compare"}
        </button>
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
          <ScrollCue className="rbd-avail-imp-scroll">
            <table className="table table-numbers">
              <thead>
                <tr>
                  <th>Design</th>
                  {anyTime ? <th>Reliability</th>
                    : <th>R({timeInWords(time, unit)}) <ColumnTip about="R">System reliability over the time asked about</ColumnTip></th>}
                  <th>MTTF{u}</th>
                  <th>B10{u}</th>
                  <th>B50{u}</th>
                  <th>Single points of failure <ColumnTip about="Single points of failure">Blocks whose one failure takes the system down. A block with copies (×n, standby) isn’t one</ColumnTip></th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id}>
                    <td className="rbd-compare-name">{r.name}</td>
                    <td>{r.needsTime ? <span className="text-muted">needs a running time</span>
                      : r.id === best ? <b>{formatReliability(r.reliability)}</b> : formatReliability(r.reliability)}</td>
                    <td>{formatNumber(r.mttf, { sig: 4 })}</td>
                    <td>{formatNumber(r.b10, { sig: 4 })}</td>
                    <td>{formatNumber(r.b50, { sig: 4 })}</td>
                    <td>{r.singlePoints}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ScrollCue>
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
