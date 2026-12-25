import { useEffect, useState } from "react";
import Plot from "./Plot.jsx";
import { ACCENT, REFERENCE } from "../plotTheme.js";
import { rbdProduction } from "../api.js";
import { formatChanceSig, formatCount, formatNumber } from "../format.js";
import { hasCapacity, pctNear1 } from "../rbdCapacity.js";
import ResultSummary, { ResultDetails } from "./ui/ResultSummary.jsx";
import { graphSignature } from "./RbdValidation.jsx";
import { unitAbbr } from "./rbdModelText.js";
import "./RbdProduction.css";
import ColumnTip from "./ui/ColumnTip.jsx";
import ScrollCue from "./ui/ScrollCue.jsx";
import Callout from "./ui/Callout.jsx";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";

// Production availability (#122), a section of the Calculator tab for a
// diagram whose blocks carry capacities: the share of the demand the system
// delivers — weighing a partial outage (one inverter of four down) by the
// output it costs — the output lost over a period, and the exact distribution
// of what the system can deliver. The figures are RePyability's; the demand,
// its unit and the period are saved with the diagram.
//
// ``t``: a non-repairable diagram's time to read the capacity at (else the
// diagram's period); a repairable diagram's window, used when it has no
// period of its own. ``onProduction(settings)`` updates the diagram's.

const LOST_SHOWN = 8; // blocks listed by the output lost to them

// A setting that commits on blur or Enter. A number with a unit is a QuantityInput; the unit's own
// words (type "text") a TextInput.
function DraftField({ label, value, onCommit, chars = 7, type = "number", unit = null, placeholder = "" }) {
  const [text, setText] = useState(value ?? "");
  useEffect(() => setText(value ?? ""), [value]);
  const commit = () => {
    if (String(text) !== String(value ?? "")) onCommit(text);
  };
  const onKeyDown = (e) => { if (e.key === "Enter") commit(); };
  return (
    <Field label={label}>
      {type === "text" ? (
        <TextInput value={text} placeholder={placeholder} style={{ width: `${chars + 4}ch` }}
                   onChange={(e) => setText(e.target.value)} onBlur={commit} onKeyDown={onKeyDown} />
      ) : (
        <QuantityInput min="0" chars={chars} value={text} placeholder={placeholder} unit={unit || null}
                       onChange={setText} onBlur={commit} onKeyDown={onKeyDown} />
      )}
    </Field>
  );
}

