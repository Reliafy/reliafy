import { useEffect, useState } from "react";
import Select from "./Select.jsx";
import { getRecurrentProjection, runRecurrentProjection } from "../api.js";
import { unitInText } from "./unitText.js";
import ResultSummary, { ResultDetails } from "./ui/ResultSummary.jsx";
import { ScrollCard, TablePanel } from "./model/ModelLayouts.jsx";
import Panel from "./Panel.jsx";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import { TextInput } from "./ui/Controls.jsx";
import Loading from "./ui/Loading.jsx";
import { formatNumber, formatPlain } from "../format.js";
import Callout, { InlineError } from "./ui/Callout.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import ColumnTip from "./ui/ColumnTip.jsx";

const fmt = (v, d = 4) =>
  v == null || !Number.isFinite(v)
    ? "—"
    : Math.abs(v) >= 1e-6 || v === 0
    ? formatPlain(v, { sig: d })
    : formatNumber(v, { sig: 3 });

const KIND_OPTIONS = [
  { value: "A", label: "A — not fixed" },
  { value: "BD", label: "BD — fixed after the test" },
  { value: "BC", label: "BC — fixed during the test" },
];

// Rows of the mode table from the data's modes and any saved settings.
function initialRows(modes, settings, defaultFef) {
  const fef = settings?.fef || {};
  const bc = new Set(settings?.bc || []);
  return (modes || [])
    .filter((m) => m.label != null)
    .map((m) => ({
      label: m.label,
      failures: m.failures,
      first: m.first,
      kind: m.label in fef ? "BD" : bc.has(m.label) ? "BC" : "A",
      fef: m.label in fef ? String(fef[m.label]) : String(defaultFef),
    }));
}

