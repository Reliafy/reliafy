import { useEffect, useRef, useState } from "react";
import CounterCheck from "./CounterCheck.jsx";
import Modal from "./Modal.jsx";
import Button from "./ui/Button.jsx";
import "./IntervalCalculator.css";
import Field from "./ui/Field.jsx";
import InputGroup from "./ui/InputGroup.jsx";
import { Select, TextInput } from "./ui/Controls.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import { percentReadAs } from "../percent.js";
import { saveErrorText } from "../confirm.js";
import {
  getFailureModeIntervalInputs, getModel, getTaskMeasurement, listModels, modelAtRate, optimalReplacement, rcmFailureFindingInterval, rcmOnConditionInterval,
} from "../api.js";
import { savedModelRef, twoClockAt } from "../modelNext.js";
import { modeAnswers } from "../decisionCheck.js";
import { formatCost } from "../money.js";
import { tabPlace } from "../explorerTabs.js";
import {
  ANALYSIS_KIND, TASK_COST_FIELD, TIME_UNITS, analysisName, taskCostWords, answerUnitWords, calculatorFor, foundPct, currentOf, isUseUnit, leftToActLabel, meterUnit, money, num, pct, pfStartUnit, pfUnits, rationale, roundDown, roundedWords, taskUnit, withUnit,
} from "../rcmIntervals.js";
import { notesPf } from "../intervalBasis.js";
import { calculationReplaces, goesSaid } from "../evidenceGone.js";
import { roundSig } from "../format.js";
import { wholeYear } from "../strategyTools.js";
import Loading from "./ui/Loading.jsx";
import Fold from "./ui/Fold.jsx";
import Card from "./ui/Card.jsx";
// "Calculate…" on an RCM task card (RcmModeTasks): how often to do the task, worked out
// by the calculator its kind calls for (Derryn, 9 Nov 2026: "the RCM calculation functions
// in the RePyability package"):
//
//   on condition     the P-F calculator (RePyability's optimal_on_condition_interval)
//   failure finding  the test interval (optimal_failure_finding_interval, failure_finding)
//   fixed interval   the Strategy replacement calculator (optimal age replacement)
//
// One or two plain sentences say what it works out before any number; the inputs start
// from the failure mode's evidence and its position's failures where there are some (each
// says where it came from; "assumed" where the dialog chose it) and can all be changed.
// "Use N unit" hands the rounded interval, the rationale paragraph and the analysis to save
// to `onUse` ({value, unit, line, analysis: {kind, name, inputs}}), which writes them.
//
//   r      the failure mode's row        task   the task (its interval and unit now)
//   kind   the task's outcome            onUse  async; a refusal shows here

const blank = (v) => v === "" || v == null;
const n = (v) => (blank(v) ? null : Number(v));