// ``onResult`` hears the server's figures, for the answer card (null while there are none).
export default function RbdProduction({ graph, t = null, onProduction = null, onResult = null }) {
  const show = hasCapacity(graph);
  const sig = show ? graphSignature(graph) + JSON.stringify(graph.production || {}) + String(t) : "";
  const [state, setState] = useState({ sig: null, result: null, error: null });

  useEffect(() => {
    if (!show) return undefined;
    let live = true;
    const timer = window.setTimeout(() => {
      rbdProduction(graph, t)
        .then((r) => live && setState({ sig, result: r.production, error: null }))
        .catch((e) => live && setState({ sig, result: null, error: e.message }));
    }, 250);
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [sig]); // eslint-disable-line react-hooks/exhaustive-deps
  const fresh = show && state.sig === sig ? state.result : null;
  useEffect(() => { onResult?.(fresh); }, [fresh]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!show) return null;
  const settings = graph.production || {};
  const repairable = !!graph.repairable;
  const update = (key, raw) => {
    const value = key === "unit" ? String(raw).trim() : raw === "" ? null : Number(raw);
    const next = { ...settings, [key]: value };
    for (const k of Object.keys(next)) if (next[k] == null || next[k] === "" || next[k] === 0) delete next[k];
    onProduction?.(Object.keys(next).length ? next : null);
  };
  const p = state.result;
  const loading = state.sig !== sig;
  const tu = unitAbbr(graph.unit) || (graph.unit || "").toLowerCase();
  return (
    <section className="rbd-production" aria-label="Production">
      <div className="rbd-production-head cluster items-end justify-between gap-3">
        <h3>Production</h3>
        <div className="rbd-production-fields">
          <DraftField label="Demand" value={settings.demand} unit={settings.unit} onCommit={(v) => update("demand", v)} placeholder="none" />
          <DraftField label="Unit" type="text" chars={4} value={settings.unit} placeholder="kW"
                      onCommit={(v) => update("unit", v)} />
          <DraftField
            label={repairable ? "Period" : "At time"} unit={tu}
            value={settings.period} placeholder={t != null ? formatNumber(t) : ""}
            onCommit={(v) => update("period", v)}
          />
        </div>
      </div>
      {state.error && !loading && <Callout tone="danger">{state.error}</Callout>}
      {p && (
        <div className={loading ? "rbd-production-body stale" : "rbd-production-body"}>
          <ProductionFigures p={p} unit={graph.unit} fallbackUnit={settings.unit} canSet />
        </div>
      )}
    </section>
  );
}

// The figures alone, from the server's result ``p``: the Calculator's, and a shared diagram's.
// ``canSet``: the reader can set a demand here (a viewer of a shared page can't).
export function ProductionFigures({ p, unit = "", fallbackUnit = "", canSet = false }) {
  const repairable = p.kind === "repairable";
  const cu = p.capacity_unit || fallbackUnit || "";
  const tu = unitAbbr(unit) || (unit || "").toLowerCase();
  // An output lost over time: a rate per hour over hours is an amount (150 m³/h for 2 h is 300 m³).
  const per = tu ? `/${tu}` : "";
  const lostUnit = per && cu.endsWith(per) ? cu.slice(0, -per.length) : `${cu}${tu ? `·${tu}` : ""}`;
  const energy = (v) => `${formatNumber(v)}${lostUnit ? ` ${lostUnit}` : ""}`;
  const amount = (v) => (v == null ? "—" : `${formatNumber(v)}${cu ? ` ${cu}` : ""}`);
  const span = p.period ? `${formatNumber(p.period.length)}${tu ? ` ${tu}` : ""}` : "";
  const share = p.production_availability ?? p.share_of_full;
  const prod = share != null && {
    label: repairable ? "Production availability, long run" : `Production availability at ${formatNumber(p.t)}${tu ? ` ${tu}` : ""}`,
    value: pctNear1(share),
    hint: p.demand != null ? `share of the ${amount(p.demand)} demand delivered` : `share of its ${amount(p.full_output)} full output delivered`,
  };
  const stats = repairable ? [
    prod,
    p.period?.lost != null && { label: `Output lost over ${span}`, value: energy(p.period.lost), hint: "from new" },
    p.meets_demand != null && { label: "Demand fully met", value: pctNear1(p.meets_demand), hint: "share of time" },
    { label: "Average output", value: amount(p.mean_capacity) },
    p.shortfall_rate != null && { label: "Average shortfall", value: amount(p.shortfall_rate) },
  ] : [
    prod,
    p.meets_demand != null && { label: "Demand fully met", value: pctNear1(p.meets_demand), hint: "probability" },
    { label: "Average output", value: amount(p.mean_capacity) },
    { label: "System working", value: pctNear1(p.availability) },
  ];
  const levels = (p.levels || []).filter((l) => l.capacity != null);
  const against = p.demand ?? p.full_output;
  const lost = (p.lost_by || []).filter((r) => r.gain > 0);
  return (
    <>
      <ResultSummary stats={stats}>
        {canSet && p.demand == null ? "Set a demand to count what it falls short of." : null}
      </ResultSummary>
      {lost.length > 1 && (
        <ScrollCue className="rbd-design-scroll rbd-production-levels">
          <table className="table table-numbers table-compact">
            <thead>
              <tr>
                <th>Output lost to</th>
                <th>
                  Share of all lost
                  <ColumnTip about="Share of all lost">
                    What more would be delivered in the long run if this block were never down, as a share of all the
                    output lost. Exact. Blocks down together each count the same output, so the shares can add to more than 100%.
                  </ColumnTip>
                </th>
                <th>On average</th>
              </tr>
            </thead>
            <tbody>
              {lost.slice(0, LOST_SHOWN).map((r) => (
                <tr key={r.id}><td>{r.label}</td><td>{formatChanceSig(r.share)}</td><td>{amount(r.gain * against)}</td></tr>
              ))}
            </tbody>
          </table>
          {lost.length > LOST_SHOWN && <p className="text-muted sm m-0">and {formatCount(lost.length - LOST_SHOWN)} more, each less.</p>}
        </ScrollCue>
      )}
      <ResultDetails summary="Capacity distribution and details">
        {levels.length > 1 && (
          <Plot
            download="Capacity distribution"
            data={[{
              type: "bar",
              x: levels.map((l) => l.capacity),
              y: levels.map((l) => l.probability),
              marker: { color: ACCENT },
              hovertemplate: `%{x:,.4~g}${cu ? ` ${cu}` : ""}: %{y:.4~%}<extra></extra>`,
            }]}
            layout={{
              height: 240,
              bargap: 0.35,
              xaxis: { title: { text: `What the system can deliver${cu ? ` (${cu})` : ""}` } },
              yaxis: { title: { text: repairable ? "Share of time" : "Probability" }, tickformat: ".0%", rangemode: "tozero" },
              shapes: p.demand != null ? [{
                type: "line", xref: "x", yref: "paper", x0: p.demand, x1: p.demand, y0: 0, y1: 1,
                line: { color: REFERENCE, width: 1.5, dash: "dash" },
              }] : [],
              annotations: p.demand != null ? [{
                x: p.demand, xref: "x", y: 1, yref: "paper", text: "Demand", showarrow: false,
                xanchor: "right", yanchor: "top", font: { size: 12 },
              }] : [],
              showlegend: false,
            }}
          />
        )}
        <ProductionDetails p={p} cu={cu} />
      </ResultDetails>
    </>
  );
}

function ProductionDetails({ p, cu }) {
  const rows = [
    p.production_availability != null && ["Production availability", pctNear1(p.production_availability)],
    ["Plain availability (any output)", pctNear1(p.availability)],
    p.period?.production_availability != null && ["Production availability over the period", pctNear1(p.period.production_availability)],
    p.period?.delivered != null && ["Delivered over the period", formatNumber(p.period.delivered)],
    p.kind === "repairable" && p.shortfall_rate != null && ["Average shortfall", `${formatNumber(p.shortfall_rate)}${cu ? ` ${cu}` : ""}`],
  ].filter(Boolean);
  return (
    <>
      <dl className="rs-dl">
        {rows.map(([k, v]) => (
          <div key={k}><dt>{k}</dt><dd>{v}</dd></div>
        ))}
      </dl>
      <ScrollCue className="rbd-design-scroll rbd-production-levels">
        <table className="table table-numbers">
          <thead>
            <tr><th>Delivers{cu ? ` (${cu})` : ""}</th><th>{p.kind === "repairable" ? "Share of time" : "Probability"}</th></tr>
          </thead>
          <tbody>
            {[...p.levels].reverse().map((l, i) => (
              <tr key={i}>
                <td>{l.capacity == null ? "No limit" : formatNumber(l.capacity)}</td>
                <td>{formatChanceSig(l.probability, { sig: 4 })}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollCue>
      <p className="rbd-details-p text-muted sm">
        Exact, from each block's capacity and availability: blocks in series pass the least of their capacities,
        blocks in parallel add up. The production availability is the expected share of the demand delivered;
        the plain availability counts any output as up.
      </p>
      {p.uncapped?.length > 0 && (
        <p className="rbd-details-p text-muted sm">Blocks with no capacity, which limit nothing: {p.uncapped.join(", ")}.</p>
      )}
      {(p.notes || []).length > 0 && (
        <ul className="rbd-details-notes text-muted sm">{p.notes.map((n) => <li key={n}>{n}</li>)}</ul>
      )}
    </>
  );
}