// Reliability growth projection (AMSAA-Crow, MIL-HDBK-189C §6.2; #232): the
// MTBF a test-analyse-and-fix programme reaches once the fixes found in the
// test are put in. Each failure mode is A (not fixed), BD (fixed after the
// test, with a fix-effectiveness factor) or BC (fixed during it). Exact and
// quick; saved with the model when the viewer can edit it. Laid out for the
// model frame's Plan ahead tab: the inputs and the modes on the left (the
// table scrolls inside its card), the answer on the right.
export default function RecurrentProjection({ modelId, unit: rawUnit }) {
  const unit = rawUnit ? String(rawUnit).toLowerCase() : rawUnit;
  const [view, setView] = useState(null);
  const [modeColumn, setModeColumn] = useState("");
  const [rows, setRows] = useState([]);
  const [testEnd, setTestEnd] = useState("");
  const [result, setResult] = useState(null);
  const [saved, setSaved] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const u = unit ? ` ${unit}` : "";
  const ut = unit ? unitInText(unit) : "";
  const perUnit = unit ? ` per ${String(unit).replace(/s$/i, "").toLowerCase()}` : " per unit time";

  const load = (column) => {
    setError(null);
    getRecurrentProjection(modelId, column)
      .then((v) => {
        setView(v);
        setModeColumn(v.mode_column || "");
        const sameColumn = !column || column === v.settings?.mode_column;
        setRows(initialRows(v.modes, sameColumn ? v.settings : null, v.default_fef ?? 0.7));
        if (!column) {
          setResult(v.result || null);
          setTestEnd(v.settings?.test_end != null ? String(v.settings.test_end) : "");
        }
      })
      .catch((e) => setError(e.message));
  };
  useEffect(() => { load(null); }, [modelId]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!view) {
    return error ? <Callout tone="danger">{error}</Callout> : <Loading />;
  }

  const setRow = (idx, key, value) => setRows((rs) => rs.map((r, i) => (i === idx ? { ...r, [key]: value } : r)));
  const bdRows = rows.filter((r) => r.kind === "BD");
  const badFef = bdRows.some((r) => !(Number(r.fef) >= 0 && Number(r.fef) <= 1) || r.fef === "");
  const unlabelled = (view.modes || []).find((m) => m.label == null);

  const run = async () => {
    setLoading(true);
    setError(null);
    try {
      const fef = Object.fromEntries(bdRows.map((r) => [r.label, Number(r.fef)]));
      const bc = rows.filter((r) => r.kind === "BC").map((r) => r.label);
      const out = await runRecurrentProjection(modelId, {
        fef, bc, testEnd: testEnd === "" ? null : Number(testEnd), modeColumn,
      });
      setResult(out.result);
      setSaved(out.saved);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const modeRows = Object.fromEntries((result?.modes || []).map((m) => [m.label, m]));

  const table = rows.length > 0 && (
    <ScrollCard title="Failure modes" sub="mark how each is fixed" className="gp-card">
      <table className="table">
        <thead>
          <tr>
            <th>Mode</th>
            <th className="num">Failures</th>
            <th className="num">First{unit ? ` (${String(unit).toLowerCase()})` : ""}</th>
            <th>Fix</th>
            <th className="num">FEF <ColumnTip about="FEF">Fix-effectiveness factor: the share of a BD mode's failures the fix removes</ColumnTip></th>
            {result && <th className="num">Intensity</th>}
            {result && <th className="num">After fix</th>}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, idx) => {
            const m = modeRows[r.label];
            return (
              <tr key={r.label}>
                <td className="gp-mode">{r.label}</td>
                <td className="num">{r.failures}</td>
                <td className="num">{fmt(r.first)}</td>
                <td className="gp-kind">
                  <Select className="sel-embedded" value={r.kind} options={KIND_OPTIONS} ariaLabel={`How ${r.label} is fixed`}
                          onChange={(v) => setRow(idx, "kind", v)} />
                </td>
                <td className="num">
                  <TextInput size="compact" className="gp-fef" type="number" inputMode="decimal" min="0" max="1" step="0.05"
                             aria-label={`Fix effectiveness for ${r.label}`}
                             value={r.kind === "BD" ? r.fef : ""} disabled={r.kind !== "BD"}
                             placeholder={r.kind === "BD" ? "0.7" : "—"}
                             onChange={(e) => setRow(idx, "fef", e.target.value)} />
                </td>
                {result && <td className="num">{m ? fmt(m.intensity, 3) : "—"}</td>}
                {result && (
                  <td className="num" title={m?.kind === "BC" ? "Fixed during the test: already in the demonstrated intensity" : undefined}>
                    {m?.kind === "BD" ? fmt(m.projected, 3) : m?.kind === "A" ? fmt(m.intensity, 3) : "—"}
                  </td>
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
    </ScrollCard>
  );

  return (
    <TablePanel
      className="rec-plan-panel growth-projection"
      main={
        <>
          <Panel mode="inline" compact className="mf-flex-none rec-plan-form" title="Reliability growth projection"
                 sub="AMSAA-Crow, MIL-HDBK-189C">
            <p className="text-muted sm mf-pad">
              The MTBF once the fixes found in the test are in. Mark each failure mode A (not fixed), BD (fixed after
              the test) or BC (fixed during it).
            </p>
            {view.available && (
              <div className="strategy-costs rec-plan-inputs">
                <Field size="compact" label="Failure-mode column">
                  <Select
                    value={modeColumn}
                    onChange={(v) => { setModeColumn(v); setResult(null); load(v); }}
                    placeholder="Choose a column…"
                    options={(view.columns || []).map((c) => ({ value: c, label: c }))}
                  />
                </Field>
                <Field size="compact" label="End of test, T" title="Every system is counted from 0 to the same time T. Blank: each system's own end of record when they all match, else the earliest one. Systems whose record stops before T are left out; failures after it too.">
                  <QuantityInput min="0" value={testEnd} placeholder="from the data" chars={12} suffix={unit || null}
                                 onChange={setTestEnd} />
                </Field>
                <button onClick={run} disabled={loading || !rows.length || badFef || !!unlabelled}>
                  {loading ? "Projecting…" : "Project MTBF"}
                </button>
              </div>
            )}
            {!view.available && <p className="text-muted sm mf-pad">{view.reason}</p>}
            {view.available && view.reason && <p className="text-muted sm mf-pad">{view.reason}</p>}
            {unlabelled && (
              <InlineError warning role={null} className="mf-pad">
                {unlabelled.failures} failure{unlabelled.failures === 1 ? " has" : "s have"} no mode: every failure
                needs one to project growth.
              </InlineError>
            )}
            {(badFef || saved != null) && (
              <p className="text-muted sm mf-pad" role="status">
                {badFef ? "Each fix-effectiveness factor is from 0 to 1. " : ""}
                {saved === true ? "Saved with the model." : saved === false ? "Not saved: you can view this model but not edit it." : ""}
              </p>
            )}
          </Panel>
          {table}
        </>
      }
      side={
        <>
          {error && <Callout tone="danger">{error}</Callout>}
          {result ? (
            <>
              <ResultSummary
                tone={result.basis_note || view.basis_note ? "caveat" : "neutral"}
                sentence={
                  <>
                    With these fixes in, MTBF reaches about <b>{fmt(result.projected?.mtbf)}{ut && ` ${ut}`}</b>.
                  </>
                }
                stats={[
                  {
                    label: `Average over the test${u && ` (${unit})`}`,
                    value: fmt(result.demonstrated?.mtbf),
                    hint: "Test time ÷ failures",
                  },
                  { label: `Projected MTBF${u && ` (${unit})`}`, value: fmt(result.projected?.mtbf) },
                  { label: `Growth potential${u && ` (${unit})`}`, value: fmt(result.growth_potential?.mtbf) },
                ]}
              >
                {[result.basis_note || view.basis_note, result.common_end?.text].filter(Boolean).join(" ") || null}
              </ResultSummary>
              <ResultDetails>
                <p className="text-muted sm mt-1 mb-0">
                  {result.systems} system{result.systems === 1 ? "" : "s"} to T = {fmt(result.T)}{u && ` ${ut}`}:{" "}
                  {result.failures?.A ?? 0} A, {result.failures?.BC ?? 0} BC and {result.failures?.BD ?? 0} BD
                  failures ({result.n_bd_modes} BD mode{result.n_bd_modes === 1 ? "" : "s"}, mean FEF{" "}
                  {fmt(result.mean_fef, 3)}). New BD modes were still appearing at h(T) ={" "}
                  {fmt(result.new_mode_intensity, 3)}{perUnit}; the projection allows for the ones not seen yet,
                  which these fixes don’t reach.
                </p>
                <p className="text-muted sm mt-1 mb-0">
                  Projected intensity {fmt(result.projected?.intensity, 3)} = {fmt(result.components?.unfixed, 3)} not
                  fixed (A{result.failures?.BC ? " and BC" : ""}) + {fmt(result.components?.bd_residual, 3)} left by the
                  BD fixes + {fmt(result.components?.unseen_bd, 3)} from BD modes not yet seen.
                  {result.demonstrated_basis === "crow_amsaa"
                    ? " With BC modes the demonstrated intensity is the Crow-AMSAA fit’s at T (Crow’s extended model)."
                    : ""}
                </p>
              </ResultDetails>
            </>
          ) : view.available ? (
            <EmptyState className="rec-plan-before" body={<>Mark how each failure mode is fixed, then press <b>Project MTBF</b> to see the MTBF the fixes reach.</>} />
          ) : null}
        </>
      }
    />
  );
}
