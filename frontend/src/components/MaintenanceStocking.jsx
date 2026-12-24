// A position class's spares stock levels (#31), on its failure forecast: how many
// of each part to hold for a service level over its lead time, when to reorder,
// the chance today's stock runs out, the plan by period and its CSV, and each
// part's own settings (lead time, service level, repairable with a turnaround).
import { CardHeader } from "./ui/Card.jsx";
import { useState } from "react";
import { Field } from "./MaintenanceParts.jsx";
import { useViewOnly } from "./MaintenanceDoor.jsx";
import { PartStockingModal } from "./PartForms.jsx";
import SparesWhatIf from "./SparesWhatIf.jsx";
import { csvFileName } from "../csv.js";
import { formatNumber } from "../format.js";
import { money, periodLabels } from "../maintenanceForecast.js";
import { SERVICE_LEVELS, levelText, overText, riskText, saveText, stockingCsv, windowText } from "../sparesPlan.js";
import { orderLines, splitText } from "../sparesYear.js";
import { Select } from "./ui/Controls.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import Fold from "./ui/Fold.jsx";
import Callout from "./ui/Callout.jsx";
import ResultSummary from "./ui/ResultSummary.jsx";

// The chosen part's figures as labelled tiles (the table row's numbers, for the part the
// what-if and the plan by period are about): never the server's sentence.
function stockTiles(s) {
  const st = s.stocking;
  return [
    { label: st.repairable ? "Pool" : "Hold", value: formatNumber(st.hold),
      hint: `${levelText(st.service_level)} service level · ${windowText(st)}` },
    !st.repairable && { label: "Reorder at",
      value: st.reorder_at == null ? "—"
        : !st.review_days && st.hold > 0 && st.reorder_at >= st.hold ? "one for one" : formatNumber(st.reorder_at) },
    s.usable_on_hand != null && { label: `Runs out with ${formatNumber(s.usable_on_hand)}`, value: riskText(st.risk_at_stock),
                                  hint: `over ${windowText(st)}` },
  ].filter(Boolean);
}
const fileName = (name) => csvFileName(name || "Spares", "stocking plan");