// `inline` (Derryn, 23 Nov 2026: "the saved result shouldn't be a separate page, it should just be
// the calculation"): the same calculator drawn in place in a task's panel ("Interval based on"),
// no dialog; started from a saved calculation (its inputs), it works the answer out at once.
export default function IntervalCalculator({ r, task, kind, onClose, onUse, inline = false }) {
  const calc = calculatorFor(kind);
  const [form, setForm] = useState(() => startForm(calc.key, task));
  const [from, setFrom] = useState({}); // where a prefilled value came from, by field
  const [models, setModels] = useState(null);
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(null);
  // On a safety or environmental failure the task must make the risk tolerable whatever it
  // costs: the cost inputs wait behind "Show costs" (Derryn, 9 Nov 2026).
  const safety = ["safety", "environmental"].includes(modeAnswers(r.ref).consequence);
  const [showCosts, setShowCosts] = useState(!safety);
  // The costs are optional, so they wait folded; open once one is filled in, or asked for (null: neither yet).
  const [costsOpen, setCostsOpen] = useState(null);
  const [why, setWhy] = useState(false);
  // The task's own meter's unit when it's done by use ("flight hours" on a task every 25 hours of
  // its Flight hours counter): a P-F interval in it is answered in it, with no costs needed.
  const [meter, setMeter] = useState(null);
  const [meterRead, setMeterRead] = useState(calc.key !== "pf" || !task?.id);
  const unitChosen = useRef(false); // the user's choice, or a saved calculation's, beats the meter's
  const alive = useRef(true);
  useEffect(() => () => { alive.current = false; }, []);
  // The answer goes above what it was worked out from: brought into view when it comes.
  const answer = useRef(null);
  useEffect(() => { if (result) answer.current?.scrollIntoView({ block: "nearest" }); }, [result]);
  // Inline, from a saved calculation: work it out once its inputs are in.
  const runSaved = useRef(false);
  const set = (k) => (e) => {
    const v = e.target.value;
    if (k === "pf_unit") unitChosen.current = true;
    setForm((f) => ({ ...f, [k]: v }));
    setResult(null);
  };

  useEffect(() => {
    let on = true;
    getFailureModeIntervalInputs(r.ref.id, task?.id).then((got) => { if (on) prefill(got); }, () => {});
    if (calc.key === "pf" && task?.id) {
      getTaskMeasurement(task.id).then((view) => {
        const u = meterUnit(view);
        if (!on) return;
        setMeterRead(true);
        if (!u) return;
        setMeter(u);
        // A task by its hours counter starts in that counter's unit, unless a unit is already chosen.
        if (!unitChosen.current && taskUnit(task.unit) === "hours") setForm((f) => (f.pf_unit === "hours" ? { ...f, pf_unit: u } : f));
      }, () => { if (on) setMeterRead(true); });
    }
    if (calc.key !== "pf") {
      listModels().then((out) => {
        if (on) setModels((out.models || []).filter((m) => m.kind === "distribution"));
      }, () => { if (on) setModels([]); });
    }
    return () => { on = false; };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  function prefill(got) {
    const said = {};
    setForm((f) => {
      const next = { ...f };
      // The task's own cost each time comes first (its Maintenance tab's figure): never asked again.
      const costField = TASK_COST_FIELD[calc.key];
      if (task?.id && costField) {
        if (got.task_cost?.amount != null && blank(f[costField])) next[costField] = String(got.task_cost.amount);
        said[costField] = taskCostWords(got.task_cost, (v) => formatCost(v, undefined, { sig: 4 }));
      }
      const rate = got.onset_rate;
      if (rate?.rate && blank(f.onset_rate)) {
        next.onset_rate = String(roundSig(Number(rate.rate), 3));
        said.onset_rate = `From ${rate.text}.`;
      }
      if (calc.key === "ff") {
        if (got.device?.distribution_id) {
          next.device = "model";
          next.model = got.device;
          said.device = `From ${got.device.name ? `“${got.device.name}”` : "the linked model"}.`;
        } else if (rate?.rate && blank(f.failure_rate)) {
          next.failure_rate = String(roundSig(Number(rate.rate), 3));
          said.failure_rate = `From ${rate.text}.`;
        }
      }
      if (calc.key === "fixed" && got.life_model?.distribution_id) {
        next.model = got.life_model;
        said.model = got.life_model.source === "position"
          ? `From the position's model, “${got.life_model.name}” (${tabPlace("models")}).`
          : `From the decision's evidence, “${got.life_model.name}”.`;
        if (got.costs?.planned_cost != null && blank(f.planned_cost)) next.planned_cost = String(got.costs.planned_cost);
        if (got.costs?.unplanned_cost != null && blank(f.unplanned_cost)) next.unplanned_cost = String(got.costs.unplanned_cost);
      }
      if (calc.key === "pf" && got.pf) said.pf_interval = got.pf.text;
      // Nothing typed and no unit of the task's own: days when the life here is in days.
      if (calc.key === "pf" && !unitChosen.current && !task?.unit && blank(f.pf_interval)
        && taskUnit(got.life_model?.unit) === "days") next.pf_unit = "days";
      const prev = got.previous?.inputs;
      if (prev && got.previous.kind === ANALYSIS_KIND[calc.key]) {
        for (const [k, v] of Object.entries(prev)) if (k in next && blank(next[k]) && !blank(v)) next[k] = String(v);
        // The saved calculation's own unit and chance of finding, not the starting ones.
        if (calc.key === "pf" && prev.pf_unit) { next.pf_unit = prev.pf_unit; unitChosen.current = true; }
        if (calc.key === "pf" && !blank(prev.detection_probability)) next.detection_probability = String(Number(prev.detection_probability) * 100);
        if (inline) runSaved.current = true;
      }
      const noted = calc.key === "pf" && !prev && blank(f.pf_interval) ? notesPf(got.notes) : null;
      if (noted) {
        Object.assign(next, noted, { act_time: blank(f.act_time) ? noted.act_time : f.act_time });
        unitChosen.current = true;
        said.pf_interval = "From the failure mode's notes.";
      }
      return next;
    });
    setFrom(said);
  }

  // A saved model chosen from the list: read in full (its parameters), then `then(model)`.
  const pick = (id, then) => {
    if (!id || id === "__given") return;
    setResult(null);
    getModel(id).then(async (m) => {
      let ref = savedModelRef({ ...m, id });
      // Two clocks: the life at the fleet's typical usage rate, as a plain distribution.
      if (m.kind === "two_clock") ref = twoClockAt(ref, await modelAtRate(id, { rate: ref.usage_rate }));
      if (alive.current) then(modelOf(ref));
    },
      (e) => { if (alive.current) setFailed(saveErrorText(e, { offline: navigator.onLine === false })); });
  };

  // What the calculator is sent, from the form (null for a blank).
  const body = () => {
    if (calc.key === "pf") {
      return {
        pf_interval: n(form.pf_interval), pf_unit: form.pf_unit, act_time: n(form.act_time),
        ...(priced() && !isUseUnit(form.pf_unit) ? {
          onset_rate: n(form.onset_rate), inspection_cost: n(form.inspection_cost), found_cost: n(form.found_cost),
          failure_cost: n(form.failure_cost),
        } : {}),
        detection_probability: blank(form.detection_probability) ? 1 : n(form.detection_probability) / 100,
        ...currentOf(task, form.pf_unit, meter),
      };
    }
    if (calc.key === "ff") {
      const device = form.device === "model" && form.model
        ? { distribution_id: form.model.distribution_id, params: form.model.params, model_unit: form.model.unit || null, extras: form.model.extras || null }
        : { failure_rate: n(form.failure_rate) };
      return {
        ...device, target_unavailability: blank(form.target) ? null : n(form.target) / 100,
        ...(showCosts ? {
          test_cost: n(form.test_cost) ?? 0, repair_cost: n(form.repair_cost) ?? 0, demand_rate: n(form.demand_rate),
          consequence_cost: n(form.consequence_cost) ?? 0,
        } : {}),
        ...(task?.interval && TIME_UNITS.includes(taskUnit(task.unit)) ? { current_interval: task.interval, current_unit: taskUnit(task.unit) } : {}),
      };
    }
    return { model: form.model, planned_cost: n(form.planned_cost), unplanned_cost: n(form.unplanned_cost) };
  };

  // Costs (shown, all three and the failures a year, in calendar time): they add the cheapest
  // interval and never change the P-F one, so a cost alone (the task's own, filled in) or a P-F
  // interval by use never stops the answer; the result says what the cheapest interval still needs.
  const priced = () => showCosts && !isUseUnit(form.pf_unit)
    && [form.inspection_cost, form.found_cost, form.failure_cost, form.onset_rate].every((v) => !blank(v));
  const costsLeftOut = () => {
    if (calc.key !== "pf" || !showCosts || isUseUnit(form.pf_unit) || priced()) return null;
    const typed = [form.found_cost, form.failure_cost, form.onset_rate].some((v) => !blank(v));
    if (!typed) return null;
    return "Costs left out: the cheapest interval needs the cost of a check, the cost when found, the cost of a failure and the failures a year.";
  };
  const missing = () => {
    if (calc.key === "pf") {
      if (blank(form.pf_interval)) return "Enter the P-F interval: how long from the first sign to the failure.";
      return null;
    }
    if (calc.key === "ff") {
      if (form.device !== "model" && blank(form.failure_rate)) return "Enter the device's failure rate, a year.";
      if (blank(form.target) && (!showCosts || blank(form.test_cost) || blank(form.demand_rate) || blank(form.consequence_cost))) {
        return "Give a target unavailability, or the test cost, the demand rate and the cost of a demand on a failed device.";
      }
      return null;
    }
    if (!form.model) return "Choose the non-repairable model of the part's life.";
    if (blank(form.planned_cost) || blank(form.unplanned_cost)) return "Enter the planned and unplanned costs.";
    return null;
  };

  const work = async () => {
    const why = missing();
    if (why) { setFailed(why); return; }
    setBusy(true);
    setFailed(null);
    try {
      const b = body();
      let out;
      // The failure mode's position: running hours meet the calendar at its duty (else 24 h a day).
      const where = r?.ref?.id ? { failure_mode_id: r.ref.id } : {};
      if (calc.key === "pf") out = await rcmOnConditionInterval({ ...b, ...where });
      else if (calc.key === "ff") out = await rcmFailureFindingInterval({ ...b, ...where });
      else {
        const m = b.model;
        out = await optimalReplacement(m.distribution_id, m.params, b.planned_cost, b.unplanned_cost, m.unit, m.extras);
      }
      if (alive.current) setResult({ out, sent: b, leftOut: costsLeftOut() });
    } catch (e) {
      if (alive.current) setFailed(saveErrorText(e, { offline: navigator.onLine === false }));
    } finally {
      if (alive.current) setBusy(false);
    }
  };

  useEffect(() => {
    // Its meter read first, so the task's interval now is compared in the right unit.
    if (!runSaved.current || busy || result || !meterRead) return;
    runSaved.current = false;
    if (!missing()) work();
  }, [form, meterRead]); // eslint-disable-line react-hooks/exhaustive-deps

  const use = useOf(calc.key, result);
  const cheapest = result?.out?.cost_optimal?.recommended && !sameUse(result.out.cost_optimal.recommended, use)
    ? { ...result.out.cost_optimal.recommended, cheapest: true } : null;
  const apply = async (chosen = use) => {
    if (!chosen || busy) return;
    const use = chosen;
    setBusy(true);
    setFailed(null);
    const sent = result.sent;
    const inputs = calc.key === "fixed"
      ? { distribution_id: sent.model.distribution_id, params: sent.model.params, planned_cost: sent.planned_cost,
          unplanned_cost: sent.unplanned_cost, unit: sent.model.unit || null, extras: sent.model.extras || null }
      : { ...Object.fromEntries(Object.entries(sent).filter(([, v]) => v !== null)), unit: use.unit,
          // The duty it was worked out at, so the saved analysis gives the same answer.
          ...(result.out.clock ? { hours_per_day: result.out.clock.hours_per_day, clock: result.out.clock } : {}) };
    const line = rationale(calc.key, { ...sent, target_assumed: form.targetAssumed && Number(form.target) === 1,
      model_name: sent.model?.name }, result.out, use);
    try {
      await onUse({ ...use, line, analysis: { kind: ANALYSIS_KIND[calc.key], name: analysisName(r.ref.text, calc.key), inputs } });
    } catch (e) {
      if (alive.current) { setBusy(false); setFailed(saveErrorText(e, { offline: navigator.onLine === false })); }
    }
  };

  // What the decision's evidence is now, when using this answer takes it off (a decision holds one).
  const replaces = use ? goesSaid(calculationReplaces(r.ref.decision, task?.id, analysisName(r.ref.text, calc.key))) : "";
  const useIt = (
    <Button onClick={() => apply()} disabled={!use || busy} aria-busy={busy || undefined}
            reason={!use && !busy ? "Calculate it first." : undefined}>
      {use ? `Use ${withUnit(use.value, use.unit)}` : "Use"}
    </Button>
  );
  const useCheapest = cheapest && (
    <Button variant="secondary" onClick={() => apply(cheapest)} disabled={busy}>
      Use the cheapest, {withUnit(cheapest.value, cheapest.unit)}
    </Button>
  );
  const cancel = <Button variant="secondary" onClick={onClose} disabled={busy}>Cancel</Button>;
  // What's set in the costs' fold, said while it's folded.
  const costsSet = COST_FIELDS[calc.key]?.filter(([k]) => !blank(form[k])).map(([k, words]) => words(form[k])).join(", ") || "";
  const costs = (children) => (showCosts ? (
    <Fold title="Costs, for the cheapest interval too" summary={costsSet} open={costsOpen ?? (safety || !!costsSet || (calc.key === "ff" && blank(form.target)))}
          onToggle={setCostsOpen}>
      <div className="ivc-fields">{children}</div>
    </Fold>
  ) : <CostsHidden onShow={() => { setShowCosts(true); setCostsOpen(true); setResult(null); }} />);
  const what = inline ? "ivc-what text-muted sm" : "ivc-what text-muted";
  const content = (
    <>
      <p className={what}>
        {LEAD[calc.key]}{" "}
        <button type="button" className="link ivc-why" aria-expanded={why} onClick={() => setWhy((o) => !o)}>{why ? "Less" : "Why?"}</button>
      </p>
      {why && <p className={`${what} ivc-whytext`}>{WHAT[calc.key]}</p>}
      {result && (
        <div ref={answer}>
          <Result k={calc.key} out={result.out} task={task} use={use} leftOut={result.leftOut} meter={meter}
                  acts={inline && (use || cheapest) ? <>{use && useIt}{useCheapest}</> : null} />
          {replaces && <p className="field-help mt-2" role="note">{replaces}</p>}
          {use && <CounterCheck positionId={task?.position_id || r.ref.position_id} unit={use.unit} taskId={task?.id} className="mt-2" />}
        </div>
      )}
      <form className="stack" onSubmit={(e) => { e.preventDefault(); work(); }}>
        {calc.key === "pf" && (
          <>
            <div className="ivc-fields">
              <Field label="P-F interval" help={from.pf_interval || "First sign to failure."} as="fieldset">
                <InputGroup label="P-F interval">
                  <TextInput type="number" inputMode="decimal" min="0" step="any" value={form.pf_interval} onChange={set("pf_interval")} aria-label="P-F interval" placeholder="e.g. 10" />
                  <Select value={form.pf_unit} onChange={set("pf_unit")} aria-label="P-F interval unit">
                    {pfUnits(task, form.pf_unit, meter).map((u) => <option key={u} value={u}>{u}{isUseUnit(u) ? " (use)" : ""}</option>)}
                  </Select>
                </InputGroup>
              </Field>
              <Field label="Time needed to act" optional as="fieldset"
                     help={`Warning found to fix done, in ${form.pf_unit}.`}>
                <TextInput type="number" inputMode="decimal" min="0" step="any" value={form.act_time} onChange={set("act_time")} aria-label="Time needed to act" placeholder="0" />
              </Field>
              <Field label="Chance a check finds the warning" help={Number(form.detection_probability) === 100 ? "Assumed: every check finds it." : percentReadAs(form.detection_probability)}>
                <QuantityInput label="Chance a check finds the warning" suffix="%" chars={5} min="1" max="100" value={form.detection_probability}
                               onChange={(v) => set("detection_probability")({ target: { value: v } })} />
              </Field>
            </div>
            {!isUseUnit(form.pf_unit) && costs(
              <>
                <Field label="Failures a year, if nothing is done" optional help={from.onset_rate || "E.g. 0.5: once in two years."}>
                  <TextInput type="number" inputMode="decimal" min="0" step="any" value={form.onset_rate} onChange={set("onset_rate")} placeholder="e.g. 0.5" />
                </Field>
                <Field label="Cost of a check ($)" optional help={from.inspection_cost || null}><TextInput type="number" inputMode="decimal" min="0" step="any" value={form.inspection_cost} onChange={set("inspection_cost")} placeholder="e.g. 20" /></Field>
                <Field label="Cost when found ($)" optional help="The planned fix."><TextInput type="number" inputMode="decimal" min="0" step="any" value={form.found_cost} onChange={set("found_cost")} placeholder="e.g. 200" /></Field>
                <Field label="Cost of a failure ($)" optional help="Unplanned, all in."><TextInput type="number" inputMode="decimal" min="0" step="any" value={form.failure_cost} onChange={set("failure_cost")} placeholder="e.g. 2000" /></Field>
              </>,
            )}
          </>
        )}
        {calc.key === "ff" && (
          <>
            <div className="ivc-fields">
              {form.device === "model" && form.model ? (
                <Field label="The device's life" help={from.device || null}>
                  <p className="ivc-model">
                    {form.model.name || "Linked model"} ({form.model.unit || "no unit"}) ·{" "}
                    <button type="button" className="link" onClick={() => { setForm((f) => ({ ...f, device: "rate" })); setResult(null); }}>Type a failure rate instead</button>
                  </p>
                </Field>
              ) : (
                <Field label="The device's failure rate (failures a year)" help={from.failure_rate || "E.g. 0.1: one in ten years."}>
                  <TextInput type="number" inputMode="decimal" min="0" step="any" value={form.failure_rate} onChange={set("failure_rate")} placeholder="e.g. 0.1" />
                </Field>
              )}
              {form.device !== "model" && models?.length > 0 && (
                <Field label="Or a model of its life" optional>
                  <Select value="" onChange={(e) => pick(e.target.value, (model) => {
                    setForm((f) => ({ ...f, device: "model", model })); setFrom((s) => ({ ...s, device: null }));
                  })}>
                    <option value="">Choose a non-repairable model…</option>
                    {models.map((m) => <option key={m.id} value={m.id}>{m.name}{m.unit ? ` (${m.unit})` : ""}</option>)}
                  </Select>
                </Field>
              )}
              <Field label="Target unavailability (%)" optional
                     help={form.targetAssumed && Number(form.target) === 1
                       ? "Assumed: 1%, common for safety. Clear it for the cheapest."
                       : percentReadAs(form.target) || "Most it may be failed when needed. Blank: cheapest."}>
                <QuantityInput label="Target unavailability" suffix="%" chars={5} min="0" max="100" value={form.target}
                               onChange={(v) => { setForm((f) => ({ ...f, target: v, targetAssumed: false })); setResult(null); }} />
              </Field>
            </div>
            {costs(
              <>
                <Field label="Cost of a test ($)" optional help={from.test_cost || null}><TextInput type="number" inputMode="decimal" min="0" step="any" value={form.test_cost} onChange={set("test_cost")} /></Field>
                <Field label="Cost of a repair ($)" optional><TextInput type="number" inputMode="decimal" min="0" step="any" value={form.repair_cost} onChange={set("repair_cost")} /></Field>
                <Field label="Demands a year" optional help="How often it's needed."><TextInput type="number" inputMode="decimal" min="0" step="any" value={form.demand_rate} onChange={set("demand_rate")} /></Field>
                <Field label="Cost of a demand on a failed device ($)" optional><TextInput type="number" inputMode="decimal" min="0" step="any" value={form.consequence_cost} onChange={set("consequence_cost")} /></Field>
              </>,
            )}
          </>
        )}
        {calc.key === "fixed" && (
          <>
            <Field label="The part's life" help={from.model || (form.model ? null : "A non-repairable model of its failures.")}>
              {models === null && !form.model ? <Loading inline as="p" label="Reading your models…" /> : (
                <Select value={form.model?.model_id || (form.model ? "__given" : "")}
                        onChange={(e) => pick(e.target.value, (model) => setForm((f) => ({ ...f, model })))}>
                  {!form.model && <option value="">Choose a non-repairable model…</option>}
                  {form.model && !form.model.model_id && <option value="__given">{form.model.name || "From the evidence"}</option>}
                  {(models || []).map((m) => <option key={m.id} value={m.id}>{m.name}{m.unit ? ` (${m.unit})` : ""}</option>)}
                </Select>
              )}
            </Field>
            <div className="ivc-fields">
              <Field label="Planned replacement ($)" help={from.planned_cost || null}><TextInput type="number" inputMode="decimal" min="0" step="any" value={form.planned_cost} onChange={set("planned_cost")} placeholder="e.g. 150" /></Field>
              <Field label="Replacement after a failure ($)"><TextInput type="number" inputMode="decimal" min="0" step="any" value={form.unplanned_cost} onChange={set("unplanned_cost")} placeholder="e.g. 400" /></Field>
            </div>
          </>
        )}
        <div className="cluster">
          {/* Before an answer, working it out is the thing to do; after one, using it is. */}
          <button type="submit" className={result || !inline ? "secondary" : undefined} disabled={busy}>{busy && !result ? "Calculating…" : result ? "Calculate again" : "Calculate"}</button>
          {inline && cancel}
          {answerUnitWords(calc.key, form) && <span className="text-muted sm">{answerUnitWords(calc.key, form)}</span>}
        </div>
      </form>
      {failed && <p className="field-error" role="alert">{failed}</p>}
    </>
  );
  if (inline) return <div className="ivc-inline" role="group" aria-label={calc.title}>{content}</div>;
  return (
    <Modal title={calc.title} onClose={onClose} locked={busy} className="ivc-dialog" footer={<>{cancel}{useCheapest}{useIt}</>}>
      {content}
    </Modal>
  );
}

// What it works out: one sentence, then the why behind "Why?" (Derryn, 23 Nov 2026: "too long").
const LEAD = {
  pf: "Check at least every half P-F interval to catch the warning in time.",
  ff: "Test often enough that it's rarely failed when it's needed.",
  fixed: "Replace at the age that costs least over time, if that beats running to failure.",
};
const WHAT = {
  pf: "A failure often gives a warning first: a noise, a leak, a rise in temperature. The time from that first sign to the failure is the P-F interval. "
    + "Checking at least every half P-F interval finds the warning with time to act; that's all this needs.",
  ff: "A protective device (a trip, a relief valve, a standby pump) can fail without anyone knowing; only a test shows it. "
    + "This finds the longest time between tests that keeps the chance it's failed when needed within your target, or else the cheapest.",
  fixed: "Replacing a wearing part on a schedule costs less than waiting for it to fail only when failures cost more than planned replacements. "
    + "This finds the replacement age with the lowest cost over time, against running it to failure.",
};

function startForm(key, task) {
  if (key === "pf") {
    return { pf_interval: "", pf_unit: pfStartUnit(task), act_time: "", onset_rate: "", inspection_cost: "", found_cost: "", failure_cost: "", detection_probability: "100" };
  }
  if (key === "ff") {
    return { device: "rate", model: null, failure_rate: "", target: "1", targetAssumed: true, test_cost: "", repair_cost: "", demand_rate: "", consequence_cost: "" };
  }
  return { model: null, planned_cost: "", unplanned_cost: "" };
}

function modelOf(ref) {
  return { model_id: ref.modelId, name: ref.name, distribution_id: ref.distribution_id, params: ref.params, extras: ref.extras || null, unit: ref.unit || "" };
}

// "an hour", "a day": a cost rate per one of the unit.
const perOne = (unit) => {
  const one = String(unit || "").replace(/s$/, "") || "unit";
  return `${/^(hour|h$)/i.test(one) ? "an" : "a"} ${one}`;
};

// The interval "Use" writes: the calculator's rounded one, or (fixed) the optimal age rounded down in the model's unit.
const sameUse = (a, b) => !!a && !!b && Number(a.value) === Number(b.value) && a.unit === b.unit;

// In place of the costs on a safety or environmental failure: why they don't decide the task, and the way to them.
function CostsHidden({ onShow }) {
  return (
    <p className="ivc-costs text-muted sm">
      A safety or environmental failure: the task must make the risk tolerable whatever it costs.{" "}
      <button type="button" className="link" onClick={onShow}>Show costs</button>
    </p>
  );
}

// The costs' fields, each with the words the fold says it in while it's folded.
const COST_FIELDS = {
  pf: [["onset_rate", (v) => `${v} failures a year`], ["inspection_cost", (v) => `${money(v)} a check`],
    ["found_cost", (v) => `${money(v)} when found`], ["failure_cost", (v) => `${money(v)} a failure`]],
  ff: [["test_cost", (v) => `${money(v)} a test`], ["repair_cost", (v) => `${money(v)} a repair`],
    ["demand_rate", (v) => `${v} demands a year`], ["consequence_cost", (v) => `${money(v)} a demand on a failed device`]],
};

function useOf(key, result) {
  if (!result) return null;
  const out = result.out;
  if (key === "fixed") {
    if (!out.beneficial || out.optimal_time == null) return null;
    const value = roundDown(out.optimal_time);
    const unit = taskUnit(out.unit) || "hours";
    return value ? { value, unit } : null;
  }
  return out.recommended ? { value: out.recommended.value, unit: out.recommended.unit } : null;
}

// The answer and its figures; `acts`: Use, beside them (in a dialog it is in the footer).
function Result({ k, out, task, use, leftOut = null, meter = null, acts = null }) {
  // The answer's line, with Use at its end (under it where there's no room).
  const head = (node) => (acts ? <div className="cluster items-start justify-between gap-3 mb-2">{node}<div className="cluster">{acts}</div></div> : node);
  const yours = task?.interval ? withUnit(task.interval, task.unit) : null;
  if (k === "pf") {
    const at = out.at_recommended;
    const c = out.cost_optimal;
    const priced = out.run_to_failure_cost_rate != null;
    // How many warnings a check finds in time, at the recommended interval and at the task's now
    // (the figures the run-sheet quotes: 99.99% at 25 FH, 99.4% at 50 FH for a check finding 90%).
    const partial = Number(out.detection_probability) < 1;
    const now = out.current ? withUnit(out.current.value, out.current.unit || (meter && taskUnit(task?.unit) === "hours" ? meter : task?.unit)) : yours;
    return (
      <Card size="inner" pad="sm" className="ivc-result" role="status">
        {head(<p className="ivc-answer">{out.summary}</p>)}
        <dl className="ivc-facts">
          <dt>{out.basis === "net_pf" ? "Net P-F interval" : "Half the P-F interval"}</dt>
          <dd>{roundedWords(out.interval, out.unit, use)}</dd>
          {at.left_to_act && (
            <><dt>{leftToActLabel(out.detection_probability)}</dt>
              <dd>{withUnit(at.left_to_act.value, at.left_to_act.unit)}{out.act_time ? ` · Needed: ${withUnit(out.act_time, out.pf_unit)}` : ""}</dd></>
          )}
          {partial && <><dt>Warnings found in time</dt><dd>{foundPct(at.detection_probability)} at {withUnit(use.value, use.unit)}{out.current?.detection_probability != null ? `; ${foundPct(out.current.detection_probability)} at ${now}, the task's now` : ""}</dd></>}
          {priced && <><dt>Cost a year there</dt><dd>{money(at.cost_rate)}, against {money(out.run_to_failure_cost_rate)} letting it fail</dd></>}
          {c && <><dt>Cheapest interval</dt><dd>{withUnit(c.interval, c.unit)}: {money(c.at_recommended.cost_rate)} a year at {withUnit(c.recommended.value, c.recommended.unit)}</dd></>}
          {out.current && (
            <><dt>Yours now</dt><dd>
              {now}{out.current.within ? " (within the P-F limit)" : " (longer than the P-F limit: warnings can be missed)"}
              {out.current.cost_rate != null ? `, ${money(out.current.cost_rate)} a year` : ""}
            </dd></>
          )}
        </dl>
        {!priced && <p className="text-muted xs mt-2 mb-0">{leftOut || "Costs only matter for whether the check pays for itself, not for the P-F interval."}</p>}
      </Card>
    );
  }
  if (k === "ff") {
    const at = out.at_recommended;
    return (
      <Card size="inner" pad="sm" className="ivc-result" role="status">
        {head(<p className="ivc-answer">{out.summary}</p>)}
        <dl className="ivc-facts">
          {out.current && (
            <><dt>Yours now</dt><dd>
              {yours} → {pct(out.current.mean_unavailability)} unavailability
              {out.current.meets_target === false ? " (misses the target)" : out.current.meets_target ? " (meets the target)" : ""}
            </dd></>
          )}
          <dt>{out.basis === "target" ? `Longest that meets ${pct(out.target_unavailability)}` : "Cheapest interval"}</dt>
          <dd>{roundedWords(out.interval, out.unit, use)}</dd>
          <dt>Failed when needed</dt><dd>{pct(at.mean_unavailability)} of the time at {withUnit(use.value, use.unit)}</dd>
          {at.cost_rate != null && <><dt>Cost a year</dt><dd>{money(at.cost_rate)}</dd></>}
          {out.cost_optimal && (
            <><dt>Cheapest interval</dt><dd>
              {withUnit(out.cost_optimal.interval, out.cost_optimal.unit)}: {money(out.cost_optimal.at_recommended.cost_rate)} a year
              {out.cost_optimal.meets_target ? " (meets the target)" : " (misses the target)"}
            </dd></>
          )}
          {at.multiple_failures_per_year != null && <><dt>Demands on a failed device</dt><dd>{num(at.multiple_failures_per_year)} a year</dd></>}
        </dl>
      </Card>
    );
  }
  const unit = taskUnit(out.unit);
  const year = wholeYear(unit) !== 1 ? wholeYear(unit) : null; // a model in years says it already
  return (
    <Card size="inner" pad="sm" className="ivc-result" role="status">
      {/* Labelled figures, not the server's recommendation sentence. */}
      {!out.beneficial && <p className="ivc-answer">Lowest-cost plan: run to failure</p>}
      {out.beneficial && head(
        <dl className="ivc-facts">
          <dt>Best age</dt><dd>{roundedWords(out.optimal_time, unit, use)}</dd>
          <dt>Cost rate</dt><dd>{money(out.optimal_cost_rate)} {perOne(unit)}, against {money(out.run_to_failure_cost_rate)} running to failure</dd>
          {year && <><dt>Cost a year</dt><dd>{money(out.optimal_cost_rate * year)}, against {money(out.run_to_failure_cost_rate * year)} running to failure</dd></>}
          {yours && <><dt>Yours now</dt><dd>{yours}</dd></>}
        </dl>,
      )}
    </Card>
  );
}
