import { useEffect, useRef, useState } from "react";
import Panel from "./Panel.jsx";
import ModelPicker from "./ModelPicker.jsx";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import Field from "./ui/Field.jsx";
import { Select, TextInput } from "./ui/Controls.jsx";
import Button from "./ui/Button.jsx";
import IconButton from "./ui/IconButton.jsx";
import PercentField from "./PercentField.jsx";
import { CloseIcon } from "./icons.jsx";
import { downloadStressStrengthPython, stressStrength } from "../api.js";
import { latestOnly } from "../modelNext.js";
import {
  AGE_DISTRIBUTIONS, MAX_AGES, ageAnswerFacts, ageRequestBody, answerFacts, checkAges, checkLoads, checkTarget,
  paramNames, requestBody, startRows,
} from "../stressStrength.js";
import { paramLabel } from "../paramLabels.js";
import { formatNumber } from "../format.js";
import { unitInText } from "./unitText.js";
import { InlineError } from "./ui/Callout.jsx";
import Loading from "./ui/Loading.jsx";

// The Calculator's Stress-strength (a non-repairable model's side rail): the open model is the
// strength (or the stress), the user picks the other side as a saved model (or types it), and the
// card says the chance the strength beats the stress over that many loads, with its 90% one-sided
// bound. Exact or numerical, so Free. A compact inline Panel like the rail's other cards: inputs
// first, the figures as Panel.Facts under them (docs/design-system/components/panel.md).
//
// "Strength: Changes with age" (#1067): the strength's model at two ages or more (coupons pulled
// over the years), typed as a compact numbers table, one distribution for every age; the open model
// is the stress, or the strength at its age with the stress picked. The figures are the chance of
// failing at each age and the age at which it reaches a target. ``distribution`` and ``params`` are
// the open model's (the Calculator's), shown on its row when it is the strength.
export default function StressStrength({ modelId, unit = "", distribution = null, params = [] }) {
  const [role, setRole] = useState("strength");
  const [aging, setAging] = useState("fixed");
  const [other, setOther] = useState(null);
  const [loads, setLoads] = useState("1");
  const [ageDist, setAgeDist] = useState("normal");
  const [rows, setRows] = useState(() => startRows({ role: "strength", distribution }));
  const [target, setTarget] = useState("1");
  const [ageUnit, setAgeUnit] = useState("years");
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const seq = useRef(null);
  const nextKey = useRef(2);
  if (!seq.current) seq.current = latestOnly();

  const byAge = aging === "age";
  // The rows' distribution: the open model's when it is one of the ages, else the one picked.
  const rowDist = role === "strength" ? distribution : ageDist;
  const otherRole = role === "strength" ? "stress" : "strength";
  const loadsCheck = checkLoads(loads);
  const body = byAge
    ? ageRequestBody({ role, other, loads, rows, distribution: rowDist, target, ageUnit })
    : requestBody({ role, other, loads });
  const key = body ? JSON.stringify(body) : "";
  const agesCheck = byAge ? checkAges(rows, rowDist) : null;

  useEffect(() => {
    const current = seq.current();
    if (!key) {
      setResult(null);
      setError(null);
      setBusy(false);
      return undefined;
    }
    setBusy(true);
    // A short pause so typing a number of loads doesn't send a request per key.
    const timer = setTimeout(() => {
      stressStrength(modelId, JSON.parse(key))
        .then((r) => { if (current()) { setResult(r); setError(null); } })
        .catch((e) => { if (current()) { setResult(null); setError(e.message); } })
        .finally(() => { if (current()) setBusy(false); });
    }, 300);
    return () => clearTimeout(timer);
  }, [modelId, key]);

  const u = unit ? unitInText(unit) : "";
  const download = () => {
    if (body) downloadStressStrengthPython(modelId, body).catch((e) => setError(e.message));
  };
  const restart = (nextRole, dist) => {
    setRows(startRows({ role: nextRole, distribution: dist }));
    nextKey.current = 2;
  };
  const changeRole = (v) => {
    setRole(v);
    setResult(null);
    restart(v, v === "strength" ? distribution : ageDist);
  };
  const editRow = (k, patch) => setRows((rs) => rs.map((r) => (r.key === k ? { ...r, ...patch } : r)));
  const addRow = () => {
    const k = nextKey.current++;
    setRows((rs) => [...rs, { key: k, age: "", params: Object.fromEntries(paramNames(rowDist).map((n) => [n, ""])) }]);
  };
  const names = paramNames(rowDist);
  const own = Object.fromEntries((params || []).map((p) => [p.name, p.value]));
  const facts = result ? (result.mode === "over_age" ? ageAnswerFacts(result) : answerFacts(result)) : [];
  // What to fix in the table, once something past the first row has been typed.
  const typed = (r) => String(r.age).trim() !== "" || Object.values(r.params || {}).some((v) => String(v).trim() !== "");
  const shownAgeError = byAge && !agesCheck.ok && rows.slice(1).some(typed) ? agesCheck.message : null;

  return (
    <Panel mode="inline" compact className="calc-rail-panel ss-panel" title="Stress-strength">
      <div className="calc-eval-body">
        <p className="calc-note text-muted xs">
          The chance a part's strength beats the stress it sees. Both models must be in the same
          unit{u ? `: this one is in ${u}` : ""}.
        </p>
        <SegmentedControl
          label="This model is the"
          size="sm"
          fill
          value={role}
          onChange={changeRole}
          options={[
            { value: "strength", label: "Strength", title: "This model is how strong the part is" },
            { value: "stress", label: "Stress", title: "This model is the load the part sees" },
          ]}
        />
        <SegmentedControl
          label="Strength"
          size="sm"
          fill
          value={aging}
          onChange={(v) => { setAging(v); setResult(null); }}
          options={[
            { value: "fixed", label: "Fixed", title: "The strength doesn't change with age" },
            { value: "age", label: "Changes with age", title: "The strength's model at two ages or more" },
          ]}
        />
        {!(byAge && role === "stress") && (
          <ModelPicker
            label={otherRole === "stress" ? "Stress model" : "Strength model"}
            value={other}
            onChange={setOther}
            preferSaved
            autoPick={false}
            unit={unit}
          />
        )}
        {byAge && (
          <>
            {role === "stress" && (
              <Field label="Strength distribution" size="compact" help="One for every age, so each parameter runs on a straight line between them.">
                <Select size="compact" value={ageDist}
                        onChange={(e) => { setAgeDist(e.target.value); restart("stress", e.target.value); }}>
                  {AGE_DISTRIBUTIONS.map((d) => <option key={d.value} value={d.value}>{d.label}</option>)}
                </Select>
              </Field>
            )}
            <Field label="Age unit" size="compact">
              <TextInput size="compact" autoComplete="off" value={ageUnit} maxLength={24}
                         onChange={(e) => setAgeUnit(e.target.value)} />
            </Field>
            {names.length > 0 ? (
              <div className="table-scroll ss-ages">
                <table className="table table-numbers table-compact">
                  <thead>
                    <tr>
                      <th>Age{ageUnit.trim() ? <span className="th-unit">{ageUnit.trim()}</span> : null}</th>
                      {names.map((n) => <th key={n}>{paramLabel(rowDist, n, unit)}</th>)}
                      <th><span className="sr-only">Remove</span></th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r, i) => (
                      <tr key={r.key}>
                        <td>
                          <TextInput size="compact" inputMode="decimal" autoComplete="off" value={r.age}
                                     aria-label={`Age, row ${i + 1}`} onChange={(e) => editRow(r.key, { age: e.target.value })} />
                        </td>
                        {names.map((n) => (
                          <td key={n} className="num">
                            {r.thisModel
                              ? <span title="This model's fitted value">{formatNumber(own[n], { sig: 4 })}</span>
                              : <TextInput size="compact" inputMode="decimal" autoComplete="off" value={r.params?.[n] ?? ""}
                                           aria-label={`${paramLabel(rowDist, n, unit)}, row ${i + 1}`}
                                           onChange={(e) => editRow(r.key, { params: { ...r.params, [n]: e.target.value } })} />}
                          </td>
                        ))}
                        <td>
                          {r.thisModel
                            ? <span className="text-muted xs">This model</span>
                            : <IconButton size="sm" label={`Remove row ${i + 1}`} disabled={rows.length <= 2}
                                          onClick={() => setRows((rs) => rs.filter((x) => x.key !== r.key))}><CloseIcon /></IconButton>}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <InlineError>
                This model's distribution can't be typed by age. Set this model as the Stress, or keep the
                strength Fixed.
              </InlineError>
            )}
            {names.length > 0 && rows.length < MAX_AGES && (
              <Button variant="secondary" size="sm" onClick={addRow}>Add an age</Button>
            )}
            {shownAgeError && <InlineError>{shownAgeError}</InlineError>}
            <PercentField label="Find the age at a chance of failing of" size="compact" value={target}
                          onChange={setTarget} check={null} fractionCheck={false}
                          hint="1 for 1 in 100, at the loads in a row below." />
          </>
        )}
        <Field label="Loads in a row" error={loadsCheck.ok ? null : loadsCheck.message}
               help="1 for a single load. The strength stays the same; each load is drawn afresh.">
          <TextInput inputMode="numeric" autoComplete="off" value={loads} onChange={(e) => setLoads(e.target.value)} />
        </Field>
        {busy && !result && <Loading inline as="p" label="Calculating…" />}
        {error && <InlineError>{error}</InlineError>}
      </div>
      {result && !error && (
        <>
          <Panel.Facts label="Stress-strength figures" facts={facts} />
          <div className="calc-eval-body">
            {result.interpolation && <p className="calc-note text-muted xs">{result.interpolation}</p>}
            {result.bound_note && <p className="calc-note text-muted xs">{result.bound_note}</p>}
            {result.unit_note && <p className="calc-note text-muted xs">{result.unit_note}</p>}
            <Button variant="secondary" size="sm" onClick={download}>Download as Python</Button>
          </div>
        </>
      )}
    </Panel>
  );
}