// The class forecast's stock levels: a table of the parts, a what-if, the plan
// by period for one part, and the CSV of the whole plan.
export function ClassStocking({ data, name, serviceLevel, reviewDays, onOptions, onChanged }) {
  const viewOnly = useViewOnly();
  const [editing, setEditing] = useState(null);
  const [review, setReview] = useState(reviewDays || "");
  const rows = (data.spares || []).filter((s) => s.stocking);
  const [pick, setPick] = useState(null);
  const chosen = rows.find((s) => s.part.id === pick) || rows[0];
  const meta = data.stocking || {};
  const labels = chosen ? periodLabels(chosen.stocking.per_period, data.period) : [];
  const commitReview = () => {
    if (String(review) !== String(reviewDays || "")) onOptions({ reviewDays: review });
  };
  if (!data.spares?.length) return null;
  return (
    <div data-testid="spares-stocking">
      <CardHeader level={3} className="maint-section" title="Stock to hold" />
      <div className="maint-row" style={{ marginTop: 0, flexWrap: "wrap", gap: "0.5rem", alignItems: "flex-end" }}>
        <Field label="Service level" size="compact">
          <Select value={serviceLevel || ""} onChange={(e) => onOptions({ serviceLevel: e.target.value })}>
            <option value="">Each part’s own (default 95%)</option>
            {SERVICE_LEVELS.map((l) => <option key={l} value={l}>{levelText(l)} for every part</option>)}
          </Select>
        </Field>
        <Field label="Stock checked every" size="compact">
          <QuantityInput label="Stock checked every" min="0" value={review} placeholder="0" chars={4} suffix="days"
                         onChange={setReview} onBlur={commitReview} onKeyDown={(e) => { if (e.key === "Enter") commitReview(); }} />
        </Field>
      </div>
      {meta.error ? <Callout tone="danger">{meta.error}</Callout> : (
        <div className="maint-scroll"><table className="table">
          <thead><tr><th>Part</th><th>Hold</th><th>Reorder at</th><th>Usable now</th><th>Chance it runs out</th><th>Order</th><th>Covers</th><th /></tr></thead>
          <tbody>
            {rows.map((s) => {
              const st = s.stocking;
              return (
                <tr key={s.part.id} title={st.summary}>
                  <td>{s.part.part_number} {s.part.name}
                    {s.planned_expected > 0 && <div className="text-muted sm">{splitText({ mean: s.expected, failures: s.failures_expected, planned: s.planned_expected })} over the forecast</div>}</td>
                  <td><b>{formatNumber(st.hold)}</b>
                    {st.hold_cost != null && <span className="text-muted sm"> ({money(st.hold_cost)})</span>}</td>
                  <td>{st.reorder_at == null ? <span className="text-muted sm">repair each</span>
                    : !st.review_days && st.hold > 0 && st.reorder_at >= st.hold ? <span className="text-muted sm">one for one</span> : formatNumber(st.reorder_at)}</td>
                  <td>{formatNumber(s.usable_on_hand)}
                    {st.below_reorder && <span className="maint-overdue"> {st.repairable ? "short" : "reorder now"}</span>}</td>
                  <td className={st.risk_at_stock > 1 - st.service_level + 1e-9 ? "maint-overdue" : undefined}>
                    {riskText(st.risk_at_stock)}</td>
                  <td>{orderLines(st).length ? orderLines(st).map((l, i) => <div key={`${i}-${l}`}>{l}</div>) : <span className="text-muted sm">—</span>}</td>
                  <td className="text-muted sm">{windowText(st)} at {levelText(st.service_level)}</td>
                  <td><button disabled={!!viewOnly} className="secondary sm" onClick={() => setEditing(s)}
                              aria-label={`Stock levels for ${s.part.part_number}`}>Set</button></td>
                </tr>
              );
            })}
          </tbody>
        </table></div>
      )}
      {chosen && (
        <>
          {rows.length > 1 && (
            <p className="maint-row text-muted gap-1-5">
              <label htmlFor="stock-part">Part</label>
              <Select id="stock-part" value={chosen.part.id} onChange={(e) => setPick(e.target.value)}>
                {rows.map((s) => <option key={s.part.id} value={s.part.id}>{s.part.part_number} {s.part.name}</option>)}
              </Select>
            </p>
          )}
          <div data-testid="spares-summary">
            <ResultSummary stats={stockTiles(chosen)} />
          </div>
          <SparesWhatIf curve={chosen.stocking.risk_curve} unit={chosen.unit} initial={chosen.stocking.hold}
                  over={overText(chosen.stocking.repairable, chosen.stocking.review_days)} idPrefix="class" />
          <Fold title={`Stock to hold by ${data.period} (${chosen.part.part_number})`}>
            <div className="maint-scroll"><table className="table">
              <thead><tr><th>{data.period[0].toUpperCase() + data.period.slice(1)} starting</th><th>Expected use that {data.period}</th><th>Hold</th><th>Reorder at</th></tr></thead>
              <tbody>
                {chosen.stocking.per_period.map((p, i) => (
                  <tr key={p.start}>
                    <td>{labels[i]}</td>
                    <td className="text-muted sm">≈ {formatNumber(chosen.per_period[i]?.mean ?? 0, { sig: 2 })}</td>
                    <td>{formatNumber(p.hold)}</td>
                    <td>{p.reorder_at == null ? "—" : formatNumber(p.reorder_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>
          </Fold>
        </>
      )}
      <div className="maint-row" style={{ flexWrap: "wrap", gap: "0.5rem" }}>
        <button className="secondary" onClick={() => saveText(stockingCsv(data.spares, { positionClass: data.position_class || name, period: data.period }),
          fileName(data.position_class || name))}>Export stocking plan (CSV)</button>
      </div>
      {meta.note && <p className="text-muted">{meta.note}</p>}
      {editing && <PartStockingModal part={{ ...editing.part, ...(editing.stocking?.part_settings || {}) }} onClose={() => setEditing(null)}
                                     onDone={() => { setEditing(null); onChanged(); }} />}
    </div>
  );
}
